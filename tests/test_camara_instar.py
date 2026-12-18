"""Câmara de Macaubal pelo portal Instar (D53): listagem HTML, mandatos, comissões e core."""
from __future__ import annotations

import json
import re
from datetime import date

import duckdb
import pytest
import yaml
from fastapi.testclient import TestClient

from slf import cli
from slf.raw import ultima_coleta_boa

FIXTURES = __import__("pathlib").Path(__file__).parent / "fixtures" / "camara_instar"
SITE = "https://camara.macaubal.exemplo"


@pytest.fixture
def ente_instar(tmp_path, monkeypatch):
    """Config de teste com a Câmara Instar; as outras fontes continuam as fixtures normais."""
    from slf import config

    cfg = yaml.safe_load((config.ROOT / "config" / "ente.yaml").read_text(encoding="utf-8"))
    cfg["camara"] = {"sistema": "instar", "site": SITE}
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "ente.yaml").write_text(
        yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def banco_instar(api_falsa, ente_instar):
    from slf import processar
    from slf.config import DB

    assert cli.coletar(cli.COLETORES) == []
    processar.atualizar()
    return DB


def _html(nome: str) -> str:
    return (FIXTURES / nome).read_text(encoding="utf-8")


def test_listagem_instar_le_campos_e_numeros_malformados():
    from slf.coletores.camara_instar import _ler_proposicoes

    itens = {p["ID"]: p for p in _ler_proposicoes(_html("proposicoes_1.html"), SITE)}
    assert set(itens) == {500, 501, 502}

    p = itens[501]
    assert (p["ano"], p["numero"], p["especie"], p["sigla_especie"]) == (2025, 12, "Indicação", "IND")
    assert p["url"] == f"{SITE}/portal/proposicao/501"
    assert p["destinatario"] is None and p["updated_at"] is None
    assert p["_situacao"] == "Encaminhado"
    assert p["_autores"] == ["Vereador Dois Exemplo", "Vereador Três Exemplo"]

    # 5A/2023 vira número 5 e ano 2023; o título é preservado
    assert (itens[500]["ano"], itens[500]["numero"]) == (2023, 5)
    assert itens[500]["_autores"] == ["Vereador Dois Exemplo"]

    # 7LEG/2024 vira 7; a comissão não é confundida com a ementa
    assert (itens[502]["ano"], itens[502]["numero"], itens[502]["especie"]) == (2024, 7, "Projeto de Lei")
    assert itens[502]["_situacao"] is None
    assert itens[502]["_autores"] == ["Comissão Redação, Legislação e Justiça",
                                      "Comissão de Finanças e Orçamento"]


def test_listagem_antiga_sem_numero_usa_o_titulo_e_sem_autor_nao_inventa():
    from slf.coletores.camara_instar import _ler_proposicoes

    itens = {p["ID"]: p for p in _ler_proposicoes(_html("proposicoes_2.html"), SITE)}
    p = itens[504]
    assert (p["ano"], p["numero"], p["ementa"], p["_situacao"]) == (2021, 25, None, None)
    assert p["_autores"] == []
    assert itens[505]["_autores"] == ["Executivo"]
    assert itens[506]["_autores"] == ["1ª Mesa Diretora"]


def test_paginas_mandatos_e_comissoes():
    from slf.coletores.camara_instar import (
        _ler_comissoes,
        _ler_vereadores,
        _pagina_url,
        _total_declarado,
        _total_paginas,
    )

    html = _html("proposicoes_1.html")
    assert _total_paginas(html) == 2
    assert _total_declarado(html) == 6
    assert _pagina_url(SITE, 1) == f"{SITE}/portal/proposicoes"
    assert _pagina_url(SITE, 2) == f"{SITE}/portal/proposicoes/2/" + "/".join(["0"] * 12)

    m31 = _ler_vereadores(_html("vereadores_31.html"))
    m32 = _ler_vereadores(_html("vereadores_32.html"))
    assert [(r["ID"], r["nome"], r["partido"], r["cargo"]) for r in m31] == [
        (1, "Vereador Um Exemplo", "Partido A", "Presidente"),
        (2, "Vereador Dois Exemplo", "Partido B", None),
    ]
    assert m32[0] == {"ID": 2, "nome": "Vereador Dois Exemplo", "partido": "Partido C",
                      "cargo": "Vice-Presidente", "situacao": None}

    comissoes = _ler_comissoes(_html("comissoes.html"))
    assert [(c["id"], c["nome"]) for c in comissoes] == [
        (1, "Comissão Redação, Legislação e Justiça"),
        (2, "Comissão de Finanças e Orçamento"),
    ]


def test_coleta_instar_grava_raw_resolve_autores_e_nao_baixa_fotos(api_falsa, ente_instar):
    from slf.coletores import camara

    assert camara.coletar() is not None
    pasta = ultima_coleta_boa("camara")
    assert pasta is not None
    props = {p["ID"]: p for p in json.loads((pasta / "proposicoes.json").read_text(encoding="utf-8"))}
    assert set(props) == {500, 501, 502, 504, 505, 506}

    # ano da proposição escolhe o mandato: 2023 usa o partido B; 2025 usa C e D
    assert props[500]["proponente"] == [{"ID": 2, "nome": "Vereador Dois Exemplo", "partido": "Partido B"}]
    assert props[501]["proponente"] == [
        {"ID": 2, "nome": "Vereador Dois Exemplo", "partido": "Partido C"},
        {"ID": 3, "nome": "Vereador Três Exemplo", "partido": "Partido D"},
    ]
    # comissão, Executivo e Mesa ganham ids internos documentados, sem colidir com vereador 1..3
    assert props[502]["proponente"] == [
        {"ID": 9_000_001, "nome": "Comissão Redação, Legislação e Justiça", "partido": None},
        {"ID": 9_000_002, "nome": "Comissão de Finanças e Orçamento", "partido": None},
    ]
    assert props[505]["proponente"] == [{"ID": 9_100_000, "nome": "Executivo", "partido": None}]
    assert props[506]["proponente"] == [{"ID": 9_100_001, "nome": "1ª Mesa Diretora", "partido": None}]
    assert props[504]["proponente"] == []

    tram = json.loads((pasta / "tramitacoes.json").read_text(encoding="utf-8"))
    assert [(t["id"], t["nome"], t["data"]) for t in tram] == [
        (500, "Encaminhado", None), (501, "Encaminhado", None)]
    assert all(t["verificado_em"] == date.today().isoformat() for t in tram)
    assert json.loads((pasta / "bairros.json").read_text(encoding="utf-8")) == []
    assert json.loads((pasta / "proposicao_bairro.json").read_text(encoding="utf-8")) == []

    # o HTML bruto fica no raw, com manifest; nenhum caminho bloqueado pelo robots.txt foi baixado
    assert (pasta / "paginas" / "proposicoes-01.html").exists()
    assert (pasta / "paginas" / "proposicoes-02.html").exists()
    manifest = (pasta / "manifest.jsonl").read_text(encoding="utf-8")
    assert "paginas/proposicoes-01.html" in manifest
    assert "/fotos/" not in manifest
    assert not (pasta / "fotos").exists()
    assert "cpf" not in manifest.lower()


def test_pedidos_da_camara_instar_no_core_e_na_api(banco_instar):
    con = duckdb.connect(str(banco_instar), read_only=True)
    try:
        pedidos = con.execute("select id, ano, numero, especie, tema, situacao, situacao_data "
                              "from core.pedido order by id").fetchall()
        assert pedidos == [
            (500, 2023, 5, "Indicação", "Pavimentação e buracos", "Encaminhado", None),
            (501, 2025, 12, "Indicação", "Iluminação pública", "Encaminhado", None),
            (504, 2021, 25, "Indicação", "Outros", None, None),
        ]
        assert con.execute("select count(*) from core.pedido_autor").fetchone()[0] == 3
        assert dict(con.execute("select id_vereador, count(*) from core.pedido_autor group by 1").fetchall()) == {
            2: 2, 3: 1}
        assert sorted(con.execute("select id_pedido, partido from core.pedido_partido").fetchall()) == [
            (500, "Partido B"), (501, "Partido C"), (501, "Partido D")]
        assert con.execute("select count(*) from core.bairro").fetchone()[0] == 0
        assert con.execute("select count(*) from core.pedido_bairro").fetchone()[0] == 0
        vereadores = {r[0]: r[1:] for r in con.execute(
            "select id, cargo, partido from core.vereador where id in (2, 3)").fetchall()}
        assert vereadores == {2: ("Vice-Presidente", "Partido C"), 3: (None, "Partido D")}
    finally:
        con.close()

    from slf import api

    cliente = TestClient(api.app)
    pedidos_api = cliente.get("/api/pedidos").json()
    assert pedidos_api["total"] == 3
    assert pedidos_api["anos"] == [2025, 2023, 2021]
    assert pedidos_api["por_vereador"] == [
        {"id": 2, "nome": "Vereador Dois Exemplo", "partido": "Partido C", "cargo": "Vice-Presidente",
         "foto": None, "ano": 2023, "tema": "Pavimentação e buracos", "pedidos": 1},
        {"id": 2, "nome": "Vereador Dois Exemplo", "partido": "Partido C", "cargo": "Vice-Presidente",
         "foto": None, "ano": 2025, "tema": "Iluminação pública", "pedidos": 1},
        {"id": 3, "nome": "Vereador Três Exemplo", "partido": "Partido D", "cargo": None,
         "foto": None, "ano": 2025, "tema": "Iluminação pública", "pedidos": 1},
    ]
    assert pedidos_api["sem_bairro"] == [
        {"ano": 2021, "tema": "Outros", "pedidos": 1},
        {"ano": 2023, "tema": "Pavimentação e buracos", "pedidos": 1},
        {"ano": 2025, "tema": "Iluminação pública", "pedidos": 1},
    ]
    assert cliente.get("/api/vereadores/2").json()["pedidos"][0]["id"] == 501


def test_coleta_instar_vazia_nao_vira_coleta_boa(api_falsa, ente_instar, monkeypatch):
    from slf.coletores import camara, camara_instar

    assert camara.coletar() is not None
    anterior = ultima_coleta_boa("camara")
    monkeypatch.setattr(camara_instar, "_ler_proposicoes", lambda html, site: [])
    with pytest.raises(RuntimeError):
        camara.coletar()
    assert ultima_coleta_boa("camara") == anterior


def test_fixtures_nao_tem_documento_de_pessoa_fisica():
    for arq in FIXTURES.glob("*"):
        texto = arq.read_text(encoding="utf-8")
        assert not re.search(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", texto)
