"""Monta o texto das mensagens do Discord (markdown do Discord).

Separado do cliente para poder testar o texto sem rede, e para que o
--dry-run mostre exatamente a mensagem que seria enviada.
"""

import re

from recall_watch.clients.discord import LIMITE_MENSAGEM
from recall_watch.models import Recall, ResumoExecucao

EMOJI_SEVERIDADE = {"crítico": "🔴", "moderado": "🟠", "baixo": "🟡"}
MAX_MUDANCAS = 5
# Margem abaixo dos 2000: emojis podem contar como 2 caracteres para o Discord
LIMITE_SEGURO = LIMITE_MENSAGEM - 100


def escapar(texto: str) -> str:
    """Escapa os caracteres de formatação do Discord e junta tudo numa linha.

    Sem isso, um motivo como "contains *nuts*" viraria itálico, e um "|" abriria
    um spoiler. Quebras de linha viram espaço para não bagunçar o layout.
    """
    texto = " ".join(texto.split())  # remove \n, \t e espaços repetidos
    return re.sub(r"([\\*_~`|>\[\]])", r"\\\1", texto)


def cortar(texto: str, limite: int) -> str:
    """Corta textos longos com reticências (a FDA às vezes manda parágrafos)."""
    return texto if len(texto) <= limite else texto[: limite - 1].rstrip() + "…"


def _emoji(severidade: str) -> str:
    return EMOJI_SEVERIDADE.get(severidade, "⚪")


def _formatar_recall(r: Recall) -> str:
    detectados = ", ".join(r.alergenos + r.contaminantes)
    local = f" ({r.estado})" if r.estado else ""
    return (
        f"{_emoji(r.severidade)} **{r.severidade.upper()}** · `{r.numero}` · "
        f"{escapar(cortar(r.empresa, 60))}{local}\n"
        f"> **Produto:** {escapar(cortar(r.produto, 140))}\n"
        f"> **Motivo:** {escapar(cortar(r.motivo, 160))}\n"
        f"> **Detectado:** {detectados} · **Status:** {escapar(r.status)} · **Classe:** {escapar(r.classificacao)}"
    )


def _cabecalho(resumo: ResumoExecucao, janela: str) -> list[str]:
    linhas = [
        f"🚨 **Recall Watch** · {len(resumo.novos)} novo(s), "
        f"{len(resumo.mudancas)} mudança(s) de status",
        f"Janela: {janela} · Coletados: {resumo.total_coletado} · "
        f"Relevantes: {resumo.relevantes}",
    ]
    if resumo.por_severidade:
        partes = [f"{_emoji(s)} {s} {n}" for s, n in resumo.por_severidade.items()]
        linhas.append("Severidade: " + " · ".join(partes))
    if resumo.por_alergeno:
        partes = [f"{rotulo} {n}" for rotulo, n in resumo.por_alergeno.items()]
        linhas.append("Alérgenos/contaminantes: " + " · ".join(partes))
    return linhas


def _montar(resumo: ResumoExecucao, janela: str, qtd_itens: int) -> str:
    linhas = _cabecalho(resumo, janela)

    for r in resumo.novos[:qtd_itens]:
        linhas.append("")
        linhas.append(_formatar_recall(r))
    restantes = len(resumo.novos) - qtd_itens
    if restantes > 0:
        linhas.append(f"\n_… e mais {restantes} recall(s) novo(s)._")

    if resumo.mudancas:
        linhas.append("\n🔄 **Mudanças de status**")
        for m in resumo.mudancas[:MAX_MUDANCAS]:
            linhas.append(
                f"• `{m.recall.numero}` · {escapar(cortar(m.recall.empresa, 50))}: "
                f"{m.status_anterior} → **{m.recall.status}**"
            )
        if len(resumo.mudancas) > MAX_MUDANCAS:
            linhas.append(f"_… e mais {len(resumo.mudancas) - MAX_MUDANCAS}._")

    return "\n".join(linhas)


def formatar_resumo(resumo: ResumoExecucao, janela: str, max_itens: int) -> str:
    """Mensagem principal. Garante o limite de tamanho do Discord:
    se não couber, mostra um recall a menos e tenta de novo ("e mais N…")."""
    qtd = min(max_itens, len(resumo.novos))
    while True:
        texto = _montar(resumo, janela, qtd)
        if len(texto) <= LIMITE_SEGURO:
            return texto
        if qtd == 0:
            # Só o cabeçalho já passou do limite (improvável): corta no limite
            return cortar(texto, LIMITE_SEGURO)
        qtd -= 1


def formatar_sem_novidades(resumo: ResumoExecucao, janela: str) -> str:
    return (
        f"✅ **Recall Watch** · nenhum recall novo.\n"
        f"Janela: {janela} · Coletados: {resumo.total_coletado} · "
        f"Relevantes (já alertados): {resumo.relevantes}"
    )


def formatar_erro(erros: list[str]) -> str:
    corpo = "\n".join(f"• {escapar(cortar(e, 300))}" for e in erros)
    return cortar(f"❌ **Recall Watch: falha na execução**\n{corpo}", LIMITE_SEGURO)
