"""O conteúdo que a API serve e que a exportação estática grava.

Um lugar só para as consultas e para os filtros de privacidade: num mesmo modo, a API e os
arquivos JSON devolvem exatamente o mesmo conteúdo. Tudo sai em tipos de JSON (datas em ISO).

Privacidade (as regras ficam em sensivel.py): CPF nunca inteiro, em qualquer modo, e o fornecedor é
identificado por um id curto, nunca pelo CPF. No modo público: só sinais com status confirmado ou
encaminhado, sem a nota de revisão; pessoa física (inclui MEI e empresário individual) aparece como
"pessoa física", sem ficha própria; e o texto dos pedidos sai sem o contato de quem pediu.
"""
from __future__ import annotations

import functools
import json
import os
import statistics
import subprocess
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb

from .sensivel import (  # noqa: F401 (sem_cpf é usado pela API e pela exportação)
    OBJETO_OMITIDO,
    PESSOA_FISICA,
    limpar_campos_publicos,
    limpar_pedido,
    sem_cpf,
    sem_documento,
    titulo_pessoa_fisica,
)
from .sinais import status_revisado

PUBLICOS = ("confirmado", "encaminhado")
STATUS = ("novo", "em análise", "descartado", "confirmado", "encaminhado")
SEVERIDADE = {"alto": 0, "atencao": 1, "baixo": 2}
DIAS_PARADO = 60  # pedido parado: na Câmara (comissão, pauta) há mais disso (D44)
PISO_AREA = 1.0  # por cento do total pago no ano para a área aparecer com nome (D48)
OUTRAS_AREAS = "Outras áreas"
LINKS = {
    "transferegov": "https://api.transferegov.gestao.gov.br/transferenciasespeciais/",
    "siconfi": "https://apidatalake.tesouro.gov.br/docs/siconfi/",
    "pncp": "https://pncp.gov.br/app/contratos",
    "congresso": "https://dadosabertos.camara.leg.br/",
    "tce": "https://dados.tce.rs.gov.br/",
}


@functools.cache
def _commit() -> str | None:
    """O commit do código que gerou os dados: SLF_COMMIT, ou o git do repositório; None fora de um clone."""
    if os.environ.get("SLF_COMMIT"):
        return os.environ["SLF_COMMIT"]
    try:
        saida = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, capture_output=True,
                               text=True, timeout=5, check=True)
        return saida.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _valor(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def _link(fonte: str) -> str | None:
    if fonte == "camara":
        from .config import ente

        return (ente().get("camara") or {}).get("site")
    if fonte == "tce":
        from .config import ente

        if ente().get("tce_sp"):
            return "https://transparencia.tce.sp.gov.br/apis"
    return LINKS.get(fonte)


def _prefeitura_do_config() -> int:
    """O código do órgão da prefeitura: no TCE-RS vem de `tce_rs.prefeitura` (ou do primeiro órgão);
    no TCE-SP, do nome em `tce_sp.prefeitura` pelo mesmo código estável usado na carga (D52)."""
    from .config import ente

    cfg = ente()
    sp = cfg.get("tce_sp") or {}
    if sp:
        from .coletores.tce_sp import codigo_orgao

        return codigo_orgao(sp.get("prefeitura") or "")
    tce = cfg.get("tce_rs") or {}
    return int(tce.get("prefeitura") or (tce.get("orgaos") or [{"codigo": 0}])[0]["codigo"])


def _json(v):
    return json.loads(v) if isinstance(v, str) else v


def _destaque_concentracao(anos: list[dict]) -> tuple[float | None, dict | None]:
    """Mediana do pct_top10 dos anos completos e o ano que mais destoa dos outros (D46). Só com 3 anos
    completos ou mais. O destaque é o ano cujo pct_top10 fica mais longe da mediana dos outros anos
    completos, se a distância for de 3 pontos ou mais; no empate vale o ano mais recente."""
    completos = [a for a in anos if a.get("ate") is None]
    if len(completos) < 3:
        return None, None
    mediana = round(statistics.median(a["pct_top10"] for a in completos), 1)
    melhor = None
    for a in sorted(completos, key=lambda a: a["ano"]):
        outros = [o["pct_top10"] for o in completos if o is not a]
        distancia = abs(a["pct_top10"] - statistics.median(outros))
        if distancia >= 3 and (melhor is None or distancia >= melhor[0]):
            melhor = (distancia, a, outros)
    if melhor is None:
        return mediana, None
    _, a, outros = melhor
    return mediana, {"ano": a["ano"], "pct_top10": a["pct_top10"], "min_outros": min(outros),
                     "max_outros": max(outros)}


def _destaque_serie(pontos: list[dict], limiar: float, relativo: bool = False) -> tuple[float | None, dict | None]:
    """Mediana dos anos completos de uma série por ano e o ano que mais destoa dos outros (D46, D47).
    Cada ponto tem ano, valor e ate (None no ano completo); só os completos com valor entram, e só com
    3 ou mais. A distância é em pontos (valor menos a mediana dos outros) ou, com relativo, em vezes
    (o maior dividido pelo menor); o destaque precisa chegar ao limiar e, no empate, vale o ano mais recente."""
    completos = [p for p in pontos if p.get("ate") is None and p.get("valor") is not None]
    if len(completos) < 3:
        return None, None
    mediana = round(statistics.median(p["valor"] for p in completos), 2)
    melhor = None
    for p in sorted(completos, key=lambda p: p["ano"]):
        outros = [o["valor"] for o in completos if o is not p]
        base = statistics.median(outros)
        if relativo:
            distancia = max(p["valor"], base) / min(p["valor"], base) if min(p["valor"], base) > 0 else 0.0
        else:
            distancia = abs(p["valor"] - base)
        if distancia >= limiar and (melhor is None or distancia >= melhor[0]):
            melhor = (distancia, p, outros)
    if melhor is None:
        return mediana, None
    _, p, outros = melhor
    return mediana, {"ano": p["ano"], "valor": p["valor"], "min_outros": min(outros), "max_outros": max(outros)}


def _pct_direto(f: dict) -> float | None:
    """Fatia do valor sem licitação, só sobre os contratos com a compra conhecida (sem a compra, não se sabe)."""
    base = f.pop("valor_com_compra", None)
    return f["valor_direto"] / base if base else None


class Consulta:
    """Consultas sobre um banco aberto, num modo ("privado" ou "publico"), com a revisão aplicada."""

    def __init__(self, con, modo: str, revisao: dict | None = None):
        self.con = con
        self.modo = modo
        self.revisao = revisao or {}

    @property
    def publico(self) -> bool:
        return self.modo == "publico"

    def _limpar(self, dado):
        """No público, nenhum CPF, nem mascarado (D58), e o texto livre das fontes passa pela limpeza do
        modo público (D58); no privado, a máscara de CPF de sempre."""
        return sem_documento(limpar_campos_publicos(dado)) if self.publico else sem_cpf(dado)

    # ===== apoio =====

    def _q(self, sql: str, params: list | None = None) -> list[dict]:
        cur = self.con.execute(sql, params or [])
        cols = [c[0] for c in cur.description]
        return [{c: _valor(v) for c, v in zip(cols, linha, strict=True)} for linha in cur.fetchall()]

    def _fontes(self, nomes) -> list[dict]:
        linhas = {f["fonte"]: f for f in self._q("select * from core.fonte")}
        return [{"nome": n, "link": _link(n), "coletado_em": linhas.get(n, {}).get("coletado_em")}
                for n in nomes]

    def _preparar(self, s: dict) -> dict:
        """Revisão feita na tela (vale na hora), evidência como objeto e filtros do modo público."""
        rev = self.revisao.get(s["id"])
        if rev:
            s["status"], s["nota"] = status_revisado(rev, s.get("valor_observado")), rev.get("nota")
        s["evidencia"] = _json(s.get("evidencia")) or {}
        if self.publico:
            s["nota"] = None
            ev = s["evidencia"]
            if ev.get("pessoa_fisica") or ev.get("tipo_pessoa") == "PF":
                ev["fornecedor"] = PESSOA_FISICA
                s["titulo"] = titulo_pessoa_fisica(s["chave"])
        return s

    def _visivel(self, s: dict) -> bool:
        return not self.publico or s["status"] in PUBLICOS

    def _ocorrencias(self, onde: str = "true", params: list | None = None, ativos: bool = True) -> list[dict]:
        linhas = self._q(f"""select o.id, o.regra_id, r.nome, r.area, r.severidade, o.chave, o.titulo,
                                o.valor_observado, o.quando, o.primeira_vez, o.ultima_vez, o.ativo, o.status,
                                o.nota, o.evidencia
                             from sinais.ocorrencia o join sinais.regra r on r.id = o.regra_id
                             where (o.ativo or not ?) and ({onde})
                             order by o.id""", [ativos, *(params or [])])
        linhas = [s for s in (self._preparar(s) for s in linhas) if self._visivel(s)]
        linhas.sort(key=lambda s: s["primeira_vez"] or "", reverse=True)
        linhas.sort(key=lambda s: (SEVERIDADE.get(s["severidade"], 9), s["status"] != "novo"))
        return linhas

    def _fornecedor_publico(self, f: dict) -> dict:
        """Linha de fornecedor como a tela recebe: no modo público, pessoa física sem nome nem id."""
        if self.publico and f.get("pessoa_fisica"):
            f.update(nome=PESSOA_FISICA, ni=None, id=None)
        return f

    # ===== rotas =====

    def fontes(self) -> dict:
        from .config import ente

        cfg = ente()
        return self._limpar({"modo": self.modo,
                        "ente": {"nome": cfg.get("nome") or "a cidade", "uf": cfg.get("uf"), "ibge": cfg.get("ibge")},
                        "fontes": [{**f, "link": _link(f["fonte"])}
                                   for f in self._q("select * from core.fonte order by fonte")],
                        "erros_de_regra": self._q("select regra_id, mensagem from sinais.erro")})

    def proveniencia(self) -> dict:
        """De onde veio cada número desta publicação (D43): o commit do código, a versão de cada regra, a
        data de referência e, de cada fonte, a coleta usada e o sha256 de cada arquivo bruto. Com as mesmas
        coletas e o mesmo commit, o processamento dá o mesmo resultado."""
        from .config import ente

        cfg = ente()
        arquivos: dict[str, list] = {}
        for a in self._q("select * exclude (params), params::varchar as params from core.arquivo_coleta "
                         "order by fonte, arquivo"):
            a["params"] = _json(a["params"]) or {}
            arquivos.setdefault(a.pop("fonte"), []).append(a)
        # regra que falhou nesta publicação: os casos são os do banco anterior, e a proveniência diz desde quando
        regras = self._q("select id, versao from sinais.regra order by id")
        try:
            mantidas = {e["regra_id"]: e["desde"] for e in self._q("select regra_id, desde from sinais.erro")}
        except duckdb.Error:  # banco montado antes da coluna `desde`
            mantidas = {}
        for r in regras:
            if r["id"] in mantidas:
                r["mantida_do_banco_anterior"] = mantidas[r["id"]] is not None
                r["desde"] = mantidas[r["id"]]
        return self._limpar({
            "projeto": "https://github.com/vinidotruan/financas-macaubal",
            "commit": _commit(),
            "modo": self.modo,
            "ente": {"nome": cfg.get("nome"), "uf": cfg.get("uf"), "ibge": cfg.get("ibge")},
            "data_referencia": self._q("select data from core.referencia")[0]["data"],
            "regras": regras,
            "fontes": [{**f, "arquivos": [{k: v for k, v in a.items() if k != "coleta"}
                                          for a in arquivos.get(f["fonte"], [])]}
                       for f in self._q("select fonte, coleta, coletado_em from core.fonte order by fonte")],
        })

    def _concentracao(self, prefeitura: int, ano: int) -> dict:
        """Quanto dos pagamentos a empresas (sem pessoa física e sem repasse) vai para as 10 maiores,
        em cada ano da prefeitura. O ano sem dezembro no TCE-RS é parcial e leva a data do último pagamento."""
        linhas = self._q("""select ano, count(*) as empresas, sum(pago) as total_empresas,
                                   sum(pago) filter (where posicao <= 10) as top10
                            from (select ano, pago,
                                         row_number() over (partition by ano order by pago desc, ni) as posicao
                                  from core.credor_ano
                                  where orgao = ? and not pessoa_fisica and not repasse and pago > 0)
                            group by ano order by ano""", [prefeitura])
        completos = {r["ano"] for r in self._q("select distinct ano from core.despesa_mes where orgao = ? and mes = 12",
                                               [prefeitura])}
        ultimos = {r["ano"]: r["d"] for r in self._q(
            "select ano, max(data) as d from core.despesa where orgao = ? group by ano", [prefeitura])}
        # os totais saem arredondados a centavos: a soma em ponto flutuante deixa resto (…878.7300003)
        anos = [{"ano": r["ano"], "empresas": r["empresas"], "total_empresas": round(r["total_empresas"], 2),
                 "top10": round(r["top10"], 2), "pct_top10": round(100 * r["top10"] / r["total_empresas"], 1),
                 "ate": None if r["ano"] in completos else ultimos.get(r["ano"])} for r in linhas]
        mediana, destaque = _destaque_concentracao(anos)
        do_ano = next((a["total_empresas"] for a in anos if a["ano"] == ano), 0.0)
        return {"total_empresas": do_ano,
                "concentracao": {"anos": anos, "mediana": mediana, "destaque": destaque}}

    def _padroes_pagamentos(self, prefeitura: int) -> dict:
        """Quatro leituras por ano do que a prefeitura pagou a empresas (D47), com o mesmo recorte da
        concentração (sem pessoa física e sem repasse): o total, a parte paga em dezembro, a parte paga
        no primeiro semestre e a parte que foi para as empresas pagas em todos os anos completos.
        Dezembro e semestre só existem no ano completo; o parcial leva a data do último pagamento."""
        linhas = self._q("""
            with emp as (select ano, ni from core.credor_ano
                         where orgao = $o and not pessoa_fisica and not repasse and pago > 0),
                 comp as (select distinct ano from core.despesa_mes where orgao = $o and mes = 12),
                 fixas as (select ni from emp where ano in (select ano from comp)
                           group by ni having count(*) = (select count(*) from comp))
            select d.ano, count(distinct d.ni) as empresas, sum(d.valor) as pago,
                   coalesce(sum(d.valor) filter (where d.mes = 12), 0) as dezembro,
                   coalesce(sum(d.valor) filter (where d.mes <= 6), 0) as semestre1,
                   coalesce(sum(d.valor) filter (where d.ni in (select ni from fixas)), 0) as fixas,
                   d.ano in (select ano from comp) as completo,
                   (select count(*) from fixas) as n_fixas, (select count(*) from comp) as n_completos
            from core.despesa d join emp e on e.ano = d.ano and e.ni = d.ni
            where d.orgao = $o
            group by d.ano order by d.ano""", {"o": prefeitura})
        ultimos = {r["ano"]: r["d"] for r in self._q(
            "select ano, max(data) as d from core.despesa where orgao = ? group by ano", [prefeitura])}

        def parte(r: dict, campo: str) -> float | None:
            return round(100 * r[campo] / r["pago"], 1) if r["pago"] > 0 else None

        anos = [{"ano": r["ano"], "empresas": r["empresas"], "pago": round(r["pago"], 2),
                 "pct_dezembro": parte(r, "dezembro") if r["completo"] else None,
                 "pct_semestre1": parte(r, "semestre1") if r["completo"] else None,
                 "pct_fixas": parte(r, "fixas"),
                 "ate": None if r["completo"] else ultimos.get(r["ano"])} for r in linhas]

        def serie(campo: str, limiar: float, relativo: bool = False) -> dict:
            mediana, destaque = _destaque_serie(
                [{"ano": a["ano"], "valor": a[campo], "ate": a["ate"]} for a in anos], limiar, relativo)
            return {"mediana": mediana, "destaque": destaque}

        return {"anos": anos,
                "anos_completos": linhas[0]["n_completos"] if linhas else 0,
                "empresas_fixas": linhas[0]["n_fixas"] if linhas else 0,
                "total": serie("pago", 1.5, relativo=True),
                "dezembro": serie("pct_dezembro", 3),
                "semestre1": serie("pct_semestre1", 3)}

    def _prefeitura(self) -> int:
        return _prefeitura_do_config()

    def _areas(self, prefeitura: int) -> dict | None:
        """Quanto a prefeitura pagou em cada área (a função do orçamento: Educação, Saúde...) por ano, em
        reais e como parte do total pago no ano (D48). Cada área leva a régua do destaque (D47) nas duas
        medidas: 1,5 vez no valor e 3 pontos na parte. Área que não chega a `PISO_AREA` por cento do total
        em nenhum ano completo entra somada em "Outras áreas", por último, e seu nome vai em `outras`: em
        valor pequeno a régua do destaque só mede ruído. As demais vêm da maior para a menor no último ano
        completo. None sem pagamento com função."""
        linhas = self._q("select ano, funcao, pago from core.despesa_funcao where orgao = ? order by ano, funcao",
                         [prefeitura])
        if not linhas:
            return None
        completos = {r["ano"] for r in self._q("select distinct ano from core.despesa_mes where orgao = ? and mes = 12",
                                               [prefeitura])}
        ultimos = {r["ano"]: r["d"] for r in self._q(
            "select ano, max(data) as d from core.despesa where orgao = ? group by ano", [prefeitura])}
        totais: dict[int, float] = {}
        por_funcao: dict[str, dict[int, float]] = {}
        for r in linhas:
            totais[r["ano"]] = totais.get(r["ano"], 0.0) + r["pago"]
            por_funcao.setdefault(r["funcao"], {})[r["ano"]] = r["pago"]
        anos = [{"ano": a, "total": round(totais[a], 2), "ate": None if a in completos else ultimos.get(a)}
                for a in sorted(totais)]
        ano = max(completos & set(totais), default=None)
        # sem ano completo, o piso olha os anos que existem
        base = [a["ano"] for a in anos if a["ate"] is None] or [a["ano"] for a in anos]

        def area(funcao: str, pagos: dict[int, float]) -> dict:
            pontos = [{"ano": a["ano"], "pago": round(pagos.get(a["ano"], 0.0), 2),
                       "pct": round(100 * pagos.get(a["ano"], 0.0) / a["total"], 1) if a["total"] > 0 else None}
                      for a in anos]

            def serie(campo: str, limiar: float, relativo: bool = False) -> dict:
                mediana, destaque = _destaque_serie(
                    [{"ano": p["ano"], "valor": p[campo], "ate": a["ate"]} for p, a in zip(pontos, anos, strict=True)],
                    limiar, relativo)
                return {"mediana": mediana, "destaque": destaque}

            return {"funcao": funcao, "anos": pontos, "valor": serie("pago", 1.5, relativo=True),
                    "parte": serie("pct", 3)}

        areas, outras, soma_outras = [], [], {}
        for funcao, pagos in por_funcao.items():
            if not any(v > 0 for v in pagos.values()):
                continue
            if any(totais[a] > 0 and 100 * pagos.get(a, 0.0) / totais[a] >= PISO_AREA for a in base):
                areas.append(area(funcao, pagos))
                continue
            outras.append(funcao)
            for a, v in pagos.items():
                soma_outras[a] = soma_outras.get(a, 0.0) + v
        referencia = ano or anos[-1]["ano"]
        areas.sort(key=lambda x: (-next(p["pago"] for p in x["anos"] if p["ano"] == referencia), x["funcao"]))
        if outras:
            areas.append(area(OUTRAS_AREAS, soma_outras))
        return {"ano": ano, "anos": anos, "areas": areas, "outras": sorted(outras)}

    def _minimos(self) -> list[dict]:
        """Os mínimos da lei em educação e saúde, ano a ano, como a prefeitura declara no RREO Anexo 14
        (D49): o percentual da receita de impostos aplicado e o mínimo a aplicar. O mínimo vale para o ano
        inteiro, então só o ano com o 6º bimestre publicado é completo; os outros vêm com o bimestre e
        ficam fora da frase. `abaixo` lista os anos completos em que o aplicado ficou menor que o mínimo.
        Lista vazia enquanto a coleta não trouxe o anexo."""
        linhas = self._q("select exercicio, bimestre, area, aplicado, pct_minimo, pct_aplicado "
                         "from core.minimo_legal order by area, exercicio")
        saida = []
        for nome in ("educacao", "saude"):
            anos = [{"ano": r["exercicio"], "pct": round(r["pct_aplicado"], 2),
                     "aplicado": None if r["aplicado"] is None else round(r["aplicado"], 2),
                     "minimo": r["pct_minimo"], "bimestre": None if r["bimestre"] == 6 else r["bimestre"]}
                    for r in linhas if r["area"] == nome]
            completos = [a for a in anos if a["bimestre"] is None]
            if not completos:
                continue
            ultimo = completos[-1]
            # o mínimo a mostrar é o do último ano completo; ano sem o mínimo declarado usa o mesmo
            minimo = next((a["minimo"] for a in reversed(completos) if a["minimo"] is not None), None)
            if minimo is None:
                continue
            saida.append({
                "area": nome, "minimo": minimo, "ano": ultimo["ano"], "pct": ultimo["pct"],
                "aplicado": ultimo["aplicado"],
                "menor": min(a["pct"] for a in completos), "maior": max(a["pct"] for a in completos),
                "completos": len(completos),
                "abaixo": [a["ano"] for a in completos if a["pct"] < (a["minimo"] or minimo)],
                "anos": [{k: a[k] for k in ("ano", "pct", "aplicado", "bimestre")} for a in anos]})
        return saida

    def inicio(self) -> dict:
        """A aba Início (D44): quem mais recebeu da prefeitura, quanto das emendas chegou, pedidos parados
        na Câmara, partidos e bairros que mais pedem e a folha perto do limite. Tudo com a data do dado."""
        prefeitura = self._prefeitura()
        referencia = self._q("select data from core.referencia")[0]["data"]
        ano = self._q("select max(ano) as ano from core.despesa_mes where orgao = ? and mes = 12",
                      [prefeitura])[0]["ano"]
        recebeu = None
        if ano:
            # o ano parcial é o do último pagamento da prefeitura, se passa do ano completo: em janeiro o
            # TCE-RS ainda não tem o ano novo, e o parcial é o anterior
            ultimo = self._q("select max(data) as d from core.despesa where orgao = ?", [prefeitura])[0]["d"]
            parcial = int(ultimo[:4]) if ultimo and int(ultimo[:4]) > ano else None
            recebeu = {
                "ano": ano,
                "total": self._q("select sum(pago) as v from core.despesa_mes where orgao = ? and ano = ?",
                                 [prefeitura, ano])[0]["v"],
                "empresas": self._q("""select left(md5(ni), 12) as id, nome, pago as valor from core.credor_ano
                                       where orgao = ? and ano = ? and not pessoa_fisica and not repasse
                                       order by pago desc, ni limit 5""", [prefeitura, ano]),
                "ano_corrente": parcial or int(referencia[:4]),
                "ate": ultimo if parcial else None,
            }
            recebeu.update(self._concentracao(prefeitura, ano))
            recebeu["padroes"] = self._padroes_pagamentos(prefeitura)
        # as cinco maiores áreas do último ano completo; o detalhe por ano mora em Contas (D48)
        areas = self._areas(prefeitura)
        resumo_areas = None
        if areas and areas["ano"]:
            do_ano = [{"funcao": x["funcao"], **next(p for p in x["anos"] if p["ano"] == areas["ano"])}
                      for x in areas["areas"] if x["funcao"] != OUTRAS_AREAS]
            resumo_areas = {"ano": areas["ano"],
                            "total": next(a["total"] for a in areas["anos"] if a["ano"] == areas["ano"]),
                            "itens": [{"funcao": x["funcao"], "pago": x["pago"], "pct": x["pct"]}
                                      for x in do_ano[:5]]}
        emendas = self.emendas()
        parados = self._q(f"""select situacao, count(*) as pedidos from core.pedido
                              where situacao is not null
                                and situacao not in ('Encaminhado para o Executivo', 'Arquivado')
                                and hoje() - situacao_data > {DIAS_PARADO}
                              group by situacao order by pedidos desc, situacao""")
        return self._limpar({
            "data_referencia": referencia,
            "recebeu": recebeu,
            "areas": resumo_areas,
            "emendas": {"indicado": sum(e["indicado"] for e in emendas),
                        "transferido": sum(e["transferido"] for e in emendas)},
            "parados": {"dias": DIAS_PARADO, "total": sum(p["pedidos"] for p in parados),
                        "por_situacao": parados,
                        "sem_situacao": self._q("select count(*) as n from core.pedido "
                                                "where situacao is null")[0]["n"]},
            "partidos": self._q("""select partido, count(distinct id_pedido) as pedidos from core.pedido_partido
                                   group by partido order by pedidos desc, partido limit 5"""),
            "bairros": self._q("""select b.id, b.nome, count(distinct pb.id_pedido) as pedidos
                                  from core.pedido_bairro pb join core.bairro b on b.id = pb.id_bairro
                                  group by b.id, b.nome order by pedidos desc, b.id limit 5"""),
            "folha": (self._q("select * from core.limite_pessoal order by exercicio desc, periodo desc limit 1")
                      or [None])[0],
            "fontes": self._fontes(["tce", "transferegov", "camara", "siconfi"]),
        })

    def regras(self) -> list[dict]:
        regras = self._q("select * exclude (sql) from sinais.regra order by id")
        contagem: dict[str, dict] = {}
        for s in self._ocorrencias():
            c = contagem.setdefault(s["regra_id"], {"ativos": 0, "novos": 0})
            c["ativos"] += 1
            c["novos"] += s["status"] == "novo"
        for r in regras:
            r["observado"] = _json(r.get("observado"))
            r["fontes"] = self._fontes(r["fontes"] or [])
            r.update(contagem.get(r["id"], {"ativos": 0, "novos": 0}))
        regras.sort(key=lambda r: (r["ativos"] == 0, SEVERIDADE.get(r["severidade"], 9), r["id"]))
        return self._limpar(regras)

    def sinais(self, area: str | None = None, severidade: str | None = None, status: str | None = None,
               ativos: bool = True) -> list[dict]:
        filtros, params = [], []
        for campo, valor in (("r.area", area), ("r.severidade", severidade)):
            if valor:
                filtros.append(f"{campo} = ?")
                params.append(valor)
        linhas = self._ocorrencias(" and ".join(filtros) or "true", params, ativos=ativos)
        # status filtrado depois da revisão: um sinal revisado depois da última atualização já vale aqui
        if status:
            linhas = [s for s in linhas if s["status"] == status]
        return self._limpar(linhas)

    def sinal(self, oid: str) -> dict | None:
        linhas = self._q("""select o.*, r.nome, r.area, r.severidade, r.base_legal, r.limiar, r.pode_ser_normal_se,
                               r.como_verificar, r.fontes, r.observado, r.resumo
                            from sinais.ocorrencia o join sinais.regra r on r.id = o.regra_id where o.id = ?""",
                         [oid])
        if not linhas:
            return None
        s = self._preparar(linhas[0])
        if not self._visivel(s):
            return None
        s["observado"] = _json(s.get("observado"))
        s["fontes"] = self._fontes(s["fontes"] or [])
        s["ligacoes"] = self._ligacoes(s)
        return self._limpar(s)

    def _ligacoes(self, s: dict) -> dict:
        """Para onde o sinal leva: a emenda (rastro) ou os contratos e fornecedores."""
        lig: dict = {}
        if s["area"] == "emendas":
            lig["emenda"] = s["chave"].split("/")[0]
        contratos = self._q("""select c.id, c.objeto, c.valor_global, f.id as fornecedor_id, c.fornecedor_nome,
                                  c.pessoa_fisica
                               from core.contrato c left join core.fornecedor f on f.ni = c.fornecedor_ni
                               where c.id = ? or c.compra_id = ? order by c.valor_global desc, c.id""",
                            [s["chave"], s["chave"]])
        if contratos:
            for c in contratos:
                if self.publico and c["pessoa_fisica"]:
                    c.update(fornecedor_id=None, fornecedor_nome=PESSOA_FISICA, objeto=OBJETO_OMITIDO)
            lig["contratos"] = contratos
        return lig

    def emendas(self) -> list[dict]:
        return self._limpar(self._q("""select codigo_emenda, min(codigo_formatado) as codigo,
                                     min(parlamentar) as parlamentar, min(cargo_parlamentar) as cargo,
                                     min(codigo_autor) as codigo_autor, min(ano) as ano, count(*) as planos,
                                     round(sum(valor_indicado), 2) as indicado,
                                     round(sum(transferido), 2) as transferido,
                                     round(sum(executado_relatorio), 2) as executado_relatorio,
                                     -- valor indicado por área (função do orçamento), maior primeiro
                                     (select list({'area': a.area, 'indicado': a.indicado}
                                                  order by a.indicado desc, a.area)
                                      from (select area, round(sum(valor_indicado), 2) as indicado
                                            from core.rastro_plano x where x.codigo_emenda = r.codigo_emenda
                                            group by area) a) as areas
                                  from core.rastro_plano r group by codigo_emenda
                                  order by ano desc, transferido desc, codigo_emenda"""))

    def rastro(self, codigo: str) -> dict | None:
        codigo = "".join(ch for ch in codigo if ch.isdigit())
        planos = self._q("select * from core.rastro_plano where codigo_emenda = ? order by id_plano_acao", [codigo])
        if not planos:
            return None
        ids = [p["id_plano_acao"] for p in planos]
        marcadores = ",".join("?" * len(ids))
        executados = [p["executado_relatorio"] for p in planos if p["executado_relatorio"] is not None]
        indicado = round(sum(p["valor_indicado"] for p in planos), 2)
        transferido = round(sum(p["transferido"] for p in planos), 2)
        return self._limpar({
            "codigo": codigo,
            "codigo_formatado": planos[0]["codigo_formatado"],
            "parlamentar": {"codigo": planos[0]["codigo_autor"], "nome": planos[0]["parlamentar"],
                            "cargo": planos[0]["cargo_parlamentar"]},
            "ano": min(p["ano"] for p in planos),
            # o valor de cada fonte lado a lado; o portal da prefeitura entra na fase 2
            "valores": [
                {"etapa": "Indicado", "fonte": "transferegov", "valor": indicado},
                {"etapa": "Transferido", "fonte": "transferegov", "valor": transferido},
                {"etapa": "Executado (relatório de gestão)", "fonte": "transferegov",
                 "valor": round(sum(executados), 2) if executados else None,
                 "nota": None if executados else "nenhum relatório de gestão entregue"},
                {"etapa": "Empenhado", "fonte": "prefeitura", "valor": None, "nota": "portal da prefeitura, fase 2"},
                {"etapa": "Pago", "fonte": "prefeitura", "valor": None, "nota": "portal da prefeitura, fase 2"},
            ],
            "planos": planos,
            "transferencias": self._q(f"select * from core.transferencia where id_plano_acao in ({marcadores}) "
                                      "order by data_ob, id_dh, numero_empenho, id_plano_acao", ids),
            "metas": self._q(f"select * from core.meta where id_plano_acao in ({marcadores}) "
                             "order by all", ids),
            "sinais": self._ocorrencias("o.chave like ?", [codigo + "/%"]),
            "fontes": self._fontes(["transferegov"]),
        })

    def parlamentares(self) -> list[dict]:
        return self._limpar(self._q("""select r.codigo_autor as codigo, min(r.parlamentar) as nome,
                                     min(p.cargo) as cargo, min(p.uf) as uf, min(p.link) as link,
                                     min(p.foto) as foto,
                                     count(distinct r.codigo_emenda) as emendas, count(*) as planos,
                                     round(sum(r.valor_indicado), 2) as indicado,
                                     round(sum(r.transferido), 2) as transferido,
                                     min(r.ano) as primeiro_ano, max(r.ano) as ultimo_ano
                                  from core.rastro_plano r left join core.parlamentar p using (codigo_autor)
                                  group by r.codigo_autor order by indicado desc, codigo"""))

    def parlamentar(self, codigo: str) -> dict | None:
        linhas = [p for p in self.parlamentares() if str(p["codigo"]) == str(codigo)]
        if not linhas:
            return None
        emendas = [e for e in self.emendas() if str(e["codigo_autor"]) == str(codigo)]
        codigos = [e["codigo_emenda"] for e in emendas]
        sinais = (self._ocorrencias(" or ".join(["o.chave like ?"] * len(codigos)), [c + "/%" for c in codigos])
                  if codigos else [])
        return self._limpar({**linhas[0], "emendas_lista": emendas, "sinais": sinais,
                        "fontes": self._fontes(["transferegov", "congresso"])})

    def _prefeitura(self) -> int:
        return _prefeitura_do_config()

    def fornecedores(self, limite: int | None = None) -> list[dict]:
        sql = "select * from core.fornecedor order by valor_total desc, id"
        linhas = self._q(sql + (" limit ?" if limite else ""), [limite] if limite else [])
        # o pago pela prefeitura em cada ano (TCE-RS), para a lista ordenar "por pago" num ano (D44)
        pagos: dict[str, dict[str, float]] = {}
        for p in self._q("select ni, ano, pago from core.credor_ano where orgao = ? order by ni, ano",
                         [self._prefeitura()]):
            pagos.setdefault(p["ni"], {})[str(p["ano"])] = p["pago"]
        for f in linhas:
            f["pct_direto"] = _pct_direto(f)
            f["pago_prefeitura"] = pagos.get(f["ni"], {})
        return self._limpar([self._fornecedor_publico(f) for f in linhas])

    def fornecedor(self, fid: str) -> dict | None:
        linhas = self._q("select * from core.fornecedor where id = ?", [fid])
        if not linhas or (self.publico and linhas[0]["pessoa_fisica"]):
            return None
        f = linhas[0]
        f["pct_direto"] = _pct_direto(f)
        contratos = self._q("""select id, compra_id, orgao_nome, unidade, ano, objeto, categoria, modalidade, amparo,
                                  contratacao_direta, emergencial, valor_inicial, valor_global, data_assinatura,
                                  vigencia_fim
                               from core.contrato where fornecedor_ni = ? order by data_assinatura desc, id""",
                            [f["ni"]])
        chaves = [c["id"] for c in contratos] + [c["compra_id"] for c in contratos if c["compra_id"]]
        sinais = self._ocorrencias(f"o.chave in ({','.join('?' * len(chaves))})", chaves) if chaves else []
        # o nome do órgão vem da config (tce_rs.orgaos) quando existe; sem ele, o nome que veio na despesa
        from .config import ente

        nomes = {int(o["codigo"]): o["nome"] for o in (ente().get("tce_rs") or {}).get("orgaos") or []}
        pagos = self._q("""select c.orgao, c.ano, c.pago as valor,
                                  (select min(orgao_nome) from core.despesa d where d.orgao = c.orgao) as nome_tce
                           from core.credor_ano c where c.ni = ?""", [f["ni"]])
        pagos = sorted(({"orgao_nome": nomes.get(p["orgao"], p["nome_tce"]), "ano": p["ano"], "valor": p["valor"]}
                        for p in pagos), key=lambda p: (-p["ano"], p["orgao_nome"]))
        return self._limpar({**f, "contratos_lista": contratos, "pagos": pagos, "sinais": sinais,
                        "fontes": self._fontes(["pncp", "tce"])})

    def contratos(self, q: str | None = None, limite: int = 50) -> list[dict]:
        if q and self.publico:
            # no modo público a busca é só pelo objeto e fora dos contratos de pessoa física: buscar pelo nome
            # (que pode estar no objeto) ou pelo CPF confirmaria quem é a pessoa
            linhas = self._q("""select * from core.contrato where objeto ilike ? and not pessoa_fisica
                                order by valor_global desc, id limit ?""", [f"%{q}%", limite])
        elif q:
            linhas = self._q("""select * from core.contrato
                                where objeto ilike ? or fornecedor_nome ilike ? or fornecedor_ni = ?
                                order by valor_global desc, id limit ?""", [f"%{q}%", f"%{q}%", q, limite])
        else:
            linhas = self._q("select * from core.contrato order by valor_global desc, id limit ?", [limite])
        if self.publico:
            for c in linhas:
                if c["pessoa_fisica"]:
                    c["fornecedor_nome"], c["fornecedor_ni"], c["objeto"] = PESSOA_FISICA, None, OBJETO_OMITIDO
        return self._limpar(linhas)

    def pedidos(self) -> dict:
        """Pedidos dos vereadores à prefeitura (pedidos de providência e indicações), contados por
        vereador, bairro, tema e ano. A tela soma conforme o filtro. Pedido em coautoria conta para
        cada vereador que assina; pedido com dois bairros conta nos dois."""
        referencia = self._q("select data from core.referencia")[0]["data"]
        return self._limpar({
            "total": self._q("select count(*) as n from core.pedido")[0]["n"],
            "temas": [t["tema"] for t in self._q("select tema from core.tema order by ordem")],
            "anos": [a["ano"] for a in self._q("select distinct ano from core.pedido order by ano desc")],
            # os anos passados vêm inteiros do coletor; só o ano da data de referência está em andamento
            "cobertura": [{"ano": a["ano"], "parcial": "corrente" if str(a["ano"]) == referencia[:4] else None,
                           "ate": referencia if str(a["ano"]) == referencia[:4] else None}
                          for a in self._q("select distinct ano from core.pedido order by ano")],
            "por_tema": self._q("select ano, tema, count(*) as pedidos from core.pedido group by all order by all"),
            "por_vereador": self._q("""select v.id, v.nome, v.partido, v.cargo, v.foto, p.ano, p.tema,
                                              count(*) as pedidos
                                       from core.pedido p
                                       join core.pedido_autor a on a.id_pedido = p.id
                                       join core.vereador v on v.id = a.id_vereador
                                       group by all order by all"""),
            "por_bairro": self._q("""select b.id, b.nome, p.ano, p.tema, count(*) as pedidos
                                     from core.pedido p
                                     join core.pedido_bairro pb on pb.id_pedido = p.id
                                     join core.bairro b on b.id = pb.id_bairro
                                     group by all order by all"""),
            "sem_bairro": self._q("""select ano, tema, count(*) as pedidos from core.pedido
                                     where id not in (select id_pedido from core.pedido_bairro)
                                     group by all order by all"""),
            "fontes": self._fontes(["camara"]),
        })

    def fotos(self) -> list[str]:
        """Arquivos de foto que alguma tela usa (os únicos que a API serve e a exportação copia)."""
        return [r["foto"] for r in self._q("""select foto from core.vereador where foto is not null
                                              union select foto from core.parlamentar where foto is not null
                                              order by 1""")]

    def vereador(self, vid: str) -> dict | None:
        linhas = self._q("select * from core.vereador where cast(id as varchar) = ?", [str(vid)])
        if not linhas:
            return None
        pedidos = self._q("""select p.id, p.ano, p.numero, p.especie, p.ementa, p.url, p.tema, p.situacao,
                                p.situacao_data,
                                string_agg(distinct b.nome, ', ' order by b.nome) as bairros
                             from core.pedido p
                             join core.pedido_autor a on a.id_pedido = p.id
                             left join core.pedido_bairro pb on pb.id_pedido = p.id
                             left join core.bairro b on b.id = pb.id_bairro
                             where a.id_vereador = ?
                             group by p.id, p.ano, p.numero, p.especie, p.ementa, p.url, p.tema, p.situacao,
                                      p.situacao_data
                             order by p.ano desc, p.numero desc, p.id""", [linhas[0]["id"]])
        if self.publico:
            for p in pedidos:
                p["ementa"] = limpar_pedido(p["ementa"])
        return self._limpar({**linhas[0], "pedidos": pedidos, "fontes": self._fontes(["camara"])})

    def contas(self) -> dict:
        return self._limpar({
            "limite_pessoal": self._q("select * from core.limite_pessoal order by exercicio desc, periodo desc"),
            "resultado_anual": self._q("select * from core.resultado_anual order by exercicio desc"),
            "areas": self._areas(self._prefeitura()),
            "minimos": self._minimos(),
            "fontes": self._fontes(["siconfi", "tce"]),
        })
