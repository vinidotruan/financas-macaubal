-- Core: entidades ligadas pelas chaves que as fontes compartilham.
-- d() e n() convertem com segurança: a fonte pode mandar texto, número ou nulo.
create or replace macro d(x) as try_cast(left(cast(x as varchar), 10) as date);
create or replace macro n(x) as coalesce(try_cast(x as double), 0);
-- Pessoa física, inclusive MEI e empresário individual, que as fontes mandam como PJ mas com o nome do
-- dono. Formato antigo: CPF no fim ("FULANO DE TAL 12345678901"). Formato da Receita desde 2023: raiz do
-- CNPJ na frente ("12.345.678 FULANO DE TAL") ou no fim ("FULANO DE TAL 12.345.678", com ponto ou
-- espaço, "FULANO DE TAL 12 345 678"), CNPJ inteiro no fim ("FULANO DE TAL 12345678000190") e documento
-- de 9 a 12 dígitos no fim que não é CPF ("FULANO DE TAL 1234567890", provável RG/título). O TCE-SP
-- também manda o CPF do titular no fim do nome de PJ ("FULANO DE TAL - 123.456.789-01" ou
-- "FULANO DE TAL CPF 123.456.789-01": pessoa física por precaução, como no PNCP e no TCE-RS) e a raiz
-- do CNPJ do MEI separada por espaços ("12 345 678 FULANO DE TAL") (D40, D44, D55, D56, D57).
create or replace macro eh_pessoa_fisica(tipo, nome) as
  coalesce(tipo = 'PF'
           or regexp_matches(coalesce(nome, ''), '(^|[^0-9])[0-9]{11}\s*$')
           or regexp_matches(coalesce(nome, ''), '(^|[^0-9A-Za-z])[0-9]{3}\.?[0-9]{3}\.?[0-9]{3}-?[0-9]{2}([^0-9A-Za-z]|$)')
           or regexp_matches(coalesce(nome, ''), '^\s*[0-9]{2}[ .]?[0-9]{3}[ .]?[0-9]{3}\s+[^0-9\s]')
           or regexp_matches(coalesce(nome, ''), '[A-Za-zÀ-ÿ][ .-]+[0-9]{2}[ .][0-9]{3}[ .][0-9]{3}\s*$')
           or regexp_matches(coalesce(nome, ''), '[A-Za-zÀ-ÿ][ .-]+[0-9]{2}\.?[0-9]{3}\.?[0-9]{3}/?[0-9]{4}-?[0-9]{2}\s*$')
           or regexp_matches(coalesce(nome, ''), '[A-Za-zÀ-ÿ][ .-]+[0-9]{9,12}\s*$'),
           false);
create or replace macro so_digitos(x) as regexp_replace(cast(x as varchar), '[^0-9]', '', 'g');
-- Funções do orçamento citadas no plano, sem o código: "10-Saúde / 302-Assistência Hospitalar" vira
-- "Saúde". O Transferegov separa as áreas com " , " (o nome de subfunção pode ter vírgula).
create or replace macro funcoes_orcamento(x) as list_distinct(list_filter(list_transform(
  string_split(cast(x as varchar), ' , '),
  lambda f: regexp_replace(trim(split_part(f, '/', 1)), '^[0-9]+\s*-\s*', '')), lambda f: f <> ''));

-- ===== Emendas Pix (Transferegov) =====
create or replace table core.plano_acao as
select
  try_cast(id_plano_acao as bigint)                     as id_plano_acao,
  codigo_plano_acao                                     as codigo_plano,
  so_digitos(numero_emenda_parlamentar_plano_acao)      as codigo_emenda,
  -- como o portal da prefeitura mostra: 2026/42710013 (o "formatado" do Transferegov vem com o nome do autor)
  left(so_digitos(numero_emenda_parlamentar_plano_acao), 4) || '/'
    || substr(so_digitos(numero_emenda_parlamentar_plano_acao), 5) as codigo_formatado,
  try_cast(ano_plano_acao as integer)                   as ano,
  situacao_plano_acao                                   as situacao,
  motivo_impedimento_plano_acao                         as motivo_impedimento,
  nome_parlamentar_emenda_plano_acao                    as parlamentar,
  cast(codigo_parlamentar_emenda_plano_acao as varchar) as codigo_autor,
  n(valor_custeio_plano_acao)                           as valor_custeio,
  n(valor_investimento_plano_acao)                      as valor_investimento,
  n(valor_custeio_plano_acao) + n(valor_investimento_plano_acao) as valor_indicado,
  -- área: a função do orçamento. Com mais de uma, a fonte não diz quanto vai para cada uma.
  case coalesce(len(funcoes_orcamento(codigo_descricao_areas_politicas_publicas_plano_acao)), 0)
    when 0 then 'Sem área informada'
    when 1 then funcoes_orcamento(codigo_descricao_areas_politicas_publicas_plano_acao)[1]
    else 'Mais de uma área' end                       as area
from staging.tg_plano_acao_especial;

-- Cadastro dos autores das emendas. O Transferegov dá o código de autor e o nome, mas não o cargo; o
-- cargo vem do cadastro oficial da Câmara dos Deputados e do Senado (fonte "congresso"), casado pelo
-- nome sem acento e sem caixa. O casamento olha todas as grafias que o cadastro já registrou para a
-- pessoa (a Câmara guarda "Tenente Coronel Zucco" e "Zucco" para o mesmo deputado). Com dois cadastros
-- de mesmo nome, fica o da UF da cidade e depois o da legislatura mais recente. Quem não casa fica com
-- o nome do Transferegov e sem cargo.
create or replace macro chave_nome(x) as lower(strip_accents(trim(cast(x as varchar))));

create or replace table core.parlamentar as
with autor as (
  select codigo_autor, arg_max(parlamentar, (ano, parlamentar)) as nome_fonte
  from core.plano_acao where codigo_autor is not null group by 1
),
grafia as (
  select 'camara' as casa, cast(id as varchar) as id_casa, nome, max(try_cast(legislatura as integer)) as leg_nome
  from staging.cg_deputados where id is not null and nome is not null group by all
  union all
  select 'senado', cast(codigo as varchar), nome, max(try_cast(legislatura as integer))
  from staging.cg_senadores where codigo is not null and nome is not null group by all
),
pessoa as (
  select 'camara' as casa, cast(id as varchar) as id_casa,
         arg_max(uf, try_cast(legislatura as integer)) as uf, max(try_cast(legislatura as integer)) as legislatura,
         case when cast(id as varchar) in (select cast(id as varchar) from staging.cg_deputadas)
              then 'Deputada federal' else 'Deputado federal' end as cargo,
         'https://www.camara.leg.br/deputados/' || cast(id as varchar) as link
  from staging.cg_deputados where id is not null group by id
  union all
  select 'senado', cast(codigo as varchar), uf, try_cast(legislatura as integer),
         case when sexo = 'Feminino' then 'Senadora' else 'Senador' end, link
  from staging.cg_senadores where codigo is not null
)
select a.codigo_autor, coalesce(g.nome, a.nome_fonte) as nome, p.cargo, p.uf, p.casa, p.id_casa, p.link,
       a.nome_fonte,
       -- foto oficial reduzida em data/fotos (só da UF da cidade; quem não tem fica com as iniciais)
       case when p.casa || '-' || p.id_casa || '.jpg' in (select chave from staging.fotos)
            then p.casa || '-' || p.id_casa || '.jpg' end as foto
from autor a
left join grafia g on chave_nome(g.nome) = chave_nome(a.nome_fonte)
left join pessoa p on p.casa = g.casa and p.id_casa = g.id_casa
qualify row_number() over (partition by a.codigo_autor
                           order by (p.uf = (select uf from staging.ente)) desc nulls last,
                                    p.legislatura desc nulls last, p.casa, g.leg_nome desc nulls last) = 1;

create or replace table core.emenda as
select e.codigo_emenda, min(e.codigo_formatado) as codigo_formatado,
       arg_max(coalesce(p.nome, e.parlamentar), (e.ano, coalesce(p.nome, e.parlamentar))) as parlamentar,
       min(p.cargo) as cargo_parlamentar, min(e.codigo_autor) as codigo_autor, min(e.ano) as ano, count(*) as planos,
       sum(e.valor_indicado) as valor_indicado
from core.plano_acao e left join core.parlamentar p using (codigo_autor)
group by e.codigo_emenda;

-- Empenho federal -> documento hábil -> ordem bancária: é a transferência que chegou ao município.
create or replace table core.transferencia as
with ob as (
  select id_dh, min(d(data_emissao_ob)) as data_ob,
         arg_min(numero_ordem_bancaria, (d(data_emissao_ob), numero_ordem_bancaria)) as numero_ob
  from staging.tg_ordem_pagamento_ordem_bancaria_especial
  where numero_ordem_bancaria is not null
  group by id_dh
)
select try_cast(e.id_plano_acao as bigint) as id_plano_acao, e.numero_empenho, dh.id_dh,
       ob.numero_ob, ob.data_ob, n(dh.valor_dh) as valor
from ob
join staging.tg_documento_habil_especial dh on cast(dh.id_dh as varchar) = cast(ob.id_dh as varchar)
join staging.tg_empenho_especial e on cast(e.id_empenho as varchar) = cast(dh.id_empenho as varchar);

-- Todos os relatórios. Valores reais (18/11/2026): tipo 'Final' ou 'Parcial'; situacao
-- 'DISPONIBILIZADO' (entregue) ou 'EM_ELABORACAO' (rascunho, ainda não conta como entregue).
create or replace table core.relatorio_gestao as
select try_cast(id_plano_acao as bigint) as id_plano_acao,
       d(data_e_hora_relatorio_gestao_novo) as data,
       tipo_relatorio_gestao_novo as tipo,
       situacao_relatorio_gestao_novo as situacao,
       coalesce(upper(situacao_relatorio_gestao_novo) = 'DISPONIBILIZADO', false) as entregue,
       try_cast(valor_executado_relatorio_gestao_novo as double) as valor_executado
from staging.tg_relatorio_gestao_novo_especial;

create or replace table core.prazo_plano as
select try_cast(id_plano_acao as bigint) as id_plano_acao,
       min(d(data_inicio_execucao_plano_trabalho)) as inicio,
       max(d(data_fim_execucao_plano_trabalho)) as fim,
       max(situacao_plano_trabalho) as situacao
from staging.tg_plano_trabalho_especial group by 1;

create or replace table core.meta as
select try_cast(x.id_plano_acao as bigint) as id_plano_acao, x.nome_executor as executor,
       x.objeto_executor as objeto, m.nome_meta, m.desc_meta
from staging.tg_executor_especial x
left join staging.tg_meta_especial m on cast(m.id_executor as varchar) = cast(x.id_executor as varchar);

-- Uma linha por plano com o funil que a tela de rastro mostra.
-- executado_relatorio é null quando não há relatório entregue: sem relatório não é o mesmo que 0%.
-- prazo_relatorio_parcial: IN-TCU 93/2024 (arts. 3º e 8º) e Nota Conjunta TCU/AGU/CGU/MGI 1/2025:
-- 30/06 do ano seguinte ao repasse; para repasses anteriores a 17/01/2024, 30/06/2025.
create or replace table core.rastro_plano as
select p.* replace (coalesce(pa.nome, p.parlamentar) as parlamentar), pa.cargo as cargo_parlamentar,
       coalesce(t.transferido, 0) as transferido, t.primeira_ob, t.ultima_ob,
       r.valor_executado as executado_relatorio, r.tipo as tipo_relatorio, r.data as data_relatorio,
       coalesce(q.relatorios_entregues, 0) as relatorios_entregues,
       coalesce(q.relatorios_em_elaboracao, 0) as relatorios_em_elaboracao,
       coalesce(q.tem_final, false) as tem_relatorio_final,
       case when t.primeira_ob is not null
            then make_date(greatest(year(t.primeira_ob) + 1, 2025), 6, 30) end as prazo_relatorio_parcial,
       z.inicio as prazo_inicio, z.fim as prazo_fim, z.situacao as situacao_plano_trabalho
from core.plano_acao p
left join (select id_plano_acao, round(sum(valor), 2) as transferido, min(data_ob) as primeira_ob,
                  max(data_ob) as ultima_ob
           from core.transferencia group by 1) t using (id_plano_acao)
left join (select * from core.relatorio_gestao where entregue
           qualify row_number() over (partition by id_plano_acao order by data desc nulls last) = 1
          ) r using (id_plano_acao)
left join (select id_plano_acao, count(*) filter (where entregue) as relatorios_entregues,
                  count(*) filter (where not entregue) as relatorios_em_elaboracao,
                  bool_or(entregue and lower(tipo) like '%final%') as tem_final
           from core.relatorio_gestao group by 1) q using (id_plano_acao)
left join core.prazo_plano z using (id_plano_acao)
left join core.parlamentar pa using (codigo_autor);

-- ===== Compras (PNCP) =====
create or replace table core.compra as
select id, so_digitos(orgao_cnpj) as orgao_cnpj, try_cast(ano as integer) as ano,
       try_cast(sequencial as integer) as sequencial, modalidade, modo_disputa, amparo, objeto,
       n(valor_estimado) as valor_estimado, try_cast(valor_homologado as double) as valor_homologado,
       try_cast(encerramento_propostas as timestamp) as encerramento_propostas,
       try_cast(publicado_em as timestamp) as publicado_em, situacao
from staging.pn_compras where id is not null;

create or replace table core.contrato as
select c.id, c.compra_id, so_digitos(c.orgao_cnpj) as orgao_cnpj, c.orgao_nome, c.unidade,
       try_cast(c.ano as integer) as ano, try_cast(c.sequencial as integer) as sequencial, c.tipo, c.categoria,
       c.processo, c.tipo_pessoa, so_digitos(c.fornecedor_ni) as fornecedor_ni, c.fornecedor_nome,
       -- MEI e empresário individual vêm como PJ, mas o nome é o do dono; contam como pessoa física
       -- (eh_pessoa_fisica, no topo). A fase 3 troca pela natureza jurídica. Logo abaixo, um
       -- contrato herda pessoa física de outro contrato do mesmo fornecedor.
       eh_pessoa_fisica(c.tipo_pessoa, c.fornecedor_nome) as pessoa_fisica,
       c.objeto, n(c.valor_inicial) as valor_inicial, n(c.valor_global) as valor_global,
       d(c.data_assinatura) as data_assinatura, d(c.vigencia_inicio) as vigencia_inicio,
       d(c.vigencia_fim) as vigencia_fim, try_cast(c.publicado_em as timestamp) as publicado_em,
       k.modalidade, k.amparo,
       -- sem a compra no staging não se sabe se houve licitação: fica nulo, nunca "com licitação"
       case when k.id is null then null
            else coalesce(k.modalidade in ('Dispensa', 'Inexigibilidade')
                          or k.amparo ilike '%art. 74%' or k.amparo ilike '%art. 75%', false) end
         as contratacao_direta,
       coalesce(k.amparo ilike '%75, VIII%', false) as emergencial
from staging.pn_contratos c
left join core.compra k on k.id = c.compra_id
where c.id is not null
qualify row_number() over (partition by c.id order by c.publicado_em desc) = 1;

-- Os campos de qualificação do aditivo costumam vir vazios; o texto também é lido.
-- Só termo aditivo muda vigência: apostilamento serve pra reajuste e registros (Lei 14.133, art. 136)
-- e costuma citar "prazo" sem prorrogar nada (ex.: troca do fiscal durante as férias).
create or replace table core.aditivo as
select contrato_id, tipo, numero, d(data_assinatura) as data_assinatura,
       try_cast(publicado_em as timestamp) as publicado_em, d(vigencia_fim) as vigencia_fim,
       try_cast(prazo_aditado_dias as integer) as prazo_aditado_dias,
       try_cast(valor_acrescido as double) as valor_acrescido,
       try_cast(valor_global as double) as valor_global, objeto,
       coalesce(tipo ilike '%aditivo%', false) as eh_aditivo,
       coalesce(tipo ilike '%aditivo%', false) and (
         coalesce(try_cast(qualif_vigencia as boolean), false)
         or coalesce(try_cast(prazo_aditado_dias as integer), 0) > 0
         or regexp_matches(lower(coalesce(objeto, '')), 'prorroga|prazo|vig[eê]ncia|renova'))
         as altera_vigencia,
       coalesce(try_cast(qualif_acrescimo as boolean), false)
         or coalesce(try_cast(valor_acrescido as double), 0) > 0 as altera_valor
from staging.pn_termos where contrato_id is not null;

-- Pessoa física se decide pelo documento: o mesmo MEI aparece com o nome em formatos diferentes, e
-- basta um contrato denunciar o dono para todos esconderem o nome. (Os pagamentos do TCE-RS, mais abaixo,
-- entram na mesma conta.)
update core.contrato set pessoa_fisica = true
where not pessoa_fisica and fornecedor_ni in (select fornecedor_ni from core.contrato where pessoa_fisica);

-- ===== Pagamentos por credor (TCE-RS, D44) =====
-- O arquivo de cada ano traz o histórico inteiro dos empenhos que andaram nele, inclusive pagamentos de
-- anos anteriores: pagamento conta no ano da data dele e é lido só do arquivo daquele ano (sem dobrar).
-- O TCE-RS manda CPF e CNPJ sem os zeros à esquerda: volta a 11 e 14 dígitos, para casar com o PNCP.
-- O histórico do empenho (pode ter nome e CPF de pessoa física) não entra.
create or replace table core.despesa as
select try_cast(t.orgao_codigo as integer) as orgao, t.nome_orgao as orgao_nome,
       year(d(t.dt_operacao)) as ano, month(d(t.dt_operacao)) as mes, d(t.dt_operacao) as data,
       t.nr_empenho, t.nr_pagamento,
       -- sem documento: ni nulo (entra no total do mês, não vira credor nem soma com outro credor)
       case when coalesce(so_digitos(t.cnpj_cpf), '') = '' then null
            when t.tp_pessoa = 'PF' then lpad(so_digitos(t.cnpj_cpf), 11, '0')
            else lpad(so_digitos(t.cnpj_cpf), 14, '0') end as ni,
       eh_pessoa_fisica(t.tp_pessoa, t.nm_credor) as pessoa_fisica, t.nm_credor as nome,
       n(t.vl_pagamento) as valor
from staging.tce_operacao t
where t.tipo_operacao = 'P' and left(t.dt_operacao, 4) = t.ano_arquivo;

-- Pessoa física vale pelo documento, em todas as fontes: basta um nome denunciar o dono.
update core.despesa set pessoa_fisica = true
where not pessoa_fisica and (ni in (select ni from core.despesa where pessoa_fisica)
                             or ni in (select fornecedor_ni from core.contrato where pessoa_fisica));
update core.contrato set pessoa_fisica = true
where not pessoa_fisica and fornecedor_ni in (select ni from core.despesa where pessoa_fisica);

-- Repasse: órgão público, banco, previdência, tributo retido (slf/repasses.yaml). Não é venda de bem ou
-- serviço; fica fora do "quem mais recebeu" do Início.
create or replace table core.credor_ano as
select d.orgao, d.ano, d.ni, bool_or(d.pessoa_fisica) as pessoa_fisica,
       arg_max(d.nome, (d.data, d.nome)) as nome, round(sum(d.valor), 2) as pago, count(*) as pagamentos,
       d.ni in (select cnpj from staging.repasse_cnpj)
         or bool_or(exists (select 1 from staging.repasse_padrao r where regexp_matches(d.nome, r.padrao, 'i')))
         as repasse
from core.despesa d
where d.ni is not null
group by d.orgao, d.ano, d.ni;

create or replace table core.despesa_mes as
select orgao, ano, mes, round(sum(valor), 2) as pago from core.despesa group by orgao, ano, mes;

-- Pago por área (a função do orçamento: Educação, Saúde...), por órgão e ano (D48). Mesmo recorte do
-- core.despesa (pagamento no ano da data, lido do arquivo daquele ano): a soma das áreas fecha com o
-- core.despesa_mes. O TCE-RS escreve a função em maiúsculas sem acento até 2024 e com acento desde 2025;
-- o nome mostrado é o oficial da Portaria MOG 42/1999, casado sem acento e sem caixa.
create or replace table core.despesa_funcao as
with oficial(nome) as (values
  ('Legislativa'), ('Judiciária'), ('Essencial à Justiça'), ('Administração'), ('Defesa Nacional'),
  ('Segurança Pública'), ('Relações Exteriores'), ('Assistência Social'), ('Previdência Social'), ('Saúde'),
  ('Trabalho'), ('Educação'), ('Cultura'), ('Direitos da Cidadania'), ('Urbanismo'), ('Habitação'),
  ('Saneamento'), ('Gestão Ambiental'), ('Ciência e Tecnologia'), ('Agricultura'), ('Organização Agrária'),
  ('Indústria'), ('Comércio e Serviços'), ('Comunicações'), ('Energia'), ('Transporte'),
  ('Desporto e Lazer'), ('Encargos Especiais')),
pagos as (
  select try_cast(t.orgao_codigo as integer) as orgao, year(d(t.dt_operacao)) as ano,
         trim(coalesce(t.ds_funcao, '')) as bruto, n(t.vl_pagamento) as valor
  from staging.tce_operacao t
  where t.tipo_operacao = 'P' and left(t.dt_operacao, 4) = t.ano_arquivo)
select p.orgao, p.ano, coalesce(o.nome, nullif(p.bruto, ''), 'Sem função') as funcao,
       round(sum(p.valor), 2) as pago
from pagos p left join oficial o on upper(strip_accents(o.nome)) = upper(strip_accents(p.bruto))
group by 1, 2, 3;

-- Fornecedor: quem tem contrato no PNCP e quem recebeu pagamento no TCE-RS (empresa), pelo documento.
-- Pessoa física que só aparece no TCE-RS (diária, aluguel, honorário) não vira fornecedor (D44).
-- id curto pra links e nomes de arquivo: o CPF de pessoa física nunca vai pra URL nem pro nome do JSON.
create or replace table core.fornecedor as
with pncp as (
  select fornecedor_ni as ni,
         arg_max(fornecedor_nome, (data_assinatura, fornecedor_nome)) as nome,
         arg_max(tipo_pessoa, (data_assinatura, tipo_pessoa)) as tipo_pessoa,
         bool_or(pessoa_fisica) as pessoa_fisica, count(*) as contratos, round(sum(valor_global), 2) as valor_total,
         round(sum(case when contratacao_direta then valor_global else 0 end), 2) as valor_direto,
         -- só o que tem a compra conhecida entra na base do percentual sem licitação
         round(coalesce(sum(valor_global) filter (where contratacao_direta is not null), 0), 2) as valor_com_compra,
         min(data_assinatura) as primeiro_contrato, max(data_assinatura) as ultimo_contrato
  from core.contrato where fornecedor_ni is not null and fornecedor_ni <> '' group by fornecedor_ni
),
tce as (
  select ni, arg_max(nome, (ano, nome)) as nome, bool_or(pessoa_fisica) as pessoa_fisica,
         round(sum(pago), 2) as pago_total, bool_or(repasse) as repasse
  from core.credor_ano group by ni
)
select left(md5(coalesce(p.ni, t.ni)), 12) as id, coalesce(p.ni, t.ni) as ni, coalesce(p.nome, t.nome) as nome,
       coalesce(p.tipo_pessoa, 'PJ') as tipo_pessoa,
       coalesce(p.pessoa_fisica, false) or coalesce(t.pessoa_fisica, false) as pessoa_fisica,
       coalesce(p.contratos, 0) as contratos, coalesce(p.valor_total, 0) as valor_total,
       coalesce(p.valor_direto, 0) as valor_direto, coalesce(p.valor_com_compra, 0) as valor_com_compra,
       p.primeiro_contrato, p.ultimo_contrato,
       coalesce(t.pago_total, 0) as pago_total, coalesce(t.repasse, false) as repasse
from pncp p full outer join tce t on t.ni = p.ni
where p.ni is not null or not t.pessoa_fisica;

-- ===== Contas (SICONFI) =====
create or replace table core.pessoal as
select try_cast(exercicio as integer) as exercicio, try_cast(periodo as integer) as periodo, anexo,
       coluna, cod_conta, conta, n(valor) as valor
from staging.sc_rgf;

create or replace table core.receita as
select try_cast(exercicio as integer) as exercicio, try_cast(periodo as integer) as periodo, anexo,
       coluna, cod_conta, conta, n(valor) as valor
from staging.sc_rreo
where anexo = 'RREO-Anexo 01';

-- Mínimos da lei em educação (25% da receita de impostos em ensino, Constituição art. 212) e em saúde
-- (15%, Lei Complementar 141/2012 art. 7º), como a prefeitura declara no RREO Anexo 14 (D49). Uma linha
-- por ano e área, do último bimestre publicado: o mínimo é anual, e só o 6º bimestre fecha a conta.
-- cod_conta e coluna conferidos nos 29 bimestres de 2022 a 2026.
create or replace table core.minimo_legal as
with linhas as (
  select try_cast(exercicio as integer) as exercicio, try_cast(periodo as integer) as bimestre,
         case cod_conta
           when 'MinimoAnualDasReceitasDeImpostosNaManutencaoEDesenvolvimentoDoEnsinoDemonstrativoSimplificado' then 'educacao'
           when 'AplicacaoTotalDasDespesasComAcoesEServicosPublicosDeSaude' then 'saude' end as area,
         coluna, n(valor) as valor
  from staging.sc_rreo
  where anexo = 'RREO-Anexo 14'),
ultimo as (select exercicio, area, max(bimestre) as bimestre from linhas where area is not null group by 1, 2)
select l.exercicio, l.bimestre, l.area,
       max(l.valor) filter (where l.coluna ilike 'Valor Apurado%') as aplicado,
       max(l.valor) filter (where l.coluna ilike '% Mínimo a Aplicar%') as pct_minimo,
       max(l.valor) filter (where l.coluna ilike '% Aplicado%') as pct_aplicado
from linhas l join ultimo u on u.exercicio = l.exercicio and u.area = l.area and u.bimestre = l.bimestre
group by 1, 2, 3
having max(l.valor) filter (where l.coluna ilike '% Aplicado%') is not null;

-- Despesa com pessoal sobre a RCL, uma linha por quadrimestre, pra tela de Contas.
-- cod_conta e coluna conferidos nos 14 quadrimestres de 2022 a 2026 (RGF-Anexo 01, Poder Executivo).
-- Limites da LRF: alerta 48,6%, prudencial 51,3%, máximo 54% (arts. 20, 22 e 59).
create or replace table core.limite_pessoal as
select exercicio, periodo,
       max(valor) filter (where cod_conta = 'ReceitaCorrenteLiquidaLimiteLegal' and coluna = 'Valor') as rcl,
       max(valor) filter (where cod_conta = 'ReceitaCorrenteLiquidaAjustada' and coluna = 'Valor') as rcl_ajustada,
       max(valor) filter (where cod_conta = 'DespesaComPessoalTotal' and coluna = 'Valor') as despesa_pessoal,
       max(valor) filter (where cod_conta = 'DespesaComPessoalTotal' and coluna ilike '% sobre a RCL%') as pct_rcl,
       max(valor) filter (where cod_conta = 'LimiteDeAlertaDespesaComPessoalTotal' and coluna ilike '% sobre a RCL%') as limite_alerta,
       max(valor) filter (where cod_conta = 'LimitePrudencialDespesaComPessoalTotal' and coluna ilike '% sobre a RCL%') as limite_prudencial,
       max(valor) filter (where cod_conta = 'LimiteMaximoDespesaComPessoalTotal' and coluna ilike '% sobre a RCL%') as limite_maximo
from core.pessoal
where anexo = 'RGF-Anexo 01'
group by exercicio, periodo
having count(*) filter (where cod_conta = 'DespesaComPessoalTotal') > 0;

-- Receita realizada e despesa do ano, do último bimestre publicado (RREO Anexo 01).
-- Ano em curso aparece com o bimestre mais recente; a tela avisa que é parcial.
create or replace table core.resultado_anual as
with ultimo as (select exercicio, max(periodo) as periodo from core.receita group by 1)
select r.exercicio, u.periodo as bimestre,
       max(r.valor) filter (where r.cod_conta = 'TotalReceitas' and r.coluna ilike 'Até o Bimestre%') as receita_realizada,
       max(r.valor) filter (where r.cod_conta = 'TotalReceitas' and r.coluna ilike 'PREVISÃO ATUALIZADA%') as receita_prevista,
       max(r.valor) filter (where r.cod_conta = 'TotalDespesas' and r.coluna ilike 'DESPESAS EMPENHADAS ATÉ%') as despesa_empenhada,
       max(r.valor) filter (where r.cod_conta = 'TotalDespesas' and r.coluna ilike 'DESPESAS LIQUIDADAS ATÉ%') as despesa_liquidada,
       max(r.valor) filter (where r.cod_conta = 'TotalDespesas' and r.coluna ilike 'DESPESAS PAGAS ATÉ%') as despesa_paga
from core.receita r join ultimo u on u.exercicio = r.exercicio and u.periodo = r.periodo
group by r.exercicio, u.periodo;

-- ===== Câmara de Vereadores =====
create or replace table core.proposicao as
select try_cast(id as bigint) as id, try_cast(ano as integer) as ano, try_cast(numero as integer) as numero, especie,
       sigla_especie, trim(ementa) as ementa, url, destinatario,
       try_cast(atualizado_em as timestamp) as atualizado_em
from staging.cm_proposicoes
where id is not null
qualify row_number() over (partition by id order by atualizado_em desc nulls last) = 1;

-- Quem assina as proposições: vereadores, comissões, bancadas, Mesa Diretora, Executivo. O id do autor é
-- a chave. O cargo vem do cadastro da Câmara (/parlamentares?all, todas as legislaturas); para quem
-- não está nele, vem do tratamento no nome ("Ver.ª" é vereadora); para os outros proponentes, do começo do
-- nome. O tratamento sai do nome uma vez, aqui; o resto do painel lê o nome pronto desta tabela.
-- A foto é a do cadastro, reduzida em data/fotos; quem não tem fica sem (o painel mostra as iniciais).
create or replace table core.vereador as
with assinou as (
  select try_cast(id_autor as bigint) as id,
         -- o nome e o partido do pedido mais recente (o partido muda com o tempo)
         arg_max(nome, (try_cast(id_proposicao as bigint), nome)) as bruto,
         arg_max(partido, (try_cast(id_proposicao as bigint), partido)) as partido
  from staging.cm_autores where id_autor is not null group by 1
),
cadastro as (
  select try_cast("ID" as bigint) as id, max(cargo) as cargo, max(partido) as partido
  from staging.cm_parlamentares where "ID" is not null group by 1
)
select a.id,
       coalesce(nullif(trim(regexp_replace(a.bruto, '^\s*(Ver\.\s*ª|Ver\.|Vice-Prefeit[ao])\s*', '')), ''),
                a.bruto) as nome,
       coalesce(c.partido, a.partido) as partido,
       coalesce(c.cargo, case
         when regexp_matches(a.bruto, '^\s*Ver\.\s*ª') then 'Vereadora'
         when regexp_matches(a.bruto, '^\s*Ver\.') then 'Vereador'
         when regexp_matches(a.bruto, '^\s*Vice-Prefeita') then 'Vice-prefeita'
         when regexp_matches(a.bruto, '^\s*Vice-Prefeito') then 'Vice-prefeito'
         when regexp_matches(a.bruto, '^\s*Comiss') then 'Comissão'
         when regexp_matches(a.bruto, '^\s*Bancada') then 'Bancada'
         when regexp_matches(a.bruto, '^\s*Mesa Diretora') then 'Mesa Diretora'
         when regexp_matches(a.bruto, '^\s*Executivo Municipal') then 'Executivo municipal'
       end) as cargo,
       case when 'vereador-' || a.id || '.jpg' in (select chave from staging.fotos)
            then 'vereador-' || a.id || '.jpg' end as foto
from assinou a left join cadastro c using (id);

create or replace table core.bairro as
select try_cast("ID" as bigint) as id, nome from staging.cm_bairros where "ID" is not null;

-- Pedidos à prefeitura: pedidos de providência e indicações. O tema sai de slf/temas.yaml: a primeira
-- regra (na ordem do arquivo) cuja expressão aparece na ementa; sem nenhuma, "Outros". A situação é o
-- último passo de tramitação na Câmara (coletado aos poucos; sem consulta ainda, fica nula). Não diz se
-- a prefeitura atendeu.
create or replace table core.pedido as
select p.id, p.ano, p.numero, p.especie, p.sigla_especie, p.ementa, p.url,
       coalesce((select t.tema from staging.cm_temas t
                 where regexp_matches(lower(coalesce(p.ementa, '')), t.padrao)
                 order by t.ordem limit 1), 'Outros') as tema,
       tr.nome as situacao, d(tr.data) as situacao_data
from core.proposicao p
left join (select try_cast(id as bigint) as id, arg_max(nome, (verificado_em, data, nome)) as nome,
                  arg_max(data, (verificado_em, data, nome)) as data
           from staging.cm_tramitacoes where id is not null group by 1) tr on tr.id = p.id
where p.especie in ('Pedido de Providência', 'Indicação');

create or replace table core.pedido_autor as
select distinct try_cast(a.id_proposicao as bigint) as id_pedido, try_cast(a.id_autor as bigint) as id_vereador
from staging.cm_autores a
join core.pedido p on p.id = try_cast(a.id_proposicao as bigint);

-- Partido de cada pedido: o do autor naquela proposição, nunca o de hoje (o vereador pode ter trocado
-- de partido depois). Um pedido conta uma vez por partido; comissão e Mesa Diretora não contam (D44).
create or replace table core.pedido_partido as
select distinct try_cast(a.id_proposicao as bigint) as id_pedido, trim(a.partido) as partido
from staging.cm_autores a
join core.pedido p on p.id = try_cast(a.id_proposicao as bigint)
left join core.vereador v on v.id = try_cast(a.id_autor as bigint)
where coalesce(trim(a.partido), '') <> '' and coalesce(v.cargo, '') not in ('Comissão', 'Mesa Diretora');

-- Bairro do pedido: o que a API da Câmara liga (fonte "camara") e o que a ementa diz logo depois da
-- palavra "bairro" (fonte "ementa"), pelo nome oficial ou por um apelido de slf/bairros.yaml.
create or replace table core.pedido_bairro as
with padroes as (
  -- o nome oficial entra como texto literal (metacaracteres escapados); os apelidos são expressões regulares
  select id as id_bairro,
         regexp_replace(strip_accents(lower(nome)), '([.^$*+?()\[\]{}|\\])', '\\\1', 'g') as padrao
  from core.bairro
  union all
  select b.id, a.padrao from staging.cm_bairro_apelido a
  join core.bairro b on strip_accents(lower(b.nome)) = strip_accents(lower(a.bairro))
),
pela_api as (
  select distinct try_cast(v.id_proposicao as bigint) as id_pedido, try_cast(v.id_bairro as bigint) as id_bairro
  from staging.cm_proposicao_bairro v
),
pelo_texto as (
  select distinct p.id as id_pedido, x.id_bairro
  from core.pedido p join padroes x
    on regexp_matches(strip_accents(lower(coalesce(p.ementa, ''))), 'bairro\s+(' || x.padrao || ')\b')
)
select id_pedido, id_bairro, min(fonte) as fonte from (
  select *, 'camara' as fonte from pela_api
  union all
  select *, 'ementa' as fonte from pelo_texto
) j
where id_pedido in (select id from core.pedido)
group by id_pedido, id_bairro;

create or replace table core.tema as
select ordem, tema from staging.cm_temas
union all select 999, 'Outros';
