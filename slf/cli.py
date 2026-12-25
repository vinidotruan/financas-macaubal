"""Linha de comando: slf coletar | atualizar | diario | servir | status"""
from __future__ import annotations

import argparse
import dataclasses
import json
import socket
import sys
import traceback

COLETORES = ("transferegov", "siconfi", "pncp", "camara", "congresso", "tce")
EXIT_FONTE_FORA = 75  # "tente de novo depois": as fontes estão fora do ar, não é erro do código


@dataclasses.dataclass(frozen=True)
class FalhaColeta:
    fonte: str
    fora_do_ar: bool
    erro: str


def _gravar_status(fontes, coletadas, ignoradas, falhas) -> None:
    """Registra em data/coleta-status.json o que a última coleta conseguiu e por que falhou."""
    try:
        from .config import DATA, agora
        from .sensivel import sem_documento

        if falhas and any(not f.fora_do_ar for f in falhas):
            situacao = "erro"
        elif falhas and not coletadas:
            situacao = "pulada"
        elif falhas:
            situacao = "com_fontes_fora"
        else:
            situacao = "ok"
        status = {
            "quando": agora().isoformat(timespec="seconds"),
            "fontes": list(fontes),
            "coletadas": list(coletadas),
            "ignoradas": list(ignoradas),
            "falhas": [{"fonte": f.fonte, "fora_do_ar": f.fora_do_ar, "erro": sem_documento(f.erro)}
                       for f in falhas],
            "situacao": situacao,
        }
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / "coleta-status.json").write_text(
            json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as erro:  # noqa: BLE001 (o registro de situação nunca para a coleta)
        print(f"  aviso: não gravei data/coleta-status.json ({erro})")


def _coletar(fontes) -> list[FalhaColeta]:
    import httpx

    from . import diagnostico
    from .coletores import camara, congresso, pncp, siconfi, tce, transferegov
    from .http import fonte_fora_do_ar

    mods = {"transferegov": transferegov, "siconfi": siconfi, "pncp": pncp, "camara": camara,
            "congresso": congresso, "tce": tce}
    falhas: list[FalhaColeta] = []
    coletadas: list[str] = []
    ignoradas: list[str] = []
    with diagnostico.execucao("coleta") as ex:
        for nome in fontes:
            print(f"Coletando {nome}…")
            try:
                resultado = mods[nome].coletar()
                (coletadas if resultado is not None else ignoradas).append(nome)
            except Exception as e:  # uma fonte falhar não para as outras
                externa = fonte_fora_do_ar(e)
                falhas.append(FalhaColeta(nome, externa, f"{type(e).__name__}: {e}"[:300]))
                print(f"  {nome} falhou: {e}")
                traceback.print_exc(limit=2)
                try:
                    arquivo = None
                    if isinstance(e, httpx.HTTPStatusError):
                        arquivo = ex.resposta(f"{nome}-resposta", e.response.content,
                                              e.response.headers.get("content-type"),
                                              descricao=f"Corpo da resposta que fez {nome} falhar")
                    mensagem = f"{type(e).__name__}: {e}"[:300] + "; vale a coleta anterior"
                    diagnostico.registrar("erro", "coleta.fonte_falhou", mensagem, fonte=nome, arquivo=arquivo)
                except Exception as erro:  # noqa: BLE001 (o diagnóstico nunca para as outras fontes)
                    print(f"  aviso: não registrei a falha de {nome} no diagnóstico ({erro})")
    _gravar_status(fontes, coletadas, ignoradas, falhas)
    return falhas


def coletar(fontes) -> list[str]:
    return [f.fonte for f in _coletar(fontes)]


def fontes_faltando() -> list[str]:
    from .processar import FONTES
    from .raw import ultima_coleta_boa

    return sorted(fonte for fonte in FONTES if ultima_coleta_boa(fonte) is None)


def fontes_fora_do_ar_registradas() -> set[str]:
    from .config import DATA

    try:
        status = json.loads((DATA / "coleta-status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {f.get("fonte") for f in status.get("falhas") or []
            if isinstance(f, dict) and f.get("fora_do_ar")}


def _ip_local() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "IP-do-Mac"


def main(argv=None):
    p = argparse.ArgumentParser(prog="slf", description="Finanças municipais: coleta, sinais e painel")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("coletar", help="baixa os dados das fontes")
    c.add_argument("fontes", nargs="*", help=", ".join(COLETORES) + " (padrão: todas)")
    sub.add_parser("verificar-fontes", help="confere se toda fonte tem coleta; 75 se só falta por fonte fora do ar")
    a = sub.add_parser("atualizar", help="monta o banco e roda as regras de sinal")
    a.add_argument("--forcar", action="store_true", help="troca o banco mesmo com teste falhando")
    a.add_argument("--proveniencia", metavar="CAMINHO",
                   help="refaz uma publicação: usa as coletas do proveniencia.json dela, conferindo o sha256 (D43)")
    a.add_argument("--exigir-fontes", action="store_true",
                   help="sai com erro se alguma fonte estiver sem nenhuma coleta (depois de trocar o banco)")
    sub.add_parser("diario", help="coletar tudo e atualizar (o que o agendamento roda)")
    s = sub.add_parser("servir", help="sobe a API e a tela pro celular")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--porta", type=int, default=8765)
    sub.add_parser("status", help="mostra a última coleta de cada fonte e os sinais")
    e = sub.add_parser("exportar", help="grava um JSON por rota da API, para o site estático")
    e.add_argument("--modo", choices=("publico", "privado"), default="publico",
                   help="publico (padrão): o que pode ir para a internet")
    e.add_argument("--saida", default="site/data", help="pasta de saída (padrão: site/data)")
    po = sub.add_parser("podar", help="apaga coletas antigas de data/raw, mantendo as N últimas boas de cada fonte")
    po.add_argument("--manter", type=int, default=3)
    pc = sub.add_parser("pacote", help="tabelas tratadas em Parquet, modo público, para dados abertos (D43)")
    pc.add_argument("--saida", default="pacote-aberto", help="pasta de saída (padrão: pacote-aberto)")
    cf = sub.add_parser("conferir", help="procura dado sensível nos JSON exportados, antes de publicar (D40)")
    cf.add_argument("--pasta", default="site/data", help="pasta exportada (padrão: site/data)")
    cf.add_argument("--liberados", default="config/sensivel-liberados.yaml",
                    help="falsos positivos aprovados, pela chave (padrão: config/sensivel-liberados.yaml)")
    r = sub.add_parser("revisao-publica", help="gera config/revisao-publica.json (sem notas) para publicar")
    r.add_argument("--saida", default="config/revisao-publica.json")
    d = sub.add_parser("diagnostico", help="registro de diagnóstico das etapas")
    ds = d.add_subparsers(dest="sub", required=True)
    dr = ds.add_parser("registrar", help="abre, registra um evento e fecha uma execução")
    dr.add_argument("--etapa", required=True, choices=("coleta", "processar", "conferir", "publicar"))
    dr.add_argument("--tipo", required=True, choices=("erro", "aviso"))
    dr.add_argument("--codigo", required=True)
    dr.add_argument("--mensagem", required=True)
    dr.add_argument("--fonte")
    dp = ds.add_parser("publicar", help="grava o índice e os arquivos que passam na conferência")
    dp.add_argument("--saida", required=True)
    dp.add_argument("--liberados", default="config/sensivel-liberados.yaml")
    dp.add_argument("--dias", type=int, default=30)
    dd = ds.add_parser("podar", help="apaga as execuções de mais de 30 dias")
    dd.add_argument("--dias", type=int, default=30)
    df = ds.add_parser("fechar-abertas", help="fecha como falhou as execuções que ficaram abertas")
    df.add_argument("--motivo", required=True)
    args = p.parse_args(argv)

    if args.cmd == "coletar":
        invalidas = set(args.fontes) - set(COLETORES)
        if invalidas:
            p.error(f"fonte desconhecida: {', '.join(invalidas)}")
        falhas = _coletar(args.fontes or COLETORES)
        if any(not f.fora_do_ar for f in falhas):
            sys.exit(1)
        sys.exit(EXIT_FONTE_FORA if falhas else 0)
    if args.cmd == "verificar-fontes":
        faltam = fontes_faltando()
        if not faltam:
            print("Todas as fontes têm coleta.")
            return
        fora = fontes_fora_do_ar_registradas()
        if set(faltam) <= fora:
            print("Fontes sem coleta porque estão fora do ar na última coleta: " + ", ".join(faltam))
            sys.exit(EXIT_FONTE_FORA)
        print("Fontes sem coleta: " + ", ".join(faltam))
        sys.exit(1)
    if args.cmd == "atualizar":
        from pathlib import Path

        from .processar import atualizar
        atualizar(forcar=args.forcar, proveniencia=Path(args.proveniencia) if args.proveniencia else None,
                  exigir_fontes=args.exigir_fontes)
    if args.cmd == "diario":
        falhas = coletar(COLETORES)
        from .processar import atualizar
        atualizar()
        if falhas:
            print("Fontes com falha (usadas da coleta anterior):", ", ".join(falhas))
    if args.cmd == "servir":
        import uvicorn
        print(f"No Mac: http://localhost:{args.porta}")
        print(f"No celular, na mesma rede: http://{_ip_local()}:{args.porta}")
        uvicorn.run("slf.api:app", host=args.host, port=args.porta)
    if args.cmd == "exportar":
        from pathlib import Path

        from .exportar import exportar
        contagem = exportar(Path(args.saida), args.modo)
        print(f"Exportado em {args.saida} (modo {args.modo}): "
              + ", ".join(f"{k} {v}" for k, v in sorted(contagem.items())))
    if args.cmd == "podar":
        from .raw import podar
        removidas = podar(args.manter)
        print(f"{len(removidas)} coletas antigas apagadas de data/raw "
              f"(mantidas as {args.manter} últimas boas por fonte)")
    if args.cmd == "pacote":
        from pathlib import Path

        from .pacote import montar_pacote
        linhas = montar_pacote(Path(args.saida))
        print(f"Pacote em {args.saida}: {len(linhas)} tabelas, {sum(linhas.values())} linhas")
    if args.cmd == "conferir":
        from pathlib import Path

        from . import diagnostico
        from .sensivel import conferir, ler_liberados
        with diagnostico.execucao("conferir"):
            achados = conferir(Path(args.pasta), ler_liberados(Path(args.liberados)))
            for a in achados:
                print(f"{a.regra}: {a.arquivo} {a.caminho} (chave {a.chave}) …{a.trecho}…")
                diagnostico.registrar("erro", "conferir.dado_sensivel",
                                      f"{a.regra} em {a.arquivo} {a.caminho}: …{a.trecho}…")
            print(f"{len(achados)} trechos parecem dado sensível em {args.pasta}." if achados
                  else f"Nada parece dado sensível em {args.pasta}.")
            sys.exit(1 if achados else 0)
    if args.cmd == "revisao-publica":
        from pathlib import Path

        from .config import DATA
        from .exportar import revisao_publica
        n = revisao_publica(DATA / "revisao.json", Path(args.saida))
        print(f"{args.saida}: {n} sinais confirmados ou encaminhados (sem notas)")
    if args.cmd == "diagnostico":
        from . import diagnostico
        if args.sub == "registrar":
            ex = diagnostico.Execucao(args.etapa)
            ex.registrar(args.tipo, args.codigo, args.mensagem, fonte=args.fonte)
            ex.fechar(parou=args.tipo == "erro")
        elif args.sub == "publicar":
            from pathlib import Path

            from .sensivel import ler_liberados
            indice = diagnostico.publicar(Path(args.saida), ler_liberados(Path(args.liberados)), args.dias)
            print(f"Diagnóstico publicado em {args.saida}: {len(indice['execucoes'])} execuções")
        elif args.sub == "podar":
            removidas = diagnostico.podar(args.dias)
            print(f"{len(removidas)} execuções de diagnóstico apagadas (mais de {args.dias} dias)")
        else:
            ids = diagnostico.fechar_abertas(args.motivo)
            print(f"{len(ids)} execuções abertas fechadas" + (": " + ", ".join(ids) if ids else ""))
    if args.cmd == "status":
        import duckdb

        from .config import DB
        if not DB.exists():
            print("Banco ainda não existe. Rode: slf diario")
            return
        con = duckdb.connect(str(DB), read_only=True)
        for f in con.execute("select fonte, coletado_em, linhas from core.fonte order by 1").fetchall():
            print(f"{f[0]:<14} última coleta boa: {f[1] or 'nunca'}  ({f[2]} linhas)")
        print()
        for r in con.execute("""select r.id, r.nome, count(*) filter (where o.ativo),
                                       count(*) filter (where o.ativo and o.status = 'novo')
                                from sinais.regra r left join sinais.ocorrencia o on o.regra_id = r.id
                                group by 1, 2 order by 1""").fetchall():
            print(f"{r[0]}  {r[1]:<40} {r[2]:>4} ativos  {r[3]:>4} novos")
        for e in con.execute("select * from sinais.erro").fetchall():
            print(f"Regra {e[0]} falhou: {e[1]}")


if __name__ == "__main__":
    main()
