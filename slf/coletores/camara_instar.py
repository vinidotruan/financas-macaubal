"""Câmara de Macaubal-SP, portal Instar (D53).

O portal antigo da Câmara roda Instar Tecnologia, não Legiflow. O JSON de dados abertos do próprio
portal (`/portal/dados-abertos/proposicoes/{ano}`) é incompleto: não traz id, autor nem data, repete
linhas e não permite ligar uma proposição ao seu autor. A listagem HTML paginada
(`/portal/proposicoes`) é a fonte pública completa (561 proposições em 17/12/2026): cada item traz
data-id, tipo, número, data, situação, ementa e autores.

O coletor baixa só páginas `/portal/...` permitidas pelo robots.txt do site (que bloqueia /fotos/,
/arquivos/, /portal/download/, /uploads/, /publicos/ etc.), e guarda o HTML bruto de cada página.
A listagem não traz destinatário nem data de atualização; esses campos ficam nulos e o link aponta
para a página pública de cada proposição. A situação é a que está na listagem, sem data de mudança
(o portal não mostra a data do passo de tramitação). Não há lista oficial de bairros no portal.

Os ids de vereador são os ids públicos do portal (`/portal/vereadores/{id}/{mandato}`). Comissões
têm ids públicos próprios que colidem com os de vereador; como o core usa um único id de autor,
elas ganham ids internos deslocados (`COMISSAO_BASE + id`). Executivo e Mesa Diretora não têm id
numérico no portal e ganham ids internos fixos. Esses ids internos nunca são apresentados como id
da fonte; servem só para ligar `cm_autores` a `cm_parlamentares` e ao cargo no core.
"""
from __future__ import annotations

import html as html_lib
import re
import unicodedata
from datetime import date

from .. import diagnostico
from ..config import ente
from ..http import Cliente
from ..raw import Coleta, ultima_coleta_boa

MANDATOS = (31, 32)
PEDIDOS = ("Pedido de Providência", "Indicação")
ESPECIES = {
    "IND": "Indicação",
    "PL": "Projeto de Lei",
    "MOC": "Moção",
    "REQ": "Requerimento",
    "PRC": "Parecer",
    "PRE": "Projeto de Resolução",
}
COMISSAO_BASE = 9_000_000
EXECUTIVO_ID = 9_100_000
MESA_ID = 9_100_001
EXECUTIVO_NOME = "Executivo"
MESA_NOME = "1ª Mesa Diretora"


def _texto(valor: str | None) -> str:
    if not valor:
        return ""
    sem_tags = re.sub(r"<[^>]+>", " ", valor)
    return " ".join(html_lib.unescape(sem_tags).split())


def _norm(valor: str | None) -> str:
    s = unicodedata.normalize("NFKD", _texto(valor)).encode("ascii", "ignore").decode("ascii")
    return " ".join(s.lower().split())


def _campo(bloco: str, classe: str) -> str:
    m = re.search(rf'<div[^>]*class="[^"]*\b{re.escape(classe)}\b[^"]*"[^>]*>(.*?)</div>',
                  bloco, flags=re.S | re.I)
    return _texto(m.group(1)) if m else ""


def _info(bloco: str, rotulo: str) -> str:
    m = re.search(rf">\s*{re.escape(rotulo)}\s*:\s*</div>\s*<div[^>]*>(.*?)</div>",
                  bloco, flags=re.S | re.I)
    return _texto(m.group(1)) if m else ""


def _data_br(texto: str) -> str | None:
    m = re.match(r"\s*(\d{2})/(\d{2})/(\d{4})", texto or "")
    if not m:
        return None
    dia, mes, ano = map(int, m.groups())
    try:
        return date(ano, mes, dia).isoformat()
    except ValueError:
        return None


def _tipo(texto: str) -> tuple[str | None, str]:
    m = re.match(r"\s*([A-Za-z]+)\s*-\s*(.+)", texto or "")
    if not m:
        return None, (texto or "").strip()
    sigla = m.group(1).upper()
    nome = m.group(2).strip()
    return sigla, ESPECIES.get(sigla, nome)


def _numero_e_ano(numero_txt: str, titulo: str, data_iso: str | None, especie: str) -> tuple[int | None, int | None]:
    """Número inteiro: dígitos iniciais do campo Número (5A/2023 vira 5; 7LEG/2024 vira 7). Quando o
    campo vem '-', tenta o número que o próprio título traz, só para pedidos/indicações (os antigos
    vêm 'INDICAÇÃO Nº 25' sem campo Número). O ano vem do denominador N/ANO quando existe; senão da
    data. Isso evita que o erro de digitação de data de um Parecer (24/10/2002 para 636/2025) mude o
    ano da proposição."""
    numero_txt = (numero_txt or "").strip()
    m_num = re.match(r"\s*(\d+)", numero_txt)
    numero = int(m_num.group(1)) if m_num else None
    if numero is None and especie in PEDIDOS:
        m_tit = re.search(r"\b(\d+)\b", titulo or "")
        numero = int(m_tit.group(1)) if m_tit else None
    m_ano = re.search(r"/\s*(\d{4})\b", numero_txt)
    ano = int(m_ano.group(1)) if m_ano else (int(data_iso[:4]) if data_iso else None)
    return numero, ano


def _autores(bruto: str) -> list[str]:
    if not _texto(bruto) or _texto(bruto) == "-":
        return []
    partes = re.split(r"\(Autor\)", bruto or "", flags=re.I)
    if len(partes) < 2:
        return []
    nomes = []
    for parte in partes[:-1]:
        nome = _texto(parte).strip(" ,;")
        nome = re.sub(r"^[,;]\s*", "", nome).strip()
        if nome and nome != "-":
            nomes.append(nome)
    return nomes


def _ler_bloco(bloco: str, site: str) -> dict:
    tipo = _campo(bloco, "prop_tipo_proposicao")
    sigla, especie = _tipo(tipo)
    titulo = _campo(bloco, "prop_titulo_proposicao")
    descricao = _campo(bloco, "prop_descricao_proposicao")
    data_txt = _info(bloco, "Data")
    data_iso = _data_br(data_txt)
    numero_txt = _info(bloco, "Número")
    situacao = _campo(bloco, "prop_situacao") or _info(bloco, "Situação")
    if not situacao or situacao == "-":
        situacao = None
    id_m = re.search(r'data-id="(\d+)"', bloco)
    pid = int(id_m.group(1))
    numero, ano = _numero_e_ano(numero_txt, titulo, data_iso, especie)
    return {
        "ID": pid,
        "numero": numero,
        "ano": ano,
        "especie": especie,
        "sigla_especie": sigla,
        "ementa": descricao or None,
        "url": f"{site.rstrip('/')}/portal/proposicao/{pid}",
        "destinatario": None,
        "updated_at": None,
        "titulo": titulo or None,
        "data": data_iso,
        "_situacao": situacao,
        "_autores": _autores(_info_html(bloco)),
    }


def _info_html(bloco: str) -> str:
    m = re.search(r">\s*Autor\s*:\s*</div>\s*<div[^>]*>(.*?)</div>", bloco, flags=re.S | re.I)
    return m.group(1) if m else ""


def _ler_proposicoes(html: str, site: str) -> list[dict]:
    saida = []
    for m in re.finditer(
            r'<div class="prop_proposicao" data-id="(\d+)">(.*?)'
            r'(?=<div class="prop_proposicao" data-id=|<!-- Paginação -->|<div class="sw_area_paginacao">|\Z)',
            html, flags=re.S):
        bloco = f'<div class="prop_proposicao" data-id="{m.group(1)}">{m.group(2)}'
        saida.append(_ler_bloco(bloco, site))
    return saida


def _total_paginas(html: str) -> int:
    m = re.search(r'data-total-paginas=["\'](\d+)', html)
    if not m:
        m = re.search(r"Páginas disponíveis:\s*\d+\s+até\s+(\d+)", html)
    return max(1, int(m.group(1))) if m else 1


def _total_declarado(html: str) -> int | None:
    m = re.search(r"([\d.]+)\s+proposi[cç][õo]es encontradas", html, flags=re.I)
    if not m:
        return None
    try:
        return int(m.group(1).replace(".", ""))
    except ValueError:
        return None


def _pagina_url(site: str, pagina: int) -> str:
    base = site.rstrip("/")
    if pagina == 1:
        return f"{base}/portal/proposicoes"
    return f"{base}/portal/proposicoes/{pagina}/" + "/".join(["0"] * 12)


def _ler_vereadores(html: str) -> list[dict]:
    linhas = []
    for m in re.finditer(r'<a\s+href=["\']/portal/vereadores/(\d+)(?:/\d+)?["\'][^>]*>(.*?)</a>',
                         html, flags=re.S | re.I):
        bloco = m.group(2)
        nome = _campo(bloco, "vere_nome_parlamentar_vereador")
        if not nome:
            continue
        partido = _campo(bloco, "vere_nome_partido_vereador").strip("() ")
        cargo = _campo(bloco, "vere_cargo_vereador") or None
        linhas.append({"ID": int(m.group(1)), "nome": nome, "partido": partido or None,
                       "cargo": cargo, "situacao": None})
    return linhas


def _ler_comissoes(html: str) -> list[dict]:
    linhas = []
    for m in re.finditer(r'<a\s+href=["\']/portal/comissoes/(\d+)(?:/mandato/\d+)?["\'][^>]*>(.*?)</a>',
                         html, flags=re.S | re.I):
        nome = re.sub(r"^[-\s]+", "", _campo(m.group(2), "com_nome_comissao")).strip()
        if nome:
            linhas.append({"id": int(m.group(1)), "nome": nome})
    return linhas


def _baixar_texto(cli: Cliente, col: Coleta, url: str, caminho: str) -> str:
    conteudo = cli.get_bytes(url)
    col.salvar_arquivo(caminho, conteudo, url)
    return conteudo.decode("utf-8", errors="replace")


def _avisar(codigo: str, mensagem: str, quantidade: int | None = None) -> None:
    print(f"  camara: {mensagem}")
    try:
        diagnostico.registrar("aviso", codigo, mensagem, fonte="camara", quantidade=quantidade)
    except Exception:  # noqa: BLE001
        pass


def _conferir_volume(proposicoes: list[dict]) -> None:
    pasta = ultima_coleta_boa("camara")
    arq = pasta / "proposicoes.json" if pasta else None
    if not arq or not arq.exists():
        return
    antes = __import__("json").loads(arq.read_text(encoding="utf-8"))
    anos_antes = {p.get("ano") for p in antes if p.get("ano") is not None}
    anos_agora = {p.get("ano") for p in proposicoes if p.get("ano") is not None}
    sumiram = sorted(anos_antes - anos_agora)
    if sumiram or len(proposicoes) < len(antes) / 2:
        raise RuntimeError(f"a Câmara devolveu {len(proposicoes)} proposições (eram {len(antes)}); "
                           f"anos sem nenhuma: {sumiram or 'nenhum'}. Fica a coleta anterior.")


def _autor_resolvido(nome: str, ano: int | None, mapas: dict, comissoes: dict) -> dict | None:
    n = _norm(nome)
    pref = 31 if ano is not None and ano <= 2024 else 32
    for mandato in (pref, *[m for m in MANDATOS if m != pref]):
        r = mapas.get(mandato, {}).get(n)
        if r:
            return {"ID": r["ID"], "nome": r["nome"], "partido": r.get("partido")}
    c = comissoes.get(n)
    if c:
        return {"ID": COMISSAO_BASE + c["id"], "nome": c["nome"], "partido": None}
    if n == _norm(EXECUTIVO_NOME):
        return {"ID": EXECUTIVO_ID, "nome": EXECUTIVO_NOME, "partido": None}
    if n == _norm(MESA_NOME) or n.endswith(_norm("Mesa Diretora")):
        return {"ID": MESA_ID, "nome": MESA_NOME if n == _norm(MESA_NOME) else nome, "partido": None}
    return None


def coletar() -> Coleta | None:
    cfg = ente()
    camara = cfg.get("camara") or {}
    if camara.get("sistema") != "instar" or not camara.get("site"):
        print("  camara: sem configuração de Câmara com Instar em config/ente.yaml, pulando")
        return None
    site = camara["site"].rstrip("/")
    col = Coleta("camara")
    cli = Cliente(pausa=0.3)
    try:
        url1 = _pagina_url(site, 1)
        html1 = _baixar_texto(cli, col, url1, "paginas/proposicoes-01.html")
        total_paginas = _total_paginas(html1)
        declarado = _total_declarado(html1)
        htmls = [(1, html1)]
        for pagina in range(2, total_paginas + 1):
            url = _pagina_url(site, pagina)
            htmls.append((pagina, _baixar_texto(cli, col, url, f"paginas/proposicoes-{pagina:02d}.html")))
        proposicoes = []
        for pagina, html in htmls:
            lote = _ler_proposicoes(html, site)
            print(f"  camara: página {pagina}/{total_paginas}: {len(lote)} proposições")
            proposicoes += lote
        por_id = {}
        for p in proposicoes:
            por_id[p["ID"]] = p
        proposicoes = [por_id[i] for i in sorted(por_id)]
        if not proposicoes:
            raise RuntimeError("a listagem da Câmara veio sem proposições; fica a coleta anterior")
        if declarado is not None and len(proposicoes) != declarado:
            _avisar("camara.instar.volume_listagem",
                    f"a listagem anunciou {declarado} proposições e vieram {len(proposicoes)} ids distintos",
                    abs(declarado - len(proposicoes)))
        _conferir_volume(proposicoes)

        por_mandato = {}
        parlamentares_por_id = {}
        for mandato in MANDATOS:
            url = f"{site}/portal/vereadores/carregar/{mandato}/"
            html = _baixar_texto(cli, col, url, f"mandatos/vereadores-{mandato}.html")
            linhas = _ler_vereadores(html)
            if not linhas:
                raise RuntimeError(f"a página de vereadores do mandato {mandato} veio vazia; fica a coleta anterior")
            por_mandato[mandato] = linhas
            for r in linhas:
                parlamentares_por_id[r["ID"]] = r
        mapas = {m: {_norm(r["nome"]): r for r in linhas} for m, linhas in por_mandato.items()}

        comissoes_linhas = []
        vistos_com = set()
        for caminho, arquivo in (("/portal/comissoes", "comissoes.html"),
                                 ("/portal/comissoes/mandato/31", "comissoes-mandato-31.html")):
            url = f"{site}{caminho}"
            html = _baixar_texto(cli, col, url, arquivo)
            for c in _ler_comissoes(html):
                chave = (c["id"], _norm(c["nome"]))
                if chave not in vistos_com:
                    vistos_com.add(chave)
                    comissoes_linhas.append(c)
        if not comissoes_linhas:
            _avisar("camara.instar.sem_comissoes", "não achei comissões na página da Câmara")
        comissoes_por_nome = {}
        comissoes_por_id = {}
        for c in comissoes_linhas:
            comissoes_por_nome.setdefault(_norm(c["nome"]), c)
            comissoes_por_id.setdefault(c["id"], c)

        ignorados = {}
        for p in proposicoes:
            autores = p.pop("_autores")
            situacao = p.pop("_situacao")
            proponentes = []
            ids_vistos = set()
            for nome in autores:
                autor = _autor_resolvido(nome, p["ano"], mapas, comissoes_por_nome)
                if not autor:
                    ignorados[nome] = ignorados.get(nome, 0) + 1
                    continue
                if autor["ID"] in ids_vistos:
                    continue
                ids_vistos.add(autor["ID"])
                proponentes.append(autor)
            p["proponente"] = proponentes
            p["situacao"] = situacao
        if ignorados:
            total = sum(ignorados.values())
            _avisar("camara.instar.autor_desconhecido",
                    f"{total} menções de autor sem cadastro de vereador, comissão ou Executivo/Mesa no portal: "
                    f"{', '.join(sorted(ignorados))}", total)

        parlamentares = [parlamentares_por_id[i] for i in sorted(parlamentares_por_id)]
        for c in comissoes_por_id.values():
            parlamentares.append({"ID": COMISSAO_BASE + c["id"], "nome": c["nome"], "partido": None,
                                  "cargo": "Comissão", "situacao": None})
        parlamentares.append({"ID": EXECUTIVO_ID, "nome": EXECUTIVO_NOME, "partido": None,
                              "cargo": "Executivo municipal", "situacao": None})
        parlamentares.append({"ID": MESA_ID, "nome": MESA_NOME, "partido": None,
                              "cargo": "Mesa Diretora", "situacao": None})
        parlamentares.sort(key=lambda r: r["ID"])

        hoje = date.today().isoformat()
        tramitacoes = [
            {"id": p["ID"], "nome": p["situacao"], "data": None, "verificado_em": hoje}
            for p in proposicoes if p["especie"] in PEDIDOS and p["situacao"]
        ]

        col.salvar("proposicoes", proposicoes, f"{site}/portal/proposicoes")
        col.salvar("tramitacoes", tramitacoes, f"{site}/portal/proposicoes",
                   {"origem": "situacao da listagem", "data_mudanca": None})
        col.salvar("parlamentares", parlamentares, f"{site}/portal/vereadores")
        col.salvar("bairros", [], f"{site}/portal/proposicoes",
                   {"motivo": "portal sem lista oficial de bairros em dados abertos"})
        col.salvar("proposicao_bairro", [], f"{site}/portal/proposicoes",
                   {"motivo": "portal sem lista oficial de bairros em dados abertos"})
        print(f"  camara: {len(proposicoes)} proposições, {len(tramitacoes)} situações de pedidos, "
              f"{len(parlamentares)} autores no cadastro (sem fotos, sem bairros oficiais)")
        col.concluir()
    finally:
        cli.fechar()
    return col
