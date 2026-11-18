"""Linha de comando do Recall Watch.

Comandos:
  python -m recall_watch run [--lookback N] [--force] [--dry-run]   execução imediata
  python -m recall_watch schedule [--executar-ao-iniciar]          agendador diário
  python -m recall_watch history [--limite N]                      últimas execuções
"""

import argparse
import logging
import sys
import time

import schedule

from recall_watch.config import ConfigError, Settings, load_settings
from recall_watch.pipeline import run_once
from recall_watch.storage import Storage

log = logging.getLogger("recall_watch")


def configurar_logging(nivel: str) -> None:
    logging.basicConfig(
        level=getattr(logging, nivel, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # O httpx loga cada URL em nível INFO, e a URL do openFDA leva a api_key.
    # Subimos o nível dele para não vazar a chave nos logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def comando_run(settings: Settings, args) -> int:
    ok = run_once(settings, lookback=args.lookback, force=args.force, dry_run=args.dry_run)
    return 0 if ok else 1  # código de saída != 0 permite detectar falha (cron, CI)


def comando_schedule(settings: Settings, args) -> int:
    def tarefa():
        # Proteção extra: um erro inesperado não pode matar o agendador
        try:
            run_once(settings)
        except Exception:
            log.exception("Erro inesperado na execução agendada")

    schedule.every().day.at(settings.run_at).do(tarefa)
    log.info("Agendador iniciado: execução diária às %s (horário local). Ctrl+C para sair.",
             settings.run_at)
    if args.executar_ao_iniciar:
        tarefa()

    try:
        while True:
            schedule.run_pending()
            time.sleep(30)  # verifica a cada 30s se chegou a hora
    except KeyboardInterrupt:
        log.info("Agendador encerrado")
    return 0


def comando_history(settings: Settings, args) -> int:
    storage = Storage(settings.db_path)
    execucoes = storage.ultimas_execucoes(args.limite)
    print(f"Recalls no banco: {storage.contar_recalls()}")
    print(f"{'ID':>4}  {'INÍCIO (UTC)':<25} {'OK':<3} {'FORCE':<5} "
          f"{'COLET.':>6} {'RELEV.':>6} {'NOVOS':>5} {'MUD.':>4}  ERROS")
    for e in execucoes:
        erro = (e["erros"] or "").replace("\n", " | ")[:60]
        print(f"{e['id']:>4}  {e['inicio']:<25} {'sim' if e['sucesso'] else 'NÃO':<3} "
              f"{'sim' if e['forcada'] else '':<5} {e['total_coletado'] or 0:>6} "
              f"{e['relevantes'] or 0:>6} {e['novos'] or 0:>5} {e['mudancas'] or 0:>4}  {erro}")
    storage.fechar()
    return 0


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="recall_watch",
                                     description="Monitora recalls de alimentos da FDA.")
    sub = parser.add_subparsers(dest="comando", required=True)

    run = sub.add_parser("run", help="executa agora (disparo manual / demo)")
    run.add_argument("--lookback", type=int, help="dias para trás (padrão: LOOKBACK_DAYS)")
    run.add_argument("--force", action="store_true",
                     help="ignora a deduplicação e alerta tudo da janela (demo)")
    run.add_argument("--dry-run", action="store_true",
                     help="só mostra a mensagem no terminal; não envia nem grava")
    run.set_defaults(funcao=comando_run)

    agenda = sub.add_parser("schedule", help="roda todo dia no horário RUN_AT")
    agenda.add_argument("--executar-ao-iniciar", action="store_true",
                        help="também executa uma vez assim que inicia")
    agenda.set_defaults(funcao=comando_schedule)

    hist = sub.add_parser("history", help="mostra as últimas execuções gravadas")
    hist.add_argument("--limite", type=int, default=10)
    hist.set_defaults(funcao=comando_history)
    return parser


def main(argv: list[str] | None = None) -> int:
    # No Windows o terminal pode não ser UTF-8; sem isso os emojis quebram o print
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    args = criar_parser().parse_args(argv)
    try:
        settings = load_settings()
    except ConfigError as erro:
        print(f"Erro de configuração: {erro}", file=sys.stderr)
        return 2
    configurar_logging(settings.log_level)
    return args.funcao(settings, args)
