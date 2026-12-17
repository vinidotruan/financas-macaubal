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
- Falta: `pncp` (coleta em segundo plano, iniciada por volta de 03:19; saída em `data/pncp-coleta.log`).
- Travou: o agente gratuito parou por limite de uso do modelo; o orquestrador (Finanças SL) conferiu
  e fechou a fase. Seção `camara` fica comentada até a fase 3. O TCE-RS não vale para SP: a fase 2
  traz o coletor do TCE-SP (fonte nova, liberada pelo Ruan em 17/12/2026 só para esta cópia local).
