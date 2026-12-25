# Decisões técnicas

Registro das decisões que moldam o painel, para quem quiser auditar o que ele faz e por quê. Cada
decisão diz o problema, o que foi escolhido, o que ficou de fora e onde está no código. Quando uma
decisão muda, a antiga fica aqui marcada como substituída, com a data.

Formato: **Dnn · título** · data · situação (vale, substituída, em aberto).

Os números citados vêm da coleta de 18/11/2026.

---

## Princípios

### D01 · Só dados públicos, sem login e sem contornar bloqueio · 18/11/2026 · vale

**Problema.** Várias fontes úteis exigem login, ficam atrás de Cloudflare ou mudam de formato sem aviso.

**Decisão.** O painel só lê o que qualquer pessoa lê sem se identificar. Não automatiza login, não
contorna bloqueio e não força acesso. Quando uma fonte bloqueia, o caminho é baixar o arquivo à mão e
colocar na pasta `inbox/`.

**Consequência.** Algumas fontes ficam de fora ou entram com atraso (portal da prefeitura na fase 2,
TCE-RS e painéis estaduais na fase 4). Em troca, qualquer pessoa consegue refazer a coleta.

### D02 · Linguagem de sinal, nunca de acusação · 18/11/2026 · vale

**Problema.** Um indicador acima do limiar não prova nada. Num estudo da CGU, 76,4% dos alertas do
sistema de risco ALICE foram julgados improcedentes.

**Decisão.** Tela, README, commits e documentos falam em "sinal", "ponto de atenção" e "indicador acima
do limiar". Nunca "fraude", "desvio", "corrupção" ou "irregular" junto de nome de pessoa ou empresa.
Todo sinal mostra a regra, o limiar, a base legal, a data do dado, a fonte e o "pode ser normal se".

**Onde.** Campos obrigatórios em `slf/sinais.py` (`CAMPOS_REGRA`); rodapé em todas as telas do front.

### D03 · Privacidade: CPF nunca inteiro, pessoa física protegida · 18/11/2026 · vale

**Problema.** Contratos com pessoa física trazem CPF. MEI e empresário individual aparecem como PJ, mas
a razão social costuma terminar no CPF do dono ("FULANO DE TAL 12345678901"): 9 fornecedores e 12
contratos em São Leopoldo.

**Decisão.**
- Toda resposta da API (e todo arquivo exportado) passa por uma máscara que troca qualquer CPF por
  `***.456.789-**`, em qualquer modo. A máscara reconhece 11 dígitos seguidos ou o formato
  `123.456.789-01`, desde que não estejam colados em letra ou dígito, para não estragar ids em hash,
  códigos de emenda (12 dígitos) e CNPJ (14).
- O fornecedor é identificado por um id curto (`left(md5(ni), 12)`), nunca pelo CPF, em links e nomes
  de arquivo.
- MEI e empresário individual contam como pessoa física quando o nome termina em 11 dígitos. É uma
  heurística até a fase 3 trazer a natureza jurídica do cadastro de CNPJ.
- Endereço de pessoa física nunca entra.

**Onde.** `sem_cpf` em `slf/sensivel.py` (D40); `core.contrato.pessoa_fisica` e `core.fornecedor.id` em
`slf/core.sql`; testes em `tests/test_privacidade.py` e `tests/test_api.py`.

**Histórico.** A primeira versão da máscara (só "11 dígitos sem dígito colado") trocava trechos dos ids
de sinal, que são hash hexadecimal, e quebrava os links. Corrigida em 19/11/2026.

### D04 · Modo público e modo privado · 18/11/2026 · vale

**Problema.** O painel serve para o Ruan revisar sinais e, talvez, para ser publicado.

**Decisão.** `SLF_MODO=publico` mostra só sinais com status `confirmado` ou `encaminhado`, esconde a
nota da revisão, mostra pessoa física (inclusive MEI) como "pessoa física", não tem ficha de pessoa
física e só busca contratos pelo objeto (buscar pelo nome confirmaria quem é a pessoa). Tudo que for
publicado na internet sai em modo público. A revisão só existe no modo privado com a API local.

**Onde.** Classe `Consulta` em `slf/consultas.py`; `podeRevisar` em `front/src/dados.ts`.

---

## Coleta e armazenamento

### D05 · Raw imutável, com manifest · 18/11/2026 · vale

**Problema.** Para auditar um número é preciso saber exatamente o que a fonte respondeu e quando.

**Decisão.** Cada coleta grava as respostas como vieram em `data/raw/{fonte}/{AAAA-MM-DDTHHMMSS}/`, com um
`manifest.jsonl` (url, parâmetros, linhas, bytes, sha256, horário). Nada em `data/raw` é editado:
correção de dado se faz no staging ou no core. Falhas que sobram depois das tentativas ficam em
`falhas.json` dentro da própria coleta.

**Onde.** `slf/raw.py`.

### D06 · Última coleta boa por fonte · 18/11/2026 · vale

**Problema.** As APIs do governo ficam lentas ou fora do ar.

**Decisão.** Uma coleta só vale quando termina e grava `_OK`. O banco é montado com a última coleta boa
de cada fonte, então uma fonte que falha não apaga nem trava as outras. A tela de Fontes mostra a data
do último dado bom de cada uma.

**Onde.** `ultima_coleta_boa` em `slf/raw.py`; `try` por coletor em `slf/cli.py`.

### D07 · Repetir o que falhou e registrar o motivo · 18/11/2026 · vale

**Problema.** Na primeira coleta real, 34 consultas de compra do PNCP falharam e o coletor descartava o
erro. 43 contratos ficaram sem modalidade e contaram como "com licitação".

**Decisão.** O cliente HTTP repete em 429, 5xx e timeout (até 5 vezes, espera exponencial). O que ainda
falha ganha uma segunda tentativa no fim da coleta, e o que sobra vai para `falhas.json` com o motivo.
Um erro HTTP sem corpo é erro, não "sem dados": o status é checado antes do corpo vazio (só o 204 é
"sem dados").

**Onde.** `slf/http.py`; `_cada_um` em `slf/coletores/pncp.py`.

### D08 · DuckDB e SQL puro · 18/11/2026 · vale (revisar perto de 40 modelos)

**Decisão.** Um arquivo DuckDB, com o core em SQL puro (`slf/core.sql`). dbt-duckdb fica para quando
passar de uns 40 modelos.

**Alternativas.** dbt-duckdb desde já (mais estrutura, mais dependência); Postgres (servidor a manter).

### D09 · O banco só é trocado se os testes de dados passarem · 18/11/2026 · vale

**Decisão.** O banco é montado num arquivo novo e trocado com `os.replace` só se passar nos testes
duros (ids repetidos, código de emenda fora do padrão) e se nenhuma tabela importante cair mais de 20%.
`slf atualizar --forcar` passa por cima, de propósito e à mão.

**Onde.** `TESTES_DUROS` e `testar` em `slf/processar.py`.

### D10 · Staging tolerante · 18/11/2026 · vale

**Decisão.** `processar.COLUNAS` lista as colunas que o core usa. Fonte vazia ou sem a coluna gera a
coluna como nula, então o core nunca quebra por falta de coluna. Joins entre ids usam
`cast(... as varchar)` porque o tipo inferido varia de uma coleta para outra.

---

## Fontes

### D11 · Transferido é o documento hábil com ordem bancária · 18/11/2026 · vale

**Problema.** No Transferegov a cadeia é plano de ação, empenho, documento hábil e ordem bancária.
Somar empenhos ou todos os documentos hábeis superestima o que chegou.

**Decisão.** Valor transferido = soma do `valor_dh` dos documentos hábeis que têm ordem bancária com
número; a data é a da ordem bancária. Conferido contra a análise manual: R$ 5.545.122,50 (a soma de
todos os documentos hábeis daria R$ 6.739.122,50).

**Onde.** `core.transferencia` em `slf/core.sql`.

### D12 · Relatório de gestão só conta se entregue · 18/11/2026 · vale

**Decisão.** Valores reais de `tipo_relatorio_gestao_novo`: `Final` e `Parcial`. Só conta como entregue
o relatório com situação `DISPONIBILIZADO`; `EM_ELABORACAO` é rascunho e aparece só na evidência.

### D13 · PNCP: limites da API e chave do registro · 18/11/2026 · vale

**Decisão.** Página de 500 (1000 dá erro 400), janela de até 365 dias (mais dá erro 422), consulta por
mês e por CNPJ do órgão. Os termos aditivos são buscados pelo ano e sequencial do `numeroControlePNCP`,
que podem diferir do `anoContrato`. A data de publicação usada é `dataPublicacaoPncp`, conferida no
histórico do PNCP como a primeira inclusão da compra.

### D14 · Órgãos do PNCP conferidos no cadastro · 18/11/2026 · vale

**Decisão.** Entram os órgãos com unidade cadastrada no PNCP e todas as unidades no município
(prefeitura, Fundação Hospital Centenário, Fundação Municipal de Saúde, SEMAE e Câmara). Órgãos sem
unidade cadastrada nunca publicaram lá e ficam comentados em `config/ente.yaml`.

### D15 · SICONFI pelo código de conta · 18/11/2026 · vale

**Decisão.** Pessoal sobre a RCL vem do RGF Anexo 01 do Poder Executivo pelo `cod_conta`
(`DespesaComPessoalTotal`, `ReceitaCorrenteLiquidaAjustada` e os três limites) e pela coluna
(`Valor` ou `% sobre a RCL Ajustada`), iguais nos 14 quadrimestres de 2022 a 2026. Receita e despesa do
ano vêm do RREO Anexo 01 (`TotalReceitas`, `TotalDespesas`), do último bimestre publicado.

---

## Regras de sinal

### D16 · Regra é um arquivo YAML com SQL e texto · 18/11/2026 · vale

**Decisão.** Cada regra é um arquivo em `slf/regras/` com id, nome, versão, área, severidade, base legal,
limiar, "pode ser normal se", como verificar, fontes e o SQL. Dois campos opcionais servem à tela:
`observado` (o que é o número e como formatar) e `resumo` (a frase do que foi visto, preenchida com
campos da evidência). Mudou o sentido da regra, sobe a versão.

### D17 · Ocorrência estável e histórico · 18/11/2026 · vale

**Decisão.** O id de uma ocorrência é `md5(regra|chave)`. A primeira data em que apareceu é guardada entre
execuções; a que some vira inativa, não é apagada. Um sinal descartado volta a "novo" se o valor
observado mudar. Por isso **o valor observado precisa ser estável**: um número que muda todo dia
(como "dias de atraso") reabriria todo descarte no dia seguinte. Dias e datas vão para a evidência.

**Onde.** `slf/sinais.py`.

**Correção (19/11/2026, revisão).** A API e a exportação reaplicavam o "descartado" do `revisao.json` por
cima da reabertura. Agora as duas usam a mesma regra (`sinais.status_revisado`), com teste na API.

### D18 · Revisão fora do banco · 18/11/2026 · vale

**Decisão.** Status e nota de cada sinal ficam em `data/revisao.json`, não no banco, e a API aplica na
hora. O banco pode ser refeito do zero sem perder a revisão. `data/` nunca vai para o git.

### D19 · R02: sem relatório não é 0% executado · 18/11/2026 · vale (R02 v2)

**Problema.** A v1 tratava plano sem relatório como 0% executado: 15 sinais, todos sem relatório.

**Decisão.** A R02 só dispara quando existe relatório entregue mostrando menos de 10% executado. Plano
sem relatório é assunto da R03. Aprovado pelo Ruan em 18/11/2026.

### D20 · R03: prazo do relatório parcial · 18/11/2026 · vale (R03 v2)

**Problema.** A v1 só olhava o prazo do plano de trabalho vencido sem relatório final.

**Decisão.** Também dispara quando nenhum relatório foi entregue até 30/06 do ano seguinte ao repasse
(30/06/2025 para repasses anteriores a 17/01/2024), conforme a IN-TCU 93/2024 (arts. 3º e 8º) e a Nota
Conjunta TCU/AGU/CGU/MGI 1/2025. O valor observado é o valor transferido (estável), não os dias de
atraso. Aprovado pelo Ruan em 18/11/2026.

**Inferência registrada.** A situação `CONCLUIDO_NT_TCU` do plano de trabalho parece indicar a dispensa
da análise do plano decidida pelo STF em 24/08/2025, não do relatório de gestão. Não achamos o código
documentado. Por isso esses planos continuam na regra, com a situação na evidência.

**Conferência.** Para descartar falha de coleta: no RS, 651 de 1.000 planos de 2024 têm relatório; em
São Leopoldo, 0 de 6.

### D21 · R05: só termo aditivo muda vigência · 18/11/2026 · vale (R05 v3)

**Decisão.** v2: apostilamento não conta (Lei 14.133, art. 136; caso real: troca de fiscal "durante o
prazo de férias" virava prorrogação). v3 (19/11/2026): o valor observado é o número de aditivos que
mudam a vigência, porque o valor acrescido numa prorrogação quase sempre é zero. A leitura do aditivo é
pelo texto (`prorroga|prazo|vigência|renova`), já que os campos de qualificação vêm vazios; os 18 casos
de 18/11/2026 foram lidos um a um.

**Conferência com a análise de 18/11.** A análise contou "21 de 80 emergenciais com aditivo de prazo"
somando o art. 75, VIII e o regime de calamidade da enchente (MP 1.221/2024). Reproduzido em 19/11/2026:
81 contratos, 21 com aditivo de vigência, R$ 27,3 mi de valor inicial, os mesmos números. A R05 fica só
com o art. 75, VIII (18 na prefeitura, 22 com os outros órgãos), porque o regime de calamidade é
justamente uma das explicações do "pode ser normal se" da regra.

### D22 · R06: inclui dispensa com disputa · 18/11/2026 · vale

**Decisão.** A dispensa com disputa também exige aviso publicado antes das propostas (art. 75, § 3º), então
entra na regra; só inexigibilidade fica de fora. Decisão do Ruan em 18/11/2026.

**Ressalva para outras cidades.** Municípios de até 20 mil habitantes têm prazo de transição para o
PNCP (art. 176 da Lei 14.133). Lá a R06 precisa considerar essa transição.

---

### D30 · R08: contrato por consumo no "pode ser normal se" · 19/11/2026 · vale

**Problema.** Com o SEMAE e a Câmara, a R08 subiu de 3 para 25 casos. Vários são contratos por consumo
(energia elétrica, cartões de passagem), em que o valor global cresce com o uso e não por aditivo.

**Decisão.** A regra continua a mesma; o "pode ser normal se" passou a citar contrato por consumo ou
demanda. Quem revisa vê a explicação ao lado do número.

---

## Painel

### D23 · Um módulo de consultas para a API e para a exportação · 19/11/2026 · vale

**Decisão.** O conteúdo de cada rota sai de `slf/consultas.py`. A API (`slf/api.py`) e a exportação
estática chamam as mesmas funções, então o site publicado mostra exatamente o que a API mostra no mesmo
modo, com os mesmos filtros de privacidade. A API ainda aplica a máscara de CPF uma segunda vez na
resposta.

### D24 · Front leve, estático e sem terceiros · 19/11/2026 · vale

**Decisão.** Vite + Preact 10 + TypeScript, gerando arquivos estáticos em `site/` (cerca de 17 KB de
JavaScript com gzip). Uma camada de dados única lê a API local ou arquivos JSON, por configuração
(`VITE_DADOS`). Rotas no hash, para funcionar em qualquer hospedagem estática. Fontes (Archivo, Public
Sans, IBM Plex Mono) empacotadas no build, sem Google Fonts, para o site publicado não mandar dados de
quem visita a terceiros. Dependências com versão fixa e publicadas há mais de duas semanas.

**Alternativas.** Preact 11 e Vite 8 (mais novos, menos conhecidos por quem escreveu); JS puro (menos
estrutura para sete telas).

### D25 · Dinheiro em centavos nas somas · 19/11/2026 · vale

**Decisão.** Somas de valores são arredondadas em 2 casas no SQL e no Python, para o JSON não carregar
ruído de ponto flutuante (como `414134.66000000003`).

### D26 · A cidade vem da configuração · 19/11/2026 · vale

**Decisão.** Nome, UF, IBGE, CNPJ, data de início e órgãos ficam em `config/ente.yaml`. Código, regras e
front não citam o município. Ver `docs/replicar.md`.

### D36 · Emendas por área numa pizza, com as categorias da fonte · 19/11/2026 · vale

**Decisão.** A tela Emendas mostra uma pizza do valor indicado por área, e a área é a função do
orçamento que o plano de ação informa no Transferegov (`codigo_descricao_areas_politicas_publicas_plano_acao`),
sem o código: "10-Saúde / 302-Assistência Hospitalar" vira "Saúde". Plano com mais de uma função fica
em "Mais de uma área", porque a fonte não diz quanto vai para cada uma; plano sem área fica em "Sem
área informada". Nenhum valor é dividido por estimativa. A pizza tem até 5 fatias com cor e "Outras";
a legenda lista as áreas que estão dentro de "Outras", para nenhuma categoria da fonte sumir. As cores
ficam presas às 5 maiores áreas de todas as emendas, para o filtro de ano não repintar uma área com a
cor de outra. Ao lado, dois cartões com o indicado por cargo (deputados federais e senadores).

**Alternativas.** Barras ordenadas mostrariam as 13 áreas sem agrupar e comparariam melhor valores
próximos; o Ruan preferiu a pizza, mais fácil de ler de relance.

**17/12/2026.** A D50, ainda proposta, troca a pizza por barras com as 13 áreas. Se o Ruan aprovar, esta
decisão fica substituída nesse ponto; as categorias da fonte e a regra de não dividir valor continuam.

### D39 · Design system no Storybook, visual sóbrio · 19/11/2026 · vale

**Decisão.** Os componentes de `front/src/componentes` e os fundamentos (cores, tipografia, cartões)
ficam documentados no Storybook 10.6.5 (`@storybook/preact-vite`, versão fixa, publicada há mais de
duas semanas, como D24 pede), nos temas claro e escuro, pela barra do próprio Storybook. Sem telemetria.
O build vai junto com o site em `/storybook/` (os dois workflows de publicação) e o CI confere que ele
compila. A foto de exemplo é um boneco neutro, sem rosto de ninguém.

**Direção visual, escolhida pelo Ruan.** Visual sóbrio: base cinza neutra, dois temas, e cor só com
motivo: o número principal de cada tela, os gráficos e os estados dos sinais. A hierarquia vem do
tamanho e do peso do texto. Antes dessa, três direções foram descartadas: verde forte (cartões
preenchidos), marca-texto (azul-tinta com grifo amarelo) e Rio dos Sinos (faixa azul-petróleo no topo).

**Entregas.** 1) Storybook com o que existe hoje; 2) cores por função no visual sóbrio; 3) escala de
texto; 4) o site usando só as variáveis.

### D40 · Dados sensíveis: um módulo para esconder e conferir · 19/11/2026 · vale

**Problema.** A revisão de 19/11 achou no ar dois MEIs com o nome do dono. Desde 2023 a Receita monta o
nome do MEI como "raiz do CNPJ + nome do dono" ("12.345.678 FULANO DE TAL"), e a regra só conhecia o
formato antigo, com o CPF no fim. Achou também contato de morador no texto de pedidos e o objeto de
contrato de pessoa física passando inteiro no modo público. As regras de privacidade estavam espalhadas
e nada conferia o que ia para a internet.

**Decisão.** Um módulo de dados sensíveis, pedido pelo Ruan, em micro entregas: 1) MEI nos dois formatos
e pessoa física decidida por fornecedor (basta um contrato denunciar o dono para todos esconderem o
nome); 2) contato e casa de morador no texto dos pedidos (o endereço do lugar do serviço fica, o número
sai quando o texto liga o endereço a uma casa ou a um morador); 3) uma conferência de tudo o que vai
para o site antes de publicar, com uma lista de falsos positivos aprovada pelo Ruan; 4) objeto de
contrato de pessoa física.

**Conferência (`slf conferir`).** Roda depois da exportação nos dois workflows de publicação. Se achar algo
que pareça dado sensível (CPF inteiro ou mascarado, telefone, "Solicitante:"/"Contato:", nome de MEI,
número de casa de morador no texto do pedido), **a publicação para** e o site fica na versão anterior
(decisão do Ruan). O relatório vai para o log público do GitHub, então mostra só a forma do trecho
(dígitos viram #, nomes viram iniciais) e uma chave (sha1 do texto). Falso positivo entra em
`config/sensivel-liberados.yaml` pela chave, com o motivo.

---

## Pedidos dos vereadores

### D27 · Câmara pelo JSON que o próprio site usa · 19/11/2026 · vale

**Problema.** Quem pede obra, placa, limpeza ou poda à prefeitura são os vereadores, por pedido de
providência e indicação. A Câmara de São Leopoldo não tem SAPL; o site usa o sistema Legiflow.

**Decisão.** O coletor lê `https://api.camarasaoleopoldo.rs.gov.br/proposicoes`, o mesmo endereço que o
site da Câmara chama para qualquer visitante, sem login (D01). Conferido ao vivo: filtros `ano` e
`id_bairro`, página de até 100 (`limit` maior volta ao padrão de 10), sem filtro por espécie. Vem tudo
por ano e o core separa pedidos de providência e indicações. O endereço fica em `config/ente.yaml`;
cidade sem Câmara configurada pula a fonte sem erro.

**Onde.** `slf/coletores/camara.py`; `core.pedido`, `core.vereador`, `core.pedido_bairro` em `slf/core.sql`.

### D28 · Tema por palavra-chave, num arquivo legível · 19/11/2026 · vale

**Decisão.** O tema de cada pedido sai de expressões procuradas na ementa, em `slf/temas.yaml`. A
primeira regra que casa, na ordem do arquivo, decide; sem nenhuma, "Outros". A tela avisa que a
classificação pode errar.

**Alternativas.** Modelo de linguagem para classificar (melhor em casos ambíguos, mas cada resultado
fica difícil de explicar e de reproduzir); classificação manual (não escala para milhares de pedidos
por ano).

### D29 · Coautoria conta para cada um; bairro pelo filtro da API · 19/11/2026 · vale

**Decisão.** Pedido assinado por mais de um vereador conta no ranking de cada um (a tela avisa que a
soma pode passar do total). O bairro não vem na proposição: vem de consultar a API bairro por bairro.
Pedido sem bairro identificado aparece contado à parte, não some.

**Limite conhecido.** A API não traz se a prefeitura atendeu o pedido. O painel mostra o que foi
pedido, não o que foi feito (a situação na Câmara, D38, é o andamento dentro da Câmara).

### D38 · Situação do pedido na Câmara, coletada aos poucos · 19/11/2026 · vale

**Problema.** O pedido não tem valor (nenhum campo da API, e só 1 de 10.555 ementas cita um), mas o
detalhe de cada um (`/proposicao/{id}`) traz o último passo de tramitação na Câmara. A lista não traz
esse passo, e o `updated_at` da proposição não muda quando entra tramitação nova: é uma consulta por
pedido, meio segundo cada, mais de hora e meia para todos.

**Decisão.** A coleta da Câmara consulta no máximo 2.000 pedidos por vez (`SLF_CAMARA_TRAMITACOES`) e
reaproveita o resto da coleta anterior (`tramitacoes.json`, com a data em que cada um foi visto).
Ordem: os pedidos sem situação, do mais novo ao mais antigo; os que ainda andam na Câmara (comissão,
pauta, parecer), sempre; os parados ("Encaminhado para o Executivo", "Arquivado"), uma vez por mês. Só a
coleta diária consulta; o processar e o publicar (D42) não coletam nada. Cinco falhas
seguidas param as consultas daquela coleta. A tela do vereador mostra "Na Câmara: passo em data".

**Limite.** O passo é da Câmara, não diz se a prefeitura atendeu: 87% de uma amostra de 60 estava em
"Encaminhado para o Executivo", inclusive pedidos de 2022. A cobertura completa leva uns 6 dias de
coleta diária; até lá, parte dos pedidos aparece sem situação.

---

## Cadastro de parlamentares

### D34 · Nome e cargo pelo cadastro de cada casa legislativa · 19/11/2026 · vale

**Problema.** O nome de quem indicou a emenda saía de cada consulta (`any_value` sobre os planos de
ação) e o de quem assinou o pedido, de uma expressão que tirava o "Ver." do nome. Nenhuma das duas
fontes diz o cargo: no ranking de pedidos, uma comissão aparecia como se fosse vereador.

**Decisão.** Um cadastro por casa, coletado da fonte oficial, e o cargo junto:

- **Federais.** Fonte nova `congresso`: `/deputados` da Câmara dos Deputados, por legislatura (e a
  mesma consulta com `siglaSexo=F`, porque a lista não traz o sexo), e
  `/senador/lista/legislatura/{inicio}/{fim}` do Senado. `core.parlamentar` casa o autor do
  Transferegov pelo nome sem acento e sem caixa, contra todas as grafias que o cadastro já registrou
  para a pessoa (a Câmara guarda "Tenente Coronel Zucco" e "Zucco" para o mesmo deputado). Com dois
  cadastros de mesmo nome, fica o da UF da cidade e depois o da legislatura mais recente. Quem não casa
  fica com o nome do Transferegov, sem cargo, e o `slf atualizar` avisa. Conferido em 19/11/2026: os 18
  autores de São Leopoldo casaram (15 deputados, 3 senadores), nenhum com homônimo.
- **Câmara municipal.** `/parlamentares` do Legiflow traz o cargo (Vereador, Vereadora) de quem está no
  mandato atual. Quem já saiu não aparece ali; o cargo vem do tratamento no nome ("Ver.ª" é vereadora).
  Comissão, bancada, Mesa Diretora e Executivo saem do começo do nome. Tudo fica em `core.vereador`.

O tratamento do nome acontece uma vez, nessas duas tabelas; as consultas e as telas leem o nome pronto.
Cadastro vazio deixa a coleta sem `_OK` e vale a anterior (D05).

**Alternativas.** Arquivo de nomes e cargos mantido à mão (simples, mas desatualiza sem aviso e não tem
fonte para conferir); casar pelo código de autor (o do Transferegov vem do sistema de orçamento e não
existe nos cadastros da Câmara e do Senado); Portal da Transparência (a API exige chave cadastrada por
e-mail).

**Limite conhecido.** O cargo é o do cadastro mais recente, não o da data da emenda: quem foi deputado e
virou senador aparece como senador. O partido dos federais fica de fora, porque a Câmara repete o
deputado por partido sem data e o painel poderia mostrar um partido que não era o da época.

**Onde.** `slf/coletores/congresso.py`, `slf/coletores/camara.py`; `core.parlamentar` e `core.vereador`
em `slf/core.sql`; selo `ChipCargo` em `front/src/componentes/pecas.tsx`.

### D37 · Foto oficial, copiada na coleta e publicada reduzida · 19/11/2026 · vale

**Problema.** Dois nomes parecidos (como "Johnson Souza" e "Diógenes Padilha de Souza (Johnson)") não
bastam para saber quem é quem. A foto ajuda a reconhecer.

**Decisão.** A coleta da Câmara usa `/parlamentares?all` (o cadastro de todas as legislaturas, que o
próprio site da Câmara usa fora da documentação) e baixa a `url_foto` de cada vereador para o raw, como
veio, com linha no manifest. Foto que falha não derruba a coleta. O `atualizar` gera em `data/fotos`
uma cópia reduzida (até 160 px, JPEG) de cada foto do raw; `staging.fotos` lista o que existe e o core
liga a foto à pessoa (`vereador-{id}.jpg`). A API serve e a exportação copia só as fotos que alguma
tela usa. Quem não tem foto na fonte aparece com as iniciais. Efeito do `?all`: quem já saiu do
mandato passa a ter cargo e partido da fonte, não do "Ver." no nome.

A coleta `congresso` faz o mesmo para deputados (a `urlFoto` do cadastro) e senadores (a foto oficial,
`senadores/img/fotos-oficiais/senador{codigo}.jpg`), mas só para quem é da UF da cidade, para não
baixar as quase mil fotos da Câmara a cada coleta. Autor de emenda de outra UF aparece com as iniciais.
Nomes: `camara-{id}.jpg` e `senado-{codigo}.jpg`.

**Por que copiar e não apontar para a fonte.** O site não quebra se o endereço mudar, a foto do Senado
cai de até 330 KB para uns 7 KB e quem visita o site não carrega nada dos sites do governo.

**Dados conferidos em 19/11/2026.** 49 vereadores no cadastro, 46 com foto; dos que assinam
proposições, 32 têm foto. A API manda pelo menos um endereço com espaço no começo (tratado). No
Congresso, 54 fotos do RS (3 suplentes do Senado sem foto oficial); os 18 autores de emenda têm foto.

---

## Publicação

### D31 · Dados entre execuções no cache do Actions, não em release · 19/11/2026 · vale

**Problema.** O runner do GitHub Actions começa vazio. Para o histórico de sinais (primeira vez visto)
continuar e para valer a "última coleta boa" de uma fonte que falhou, o banco e o raw precisam passar
de uma execução para outra. O plano original era uma release fixa com o banco como asset.

**Decisão.** `data/` vai para o cache do Actions (`actions/cache`, chave nova a cada execução e
restauração pela mais recente). O raw do PNCP traz CPF inteiro de fornecedor pessoa física: numa
release, que fica pública se o repositório ficar público, isso republicaria os CPFs (D03). O cache só é
lido pelos workflows do próprio repositório.

**Consequência.** O cache some depois de 7 dias sem uso. Com a coleta diária ele se renova; se o
workflow parar por mais de uma semana, a próxima execução recomeça do zero e perde a data em que cada
sinal apareceu pela primeira vez.

### D32 · Poda do raw no Actions · 19/11/2026 · vale

**Decisão.** No Actions, `slf podar --manter 2` apaga coletas antigas, mantendo as 2 últimas boas de
cada fonte, para o cache não crescer todo dia. Nada é editado (D05): só coletas inteiras saem. No Mac
o raw fica inteiro.

### D33 · Publicar é uma chave, e só em modo público · 19/11/2026 · vale

**Decisão.** O workflow de coleta sempre coleta, monta, exporta e guarda os dados. Publicar no GitHub
Pages depende da variável de repositório `PUBLICAR_PAGES = true`. O site sai sempre de
`slf exportar --modo publico`. A revisão vem de `config/revisao-publica.json`, gerado no Mac por
`slf revisao-publica`, que copia só id e status dos sinais confirmados ou encaminhados, sem nota. A
exportação apaga a pasta de saída antes, para não sobrar arquivo de sinal que deixou de ser público.

**Situação.** Repositório público e site no ar em https://vinidotruan.github.io/financas-sl/ desde
19/11/2026, por decisão do Ruan. Antes de abrir, o histórico inteiro foi varrido: só CPFs de exemplo,
nenhum segredo, nada de `data/`. A primeira coleta no GitHub levou cerca de 2 horas (o PNCP responde
devagar para máquinas fora do Brasil), dentro do limite de 3 horas do workflow.

### D35 · Publicação rápida a cada push, sem refazer a coleta inteira · 19/11/2026 · substituída por D42

**Problema.** O site só mudava na coleta diária, que leva cerca de 2 horas por causa do PNCP. Uma
mudança de tela ou de regra esperava até o dia seguinte para ir ao ar.

**Decisão.** O workflow `publicar.yml` roda quando o CI termina verde num push para `main` (ou à mão).
Parte dos dados da última coleta diária no cache, recoleta só as fontes rápidas (Câmara e Congresso),
remonta o banco, exporta em modo público e publica. Leva minutos. Não salva o cache: quem guarda os
dados entre execuções continua sendo a coleta diária. Usa o mesmo grupo de concorrência dela, para as
duas nunca publicarem ao mesmo tempo. Fonte rápida fora do ar não segura a publicação: vale a última
coleta boa dela.

**Consequência.** Entregas pequenas vão ao ar no mesmo dia. Se o cache estiver vazio (mais de 7 dias
sem coleta diária), a publicação rápida falha de propósito em vez de publicar um site sem dados.

### D42 · Coletar, processar e publicar em etapas separadas · 19/11/2026 · vale

**Problema.** Cada publicação refazia tudo: recoletava Câmara e Congresso, remontava o banco, rodava as
regras, exportava e montava o front, mesmo para mudar um texto da tela. E a coleta diária fazia as três
coisas num workflow só, então nenhuma etapa podia ser repetida sozinha.

**Decisão (pedido do Ruan).** Três workflows encadeados, ligados pelo cache do Actions:
1. `coleta.yml` (diária, 06:10): só baixa os dados brutos de todas as fontes e guarda em `dados-`.
2. `processar.yml`: depois da coleta e depois do CI verde num push para `main`. Monta o banco a partir da
   última coleta boa de cada fonte, roda as regras, exporta em modo público, confere os dados sensíveis
   (D40) e guarda o **pacote de dados públicos** (`pacote-`, com o commit que o gerou) e o banco
   (`banco-`, de onde vem o histórico dos sinais). No push, só reprocessa se mudou `slf/`, `config/`,
   `pyproject.toml` ou `uv.lock` desde o commit do pacote anterior.
3. `publicar.yml`: depois do processar. Monta o front e o Storybook com o último pacote e publica.

Coletar e processar dividem o grupo de concorrência `dados` (nunca processa durante a coleta); publicar
tem o seu (`pages`). Os dados brutos continuam só no cache, porque têm CPF (D31).

**Consequência.** Mudança só de tela vai ao ar sem reprocessar. O pacote de dados é a peça que a etapa
seguinte (resultado repetível, com o pacote numa Release do GitHub) vai publicar.

### D43 · Resultado repetível: as mesmas coletas dão o mesmo resultado · 19/11/2026 · vale

**Problema.** Para alguém aplicar método científico nos dados (refazer as contas, testar outra regra,
usar em outra cidade), o mesmo ponto de partida tem que dar o mesmo resultado. Não dava: as regras R02 e
R03 e a data dos sinais usavam o dia em que o processamento rodava; 25 `any_value` no SQL escolhiam
qualquer linha no empate (o nome de um fornecedor com dois nomes podia trocar de uma rodada para outra);
e listas com valores empatados (dois parlamentares com o mesmo valor indicado) saíam em ordem diferente.

**Decisão (pedido do Ruan).**
- **Data de referência** (`core.referencia`): a data da coleta mais recente usada. As regras usam `hoje()`
  no lugar de `current_date`, e os sinais gravam essa data. Processar de novo em outro dia, sobre as
  mesmas coletas, dá o mesmo resultado.
- **Escolhas fixas** no lugar de `any_value`: o nome, o partido ou o tipo do registro mais recente
  (`arg_max` por data, com o próprio valor no desempate); `min` quando o valor é o mesmo em todas as linhas.
- **Toda ordenação termina num campo único** (id, código), para empate não trocar a ordem.
- Conferido nos dados reais: processar duas vezes dá os mesmos 563 arquivos, byte a byte.
- **Fuso da cidade** (`fuso` em `config/ente.yaml`, America/Sao_Paulo): a hora das coletas e a data de
  referência seguem o fuso da cidade, não o UTC do GitHub (uma coleta às 22h de Brasília ficava com a data
  do dia seguinte). Coletas antigas guardam a hora com que foram feitas (raw imutável).
- **Proveniência** em cada publicação (`data/proveniencia.json`, também em `/api/proveniencia`): o commit do
  código, a data de referência, a versão de cada regra e, de cada fonte, a coleta usada com o sha256, a
  URL e os parâmetros de cada arquivo bruto (vem do manifest, gravado em `core.arquivo_coleta`).
- **Refazer uma publicação** (`slf atualizar --proveniencia CAMINHO`): usa, de cada fonte, a coleta que a
  proveniência lista em vez da última boa (fonte sem coleta, ou fora da lista, fica sem coleta). Antes de
  montar o banco confere cada arquivo bruto: pasta ou arquivo faltando, sha256 diferente ou arquivo a mais na
  pasta param com a lista das diferenças e o banco anterior continua valendo; commit diferente só avisa.
  Desenho: `raw.coletas_fixadas` guarda as coletas num `ContextVar` que `ultima_coleta_boa` respeita só dentro
  do bloco, então o processamento não mudou e a escolha não sobra para o `atualizar` seguinte.

- **Pacote de dados abertos** (`slf pacote`, `slf/pacote.py`): as tabelas tratadas em Parquet, em modo
  público, com a proveniência e um LEIAME. Pessoa física sem nome, CPF ou objeto; pedidos limpos (D40);
  só os sinais revisados; e CPF nenhum, nem mascarado (o representante da empresa aparece com CPF no texto
  de aditivos). Fica de fora `core.proposicao`. Passa pela `slf conferir`, que também lê Parquet. Rodar o
  SQL das regras sobre o pacote dá os mesmos casos do banco (teste e `docs/metodologia.md`).
- **Release do GitHub** (escolha minha; o Ruan não escolheu entre ela e o Zenodo, que pode arquivar cada
  release com DOI depois): uma por data de referência, `dados-AAAA-MM-DD`, criada pelo processar, só com
  `PUBLICAR_RELEASE = true`. **Ligada pelo Ruan em 19/11/2026**, sabendo que, com as tabelas abertas,
  qualquer pessoa recalcula também os casos ainda não revisados (o site mostra só os revisados). Primeira:
  `dados-2026-11-19`, conferida de fora: passa na `slf conferir` e refaz os mesmos casos.
- **`docs/metodologia.md`**: o caminho do dado bruto ao sinal, como refazer as contas e, para cada regra, o
  que testa, o limiar, o que pode explicar e como refutar. Um teste confere que cada regra, na versão
  atual, está lá.


### D44 · Aba Início e a fonte TCE-RS (pagamentos por credor) · 19/11/2026 · vale

**Problema.** A primeira tela do site (Sinais) abria vazia no ar, porque os sinais esperam revisão. O
Ruan quer que quem abre o site saiba em 10 segundos o que importa sobre o dinheiro da cidade: quem mais
recebeu da prefeitura, o que está parado, o maior salário e o que mais eu sugerisse.

**Decisão (esboço A, escolhido pelo Ruan).** Uma aba **Início**, a primeira da barra, com sete
cartões-pergunta: quem mais recebeu da prefeitura (ano completo mais recente, só empresas, sem repasses),
quanto das emendas chegou, pedidos parados na Câmara (comissão, pauta ou parecer há mais de 60 dias;
"Encaminhado para o Executivo" não conta, porque é o último passo que a Câmara registra), partido que mais
pediu (o partido **da época** do pedido, contado uma vez por partido; comissão e Mesa Diretora não
contam), bairros que mais pedem e folha sobre a receita com as linhas da LRF. Abas: Início · Emendas · Pedidos · Fichas · Contas · Sinais; Fontes virou link no rodapé do
Início. Design e plano em `docs/superpowers/specs/2026-11-19-aba-inicio-design.md` e
`docs/superpowers/plans/2026-11-19-aba-inicio.md`.

**Fonte nova: TCE-RS** (`slf/coletores/tce.py`), despesa orçamentária por empenhos, um zip por órgão e
ano (códigos em `config/ente.yaml`, `tce_rs`). Regras: pagamento conta no ano da data dele, lido do
arquivo daquele ano (o arquivo de um ano traz o histórico dos empenhos que andaram nele: R$ 174,9 mi de
2024 dentro do de 2025); CPF e CNPJ voltam a 11 e 14 dígitos; MEI pelo nome é pessoa física (mesma regra
do PNCP, unificada pelo documento entre as duas fontes); o histórico do empenho não entra no banco;
repasses (órgão público, banco, previdência, tributo retido) pela lista `slf/repasses.yaml`.

**O que ficou de fora.** Salário: o portal da prefeitura (Thema GRP) só entrega a folha e os pagamentos
do mês com um login embutido na página, e a regra do projeto é não automatizar login. O Ruan decidiu (19/11)
que o painel só traz o que dá para automatizar com dado aberto, sem pedir nada a ninguém (nem Lei de
Acesso à Informação, nem download à mão): o cartão do salário saiu do Início. "Este mês": o TCE-RS chega com meses de atraso (em 19/11/2026, o
ano de 2026 ia até 27/02).

### D45 · Diagnóstico das execuções e coleta mais segura · 19/11/2026 · vale

**Problema.** O que dava errado em cada etapa só aparecia no log do GitHub Actions ou no terminal e não
ficava guardado: coletor que falhava, compra do PNCP que não vinha, regra de sinal que quebrava, teste que
barrava o banco. A revisão de 19/11 apontou ainda cinco pontos em que a coleta falhava calada ou um
problema numa fonte derrubava o resto. O Ruan pediu que desenvolvedores possam consultar o que deu errado
e em qual etapa, baixando os logs, os dumps e os erros.

**Decisão: o diagnóstico.** Cada execução de etapa (`coleta`, `processar`, `conferir`, `publicar`) grava
uma pasta `{AAAA-MM-DDTHHMMSS}-{etapa}` em `data/diagnostico/` (ou em `SLF_DIAGNOSTICO`) com
`execucao.json`, `eventos.jsonl` (um evento por linha: `erro` ou `aviso`, código estável, fonte, passo,
quantidade, arquivo), o log da etapa e, quando ajuda, um CSV com as linhas do problema ou o corpo da
resposta inesperada da fonte. A situação da execução é `ok`, `com_problemas` ou `falhou`. A página
`#/diagnostico` (link no fim da tela Fontes, fora da barra de abas) lista as execuções dos últimos 30
dias com os eventos e os arquivos para baixar. Três regras:

- **Nunca trava nada.** Falha ao gravar diagnóstico vira um aviso no terminal; a coleta, o processar e
  a publicação seguem.
- **Privacidade (D40).** Tudo o que é gravado passa por `sensivel.sem_documento` (CPF nunca, nem
  mascarado). Antes de ir ao ar, cada arquivo passa pela conferência de dados sensíveis; o que tiver
  achado fica retido e vira o aviso `conferir.arquivo_retido`. O arquivo bruto do TCE-RS nunca entra.
- **Limites.** Resposta original até 1 MB, qualquer arquivo até 5 MB (o corte vira aviso), até 50
  eventos por execução no índice (a lista inteira fica no `eventos.jsonl`) e até 50 MB publicados,
  ficando as execuções mais novas.

**Decisão: as cinco mudanças da coleta.** Cada uma com um teste que falhava antes.

1. **Falha no PNCP avisa.** Compra ou termo aditivo que não veio nem na segunda tentativa vira aviso com
   o CSV das chaves; o processar avisa quando usa uma coleta com falhas. Contrato sem a compra de origem
   fica com `contratacao_direta` nula e **fora da conta de licitação** da R07 (versão 2), em vez de
   contar como "com licitação"; a evidência diz quantos ficaram de fora. O percentual sem licitação da
   ficha do fornecedor segue a mesma conta.
2. **404 no detalhe do pedido não trava a fila da Câmara.** O pedido sem página fica marcado
   `sem_detalhe`, sai da frente da fila, volta a ser consultado em 30 dias e não conta como falha
   seguida.
3. **Um valor estranho não para o banco.** As conversões do `core.sql` viraram `try_cast`; o processar
   conta, por coluna, o que não converteu e avisa com o CSV. Nome de bairro usado em expressão regular
   passou a ser escapado.
4. **Regra que falha não some.** Os casos de uma regra que quebrou ficam como estavam no banco anterior
   (ativos continuam ativos). `sinais.erro` guarda desde quando; a `proveniencia.json` e o LEIAME do
   pacote marcam a regra como mantida do banco anterior, porque refazer pela proveniência (D43) não
   reproduz esses casos.
5. **Duas coletas no mesmo segundo não dividem pasta.** A pasta de uma coleta nunca é reaproveitada: se
   já existe, ganha sufixo `-2`, `-3`.

**Nos workflows (a ordem da D42 não muda).** O diagnóstico acumula num cache `diagnostico-`, salvo com
`if: always()`, para sair também quando a etapa falha. O `processar` roda depois da coleta em qualquer
conclusão (coleta que estourou o tempo não segura o dia; vale a última coleta boa de cada fonte) e usa
`slf atualizar --exigir-fontes`. O `publicar` roda também quando o `processar` falhou: os dados são os
do último pacote bom, o front é o do último site publicado (cache `site-`) e só o diagnóstico é novo.

**O que ficou de fora.** Guardar o diagnóstico numa Release (a página não conseguiria listar os
arquivos, e uma Release por dia se misturaria às de dados abertos); isolar o `core.sql` por fonte (o
ponto 3 resolve o caso apontado sem essa reforma); o teste "contrato com id repetido", que nunca falha;
gráfico, alerta e busca na página. Limitações aceitas: uma falha do `publicar` só aparece na página na
próxima publicação que der certo, e a falha do passo que põe o site no Pages não vira evento; se o
primeiro `processar` depois desta entrega falhar, o site no ar ainda não tem a página; um `publicar` e
uma coleta rodando ao mesmo tempo podem perder os eventos um do outro no cache.

**Ajuste de 16/12/2026.** Na primeira publicação com esta entrega, o GitHub negou as duas gravações de
cache do `publicar` (`diagnostico-` e `site-`) com o aviso "cache write denied: token has no writable
scopes", e o job ficou verde. Desde 26/06/2026 o Actions só grava cache, por padrão, nos gatilhos
`push`, `schedule` e `workflow_dispatch` (entre outros); num `workflow_run` o padrão é só leitura. Os
dois jobs do `publicar` passaram a declarar `cache-mode: write`. O risco que a regra do GitHub cobre
(cache gravado a partir de código de fora) não se aplica: o job só roda depois de um `processar` deste
repositório. O `processar`, que também é `workflow_run`, gravou os caches dele nesse mesmo dia sem a
chave. Com o `publicar` provado (os dois caches gravados no push seguinte), o job do `processar`
recebeu a mesma linha por garantia: se o GitHub passasse a negar, o site ficaria nos dados antigos sem
erro nenhum.

**Onde está.** `slf/diagnostico.py` e `slf diagnostico ...` em `slf/cli.py`; os eventos saem de
`slf/cli.py` (coleta), `slf/coletores/pncp.py`, `slf/coletores/camara.py`, `slf/processar.py` e
`slf/sinais.py`; a pasta única em `slf/raw.py`; a R07 em `slf/regras/R07-contratacao-direta.yaml`; a
página em `front/src/telas/diagnostico.tsx`. Design e plano em
`docs/superpowers/specs/2026-11-19-diagnostico-e-coleta-segura-design.md` e
`docs/superpowers/plans/2026-11-19-diagnostico-e-coleta-segura.md`.

### D46 · Bloco de padrão: o que mudou, comparado com quê, como foi calculado · 16/12/2026 · vale

**Problema.** O painel classificava bem (listas, rankings, selos), mas quase não mostrava padrão ao longo
do tempo. O Ruan pediu "resultado e método, não achismo e classificação", e visual antes de texto. A
crítica de design de 16/12 (29 de 40) trouxe ainda três pontos graves: a aba Sinais abria vazia no site
público sem explicar por quê, o selo vermelho "Alto" aparecia na mesma linha do nome da empresa, e a
ficha do fornecedor mostrava "Pago" maior que "Contratado" sem dizer que as fontes cobrem períodos
diferentes.

**Decisão: o bloco de padrão.** Todo padrão aparece no mesmo componente (`BlocoPadrao`), com quatro
partes fixas, nesta ordem: a **pergunta** como título; **uma frase** do que mudou, com o número e a
comparação; um **gráfico de colunas por ano** (`ColunasAno`); e **"Como foi calculado"**, recolhido, com
o que entra, o que fica de fora, a fonte e o limite do dado. Regras do bloco:

- A frase só compara **anos completos**. Ano parcial aparece no gráfico, hachurado e com a data até onde
  vai, e nunca entra na frase nem na linha de referência.
- A conta que escolhe o ano em destaque é feita no backend e testada no pytest. O front só monta a frase.
  A exceção são somas simples sobre uma lista que a tela já carrega (emendas por ano, pedidos por ano com
  o filtro de tema).
- Sem palavra de causa e sem adjetivo: o bloco descreve, quem lê conclui. Sem cores de alerta.
- Com menos de três anos completos não há destaque nem mediana. Sem nenhum ano completo, o bloco não
  aparece.
- Vale nos dois modos: nenhum padrão usa pessoa física nem sinal não revisado.
- **Toda conclusão é testada nos dados antes de ir para a tela.** Duas frases desta entrega caíram no
  teste: a concentração tinha o denominador errado na primeira conta, e os pedidos de 2022 chegaram a ser
  dados como "ano parcial" porque o primeiro pedido de providência daquele ano é o 937. A API da Câmara
  mostra 2021 terminando no 936: a numeração continua dentro da legislatura, e 2022 é ano inteiro.

**Os três padrões desta entrega.**

1. **Concentração dos pagamentos a empresas** (Fichas > Fornecedores, em qualquer ordem, e o
   gráfico em versão baixa, sem frase, no cartão "Quem mais recebeu" do Início: a frase falava de outro
   ano dentro de um cartão que tem ano no título). Parte do que a prefeitura pagou a empresas que ficou com as
   10 maiores, por ano. Empresa é o credor do TCE-RS que não é pessoa física nem repasse (órgão público
   ou banco), só no órgão prefeitura. Ano completo é o que tem pagamento em dezembro. A linha de
   referência é a mediana dos anos completos; o destaque é o ano completo mais longe da mediana dos
   outros, com 3 pontos ou mais de distância (empate: o mais recente). Vem em
   `inicio.recebeu.concentracao`.
2. **Emendas: indicado e transferido por ano de indicação** (Emendas; com um ano no filtro, o gráfico fica e
   destaca esse ano, como em Pedidos). A frase
   diz quanto de cada ano já chegou e o método avisa que a diferença entre anos não mede atraso.
3. **Pedidos por ano** (Pedidos, respeitando o filtro de tema). Só o ano corrente é parcial
   (`pedidos.cobertura`).

**Decisão: os três pontos graves da crítica.** (a) Linha de lista que tem nome de empresa não carrega
selo de gravidade nem cor de alerta: mostra só a área; a gravidade é da regra e fica no cartão e no
cabeçalho da regra. O selo "confirmado" perdeu o vermelho, porque no site público todo sinal mostrado é
confirmado ou encaminhado. (b) No modo público, sem sinal revisado, a aba Sinais explica que os sinais
esperam revisão humana e mostra as regras como "O que o painel olha". (c) Na ficha do fornecedor,
"Contratado" traz "PNCP, desde mm/aaaa" e "Pago" traz "TCE-RS, aaaa a aaaa", com a frase de que os dois
números não se comparam direto.

**Ficou de fora.** Pagamento por mês (o pico de dezembro) e contratação sem licitação por ano: os dois
pedem agregado novo no backend e uma tela para morar. Barras por ano na ficha do fornecedor, linha do
tempo dos sinais e recorrência por empresa. Os outros achados da crítica (19 de prioridade média e 10
de baixa).

**Onde está.** `front/src/componentes/padrao.tsx` (e as stories); `Consulta._concentracao` e
`_destaque_concentracao` em `slf/consultas.py`; as telas `inicio.tsx`, `fichas.tsx`, `emendas.tsx`,
`pedidos.tsx`, `sinais.tsx` e `sinal.tsx`. Plano em
`docs/superpowers/plans/2026-12-16-vistas-de-padrao.md`.

---

### D47 · Quatro padrões dos pagamentos a empresas, abrindo o Início · 16/12/2026 · vale

**Problema.** Depois da D46, o Ruan olhou o site e disse que "parece que não mudamos nada". Ele tinha
citado cinco tipos de padrão (concentração, ritmo dentro do período, começo contra fim, recorrência e
pico que não se repete) e só a concentração tinha chegado à tela. Os gráficos de Emendas e Pedidos são
totais por ano: mostram volume, não padrão.

**Decisão.** O Início abre com quatro blocos de padrão (D46), antes do cartão "Quem mais recebeu", um
por tipo que faltava. Todos usam o mesmo recorte da concentração: pagamentos da prefeitura a empresas
no TCE-RS, sem pessoa física e sem repasse (órgão público e banco). Os números de 16/12:

1. **Pico: "A prefeitura pagou mais a empresas em algum ano?"** Total pago a empresas por ano. 2024
   teve R$ 633,34 mi; os outros anos completos, entre R$ 297,66 mi e R$ 361,59 mi. O destaque é o ano
   completo a 1,5 vez ou mais da mediana dos outros (a régua em vezes serve para valor em reais; a de
   3 pontos, da D46, serve para porcentagem). O gráfico não leva linha de mediana: ela passava por cima
   dos rótulos das três colunas parecidas.
2. **Ritmo: "Dezembro pesa mais que os outros meses?"** Parte do pago a empresas no ano que saiu em
   dezembro. 2025 teve 9,4%; os outros anos, entre 13,1% e 17,0%. A linha de referência é 8,3%, o que
   cada mês teria se todos pagassem igual.
3. **Começo contra fim: "Quanto do ano é pago no primeiro semestre?"** Parte paga de janeiro a junho.
   2024 teve 30,8%; os outros anos, entre 43,4% e 45,6%. A linha de referência é 50%.
4. **Recorrência: "As empresas pagas são as mesmas de um ano para o outro?"** 318 empresas receberam
   em todos os 4 anos completos e ficaram com 73,5% a 81,4% do pago a empresas em cada ano. Não tem
   destaque: a série sobe e desce sem um ano que destoe, e a frase dá a faixa.

Regras que se somam às da D46:

- Dezembro e primeiro semestre só existem em ano completo: o ano parcial não aparece nesses dois
  gráficos. No total e na recorrência ele aparece hachurado.
- O bloco de recorrência só aparece com dois anos completos ou mais. O grupo "em todos os anos
  completos" pode encolher quando um ano novo fecha, e o método diz isso.
- Os valores são os de cada ano, sem correção pela inflação, e o método diz isso.
- A frase não aponta causa. O pico de 2024 e o primeiro semestre mais fraco do mesmo ano ficam
  descritos, sem explicação na tela.
- A régua do destaque virou uma função só (`_destaque_serie`), testada, em pontos ou em vezes.

**Conferência.** Os números da API foram refeitos numa conta separada no DuckDB (mês e ano tirados da
data do pagamento, recorrência por contagem de anos) e bateram em todos os anos. O total por ano é o
mesmo `total_empresas` da concentração, e há teste que trava essa igualdade. O `slf conferir` passou
na exportação pública.

**Ficou de fora.** O detalhe do pico: em 2024, 8 empresas com R$ 5 mi ou mais receberam 3 vezes ou
mais a própria mediana dos outros anos (R$ 247,5 mi juntas). Listar empresas ao lado de um pico pede
cuidado de linguagem e uma tela própria. Também o perfil mês a mês inteiro (um mapa de 12 meses por
ano) e a troca de empresas entre as 10 maiores de um ano para o outro.

**Onde está.** `Consulta._padroes_pagamentos` e `_destaque_serie` em `slf/consultas.py`, no campo
`inicio.recebeu.padroes`; `PadroesPagamentos` em `front/src/telas/inicio.tsx`; `frasePadrao` e `brlMi`
em `front/src/formato.ts`; testes em `tests/test_api.py`.

---

### D48 · Gasto da prefeitura por área, ano a ano · 16/12/2026 · vale

**Problema.** O Ruan pediu comparativos de gasto em educação, saúde e por bairro. O site só separava o
pago por quem recebeu (empresa), nunca por finalidade.

**Decisão.** Cada pagamento da prefeitura no TCE-RS já traz a função orçamentária (`ds_funcao`:
Educação, Saúde, Urbanismo...). Ela vira a tabela `core.despesa_funcao` (órgão, ano, função, pago) e
duas vistas:

1. **Contas abre com "Para que áreas foi o dinheiro da prefeitura em {ano}"**: barras das áreas no
   último ano completo, com o valor e a parte do total. Em 2025: Educação R$ 344,17 mi (36,4%),
   Administração R$ 163,29 mi (17,3%), Saúde R$ 157,35 mi (16,7%), Encargos Especiais R$ 105,51 mi
   (11,2%), de R$ 944,60 mi.
2. **"Compare uma área ano a ano"**: um seletor de área e dois botões, "Valor pago" e "Parte do total",
   sobre um bloco de padrão (D46). Exemplos de 16/12: em 2024, 29,6% do pago foi para Educação, contra
   36,4% a 38,7% nos outros anos completos; em 2024 a prefeitura pagou R$ 151,02 mi em Saneamento,
   contra R$ 23,94 mi a R$ 36,05 mi.

O Início ganha um cartão com as cinco maiores áreas do último ano completo e o link para Contas.

Regras:

- **Uma grafia só.** O TCE-RS escreve a função em maiúsculas e sem acento até 2024 ("EDUCACAO") e com
  acento desde 2025 ("Educação"). A tabela casa as duas pela lista oficial da Portaria MOG 42/1999;
  nome fora da lista fica como veio, e pagamento sem função vira "Sem função".
- **Fecha com o total.** Em cada ano, a soma das áreas é igual ao pago de `core.despesa_mes`, ao
  centavo. Há teste que trava isso.
- **Só a prefeitura.** Hospital Centenário (tudo em Saúde: R$ 186,8 mi em 2025), SEMAE e Câmara têm
  contas próprias no TCE-RS e não entram. Por isso o total por área (R$ 944,60 mi em 2025) é menor que
  a despesa paga do SICONFI na mesma tela (R$ 1,41 bi), que é a conta consolidada do município. A tela
  diz isso nos dois quadros.
- **Piso de 1%.** Área que não chega a 1% do total em nenhum ano completo entra somada em "Outras
  áreas" (dez áreas em 16/12: Habitação, Indústria, Trabalho...). Sem o piso, a régua do destaque
  apontava "anos fora do padrão" em séries de poucos mil reais.
- **Mesma régua da D47.** Destaque a 1,5 vez da mediana dos outros anos completos no valor, e a 3
  pontos na parte do total. Ano parcial hachurado, fora da frase. Sem correção pela inflação.
- **A frase não aponta causa.** Em 2024 o total pago foi maior (R$ 1,17 bi) e quase toda área tem
  destaque no valor; a parte do total é a vista que desconta isso.

**Gasto por bairro não existe na fonte.** Nenhuma base coletada classifica pagamento ou contrato por
bairro. Teste no texto: dos 690 contratos do PNCP, 82 citam o nome de um dos 24 bairros (R$ 80,4 mi de
R$ 712,7 mi, cerca de 11%), e 18 das 186 metas de emenda citam um. Nomes como Centro, Rio Branco e
Santos Dumont também são nome de rua. Um ranking de bairros por esse caminho mediria o que o texto
cita, não onde o dinheiro foi gasto. O que existe por bairro são os pedidos dos vereadores (D44).

**Conferência.** As áreas foram refeitas numa conta separada, direto do bruto (`staging.tce_operacao`,
nome sem acento, ano pela data), e bateram ao centavo em Educação, Saúde, Saneamento, Cultura e
Segurança Pública, em todos os anos. As 13 opções do seletor foram abertas nos dois botões, em 360 px,
claro e escuro, sem rótulo sobreposto. O `slf conferir` passou na exportação pública.

**Ficou de fora.** Os mínimos constitucionais (25% da receita de impostos em educação, 15% em saúde),
que entraram depois, na D49 (o texto original dizia que estavam nos Anexos 08 e 12 do RREO; a API do
SICONFI não traz esses anexos para o município, e os mínimos vêm do Anexo 14). Somar o Hospital Centenário à
Saúde da prefeitura: pede conferir repasses entre os dois para não contar duas vezes. Valor por
habitante e correção pela inflação.

**Onde está.** `core.despesa_funcao` em `slf/core.sql` (e no pacote público, `slf/pacote.py`);
`Consulta._areas` em `slf/consultas.py`, nos campos `contas.areas` e `inicio.areas`; `Areas` em
`front/src/telas/contas.tsx` e em `front/src/telas/inicio.tsx`; testes em `tests/test_tce.py` e
`tests/test_api.py`.

### D49 · Mínimos da lei em educação e saúde · 17/12/2026 · vale

**Problema.** A D48 mostra quanto a prefeitura pagou em cada área, mas não responde à pergunta que a lei
faz: o município aplicou em ensino pelo menos 25% da receita de impostos (Constituição, art. 212) e em
saúde pelo menos 15% (Lei Complementar 141/2012, art. 7º)? O Ruan pediu essa vista.

**O que os dados mostraram.** A API do SICONFI devolve zero linha do RREO Anexo 08 (ensino) e do
Anexo 12 (saúde) para São Leopoldo. O Anexo 14, o demonstrativo simplificado do RREO, traz os dois
mínimos prontos em todos os 29 bimestres de 2022 a 2026: o valor aplicado, o percentual mínimo e o
percentual aplicado. No fechamento de cada ano (6º bimestre):

| Ano | Ensino (mínimo 25%) | Saúde (mínimo 15%) |
|---|---|---|
| 2022 | 25,68% | 31,82% |
| 2023 | 25,96% | 32,24% |
| 2024 | 25,01% | 30,55% |
| 2025 | 25,03% | 32,05% |
| 2026, até o 5º bimestre | 23,27% | 34,80% |

Os bimestres do meio do ano têm valores que oscilam (a saúde de 2024 cai do 1º para o 2º bimestre), e o
mínimo é anual: só o fechamento responde à pergunta.

**Decisão.**

1. O coletor do SICONFI passa a pedir também o `RREO-Anexo 14`, no mesmo arquivo `rreo.json`. Mesma
   fonte, mesma API, um anexo a mais; a coleta local do SICONFI levou 1 min 30 s.
2. `core.receita` fica só com o Anexo 01, para o `core.resultado_anual` não mudar.
3. `core.minimo_legal` guarda uma linha por ano e área (`educacao`, `saude`), do último bimestre
   publicado: `aplicado`, `pct_minimo`, `pct_aplicado`. As contas são
   `MinimoAnualDasReceitasDeImpostosNaManutencaoEDesenvolvimentoDoEnsinoDemonstrativoSimplificado` e
   `AplicacaoTotalDasDespesasComAcoesEServicosPublicosDeSaude`.
4. Na aba Contas, depois do gasto por área, um Bloco de padrão (D46) para cada mínimo: colunas por ano
   com a linha do mínimo, a frase com o último ano completo, o mínimo e a faixa dos anos completos, e a
   lista dos anos completos abaixo do mínimo, se houver. Ano completo é o que tem o 6º bimestre; o ano
   aberto fica hachurado e fora da frase.
5. A tela diz "a prefeitura declarou": o número é dela, enviado ao Tesouro. Quem confere e julga o
   cumprimento é o TCE-RS. Sem cor de alerta e sem palavra de causa.
6. Sem o Anexo 14 no raw (coleta de antes desta decisão), a tabela fica vazia e a tela não mostra os
   blocos.

**Conferência.** Os dez pares de ano e área do banco local bateram com a resposta da API ao centavo e à
segunda casa do percentual. O teste do `core.resultado_anual` passou sem mudar. A tela foi aberta
pelo toque (Início > "Comparar as áreas ano a ano") em 360 px, claro e escuro, sem rótulo sobreposto
nem fora do gráfico. O `slf conferir` passou na exportação pública.

**Ficou de fora.** O mínimo de 70% do FUNDEB em remuneração dos profissionais da educação (está no mesmo
anexo: 77,35%, 85,57%, 87,74% e 83,47% de 2022 a 2025). O número apurado pelo TCE-RS, para pôr ao lado
do declarado. O andamento bimestre a bimestre dentro do ano.

**Onde está.** `ANEXOS_RREO` em `slf/coletores/siconfi.py`; `core.minimo_legal` em `slf/core.sql` (e no
pacote público, `slf/pacote.py`); `Consulta._minimos` em `slf/consultas.py`, no campo `contas.minimos`;
`Minimos` em `front/src/telas/contas.tsx`; testes em `tests/test_pipeline.py` e `tests/test_api.py`.

### D50 · Regra única das telas: cartão, gráfico, cor, lista e espaço · 17/12/2026 · vale (publicada em 17/12/2026 com o ok do Ruan; os pontos de "Ficou para o Ruan decidir" seguem abertos)

**Problema.** O Ruan olhou o site e disse que faltava coesão ("parece que o projeto não tem coesão de
frontend") e que faltava sentido nas cores ("falta semântica nas cores"; "utilize estudos, não achismos,
cite fontes bibliográficas"). A conferência das telas no ar confirmou cinco pontos: 1) o texto dentro dos
gráficos crescia com a largura da tela, porque o SVG era esticado; 2) a pergunta do cartão usava o estilo
de legenda (13 px, cinza), menor do que a resposta; 3) o verde era ao mesmo tempo link, filtro ativo,
número grande, barra e "chegou"; 4) o mesmo tipo de dado tinha desenhos diferentes (pizza em Emendas,
barras no Início e em Contas; listas soltas numa tela e dentro de cartão na outra; título ora dentro, ora
fora do cartão); 5) a linha de referência passava por cima dos números. O Início empilhava 13 blocos
do mesmo peso. Só a skill `impeccable` tinha sido usada; `emil-design-eng` e `transitions-dev`, não.

**Decisão.** Uma regra só, aplicada pelos componentes compartilhados, sem exceção por tela.

1. **Cartão.** Todo bloco é um `Cartao` com as mesmas partes, na mesma ordem: título dentro do cartão
   (Archivo 17 px, peso 600), controles que mudam só aquele cartão, resposta (frase ou número grande),
   gráfico ou lista, nota em cinza, "Como foi calculado" e link para o detalhe. Controle que muda a tela
   inteira (ano, busca, ordem) fica fora, no topo da tela.
2. **Lista e tabela.** Sempre dentro de um cartão com título, de borda a borda, com uma linha entre os
   itens. Em cada linha: nome à esquerda, número à direita, apoio em cinza embaixo.
3. **Grupos e espaço.** Tela com muitos cartões junta por assunto em `Grupo`, com título de 22 px. Entre
   cartões do mesmo grupo, 16 px. Entre grupos, 40 px acima do título e 12 px abaixo. O Início ficou com
   cinco grupos (pagamentos a empresas, para onde foi o dinheiro, emendas, pedidos, contas) e Contas com
   três (para onde foi o dinheiro, mínimos da lei, gasto com pessoal). A ordem dos blocos não mudou.
4. **Qual gráfico.** Ano a ano: colunas (`ColunasAno`). Partes de um todo e rankings: barras horizontais
   da maior para a menor, com o valor escrito. Quanto de um todo chegou: barra de progresso. Valor contra
   limites da lei: medidor e série com as linhas dos limites. Pizza não entra: a de Emendas por área virou
   barras, com as 13 áreas da fonte e a parte de cada uma (isto troca a escolha da D36; ver "Ficou para o
   Ruan decidir").
5. **Texto do gráfico.** O gráfico é desenhado na largura real do cartão, então o texto segue a escala do
   site em qualquer tela: 12 px. Quando o valor não cabe na coluna, a letra diminui até o piso de
   9,5 px. Medido em 360 px: nos três gráficos com cinco colunas e valor em reais (total pago a
   empresas no Início, emendas por ano, gasto de uma área em Contas) o valor fica em 9,5 ou 10 px; em
   todos os outros, 12 px. O ano fica sempre em 12 px e a nota do ano parcial em 10,5 ou 11 px.
6. **Linha de referência.** A legenda da linha (nome e valor) fica fora do desenho, acima dele. O número
   de uma coluna que cairia em cima da linha sobe para cima dela.
7. **Cor.** Cada cor responde a uma pergunta e não aparece fora dela (tabela abaixo). Links, abas,
   filtros, botões e o número grande usam a cor do texto: link com sublinhado, filtro ativo com fundo
   invertido, aba ativa em negrito com traço. Sem destaque na frase, todas as colunas ficam cinza (antes,
   `forte = destaque === undefined || ...` pintava todas). Todo gráfico com mais de uma cor tem legenda
   curta, e todo limite tem nome, valor e traço próprio.
8. **Movimento.** Discreto e com motivo: o botão encolhe a 0,97 ao toque (160 ms); cor de filtro, aba e
   link troca em 150 ms; a barra cresce e o "Como foi calculado" abre em 250 ms, pela altura da grade,
   sem medir nada. Curva de saída `cubic-bezier(0.23, 1, 0.32, 1)`; nada de `transition: all`; realce de
   mouse só em aparelho com mouse. Com `prefers-reduced-motion`, o movimento some e fica só a troca de
   cor e de opacidade. Nenhuma biblioteca nova.

**O que cada cor diz.**

| Cor | Variável | Significa | Onde | Onde nunca |
|---|---|---|---|---|
| Cinza | `--dado-contexto` | comparação | anos e itens que a frase não destaca; rankings | |
| Azul | `--dado-foco` | o dado de que a frase fala | um ano, o valor atual | interface, categorias |
| Verde | `--dado-cumprido` | chegou ou foi cumprido | emenda transferida; número declarado igual ou acima do mínimo da lei | pagamento comum, pedidos, links, número grande |
| Âmbar | `--limite-atencao` | perto do limite | linhas de alerta e prudencial; sinal de atenção | decoração |
| Vermelho | `--limite-maximo` | limite da lei | linha do máximo; sinal alto | barra; tela com nome de pessoa ou empresa |

Valores (claro / escuro): cinza `#8c939a` / `#6b7178`, azul `#2a78d6` / `#5b9df0`, verde `#0a7a52` /
`#3dd68c`, âmbar `#b54708` / `#f2b37a`, vermelho `#b42318` / `#f59a8f`.

**O que os estudos sustentam.**

1. Destacar só o que importa, com uma cor, junto com título e anotação, melhorou a lembrança do padrão.
   Os autores testaram o conjunto, não a cor sozinha. [1]
2. Verde e vermelho já têm sentido: em testes de tempo de reação, vermelho ligou-se a fracasso e a
   palavras negativas; verde, a palavras de sucesso. [2]
3. Vermelho em dado financeiro muda a decisão de quem lê (oito experimentos; efeito fraco na China e
   ausente em daltônicos; azul e amarelo não causaram o mesmo). O contexto era investimento, não gasto
   público. [3] Por isso o vermelho fica só no limite da lei e nunca em barra nem em nome.
4. O sentido de uma cor vem do conjunto de cores e conceitos do mesmo sistema. [4] [5] Que por isso a
   mesma cor não pode trocar de função entre telas é inferência nossa, não resultado dos artigos.
5. Cor que combina com o conceito acelera a leitura, comparada com uma paleta padrão. [6]
6. Posição e comprimento são lidos com mais precisão do que ângulo e área: barra no lugar de pizza. [7]
7. Cor nunca sozinha: cerca de 8% dos homens e 0,4% das mulheres de origem europeia têm deficiência
   vermelho-verde. [8] A WCAG 2.2 proíbe cor como único meio de informar (1.4.1) e pede contraste de 3:1
   em gráficos (1.4.11). [9]

**Teste nas nossas cores.** `python3 scripts/teste-cores.py` (só biblioteca padrão): contraste WCAG de
cada cor com o cartão e distância entre cada par em OKLab (x100), na visão normal e nas simulações de
protanopia, deuteranopia e tritanopia de Machado et al. [10].

- Contraste com o cartão: todas acima de 3:1 nos dois temas. O menor é o cinza no claro, 3,1.
- Azul e cinza: 15 a 20 na visão normal, protanopia e deuteranopia; 11 (claro) e 18 (escuro) em
  tritanopia.
- Verde e vermelho no tema escuro: 25 na visão normal e **1** em deuteranopia. Ficam iguais.
- Âmbar e vermelho: 3 a 8 em todos os casos. Próximos até na visão normal.

Consequência: verde nunca se distingue de vermelho ou âmbar só pela cor. Todo limite tem nome e valor
escritos e traço próprio (alerta pontilhado, prudencial tracejado, máximo contínuo e mais grosso).

**O que os estudos não provam.** Que azul seja "a" cor certa para o destaque: é escolha do projeto, que
passou no teste e não é a cor do efeito descrito em [3]. Nada foi medido com moradores de São Leopoldo
nem com dados do Brasil. Os efeitos do vermelho sobre desempenho intelectual têm replicações que
falharam e não foram usados. Dos artigos [1] a [8] e [10] foram lidos os resumos, não os textos
completos; a [9] foi lida na fonte.

**Casos que a regra de cores não cobria, e como ficaram.**

- Situação de pedido ("Encaminha para pauta") e status da revisão ("novo", "descartado"): texto e chip
  neutros, sem cor. O painel não sabe se o pedido foi atendido.
- Chip de contrato ("emergencial", "sem licitação"): neutro. O sinal é que diz se há ponto de atenção.
- Estado do sistema no Diagnóstico e em Fontes: "ok" verde (a coleta chegou), "aviso", "com problemas"
  e "sem coleta" âmbar, "falhou" e "erro" em chip invertido, sem vermelho. Vermelho é só limite da lei.
- Severidade do sinal: texto âmbar (atenção) ou vermelho (alto) só na lista de regras e na tela da regra.
  Na tela de um caso, que traz nome de empresa ou de pessoa, a severidade aparece sem cor.
- Passos do rastro da emenda: anel cheio na cor do texto quando a fonte confirma, anel tracejado cinza
  quando a ligação é incerta. A forma diz, não a cor.
- Avisos: fundo cinza. Erro de carregamento: o mesmo fundo com contorno de 1 px.
- Mínimos da lei (D49): a coluna verde diz só "declarado igual ou acima do mínimo", com legenda. Quem
  julga o cumprimento continua sendo o TCE-RS.

**O que cada skill trouxe.** `impeccable`: a anatomia única do cartão, a hierarquia por tamanho e peso
(título maior que a legenda), os grupos com mais espaço entre assuntos do que dentro deles, o fim da
faixa colorida na lateral de cartão e das listas soltas. `emil-design-eng`: movimento só com motivo,
toque a 0,97, curva de saída, nada de `transition: all`, realce de mouse só com mouse. `transitions-dev`:
o abre e fecha do "Como foi calculado" pela grade, os tempos de 150 e 250 ms e o corte de movimento com
`prefers-reduced-motion`.

**Conferência.** Em 360 px, nos dois temas, pelo caminho de toques a partir do Início: as seis abas,
todos os filtros de ano, os seletores de tema e de área, "Valor pago" e "Parte do total", os links
internos do Início e as telas de detalhe (emenda, parlamentar, fornecedor, vereador, regra, caso, Fontes
e Diagnóstico). Nenhuma rolagem lateral, nenhum texto de gráfico sobreposto ou fora do desenho, nenhum
número cortado pela linha de referência, nenhuma lista fora de cartão. Dados, contas e textos das frases
não mudaram; dois textos de estado vazio são novos ("Ainda não há anos completos desta área para
comparar." e "Sem contrato no PNCP.").

**Ficou para o Ruan decidir.** 1) A pizza de Emendas por área (D36, que ele preferiu) virou barras: se
ele quiser a pizza de volta, a D36 volta a valer nesse ponto. 2) O número grande perdeu a cor de destaque
da D39. A publicação foi aprovada pelo Ruan em 17/12/2026 ("Pode pushar").

**Ficou de fora.** Medir a leitura com pessoas. Animar a troca de número. Ler os artigos completos.

**Onde está.** Variáveis em `front/src/tokens.css`; estilos em `front/src/estilo.css`; `Cartao`, `Grupo`,
`Numeros`, `Barra`, `BarrasValor` e `Detalhe` em `front/src/componentes/cartoes.tsx`; `Legenda` em
`componentes/legenda.tsx`; `ColunasAno` e `BlocoPadrao` em `componentes/padrao.tsx`; `useLargura` em
`componentes/largura.ts`; `AreasEmendas` em `componentes/graficos.tsx`; `MedidorLRF` em
`componentes/medidor.tsx`. No Storybook: "Fundamentos/Regra" e "Fundamentos". Teste das cores em
`scripts/teste-cores.py`.

**Referências.**

1. AJANI, K. et al. Declutter and Focus: Empirically Evaluating Design Guidelines for Effective Data
   Communication. IEEE Transactions on Visualization and Computer Graphics, v. 28, n. 10, p. 3351-3364,
   2022. https://doi.org/10.1109/TVCG.2021.3068337
2. MOLLER, A. C.; ELLIOT, A. J.; MAIER, M. A. Basic hue-meaning associations. Emotion, v. 9, n. 6,
   p. 898-902, 2009. https://doi.org/10.1037/a0017811
3. BAZLEY, W. J.; CRONQVIST, H.; MORMANN, M. Visual Finance: The Pervasive Effects of Red on Investor
   Behavior. Management Science, v. 67, n. 9, p. 5616-5641, 2021. https://doi.org/10.1287/mnsc.2020.3747
4. SCHLOSS, K. B. et al. Color inference in visual communication: the meaning of colors in recycling.
   Cognitive Research: Principles and Implications, v. 3, art. 5, 2018.
   https://doi.org/10.1186/s41235-018-0090-y
5. MUKHERJEE, K. et al. Context Matters: A Theory of Semantic Discriminability for Perceptual Encoding
   Systems. IEEE Transactions on Visualization and Computer Graphics, v. 28, n. 1, p. 697-706, 2022.
   https://doi.org/10.1109/TVCG.2021.3114780
6. LIN, S. et al. Selecting Semantically-Resonant Colors for Data Visualization. Computer Graphics
   Forum, v. 32, n. 3, p. 401-410, 2013. https://doi.org/10.1111/cgf.12127
7. CLEVELAND, W. S.; MCGILL, R. Graphical Perception: Theory, Experimentation, and Application to the
   Development of Graphical Methods. Journal of the American Statistical Association, v. 79, n. 387,
   p. 531-554, 1984. https://doi.org/10.1080/01621459.1984.10478080
8. BIRCH, J. Worldwide prevalence of red-green color deficiency. Journal of the Optical Society of
   America A, v. 29, n. 3, p. 313-320, 2012. https://doi.org/10.1364/JOSAA.29.000313
9. W3C. Web Content Accessibility Guidelines (WCAG) 2.2, critérios 1.4.1 e 1.4.11.
   https://www.w3.org/TR/WCAG22/
10. MACHADO, G. M.; OLIVEIRA, M. M.; FERNANDES, L. A. F. A Physiologically-based Model for Simulation of
    Color Vision Deficiency. IEEE Transactions on Visualization and Computer Graphics, v. 15, n. 6,
    p. 1291-1298, 2009. https://doi.org/10.1109/TVCG.2009.113

---

### D51 · Capa do cartão: manchete, número de cartaz e a prova embaixo · 17/12/2026 · vale (publicada em 17/12/2026 com o ok do Ruan; os pontos de "Ficou para o Ruan decidir" seguem abertos)

**Problema.** Os cards para Instagram (protótipo em `scripts/cards.py`) dizem uma coisa só, com uma
manchete e um número enorme. O Ruan perguntou: "E se mudássemos a estética do site pra isso? Ao invés
desses gráficos?". No site, o número da resposta ficava dentro de uma frase de 15 px ou num número de
26 px, e o gráfico ocupava quase todo o cartão: quem passa o dedo vê barras antes de saber o que elas
dizem. Tirar o gráfico, porém, tiraria a prova: o projeto mostra de onde o número vem.

**Decisão.** O cartão que responde com um número ganha uma capa, e o gráfico fica, embaixo dela. Teste
nos quatro padrões do Início (commit `1ccb434`), aprovado pelo Ruan ("Boa"), e depois levado às outras
telas.

1. **Ordem do cartão com capa.** Manchete (o título do cartão, 22 px, peso 700: o começo da frase ou o
   nome do número), número de cartaz, nota (o resto da frase, com os números de comparação em negrito),
   um fio, e a prova: controles daquele cartão, gráfico, lista ou medidor. Depois, "Como foi calculado"
   e o link. Isto troca a ordem do item 1 da D50 só nesses cartões: os controles descem para junto do
   gráfico que eles mudam, para não cortar a frase entre a manchete e o número.
2. **Número de cartaz.** Archivo 800, na cor do texto (a D50 já tirou a cor do número grande), numa
   linha só, com teto de 72 px (`--t-capa`). O tamanho sai da largura do cartão e do número de letras
   (consulta de contêiner em `.capa-medida`), sem medir nada com script: "55,0 %" chega a 72 px e
   "R$ 944,60 mi" fica menor, sempre cabendo em 360 px. "R$", "mi", "%", "dias" e "pedidos" vão ao
   lado, menores (0,42 do tamanho) e em cinza.
3. **A frase é a mesma.** Manchete + número + nota, lidos em sequência, dão a frase que já existia
   (`partesPadrao` e `partesConcentracao` em `formato.ts` cortam a frase em partes; `frasePadrao`
   continua igual). Dados e contas não mudaram. Nos mínimos da lei a manchete mantém "a prefeitura
   declarou ter aplicado" (D49: quem julga é o TCE-RS).
4. **Quem ganha capa.** Todo cartão cuja resposta é um número: os padrões ano a ano, a concentração nas
   10 maiores empresas, os totais de Emendas e de Pedidos, a área e os mínimos em Contas, o gasto com
   pessoal, e no Início também quem mais recebeu, emendas, pedidos parados, partido que mais pediu e
   folha. Na tela de um caso de sinal, o valor observado usa o mesmo número de cartaz, no lugar do
   antigo `.valor-grande`.
5. **Quem não ganha.** Cartão sem número para destacar continua com pergunta e frase: "para que áreas
   foi o dinheiro", bairros, listas, rastro da emenda, e o padrão sem ano que se destaque (ex.: tema
   de pedidos sem ano completo maior que os outros).
6. **Movimento.** Na entrada da tela, manchete, número e nota aparecem em sequência (40 ms entre um e
   outro, 250 ms, curva de saída da D50). Trocar um filtro troca o número sem animar de novo. Com
   `prefers-reduced-motion`, nada se move.

**O que cada skill trouxe.** `impeccable`: nada de rótulo pequeno em cima do título nem letra
monoespaçada de enfeite; número gigante só onde o cartão de fato responde com um número; teto de
tamanho (72 px) e o detector sem achados. `emil-design-eng`: o tamanho do número calculado pela
largura do cartão, o número numa linha só, sem animar de novo a cada filtro, e os controles ao lado do
gráfico que eles mudam. `transitions-dev`: a entrada em sequência com `@starting-style`, os 40 e
250 ms e o corte com `prefers-reduced-motion`.

**Conferência.** Na cópia local, com os dados públicos, em 360 px, claro e escuro, pelo caminho de
toques a partir do Início: as abas, os links internos do Início, todos os anos em Emendas e em Pedidos,
os 15 temas, as 13 áreas com "Valor pago" e "Parte do total", "Como foi calculado" e a tela de um
vereador. Nenhum número cortado, nenhuma rolagem lateral. A tela de um caso de sinal foi vista só numa
cópia local em modo privado (a cópia pública não tem sinais), em 360 px claro, e a cópia foi apagada.
Não conferido na cópia local: leitor de tela, movimento a olho, 1440 px além de três fotos. O site no
ar é conferido depois da publicação, pelo mesmo caminho de toques.

**Custo.** As telas ficam mais altas: o Início em 360 px passou de 5.179 para 5.891 px (cerca de 14%).
A pergunta do cartão some nos cartões com capa; a manchete faz o papel dela.

**Ficou para o Ruan decidir.** 1) A publicação foi aprovada pelo Ruan em 17/12/2026 ("Pode
pushar"). 2) "Parados na Câmara há mais de N dias: 0 pedidos" agora aparece em tamanho de cartaz,
enquanto a nota do mesmo cartão diz que a situação de milhares de pedidos ainda está sendo conferida:
pode voltar a ser frase. 3) Na tela de um caso de sinal, o valor observado fica em até 72 px embaixo
do nome de uma empresa ou pessoa (cor do texto, sem vermelho): pode ficar menor só ali. 4) O título do
grupo e a manchete têm os dois 22 px.

**Ficou de fora.** Capa nas fichas de fornecedor e de parlamentar. Animar a troca de número. Os cards
de Instagram continuam um protótipo à parte.

**Onde está.** `CartaoCapa`, `NumeroCapa` e o tipo `Capa` em `front/src/componentes/cartoes.tsx`;
`capaPadrao` e `BlocoPadrao` em `componentes/padrao.tsx`; `separarUnidade`, `partesPadrao` e
`partesConcentracao` em `front/src/formato.ts`; estilos "Capa (D51)" em `front/src/estilo.css`;
`--t-capa` em `tokens.css`. No Storybook: "Fundamentos/Regra", história 6, e as histórias de capa em
"Cartões do Início" e "Padrões".

---

### D52 · TCE-SP: despesas por órgão, mês e evento · 17/12/2026 · vale (cópia local de Macaubal)

**Problema.** O TCE-RS só cobre o Rio Grande do Sul. Para Macaubal (SP), a despesa por credor não
pode vir dos zips do TCE-RS; o Tribunal de Contas do Estado de São Paulo publica uma API aberta de
despesas por município, ano e mês, sem login. Fonte liberada pelo Ruan em 17/12/2026 só para esta
cópia local.

**Decisão.** Um coletor novo, `slf/coletores/tce_sp.py`, ativado pela seção `tce_sp` de
`config/ente.yaml` (`municipio: macaubal`, `prefeitura: PREFEITURA MUNICIPAL DE MACAUBAL`) no lugar de
`tce_rs`. A fonte continua chamada `tce` (raw, staging, API e regras existentes), sem tocar no
coletor do TCE-RS. Uma chamada por ano e mês em
`https://transparencia.tce.sp.gov.br/api/json/despesas/{municipio}/{ano}/{mes}`; cada resposta é
guardada como JSON imutável (`{ano}-{mes}.json`) com manifest. Mês sem despesa vem `200 []` e é
guardado como lista vazia; 404 ou resposta que não é lista falha a coleta inteira e mantém a anterior
(o `_OK` só fecha no fim). Como no TCE-RS, o ano corrente e o anterior são baixados de novo a cada
coleta (o município manda correções depois); anos mais velhos são reaproveitados da última coleta boa.

Os campos do TCE-SP viram as colunas de `staging.tce_operacao` (`_carregar_tce_sp` em
`slf/processar.py`, `traduzir_linha` no coletor): `orgao` pelo nome; `evento` Empenhado/Reforço/Anulação
viram E (`Anulação` entra negativa em `vl_empenho`, como o estorno do TCE-RS), `Valor Liquidado` vira
L e `Valor Pago` vira P mantendo o sinal que a fonte manda (o TCE-SP já traz valores negativos em
`Valor Pago` e `Valor Liquidado`); `dt_emissao_despesa` dd/mm/aaaa vira `dt_operacao` ISO e
`vl_despesa` com vírgula decimal vira valor com ponto. `orgao_codigo` é um código estável de 6
dígitos derivado do nome normalizado (`codigo_orgao`), usado também por `consultas._prefeitura_do_config`
para achar a prefeitura configurada. O pagamento continua contando no ano e mês da data da despesa,
lendo todos os arquivos mensais: correções que chegam em meses posteriores com data antiga entram no
mês da data, como no TCE-RS (D44). `id_fornecedor` com `PESSOA FÍSICA - <código>` e
`IDENTIFICAÇÃO ESPECIAL - SEM CPF/CNPJ - <código>` vira `tp_pessoa = 'PF'` sem documento (o número é
código interno, não CPF; nunca entra em `cnpj_cpf`, D40); `CNPJ - PESSOA JURÍDICA - <14 dígitos>` vira
PJ com o CNPJ. `ds_funcao` fica nula e o core agrupa em "Sem função"; `licitacao`, `historico`,
`nr_pagamento` e `cd_credor` não existem na fonte e ficam nulos.

**O que ficou de fora.** A função orçamentária por pagamento (o TCE-SP não manda; a aba de áreas mostra
só "Sem função" até outra fonte), a licitação/contrato do empenho, o histórico e o portal da
transparência municipal. O TCE-SP cobre com uma API todos os municípios paulistas; para outra cidade de
SP, bastam `tce_sp.municipio` e `tce_sp.prefeitura`.

**Onde está.** `slf/coletores/tce_sp.py`; dispatcher em `slf/coletores/tce.py`; `_carregar_tce_sp` em
`slf/processar.py`; link e prefeitura em `slf/consultas.py`; `config/ente.yaml` (`tce_sp`); testes em
`tests/test_tce_sp.py` com fixtures reais só de PJ em `tests/fixtures/tce_sp/` (CNPJs públicos, sem
CPF nem nome de pessoa física).

**Conferência (17/12/2026).** Coleta local de 72 meses (2021-01 a 2026-12): 168.535 linhas, 3 órgãos
(Prefeitura, Câmara, Fundo Municipal de Seguridade Social). Pagamento da prefeitura em janeiro de 2025:
R$ 2.167.617,05 no `core.despesa_mes` e a mesma soma no `Valor Pago` da API. O banco tem 320 linhas de
`Valor Pago` nesse mês contra 314 no arquivo de janeiro; as 6 a mais são correções reais vindas dos
arquivos de fevereiro e novembro, com data de janeiro, que somam zero.

---

### D53 · Câmara de Macaubal: portal Instar, listagem HTML paginada · 17/12/2026 · vale (cópia local de Macaubal)

**Problema.** A Câmara de Macaubal (SP) não usa Legiflow nem SAPL; o site é o portal Instar Tecnologia
(`https://camaramacaubal.sp.gov.br/`), cujo `robots.txt` proíbe `/arquivos/`, `/editais/`,
`/fotos/`, `/publicos/`, `/uploads/`, `/portal/download/` e `/imgeditor/`. O JSON de "dados abertos"
do próprio portal (`/portal/dados-abertos/proposicoes/{ano}`) é incompleto: sem id, autor e data,
com linhas repetidas. A listagem pública paginada (`/portal/proposicoes`, 12 páginas de 50) traz id,
tipo, número, data, situação, ementa e autores de todas as 561 proposições.

**Decisão.** Um coletor novo, `slf/coletores/camara_instar.py`, ativado por `camara.sistema: instar`
em `config/ente.yaml` (dispatcher em `slf/coletores/camara.py`); a fonte continua chamada `camara`.
Só lê `/portal/...`: a página 1 em `/portal/proposicoes` e as demais em
`/portal/proposicoes/{pagina}/0/.../0`; cada página vira HTML imutável em `paginas/proposicoes-NN.html`
com manifest. Vereadores vêm de `/portal/vereadores/carregar/31/` (2021–2024) e `/32/` (2025–2028);
comissões de `/portal/comissoes`. Nada de foto nem arquivo bloqueado pelo robots.

- **Número e ano.** O número são os dígitos iniciais do campo Número (`5A/2023` vira 5,
  `7LEG/2024` vira 7); quando o campo é `-`, só para Indicação/Pedido de Providência o número sai do
  título (`INDICAÇÃO Nº 25`). O ano vem do denominador `N/ANO` quando existe; senão da data. Isso
  evita que um erro de digitação de data mude o ano de uma proposição.
- **Autores.** O campo Autor repete `Nome (Autor)`; a comissão indicada na ementa não vira autora.
  O partido do vereador vem do mandato do ano da proposição (31 até 2024, 32 depois), o que resolve
  os dois vereadores reeleitos que trocaram de partido/cargo. Nome sem correspondência no mandato
  procura no outro mandato. Indicação antiga sem autor fica sem autor (não se inventa).
- **Ids internos.** Vereador mantém o id público do portal. Comissão usa `9_000_000 + id` público,
  Executivo `9_100_000` e Mesa Diretora `9_100_001`, para não colidir com ids de vereador; esses ids
  nunca são apresentados como id da fonte.
- **Tramitação.** A situação é a da listagem (`Encaminhado`, ou nula quando `-`); o portal não dá a
  data da mudança, então `situacao_data` e `data` ficam nulas e `verificado_em` é a data da coleta.
  Uma linha em `tramitacoes` por proposição com situação.
- **Pedidos.** Só `Indicação` entra em `core.pedido` (`Pedido de Providência` não existe no Instar).
  `destinatario` e `updated_at` ficam nulos; `url` aponta para `/portal/proposicao/{id}`.
- **Bairros e fotos.** O portal não publica lista oficial de bairros: `bairros.json`,
  `proposicao_bairro.json` e `core.bairro` ficam vazios. Fotos não são baixadas (`/fotos/` proibido).
- **Volume.** A coleta falha e mantém a anterior se a listagem vier sem proposições, se um ano
  desaparecer ou se a contagem cair à metade; se o total declarado na página diferir dos ids
  distintos, registra aviso.

**O que ficou de fora.** Bairro de cada pedido (não há lista oficial), data da situação, data de
atualização, destinatário, fotos e o detalhe de cada proposição (não é baixado). Como a Câmara de
Macaubal não tem sistema com API de bairro, a aba Pedidos mostra os totais por tema e autor, sem mapa
por bairro, até existir fonte oficial de bairros.

**Onde está.** `slf/coletores/camara_instar.py`; dispatcher em `slf/coletores/camara.py`;
`config/ente.yaml` (`camara: {sistema: instar, site: https://camaramacaubal.sp.gov.br}`); testes em
`tests/test_camara_instar.py` com fixtures em `tests/fixtures/camara_instar/` e rota fake no
`tests/conftest.py`; linha de Instar em `docs/replicar.md`.

**Conferência (17/12/2026).** Coleta local `data/raw/camara/2026-12-17T221132`: 12 páginas, 561
proposições distintas (a página declara 561). Por tipo: 381 PL, 129 IND, 23 MOC, 22 REQ, 3 PRC, 3 PRE.
Indicações por ano: 25 em 2021, 15 em 2022, 17 em 2023, 5 em 2024, 39 em 2025 e 28 em 2026 (bate com
a contagem independente no HTML). `core.proposicao` 561, `core.pedido` 129, `core.pedido_autor` 104
(25 indicações antigas sem autor), `core.vereador` 22, `core.bairro` 0; 90 pedidos com situação
`Encaminhado`. API `/api/pedidos` respondeu 129 e `uv run pytest -q` (226 testes) e
`uv run ruff check .` passaram.

---

### D54 · Macaubal nos textos, bairros e repasses · 17/12/2026 · vale (cópia local de Macaubal)

**Problema.** O código herdado de São Leopoldo ainda tinha a lista de grafias de bairros de lá em
`slf/bairros.yaml`, o CNPJ do IAPS e o padrão do Banrisul em `slf/repasses.yaml`, além de nomes de
São Leopoldo no README, no pyproject, no package.json, no título da tela provisória e nos textos das
telas (TCE-RS, SEMAE, Hospital Centenário). Com dados de Macaubal, isso marcaria como repasse o que
não é (ou deixaria de marcar o fundo de previdência local) e mostraria ao morador nomes de outra
cidade.

**Decisão.**

- `slf/bairros.yaml` fica vazio (`{}`): o portal Instar da Câmara não publica lista oficial de
  bairros nem manda bairro por API. Sem lista confirmada, bairro não é inventado; quando houver
  lista oficial, cada bairro entra como chave e as outras grafias como apelidos. Os testes que
  exercitam bairro usam a lista sintética da fixture da Câmara, não a de São Leopoldo.
- `slf/repasses.yaml`: o CNPJ do instituto de previdência passa a ser o do Fundo Municipal de
  Seguridade Social de Macaubal, `16731985000165` (conferido nos fornecedores do TCE-SP e na lista
  de CNPJs de Macaubal já verificada na Fase 1), com o apelido `^FMSS` (sigla que o TCE-SP usa em
  `FMSS-FUNDO MUNIC.SEGURIDADE SOCIAL`). Remove o `^BANRISUL` (banco do RS, ausente dos 2.501 nomes
  distintos de fornecedores do TCE-SP de Macaubal); os demais padrões servem para qualquer estado.
- Textos: README, `pyproject.toml` (`financas-macaubal`), `front/package.json` e
  `front/package-lock.json` (`financas-macaubal-front`), `uv.lock` e o título de `slf/web/index.html`
  viram Macaubal. Nas telas, `TCE-RS` vira `TCE-SP`, as descrições das fontes deixam de citar SEMAE e
  Hospital Centenário (PNCP: órgãos cadastrados; Câmara: indicações, situação, vereadores e
  comissões; TCE: prefeitura, Câmara e fundos) e a nota de contas por área passa a dizer que Câmara
  e fundos municipais prestam contas à parte. Nenhum desenho ou componente mudou.
- `CLAUDE.md` ganha no topo a identificação de Macaubal; o restante das notas do projeto original,
  `docs/superpowers/` e os dados sintéticos de `tests/` e `docs/decisoes.md` ficam como referência
  histórica.

**O que ficou de fora.** Lista de bairros (não há oficial) e a substituição de dados de exemplo do
Storybook (`graficos.stories.tsx`), que são amostra de componente, não tela do painel. O
reaproveitamento de dados do TCE-RS e dos testes de fixture continua como está: é herança do código
original, não dado exibido de Macaubal.

**Onde está.** `slf/bairros.yaml`, `slf/repasses.yaml`, `tests/test_tce.py`, `README.md`,
`pyproject.toml`, `uv.lock`, `front/package.json`, `front/package-lock.json`, `slf/web/index.html`,
`front/src/` (telas e `formato.ts`) e `CLAUDE.md`.

**Conferência (17/12/2026).** `uv run slf atualizar` com as listas novas: `staging.repasse_cnpj` só
com `16731985000165`; entre os credores do TCE-SP, `FMSS-FUNDO MUNIC.SEGURIDADE SOCIAL` e `FUNDO
MUNICIPAL DE SEGURIDADE SOCIA` ficam como repasse, e nenhum Banrisul aparece. `core.bairro` e
`core.pedido_bairro` seguem com 0 linhas (o painel fica sem bairro). `uv run pytest -q` (226) e
`uv run ruff check .` passam; `npx tsc --noEmit` no front (Node 24) passa.

### D55 · TCE-SP: CPF do titular no nome de PJ conta como pessoa física · 17/12/2026 · vale (cópia local de Macaubal)

**Problema.** O TCE-SP manda MEI e empresário individual como pessoa jurídica, mas com o CPF inteiro
do titular no fim do nome ("FULANO DE TAL - 123.456.789-01" ou "FULANO DE TAL CPF 123.456.789-01").
Em 17/12/2026 eram 200 nomes distintos e 10.516 linhas de `staging.tce_operacao`, todos com
`tp_pessoa` diferente de PF. O `sem_cpf` já mascara o número em qualquer modo, mas o nome da pessoa
ficaria à mostra no modo público, como se fosse empresa.

**Decisão.** `eh_pessoa_fisica` (topo de `slf/core.sql`) passa a tratar como pessoa física, por
precaução, todo nome com um CPF de 11 dígitos, com ou sem pontuação, isolado por caractere que não
seja letra ou número. CNPJ formatado ou de 14 dígitos não casa. Vale para todas as fontes, como os
formatos já cobertos de PNCP e TCE-RS (D40, D44).

**Onde está.** `slf/core.sql` e `tests/test_tce_sp.py::test_pj_com_cpf_do_titular_no_nome_conta_como_pessoa_fisica`.

**Conferência (17/12/2026).** Contagem acima feita no `data/slf.duckdb` local; `uv run pytest -q` e
`uv run ruff check .` passam. A Fase 5 confere no export público que nenhum desses nomes aparece.

---

### D56 · TCE-SP: raiz do CNPJ do MEI separada por espaços conta como pessoa física · 18/12/2026 · vale (cópia local de Macaubal)

**Problema.** O TCE-SP também manda a raiz do CNPJ do MEI/empresário individual separada por
espaços no lugar dos pontos ("12 345 678 FULANO DE TAL"), formato que `eh_pessoa_fisica` e
`_MEI_NOVO` não reconheciam. No export público esses nomes saíam como empresa. Nos dados locais de
18/12/2026, 1.069 linhas de `staging.tce_operacao` (75 nomes, 68 documentos) usavam raiz com espaço
ou ponto, e 33 documentos (613 linhas) ainda não eram pessoa física pela regra anterior.

**Decisão.** `eh_pessoa_fisica` (`slf/core.sql`) e `_MEI_NOVO` (`slf/sensivel.py`) passam a aceitar
a raiz do CNPJ com espaços, pontos ou sem separador ("12 345 678 FULANO", "12.345.678 FULANO",
"12345678 FULANO"), desde que venha nome depois. É a mesma regra de MEI das D40, D44 e D55, aplicada
a todas as fontes; CNPJ de 14 dígitos e valores não casam.

**Onde está.** `slf/core.sql`, `slf/sensivel.py`, `tests/test_tce_sp.py::test_pj_com_cpf_do_titular_no_nome_conta_como_pessoa_fisica`
e `tests/test_privacidade.py::test_conferir_acha_mei_com_raiz_separada_por_espacos`.

**Conferência (18/12/2026).** `uv run slf atualizar` com a D56 sozinha deixou `core.fornecedor`
com 1.546 linhas (0 pessoas físicas; eram 1.578) e `core.credor_ano` com 248 documentos de pessoa
física, mas 17 documentos de pessoa física ainda estavam em `fornecedores.json` como empresa (nome
com raiz/CNPJ/documento no fim, fora do alcance da D56). A afirmação inicial de que não restava
fornecedor com raiz no nome estava errada; a D57 corrige a regra, o export passa a 1.529
fornecedores e `uv run slf conferir --pasta site/data` acusa 0 desses casos. `uv run pytest -q`
(236 testes) e `uv run ruff check .` passam. Build e revisão visual de 360 px repetidos depois
(Fase 5 e D57).

---

### D57 · TCE-SP: raiz/CNPJ/documento no fim do nome conta como pessoa física e `conferir` pega os casos · 18/12/2026 · vale (cópia local de Macaubal)

**Problema.** A revisão independente da Fase 5 apontou que 17 pessoas físicas ainda apareciam como
empresa em `site/data/fornecedores.json` público (com nome e documento): 11 com a raiz do CNPJ no
fim ("FULANO DE TAL 12.345.678", duas com espaços "12 345 678"), 1 com o CNPJ inteiro de 14 dígitos
no fim, 4 com documento de 10 a 12 dígitos que não é CPF válido (provável RG/título) e 1 com esse
documento no fim em linha do TCE-SP. A D56 só cobria a raiz na frente, com espaços; `slf conferir`
também não acusava esses formatos.

**Decisão.** `eh_pessoa_fisica` (`slf/core.sql`) passa a reconhecer, além dos formatos anteriores,
a raiz do CNPJ no fim (com ponto ou espaço), o CNPJ inteiro de 14 dígitos no fim (com ou sem
pontuação) e documento de 9 a 12 dígitos no fim do nome (11 dígitos já era CPF pela regra da D44;
9, 10 e 12 dígitos são provavelmente RG/título). `slf/sensivel.py` amplia `_MEI_NOVO` para a raiz
no fim e o CNPJ inteiro no fim e cria a regra "documento de pessoa no fim do nome" no `conferir`
para 9, 10 e 12 dígitos. CNPJ de empresa longe do fim, número de 2 dígitos e valores não casam.

**Onde está.** `slf/core.sql`, `slf/sensivel.py`, `tests/test_tce_sp.py::test_pj_com_cpf_do_titular_no_nome_conta_como_pessoa_fisica`
e `tests/test_privacidade.py::test_conferir_acha_mei_e_documento_no_fim_do_nome`; verificação no
export público pelos ids dos 17 documentos (nenhum permanece).

**Conferência (18/12/2026).** `uv run slf atualizar`: `core.fornecedor` 1.529 linhas (0 PF; eram
1.546 com D56, 1.578 antes dela), `core.credor_ano` com 265 documentos de pessoa física (eram 248),
`core.despesa` com 8.291 linhas/ R$ 34.718.136,58 em pessoa física (total 57.123 linhas/ R$ 238.272.502,88).
`uv run slf exportar --modo publico --saida site/data` → `fornecedores 1529, fotos 1, parlamentares 1, raiz 10, rastro 2, vereadores 13`;
`uv run slf conferir --pasta site/data` → "Nada parece dado sensível em site/data."; nenhum dos 17
ids aparece no `fornecedores.json`. `uv run pytest -q` → 236 passed; `uv run ruff check .` → All
checks passed!. Revisão de 360 px repetida: 40 estados, `scrollW = 360`, `overflow = 0`, só os 2
cortes previstos no Início. Sem push.

---

### D58 · No modo público, informação pessoal sensível nunca sai, mesmo quando a fonte oficial a mostra · 19/12/2026 · vale (LGPD)

**Problema.** Regra nova do dono do projeto: no modo público, toda informação pessoal sensível fica
escondida, ainda que o dado oficial a mostre. Até aqui o texto livre das fontes (principalmente o `objeto`
dos contratos do PNCP) saía como veio, exceto o de pessoa física. Numa cópia irmã do projeto (Gravataí) o
objeto de quatro contratos de "Residencial Inclusivo" (acolhimento) nomeava as pessoas acolhidas, um deles
citava um número de ação penal e um alvará de soltura, e o de uma locação de imóvel trazia o nome do dono e o
endereço do imóvel. Nenhuma regra pegava isso, nem a conferência (`slf conferir`).

**Decisão.** Tudo por regra e expressão regular, sem dependência nova, e na dúvida esconde-se mais.
`limpar_texto_publico` (em `slf/sensivel.py`) roda sobre todo texto livre de fonte no modo público:

1. **CPF** em qualquer forma, inclusive mascarado (`sem_documento`).
2. **Número de processo judicial** (formato do CNJ `NNNNNNN-DD.AAAA.J.TR.OOOO`, com ou sem `/UF`, com ou sem
   pontuação, e o formato antigo das comarcas do RS) vira `[processo omitido]`. Número administrativo
   ("Processo nº 123/2024", "Pregão 12/2024") fica.
3. **Pessoa atendida ou ordem judicial.** Se o texto fala de acolhimento, abrigo, residencial ou residência
   inclusiva, ILPI, internação, paciente, criança, adolescente, menor, medida protetiva, alvará de soltura,
   ação penal, decisão, determinação ou ordem judicial, mandado, tutela ou curatela e pode conter um nome
   (palavra de nome depois de um gatilho como "paciente" ou "acolhida", duas palavras com inicial maiúscula
   fora do vocabulário comum, iniciais soltas, ou texto todo em maiúsculas, onde nome e vocabulário não se
   separam), o objeto inteiro é trocado por "Objeto omitido no site: cita pessoa atendida ou processo
   judicial. O texto completo está na fonte oficial." Sem nome possível ("aquisição de medicamentos para
   demandas judiciais") o texto fica.
4. **Locação de imóvel.** O nome depois de locador, locadora, proprietário, "de propriedade de",
   "pertencente a" e parecidos vira `[nome omitido]`, e logradouro com número vira `[endereço omitido]` e o número da matrícula no Registro de
   Imóveis vira `[nº omitido]`, porque leva ao dono. Vale para todo texto livre, mesmo sem a palavra "imóvel". O bairro fica.
5. **E-mail e telefone** saem de todo texto livre (`[contato omitido]`).

Os campos cobertos, pelo nome da chave (`CAMPOS_TEXTO_PUBLICO`): `objeto` (contratos, ficha do fornecedor,
sinais e ligações, metas do rastro), `titulo` do sinal (repete o objeto), `motivo`, `motivo_impedimento`,
`desc_meta`, `nome_meta`, `descricao`, `resumo` e `observacao`, e tudo dentro de `evidencia`. O pacote de dados
abertos (`slf pacote`) usa a mesma limpeza nas linhas e na evidência. A `Consulta` aplica tudo em `_limpar`
(no modo privado continua só a máscara de CPF). `limpar_pedido` (Câmara) ganhou só a retirada de número de
processo e de e-mail.

**A última barreira** (`conferir`) ganhou três regras: número de processo judicial, e-mail, e objeto em
contexto de pessoa atendida que ainda pode ter nome. Na exportação privada de teste ela acha os três tipos;
na pública, nada.

**CPF nenhum no modo público** (como a D54 da cópia de Gravataí): a `Consulta` usa `sem_documento` em vez
de `sem_cpf` no modo público (a API e a exportação também, na segunda barreira) e a macro `eh_pessoa_fisica`
reconhece CPF com pontuação fora do padrão (`123456.78901`) no fim do nome, que passa a contar como pessoa
física.

**Medida** (objetos distintos de contrato, texto da fonte; antes, só o de pessoa física era omitido):
São Leopoldo, 584: 66 omitidos inteiros, 18 com trecho trocado, 500 iguais. Gravataí, 339: 38, 13 e 288.
Macaubal não tem contratos no banco local. Todos os 7 objetos de "residencial inclusivo" e o de "ação penal"
de Gravataí saem omitidos.

**Custo.** Esconde-se demais de propósito. Em São Leopoldo, 53 dos 66 omitidos são termos de credenciamento
de livreiros que começam pelo nome de quem se credenciou e citam "crianças" (vale-livro): o nome está lá, então
a regra acerta, mas o objeto some. Todo objeto de empresa que cite "criança", "paciente" etc. e tenha duas
palavras com maiúscula seguidas fora do vocabulário (nome de órgão novo, por exemplo) também some; o remédio é
ampliar `_NAO_NOME`. Locação com dono em minúsculas, ou endereço sem "Rua/Avenida/...", não é pego. Número de 11
dígitos que não é CPF vira `[CPF omitido]` (D54).

**Onde.** `slf/sensivel.py` (`limpar_texto_publico`, `limpar_campos_publicos`, `objeto_sensivel`, regras novas de
`_regras`), `slf/consultas.py` (`Consulta._limpar`), `slf/exportar.py`, `slf/api.py`, `slf/pacote.py`,
`slf/core.sql`, testes em `tests/test_privacidade.py`. `slf exportar --modo publico` e `slf conferir` sem
achados.

**Origem.** Trazida do painel original (D52 de lá, commit 251be7c, 19/12/2026). Nesta cópia os números D52 e D54 já eram outras decisões (TCE-SP e fase 4); a macro `eh_pessoa_fisica` ficou como estava, porque a D55 e a D57 daqui já cobrem o CPF fora do padrão. Macaubal não tem contratos no PNCP, então hoje a limpeza quase não muda o export.

---

### D59 · Publicação de Macaubal preparada no molde de São Leopoldo, ainda sem criar repo nem publicar · 20/12/2026 · em aberto (depende do ok do Ruan)

**Problema.** O painel de Macaubal só existe localmente. Falta um repositório público próprio e
GitHub Pages, como o de São Leopoldo, e os links de projeto ainda apontavam para `financas-sl`.

**Decisão (preparação).** Alvo definido: repositório público `vinidotruan/financas-macaubal`, ramo
padrão `main`, site em https://vinidotruan.github.io/financas-macaubal/ usando os workflows já
presentes (`ci`, `coleta`, `processar`, `publicar`), Pages por GitHub Actions e variável
`PUBLICAR_PAGES=true`; `PUBLICAR_RELEASE` fica desligada. Links de projeto em `slf/consultas.py` e
`slf/pacote.py`, User-Agent em `slf/http.py`, o exemplo do Storybook e o rótulo do agendador local
passam a citar Macaubal. Nada de remoto, push, workflow ou Pages foi executado.

**Onde está.** `docs/publicacao-macaubal.md` (escopo, o que fica público, conferência e passos do
dia do ok), `README.md` e `slf/consultas.py`, `slf/pacote.py`, `slf/http.py`, `scripts/agendar.sh`,
`front/src/componentes/diagnostico.stories.tsx`.

**Conferência (20/12/2026).** `uv run slf exportar --modo publico --saida site/data` → 1.529
fornecedores, 0 pessoas físicas; `uv run slf conferir --pasta site/data` → sem achados; varredura
dos JSON públicos sem CPF válido, sem e-mail e sem número de processo; `uv run pytest` → 271 passed;
`uv run ruff check .` → ok; revisão visual de 360 px em 15 telas × 2 temas → 30 estados, `scrollW =
360`, `overflow = 0`. Depende do ok do Ruan para criar o repositório e publicar.

### D60 · Publicação com os dados revisados de 17/12/2026 quando o PNCP está fora · 20/12/2026 · feito

**Problema.** O repositório e o Pages de Macaubal foram criados em 20/12, mas a primeira coleta não
trouxe o PNCP (`CERTIFICATE_VERIFY_FAILED`, hostname mismatch para `pncp.gov.br`). O `processar`
parou por falta da coleta do PNCP e o `publicar` não tinha pacote no cache. O Ruan aprovou publicar
com os dados já conferidos (17/12/2026), sem contornar o certificado.

**Decisão.** O pacote público já revisado (D57/D58; `data_referencia` 17/12/2026) foi reexportado
com `slf exportar --modo publico` e versionado em `dados-publicos/`, com `commit.txt`. O
`publicar.yml` usa o cache `pacote-` quando existir e, só quando não existir, copia
`dados-publicos/` para `pacote/`. Quando o `processar` voltar a exportar um pacote novo, o cache
continua tendo prioridade e o fluxo automático segue normal. Nenhuma chamada ao PNCP foi feita para
publicar. O Início passou a mostrar `dados até 17/12/2026`.

**Onde está.** `.github/workflows/publicar.yml`, `dados-publicos/`, `front/src/telas/inicio.tsx`,
`docs/publicacao-macaubal.md`; commit `eab7735` no remoto `macaubal` (`main`).

**Conferência (20/12/2026).** `uv run slf conferir --pasta dados-publicos` → sem achados; varredura
sem e-mail pessoal, `/Users/` ou `localhost`; `uv run pytest` → 271 passed; `uv run ruff check .` →
ok; build estático ok. Publicação manual `publicar.yml` (run 50626568329) sucesso; o `publicar`
automático depois do `processar` falho (run 50627287535) também publicou com `dados-publicos/`. Site
https://vinidotruan.github.io/financas-macaubal/ responde 200, `data/inicio.json` traz
`data_referencia` 17/12/2026 e a linha do topo diz `dados até 17/12/2026`. Prints em 390×844 e
1440×900 sem rolagem lateral.

### D61 · Fonte pública fora do ar vira aviso e job pulado (não falha) · 25/12/2026 · feito

**Problema.** Em 20/12/2026 o PNCP falhou com `CERTIFICATE_VERIFY_FAILED` (hostname mismatch). O
`coleta` ficou verde porque a etapa Coletar tinha `continue-on-error: true`, mas isso também escondia
erro real de código; o `processar` falhou com `Publicação parada: sem nenhuma coleta de pncp` e o
`publicar` falhou sem pacote (contornado depois pela D60). Rede, SSL e timeout eram tratados igual a
JSON inválido ou bug.

**Decisão.** Separar falha externa de erro real no `slf` e nos workflows:
- `slf/http.py`: `fonte_fora_do_ar(exc)` é verdadeiro para timeout, erro de transporte/SSL, excesso
  de redirecionamentos, HTTP 429 e 5xx; 4xx, `ValueError`, `RuntimeError` e protocolo inválido são
  erro real.
- `slf/cli.py`: `slf coletar` grava `data/coleta-status.json` (fontes, coletadas, ignoradas, falhas
  com `fora_do_ar` e situação `ok`/`com_fontes_fora`/`pulada`/`erro`) e sai com 0, 75 (só falha
  externa) ou 1 (qualquer erro real). `slf verificar-fontes` sai com 0 se todas as fontes têm coleta,
  75 se as que faltam estão registradas como fora do ar, e 1 nos demais casos.
- `coleta.yml`: sem `continue-on-error`; saída 75 vira `::warning::` e resumo no job, mantendo caches
  e diagnóstico; saída 1 continua falhando o job.
- `processar.yml`: job `portao` restaura caches, decide se reprocessa e roda `slf verificar-fontes`.
  Se 75, emite `::warning::` e resumo, registra `processar.fontes_fora_do_ar` no diagnóstico, fecha o
  diagnóstico e grava o run_id em `diagnostico/_processar-pulada`; o job `processar` fica `skipped`.
  Se 1 (fonte sem coleta que não é de fonte fora do ar), o job `processar` roda e falha como antes,
  com `processar.fonte_sem_coleta`. Erro real de código/dado durante o processamento segue falhando.
- `publicar.yml`: job `portao` confere o marcador pelo run_id do processar; se foi pulado por fonte
  fora do ar, emite `::warning::` e resumo e os jobs `montar` e `publicar` ficam `skipped`. Marca
  antiga, processar que falhou de verdade e `workflow_dispatch` não pulam.

**Limitação do GitHub Actions.** Só existe job `skipped` via `if:`; um run que emite `::warning::` e
resumo precisa de um job que execute. Por isso o resultado é run verde com o job pesado `skipped` e
o aviso visível no run (não existe run `skipped` emitindo aviso).

**Onde está.** `slf/http.py`, `slf/cli.py`, `.github/workflows/coleta.yml`,
`.github/workflows/processar.yml`, `.github/workflows/publicar.yml`, `tests/test_fontes_fora.py`.

**Conferência (25/12/2026).** `uv run pytest` → 294 passed; `uv run ruff check .` → ok; YAML dos quatro
workflows válido; simulação local dos scripts com `uv` falso: coleta 75 pulada/parcial emite aviso e
resumo, 1 falha, 0 segue normal; portão 75/0/1; publicar pula com run_id atual, não pula com marca
antiga nem sem marca.

---

## Em aberto

- **Coleta incremental do PNCP.** Hoje cada execução busca de novo a compra e os termos de todos os
  contratos (cerca de 2 horas no GitHub, perto do limite de 3). Reaproveitar o que não mudou (pela data de atualização do contrato)
  cortaria o tempo e os minutos do Actions.
- **dbt-duckdb.** Quando o core passar de uns 40 modelos.
- **Mais padrões no bloco da D46.** Pagamento por mês (o pico de dezembro) e contratação sem licitação
  por ano, já medidos no banco, à espera de agregado e de tela.
- **Fontes novas.** Cadastro de CNPJ, sanções, TCE-RS e emendas estaduais nas fases seguintes.
- **Vereador com dois cadastros.** A Câmara tem "Ver. Johnson Souza" (id 777, 13 pedidos) e "Ver.
  Diógenes Padilha de Souza (Johnson)" (id 778, 256 pedidos), que parecem a mesma pessoa. Juntar exige
  confirmação e um arquivo de equivalências; por ora aparecem separados.
- **Atendimento dos pedidos.** Ver se a Câmara ou a prefeitura publicam a resposta a cada pedido de
  providência, para mostrar o que foi pedido e o que foi feito.
