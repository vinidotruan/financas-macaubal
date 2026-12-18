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

## Fase 3: Câmara de Macaubal (pedidos)

- Feito (17/12/2026):
  - O portal da Câmara é **Instar** (`https://camaramacaubal.sp.gov.br`), não Legiflow/SAPL. O JSON
    `/portal/dados-abertos/proposicoes/{ano}` é incompleto (sem id, autor ou data, com repetições);
    a fonte é a listagem HTML pública paginada em `/portal/proposicoes` (12 páginas de 50).
  - `slf/coletores/camara_instar.py`: coletor novo (D53). Lê só `/portal/...`, respeitando o
    `robots.txt` (que proíbe `/fotos/`, `/arquivos/`, `/editais/`, `/publicos/`, `/uploads/`,
    `/portal/download/`, `/imgeditor/`). Guarda o HTML bruto de cada página, dos mandatos 31 e 32 e
    das comissões em `data/raw/camara/2026-12-17T221132`. `slf/coletores/camara.py` escolhe o
    coletor por `camara.sistema: instar`; `config/ente.yaml` ganhou a seção da Câmara de Macaubal.
  - Regras: número e ano extraídos do campo Número ou (`-`) do título (só Indicação); autor pelo
    nome com o partido/cargo do mandato do ano da proposição; Autores repetem `Nome (Autor)`;
    comissão usa id interno `9_000_000 + id`, Executivo `9_100_000`, Mesa `9_100_001`; situação é a
    da listagem sem data de mudança (`situacao_data` nula, `verificado_em` = data da coleta).
  - Coleta real: 561 proposições (381 PL, 129 IND, 23 MOC, 22 REQ, 3 PRC, 3 PRE), 12 páginas, 561
    confirmadas no HTML e no total declarado. `uv run slf atualizar` montou `data/slf.duckdb`:
    `core.proposicao` 561, `core.pedido` 129 (25 em 2021, 15 em 2022, 17 em 2023, 5 em 2024, 39 em
    2025, 28 em 2026), `core.pedido_autor` 104 (25 indicações antigas sem autor no portal),
    `core.vereador` 22, `core.bairro` 0. API `/api/pedidos` respondeu 129 com por_tema/por_vereador
    e a aba Pedidos abriu em `uv run slf servir` (servidor local encerrado depois).
  - Limitações: bairros vazios (não há lista oficial no portal); sem data da situação,
    atualização, destinatário, fotos ou detalhe de cada proposição.
  - Testes em `tests/test_camara_instar.py` com fixtures em `tests/fixtures/camara_instar/` e rota
    fake no `tests/conftest.py`; `uv run pytest -q` (226 testes) e `uv run ruff check .` passando.
  - Documentação: D53 em `docs/decisoes.md`; linha de Instar em `docs/replicar.md`.
  - Nada publicado, sem push; fase 4 não iniciada.
- Travou: nada.

## Fase 4: o que é da cidade e não está no `ente.yaml`

- Feito (17/12/2026):
  - `slf/bairros.yaml` esvaziado (`{}`): o portal Instar não tem lista oficial de bairros nem manda
    bairro por API; bairro inventado não entra. `slf/temas.yaml` ficou como está (temas valem para
    qualquer cidade).
  - `slf/repasses.yaml`: CNPJ do instituto de previdência de São Leopoldo (IAPS) trocado pelo do
    Fundo Municipal de Seguridade Social de Macaubal (`16731985000165`, conferido nos fornecedores do
    TCE-SP e na lista de CNPJs de Macaubal), mais o apelido `^FMSS`; removido `^BANRISUL` (banco do
    RS, ausente dos 2.501 nomes de fornecedores do TCE-SP de Macaubal). `uv run slf atualizar` mostrou
    `FMSS-FUNDO MUNIC.SEGURIDADE SOCIAL` e `FUNDO MUNICIPAL DE SEGURIDADE SOCIA` como repasse e
    `core.bairro`/`core.pedido_bairro` com 0 linhas.
  - Textos: `README.md` reescrito para Macaubal (fontes: Transferegov, SICONFI, PNCP, TCE-SP, Câmara
    Instar, Congresso); `pyproject.toml` (`financas-macaubal` e nova descrição), `uv.lock`,
    `front/package.json` e `front/package-lock.json` (`financas-macaubal-front`), título de
    `slf/web/index.html` e topo do `CLAUDE.md`.
  - Telas: `TCE-RS` virou `TCE-SP` em `front/src` (textos e comentários); descrições das fontes em
    `fontes.tsx` deixaram de citar SEMAE e Hospital Centenário; nota de contas por área em
    `contas.tsx` passou a citar Câmara e fundos municipais. Nenhum componente ou desenho mudou.
    `npx tsc --noEmit` (Node 24 do `.nvmrc`) passou.
  - Testes: `tests/test_tce.py::test_padroes_de_repasse_com_nomes_reais` atualizado para os padrões
    e CNPJ de Macaubal (o caso Banrisul saiu porque era só do RS). `uv run pytest -q` (226) e
    `uv run ruff check .` passando.
  - Documentação: D54 em `docs/decisoes.md`. Ficaram como referência histórica/amostra: notas do
    projeto original em `CLAUDE.md`, `docs/superpowers/`, dados sintéticos de `tests/` e o Storybook.
  - Nada publicado, sem push; fase 5 não iniciada.
- Travou: nada.
- Depois da Fase 4 (17/12, orquestrador): D55, CPF do titular no nome de PJ do TCE-SP conta como pessoa física (200 nomes, 10.516 linhas). Busca de lista oficial de bairros pedida pelo Ruan: ainda não feita (limite gratuito).
- Busca de bairros oficiais (17/12, orquestrador, pedido do Ruan):
  - IBGE, malha de bairros do Censo 2022 (`SP_bairros_CD2022`, 2.170 bairros em SP): nenhum de Macaubal (3528106).
  - Câmara (portal Instar, leis e decretos, busca por "bairro", "loteamento", "jardim", "perímetro urbano", "denomina"):
    não há lei com a lista de bairros. Leis isoladas dão nome a Santos Reis, Jardim Buissa 1, 2 e 3 (lei 10/1988 e
    ato de 2026), Jardim das Palmeiras, Jardim do Sol, Jardim São Paulo, Jardim Florença, Conjunto Habitacional
    Nova Era e Conjunto Habitacional N. S. Aparecida. Lista parcial, sem Centro e sem geometria.
  - Medida nos 129 pedidos: (a) regra atual (nome logo depois de "bairro"): 1 pedido; (b) nome em qualquer parte da
    ementa: 13, dos quais ~4 são falsos (Rua Carmo Buissa, Vicinal Labib Buissa); ~9 reais (7%).
  - Nada mudou no código; `slf/bairros.yaml` segue vazio até o Ruan decidir.
