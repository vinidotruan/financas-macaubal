import { useState } from 'preact/hooks'
import { Cartao, Numeros } from '../componentes/cartoes'
import { useCarregar } from '../componentes/carregar'
import { BlocoPadrao, capaPadrao, ColunasAno } from '../componentes/padrao'
import { Carregado, ChipCargo, Fontes, Foto, ListaSinais, Rodape, Topo } from '../componentes/pecas'
import { dados } from '../dados'
import { brl, brlCurto, data, documento, fraseConcentracao, linkPncp, num, partesConcentracao, pct, pctDireto, VAZIO } from '../formato'
import { link } from '../rotas'
import type { Fornecedor } from '../tipos'

function semAcento(t: string) {
  return t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
}

function BlocoConcentracao() {
  const inicio = useCarregar(() => dados.inicio(), [])
  const c = inicio.dados?.recebeu?.concentracao
  if (!c) return null
  const frase = fraseConcentracao(c)
  if (!frase) return null
  const um = (n: number) => pctDireto(n, 1)
  const pontos = c.anos.map((a) => ({ ano: a.ano, valor: a.pct_top10, parcial: a.ate ? `até ${data(a.ate).slice(0, 5)}` : null }))
  return (
    <BlocoPadrao pergunta="O dinheiro pago a empresas está concentrado em poucas?" mudou={frase}
      capa={capaPadrao(partesConcentracao(c))}
      metodo={<>
        <p>Soma do que a prefeitura pagou a cada credor em cada ano, pelos dados do TCE-SP, só da prefeitura. Ficam de fora pessoa física, órgãos públicos e bancos (repasses).</p>
        <p>O ano hachurado ainda não fechou na fonte e por isso não entra na frase nem na mediana.</p>
        <p>O destaque é o ano completo mais distante da mediana dos outros, com pelo menos 3 pontos de diferença.</p>
      </>}>
      <ColunasAno pontos={pontos} formato={um} rotuloValor="Parte das 10 maiores empresas" destaque={c.destaque?.ano}
        referencia={c.mediana != null ? { valor: c.mediana, rotulo: 'mediana dos anos completos' } : undefined} />
    </BlocoPadrao>
  )
}

export function TelaFichas({ lista, ordem }: { lista: 'parlamentares' | 'fornecedores'; ordem?: string }) {
  const [busca, setBusca] = useState('')
  const parlamentares = useCarregar(() => dados.parlamentares(), [])
  const fornecedores = useCarregar(() => dados.fornecedores(), [])
  const termo = semAcento(busca.trim())

  return (
    <>
      <Topo titulo="Fichas" sub="Quem mandou dinheiro e quem recebeu" />
      <main class="conteudo">
        <div class="filtros" role="group" aria-label="Tipo de ficha">
          <a class="filtro" aria-pressed={lista === 'parlamentares'} href={link.fichas('parlamentares')}>Parlamentares</a>
          <a class="filtro" aria-pressed={lista === 'fornecedores'} href={link.fichas('fornecedores')}>Fornecedores</a>
        </div>
        <label class="sr" for="busca">Buscar</label>
        <input id="busca" type="search" placeholder={lista === 'parlamentares' ? 'Buscar parlamentar' : 'Buscar fornecedor'}
          value={busca} onInput={(e) => setBusca((e.target as HTMLInputElement).value)} />

        {lista === 'parlamentares' ? (
          <Carregado estado={parlamentares} oque="os parlamentares">
            {(ps) => {
              const vis = ps.filter((p) => !termo || semAcento(p.nome).includes(termo))
              return vis.length ? (
                <Cartao titulo="Parlamentares">
                <p class="apagado pequeno">
                  Quanto cada deputado federal e senador indicou para a cidade em emendas Pix (transferências
                  especiais), do maior valor para o menor, e quanto disso já foi transferido.
                </p>
                <ul class="lista">
                  {vis.map((p) => (
                    <li key={p.codigo}>
                      <a href={link.parlamentar(p.codigo)}>
                        <span class="pessoa">
                          <Foto arquivo={p.foto} nome={p.nome} />
                          <span class="pessoa-corpo">
                            <span class="linha-topo"><span class="titulo">{p.nome} <ChipCargo cargo={p.cargo} /></span><ValorRotulado valor={p.indicado} rotulo="indicados" /></span>
                            <span class="apagado pequeno">
                              {p.transferido ? `${brlCurto(p.transferido)} transferidos` : 'nada transferido ainda'} · {p.emendas} {p.emendas === 1 ? 'emenda' : 'emendas'} · {p.planos} {p.planos === 1 ? 'plano' : 'planos'} · {p.primeiro_ano === p.ultimo_ano ? p.primeiro_ano : `${p.primeiro_ano} a ${p.ultimo_ano}`}
                            </span>
                          </span>
                        </span>
                      </a>
                    </li>
                  ))}
                </ul>
                </Cartao>
              ) : <p class="vazio">Ninguém com esse nome.</p>
            }}
          </Carregado>
        ) : (
          <Carregado estado={fornecedores} oque="os fornecedores">
            {(fs) => {
              // "pago-2025": pelo pago da prefeitura no ano (TCE-SP); sem ordem, pelo contratado (PNCP)
              const anoPago = ordem?.startsWith('pago-') ? ordem.slice(5) : null
              const anos = [...new Set(fs.flatMap((f) => Object.keys(f.pago_prefeitura ?? {})))].sort().reverse()
              const valor = (f: Fornecedor) => (anoPago ? f.pago_prefeitura?.[anoPago] ?? 0 : f.valor_total)
              const vis = fs
                .filter((f) => !termo || semAcento(f.nome).includes(termo) || (f.ni ?? '').includes(termo))
                // por pago, só quem a prefeitura pagou naquele ano; por contratado, todos (empresa só do TCE-SP entra com "–")
                .filter((f) => !anoPago || valor(f) !== 0)
                // por pago, as empresas vêm antes dos repasses: as 5 do topo são as 5 do cartão do Início
                .sort((a, b) => (anoPago ? Number(a.repasse) - Number(b.repasse) : 0) || valor(b) - valor(a)
                  || (a.id ?? '').localeCompare(b.id ?? ''))
              const mostrados = vis.slice(0, 100)
              return (
                <>
                  <label class="sr" for="ordem">Ordenar</label>
                  <select id="ordem" class="seletor" value={ordem ?? ''}
                    onChange={(e) => { location.hash = link.fichas('fornecedores', (e.target as HTMLSelectElement).value || undefined) }}>
                    <option value="">Maior contratado (PNCP)</option>
                    {anos.map((a) => <option key={a} value={`pago-${a}`}>Maior pago em {a} (TCE-SP)</option>)}
                  </select>
                  {/* em qualquer ordem; some durante a busca, para o resultado ficar logo abaixo do campo */}
                  {!termo && <BlocoConcentracao />}
                  {vis.length ? (
                <Cartao titulo="Fornecedores">
                  <p class="apagado pequeno">
                    {anoPago
                      ? `Quanto a prefeitura pagou a cada credor em ${anoPago}, do maior para o menor (TCE-SP). Empresas primeiro; órgãos públicos e bancos vêm depois, com um selo: recebem repasses e retenções.`
                      : 'Quanto cada empresa ou pessoa tem em contratos com os órgãos da cidade (valor global, já com os aditivos), do maior para o menor.'}{' '}
                    {vis.length > mostrados.length ? `Mostrando os ${mostrados.length} maiores de ${num(vis.length)}; use a busca para achar os outros.` : `${num(vis.length)} fornecedores.`}
                  </p>
                  <ul class="lista">
                    {mostrados.map((f, i) => {
                      const conteudo = (
                        <>
                          <span class="linha-topo">
                            <span class="titulo">{f.nome}{f.repasse && <> <span class="chip cargo">órgão público ou banco</span></>}</span>
                            <ValorRotulado valor={valor(f)} rotulo={anoPago ? `pagos em ${anoPago}` : 'contratados'} />
                          </span>
                          <span class="apagado pequeno">
                            {f.contratos
                              ? `${f.contratos} ${f.contratos === 1 ? 'contrato' : 'contratos'} · ${pct(f.pct_direto)} sem licitação`
                              : 'sem contrato no PNCP'}
                            {f.pago_total ? ` · ${brlCurto(f.pago_total)} pagos (TCE-SP)` : ''}
                          </span>
                        </>
                      )
                      return (
                        <li key={f.id ?? `pf-${i}`}>
                          {f.id ? <a href={link.fornecedor(f.id)}>{conteudo}</a> : <div class="item">{conteudo}</div>}
                        </li>
                      )
                    })}
                  </ul>
                </Cartao>
                  ) : <p class="vazio">Nenhum fornecedor com esse nome.</p>}
                </>
              )
            }}
          </Carregado>
        )}
        <Rodape />
      </main>
    </>
  )
}

export function TelaParlamentar({ codigo }: { codigo: string }) {
  const ficha = useCarregar(() => dados.parlamentar(codigo), [codigo])
  return (
    <Carregado estado={ficha} oque="o parlamentar">
      {(p) => (
        <>
          <Topo titulo={p.nome} volta={link.fichas('parlamentares')} avatar={<Foto arquivo={p.foto} nome={p.nome} grande />} sub={
            <>
              <ChipCargo cargo={p.cargo} />{p.cargo && ' '}
              {[p.uf, `código de autor ${p.codigo}`].filter(Boolean).join(' · ')}
              {p.link && <> · <a href={p.link} target="_blank" rel="noopener">{p.cargo?.startsWith('Senador') ? 'perfil no Senado' : 'perfil na Câmara dos Deputados'}</a></>}
            </>
          } />
          <main class="conteudo">
            <Cartao titulo="Emendas para a cidade">
              <Numeros itens={[
                { rotulo: 'Emendas', valor: num(p.emendas) },
                { rotulo: 'Indicado', valor: brlCurto(p.indicado) },
                { rotulo: 'Transferido', valor: brlCurto(p.transferido) },
              ]} />
              <ul class="lista">
                {p.emendas_lista.map((e) => (
                  <li key={e.codigo_emenda}>
                    <a href={link.emenda(e.codigo_emenda)}>
                      <span class="linha-topo"><span class="mono"><strong>{e.codigo}</strong></span><span class="valor">{brl(e.indicado)}</span></span>
                      <span class="apagado pequeno">{e.ano} · {e.planos} {e.planos === 1 ? 'plano' : 'planos'} · {brl(e.transferido)} transferidos</span>
                    </a>
                  </li>
                ))}
              </ul>
            </Cartao>
            <Cartao titulo="Sinais nas emendas">
              <ListaSinais sinais={p.sinais} vazio="Nenhum sinal nas emendas deste parlamentar." />
            </Cartao>
            <p class="apagado pequeno">Só emendas Pix (transferências especiais) por enquanto. As demais emendas federais e as estaduais entram nas próximas fases.</p>
            <Fontes fontes={p.fontes} />
            <Rodape />
          </main>
        </>
      )}
    </Carregado>
  )
}

export function TelaFornecedor({ id }: { id: string }) {
  const ficha = useCarregar(() => dados.fornecedor(id), [id])
  return (
    <Carregado estado={ficha} oque="o fornecedor">
      {(f) => {
        // "Contratado" (PNCP) e "Pago" (TCE-SP) têm fonte e período diferentes: cada número diz de onde vem e
        // desde quando, para o pago maior que o contratado não ser lido como pagamento a mais
        const desde = f.contratos ? data(f.primeiro_contrato)?.slice(3) : null
        const anosPagos = [...new Set(f.pagos.map((p) => p.ano))].sort((a, b) => a - b)
        const periodo = anosPagos.length > 1 ? `${anosPagos[0]} a ${anosPagos[anosPagos.length - 1]}` : `${anosPagos[0]}`
        return (
        <>
          <Topo titulo={f.nome} sub={`${f.pessoa_fisica ? 'Pessoa física ou MEI' : 'CNPJ'} ${documento(f.ni)}`} volta={link.fichas('fornecedores')} />
          <main class="conteudo">
            <Cartao titulo="Contratos e pagamentos">
              <Numeros itens={[
                { rotulo: 'Contratos', valor: num(f.contratos) },
                { rotulo: 'Contratado', valor: f.contratos ? brlCurto(f.valor_total) : VAZIO, notas: [desde && `PNCP, desde ${desde}`] },
                { rotulo: 'Pago', valor: f.pago_total ? brlCurto(f.pago_total) : VAZIO, notas: [anosPagos.length > 0 && `TCE-SP, ${periodo}`] },
              ]} />
              {desde && anosPagos.length > 0 && (
                <p class="apagado pequeno">
                  Os dois números não se comparam direto. O PNCP traz contratos assinados a partir de {desde}; o TCE-SP
                  traz tudo o que foi pago desde {anosPagos[0]}, inclusive por contratos mais antigos.
                </p>
              )}
              {f.repasse && <p class="apagado pequeno"><span class="chip cargo">órgão público ou banco</span> Recebe repasses ou retenções, não é venda de bem ou serviço.</p>}
            </Cartao>
            {f.pagos.length > 0 && (
              <Cartao titulo="Pagamentos por ano (TCE-SP)">
                <ul class="lista">
                  {f.pagos.map((p) => (
                    <li key={`${p.orgao_nome}-${p.ano}`}>
                      <div class="item"><span class="linha-topo"><span>{p.ano} · {p.orgao_nome}</span><span class="valor">{brl(p.valor)}</span></span></div>
                    </li>
                  ))}
                </ul>
              </Cartao>
            )}
            <Cartao titulo="Sinais">
              <ListaSinais sinais={f.sinais} vazio="Nenhum sinal nos contratos deste fornecedor." />
            </Cartao>
            <Cartao titulo="Contratos">
              {f.contratos_lista.length > 0 && (
                <ul class="lista">
                  {f.contratos_lista.map((c) => {
                    const pncp = linkPncp(c.id)
                    return (
                      <li key={c.id}>
                        <div class="item">
                          <span class="titulo">{c.objeto}</span>
                          <span class="linha-topo pequeno">
                            <span class="apagado">{c.modalidade ?? 'modalidade não informada'} · {data(c.data_assinatura)}</span>
                            <span class="valor">{brl(c.valor_global)}</span>
                          </span>
                          {/* selos neutros: nada de cor de alerta ao lado do nome de uma empresa (D46, D50) */}
                          <span class="chips">
                            {c.emergencial && <span class="chip">emergencial</span>}
                            {c.contratacao_direta && <span class="chip">sem licitação</span>}
                            {c.contratacao_direta === null && <span class="chip">licitação não informada</span>}
                            {c.valor_global !== c.valor_inicial && <span class="chip">inicial {brl(c.valor_inicial)}</span>}
                          </span>
                          <span class="apagado pequeno">{c.unidade || c.orgao_nome}</span>
                          {pncp && <a class="pequeno" href={pncp} target="_blank" rel="noopener">Contrato no PNCP ↗</a>}
                        </div>
                      </li>
                    )
                  })}
                </ul>
              )}
              {f.contratos > 0
                ? <p class="apagado pequeno">Primeiro contrato em {data(f.primeiro_contrato)}, último em {data(f.ultimo_contrato) ?? VAZIO}. Sem licitação: {pct(f.pct_direto)} do valor.</p>
                : <p class="vazio">Sem contrato no PNCP.</p>}
            </Cartao>
            <Fontes fontes={f.fontes} />
            <Rodape />
          </main>
        </>
        )
      }}
    </Carregado>
  )
}

/** Valor da lista com o que ele é, embaixo: "R$ 2,69 mi / indicados" */
function ValorRotulado({ valor, rotulo }: { valor: number; rotulo: string }) {
  return (
    <span class="valor-rotulado">
      <span class="valor">{brlCurto(valor)}</span>
      <span class="rotulo-valor">{rotulo}</span>
    </span>
  )
}
