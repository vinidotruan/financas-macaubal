"""TCE-SP, despesas por órgão, mês e evento (D52): coleta, tradução e pagamentos no core."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest
import yaml

from slf import cli
from slf.raw import ultima_coleta_boa

FIXTURES = Path(__file__).parent / "fixtures" / "tce_sp"
ANOS = list(range(2024, date.today().year + 1))  # o ente de teste começa em 2024
PREF = "PREFEITURA MUNICIPAL DE MACAUBAL"
CAM = "CÂMARA MUNICIPAL DE MACAUBAL"


def _manifesto(pasta: Path) -> dict:
    linhas = (pasta / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    return {i["arquivo"]: i for i in map(json.loads, linhas)}


def _valor(texto: str) -> Decimal:
    return Decimal(texto.replace(".", "").replace(",", "."))


def _soma_paga(arquivo: str, orgao: str, mes: int, ano: int) -> tuple[Decimal, int]:
    linhas = json.loads((FIXTURES / arquivo).read_text(encoding="utf-8"))
    pagas = [x for x in linhas
             if x["evento"] == "Valor Pago" and x["orgao"] == orgao
             and x["dt_emissao_despesa"][3:] == f"{mes:02d}/{ano}"]
    return sum((_valor(x["vl_despesa"]) for x in pagas), Decimal("0")), len(pagas)


@pytest.fixture
def ente_sp(tmp_path, monkeypatch):
    """Config de teste com tce_sp no lugar de tce_rs, sem mexer nas demais fontes."""
    from slf import config

    cfg = yaml.safe_load((config.ROOT / "config" / "ente.yaml").read_text(encoding="utf-8"))
    cfg.pop("tce_rs", None)
    cfg["tce_sp"] = {"municipio": "macaubal", "prefeitura": PREF}
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "ente.yaml").write_text(
        yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def banco_sp(api_falsa, ente_sp):
    """Coleta todas as fontes (o TCE-SP pelas fixtures) e monta o banco."""
    from slf import processar
    from slf.config import DB

    assert cli.coletar(cli.COLETORES) == []
    processar.atualizar()
    return DB


# ===== Regras de tradução =====

def test_converte_valores_e_datas_do_tce_sp():
    from slf.coletores.tce_sp import converter_data, converter_valor

    assert converter_valor("53.529,73") == Decimal("53529.73")
    assert converter_valor("-290,00") == Decimal("-290.00")
    assert converter_valor("") is None
    assert converter_valor(None) is None
    assert converter_data("07/01/2025") == "2025-01-07"
    assert converter_data("") is None


def test_le_id_fornecedor_sem_inventar_documento_para_pessoa_fisica():
    from slf.coletores.tce_sp import ler_documento

    assert ler_documento("CNPJ - PESSOA JURÍDICA - 03892051000163") == ("PJ", "03892051000163")
    # pessoa física e identificação especial vêm com código interno, não CPF (D40)
    assert ler_documento("PESSOA FÍSICA - 333758") == ("PF", None)
    assert ler_documento("IDENTIFICAÇÃO ESPECIAL - SEM CPF/CNPJ - 01620") == ("PF", None)


def test_codigo_orgao_estavel_e_sem_acento():
    from slf.coletores.tce_sp import codigo_orgao

    codigo = codigo_orgao(PREF)
    assert codigo == codigo_orgao("prefeitura  municipal de macaubal")
    assert 100000 <= codigo <= 999999
    assert codigo != codigo_orgao(CAM)


def test_traducao_dos_eventos_e_sinais():
    from slf.coletores.tce_sp import traduzir_linha

    linhas = json.loads((FIXTURES / "2025-01.json").read_text(encoding="utf-8"))
    empenho = next(x for x in linhas if x["evento"] == "Empenhado")
    pago = next(x for x in linhas if x["evento"] == "Valor Pago")
    anulacao = next(x for x in linhas if x["evento"] == "Anulação")
    reforco = json.loads((FIXTURES / "2025-02.json").read_text(encoding="utf-8"))[0]

    r = traduzir_linha(empenho, 2025)
    assert (r["tipo_operacao"], r["vl_empenho"], r["vl_liquidacao"], r["vl_pagamento"]) == (
        "E", empenho["vl_despesa"].replace(".", "").replace(",", "."), None, None)
    assert r["dt_operacao"] == "2025-01-" + empenho["dt_emissao_despesa"][:2]
    assert r["nome_orgao"] == PREF and r["ds_funcao"] is None and r["nr_pagamento"] is None

    r = traduzir_linha(pago, 2025)
    assert r["tipo_operacao"] == "P"
    assert r["vl_pagamento"] == pago["vl_despesa"].replace(".", "").replace(",", ".")

    r = traduzir_linha(anulacao, 2025)
    assert r["tipo_operacao"] == "E"
    assert r["vl_empenho"] == "-" + anulacao["vl_despesa"].replace(".", "").replace(",", ".")

    r = traduzir_linha(reforco, 2025)
    assert (r["tipo_operacao"], r["vl_empenho"], r["dt_operacao"]) == ("E", "10.00", "2025-01-31")

    # estorno do TCE-SP já vem negativo em Valor Pago e o sinal é mantido
    estorno = {**pago, "vl_despesa": "-17,50"}
    r = traduzir_linha(estorno, 2025)
    assert (r["tipo_operacao"], r["vl_pagamento"]) == ("P", "-17.50")


# ===== Coleta =====

def test_coleta_tce_sp_guarda_json_por_mes(api_falsa, ente_sp, pedidos_tce_sp):
    assert cli.coletar(["tce"]) == []
    pasta = ultima_coleta_boa("tce")
    hoje = date.today()
    meses = [f"{ano}-{mes:02d}" for ano in ANOS
             for mes in range(1, (hoje.month if ano == hoje.year else 12) + 1)]
    assert (pasta / "_OK").exists()
    assert sorted(p.name for p in pasta.glob("*.json")) == sorted(f"{m}.json" for m in meses)
    for mes in meses:
        assert pedidos_tce_sp[f"/api/json/despesas/macaubal/{mes[:4]}/{int(mes[5:])}"] == 1
    manifesto = _manifesto(pasta)
    for mes in meses:
        nome = f"{mes}.json"
        corpo = (pasta / nome).read_bytes()
        assert manifesto[nome]["sha256"] == hashlib.sha256(corpo).hexdigest()
        assert manifesto[nome]["linhas"] == len(json.loads(corpo))
    assert json.loads((pasta / "2024-01.json").read_text(encoding="utf-8")) == json.loads(
        (FIXTURES / "2024-01.json").read_text(encoding="utf-8"))
    assert json.loads((pasta / "2024-02.json").read_text(encoding="utf-8")) == []


def test_ano_fechado_vem_da_coleta_anterior_tce_sp(api_falsa, ente_sp, pedidos_tce_sp):
    assert cli.coletar(["tce"]) == []
    primeira = ultima_coleta_boa("tce").rename(ultima_coleta_boa("tce").with_name("2000-01-01T000000"))
    assert cli.coletar(["tce"]) == []
    segunda = ultima_coleta_boa("tce")
    hoje = date.today().year
    for ano in ANOS:
        caminho = f"/api/json/despesas/macaubal/{ano}/1"
        assert pedidos_tce_sp[caminho] == (2 if ano >= hoje - 1 else 1), ano
    a, b = _manifesto(primeira), _manifesto(segunda)
    assert b["2024-01.json"]["sha256"] == a["2024-01.json"]["sha256"]


def test_resposta_que_nao_e_lista_derruba_so_a_coleta_sp(api_falsa, ente_sp, monkeypatch):
    import slf.http

    assert cli.coletar(["tce"]) == []
    boa = ultima_coleta_boa("tce").rename(ultima_coleta_boa("tce").with_name("2000-01-01T000000"))
    original = slf.http.Cliente.get_json

    def objeto(self, url, params=None):
        return {"erro": "devia ser lista"} if "/2025/" in url else original(self, url, params)

    monkeypatch.setattr(slf.http.Cliente, "get_json", objeto)
    assert cli.coletar(["tce"]) == ["tce"]
    assert ultima_coleta_boa("tce") == boa


# ===== Banco e API =====

def _q(banco, sql: str, params=None):
    con = duckdb.connect(str(banco), read_only=True)
    try:
        return con.execute(sql, params or []).fetchall()
    finally:
        con.close()


def test_pagamentos_do_tce_sp_no_core(banco_sp):
    from slf.coletores.tce_sp import codigo_orgao

    pref, cam = codigo_orgao(PREF), codigo_orgao(CAM)
    assert _q(banco_sp, "select count(*) from staging.tce_operacao")[0][0] == 52 + 9 + 16 + 1
    assert _q(banco_sp, "select min(try_cast(vl_empenho as double)) from staging.tce_operacao "
                        "where tipo_operacao = 'E' and try_cast(vl_empenho as double) < 0")[0][0] == -46686.16

    esperado_pref_24 = _soma_paga("2024-01.json", PREF, 1, 2024)
    esperado_pref_25 = _soma_paga("2025-01.json", PREF, 1, 2025)
    esperado_cam_24 = _soma_paga("2024-01.json", CAM, 1, 2024)
    assert esperado_pref_24 == (Decimal("690.33"), 2)
    assert esperado_pref_25 == (Decimal("4.39"), 4)
    assert _q(banco_sp, "select round(pago, 2), mes from core.despesa_mes where orgao = ? and ano = 2024",
              [pref]) == [(690.33, 1)]
    assert _q(banco_sp, "select round(pago, 2), mes from core.despesa_mes where orgao = ? and ano = 2025",
              [pref]) == [(4.39, 1)]
    assert _q(banco_sp, "select ano, mes, round(pago, 2) from core.despesa_mes where orgao = ? order by ano, mes",
              [cam]) == [(2024, 1, float(esperado_cam_24[0])), (2024, 3, 207.0)]

    # CNPJ com 14 dígitos; nenhuma pessoa física no fixture; tudo cai em "Sem função"
    assert _q(banco_sp, "select count(*), count(*) filter (where length(ni) <> 14), "
                        "count(*) filter (where pessoa_fisica) from core.despesa") == [(21, 0, 0)]
    assert _q(banco_sp, "select distinct funcao from core.despesa_funcao") == [("Sem função",)]
    assert _q(banco_sp, """select count(*) from
        (select orgao, ano, sum(pago) as t from core.despesa_funcao group by 1, 2) f
        join (select orgao, ano, sum(pago) as t from core.despesa_mes group by 1, 2) m using (orgao, ano)
        where round(f.t, 2) <> round(m.t, 2)""")[0][0] == 0


def test_pj_com_cpf_do_titular_no_nome_conta_como_pessoa_fisica(banco_sp):
    # o TCE-SP manda MEI/empresário individual como PJ, com o CPF do titular no fim do nome (D55)
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'FULANO DE TAL - 123.456.789-01')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'FULANO DE TAL CPF 123.456.789-01')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'FULANO DE TAL 12345678901')")[0][0] is True
    # e manda a raiz do CNPJ do MEI com espaços no lugar dos pontos (D56)
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', '12 345 678 FULANO DE TAL')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', '12.345.678 FULANO DE TAL')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', '12345678 FULANO DE TAL')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'EMPRESA EXEMPLO LTDA')")[0][0] is False
    # e documento no fim do nome: raiz, CNPJ inteiro ou 9 a 12 dígitos que não são CPF (D57)
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'FULANO DE TAL 12.345.678')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'FULANO DE TAL 12 345 678')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'FULANO DE TAL 12345678000190')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'FULANO DE TAL 1234567890')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'FULANO DE TAL 123456789')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'FULANO DE TAL 123456789012')")[0][0] is True
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'CONSTRUTORA EXEMPLO LTDA 99')")[0][0] is False
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', '12345678000190')")[0][0] is False
    assert _q(banco_sp, "select eh_pessoa_fisica('PJ', 'EMPRESA EXEMPLO LTDA 12345678')")[0][0] is False


def test_consultas_usam_o_tce_sp_sem_tce_rs(banco_sp):
    from slf import consultas
    from slf.coletores.tce_sp import codigo_orgao

    assert consultas._prefeitura_do_config() == codigo_orgao(PREF)
    assert consultas._link("tce") == "https://transparencia.tce.sp.gov.br/apis"
    con = duckdb.connect(str(banco_sp), read_only=True)
    try:
        consulta = consultas.Consulta(con, "privado")
        fontes = {f["fonte"]: f["link"] for f in consulta.fontes()["fontes"]}
        assert fontes["tce"] == "https://transparencia.tce.sp.gov.br/apis"
        f = next(x for x in consulta.fornecedores() if x["ni"] == "02658717000150")
        detalhe = consulta.fornecedor(f["id"])
        assert detalhe["pagos"] == [{"orgao_nome": PREF, "ano": 2025, "valor": 3.22}]
    finally:
        con.close()
