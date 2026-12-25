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

## Fase 5: conferência nas fontes, exportação pública, build e revisão visual

- Feito (18/12/2026):
  - Conferência dos números nas fontes ao vivo:
    - Emendas (Transferegov): `GET https://api.transferegov.gestao.gov.br/transferenciasespeciais/plano_acao_especial?cnpj_beneficiario_plano_acao=eq.51848943000100`
      → 200, 2 planos: id 11408 (2021, Renata Abreu, investimento 150.000,00, custeio 0) e id
      19355 (2022, Renata Abreu, investimento 50.000,00, custeio 0); total 200.000,00. Igual a
      `core.plano_acao`/`core.emenda` (2021/37460005 = 150.000,00; 2022/37460003 = 50.000,00) e a
      `site/data/emendas.json` (indicado = transferido = 200.000,00).
    - TCE-SP (janeiro/2025): `GET https://transparencia.tce.sp.gov.br/api/json/despesas/macaubal/2025/1`
      → 200, 1.532 linhas; `Valor Pago` por órgão: Prefeitura 2.167.617,05; Câmara 71.851,75; Fundo
      Municipal de Seguridade Social 400.815,97. Igual a `core.despesa_mes` 2025-01 (516282 =
      2.167.617,05; 247022 = 71.851,75; 400645 = 400.815,97).
    - SICONFI (RGF 3º quadrimestre/2025): `GET https://apidatalake.tesouro.gov.br/ords/siconfi/tt/rgf?an_exercicio=2025&in_periodicidade=Q&nr_periodo=3&co_tipo_demonstrativo=RGF&co_poder=E&id_ente=3528106`
      → 200, 418 itens; RCL 48.047.360,21; RCL ajustada 48.047.360,21; Despesa com Pessoal
      21.237.767,86 (44,2% da RCL ajustada); limites de alerta 48,6% (23.351.017,06), prudencial
      51,3% (24.648.295,78) e máximo 54% (25.945.574,51). Igual a `core.limite_pessoal` 2025/3,
      `site/data/contas.json` e `site/data/inicio.json` (`folha`).
  - Pessoa física (D56 + D57): a revisão independente mostrou que a D56 só cobria a raiz do CNPJ do
    MEI separada por espaços na frente do nome ("12 345 678 FULANO"); 17 pessoas físicas ainda
    saíam como empresa no export público com raiz no fim ("FULANO DE TAL 12.345.678" ou "12 345 678"),
    CNPJ inteiro no fim ou documento de 10 a 12 dígitos não-CPF no fim. A D57 amplia
    `eh_pessoa_fisica` e `_MEI_NOVO` (raiz no fim, CNPJ de 14 dígitos no fim, documento de 9 a 12
    dígitos no fim) e `slf conferir` passa a acusar esses formatos. `uv run slf atualizar`:
    `core.fornecedor` 1.529 linhas (0 PF; eram 1.546 com D56), `core.credor_ano` com 265
    documentos de pessoa física, `core.despesa` com 8.291 linhas/ R$ 34.718.136,58 em PF. Testes
    novos em `tests/test_tce_sp.py` e `tests/test_privacidade.py`; D56 corrigida e D57 em
    `docs/decisoes.md`.
  - Exportação e conferência: `uv run slf exportar --modo publico --saida site/data` →
    `fornecedores 1529, fotos 1, parlamentares 1, raiz 10, rastro 2, vereadores 13`;
    `uv run slf conferir --pasta site/data` → "Nada parece dado sensível em site/data."; os 17 ids
    apontados pela revisão não aparecem no `fornecedores.json`.
  - Build estático: em `front/` com Node v24.15.0 (`.nvmrc`), `npm run build:estatico`
    (`tsc --noEmit && vite build --mode estatico`) ok, 41 módulos, gerando `site/index.html` e
    `site/assets/`. O build esvazia `site/` (`emptyOutDir`): depois dele é preciso rodar
    `uv run slf exportar --modo publico --saida site/data` de novo antes de servir ou conferir.
  - Revisão visual em 360 px (Chrome headless via CDP, viewport 360×740, mobile, `prefers-color-scheme`
    claro e escuro): 20 estados × 2 temas = 40 capturas de página inteira sem rolagem lateral
    (`scrollW = 360`, `overflow = 0` em todos). Os únicos cortes com reticências são 2 nomes longos
    no cartão "Quem mais recebeu" do Início (`ELEKTRO ELETRICIDADES E SER...`,
    `JCEL EMPREENDIMENTOS EM S...`), previstos no CSS `.barras-valor .nome`. Os vazios sempre
    explicam o motivo ("Sem pedidos com bairro.", "Nenhum pedido com bairro identificado.", "Nenhum
    sinal revisado aqui ainda: os sinais só aparecem depois de revisados.", "Sem contrato no PNCP.",
    "Ninguém com esse nome.") e os números nas telas batem com os conferidos nas fontes.
  - Tema: em Fontes, "Claro", "Escuro" e "Do aparelho" trocam `data-theme` e o fundo, persistem no
    `localStorage` após reload e não criam rolagem lateral (conferido com script CDP; o estado
    "sistema" segue o `prefers-color-scheme`).
  - Testes e lint: `uv run pytest -q` → 236 passed após D57 e 271 passed após D58; `uv run ruff check .` → All checks passed!.
  - Nada publicado, sem push.
- Observações de dados de Macaubal (sem mudar desenho; D50/D51):
  1. Contas e Início mostram só "Sem função": o TCE-SP não traz função orçamentária (limitação já
     registrada na Fase 2).
  2. Em Fichas/Fornecedores a ordem padrão "Maior contratado (PNCP)" mostra R$ 0,00 para todos
     porque o PNCP de Macaubal tem 0 contratos; o desempate cai na ordem do id e cada cartão mostra o
     pago no TCE-SP. Comportamento existente, não alterado.
  3. As descrições das regras em Sinais são limitadas a 3 linhas (`.limiar`), mas cada uma é link
     para a regra completa.
  4. As pessoas físicas do TCE-SP saem do ranking de fornecedores com as regras D56/D57; os 17
     casos apontados pela revisão (raiz/CNPJ/documento no fim) saíram do export público.
  5. Nomes terminando em "- ME", "MEI" ou "EPP" (revisão citou 212 nomes "NOME-ME") seguem como
     empresa: não há regra para isso e o sufixo é empresarial, não documento de pessoa.
  6. Em Contas a frase "pagou R$ 46,99 mi em Sem função" fica estranha porque o TCE-SP não traz
     função orçamentária; mantida sem mudar o desenho (D50/D51).
- Travou: nada.

## Depois da fase 5: informação sensível no modo público (D58)

- Feito (19/12/2026): regra do Ruan "esconder toda informação sensível sempre", trazida do original
  (D52 de lá). Objeto com pessoa atendida ou ordem judicial e possível nome sai omitido; processo
  judicial, e-mail, telefone, matrícula, dono e endereço de imóvel saem do texto livre; CPF nenhum no
  público, nem mascarado. `slf conferir` sem achados; pytest e ruff ok.

## Fechamento da madrugada de 20/12/2026: pronto para publicar, sem publicar

- Conferido no estado final (HEAD local com D57 + D58 + preparo de publicação):
  - `uv run slf atualizar` → `core.fornecedor` 1.529 linhas (0 pessoas físicas); `core.credor_ano`
    com 265 documentos de pessoa física; `core.despesa` com 8.291 linhas/ R$ 34.718.136,58 em PF
    (total 57.123 linhas/ R$ 238.272.502,88). Os 17 ids da revisão da Fase 5 seguem fora do export.
  - `npm run build:estatico` (Node v24.15.0) ok; `uv run slf exportar --modo publico --saida
    site/data` → `fornecedores 1529, fotos 1, parlamentares 1, raiz 10, rastro 2, vereadores 13`;
    `uv run slf conferir --pasta site/data` → "Nada parece dado sensível em site/data.".
  - Varredura própria dos 1.555 JSON de `site/data` (1.561 arquivos, 1,77 MB): 0 CPF com checksum
    válido, 0 CPF mascarado, 0 e-mail, 0 número de processo judicial; os trechos de 11 dígitos são
    ids hexadecimais e fatias de sha256 sem checksum de CPF. `sinais.json` está `[]` (os 2 sinais
    locais seguem `novo`; não revisados).
  - `uv run pytest` → 271 passed; `uv run ruff check .` → All checks passed!.
  - Revisão visual refeita com o export final (Chrome headless via CDP, 360×740, claro e escuro):
    15 telas × 2 temas = 30 estados, todos `scrollW = 360`, `overflow = 0`; únicos cortes são os 2
    nomes longos previstos no Início (e textos `sr-only` de acessibilidade, de 1 px).
  - Prints em tamanho real: celular 390×844 e desktop 1440×900 (tema claro, tela inicial), sem
    rolagem lateral (`scrollW = 390` e `1440`, `overflow = 0`).
- Publicação preparada, não executada (D59): alvo `vinidotruan/financas-macaubal` e
  https://vinidotruan.github.io/financas-macaubal/; escopo, privacidade e passos no dia do ok em
  `docs/publicacao-macaubal.md`. Nenhum repositório remoto criado, nenhum push, nenhum workflow
  disparado, nenhuma variável do GitHub alterada. Depende de um ok separado do Ruan.
## Cobertura de privacidade: D55 (CPF do titular em nome de PJ), D57 (raiz/CNPJ/documento no fim do
  nome e regras do `conferir`) e D58 (limpeza do texto livre e CPF nenhum no público), com testes em
  `tests/test_tce_sp.py` e `tests/test_privacidade.py`.

## Publicação de 20/12/2026 com dados revisados de 17/12/2026

- O PNCP falhou na primeira coleta com `CERTIFICATE_VERIFY_FAILED` (hostname mismatch para
  `pncp.gov.br`), sem contorno. O `processar` parou por falta da coleta do PNCP.
- Por decisão do Ruan, o site foi publicado com o export público local conferido (D57/D58),
  reexportado de `data/slf.duckdb` com `data_referencia` 17/12/2026 e versionado em `dados-publicos/`
  (1.529 fornecedores, 0 pessoas físicas; `slf conferir` sem achados). O `publicar.yml` usa esse
  pacote só quando não há `pacote-` no cache; o fluxo automático continua igual quando houver PNCP.
- O Início passou a dizer `dados até 17/12/2026` (`front/src/telas/inicio.tsx`).
- Publicação: repo `vinidotruan/financas-macaubal`, `main` em `eab7735`, Pages por GitHub Actions,
  `PUBLICAR_PAGES=true`, `PUBLICAR_RELEASE` ausente. `publicar` manual run 50626568329 com sucesso;
  o `publicar` automático após o `processar` falho (run 50627287535) também publicou com
  `dados-publicos/`. https://vinidotruan.github.io/financas-macaubal/ responde 200, serve `data/inicio.json` com
  `data_referencia` 17/12/2026 e mostra a linha de data.
- Prints do site publicado: celular 390×844 e desktop 1440×900, sem rolagem lateral (`scrollW`
  igual à largura; `overflow=0`), em
  `/private/var/folders/_w/7xb4yx5s1nq03mm348c9998m0000gn/T/opencode/publicacao20/`.
- Testes e lint locais antes do push: `uv run pytest` → 271 passed; `uv run ruff check .` → ok;
  `npm run build:estatico` ok. O JS publicado não contém `/Users/`, `localhost`, e-mail pessoal ou
  `proton.me`.

## Fontes fora do ar não falham mais o pipeline (D61) · 25/12/2026

- `slf/http.py` classifica `fonte_fora_do_ar` (timeout, transporte/SSL, 429, 5xx); `slf coletar` grava
  `data/coleta-status.json` e sai com 75 quando só houve falha externa, 1 quando há erro real
  (código, dado inválido, 4xx); `slf verificar-fontes` sai com 0/75/1.
- `coleta.yml` troca `continue-on-error` por captura de saída: 75 vira `::warning::` e resumo no job
  (run verde, dados anteriores mantidos); 1 falha o job.
- `processar.yml` ganha o job `portao`: se `verificar-fontes` sair 75, emite aviso e resumo, registra
  `processar.fontes_fora_do_ar`, grava `diagnostico/_processar-pulada` e o job `processar` fica
  `skipped`; erro real segue para o job pesado e falha como antes.
- `publicar.yml` ganha o job `portao`: se o processar foi pulado por fonte fora do ar (mesmo run_id),
  emite aviso e resumo e pula `montar` e `publicar`.
- Conferência local: `uv run pytest` → 294 passed; `uv run ruff check .` → ok; YAML válido; simulação
  dos scripts com `uv` falso nos cenários 75 pulada, 75 parcial, 1 erro real, 0 normal, marcador de
  publicar atual/antigo/ausente. Nenhuma coleta real foi disparada; o teste de ponta a ponta será a
  próxima execução do Actions.
