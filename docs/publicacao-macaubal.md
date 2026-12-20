# Publicação de Macaubal

**Estado em 20/12/2026.** O repositório público `vinidotruan/financas-macaubal` foi criado e o
GitHub Pages está ligado em https://vinidotruan.github.io/financas-macaubal/. A primeira coleta não
trouxe o PNCP (certificado com hostname inválido para `pncp.gov.br`); o site foi publicado com o
pacote público revisado de 17/12/2026 versionado em `dados-publicos/` e mostra no Início
"dados até 17/12/2026". O `publicar.yml` usa o cache `pacote-` quando o `processar` voltar a
exportar; sem cache, usa `dados-publicos/`. Nada de certificado foi contornado. Detalhes na D60.

## Escopo exato

- **Repositório:** `vinidotruan/financas-macaubal`, público, ramo padrão `main`. O ramo local hoje é
  `cidade-macaubal`; no dia do ok, o conteúdo vai para `main` (por exemplo
  `git push <remote-novo> HEAD:main`), sem alterar o remoto `origin` atual, que continua com
  `pushurl = NAO-ENVIAR`.
- **Endereço final:** https://vinidotruan.github.io/financas-macaubal/ (GitHub Pages, raiz do
  projeto; o build usa `base: './'` e já funciona em subpasta).
- **O que fica público:**
  - o painel estático (HTML, CSS, JS e fontes empacotadas) de `site/`;
  - os dados públicos de `site/data/`: `inicio.json`, `emendas.json`, `pedidos.json`,
    `fornecedores.json` e uma ficha por fornecedor em `fornecedores/`, `parlamentares.json` e uma
    ficha por parlamentar em `parlamentares/`, `vereadores/`, `rastro/`, `contas.json`, `fontes.json`,
    `regras.json`, `sinais.json` (hoje `[]`, porque os 2 sinais existentes ainda estão como `novo` e
    não revisados), `proveniencia.json`, fotos oficiais de pessoas públicas em `fotos/`;
  - o design system (Storybook) em `/storybook/`;
  - a página de diagnóstico das execuções em `/data/diagnostico/` (eventos e log das esteiras, sem
    dados pessoais sensíveis; passa pela barreira de conferência).
- **O que não fica público:** `data/` (coletas cruas, banco DuckDB, `data/revisao.json` com notas da
  revisão), caches do Actions, ambiente local e qualquer sinal não revisado. O site publicado sempre
  sai de `slf exportar --modo publico`.
- **Custo:** repositório público e GitHub Pages no plano gratuito; a coleta diária roda no Actions
  (limite de 3 h por execução; a primeira coleta com PNCP costuma levar cerca de 2 h).

## Pré-requisitos já presentes no repositório

- `.github/workflows/ci.yml` (lint, testes, build do front e Storybook em todo push).
- `.github/workflows/coleta.yml` (diária às 06:10 de Brasília e manual; guarda os dados brutos e o
  banco no cache do Actions).
- `.github/workflows/processar.yml` (monta o banco, exporta em modo público, roda `slf conferir` e
  guarda o pacote; não grava release de dados abertos sem `PUBLICAR_RELEASE=true`).
- `.github/workflows/publicar.yml` (monta front + Storybook, copia o pacote conferido e publica no
  GitHub Pages; só roda com a variável de repositório `PUBLICAR_PAGES = true`; sem pacote no cache
  usa o pacote revisado versionado em `dados-publicos/`).
- `config/revisao-publica.json` está `{}` (nenhum sinal público até o Ruan revisar).
- `config/ente.yaml` de Macaubal (IBGE 3528106, CNPJ 51848943000100, órgãos do PNCP, TCE-SP).
- Links de projeto e User-Agent apontam para `vinidotruan/financas-macaubal`; o crédito ao projeto
  original de São Leopoldo continua no README.

## Privacidade conferida (20/12/2026)

- `uv run slf conferir --pasta site/data` → `Nada parece dado sensível em site/data.`
- `site/data/fornecedores.json`: 1.529 fornecedores, **0** pessoas físicas; os 17 documentos que a
  revisão da Fase 5 apontou (D57) sumiram do export público.
- Varredura dos 1.555 JSON públicos: **0 CPF válido**, 0 CPF mascarado, 0 e-mail, 0 número de processo
  judicial. Os únicos trechos com 11 dígitos são ids hexadecimais e pedaços de sha256, sem checksum
  de CPF.
- D55, D57 e D58 cobertos por testes: `uv run pytest` → **271 passed**; `uv run ruff check .` → ok.
- Os 2 sinais locais estão como `novo`; nenhum vai ao público enquanto não forem revisados.

## Passos no dia em que o Ruan aprovar

1. Criar o repositório público vazio `vinidotruan/financas-macaubal` (sem README, licença ou
   `.gitignore` para não conflitar com o primeiro push).
2. Adicionar um remoto novo só para ele e enviar o ramo local para `main`:
   `git remote add macaubal https://github.com/vinidotruan/financas-macaubal.git` e
   `git push macaubal cidade-macaubal:main`.
3. Em Settings > Pages > Source, escolher **GitHub Actions**.
4. Em Settings > Secrets and variables > Actions > Variables, criar `PUBLICAR_PAGES = true`. Não
   criar `PUBLICAR_RELEASE` (mantém o pacote de dados abertos desligado; ligar é decisão à parte).
5. Na aba Actions, rodar o workflow **coleta** à mão uma vez, com todas as fontes. Antes disso o
   `processar` não tem cache de dados e falha de propósito, sem publicar. A coleta leva cerca de 2 h
   por causa do PNCP; ao terminar, o `processar` e o `publicar` rodam em sequência.
6. Conferir https://vinidotruan.github.io/financas-macaubal/ no celular e no desktop e o resultado
   da última execução do `publicar`. Se a conferência de dados sensíveis falhar, a publicação para
   sozinha e mantém a versão anterior.

## Se precisar parar

- Desligar `PUBLICAR_PAGES` (ou apagar a variável) impede novas publicações automáticas.
- Em Settings > Pages, despublicar o site tira o endereço do ar.
- O repositório pode voltar a privado, respeitando os limites do plano gratuito.
