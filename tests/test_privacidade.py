"""Dados sensíveis: a máscara de CPF e a limpeza do texto dos pedidos, o que pegam e o que não podem estragar."""
import json

import pytest

from slf.sensivel import (
    OBJETO_SENSIVEL,
    conferir,
    limpar_pedido,
    limpar_texto_publico,
    sem_cpf,
    sem_documento,
)


@pytest.mark.parametrize("texto, esperado", [
    ("12345678901", "***.456.789-**"),
    ("FULANO DE TAL 12345678901", "FULANO DE TAL ***.456.789-**"),     # MEI: CPF no fim da razão social
    ("CPF: 123.456.789-01", "CPF: ***.456.789-**"),                     # já pontuado
    ("cpf 12345678901, matrícula 55386", "cpf ***.456.789-**, matrícula 55386"),
])
def test_mascara_cpf(texto, esperado):
    assert sem_cpf(texto) == esperado


@pytest.mark.parametrize("texto", [
    "db68cc6dc89673977497c954df59fce0",   # id de sinal (md5): dígitos colados em letras
    "202642710013",                       # código da emenda, 12 dígitos
    "89814693000160",                     # CNPJ, 14 dígitos
    "89.814.693/0001-60",                 # CNPJ pontuado
    "89814693000160-2-000002/2024",       # número de controle do PNCP
    "R$ 123.456.789,01",                  # valor em reais
    "2026-11-18T22:12:02",
])
def test_nao_mexe_no_que_nao_e_cpf(texto):
    assert sem_cpf(texto) == texto


def test_percorre_a_estrutura_inteira():
    dado = {"a": ["x 12345678901"], "b": {"c": "98765432100"}, "n": 12345678901}
    assert sem_cpf(dado) == {"a": ["x ***.456.789-**"], "b": {"c": "***.654.321-**"}, "n": 12345678901}


def test_sem_documento_nao_deixa_cpf_nem_mascarado():
    assert sem_documento("CPF 123.456.789-01 e 12345678901") == "CPF [CPF omitido] e [CPF omitido]"


# ===== Texto do pedido no modo público =====

@pytest.mark.parametrize("texto, esperado", [
    # contato de quem pediu: nome, telefone e CPF (mesmo mascarado) saem
    ("Conserto. Solicitante: Fulana Exemplo. Contato: (51) 99999-1234.",
     "Conserto. Solicitante: [nome omitido]. Contato: [contato omitido]."),
    ("LIMPEZA- SOLICITANTE: FULANA EXEMPLO- CONTATO:***.456.789-** - BAIRRO CENTRO",
     "LIMPEZA- SOLICITANTE: [nome omitido]- CONTATO: [contato omitido] - BAIRRO CENTRO"),
    ("ligar para 99999-1234 ou (51) 3590-1234", "ligar para [contato omitido] ou [contato omitido]"),
    ("pede retorno ao CPF 123.456.789-01", "pede retorno ao CPF [contato omitido]"),
    # casa de morador: a rua fica, o número sai
    ("em frente da casa da moradora do endereço Rua das Flores 123, bairro Centro",
     "em frente da casa da moradora do endereço Rua das Flores [nº omitido], bairro Centro"),
    ("na Rua Exemplo, número 855, Bairro Santa Teresa. Morador relata que a calçada cedeu.",
     "na Rua Exemplo, [nº omitido], Bairro Santa Teresa. Morador relata que a calçada cedeu."),
    ("Av. Feitoria, 2.231, em frente à residência", "Av. Feitoria, [nº omitido], em frente à residência"),
    ("Rua Exemplo, quadra 46, casa 8, Cohab", "Rua Exemplo, quadra 46, casa [nº omitido], Cohab"),
    ("na Rua Projetada 5 (Santo Augusto) 47, em frente à casa",
     "na Rua Projetada [nº omitido] (Santo Augusto) [nº omitido], em frente à casa"),
    # o protocolo e a rodovia ficam, mesmo quando o texto fala de casa
    ("protocolo nº 2025/10642, na Rua A com a BR-116, em frente à casa nº 12",
     "protocolo nº 2025/10642, na Rua A com a BR-116, em frente à casa [nº omitido]"),
])
def test_limpa_o_pedido(texto, esperado):
    assert limpar_pedido(texto) == esperado


@pytest.mark.parametrize("texto", [
    # endereço do lugar do serviço, sem casa nem morador: fica, sem ele o pedido não se entende
    "boca de lobo na Rua Medianeira numero 469, no bairro Cristo Rei.",
    "lâmpada com mau contato na Rua A, em frente ao nº 81.",   # "contato" sem dois-pontos não é contato
    "conforme o protocolo de solicitação 2026/2183 e Semae 2025099407.",
    "obras previstas para 2024-2025, Lei 5.123/2010.",
    "Solicita ao Secretário de Obras, Sr. Fulano Exemplo, a poda.",  # autoridade no cargo
    "limpeza da casa de bombas da Rua B, 50.",                      # lugar público
    "reforma da Casa do Imigrante, na Rua C, 10.",
    "imóvel na Rua São Paulo, nº 793, para a Casa de Acolhimento Provisório.",
    "os moradores da Rua D, 300, pedem a capina.",                  # moradores = a comunidade
    "",
])
def test_nao_mexe_no_que_nao_e_sensivel(texto):
    assert limpar_pedido(texto) == texto


def test_pedido_sem_texto():
    assert limpar_pedido(None) is None


# ===== Conferência do que vai para o site =====

def _gravar(pasta, nome, dado):
    (pasta / nome).parent.mkdir(parents=True, exist_ok=True)
    (pasta / nome).write_text(json.dumps(dado, ensure_ascii=False), encoding="utf-8")


def _exemplo(pasta):
    _gravar(pasta, "fornecedores.json", [{"nome": "12.345.678 FULANA EXEMPLO"}, {"nome": "BELTRANA 12345678901"},
                                         {"nome": "CONSTRUTORA EXEMPLO SA"}])
    _gravar(pasta, "vereadores/1.json", {"pedidos": [
        {"ementa": "Contato: (51) 99999-1234."},
        {"ementa": "em frente à casa da moradora, Rua A, 12"},
        {"ementa": "Solicitante: Fulana Exemplo."},
        {"ementa": "Solicitante: [nome omitido]. Contato: [contato omitido]."},
        {"ementa": "boca de lobo na Rua B, número 40"}]})
    # aluguel de prédio para serviço público: a casa é da empresa, não de um morador
    _gravar(pasta, "fornecedores/abc.json", {"contratos_lista": [
        {"objeto": "Locação de imóvel. A casa a ser locada está na Rua C, 331, com 150 m2."}]})


def test_conferir_acha_o_que_nao_pode_ir_ao_ar(tmp_path):
    _exemplo(tmp_path)
    achados = conferir(tmp_path)
    assert {(a.arquivo, a.caminho, a.regra) for a in achados} == {
        ("fornecedores.json", "[0].nome", "MEI com o nome do dono"),
        ("fornecedores.json", "[1].nome", "CPF inteiro"),
        ("vereadores/1.json", "pedidos[0].ementa", "contato de quem pediu"),
        ("vereadores/1.json", "pedidos[0].ementa", "telefone"),
        ("vereadores/1.json", "pedidos[1].ementa", "número da casa de morador"),
        ("vereadores/1.json", "pedidos[2].ementa", "contato de quem pediu"),
    }


def test_conferir_acha_mei_com_raiz_separada_por_espacos(tmp_path):
    # o TCE-SP manda a raiz do CNPJ do MEI com espaços: "12 345 678 FULANA EXEMPLO" (D56)
    _gravar(tmp_path, "fornecedores.json", [{"nome": "12 345 678 FULANA EXEMPLO"}])
    achados = conferir(tmp_path)
    assert [(a.arquivo, a.caminho, a.regra) for a in achados] == [
        ("fornecedores.json", "[0].nome", "MEI com o nome do dono")
    ]


@pytest.mark.parametrize("nome, regra", [
    ("FULANA EXEMPLO 12.345.678", "MEI com o nome do dono"),         # raiz no fim com pontos (D57)
    ("FULANA EXEMPLO 12 345 678", "MEI com o nome do dono"),         # raiz no fim com espaços
    ("FULANA EXEMPLO 12345678000190", "MEI com o nome do dono"),     # CNPJ inteiro no fim
    ("FULANA EXEMPLO 12.345.678/0001-90", "MEI com o nome do dono"), # CNPJ inteiro pontuado no fim
    ("FULANA EXEMPLO 1234567890", "documento de pessoa no fim do nome"),
    ("FULANA EXEMPLO 123456789", "documento de pessoa no fim do nome"),
    ("FULANA EXEMPLO 123456789012", "documento de pessoa no fim do nome"),
])
def test_conferir_acha_mei_e_documento_no_fim_do_nome(tmp_path, nome, regra):
    _gravar(tmp_path, "fornecedores.json", [{"nome": nome}])
    achados = conferir(tmp_path)
    assert [(a.arquivo, a.caminho, a.regra) for a in achados] == [
        ("fornecedores.json", "[0].nome", regra)
    ]


def test_conferir_nao_confunde_valor_com_raiz_no_fim(tmp_path):
    _gravar(tmp_path, "resumo.json", {"texto": "Foram pagos R$ 12.345.678"})
    assert conferir(tmp_path) == []


def test_relatorio_da_conferencia_nao_espalha_o_dado(tmp_path):
    # o relatório vai para o log do GitHub, que é público
    _exemplo(tmp_path)
    relatorio = json.dumps([a.__dict__ for a in conferir(tmp_path)], ensure_ascii=False)
    for dado in ("12345678901", "99999-1234", "FULANA", "Fulana", "BELTRANA", "12.345.678"):
        assert dado not in relatorio


def test_liberado_pela_chave_nao_volta(tmp_path):
    _exemplo(tmp_path)
    chave = next(a.chave for a in conferir(tmp_path) if a.regra == "número da casa de morador")
    assert not any(a.regra == "número da casa de morador" for a in conferir(tmp_path, liberados={chave}))


def test_exportacao_publica_passa_na_conferencia(banco, tmp_path):
    from slf.exportar import exportar

    exportar(tmp_path / "publico", "publico")
    assert conferir(tmp_path / "publico") == []
    exportar(tmp_path / "privado", "privado")  # o modo privado mostra o nome com CPF mascarado: a conferência pega
    assert {a.regra for a in conferir(tmp_path / "privado")} >= {"CPF mascarado"}


def test_comando_conferir_falha_quando_acha(tmp_path, capsys):
    from slf import cli

    _exemplo(tmp_path)
    with pytest.raises(SystemExit) as saida:
        cli.main(["conferir", "--pasta", str(tmp_path), "--liberados", str(tmp_path / "nao-existe.yaml")])
    assert saida.value.code == 1
    assert "6 trechos parecem dado sensível" in capsys.readouterr().out
    (tmp_path / "liberados.yaml").write_text("liberados: []\n", encoding="utf-8")
    vazia = tmp_path / "vazia"
    vazia.mkdir()
    with pytest.raises(SystemExit) as saida:
        cli.main(["conferir", "--pasta", str(vazia), "--liberados", str(tmp_path / "liberados.yaml")])
    assert saida.value.code == 0


def test_conferir_le_csv_jsonl_e_log(tmp_path):
    (tmp_path / "d.csv").write_text("doc,obs\nx,ok\ny,CPF 123.456.789-01\n", encoding="utf-8")
    (tmp_path / "e.jsonl").write_text(
        json.dumps({"mensagem": "limpo"}) + "\n" + json.dumps({"mensagem": "cpf 123.456.789-01"}) + "\n",
        encoding="utf-8")
    (tmp_path / "c.log").write_text("tudo certo\nligar para (51) 99999-1234\n", encoding="utf-8")
    (tmp_path / "r.html").write_text("<p>CPF 12345678901</p>\n", encoding="utf-8")
    achados = {(a.arquivo, a.caminho, a.regra) for a in conferir(tmp_path)}
    assert achados == {
        ("d.csv", "[1].obs", "CPF inteiro"),
        ("e.jsonl", "[1].mensagem", "CPF inteiro"),
        ("c.log", "[1]", "telefone"),
        ("r.html", "[0]", "CPF inteiro"),
    }


def test_conferir_arquivo_um_por_vez(tmp_path):
    from slf.sensivel import conferir_arquivo
    arq = tmp_path / "x.txt"
    arq.write_text("nada\nCPF 12345678901\n", encoding="utf-8")
    [a] = conferir_arquivo(arq, "pasta/x.txt")
    assert a.arquivo == "pasta/x.txt" and a.caminho == "[1]"
    assert conferir_arquivo(arq, "pasta/x.txt", {a.chave}) == []


def test_conferir_abre_execucao_e_registra_cada_achado(tmp_path, capsys):
    import sys

    from slf import cli, config
    (tmp_path / "a.json").write_text(json.dumps({"t": "CPF 123.456.789-01"}), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cli.main(["conferir", "--pasta", str(tmp_path), "--liberados", str(tmp_path / "n.yaml")])
    assert e.value.code == 1 and sys.stdout is not None
    pasta = next(config.DIAG.iterdir())
    meta = json.loads((pasta / "execucao.json").read_text())
    assert meta["etapa"] == "conferir" and meta["situacao"] == "falhou"
    [ev] = [json.loads(linha) for linha in (pasta / "eventos.jsonl").read_text().splitlines()]
    assert ev["tipo"] == "erro" and ev["codigo"] == "conferir.dado_sensivel"
    assert ev["mensagem"].startswith("CPF inteiro em a.json t: …") and "123.456.789-01" not in ev["mensagem"]
    assert "123.456.789-01" not in (pasta / "conferir.log").read_text()


# ===== Texto livre das fontes no modo público (D58) =====
# Só exemplos inventados: pessoas "Fulano/Maria Exemplo", "Rua Exemplo 123" e processo 0000000-00.0000.0.00.0000.

PROCESSO = "0000000-00.0000.0.00.0000"


@pytest.mark.parametrize("texto", [
    "Contratação de Residencial Inclusivo para o acolhimento de Fulano Exemplo e Maria Exemplo.",
    f"Residência inclusiva: acolhimento de FULANO EXEMPLO, conforme Ação Penal nº {PROCESSO}/RS.",
    "Serviço de abrigo para a adolescente Maria Exemplo, por medida protetiva.",
    "Fornecimento de medicamento ao paciente Fulano Exemplo por decisão judicial.",
    "Vaga em ILPI para Maria Exemplo da Silva, curatelada.",
    "Cumprimento de Alvará de Soltura em favor de Fulano Exemplo.",
])
def test_objeto_de_pessoa_atendida_com_nome_sai_inteiro_omitido(texto):
    assert limpar_texto_publico(texto) == OBJETO_SENSIVEL


def test_objeto_de_pessoa_atendida_em_maiusculas_sai_omitido():
    # em texto todo em maiúsculas não dá para separar nome de vocabulário: esconde
    texto = "ACOLHIMENTO INSTITUCIONAL DE FULANO EXEMPLO EM RESIDENCIAL INCLUSIVO"
    assert limpar_texto_publico(texto) == OBJETO_SENSIVEL


@pytest.mark.parametrize("texto", [
    "Aquisição de medicamentos para demandas judiciais.",
    "Serviço de acolhimento institucional para crianças e adolescentes, em regime de convênio.",
    "Fisioterapia aos pacientes atendidos na rede pública de saúde, conforme prescrição.",
])
def test_contexto_sem_nome_possivel_fica(texto):
    assert limpar_texto_publico(texto) == texto


@pytest.mark.parametrize("texto", [
    "Contratação de empresa para fornecimento de merenda escolar. Processo nº 123/2024, Pregão 12/2024.",
    "Aquisição de material de escritório para a Secretaria Municipal de Administração.",
    "CONTRATAÇÃO DE EMPRESA ESPECIALIZADA EM LIMPEZA URBANA, CONFORME PREGÃO ELETRÔNICO 12/2024",
    "Contratação de Construtora Exemplo para reforma de escola municipal, valor global R$ 100.000,00.",
])
def test_objeto_normal_de_empresa_nao_muda(texto):
    assert limpar_texto_publico(texto) == texto


@pytest.mark.parametrize("texto, esperado", [
    (f"Taxa referente ao processo nº {PROCESSO}/RS.", "Taxa referente ao processo nº [processo omitido]."),
    (f"Processo {PROCESSO.replace('-', '').replace('.', '')} em andamento", "Processo [processo omitido] em andamento"),
    ("Ver processo 001/1.23.0000000-0 da comarca", "Ver processo [processo omitido] da comarca"),
])
def test_numero_de_processo_judicial_sai(texto, esperado):
    assert limpar_texto_publico(texto) == esperado


def test_locacao_tira_o_nome_do_dono_e_o_endereco():
    t = ("Locação de imóvel de propriedade de Fulano Exemplo da Silva, CPF 123.456.789-01, sito à Rua Exemplo, "
         "nº 123, Bairro Centro, para sede de um serviço municipal.")
    assert limpar_texto_publico(t) == (
        "Locação de imóvel de propriedade de [nome omitido], CPF [CPF omitido], sito à [endereço omitido], "
        "Bairro Centro, para sede de um serviço municipal.")


@pytest.mark.parametrize("texto, esperado", [
    ("Aluguel de imóvel, locadora Maria Exemplo, na Avenida Exemplo 1.234, Centro.",
     "Aluguel de imóvel, locadora [nome omitido], na [endereço omitido], Centro."),
    ("LOCAÇÃO DE IMÓVEL PERTENCENTE A FULANO EXEMPLO, SITO A RUA EXEMPLO 123, BAIRRO CENTRO",
     "LOCAÇÃO DE IMÓVEL PERTENCENTE A [nome omitido], SITO A [endereço omitido], BAIRRO CENTRO"),
    ("Locação de imóvel proprietário: Fulano Exemplo, para o arquivo.",
     "Locação de imóvel proprietário: [nome omitido], para o arquivo."),
])
def test_locacao_variacoes(texto, esperado):
    assert limpar_texto_publico(texto) == esperado


def test_endereco_fora_de_locacao_fica():
    t = "Reforma da quadra na Rua Exemplo 123, Bairro Centro."
    assert limpar_texto_publico(t) == t


def test_email_telefone_e_cpf_saem_de_qualquer_objeto():
    t = "Informações com fulano@exemplo.com.br, fone (51) 99999-1234, CPF 123.456.789-01 e ***.456.789-**."
    saida = limpar_texto_publico(t)
    for dado in ("fulano@", "99999", "123.456", "456.789"):
        assert dado not in saida
    assert saida.count("[contato omitido]") == 2 and saida.count("[CPF omitido]") == 2


def test_limpeza_e_idempotente_e_aceita_vazio():
    for t in (OBJETO_SENSIVEL, "Locação de imóvel de [nome omitido], sito a [endereço omitido]", "", None):
        assert limpar_texto_publico(t) == t


def test_limpar_pedido_tira_processo_e_email():
    assert limpar_pedido(f"Ver processo {PROCESSO} e escrever para fulano@exemplo.com") == (
        "Ver processo [processo omitido] e escrever para [contato omitido]")


def test_consulta_publica_limpa_so_os_campos_livres_e_o_privado_nao_mexe():
    from slf.consultas import Consulta

    dado = {"objeto": f"Acolhimento de Fulano Exemplo, Ação Penal nº {PROCESSO}",
            "contratos": [{"objeto": "Locação de imóvel de propriedade de Fulano Exemplo, sito à Rua Exemplo 123"}],
            "sinal": {"titulo": "Empresa Exemplo · acolhimento de Maria Exemplo",
                      "evidencia": {"motivo": f"proc. {PROCESSO}"}},
            "nome": "Maria Exemplo"}
    publico = Consulta(None, "publico")._limpar(dado)
    assert publico["objeto"] == OBJETO_SENSIVEL
    assert publico["contratos"][0]["objeto"] == (
        "Locação de imóvel de propriedade de [nome omitido], sito à [endereço omitido]")
    assert publico["sinal"]["titulo"] == OBJETO_SENSIVEL
    assert publico["sinal"]["evidencia"]["motivo"] == "proc. [processo omitido]"
    assert publico["nome"] == "Maria Exemplo"  # só os campos de texto livre passam pela limpeza
    assert Consulta(None, "privado")._limpar(dado)["objeto"] == dado["objeto"]


def test_consulta_publica_nao_deixa_cpf_nem_mascarado():
    from slf.consultas import Consulta

    assert Consulta(None, "publico")._limpar({"x": "CPF 12345678901"}) == {"x": "CPF [CPF omitido]"}
    assert Consulta(None, "privado")._limpar({"x": "CPF 12345678901"}) == {"x": "CPF ***.456.789-**"}


def test_contrato_do_banco_sai_limpo_no_modo_publico(banco):
    import duckdb

    from slf.config import DB
    from slf.consultas import Consulta

    con = duckdb.connect(str(DB))
    try:
        for i, objeto in enumerate([
                "Residencial Inclusivo para acolhimento de Fulano Exemplo",
                "Locação de imóvel de propriedade de Fulano Exemplo, sito à Rua Exemplo 123, Bairro Centro",
                "Limpeza urbana"]):
            con.execute("create or replace temp table _c as "
                        "select * from core.contrato where not pessoa_fisica limit 1")
            con.execute("update _c set id = ?, objeto = ?", [f"teste-{i}", objeto])
            con.execute("insert into core.contrato select * from _c")
        publico = {c["id"]: c["objeto"] for c in Consulta(con, "publico").contratos(limite=5000)}
        assert publico["teste-0"] == OBJETO_SENSIVEL
        assert publico["teste-1"] == ("Locação de imóvel de propriedade de [nome omitido], sito à "
                                      "[endereço omitido], Bairro Centro")
        assert publico["teste-2"] == "Limpeza urbana"
        privado = {c["id"]: c["objeto"] for c in Consulta(con, "privado").contratos(limite=5000)}
        assert "Fulano Exemplo" in privado["teste-0"]
    finally:
        con.close()


def test_conferir_acha_processo_email_e_objeto_sensivel_que_sobrou(tmp_path):
    _gravar(tmp_path, "contratos.json", [
        {"objeto": f"Taxa do processo {PROCESSO}/RS"},
        {"objeto": "Contato fulano@exemplo.com para o serviço"},
        {"objeto": "Acolhimento de Fulano Exemplo no residencial"},
        {"objeto": "Aquisição de medicamentos para demandas judiciais"},
        {"objeto": OBJETO_SENSIVEL},
        {"objeto": "Limpeza urbana. Processo nº 123/2024"},
    ])
    achados = {(a.caminho, a.regra) for a in conferir(tmp_path)}
    assert achados == {
        ("[0].objeto", "número de processo judicial"),
        ("[1].objeto", "e-mail"),
        ("[2].objeto", "objeto de pessoa atendida ou processo judicial"),
    }


def test_eh_pessoa_fisica_com_cpf_pontuado_fora_do_padrao_no_fim_do_nome(banco):
    import duckdb

    from slf.config import DB

    con = duckdb.connect(str(DB), read_only=True)
    try:
        def pf(nome):
            return con.execute("select eh_pessoa_fisica('PJ', ?)", [nome]).fetchone()[0]
        assert pf("FULANO EXEMPLO 123456.78901")
        assert pf("FULANO EXEMPLO 123.456.789-01")
        # nesta cópia, CNPJ inteiro no fim do nome conta como pessoa física por precaução (D57)
        assert pf("CONSTRUTORA EXEMPLO SA 22333444000155")
    finally:
        con.close()


@pytest.mark.parametrize("texto", [
    "Locação de imóvel situado na Rua Exemplo, 123, matriculado no Registro de Imóveis sob o n° 45678.",
    "Laudo de avaliação do imóvel de matrícula nº 12.345, no Centro.",
])
def test_imovel_sem_numero_da_matricula(texto):
    from slf.sensivel import limpar_texto_publico
    limpo = limpar_texto_publico(texto)
    assert "45678" not in limpo and "12.345" not in limpo
    assert "[nº omitido]" in limpo


def test_matricula_de_aluno_fora_de_imovel_fica():
    from slf.sensivel import limpar_texto_publico
    texto = "Aquisição de materiais para a Central de Matrículas da Secretaria de Educação."
    assert limpar_texto_publico(texto) == texto


def test_matricula_sem_a_palavra_imovel_tambem_sai():
    from slf.sensivel import limpar_texto_publico
    limpo = limpar_texto_publico("Avaliação da área de matrícula 96.000, localizada entre as ruas A e B.")
    assert "96.000" not in limpo
