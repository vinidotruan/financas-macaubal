# Macaubal (SP): andamento local

Painel de finanças públicas de Macaubal, adaptado de São Leopoldo pelo roteiro `docs/replicar.md`.
Só trabalho local: nada publicado. Dados da cidade em `config/ente.yaml`.

## Fase 0: cópia de trabalho

- Feito (17/12/2026): clone de `vinidotruan/financas-sl` em `~/studies/financas-macaubal`, envio
  desligado (`git remote set-url --push origin NAO-ENVIAR`), ramo `cidade-macaubal`, `uv sync` e
  `npm install` em `front/`.
- Travou: nada.

## Fase 1: a cidade e as fontes nacionais

- Feito (17/12/2026): `config/ente.yaml` com Macaubal (IBGE 3528106, CNPJ 51848943000100, início
  2021-01-01). `orgaos_pncp` com 2 órgãos, os únicos com unidade no cadastro do PNCP (prefeitura
  2 unidades, Fundo Municipal de Saúde 1, todas em Macaubal); Câmara, fundos de educação,
  assistência e seguridade e as filiais do CNPJ da prefeitura ficam comentados (404, sem unidade).
  Coletas boas: `transferegov` (2 planos de ação, 2021 e 2022, igual à consulta direta na fonte),
  `siconfi` e `congresso`. `uv run pytest` passando e `uv run ruff check .` ok antes do commit.
- `pncp` (concluído às 03:42): 0 contratos e 0 compras; a API respondeu 204 ("sem conteúdo") para
  2024 e 2025, conferido na fonte. `data/raw/pncp` ficou sem dados. O orquestrador (Finanças SL)
  conferiu e fechou a fase; a seção `camara` fica comentada até a fase 3.
- Travou: o agente gratuito parou por limite de uso do modelo na fase anterior; nesta, nada.

## Fase 2: TCE-SP

- Feito (17/12/2026):
  - `config/ente.yaml`: seção `tce_sp` (`municipio: macaubal`, `prefeitura: PREFEITURA MUNICIPAL DE
    MACAUBAL`), sem `tce_rs`.
  - `slf/coletores/tce_sp.py`: um JSON por ano e mês em
    `transparencia.tce.sp.gov.br/api/json/despesas/{municipio}/{ano}/{mes}`, guardado em raw
    imutável na fonte `tce`; ano corrente e anterior baixados de novo, anos mais velhos
    reaproveitados. `slf/coletores/tce.py` escolhe TCE-SP quando existe `tce_sp`.
  - `slf/processar.py`: `_carregar_tce_sp` traduz os eventos para as colunas do TCE-RS
    (Empenhado/Reforço/Anulação -> E, com anulação negativa; Valor Liquidado -> L; Valor Pago -> P,
    mantendo o sinal). Datas dd/mm/aaaa e valores com vírgula são convertidos.
    `id_fornecedor` PF e identificação especial ficam sem documento (código interno não é CPF, D40).
    `ds_funcao` fica nula e o core mostra "Sem função".
  - `slf/consultas.py`: prefeitura e link da fonte `tce` leem `tce_sp` quando presente; fallback do
    nome do órgão em fornecedores.
  - Coleta real de 17/12/2026 (`data/raw/tce/2026-12-17T202029`): 72 meses (2021-01 a 2026-12),
    168.535 linhas, 3 órgãos (Prefeitura, Câmara e Fundo Municipal de Seguridade Social de
    Macaubal). `uv run slf atualizar` montou `data/slf.duckdb` com 168.535 linhas em
    `staging.tce_operacao`; 2 ocorrências de sinal ativas (R03, já existentes).
  - Conferência do critério: pagamento da prefeitura em janeiro de 2025 = R$ 2.167.617,05 no banco
    (`core.despesa_mes`) e a mesma soma no `Valor Pago` da API. O banco tem 320 linhas contra 314 no
    arquivo de janeiro; as 6 extras são correções reais de fevereiro e novembro, com data de janeiro,
    que somam zero.
  - Testes offline em `tests/test_tce_sp.py` com fixtures reais só de PJ em
    `tests/fixtures/tce_sp/` (sem CPF nem nome de pessoa física). `uv run pytest -q` e
    `uv run ruff check .` passando antes do commit.
  - Documentação: D52 em `docs/decisoes.md`; linha de São Paulo em `docs/replicar.md`.
- Limitações conhecidas: o TCE-SP não traz função orçamentária (áreas só "Sem função"), licitação,
  histórico, número de pagamento nem código do credor; nomes de pessoa física vêm sem CPF (código
  interno ignorado).
- Próximo: fase 3 (Câmara de Macaubal: `https://camaramacaubal.sp.gov.br/portal/proposicoes`, sistema
  ainda a confirmar). Nada publicado: painel não acessível publicamente; só local com `uv run slf servir`.
- Travou: nada.
