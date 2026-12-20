import { BarraProgresso, BarrasValor, CartaoCapa, CartaoPergunta, Grupo } from '../componentes/cartoes'
import { useCarregar } from '../componentes/carregar'
import { MedidorLRF } from '../componentes/medidor'
import { BlocoPadrao, capaPadrao, ColunasAno } from '../componentes/padrao'
import { Carregado, Fontes, Rodape, Topo } from '../componentes/pecas'
import { dados } from '../dados'
import { brlCurto, brlMi, data, frasePadrao, num, partesPadrao, pct, pctDireto } from '../formato'
import { link } from '../rotas'
import type { Inicio } from '../tipos'

/* A primeira tela (D44): o que uma pessoa da cidade quer saber sobre o dinheiro dela em 10 segundos.
   Um cartão por pergunta, cada um com a data do dado e um link para o detalhe. Descreve, não julga.
   Os cartões vêm em grupos por assunto (D50), na mesma ordem de antes. */

function QuemMaisRecebeu({ r }: { r: Inicio['recebeu'] }) {
  if (!r) {
    return (
      <CartaoPergunta pergunta="Quem mais recebeu da prefeitura">
        <p class="vazio">O TCE-SP ainda não trouxe um ano completo de pagamentos.</p>
      </CartaoPergunta>
    )
  }
  const c = r.concentracao
  const temPadrao = c.anos.some((a) => a.ate === null)
  const um = (n: number) => pctDireto(n, 1)
  return (
    <CartaoCapa href={link.fichas('fornecedores', `pago-${r.ano}`)} rotuloLink={temPadrao ? 'Ver todas e a evolução por ano' : 'Ver todas'}
      capa={{
        manchete: `Em ${r.ano}, a prefeitura pagou`,
        valor: brlCurto(r.total),
        nota: r.total_empresas > 0
          ? <><strong>{brlCurto(r.total_empresas)}</strong> deles a empresas. As cinco empresas que mais receberam somam <strong>{pct(r.empresas.reduce((s, e) => s + e.valor, 0) / r.total_empresas)}</strong> disso:</>
          : 'As cinco empresas que mais receberam:',
      }}>
      <BarrasValor formato={brlCurto}
        linhas={r.empresas.map((e) => ({ chave: e.id, nome: e.nome, valor: e.valor, href: link.fornecedor(e.id) }))} />
      {temPadrao && (
        <>
          <p class="rotulo">Parte das 10 maiores empresas, ano a ano</p>
          <ColunasAno compacto formato={um} rotuloValor="Parte das 10 maiores empresas" destaque={c.destaque?.ano}
            referencia={c.mediana != null ? { valor: c.mediana, rotulo: 'mediana dos anos completos' } : undefined}
            pontos={c.anos.map((a) => ({ ano: a.ano, valor: a.pct_top10, parcial: a.ate ? `até ${data(a.ate).slice(0, 5)}` : null }))} />
        </>
      )}
      <p class="apagado pequeno">
        Sem órgãos públicos e bancos. Fonte: TCE-SP{!temPadrao && r.ate ? `, ${r.ano_corrente} até ${data(r.ate)}` : ''}.
      </p>
    </CartaoCapa>
  )
}

/* Os padrões dos pagamentos a empresas (D47): quatro blocos de padrão (D46), um por pergunta. Cada um
   compara os anos completos entre si; o ano que ainda não fechou aparece hachurado, fora da frase. */
function PadroesPagamentos({ r }: { r: Inicio['recebeu'] }) {
  if (!r) return null
  const p = r.padroes
  const completos = p.anos.filter((a) => a.ate === null)
  if (!completos.length) return null
  const um = (n: number) => pctDireto(n, 1)
  const parcial = (a: { ate: string | null }) => (a.ate ? `até ${data(a.ate).slice(0, 5)}` : null)
  const aberto = p.anos.find((a) => a.ate !== null)
  const hachurado = aberto ? <p>O ano hachurado ({aberto.ano}) vai até {data(aberto.ate)} e não entra na frase nem na comparação entre os anos.</p> : null
  const recorte = 'Ficam de fora pessoa física, órgãos públicos e bancos (repasses).'

  const fraseTotal = frasePadrao(p.total, completos.map((a) => ({ ano: a.ano, valor: a.pago })), brlCurto,
    (v) => `a prefeitura pagou ${v} a empresas`)
  const fraseDezembro = frasePadrao(p.dezembro, completos.map((a) => ({ ano: a.ano, valor: a.pct_dezembro })), um,
    (v) => `dezembro teve ${v} do que a prefeitura pagou a empresas no ano`)
  const fraseSemestre = frasePadrao(p.semestre1, completos.map((a) => ({ ano: a.ano, valor: a.pct_semestre1 })), um,
    (v) => `o primeiro semestre teve ${v} do que a prefeitura pagou a empresas no ano`)
  // capa de cada bloco (D51): a mesma frase, em manchete, número e nota
  const capaTotal = capaPadrao(partesPadrao(p.total, completos.map((a) => ({ ano: a.ano, valor: a.pago })), brlCurto,
    (v) => `a prefeitura pagou a empresas ${v}`))
  const capaDezembro = capaPadrao(partesPadrao(p.dezembro, completos.map((a) => ({ ano: a.ano, valor: a.pct_dezembro })), um,
    (v) => `dezembro teve ${v} do que a prefeitura pagou a empresas no ano`))
  const capaSemestre = capaPadrao(partesPadrao(p.semestre1, completos.map((a) => ({ ano: a.ano, valor: a.pct_semestre1 })), um,
    (v) => `o primeiro semestre teve ${v} do que a prefeitura pagou a empresas no ano`))
  const fixas = completos.map((a) => a.pct_fixas).filter((v): v is number => v != null)
  const porAno = completos.map((a) => a.empresas)

  return (
    <>
      {fraseTotal && (
        <BlocoPadrao pergunta="A prefeitura pagou mais a empresas em algum ano?" mudou={fraseTotal} capa={capaTotal}
          metodo={<>
            <p>Soma do que a prefeitura pagou a empresas em cada ano, pelos dados do TCE-SP. {recorte}</p>
            <p>São os valores de cada ano, sem correção pela inflação.</p>
            {hachurado}
            <p>O destaque é o ano completo que fica a 1,5 vez ou mais da mediana dos outros.</p>
          </>}>
          <ColunasAno compacto formato={brlMi} rotuloValor="Pago a empresas" destaque={p.total.destaque?.ano}
            pontos={p.anos.map((a) => ({ ano: a.ano, valor: a.pago, parcial: parcial(a) }))} />
        </BlocoPadrao>
      )}
      {fraseDezembro && (
        <BlocoPadrao pergunta="Dezembro pesa mais que os outros meses?" mudou={fraseDezembro} capa={capaDezembro}
          metodo={<>
            <p>Pagamentos a empresas com data em dezembro, divididos pelo total pago a empresas no mesmo ano. {recorte}</p>
            <p>Se todo mês pagasse igual, cada um teria {um(100 / 12)} do ano.</p>
            <p>Só entram anos que já têm dezembro no TCE-SP. O destaque é o ano a 3 pontos ou mais da mediana dos outros.</p>
          </>}>
          <ColunasAno compacto formato={um} rotuloValor="Parte do ano paga em dezembro" destaque={p.dezembro.destaque?.ano}
            referencia={{ valor: 100 / 12, rotulo: 'se todo mês pagasse igual' }}
            pontos={completos.filter((a) => a.pct_dezembro != null).map((a) => ({ ano: a.ano, valor: a.pct_dezembro as number }))} />
        </BlocoPadrao>
      )}
      {fraseSemestre && (
        <BlocoPadrao pergunta="Quanto do ano é pago no primeiro semestre?" mudou={fraseSemestre} capa={capaSemestre}
          metodo={<>
            <p>Pagamentos a empresas de janeiro a junho, divididos pelo total pago a empresas no mesmo ano. {recorte}</p>
            <p>Se os dois semestres pagassem igual, o primeiro teria {um(50)}.</p>
            <p>Só entram anos que já têm dezembro no TCE-SP. O destaque é o ano a 3 pontos ou mais da mediana dos outros.</p>
          </>}>
          <ColunasAno compacto formato={um} rotuloValor="Parte do ano paga no primeiro semestre" destaque={p.semestre1.destaque?.ano}
            referencia={{ valor: 50, rotulo: 'metade do ano' }}
            pontos={completos.filter((a) => a.pct_semestre1 != null).map((a) => ({ ano: a.ano, valor: a.pct_semestre1 as number }))} />
        </BlocoPadrao>
      )}
      {p.anos_completos >= 2 && p.empresas_fixas > 0 && fixas.length > 0 && (
        <BlocoPadrao pergunta="As empresas pagas são as mesmas de um ano para o outro?"
          mudou={`${num(p.empresas_fixas)} empresas receberam em todos os ${p.anos_completos} anos completos. Elas ficaram com `
            + `${Math.min(...fixas) === Math.max(...fixas) ? um(fixas[0]) : `${um(Math.min(...fixas))} a ${um(Math.max(...fixas))}`} `
            + 'do que a prefeitura pagou a empresas em cada um desses anos.'}
          href={link.fichas('fornecedores')} rotuloLink="Ver as empresas"
          capa={{
            manchete: `Receberam da prefeitura em todos os ${p.anos_completos} anos completos`,
            valor: num(p.empresas_fixas), unidade: 'empresas',
            nota: <>Elas ficaram com {Math.min(...fixas) === Math.max(...fixas) ? <strong>{um(fixas[0])}</strong> : <><strong>{um(Math.min(...fixas))}</strong> a <strong>{um(Math.max(...fixas))}</strong></>} do que a prefeitura pagou a empresas em cada um desses anos.</>,
          }}
          metodo={<>
            <p>A mesma empresa é o mesmo CNPJ. Entra no grupo quem recebeu da prefeitura em todos os anos completos do TCE-SP. {recorte}</p>
            <p>Em cada ano completo, de {num(Math.min(...porAno))} a {num(Math.max(...porAno))} empresas receberam.</p>
            {hachurado}
            <p>Quando um ano novo fechar, o grupo pode encolher: basta a empresa não receber nesse ano.</p>
          </>}>
          <ColunasAno compacto formato={um} rotuloValor="Parte paga às empresas presentes em todos os anos completos"
            pontos={p.anos.filter((a) => a.pct_fixas != null).map((a) => ({ ano: a.ano, valor: a.pct_fixas as number, parcial: parcial(a) }))} />
        </BlocoPadrao>
      )}
    </>
  )
}

function Emendas({ e }: { e: Inicio['emendas'] }) {
  const fracao = e.indicado > 0 ? e.transferido / e.indicado : 0
  return (
    <CartaoCapa href={link.emendas()} rotuloLink="Ver emendas"
      capa={{
        manchete: 'Das emendas Pix indicadas para a cidade, já foi transferido',
        valor: pct(fracao),
        nota: <><strong>{brlCurto(e.transferido)}</strong> de <strong>{brlCurto(e.indicado)}</strong> indicados.</>,
      }}>
      <BarraProgresso parte={e.transferido} todo={e.indicado} rotulo={`${pct(fracao)} do indicado já foi transferido`} />
    </CartaoCapa>
  )
}

function Parados({ p }: { p: Inicio['parados'] }) {
  return (
    <CartaoCapa href={link.pedidos()} rotuloLink="Ver pedidos"
      capa={{
        manchete: `Parados na Câmara há mais de ${p.dias} dias`,
        valor: num(p.total), unidade: p.total === 1 ? 'pedido' : 'pedidos',
        nota: 'de providência e indicações, em comissão, pauta ou parecer.',
      }}>
      {p.por_situacao.length > 0 && (
        <ul class="pequeno situacoes">
          {p.por_situacao.slice(0, 3).map((s) => <li key={s.situacao}>{s.situacao}: <strong>{num(s.pedidos)}</strong></li>)}
        </ul>
      )}
      {p.sem_situacao > 0 && (
        <p class="apagado pequeno">
          Ainda conferindo a situação de {num(p.sem_situacao)} pedidos: ela chega aos poucos, 2.000 por dia.
        </p>
      )}
    </CartaoCapa>
  )
}

function Partidos({ partidos }: { partidos: Inicio['partidos'] }) {
  if (!partidos.length) {
    return (
      <CartaoPergunta pergunta="Partido que mais pediu obras e serviços">
        <p class="vazio">Sem pedidos com partido.</p>
      </CartaoPergunta>
    )
  }
  return (
    <CartaoCapa capa={{ manchete: 'Partido que mais pediu obras e serviços', valor: partidos[0].partido }}>
      <BarrasValor formato={num} linhas={partidos.map((p) => ({ chave: p.partido, nome: p.partido, valor: p.pedidos }))} />
      <p class="apagado pequeno">
        Pedidos de providência e indicações, pelo partido do vereador na época de cada pedido. Pedido de dois
        vereadores do mesmo partido conta uma vez.
      </p>
    </CartaoCapa>
  )
}

function Bairros({ bairros }: { bairros: Inicio['bairros'] }) {
  return (
    <CartaoPergunta pergunta="Bairros que mais pedem" href={link.pedidos()} rotuloLink="Ver pedidos">
      {bairros.length ? <BarrasValor formato={num} linhas={bairros.map((b) => ({ chave: String(b.id), nome: b.nome, valor: b.pedidos }))} />
        : <p class="vazio">Sem pedidos com bairro.</p>}
    </CartaoPergunta>
  )
}

function Folha({ f }: { f: Inicio['folha'] }) {
  if (!f) return null
  return (
    <CartaoCapa href={link.contas()} rotuloLink="Ver contas"
      capa={{
        manchete: `No ${f.periodo}º quadrimestre de ${f.exercicio}, foi para pessoal`,
        valor: pctDireto(f.pct_rcl),
        nota: <>da receita corrente líquida da prefeitura. A Lei de Responsabilidade Fiscal acende o alerta em <strong>{pctDireto(f.limite_alerta, 1)}</strong> e o máximo é <strong>{pctDireto(f.limite_maximo, 0)}</strong>.</>,
      }}>
      <MedidorLRF ultimo={f} />
    </CartaoCapa>
  )
}

/** As maiores áreas do último ano completo (D48). A comparação ano a ano fica na aba Contas. */
function Areas({ a }: { a: Inicio['areas'] }) {
  if (!a || !a.itens.length) return null
  const parte = new Map(a.itens.map((i) => [i.funcao, i.pct]))
  return (
    <CartaoPergunta pergunta={`Para que áreas foi o dinheiro da prefeitura em ${a.ano}`} href={link.contas()}
      rotuloLink="Comparar as áreas ano a ano">
      <BarrasValor formato={brlCurto}
        linhas={a.itens.map((i) => ({ chave: i.funcao, nome: `${i.funcao} · ${pctDireto(parte.get(i.funcao), 1)}`, valor: i.pago }))} />
      <p class="apagado pequeno">As {a.itens.length} maiores áreas de {brlCurto(a.total)} pagos no ano. Fonte: TCE-SP.</p>
    </CartaoPergunta>
  )
}

export function TelaInicio() {
  const inicio = useCarregar(() => dados.inicio(), [])
  const fontes = useCarregar(() => dados.fontes(), [])
  const cidade = fontes.dados?.ente.nome ?? 'A cidade'
  return (
    <>
      <Topo titulo={cidade}
        sub={inicio.dados ? `Para onde vai o dinheiro da cidade · dados até ${data(inicio.dados.data_referencia)}`
          : 'Para onde vai o dinheiro da cidade'} />
      <main class="conteudo">
        <Carregado estado={inicio} oque="o início">
          {(i) => (
            <>
              <Grupo titulo="Pagamentos a empresas, ano a ano">
                <PadroesPagamentos r={i.recebeu} />
              </Grupo>
              <Grupo titulo="Para onde foi o dinheiro">
                <Areas a={i.areas} />
                <QuemMaisRecebeu r={i.recebeu} />
              </Grupo>
              <Grupo titulo="Emendas">
                <Emendas e={i.emendas} />
              </Grupo>
              <Grupo titulo="Pedidos à prefeitura">
                <Parados p={i.parados} />
                <Partidos partidos={i.partidos} />
                <Bairros bairros={i.bairros} />
              </Grupo>
              <Grupo titulo="Contas da cidade">
                <Folha f={i.folha} />
              </Grupo>
              <Grupo>
                <Fontes fontes={i.fontes} />
                <p class="pequeno rodape-inicio"><a href={link.fontes()}>De onde vem cada dado</a></p>
              </Grupo>
            </>
          )}
        </Carregado>
        <Rodape />
      </main>
    </>
  )
}
