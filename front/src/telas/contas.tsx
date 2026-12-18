import { useState } from 'preact/hooks'
import { useCarregar } from '../componentes/carregar'
import { BarrasValor, Cartao, CartaoCapa, CartaoPergunta, Grupo } from '../componentes/cartoes'
import { useLargura } from '../componentes/largura'
import { Legenda } from '../componentes/legenda'
import { MedidorLRF } from '../componentes/medidor'
import { BlocoPadrao, capaPadrao, ColunasAno } from '../componentes/padrao'
import { Carregado, Fontes, Rodape, Topo } from '../componentes/pecas'
import { dados } from '../dados'
import { brl, brlCurto, brlMi, data, frasePadrao, partesPadrao, pctDireto } from '../formato'
import type { AreasGasto, LimitePessoal, MinimoLegal, ResultadoAnual } from '../tipos'

/** Valor curto para caber em cima da coluna: "R$ 344 mi", "R$ 23,9 mi", "R$ 380 mil". */
function valorColuna(v: number): string {
  const um = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
  if (Math.abs(v) >= 1e8) return brlMi(v)
  if (Math.abs(v) >= 1e6) return `R$ ${um.format(v / 1e6)} mi`
  if (Math.abs(v) >= 1e5) return `R$ ${Math.round(v / 1e3)} mil`
  if (Math.abs(v) >= 1e3) return `R$ ${um.format(v / 1e3)} mil`
  return `R$ ${Math.round(v)}`
}

/** O que a prefeitura pagou em cada área (função orçamentária), pelo TCE-SP (D48):
 *  as áreas do último ano completo lado a lado e uma área de cada vez, ano a ano. */
function Areas({ a }: { a: AreasGasto }) {
  const [escolhida, setEscolhida] = useState('Educação')
  const [modo, setModo] = useState<'valor' | 'parte'>('valor')
  if (!a.areas.length) return null
  const area = a.areas.find((x) => x.funcao === escolhida) ?? a.areas[0]
  const um = (n: number) => pctDireto(n, 1)
  const ate = new Map(a.anos.map((x) => [x.ano, x.ate]))
  const completos = area.anos.filter((x) => !ate.get(x.ano))
  const aberto = a.anos.find((x) => x.ate !== null)
  const parcial = (ano: number) => { const d = ate.get(ano); return d ? `até ${data(d).slice(0, 5)}` : null }

  const doAno = (x: AreasGasto['areas'][number]) => x.anos.find((y) => y.ano === a.ano)
  const totalAno = a.anos.find((x) => x.ano === a.ano)?.total ?? 0
  const linhas = a.areas.map((x) => ({
    chave: x.funcao, nome: `${x.funcao} · ${um(doAno(x)?.pct ?? 0)}`, valor: doAno(x)?.pago ?? 0,
  }))

  // no meio da frase a soma das pequenas vai em minúscula; as áreas com nome ficam como no orçamento
  const naFrase = a.outras.length && area === a.areas[a.areas.length - 1] ? area.funcao.toLowerCase() : area.funcao
  const frase = modo === 'valor'
    ? frasePadrao(area.valor, completos.map((x) => ({ ano: x.ano, valor: x.pago })), brlCurto,
      (v) => `a prefeitura pagou ${v} em ${naFrase}`)
    : frasePadrao(area.parte, completos.map((x) => ({ ano: x.ano, valor: x.pct })), um,
      (v) => `${v} do que a prefeitura pagou no ano foi para ${naFrase}`)
  // a capa (D51) diz a mesma frase em outra ordem, para o número ficar no meio dela
  const capa = capaPadrao(modo === 'valor'
    ? partesPadrao(area.valor, completos.map((x) => ({ ano: x.ano, valor: x.pago })), brlCurto,
      (v) => `a prefeitura pagou ${v} em ${naFrase}`)
    : partesPadrao(area.parte, completos.map((x) => ({ ano: x.ano, valor: x.pct })), um,
      (v) => `foi para ${naFrase} ${v} do que a prefeitura pagou no ano`))

  const pergunta = modo === 'valor' ? `${area.funcao}: quanto a prefeitura pagou por ano?` : `${area.funcao}: que parte do total do ano?`
  // o seletor e o filtro mudam só este cartão, então ficam dentro dele, logo abaixo da pergunta (D50)
  const controles = (
    <>
      <label class="rotulo" for="area">Compare uma área ano a ano</label>
      <select id="area" class="seletor" value={area.funcao}
        onChange={(e) => setEscolhida((e.target as HTMLSelectElement).value)}>
        {a.areas.map((x) => <option key={x.funcao} value={x.funcao}>{x.funcao}</option>)}
      </select>
      <div class="filtros" role="group" aria-label="O que comparar">
        <button type="button" class="filtro" aria-pressed={modo === 'valor'} onClick={() => setModo('valor')}>Valor pago</button>
        <button type="button" class="filtro" aria-pressed={modo === 'parte'} onClick={() => setModo('parte')}>Parte do total</button>
      </div>
    </>
  )

  return (
    <>
      {a.ano != null && (
        <CartaoPergunta pergunta={`Para que áreas foi o dinheiro da prefeitura em ${a.ano}`}>
          <BarrasValor linhas={linhas} formato={brlCurto} />
          <p class="apagado pequeno">
            Só a prefeitura: {brlCurto(totalAno)} pagos em {a.ano}. O percentual é a parte de cada área nesse total. Fonte: TCE-SP.
          </p>
        </CartaoPergunta>
      )}
      {frase ? (
        <BlocoPadrao pergunta={pergunta} mudou={frase} controles={controles} capa={capa}
          metodo={<>
            <p>
              A área é a função orçamentária que a própria prefeitura informa ao TCE-SP em cada pagamento
              (lista da Portaria MOG 42/1999). Entra tudo o que a prefeitura pagou, a empresas, pessoas e outros órgãos.
            </p>
            <p>
              Só as contas da prefeitura. Câmara e fundos municipais prestam contas à parte e não entram aqui.
              Por isso o total é menor que a despesa paga do quadro "Receita e despesa do ano", que é a conta
              consolidada do município.
            </p>
            {a.outras.length > 0 && (
              <p>
                Área que não chega a 1% do total em nenhum ano completo entra somada em "Outras áreas": {a.outras.join(', ')}.
              </p>
            )}
            {modo === 'valor'
              ? <p>São os valores de cada ano, sem correção pela inflação. O destaque é o ano completo que fica a 1,5 vez ou mais da mediana dos outros.</p>
              : <p>O pago na área dividido por tudo o que a prefeitura pagou no mesmo ano. O destaque é o ano completo a 3 pontos ou mais da mediana dos outros.</p>}
            {aberto && <p>O ano hachurado ({aberto.ano}) vai até {data(aberto.ate)} e não entra na frase nem na comparação entre os anos.</p>}
          </>}>
          {modo === 'valor'
            ? <ColunasAno compacto formato={valorColuna} rotuloValor={`Pago em ${area.funcao}`} destaque={area.valor.destaque?.ano}
              pontos={area.anos.map((x) => ({ ano: x.ano, valor: x.pago, parcial: parcial(x.ano) }))} />
            : <ColunasAno compacto formato={um} rotuloValor={`Parte de ${area.funcao} no total pago`} destaque={area.parte.destaque?.ano}
              pontos={area.anos.filter((x) => x.pct != null).map((x) => ({ ano: x.ano, valor: x.pct as number, parcial: parcial(x.ano) }))} />}
        </BlocoPadrao>
      ) : (
        <Cartao titulo={pergunta} controles={controles}>
          <p class="vazio">Ainda não há anos completos desta área para comparar.</p>
        </Cartao>
      )}
    </>
  )
}

const FIM_DO_BIMESTRE = ['fevereiro', 'abril', 'junho', 'agosto', 'outubro', 'dezembro']
// embaixo da coluna só cabe uma linha curta na versão compacta do gráfico
const FIM_CURTO = ['fev.', 'abr.', 'jun.', 'ago.', 'out.', 'dez.']

const TEXTO_MINIMO: Record<MinimoLegal['area'], { titulo: string; onde: string; lei: string; conta: string }> = {
  educacao: {
    titulo: 'Educação', onde: 'no ensino', lei: 'Constituição Federal, art. 212',
    conta: 'Do lado do gasto só entra a manutenção e desenvolvimento do ensino: salário de professor, escola, transporte e material escolar. Merenda e aposentadoria ficam de fora.',
  },
  saude: {
    titulo: 'Saúde', onde: 'na saúde', lei: 'Lei Complementar 141/2012, art. 7º',
    conta: 'Do lado do gasto só entram as ações e serviços públicos de saúde pagos com dinheiro de impostos. O que é pago com repasse do SUS fica de fora.',
  },
}

/** Os mínimos da lei em educação (25%) e saúde (15%), ano a ano, com a linha do mínimo (D49).
 *  O número é o que a prefeitura declara ao Tesouro; o gráfico descreve e não julga. */
function Minimos({ lista }: { lista: MinimoLegal[] }) {
  return (
    <>
      {lista.map((m) => {
        const t = TEXTO_MINIMO[m.area]
        const minimo = pctDireto(m.minimo, 0)
        const aberto = m.anos.find((x) => x.bimestre !== null)
        let frase = `Em ${m.ano}, a prefeitura declarou ter aplicado ${pctDireto(m.pct)} da receita de impostos ${t.onde}`
          + `${m.aplicado != null ? ` (${brlCurto(m.aplicado)})` : ''}. O mínimo da lei é ${minimo}.`
        if (m.completos > 1) frase += ` Nos ${m.completos} anos completos, ficou entre ${pctDireto(m.menor)} e ${pctDireto(m.maior)}.`
        if (m.abaixo.length) frase += ` Abaixo do mínimo em ${m.abaixo.join(', ')}.`
        return (
          <BlocoPadrao key={m.area}
            pergunta={`${t.titulo}: a prefeitura aplicou o mínimo de ${minimo} dos impostos?`}
            mudou={frase}
            // a capa (D51) guarda o "declarou": o número é da prefeitura, e quem julga é o TCE-SP (D49)
            capa={{
              manchete: `Em ${m.ano}, a prefeitura declarou ter aplicado ${t.onde}`,
              valor: pctDireto(m.pct),
              nota: <>
                da receita de impostos{m.aplicado != null && <> (<strong>{brlCurto(m.aplicado)}</strong>)</>}. O mínimo da lei é <strong>{minimo}</strong>.
                {m.completos > 1 && <> Nos {m.completos} anos completos, ficou entre <strong>{pctDireto(m.menor)}</strong> e <strong>{pctDireto(m.maior)}</strong>.</>}
                {m.abaixo.length > 0 && ` Abaixo do mínimo em ${m.abaixo.join(', ')}.`}
              </>,
            }}
            metodo={<>
              <p>
                A lei manda o município aplicar {t.onde} pelo menos {minimo} do que arrecada com impostos, contando
                os repasses de impostos que recebe do estado e da União ({t.lei}).
              </p>
              <p>
                O percentual é o que a própria prefeitura declara ao Tesouro Nacional no fechamento do ano
                (RREO, Anexo 14, 6º bimestre). Quem confere a conta e julga se o mínimo foi cumprido é o TCE-SP,
                e o número dele pode ser outro.
              </p>
              <p>
                {t.conta} Por isso o percentual não bate com a "Parte do total" do bloco acima, que divide tudo
                o que a prefeitura pagou na área por tudo o que ela pagou no ano.
              </p>
              {aberto && (
                <p>
                  O ano hachurado ({aberto.ano}) vai até {FIM_DO_BIMESTRE[(aberto.bimestre as number) - 1]}. O mínimo
                  vale para o ano inteiro, então ele não entra na frase nem na comparação.
                </p>
              )}
            </>}>
            <ColunasAno compacto formato={(n) => pctDireto(n)} rotuloValor={`Receita de impostos aplicada ${t.onde}`}
              referencia={{ valor: m.minimo, rotulo: 'Mínimo da lei' }}
              // verde só descreve o número declarado em relação à linha; quem julga é o TCE-SP (D49)
              rotuloAtingiu="declarado igual ou acima do mínimo" rotuloNaoAtingiu="declarado abaixo do mínimo"
              pontos={m.anos.map((x) => ({
                ano: x.ano, valor: x.pct,
                parcial: x.bimestre !== null ? `até ${FIM_CURTO[x.bimestre - 1]}` : null,
                atingiu: x.bimestre !== null ? undefined : !m.abaixo.includes(x.ano),
              }))} />
          </BlocoPadrao>
        )
      })}
    </>
  )
}

function Medidor({ ultimo }: { ultimo: LimitePessoal }) {
  return (
    <CartaoCapa capa={{
      manchete: `Pessoal sobre a RCL no ${ultimo.periodo}º quadrimestre de ${ultimo.exercicio}`,
      valor: pctDireto(ultimo.pct_rcl),
    }}>
      <MedidorLRF ultimo={ultimo} />
      <p class="apagado pequeno">
        Limites da LRF: alerta {pctDireto(ultimo.limite_alerta, 1)}, prudencial {pctDireto(ultimo.limite_prudencial, 1)},
        máximo {pctDireto(ultimo.limite_maximo, 0)} (arts. 20, 22 e 59).
      </p>
      <p class="pequeno">
        Despesa com pessoal de {brl(ultimo.despesa_pessoal)} sobre RCL ajustada de {brl(ultimo.rcl_ajustada)}.
      </p>
    </CartaoCapa>
  )
}

/** Série do percentual por quadrimestre, com as três linhas de limite. Tudo na mesma escala.
 *  Desenhada na largura real da caixa: o texto do eixo sai no tamanho de tokens.css em qualquer tela.
 *  Cada limite tem traço próprio e nome com valor na legenda; a cor nunca vai sozinha (D50). */
function Serie({ pontos }: { pontos: LimitePessoal[] }) {
  const [caixa, W] = useLargura()
  const L = 34, R = W - 50, T = 10, B = 176, H = 200
  const valores = pontos.map((p) => p.pct_rcl ?? 0)
  const yMin = Math.floor(Math.min(30, ...valores) / 5) * 5
  const yMax = 56
  const y = (v: number) => T + ((yMax - v) / (yMax - yMin)) * (B - T)
  const x = (i: number) => (pontos.length === 1 ? (L + R) / 2 : L + (i * (R - L)) / (pontos.length - 1))
  const linha = pontos.map((p, i) => `${x(i).toFixed(1)},${y(p.pct_rcl ?? 0).toFixed(1)}`).join(' ')
  const grade = []
  for (let v = yMin; v <= 50; v += 5) grade.push(v)
  const ult = pontos[pontos.length - 1]
  const limites: [number | null, string, string, string][] = [
    [ult.limite_maximo, 'lim max', 'txt-alto', pctDireto(ult.limite_maximo, 0)],
    [ult.limite_prudencial, 'lim', 'txt-atencao', pctDireto(ult.limite_prudencial, 1)],
    [ult.limite_alerta, 'lim alerta', 'txt-atencao', pctDireto(ult.limite_alerta, 1)],
  ]
  return (
    <figure class="grafico" ref={caixa}>
      <Legenda itens={[
        { marca: 'foco', texto: 'pessoal sobre a RCL' },
        { marca: 'lim-alerta', texto: `alerta: ${pctDireto(ult.limite_alerta, 1)}` },
        { marca: 'lim-prudencial', texto: `prudencial: ${pctDireto(ult.limite_prudencial, 1)}` },
        { marca: 'lim-maximo', texto: `máximo da lei: ${pctDireto(ult.limite_maximo, 0)}` },
      ]} />
      <svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`} role="img"
        aria-label={`Pessoal sobre a RCL de ${pontos[0].periodo}º quadrimestre de ${pontos[0].exercicio} a ${ult.periodo}º de ${ult.exercicio}: mínimo ${pctDireto(Math.min(...valores))}, máximo ${pctDireto(Math.max(...valores))}, último ${pctDireto(ult.pct_rcl)}.`}>
        {grade.map((v) => (
          <g key={v}>
            <line class="grade" x1={L} x2={R} y1={y(v)} y2={y(v)} />
            <text class="eixo" x={L - 6} y={y(v) + 4} text-anchor="end">{v}%</text>
          </g>
        ))}
        {limites.map(([v, classe, txt, rotulo]) => v != null && (
          <g key={rotulo}>
            <line class={classe} x1={L} x2={R} y1={y(v)} y2={y(v)} />
            <text class={`eixo ${txt}`} x={R + 8} y={y(v) + 4}>{rotulo}</text>
          </g>
        ))}
        <path class="area" d={`M${x(0)} ${B} L${linha.split(' ').join(' L')} L${x(pontos.length - 1)} ${B} Z`} />
        <polyline class="linha-dado" points={linha} />
        {pontos.map((p, i) => (
          <circle key={i} class={`ponto-dado ${i === pontos.length - 1 ? 'fim' : ''}`} cx={x(i)} cy={y(p.pct_rcl ?? 0)} r={i === pontos.length - 1 ? 4 : 3} />
        ))}
        {pontos.map((p, i) => p.periodo === 1 && (
          <text key={`a${i}`} class="eixo" x={x(i)} y={H - 6} text-anchor="middle">{p.exercicio}</text>
        ))}
      </svg>
    </figure>
  )
}

function Anual({ linhas }: { linhas: ResultadoAnual[] }) {
  return (
    <Cartao titulo="Receita e despesa do ano">
      <div class="tabela">
        <table class="compacta">
          <thead><tr><th>Ano</th><th class="num">Receita</th><th class="num">Despesa paga</th></tr></thead>
          <tbody>
            {linhas.map((l) => (
              <tr key={l.exercicio}>
                <td class="mono">{l.exercicio}{l.bimestre < 6 && <span class="apagado pequeno"><br />até {l.bimestre}º bim.</span>}</td>
                <td class="num">{brlCurto(l.receita_realizada)}</td>
                <td class="num">{brlCurto(l.despesa_paga)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p class="apagado pequeno">
        RREO Anexo 01, receita realizada e despesa paga até o último bimestre publicado de cada ano. É a conta
        consolidada do município, com os outros órgãos além da prefeitura.
      </p>
    </Cartao>
  )
}

export function TelaContas() {
  const contas = useCarregar(() => dados.contas(), [])
  return (
    <>
      <Topo titulo="Contas da cidade" sub="Prefeitura, dados que ela mesma declara ao TCE-SP e ao Tesouro (SICONFI)" />
      <main class="conteudo">
        <Carregado estado={contas} oque="as contas">
          {(c) => {
            const serie = [...c.limite_pessoal].sort((a, b) => a.exercicio - b.exercicio || a.periodo - b.periodo)
            return (
              <>
                <Grupo titulo="Para onde foi o dinheiro">
                  {c.areas && <Areas a={c.areas} />}
                </Grupo>
                <Grupo titulo="Mínimos da lei">
                  {c.minimos.length > 0 && <Minimos lista={c.minimos} />}
                </Grupo>
                <Grupo titulo="Gasto com pessoal">
                  {serie.length ? (
                    <>
                      <Medidor ultimo={serie[serie.length - 1]} />
                      <Cartao titulo="Por quadrimestre">
                        <Serie pontos={serie} />
                        <div class="tabela">
                          <table class="compacta">
                            <thead><tr><th>Quadr.</th><th class="num">% da RCL</th><th class="num">Pessoal</th></tr></thead>
                            <tbody>
                              {[...serie].reverse().map((p) => (
                                <tr key={`${p.exercicio}-${p.periodo}`}>
                                  <td class="mono">{p.periodo}º/{p.exercicio}</td>
                                  <td class="num">{pctDireto(p.pct_rcl)}</td>
                                  <td class="num">{brlCurto(p.despesa_pessoal)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </Cartao>
                    </>
                  ) : <p class="vazio">O SICONFI ainda não trouxe o RGF.</p>}
                </Grupo>
                <Grupo>
                  {c.resultado_anual.length > 0 && <Anual linhas={c.resultado_anual} />}
                  <Fontes fontes={c.fontes} />
                </Grupo>
              </>
            )
          }}
        </Carregado>
        <Rodape />
      </main>
    </>
  )
}
