import type { Meta, StoryObj } from '@storybook/preact-vite'
import type { ExecucaoDiagnostico } from '../tipos'
import { CartaoExecucao, ListaArquivos, ListaEventos } from './diagnostico'

const meta: Meta = { title: 'Diagnóstico das execuções' }
export default meta

const RUN = 'https://github.com/vinidotruan/financas-macaubal/actions/runs/0000000000'

const OK: ExecucaoDiagnostico = {
  id: '2026-11-19T061003-coleta', etapa: 'coleta', inicio: '2026-11-19T06:10:03-03:00', fim: '2026-11-19T06:58:12-03:00',
  situacao: 'ok', commit: '98b1de3', url_actions: RUN, contagem: { erro: 0, aviso: 0 }, eventos: [],
  arquivos: [
    { nome: 'eventos.jsonl', tipo: 'eventos', bytes: 0 },
    { nome: 'coleta.log', tipo: 'log', bytes: 39_300 },
  ],
}

const COM_PROBLEMAS: ExecucaoDiagnostico = {
  id: '2026-11-20T061003-coleta', etapa: 'coleta', inicio: '2026-11-20T06:10:03-03:00', fim: '2026-11-20T08:02:41-03:00',
  situacao: 'com_problemas', commit: '98b1de3', url_actions: RUN, contagem: { erro: 0, aviso: 1 },
  eventos: [{
    quando: '2026-11-20T06:42:10-03:00', etapa: 'coleta', passo: null, fonte: 'pncp', tipo: 'aviso', codigo: 'pncp.compra_falhou',
    mensagem: '3 compras do PNCP não vieram nem na segunda tentativa; os contratos delas ficam fora da conta de licitação',
    quantidade: 3, arquivo: 'pncp-compras-falharam.csv',
  }],
  arquivos: [
    { nome: 'eventos.jsonl', tipo: 'eventos', bytes: 412 },
    { nome: 'coleta.log', tipo: 'log', bytes: 40_211 },
    { nome: 'pncp-compras-falharam.csv', tipo: 'dump', bytes: 233, descricao: 'chaves das compras que falharam' },
  ],
}

const FALHOU: ExecucaoDiagnostico = {
  id: '2026-11-20T093000-processar', etapa: 'processar', inicio: '2026-11-20T09:30:00-03:00', fim: '2026-11-20T09:41:20-03:00',
  situacao: 'falhou', commit: 'c0ffee1', url_actions: RUN, contagem: { erro: 1, aviso: 0 },
  eventos: [{
    quando: '2026-11-20T09:40:55-03:00', etapa: 'processar', passo: 'testes de dados', fonte: null, tipo: 'erro',
    codigo: 'processar.teste_de_dados',
    mensagem: 'O teste de dados "contrato_sem_fornecedor_valido_com_um_nome_de_regra_bem_longo_para_testar_a_quebra_de_linha" falhou e o banco novo não foi publicado',
    quantidade: 12, arquivo: null,
  }],
  arquivos: [
    { nome: 'eventos.jsonl', tipo: 'eventos', bytes: 1_187 },
    { nome: 'processar.log', tipo: 'log', bytes: 1_234_567 },
  ],
}

const LOCAL: ExecucaoDiagnostico = {
  ...FALHOU, id: '2026-11-18T154500-processar', inicio: '2026-11-18T15:45:00-03:00', commit: null, url_actions: null,
}

export const Ok: StoryObj = { name: 'Execução ok', render: () => <CartaoExecucao execucao={OK} /> }
export const ComProblemas: StoryObj = { name: 'Execução com problemas', render: () => <CartaoExecucao execucao={COM_PROBLEMAS} /> }
export const Falhou: StoryObj = { name: 'Execução que falhou', render: () => <CartaoExecucao execucao={FALHOU} /> }
export const FalhouLocal: StoryObj = { name: 'Falha numa execução local', render: () => <CartaoExecucao execucao={LOCAL} /> }

export const Vazio: StoryObj = {
  name: 'Lista vazia',
  render: () => <p class="vazio">Nenhuma execução registrada ainda.</p>,
}

export const Eventos: StoryObj = { name: 'Lista de eventos', render: () => <ListaEventos eventos={FALHOU.eventos} /> }
export const Arquivos: StoryObj = {
  name: 'Lista de arquivos',
  render: () => <ListaArquivos execucao={COM_PROBLEMAS.id} arquivos={COM_PROBLEMAS.arquivos} />,
}
