"""Orquestração de uma execução: coleta -> processa -> salva -> notifica.

Regra de resiliência: cada integração fica no seu próprio try/except.
Uma falha é registrada na lista `erros` e o resto continua. No final, se
houve qualquer erro, um alerta de falha vai para o Discord e a execução é
gravada como "sem sucesso" no banco. Nada falha em silêncio.
"""

import logging
from datetime import date, timedelta

from recall_watch import formatter
from recall_watch.clients.discord import DiscordClient
from recall_watch.clients.openfda import OpenFDAClient
from recall_watch.config import Settings
from recall_watch.models import MudancaStatus, Recall, ResumoExecucao
from recall_watch.processing import Processador, montar_resumo
from recall_watch.storage import Storage, agora

log = logging.getLogger(__name__)


def classificar(publicados: list[Recall], encerrados: list[Recall], storage: Storage,
                force: bool) -> tuple[list[Recall], list[MudancaStatus]]:
    """Separa o que é NOVO (alertar) do que só MUDOU DE STATUS.

    - Novo: nunca visto, ou visto mas ainda não alertado (o envio anterior falhou).
    - Mudança: já alertado antes e o status agora é diferente.
    - --force: trata tudo que foi publicado na janela como novo (modo demo).
    """
    novos: list[Recall] = []
    mudancas: list[MudancaStatus] = []

    for r in publicados:
        anterior = storage.buscar(r.numero)
        if force or anterior is None or anterior["alertado_em"] is None:
            novos.append(r)
        elif anterior["status"] != r.status:
            mudancas.append(MudancaStatus(r, anterior["status"]))

    numeros_publicados = {r.numero for r in publicados}
    for r in encerrados:
        if r.numero in numeros_publicados:
            continue  # já tratado acima
        anterior = storage.buscar(r.numero)
        # Recall antigo que nunca acompanhamos: não é novidade, ignoramos.
        if anterior is not None and anterior["status"] != r.status:
            mudancas.append(MudancaStatus(r, anterior["status"]))

    return novos, mudancas


def run_once(settings: Settings, lookback: int | None = None, force: bool = False,
             dry_run: bool = False, hoje: date | None = None) -> bool:
    """Executa o ciclo completo uma vez. Devolve True se não houve nenhum erro."""
    inicio_execucao = agora()
    erros: list[str] = []

    dias = lookback or settings.lookback_days
    fim = hoje or date.today()
    inicio = fim - timedelta(days=dias)
    janela = f"{inicio.isoformat()} a {fim.isoformat()}"
    log.info("Iniciando execução: janela %s, force=%s, dry_run=%s", janela, force, dry_run)

    storage = Storage(settings.db_path)
    processador = Processador(settings)

    # ---------- 1. Discord: prepara o cliente (sem rede ainda) ----------
    discord = None
    if not dry_run:
        try:
            discord = DiscordClient(settings.discord_bot_token, settings.discord_channel_id,
                                    settings.http_timeout)
        except Exception as erro:
            log.error("Discord não configurado: %s", erro)
            erros.append(f"Discord: {erro}")

    # ---------- 2. Coleta (openFDA) + processamento ----------
    resumo: ResumoExecucao | None = None
    try:
        openfda = OpenFDAClient(settings.openfda_api_key, settings.http_timeout)
        brutos_publicados = openfda.buscar_por_report_date(inicio, fim)

        # A consulta de encerrados é secundária: se falhar, seguimos sem ela.
        try:
            brutos_encerrados = openfda.buscar_por_termination_date(inicio, fim)
        except Exception as erro:
            log.error("openFDA (encerrados) falhou: %s", erro)
            erros.append(f"openFDA (consulta de encerrados): {erro}")
            brutos_encerrados = []

        publicados = processador.processar(brutos_publicados)
        encerrados = processador.processar(brutos_encerrados)
        novos, mudancas = classificar(publicados, encerrados, storage, force)
        novos = processador.ordenar_por_severidade(novos)
        resumo = montar_resumo(len(brutos_publicados), publicados, novos, mudancas)
        log.info("Resumo: coletados=%d relevantes=%d novos=%d mudancas=%d",
                 resumo.total_coletado, resumo.relevantes, len(novos), len(mudancas))
    except Exception as erro:
        # Sem a coleta principal não há o que notificar; vai direto para o alerta de erro
        log.exception("Coleta/processamento falhou")
        erros.append(f"openFDA/processamento: {erro}")

    # ---------- 3. Saídas ----------
    if resumo is not None:
        texto = _montar_mensagem(resumo, janela, settings)

        if dry_run:
            # Modo de teste: mostra a mensagem e NÃO grava nem envia nada
            print(texto or "(nenhuma mensagem seria enviada)")
            storage.fechar()
            return not erros

        # Novos ficam no banco mesmo se o envio falhar (alertado_em = NULL),
        # assim a próxima execução tenta de novo.
        for r in resumo.novos:
            storage.salvar(r)

        enviado = _enviar_discord(discord, texto, erros)
        if enviado:
            # Só confirmamos no banco o que foi de fato avisado
            storage.marcar_alertados([r.numero for r in resumo.novos])
            for m in resumo.mudancas:
                storage.salvar(m.recall)

    # ---------- 4. Alerta de erro + registro da execução ----------
    if erros and discord is not None:
        _enviar_discord(discord, formatter.formatar_erro(erros), [])

    if not dry_run:
        storage.registrar_execucao(inicio_execucao, not erros, force, resumo, erros)
    storage.fechar()

    if erros:
        log.error("Execução terminou com %d erro(s)", len(erros))
    else:
        log.info("Execução concluída com sucesso")
    return not erros


def _montar_mensagem(resumo: ResumoExecucao, janela: str, settings: Settings) -> str | None:
    """Escolhe qual mensagem enviar. None = não enviar nada."""
    if resumo.novos or resumo.mudancas:
        return formatter.formatar_resumo(resumo, janela, settings.max_itens_discord)
    if settings.avisar_sem_novidades:
        return formatter.formatar_sem_novidades(resumo, janela)
    return None


def _enviar_discord(discord: DiscordClient | None, texto: str | None, erros: list[str]) -> bool:
    """Envia sem deixar a exceção subir. Devolve True se enviou (ou não havia o que enviar)."""
    if texto is None:
        return True
    if discord is None:
        return False
    try:
        discord.enviar(texto)
        return True
    except Exception as erro:
        log.error("Falha ao enviar para o Discord: %s", erro)
        erros.append(f"Discord: {erro}")
        return False
