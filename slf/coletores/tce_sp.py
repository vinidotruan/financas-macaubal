"""TCE-SP, dados abertos: despesas por órgão, mês e evento (D52).

Uma chamada por ano e mês: `api/json/despesas/{municipio}/{ano}/{mes}` devolve a lista de linhas de
despesa do município naquele mês. O TCE-SP não numera os órgãos como o TCE-RS: o órgão vem pelo nome
(`orgao`), e aqui ganha um código inteiro estável derivado do próprio nome (`codigo_orgao`), o mesmo
que `consultas._prefeitura` usa para achar a prefeitura configurada em `tce_sp.prefeitura`.

O ano corrente e o anterior são baixados de novo a cada coleta (o município manda os meses com atraso);
os anos mais velhos vêm da coleta boa anterior quando já estão lá. Mês sem despesa vem como lista
vazia `[]` e é guardado assim mesmo; a coleta só fecha com `_OK` quando todos os meses pedidos foram
baixados ou reaproveitados.
"""
from __future__ import annotations

import json
import unicodedata
import zlib
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from ..config import ente
from ..http import Cliente
from ..raw import Coleta, ultima_coleta_boa

URL = "https://transparencia.tce.sp.gov.br/api/json/despesas/{municipio}/{ano}/{mes}"

# evento do TCE-SP -> (tipo_operacao do TCE-RS, coluna de valor, inverter o sinal?)
# O TCE-SP já manda valores negativos em "Valor Liquidado" e "Valor Pago" quando há estorno; esses
# mantêm o sinal da fonte. "Anulação" é a anulação do empenho e entra negativa em vl_empenho, como o
# estorno do TCE-RS entra negativo (D44, D52). "Reforço" é o empenho reforçado, positivo em E.
EVENTOS = {
    "empenhado": ("E", "vl_empenho", False),
    "reforco": ("E", "vl_empenho", False),
    "anulacao": ("E", "vl_empenho", True),
    "valor liquidado": ("L", "vl_liquidacao", False),
    "valor pago": ("P", "vl_pagamento", False),
}


def _sem_acento(texto) -> str:
    s = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(s.lower().split())


def codigo_orgao(nome) -> int:
    """Código inteiro estável para o órgão do TCE-SP, que só vem pelo nome. Seis dígitos."""
    return 100000 + zlib.crc32(_sem_acento(nome).upper().encode("utf-8")) % 900000


def converter_valor(texto) -> Decimal | None:
    """'53.529,73' -> Decimal('53529.73'); '-50000,00' -> Decimal('-50000.00'). Texto vazio, None."""
    if texto is None:
        return None
    s = str(texto).strip().replace(" ", "")
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation as erro:
        raise ValueError(f"valor do TCE-SP não convertido: {texto!r}") from erro


def converter_data(texto) -> str | None:
    """'07/01/2025' -> '2025-01-07'. Texto vazio, None."""
    if texto is None or not str(texto).strip():
        return None
    try:
        return datetime.strptime(str(texto).strip(), "%d/%m/%Y").date().isoformat()
    except ValueError as erro:
        raise ValueError(f"data do TCE-SP não convertida: {texto!r}") from erro


def ler_documento(id_fornecedor) -> tuple[str, str | None]:
    """Separa o tipo (PF/PJ) e o documento da coluna `id_fornecedor`.

    'CNPJ - PESSOA JURÍDICA - 03892051000163' -> ('PJ', '03892051000163')
    'PESSOA FÍSICA - 333758' -> ('PF', None): o número é só um código interno da pessoa, não é CPF;
    não entra em cnpj_cpf nem vira id de credor (D40, D52).
    """
    texto = str(id_fornecedor or "").strip()
    partes = [p.strip() for p in texto.split(" - ")]
    tipo = _sem_acento(partes[0]) if partes else ""
    if tipo.startswith("pessoa fisica"):
        return "PF", None
    digitos = "".join(ch for ch in (partes[-1] if partes else "") if ch.isdigit())
    if tipo == "cnpj" or "pessoa juridica" in tipo:
        return "PJ", digitos or None
    if "identificacao especial" in tipo:
        # "SEM CPF/CNPJ": o número é código, não documento. Traz folha de pagamento, instituições e
        # pessoas sem CPF; fica sem documento (não vira credor) e como pessoa física por precaução,
        # porque parte das linhas é nome de gente (D40, D52).
        return "PF", None
    if digitos:
        return "PJ", digitos
    return "PJ", None


def traduzir_linha(linha: dict, ano_arquivo: int) -> dict:
    """Uma linha crua do TCE-SP nas colunas de `staging.tce_operacao` (formato do TCE-RS, D44)."""
    evento = _sem_acento(linha.get("evento"))
    if evento not in EVENTOS:
        raise ValueError(f"evento do TCE-SP desconhecido: {linha.get('evento')!r}")
    tipo, coluna_valor, inverter = EVENTOS[evento]
    valor = converter_valor(linha.get("vl_despesa"))
    if inverter and valor is not None:
        valor = -abs(valor)
    tp_pessoa, documento = ler_documento(linha.get("id_fornecedor"))
    registro = {
        "orgao_codigo": str(codigo_orgao(linha.get("orgao"))),
        "ano_arquivo": str(int(ano_arquivo)),
        "tipo_operacao": tipo,
        "dt_operacao": converter_data(linha.get("dt_emissao_despesa")),
        "nr_empenho": linha.get("nr_empenho"),
        "nr_pagamento": None,   # o TCE-SP não manda
        "cd_credor": None,      # o TCE-SP não manda
        "nm_credor": linha.get("nm_fornecedor"),
        "tp_pessoa": tp_pessoa,
        "cnpj_cpf": documento,
        "vl_empenho": None,
        "vl_liquidacao": None,
        "vl_pagamento": None,
        "ds_funcao": None,      # o TCE-SP não manda a função do orçamento
        "nome_orgao": linha.get("orgao"),
    }
    if valor is not None and coluna_valor:
        registro[coluna_valor] = format(valor, "f")
    return registro


def coletar() -> Coleta:
    cfg = ente()
    sp = cfg.get("tce_sp") or {}
    municipio = str(sp.get("municipio") or "").strip().lower()
    if not municipio:
        raise ValueError("config/ente.yaml: tce_sp sem o campo municipio")
    if not str(sp.get("prefeitura") or "").strip():
        raise ValueError("config/ente.yaml: tce_sp sem o campo prefeitura")
    hoje = date.today()
    anterior = ultima_coleta_boa("tce")
    col = Coleta("tce")
    cli = Cliente(pausa=0.4, timeout=120)
    baixados = reaproveitados = linhas = 0
    try:
        for ano in range(cfg["inicio"].year, hoje.year + 1):
            ultimo_mes = hoje.month if ano == hoje.year else 12
            baixados_ano = reaproveitados_ano = linhas_ano = 0
            for mes in range(1, ultimo_mes + 1):
                nome = f"{ano}-{mes:02d}"
                url = URL.format(municipio=municipio, ano=ano, mes=mes)
                velho = anterior / f"{nome}.json" if (anterior and ano < hoje.year - 1) else None
                dados = None
                if velho is not None and velho.exists():
                    try:
                        dados = json.loads(velho.read_text(encoding="utf-8"))
                    except ValueError:
                        dados = None
                    if isinstance(dados, list):
                        reaproveitados_ano += 1
                if dados is None:
                    dados = cli.get_json(url)
                    if dados is None:   # 204: mês sem despesa
                        dados = []
                    if not isinstance(dados, list):
                        raise ValueError(f"o TCE-SP devolveu algo que não é lista em {url}")
                    baixados_ano += 1
                col.salvar(nome, dados, url)
                linhas_ano += len(dados)
            baixados += baixados_ano
            reaproveitados += reaproveitados_ano
            linhas += linhas_ano
            print(f"  tce_sp: {ano}: {baixados_ano} meses baixados, {reaproveitados_ano} reaproveitados, "
                  f"{linhas_ano} linhas")
        print(f"  tce_sp: {linhas} linhas em {baixados} meses baixados e {reaproveitados} reaproveitados")
        col.concluir()
    finally:
        cli.fechar()
    return col
