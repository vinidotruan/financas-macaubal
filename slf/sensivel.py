"""Dados sensíveis: o que nunca aparece e o que o modo público esconde (D40).

Um lugar só para as regras de privacidade do texto que vai para a API e para o site:
- CPF nunca inteiro, em nenhum modo (sem_cpf percorre a resposta toda);
- no modo público, pessoa física (inclui MEI e empresário individual) aparece como "pessoa física", e o
  objeto do contrato dela não aparece (costuma trazer o nome e, às vezes, o endereço);
- no modo público, o texto do pedido perde o contato de quem pediu (nome, telefone, CPF) e o número da
  casa quando fala de uma casa ou de um morador. O endereço do lugar do serviço (a boca de lobo, o buraco)
  fica, porque sem ele o pedido não se entende.

Quem decide se uma pessoa física é MEI é o core.sql (pela forma do nome); aqui só se esconde.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

PESSOA_FISICA = "pessoa física"
NOME_OMITIDO = "[nome omitido]"
CONTATO_OMITIDO = "[contato omitido]"
NUMERO_OMITIDO = "[nº omitido]"
# o objeto do contrato de pessoa física costuma trazer o nome dela, às vezes o endereço
OBJETO_OMITIDO = "objeto omitido (pessoa física)"

# CPF = 11 dígitos seguidos, ou no formato 123.456.789-01, sem letra nem dígito colado (CNPJ tem 14
# dígitos e o código da emenda, 12; ids em hash como "c89673977497c" não são CPF). Aparece no campo
# do fornecedor PF e também no nome de MEI e empresário individual ("FULANO DE TAL 12345678901").
_CPF = re.compile(r"(?<![0-9A-Za-z])(\d{3})\.?(\d{3})\.?(\d{3})-?(\d{2})(?![0-9A-Za-z])")
_CPF_MASCARADO_TEXTO = re.compile(r"\*{3}\.\d{3}\.\d{3}-\*{2}")


def sem_cpf(x):
    """CPF nunca aparece inteiro, em nenhum modo (LGPD)."""
    if isinstance(x, str):
        return _CPF.sub(lambda m: f"***.{m[2]}.{m[3]}-**", x)
    if isinstance(x, dict):
        return {k: sem_cpf(v) for k, v in x.items()}
    if isinstance(x, list):
        return [sem_cpf(v) for v in x]
    return x


def titulo_pessoa_fisica(chave: str) -> str:
    """Título do sinal de contrato com pessoa física: o número do contrato, sem nome nem objeto."""
    return f"{PESSOA_FISICA.capitalize()} · contrato {chave.rsplit('-', 1)[-1]}"


CPF_OMITIDO = "[CPF omitido]"


def sem_documento(x):
    """Para os dados abertos: CPF nenhum, nem mascarado (o do representante da empresa, no texto do
    aditivo, por exemplo). Percorre a estrutura inteira, como sem_cpf."""
    if isinstance(x, str):
        return _CPF_MASCARADO_TEXTO.sub(CPF_OMITIDO, sem_cpf(x))
    if isinstance(x, dict):
        return {k: sem_documento(v) for k, v in x.items()}
    if isinstance(x, list):
        return [sem_documento(v) for v in x]
    return x


# ===== Texto do pedido =====

# "Solicitante: Fulana Exemplo." / "SOLICITANTE: FULANA EXEMPLO- CONTATO: …": o nome vai até o fim da frase
_SOLICITANTE = re.compile(r"\b(solicitante|requerente)(\s*:\s*)[^.;\n–-]+", re.I)
# "Contato: (51) 99999-1234." / "CONTATO:***.456.789-** - BAIRRO": o valor vai até o fim da frase ou um " - "
_CONTATO = re.compile(r"\b(contato|telefone|fone|celular|whatsapp)\s*:\s*.*?(?=\s+-\s|[.;](?:\s|$)|$)", re.I)
# celular com 9 na frente, ou qualquer número com DDD entre parênteses; protocolo e ano não casam
_TELEFONE = re.compile(r"\(\d{2}\)\s?9?\d{4}-?\d{4}(?!\d)|(?<![\d/.-])9\d{4}-\d{4}(?!\d)")
_CPF_MASCARADO = re.compile(r"\*{3}\.\d{3}\.\d{3}-\*{2}")

# o texto fala de uma casa ou de quem mora nela: aí o número do endereço identifica a pessoa. Não contam
# lugar público ("casa de bombas", "Casa do Imigrante", "Casa de Passagem") nem "moradores" no plural,
# que é a comunidade.
_CASA = re.compile(r"\b(casa(?!\s+(?:de\s+bombas|(?-i:d[eoa]s?\s+[A-ZÁÉÍÓÚ])))|resid[eê]ncia|morador|moradora"
                   r"|residente)\b", re.I)
_NUMERO_COM_ROTULO = re.compile(r"\b(?:n[º°;]\.?|nro\.?|n[úu]mero)\s*\d+(?:\.\d{3})*(?![\d/])", re.I)
_CASA_NUMERO = re.compile(r"\b(casa)\s+\d+(?![\d/])", re.I)
# logradouro seguido do número; o nome da rua não tem hífen, então "BR-116" e "RS-240" não casam
_LOGRADOURO_NUMERO = re.compile(
    r"\b((?:Rua|R\.|Avenida|Av\.|Travessa|Tv\.|Estrada|Alameda|Beco|Praça)\s+[^\d,.;:\n-]{1,60}?)(,?\s+)"
    r"(\d+(?:\.\d{3})*)(?![\d/])")


def limpar_pedido(texto: str | None) -> str | None:
    """Texto do pedido como sai no modo público: sem contato de quem pediu nem número da casa de morador."""
    if not texto:
        return texto
    t = _SOLICITANTE.sub(lambda m: f"{m[1]}{m[2]}{NOME_OMITIDO}", texto)
    t = _CONTATO.sub(lambda m: f"{m[1]}: {CONTATO_OMITIDO}", t)
    t = _CPF_MASCARADO.sub(CONTATO_OMITIDO, sem_cpf(t))
    t = _TELEFONE.sub(CONTATO_OMITIDO, t)
    # número de processo judicial e e-mail também não saem (D58)
    t = _EMAIL.sub(CONTATO_OMITIDO, _PROCESSO_ANTIGO.sub(PROCESSO_OMITIDO, _PROCESSO_CNJ.sub(PROCESSO_OMITIDO, t)))
    if _CASA.search(t):
        t = _NUMERO_COM_ROTULO.sub(NUMERO_OMITIDO, t)
        t = _CASA_NUMERO.sub(lambda m: f"{m[1]} {NUMERO_OMITIDO}", t)
        # de novo até parar: "Rua X 5 (Vila Y) 47" tem dois números para a mesma rua
        for _ in range(3):
            antes, t = t, _LOGRADOURO_NUMERO.sub(lambda m: f"{m[1]}{m[2]}{NUMERO_OMITIDO}", t)
            if t == antes:
                break
    return t


# ===== Texto livre das fontes no modo público (D58) =====
# Regra do projeto: no modo público, nenhuma informação pessoal sensível sai, mesmo que a fonte oficial a
# mostre. O texto do objeto de um contrato pode trazer o nome de quem é atendido por um serviço público ou
# por uma ordem judicial, o número de um processo, o nome do dono de um imóvel alugado e o endereço dele.
# Tudo por regra e expressão regular; na dúvida, esconde mais.

PROCESSO_OMITIDO = "[processo omitido]"
ENDERECO_OMITIDO = "[endereço omitido]"
OBJETO_SENSIVEL = ("Objeto omitido no site: cita pessoa atendida ou processo judicial. "
                   "O texto completo está na fonte oficial.")

# número único do CNJ: NNNNNNN-DD.AAAA.J.TR.OOOO (pontos e traço opcionais), com ou sem "/UF"; e o formato
# antigo das comarcas do RS, 001/1.23.0000000-0
_PROCESSO_CNJ = re.compile(r"(?<![\d.])\d{7}-?\d{2}\.?\d{4}\.?\d\.?\d{2}\.?\d{4}(?!\d)(?:\s?/\s?[A-Z]{2}\b)?")
_PROCESSO_ANTIGO = re.compile(r"(?<![\d.])\d{3}/\d\.\d{2}\.\d{7}-\d(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TELEFONE_ROTULO = re.compile(
    r"\b(?:tel(?:efone)?|fone|cel(?:ular)?|whats(?:app)?)\.?\s*:?\s*(?:\(?\d{2}\)?\s*)?9?\d{4}[-\s]?\d{4}(?!\d)",
    re.I)

# o texto fala de alguém atendido por um serviço público ou por uma ordem judicial
_CONTEXTO_PESSOA = re.compile(
    r"acolh(?:imento|ido|ida|idos|idas|er)\b|\babrigo|abrigad|resid[eê]ncia\s+inclusiva|residencial\s+inclusiv"
    r"|\bILPI\b|longa\s+perman[eê]ncia|interna[çc][ãa]o|\binternad|\bpacientes?\b|\bcrian[çc]as?\b"
    r"|\badolescentes?\b|\bmenor(?:es)?\b|medidas?\s+protetiva|alvar[áa]\s+de\s+soltura|a[çc][ãa]o\s+penal"
    r"|(?:decis[ãa]o|determina[çc][ãa]o|ordem|senten[çc]a)\s+judicia[il]|decis[ãa]o\s+do\s+juiz|\bmandado\b"
    r"|\btutela\b|\bcuratela\b|\btutelad|\bcuratelad|\bassistid[oa]s?\b|\bacusad|\bapenad|\bpreso\b|\bpresa\b",
    re.I)
_CONTEXTO_IMOVEL = re.compile(r"\bloca[çc][ãa]o\b|\balugue[lu]|\balugar\b|\blocat[áa]ri|\blocador|\blocad[oa]\b"
                              r"|\bim[óo]vel\b|\bim[óo]veis\b", re.I)

# palavras que, com inicial maiúscula, não indicam nome de pessoa (vocabulário de objeto de contrato e de
# nome de órgão); tudo em minúsculas, sem acento
_NAO_NOME = frozenset("""
a o as os e em de da do das dos no na nos nas ao aos para por com sem sob sobre ate apos entre ou
contrato contratos contratacao contratar aquisicao aquisicoes prestacao servico servicos fornecimento
objeto termo aditivo aditivos processo pregao eletronico presencial dispensa inexigibilidade licitacao
credenciamento chamamento publico edital ata registro precos concorrencia
empresa empresas pessoa pessoas fisica fisicas juridica juridicas especializada especializadas
emergencial emergenciais complementar parcial total global anual mensal
prefeitura municipio municipal municipais secretaria secretarias departamento coordenadoria diretoria
gabinete fundacao hospital centenario unidade unidades posto postos saude educacao assistencia social
desenvolvimento obras urbanismo meio ambiente fazenda administracao planejamento gestao seguranca
transito cultura esporte esportes turismo lazer habitacao mobilidade conselho conselhos tutelar tutelares
camara vereadores vereador comissao comite orgao autarquia instituto instituicao associacao cooperativa
estado estadual federal uniao governo ministerio nacional brasil brasileira brasileiro republica
sao leopoldo rio grande sul rs sl rua avenida travessa estrada praca bairro centro vila jardim parque
lei decreto portaria resolucao instrucao normativa artigo art inciso paragrafo
residencial residencia inclusiva inclusivo acolhimento abrigo abrigos casa lar longa permanencia idosos
idoso idosa crianca criancas adolescente adolescentes menor menores paciente pacientes acolhido acolhida
acolhidos acolhidas familia familias programa projeto plano politica sistema rede atencao basica
protecao especial alta media complexidade usuarios usuario atendimento atendimentos servicos
medicamentos medicamento insumos materiais material equipamentos equipamento veiculos veiculo
alimentacao alimentos refeicoes merenda escolar escola escolas creche creches ensino educacional
locacao aluguel imovel imoveis predio sede terreno area obra reforma manutencao construcao instalacao
fisioterapia consultas exames cirurgias tratamento tratamentos terapia terapias demandas judiciais
judicial judiciais decisao determinacao ordem mandado tutela curatela acao penal alvara soltura medida
medidas protetiva protetivas vara comarca tribunal justica juizo forum ministerio publico
ano anos mes meses dia dias hora horas valor valores conforme termos presente anexo item itens lote lotes
sao paulo porto alegre gravatai macaubal novo hamburgo canoas esteio sapucaia
""".split())

_CONECTORES = frozenset({"de", "da", "do", "das", "dos", "e"})
# palavra com inicial maiúscula (ou sigla/nome todo em maiúsculas) e iniciais soltas ("A. M. O.")
_PALAVRA = re.compile(r"[A-ZÀ-Ú][A-Za-zÀ-úçÇ'’-]*\.?|[a-zà-ú]+|\d+[\w/.-]*|\S")
_INICIAL = re.compile(r"^[A-ZÀ-Ú]\.$")
# o nome da pessoa vem logo depois destas palavras
_GATILHO_NOME = re.compile(
    r"\b(?:acolhid[oa]s?|pacientes?|menor(?:es)?|crian[çc]as?|adolescentes?|assistid[oa]s?|tutelad[oa]s?"
    r"|curatelad[oa]s?|interna(?:do|da|dos|das)|benefici[áa]ri[oa]s?|moradora?|senhora?|sra?\.|sr\.?"
    r"|sr[ªa]\.?|nome\s+de|nomes\s+de|em\s+favor\s+d[eoa]s?|requerente|autor|autora|r[ée]u|apenado|apenada)"
    r"\s+(?:d[eoa]s?\s+)?[A-ZÀ-Ú][A-Za-zÀ-ú]+")


def _sem_acento(p: str) -> str:
    return (p.lower().translate(str.maketrans("áàâãäéèêëíìîïóòôõöúùûüç", "aaaaaeeeeiiiiooooouuuuc")))


def _nome_proprio(p: str) -> bool:
    """Palavra com cara de parte de nome: inicial maiúscula, fora do vocabulário comum, ou inicial solta."""
    if _INICIAL.match(p):
        return True
    limpa = p.rstrip(".")
    return len(limpa) >= 2 and limpa[0].isupper() and _sem_acento(limpa) not in _NAO_NOME and limpa[0].isalpha()


def _maiusculo_corrido(texto: str) -> bool:
    letras = [c for c in texto if c.isalpha()]
    return len(letras) >= 20 and sum(c.isupper() for c in letras) / len(letras) > 0.6


def _nomes_possiveis(texto: str) -> bool:
    """O texto pode conter nome de pessoa: gatilho + palavra com inicial maiúscula, duas ou mais palavras
    de nome seguidas (com "de/da/do/e" no meio), ou iniciais soltas. Texto todo em maiúsculas não deixa
    separar nome de vocabulário: conta como possível nome."""
    if _GATILHO_NOME.search(texto):
        return True
    if _maiusculo_corrido(texto):
        return True
    palavras = [m.group(0) for m in _PALAVRA.finditer(texto)]
    corrida = 0
    pendente = 0  # conectores vistos depois do último nome
    for p in palavras:
        if _nome_proprio(p):
            corrida += 1
            pendente = 0
            if corrida >= 2:
                return True
        elif p.lower() in _CONECTORES and corrida:
            pendente += 1
            if pendente > 1:
                corrida = 0
        else:
            corrida = 0
            pendente = 0
    return False


def contexto_pessoa_atendida(texto: str | None) -> bool:
    """O texto fala de alguém atendido por um serviço público (acolhimento, internação...) ou por uma ordem judicial."""
    return bool(texto) and bool(_CONTEXTO_PESSOA.search(texto))


def objeto_sensivel(texto: str | None) -> bool:
    """O objeto está em contexto de pessoa atendida e pode ter um nome: não pode ir ao site como está."""
    return contexto_pessoa_atendida(texto) and _nomes_possiveis(texto or "")


# dono do imóvel: o nome vem depois destas expressões e vai até uma palavra que o encerra
_DONO = re.compile(
    r"\b(locador[a]?|locadores|propriet[áa]ri[oa]s?|de\s+propriedade\s+d[eoa]s?|propriedade\s+d[eoa]s?"
    r"|pertencente\s+(?:a|ao|à|aos|às)|pertencentes\s+(?:a|ao|à)|de\s+titularidade\s+d[eoa]s?|titular"
    r"|em\s+nome\s+d[eoa]s?|(?:do|da|de)\s+(?:sr|sra|senhor|senhora)\.?|representad[oa]\s+por|pel[oa]\s+Sra?\.?)"
    r"(\s*[:,-]?\s*)", re.I)
_FIM_NOME = frozenset("""cpf cnpj rg inscrito inscrita portador portadora sito sita situado situada localizado
localizada residente domiciliado domiciliada brasileiro brasileira casado casada solteiro solteira para com que onde
na no em a o conforme objeto destinado destinada visando referente""".split())
_LOGRADOURO = re.compile(
    r"\b(?:rua|r\.|avenida|av\.|travessa|tv\.|estrada|alameda|beco|pra[çc]a|rodovia|largo|servid[ãa]o|via)\s+"
    r"[^\d,;\n\[]{1,60}?(?:,\s*|\s+)(?:n[º°o]?\.?\s*)?(?:\d+(?:\.\d{3})*[A-Za-z]?(?:-\d+)?|s/n)\b", re.I)


def _tirar_dono(texto: str) -> str:
    """Troca o nome que vem depois de "locador", "de propriedade de"... por [nome omitido]. O nome é a
    sequência de palavras com inicial maiúscula (ou inicial solta) e conectores, até 7 palavras, que para numa
    vírgula, numa palavra como "CPF" ou "sito" ou numa palavra em minúsculas."""
    saida, pos = [], 0
    for m in _DONO.finditer(texto):
        if m.start() < pos:
            continue
        fim, n, pendente = None, 0, None
        for p in re.finditer(r"\S+", texto[m.end():]):
            palavra = p.group(0).rstrip(",;:")
            limpa = palavra.strip("()")
            if not limpa or n >= 7 or _sem_acento(limpa.rstrip(".")) in _FIM_NOME:
                break
            if _INICIAL.match(limpa) or limpa[0].isupper():
                fim, n, pendente = m.end() + p.start() + len(palavra), n + 1, None
                if palavra != p.group(0):  # vírgula ou ponto e vírgula encerra o nome
                    break
            elif limpa.lower() in _CONECTORES and fim is not None and pendente is None:
                pendente = p.end()
            else:
                break
        if fim is not None:
            saida += [texto[pos:m.end()], NOME_OMITIDO]
            pos = fim
    saida.append(texto[pos:])
    return "".join(saida)


# matrícula do imóvel no Registro de Imóveis: leva ao dono ("matrícula nº 12.345", "matriculado ... sob o n° 12345")
_MATRICULA = re.compile(r"(\bmatr[íi]cula(?:do|da)?\b[^\d\n]{0,60}?)(\d[\d.]*\d|\d)", re.I)


def _tirar_locacao(texto: str) -> str:
    """Imóvel: sem o nome do dono e sem logradouro com número (o bairro pode ficar)."""
    t = _tirar_dono(texto)
    return _LOGRADOURO.sub(ENDERECO_OMITIDO, t)


def _identificadores(texto: str) -> str:
    """CPF, número de processo judicial, e-mail, telefone e número de matrícula saem em qualquer texto."""
    t = sem_documento(texto)
    t = _PROCESSO_CNJ.sub(PROCESSO_OMITIDO, t)
    t = _PROCESSO_ANTIGO.sub(PROCESSO_OMITIDO, t)
    t = _EMAIL.sub(CONTATO_OMITIDO, t)
    t = _TELEFONE_ROTULO.sub(CONTATO_OMITIDO, t)
    # matrícula de imóvel aparece também sem a palavra "imóvel" ("área de matrícula 12.345"): sai sempre
    t = _MATRICULA.sub(lambda m: f"{m[1]}{NUMERO_OMITIDO}", t)
    return _TELEFONE.sub(CONTATO_OMITIDO, t)


def limpar_texto_publico(texto: str | None) -> str | None:
    """Texto livre de uma fonte (objeto de contrato, motivo, descrição) como sai no modo público (D58):
    sem CPF, número de processo judicial, e-mail nem telefone; em locação de imóvel, sem o nome do dono nem
    o endereço; e, se fala de pessoa atendida ou de ordem judicial e pode ter um nome, o texto inteiro é
    trocado por OBJETO_SENSIVEL."""
    if not texto or not isinstance(texto, str):
        return texto
    t = _identificadores(texto)
    if _CONTEXTO_IMOVEL.search(t):
        t = _tirar_locacao(t)
    if objeto_sensivel(t) or objeto_sensivel(texto):
        return OBJETO_SENSIVEL
    return t


# campos de texto livre que vêm de fonte (objeto de contrato, compra, aditivo e meta; título e evidência do
# sinal, que repetem o objeto; motivo de impedimento do plano de ação)
CAMPOS_TEXTO_PUBLICO = frozenset({"objeto", "titulo", "motivo", "motivo_impedimento", "desc_meta", "nome_meta",
                                  "descricao", "resumo", "observacao"})


def limpar_campos_publicos(x, _dentro: bool = False):
    """Percorre a estrutura e passa por limpar_texto_publico o texto dos campos livres (CAMPOS_TEXTO_PUBLICO)
    e tudo o que está dentro de `evidencia`. O texto dos pedidos tem a limpeza própria (limpar_pedido)."""
    if isinstance(x, str):
        return limpar_texto_publico(x) if _dentro else x
    if isinstance(x, dict):
        return {k: limpar_campos_publicos(v, _dentro or k in CAMPOS_TEXTO_PUBLICO or k == "evidencia")
                for k, v in x.items()}
    if isinstance(x, list):
        return [limpar_campos_publicos(v, _dentro) for v in x]
    return x


# ===== Conferência do que vai para o site =====
# Última barreira: varre os arquivos exportados atrás do que as regras acima deveriam ter tirado. O
# relatório vai para o log do GitHub, que é público, então mostra só a forma do trecho (dígitos viram #
# e nomes viram iniciais) e uma chave: o sha1 do texto, usada na lista de falsos positivos liberados.

_CPF_INTEIRO = _CPF
# A raiz do CNPJ do MEI pode vir com pontos, sem separador ou com espaços ("12 345 678 FULANO", do TCE-SP)
# e também no fim do nome, junto com o CNPJ inteiro ou um documento de 9 a 12 dígitos (D56, D57).
_MEI_NOVO = (
    re.compile(r"^\s*\d{2}[ .]?\d{3}[ .]?\d{3}\s+[^\d\s]"),
    re.compile(r"[A-Za-zÀ-ÿ]\s+\d{2}[ .]\d{3}[ .]\d{3}\s*$"),
    re.compile(r"[A-Za-zÀ-ÿ]\s+\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\s*$"),
)
# 11 dígitos no fim já são "CPF inteiro"; aqui ficam os documentos de 9, 10 ou 12 dígitos (RG/título).
_DOCUMENTO_NO_FIM = re.compile(r"[A-Za-zÀ-ÿ]\s+(?:\d{9,10}|\d{12})\s*$")
_ROTULO_CONTATO = re.compile(r"\b(solicitante|requerente|contato|telefone|fone|celular|whatsapp)\s*:(?!\s*\[)", re.I)
_CAMPO_LIVRE = re.compile(r"(?:^|\.|\])(?:" + "|".join(sorted(CAMPOS_TEXTO_PUBLICO)) + r")(?:\[\d+\])?$|\.evidencia\.")
_NUMERO_DE_CASA = (_NUMERO_COM_ROTULO, _CASA_NUMERO, _LOGRADOURO_NUMERO)


@dataclass(frozen=True)
class Achado:
    arquivo: str
    caminho: str
    regra: str
    trecho: str
    chave: str


def _forma(texto: str, ini: int, fim: int) -> str:
    """O trecho em volta do achado sem o dado: dígitos viram # e palavras com maiúscula, iniciais."""
    pedaço = texto[max(0, ini - 40): fim + 40]
    pedaço = re.sub(r"\d", "#", pedaço)
    return re.sub(r"\b([A-ZÀ-Ú])[A-Za-zÀ-ú]+", r"\1.", pedaço)


def _regras(texto: str, caminho: str):
    m = _CPF_INTEIRO.search(texto)
    if m:
        yield "CPF inteiro", m
    m = _CPF_MASCARADO.search(texto)
    if m:
        yield "CPF mascarado", m
    for rx in _MEI_NOVO:
        m = rx.search(texto)
        if m:
            yield "MEI com o nome do dono", m
            break
    m = _DOCUMENTO_NO_FIM.search(texto)
    if m:
        yield "documento de pessoa no fim do nome", m
    m = _ROTULO_CONTATO.search(texto)
    if m:
        yield "contato de quem pediu", m
    m = _TELEFONE.search(texto)
    if m:
        yield "telefone", m
    m = _PROCESSO_CNJ.search(texto) or _PROCESSO_ANTIGO.search(texto)
    if m:
        yield "número de processo judicial", m
    m = _EMAIL.search(texto)
    if m:
        yield "e-mail", m
    # texto livre de fonte que ainda cita pessoa atendida ou ordem judicial e pode ter um nome (D58)
    if _CAMPO_LIVRE.search(caminho) and objeto_sensivel(texto):
        yield "objeto de pessoa atendida ou processo judicial", re.search(r"\S", texto)
    # casa de morador só no texto do pedido, que é onde a limpeza atua; no objeto de contrato de empresa,
    # "a casa a ser locada" é um prédio alugado para serviço público
    if caminho.endswith("ementa") and _CASA.search(texto):
        for rx in _NUMERO_DE_CASA:
            m = rx.search(texto)
            if m:
                yield "número da casa de morador", m
                break


def _textos(dado, caminho: str = ""):
    if isinstance(dado, str):
        yield caminho, dado
    elif isinstance(dado, dict):
        for k, v in dado.items():
            yield from _textos(v, f"{caminho}.{k}" if caminho else k)
    elif isinstance(dado, list):
        for i, v in enumerate(dado):
            yield from _textos(v, f"{caminho}[{i}]")


def _linhas_parquet(arq: Path):
    """Cada texto de um Parquet, com o caminho "[linha].coluna" (como no JSON)."""
    import duckdb

    con = duckdb.connect()
    try:
        cur = con.execute("select * from read_parquet(?)", [str(arq)])
        colunas = [c[0] for c in cur.description]
        for i, linha in enumerate(cur.fetchall()):
            for coluna, valor in zip(colunas, linha, strict=True):
                if isinstance(valor, str):
                    yield f"[{i}].{coluna}", valor
    finally:
        con.close()


SUFIXOS_CONFERIDOS = (".json", ".parquet", ".jsonl", ".csv", ".log", ".txt", ".html")


def _linhas_jsonl(arq: Path):
    """Cada texto de um JSON Lines, com o caminho "[linha].campo"; linha que não é JSON vale como texto."""
    for i, linha in enumerate(arq.read_text(encoding="utf-8", errors="replace").splitlines()):
        if not linha.strip():
            continue
        try:
            dado = json.loads(linha)
        except ValueError:
            yield f"[{i}]", linha
            continue
        yield from _textos(dado, f"[{i}]")


def _linhas_csv(arq: Path):
    """Cada célula de um CSV, com o caminho "[linha].coluna" (a linha conta sem o cabeçalho)."""
    with open(arq, encoding="utf-8", errors="replace", newline="") as f:
        leitor = csv.reader(f)
        cabecalho = next(leitor, [])
        for i, linha in enumerate(leitor):
            for j, valor in enumerate(linha):
                coluna = cabecalho[j] if j < len(cabecalho) and cabecalho[j] else str(j)
                yield f"[{i}].{coluna}", valor


def _linhas_texto(arq: Path):
    """Cada linha de um texto (log, txt, html), com o caminho "[linha]"."""
    for i, linha in enumerate(arq.read_text(encoding="utf-8", errors="replace").splitlines()):
        yield f"[{i}]", linha


def conferir_arquivo(arq: Path, nome: str, liberados: set[str] | frozenset[str] = frozenset()) -> list[Achado]:
    """Os achados de um arquivo (json, parquet, jsonl, csv; o resto lê como texto), menos os liberados.
    `nome` é como o arquivo aparece no relatório."""
    sufixo = arq.suffix.lower()
    if sufixo == ".parquet":
        textos = _linhas_parquet(arq)
    elif sufixo == ".json":
        textos = _textos(json.loads(arq.read_text(encoding="utf-8")))
    elif sufixo == ".jsonl":
        textos = _linhas_jsonl(arq)
    elif sufixo == ".csv":
        textos = _linhas_csv(arq)
    else:
        textos = _linhas_texto(arq)
    achados = []
    for caminho, texto in textos:
        chave = hashlib.sha1(texto.encode("utf-8")).hexdigest()[:12]
        if chave in liberados:
            continue
        for regra, m in _regras(texto, caminho):
            achados.append(Achado(nome, caminho, regra, _forma(texto, m.start(), m.end()), chave))
    return achados


def conferir(pasta: Path, liberados: set[str] | frozenset[str] = frozenset()) -> list[Achado]:
    """Tudo o que parece dado sensível nos arquivos da pasta, menos o que foi liberado pela chave."""
    achados = []
    for arq in sorted(p for p in pasta.rglob("*") if p.is_file() and p.suffix.lower() in SUFIXOS_CONFERIDOS):
        achados += conferir_arquivo(arq, arq.relative_to(pasta).as_posix(), liberados)
    return achados


def ler_liberados(arquivo: Path) -> set[str]:
    """Chaves aprovadas como falso positivo (config/sensivel-liberados.yaml)."""
    if not arquivo.exists():
        return set()
    dado = yaml.safe_load(arquivo.read_text(encoding="utf-8")) or {}
    return {str(item["chave"]) for item in dado.get("liberados") or []}
