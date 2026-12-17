"""Monta o banco: raw -> staging -> core -> testes -> sinais. Escreve num arquivo novo e
só troca pelo atual se os testes passarem, então a API nunca lê um banco pela metade."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

import duckdb
import yaml

from . import diagnostico, sinais
from .config import DB, DB_TMP
from .raw import coletas_fixadas, diferencas, ultima_coleta_boa

# Colunas que o core usa. Se a fonte vier vazia ou sem a coluna, ela é criada como nula.
COLUNAS = {
    "tg_plano_acao_especial": ["id_plano_acao", "codigo_plano_acao", "ano_plano_acao", "situacao_plano_acao",
                               "nome_parlamentar_emenda_plano_acao", "codigo_parlamentar_emenda_plano_acao",
                               "numero_emenda_parlamentar_plano_acao",
                               "codigo_emenda_parlamentar_formatado_plano_acao", "motivo_impedimento_plano_acao",
                               "valor_custeio_plano_acao", "valor_investimento_plano_acao",
                               "codigo_descricao_areas_politicas_publicas_plano_acao"],
    "tg_empenho_especial": ["id_empenho", "id_plano_acao", "numero_empenho", "data_emissao_empenho",
                            "valor_empenho", "situacao_empenho"],
    "tg_documento_habil_especial": ["id_dh", "id_empenho", "valor_dh", "data_emissao_dh"],
    "tg_ordem_pagamento_ordem_bancaria_especial": ["id_op_ob", "id_dh", "numero_ordem_bancaria",
                                                   "data_emissao_ob"],
    "tg_plano_trabalho_especial": ["id_plano_trabalho", "id_plano_acao", "situacao_plano_trabalho",
                                   "data_inicio_execucao_plano_trabalho", "data_fim_execucao_plano_trabalho"],
    "tg_relatorio_gestao_novo_especial": ["id_relatorio_gestao_novo", "id_plano_acao",
                                          "data_e_hora_relatorio_gestao_novo", "tipo_relatorio_gestao_novo",
                                          "valor_executado_relatorio_gestao_novo",
                                          "situacao_relatorio_gestao_novo"],
    "tg_relatorio_gestao_especial": ["id_relatorio_gestao", "id_plano_acao", "situacao_relatorio_gestao"],
    "tg_executor_especial": ["id_executor", "id_plano_acao", "cnpj_executor", "nome_executor", "objeto_executor"],
    "tg_meta_especial": ["id_meta", "id_executor", "nome_meta", "desc_meta"],
    "sc_rgf": ["exercicio", "periodo", "anexo", "coluna", "cod_conta", "conta", "valor"],
    "sc_rreo": ["exercicio", "periodo", "anexo", "coluna", "cod_conta", "conta", "valor"],
}


def _diag(tipo: str, codigo: str, mensagem: str, **campos) -> None:
    """Registra no diagnóstico da execução. O diagnóstico nunca derruba a etapa: se falhar, vira print."""
    try:
        diagnostico.registrar(tipo, codigo, mensagem, **campos)
    except Exception as erro:  # noqa: BLE001
        print(f"  aviso: não registrei {codigo} no diagnóstico ({erro})")


def _pega(d, ks):
    for k in ks:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


# PNCP vem aninhado; achatamos só o que o core usa (o arquivo completo fica no raw).
def _achatar_pncp(nome: str, linhas: list) -> list:
    def g(d, *ks):
        return _pega(d, ks)

    if nome == "contratos":
        return [{
            "id": g(c, "numeroControlePNCP"), "compra_id": g(c, "numeroControlePncpCompra"),
            "orgao_cnpj": g(c, "orgaoEntidade", "cnpj"), "orgao_nome": g(c, "orgaoEntidade", "razaoSocial"),
            "unidade": g(c, "unidadeOrgao", "nomeUnidade"), "ano": g(c, "anoContrato"),
            "sequencial": g(c, "sequencialContrato"), "tipo": g(c, "tipoContrato", "nome"),
            "categoria": g(c, "categoriaProcesso", "nome"), "processo": g(c, "processo"),
            "tipo_pessoa": g(c, "tipoPessoa"), "fornecedor_ni": g(c, "niFornecedor"),
            "fornecedor_nome": g(c, "nomeRazaoSocialFornecedor"), "objeto": g(c, "objetoContrato"),
            "valor_inicial": g(c, "valorInicial"), "valor_global": g(c, "valorGlobal"),
            "data_assinatura": g(c, "dataAssinatura"), "vigencia_inicio": g(c, "dataVigenciaInicio"),
            "vigencia_fim": g(c, "dataVigenciaFim"), "publicado_em": g(c, "dataPublicacaoPncp"),
        } for c in linhas]
    if nome == "compras":
        return [{
            "id": g(c, "numeroControlePNCP"), "orgao_cnpj": g(c, "orgaoEntidade", "cnpj"),
            "ano": g(c, "anoCompra"), "sequencial": g(c, "sequencialCompra"),
            "modalidade": g(c, "modalidadeNome"), "modo_disputa": g(c, "modoDisputaNome"),
            "amparo": g(c, "amparoLegal", "nome"), "objeto": g(c, "objetoCompra"),
            "valor_estimado": g(c, "valorTotalEstimado"), "valor_homologado": g(c, "valorTotalHomologado"),
            "abertura_propostas": g(c, "dataAberturaProposta"),
            "encerramento_propostas": g(c, "dataEncerramentoProposta"),
            "publicado_em": g(c, "dataPublicacaoPncp"), "situacao": g(c, "situacaoCompraNome"),
        } for c in linhas]
    if nome == "termos":
        return [{
            "contrato_id": g(t, "contrato_id"), "tipo": g(t, "tipoTermoContratoNome"),
            "numero": g(t, "numeroTermoContrato"), "sequencial": g(t, "sequencialTermoContrato"),
            "data_assinatura": g(t, "dataAssinatura"), "publicado_em": g(t, "dataPublicacaoPncp"),
            "vigencia_fim": g(t, "dataVigenciaFim"), "prazo_aditado_dias": g(t, "prazoAditadoDias"),
            "qualif_vigencia": g(t, "qualificacaoVigencia"),
            "qualif_acrescimo": g(t, "qualificacaoAcrescimoSupressao"),
            "valor_acrescido": g(t, "valorAcrescido"), "valor_global": g(t, "valorGlobal"),
            "objeto": g(t, "objetoTermoContrato"), "fundamento": g(t, "fundamentoLegal"),
        } for t in linhas]
    return linhas


COLUNAS["pn_contratos"] = list(_achatar_pncp("contratos", [{}])[0].keys())
COLUNAS["pn_compras"] = list(_achatar_pncp("compras", [{}])[0].keys())
COLUNAS["pn_termos"] = list(_achatar_pncp("termos", [{}])[0].keys())


# Câmara: a proposição vem com a lista de proponentes dentro; achatamos em duas tabelas.
def _achatar_camara(nome: str, linhas: list) -> list:
    if nome == "proposicoes":
        return [{
            "id": p.get("ID"), "ano": p.get("ano"), "numero": p.get("numero"), "especie": p.get("especie"),
            "sigla_especie": p.get("sigla_especie"), "ementa": p.get("ementa"), "url": p.get("url"),
            "destinatario": p.get("destinatario"), "atualizado_em": p.get("updated_at"),
        } for p in linhas]
    if nome == "autores":
        return [{"id_proposicao": p.get("ID"), "id_autor": a.get("ID"), "nome": a.get("nome"),
                 "partido": a.get("partido")}
                for p in linhas for a in (p.get("proponente") or []) if isinstance(a, dict)]
    return linhas


COLUNAS["cm_proposicoes"] = list(_achatar_camara("proposicoes", [{}])[0].keys())
COLUNAS["cm_autores"] = ["id_proposicao", "id_autor", "nome", "partido"]
COLUNAS["cm_bairros"] = ["ID", "nome"]
COLUNAS["cm_proposicao_bairro"] = ["id_proposicao", "id_bairro"]
COLUNAS["cm_parlamentares"] = ["ID", "nome", "partido", "cargo", "situacao"]
COLUNAS["cm_tramitacoes"] = ["id", "nome", "data", "verificado_em"]


# Congresso: a Câmara dos Deputados repete o deputado por legislatura e partido; o Senado manda um
# objeto por senador com os mandatos dentro (um mandato vem como objeto, vários como lista).
def _achatar_congresso(nome: str, linhas) -> list:
    if nome in ("deputados", "deputadas"):
        return [{"id": d.get("id"), "nome": d.get("nome"), "uf": d.get("siglaUf"),
                 "legislatura": d.get("idLegislatura")} for d in linhas or []]
    if nome == "senadores":
        lista = _pega(linhas, ["ListaParlamentarLegislatura", "Parlamentares", "Parlamentar"]) or []
        saida = []
        for p in lista if isinstance(lista, list) else [lista]:
            ident = p.get("IdentificacaoParlamentar") or {}
            mandatos = _pega(p, ["Mandatos", "Mandato"]) or []
            mandatos = mandatos if isinstance(mandatos, list) else [mandatos]
            legislaturas = [int(n) for m in mandatos
                            for chave in ("PrimeiraLegislaturaDoMandato", "SegundaLegislaturaDoMandato")
                            if (n := _pega(m, [chave, "NumeroLegislatura"]))]
            saida.append({
                "codigo": ident.get("CodigoParlamentar"), "nome": ident.get("NomeParlamentar"),
                "sexo": ident.get("SexoParlamentar"),
                "uf": ident.get("UfParlamentar") or next((m.get("UfParlamentar") for m in mandatos
                                                          if m.get("UfParlamentar")), None),
                "legislatura": max(legislaturas, default=None), "link": ident.get("UrlPaginaParlamentar"),
            })
        return saida
    return linhas


COLUNAS["cg_deputados"] = ["id", "nome", "uf", "legislatura"]
COLUNAS["cg_deputadas"] = ["id", "nome", "uf", "legislatura"]
COLUNAS["cg_senadores"] = ["codigo", "nome", "sexo", "uf", "legislatura", "link"]

PREFIXO = {"transferegov": "tg", "siconfi": "sc", "pncp": "pn", "camara": "cm", "congresso": "cg"}
ACHATAR = {"pncp": _achatar_pncp, "camara": _achatar_camara, "congresso": _achatar_congresso}
ORIGEM_ARQUIVO = {("camara", "autores"): "proposicoes"}  # tabela de staging que sai de outro arquivo
FONTES = (*PREFIXO, "tce")  # todas as fontes que o processamento lê


def _carregar_tabela(con, tabela: str, arquivo: Path | None, linhas: list | None = None):
    if linhas is None and arquivo is not None:
        linhas = json.loads(arquivo.read_text(encoding="utf-8"))
    linhas = linhas or []
    if linhas:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump(linhas, tmp, ensure_ascii=False)
        con.execute(f"create or replace table staging.{tabela} as select * from "
                    f"read_json('{tmp.name}', format='array', sample_size=-1, "
                    f"maximum_object_size=104857600, union_by_name=true)")
        os.unlink(tmp.name)
    else:
        cols = ", ".join(f'"{c}" varchar' for c in COLUNAS.get(tabela, ["vazio"]))
        con.execute(f"create or replace table staging.{tabela} ({cols})")
    existentes = {r[0] for r in con.execute(
        "select column_name from information_schema.columns where table_schema='staging' and table_name=?",
        [tabela]).fetchall()}
    for c in COLUNAS.get(tabela, []):
        if c not in existentes:
            con.execute(f'alter table staging.{tabela} add column "{c}" varchar')


def carregar_staging(con) -> dict:
    con.execute("create schema if not exists staging")
    origem = {}
    for fonte, prefixo in PREFIXO.items():
        pasta = ultima_coleta_boa(fonte)
        origem[fonte] = pasta.name if pasta else None
        arquivos = {p.stem: p for p in pasta.glob("*.json")} if pasta else {}
        for tabela in [t for t in COLUNAS if t.startswith(prefixo + "_")]:
            nome = tabela[len(prefixo) + 1:]
            arq = arquivos.get(ORIGEM_ARQUIVO.get((fonte, nome), nome))
            if fonte in ACHATAR:
                bruto = json.loads(arq.read_text(encoding="utf-8")) if arq else []
                _carregar_tabela(con, tabela, None, ACHATAR[fonte](nome, bruto))
            else:
                _carregar_tabela(con, tabela, arq)
    _carregar_temas(con)
    _carregar_ente(con)
    _carregar_fotos(con)
    origem["tce"] = _carregar_tce(con)
    _carregar_repasses(con)
    _avisar_coleta_pncp_com_falhas()
    return origem


def _avisar_coleta_pncp_com_falhas() -> None:
    """Se a coleta do PNCP usada tem falhas.json não vazio, avisa: os contratos das compras que falharam
    ficam fora da conta de licitação da R07. Falha aqui vira print: não derruba o processar."""
    try:
        pasta = ultima_coleta_boa("pncp")
        arq = pasta / "falhas.json" if pasta else None
        if not arq or not arq.exists():
            return
        falhas = json.loads(arq.read_text(encoding="utf-8"))
        if not falhas:
            return
        _diag("aviso", "pncp.coleta_com_falhas",
              f"A coleta do PNCP usada ({pasta.name}) tem {len(falhas)} consultas que falharam; os contratos "
              "dessas compras ficam fora da conta de licitação da R07",
              fonte="pncp", passo="staging", quantidade=len(falhas))
    except Exception as erro:  # noqa: BLE001
        print(f"  aviso: não li as falhas da coleta do PNCP ({erro})")


# Colunas do CSV do TCE-RS que entram no staging. O histórico fica de fora: pode trazer nome e CPF.
TCE_COLUNAS = ["tipo_operacao", "dt_operacao", "nr_empenho", "nr_pagamento", "cd_credor", "nm_credor", "tp_pessoa",
               "cnpj_cpf", "vl_empenho", "vl_liquidacao", "vl_pagamento", "ds_funcao", "nome_orgao"]


def _carregar_tce(con) -> str | None:
    """Os dados da última coleta boa do tribunal de contas em staging.tce_operacao. Com a seção
    `tce_sp` no config, lê os JSONs mensais do TCE-SP (D52); com `tce_rs`, os zips do TCE-RS (D44).
    Sem coleta, a tabela vazia."""
    from .config import ente

    if ente().get("tce_sp"):
        return _carregar_tce_sp(con)
    colunas = ", ".join(f'"{c}" varchar' for c in ["orgao_codigo", "ano_arquivo", *TCE_COLUNAS])
    con.execute(f"create or replace table staging.tce_operacao ({colunas})")
    pasta = ultima_coleta_boa("tce")
    if not pasta:
        return None
    lista = ", ".join(f'"{c}"' for c in TCE_COLUNAS)
    for arq in sorted((pasta / "empenhos").glob("*.csv.zip")):
        codigo, ano = arq.name.removesuffix(".csv.zip").split("-")
        with zipfile.ZipFile(arq) as z, tempfile.TemporaryDirectory() as tmp:
            csv = z.extract(z.namelist()[0], tmp)
            con.execute(f"insert into staging.tce_operacao select '{int(codigo)}', '{int(ano)}', {lista} "
                        f"from read_csv('{csv}', header=true, all_varchar=true)")
    return pasta.name


def _carregar_tce_sp(con) -> str | None:
    """Um JSON por mês ({ano}-{mes}.json) da última coleta boa do TCE-SP, traduzido linha a linha para
    as colunas do TCE-RS (tce_sp.traduzir_linha). O mês do arquivo é o `ano_arquivo`."""
    from .coletores import tce_sp

    colunas = ", ".join(f'"{c}" varchar' for c in ["orgao_codigo", "ano_arquivo", *TCE_COLUNAS])
    con.execute(f"create or replace table staging.tce_operacao ({colunas})")
    pasta = ultima_coleta_boa("tce")
    if not pasta:
        return None
    ordem = ["orgao_codigo", "ano_arquivo", *TCE_COLUNAS]
    inserir = f"insert into staging.tce_operacao values ({', '.join('?' * len(ordem))})"
    for arq in sorted(pasta.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].json")):
        ano = int(arq.name[:4])
        linhas = json.loads(arq.read_text(encoding="utf-8"))
        registros = [tce_sp.traduzir_linha(x, ano) for x in linhas]
        if registros:
            con.executemany(inserir, [[r.get(c) for c in ordem] for r in registros])
    return pasta.name


def _carregar_repasses(con):
    dados = yaml.safe_load((Path(__file__).parent / "repasses.yaml").read_text(encoding="utf-8")) or {}
    con.execute("create or replace table staging.repasse_cnpj (cnpj varchar)")
    con.execute("create or replace table staging.repasse_padrao (padrao varchar)")
    for cnpj in dados.get("cnpjs") or []:
        con.execute("insert into staging.repasse_cnpj values (?)", [str(cnpj)])
    for padrao in dados.get("padroes") or []:
        con.execute("insert into staging.repasse_padrao values (?)", [padrao])


def _carregar_fotos(con):
    """Fotos reduzidas em data/fotos (derivadas do raw, refeitas a cada atualizar) e a lista delas em
    staging.fotos, que o core usa para saber quem tem foto. Arquivo que não abre como imagem fica de
    fora. Nome: vereador-{id}.jpg (Câmara municipal), camara-{id}.jpg e senado-{codigo}.jpg (Congresso)."""
    from PIL import Image, ImageOps

    from .config import FOTOS

    shutil.rmtree(FOTOS, ignore_errors=True)
    FOTOS.mkdir(parents=True)
    chaves = []
    pastas = [p for p in (ultima_coleta_boa("camara"), ultima_coleta_boa("congresso")) if p]
    for arq in sorted(a for p in pastas for a in p.glob("fotos/*")):
        chave = arq.stem + ".jpg"
        try:
            with Image.open(arq) as img:
                img = ImageOps.exif_transpose(img).convert("RGB")
                img.thumbnail((160, 160))
                img.save(FOTOS / chave, "JPEG", quality=82, optimize=True)
        except Exception as erro:  # noqa: BLE001 (foto estragada só fica de fora)
            print(f"  aviso: foto {arq.name} não abriu ({type(erro).__name__})")
            _diag("aviso", "processar.foto_nao_abriu",
                  f"A foto {arq.name} não abriu como imagem ({type(erro).__name__}); fica sem foto",
                  fonte=arq.parent.parent.parent.name, passo="staging")
            continue
        chaves.append(chave)
    con.execute("create or replace table staging.fotos (chave varchar)")
    if chaves:
        con.executemany("insert into staging.fotos values (?)", [[c] for c in chaves])


def _carregar_ente(con):
    """A UF da cidade desempata parlamentares com o mesmo nome no cadastro do Congresso."""
    from .config import ente

    cfg = ente()
    con.execute("create or replace table staging.ente (nome varchar, uf varchar, ibge varchar)")
    con.execute("insert into staging.ente values (?, ?, ?)", [cfg.get("nome"), cfg.get("uf"), str(cfg.get("ibge"))])


def _carregar_temas(con):
    """Regras de tema dos pedidos (slf/temas.yaml): configuração versionada, não dado coletado."""
    temas = yaml.safe_load((Path(__file__).parent / "temas.yaml").read_text(encoding="utf-8"))
    con.execute("create or replace table staging.cm_temas (ordem integer, tema varchar, padrao varchar)")
    for i, r in enumerate(temas):
        con.execute("insert into staging.cm_temas values (?, ?, ?)", [i, r["tema"], r["padrao"]])
    # apelidos de bairro (slf/bairros.yaml); o nome oficial de cada bairro entra no core
    apelidos = yaml.safe_load((Path(__file__).parent / "bairros.yaml").read_text(encoding="utf-8")) or {}
    con.execute("create or replace table staging.cm_bairro_apelido (bairro varchar, padrao varchar)")
    for bairro, padroes in apelidos.items():
        for padrao in padroes:
            con.execute("insert into staging.cm_bairro_apelido values (?, ?)", [bairro, padrao])


def _status_fontes(con, origem: dict):
    con.execute("create or replace table core.fonte (fonte varchar, coleta varchar, coletado_em varchar, "
                "arquivos integer, linhas bigint)")
    # cada arquivo bruto usado, com o sha256 do manifest: a proveniência de cada publicação (D43)
    con.execute("create or replace table core.arquivo_coleta (fonte varchar, coleta varchar, arquivo varchar, "
                "url varchar, params json, linhas bigint, bytes bigint, sha256 varchar, coletado_em varchar)")
    for fonte, coleta in origem.items():
        if not coleta:
            con.execute("insert into core.fonte values (?, null, null, 0, 0)", [fonte])
            continue
        pasta = ultima_coleta_boa(fonte)
        texto = (pasta / "manifest.jsonl").read_text(encoding="utf-8")
        itens = [json.loads(linha) for linha in texto.splitlines() if linha]
        con.execute("insert into core.fonte values (?, ?, ?, ?, ?)", [
            fonte, coleta, max(i["coletado_em"] for i in itens) if itens else None,
            len(itens), sum(i.get("linhas") or 0 for i in itens)])
        for i in itens:
            con.execute("insert into core.arquivo_coleta values (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
                fonte, coleta, i["arquivo"], i.get("url"), json.dumps(i.get("params") or {}, ensure_ascii=False),
                i.get("linhas"), i.get("bytes"), i.get("sha256"), i.get("coletado_em")])


TESTES_DUROS = [
    ("plano de ação com id repetido",
     "select count(*) - count(distinct id_plano_acao) from core.plano_acao"),
    ("contrato com id repetido", "select count(*) - count(distinct id) from core.contrato"),
    ("código de emenda fora do padrão de 12 dígitos",
     "select count(*) from core.plano_acao where codigo_emenda is not null "
     "and not regexp_full_match(codigo_emenda, '[0-9]{12}')"),
]
TABELAS_VOLUME = ["plano_acao", "contrato", "compra", "aditivo", "pessoal", "despesa", "pedido"]
# Avisos não barram o banco: mostram o que ficou incompleto para alguém olhar.
AVISOS = [
    ("processar.autor_sem_cadastro", "autor de emenda sem cadastro no Congresso (aparece sem cargo)",
     "select count(*) from core.parlamentar where cargo is null"),
]

# Conversões do core.sql que viraram try_cast: (tabela de staging, coluna, tipo). O que não converte vira
# nulo no core e é contado aqui, por coluna, em vez de parar o banco inteiro.
CONVERSOES: list[tuple[str, str, str]] = [
    ("tg_plano_acao_especial", "id_plano_acao", "bigint"),
    ("tg_plano_acao_especial", "ano_plano_acao", "integer"),
    ("tg_empenho_especial", "id_plano_acao", "bigint"),
    ("tg_relatorio_gestao_novo_especial", "id_plano_acao", "bigint"),
    ("tg_relatorio_gestao_novo_especial", "valor_executado_relatorio_gestao_novo", "double"),
    ("tg_plano_trabalho_especial", "id_plano_acao", "bigint"),
    ("tg_executor_especial", "id_plano_acao", "bigint"),
    ("pn_compras", "ano", "integer"),
    ("pn_compras", "sequencial", "integer"),
    ("pn_compras", "valor_homologado", "double"),
    ("pn_compras", "encerramento_propostas", "timestamp"),
    ("pn_compras", "publicado_em", "timestamp"),
    ("pn_contratos", "ano", "integer"),
    ("pn_contratos", "sequencial", "integer"),
    ("pn_contratos", "publicado_em", "timestamp"),
    ("pn_termos", "publicado_em", "timestamp"),
    ("pn_termos", "prazo_aditado_dias", "integer"),
    ("pn_termos", "valor_acrescido", "double"),
    ("pn_termos", "valor_global", "double"),
    ("tce_operacao", "orgao_codigo", "integer"),
    ("sc_rgf", "exercicio", "integer"),
    ("sc_rgf", "periodo", "integer"),
    ("sc_rreo", "exercicio", "integer"),
    ("sc_rreo", "periodo", "integer"),
    ("cm_proposicoes", "id", "bigint"),
    ("cm_proposicoes", "ano", "integer"),
    ("cm_proposicoes", "numero", "integer"),
    ("cm_proposicoes", "atualizado_em", "timestamp"),
    ("cm_autores", "id_autor", "bigint"),
    ("cm_autores", "id_proposicao", "bigint"),
    ("cm_parlamentares", "ID", "bigint"),
    ("cm_bairros", "ID", "bigint"),
    ("cm_tramitacoes", "id", "bigint"),
    ("cm_proposicao_bairro", "id_proposicao", "bigint"),
    ("cm_proposicao_bairro", "id_bairro", "bigint"),
    ("cg_deputados", "legislatura", "integer"),
    ("cg_deputadas", "legislatura", "integer"),
    ("cg_senadores", "legislatura", "integer"),
]
LIMITE_VALORES = 1000


def _fonte_da_tabela(tabela: str) -> str | None:
    if tabela == "tce_operacao":
        return "tce"
    return next((f for f, pre in PREFIXO.items() if tabela.startswith(pre + "_")), None)


def contar_nao_convertidos(con) -> None:
    """Por coluna de CONVERSOES, conta os valores não nulos que o try_cast do core deixou nulos e registra um
    aviso com o CSV deles. Falha aqui vira print: o diagnóstico não derruba o processar."""
    for tabela, coluna, tipo in CONVERSOES:
        try:
            col = f'"{coluna}"'
            onde = (f"{col} is not null and trim(cast({col} as varchar)) <> '' "
                    f"and try_cast({col} as {tipo}) is null")
            total = con.execute(f"select count(*) from staging.{tabela} where {onde}").fetchone()[0]
            if not total:
                continue
            valores = con.execute(
                f"select cast({col} as varchar) as valor, count(*) as linhas from staging.{tabela} "
                f"where {onde} group by 1 order by 2 desc, 1 limit {LIMITE_VALORES}").fetchall()
            ex = diagnostico.atual()
            arquivo = None
            if ex is not None:
                arquivo = ex.dump_csv(
                    f"valores-que-nao-converteram-{tabela}-{coluna.lower()}",
                    [{"valor": v, "linhas": n} for v, n in valores],
                    descricao=f"Valores de {tabela}.{coluna} que não viraram {tipo} (até {LIMITE_VALORES})")
            _diag("aviso", "processar.valor_nao_converteu",
                  f"{total} valores de {tabela}.{coluna} não viraram {tipo}; ficaram nulos no banco",
                  fonte=_fonte_da_tabela(tabela), passo="core", quantidade=total, arquivo=arquivo)
        except Exception as erro:  # noqa: BLE001
            print(f"  aviso: não contei os valores de {tabela}.{coluna} que não converteram ({erro})")


def testar(con, banco_anterior: Path) -> list[str]:
    falhas = []
    for nome, sql in TESTES_DUROS:
        n = con.execute(sql).fetchone()[0]
        if n:
            falhas.append(f"{nome}: {n}")
    if banco_anterior.exists():
        con.execute(f"attach '{banco_anterior}' as anterior (read_only)")
        for t in TABELAS_VOLUME:
            try:
                antes = con.execute(f"select count(*) from anterior.core.{t}").fetchone()[0]
            except duckdb.Error:
                continue
            agora = con.execute(f"select count(*) from core.{t}").fetchone()[0]
            if antes >= 20 and agora < 0.8 * antes:
                falhas.append(f"core.{t} caiu de {antes} para {agora} linhas (mais de 20%)")
        con.execute("detach anterior")
    return falhas


def _ler_proveniencia(caminho: Path) -> dict[str, str | None]:
    """Para refazer uma publicação (D43): lê o proveniencia.json dela, avisa se o commit é outro e confere
    cada arquivo bruto listado. Qualquer diferença para aqui, antes de abrir o banco novo. Devolve a coleta
    de cada fonte; fonte que a proveniência não lista fica sem coleta, como na publicação."""
    from .consultas import _commit

    try:
        prov = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError) as erro:
        raise SystemExit(f"Não deu para ler a proveniência {caminho}: {erro}") from erro
    esperado, atual = prov.get("commit"), _commit()
    if esperado != atual:
        print(f"  aviso: a proveniência é do commit {esperado or 'desconhecido'} e o código está no "
              f"{atual or 'desconhecido'}; o mesmo resultado só é garantido com o mesmo commit")
    fontes = prov.get("fontes") or []
    if difs := diferencas(fontes):
        raise SystemExit("\n".join([
            f"As coletas da proveniência {caminho} não batem com data/raw; o banco anterior continua valendo:",
            *(f"  - {d}" for d in difs)]))
    coletas = {f["fonte"]: f.get("coleta") for f in fontes}
    for fonte in FONTES:
        if fonte not in coletas:
            print(f"  aviso: a proveniência não lista a fonte {fonte}; ela fica sem coleta")
    print(f"Refazendo a publicação de {prov.get('data_referencia')} com as coletas da proveniência "
          f"(sha256 conferidos)")
    return coletas


def atualizar(forcar: bool = False, proveniencia: Path | None = None, exigir_fontes: bool = False) -> None:
    """Monta o banco com a última coleta boa de cada fonte. Com `proveniencia` (o proveniencia.json de uma
    publicação), refaz aquela publicação: usa de cada fonte a coleta listada nela, depois de conferir o
    sha256 de cada arquivo bruto (D43). Com `exigir_fontes`, fonte sem nenhuma coleta é erro (sai com 1,
    depois de trocar o banco). Tudo roda numa execução de diagnóstico da etapa `processar`."""
    with diagnostico.execucao("processar"):
        if proveniencia is None:
            _montar(forcar, exigir_fontes)
            return
        with coletas_fixadas(_ler_proveniencia(proveniencia)):
            _montar(forcar, exigir_fontes)


def _montar(forcar: bool, exigir_fontes: bool = False) -> None:
    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB_TMP.exists():
        DB_TMP.unlink()
    con = duckdb.connect(str(DB_TMP))
    try:
        origem = carregar_staging(con)
        con.execute("create schema if not exists core")
        sql_core = (Path(__file__).parent / "core.sql").read_text(encoding="utf-8")
        try:
            con.execute(sql_core)
        except duckdb.Error as erro:
            _diag("erro", "processar.core_falhou",
                  f"O core.sql parou; o banco anterior continua valendo ({type(erro).__name__}: {erro})",
                  passo="core")
            raise
        contar_nao_convertidos(con)
        _status_fontes(con, origem)
        # D43: a data de referência é a da coleta mais recente usada, não a de hoje. Processar de novo
        # sobre as mesmas coletas, em outro dia, dá o mesmo resultado. As regras usam hoje() no lugar de
        # current_date.
        con.execute("""create or replace table core.referencia as
                       select coalesce(cast(max(cast(coletado_em as timestamp)) as date), current_date) as data
                       from core.fonte""")
        con.execute("create or replace macro hoje() as (select data from core.referencia)")
        for codigo, nome, sql in AVISOS:
            if n := con.execute(sql).fetchone()[0]:
                print(f"  aviso: {nome}: {n}")
                _diag("aviso", codigo, f"{nome}: {n}", passo="avisos", quantidade=n)
        falhas = testar(con, DB)
        if falhas and not forcar:
            print("Testes falharam; o banco anterior continua valendo:")
            for f in falhas:
                print("  -", f)
                _diag("erro", "processar.teste_falhou", f"{f}; o banco anterior continua valendo", passo="testes")
            con.close()
            DB_TMP.unlink()
            raise SystemExit(1)
        n = sinais.rodar(con, DB)
        print(f"  {n} ocorrências de sinal ativas")
    finally:
        try:
            con.close()
        except Exception:
            pass
    os.replace(DB_TMP, DB)
    print(f"Banco atualizado: {DB}")
    faltam = sorted(f for f, coleta in origem.items() if not coleta)
    if exigir_fontes and faltam:
        for f in faltam:
            _diag("erro", "processar.fonte_sem_coleta",
                  f"A fonte {f} não tem nenhuma coleta; rode a coleta à mão só dessa fonte", fonte=f)
        print(f"Publicação parada: sem nenhuma coleta de {', '.join(faltam)}")
        raise SystemExit(1)
