"""Cliente da API REST do Discord (bot).

Endpoint: POST https://discord.com/api/v10/channels/{channel_id}/messages
Autenticação: header "Authorization: Bot <token>".
Limite: 2000 caracteres no campo "content" (o formatter já respeita isso).
"""

import logging

import httpx

from recall_watch.http_utils import request_with_retry

log = logging.getLogger(__name__)

API_BASE = "https://discord.com/api/v10"
LIMITE_MENSAGEM = 2000
# A documentação do Discord pede um User-Agent no formato "DiscordBot (url, versão)"
USER_AGENT = "DiscordBot (https://github.com, 1.0) RecallWatch"


class DiscordError(Exception):
    """Configuração do Discord ausente ou mensagem inválida."""


class DiscordClient:
    def __init__(self, token: str, channel_id: str, timeout: float = 15.0):
        if not token or not channel_id:
            raise DiscordError("DISCORD_BOT_TOKEN e DISCORD_CHANNEL_ID precisam estar no .env")
        self.channel_id = channel_id
        self.http = httpx.Client(
            timeout=timeout,
            # O token vai no header, nunca na URL (URLs aparecem em logs)
            headers={"Authorization": f"Bot {token}", "User-Agent": USER_AGENT},
        )

    def enviar(self, texto: str) -> None:
        """Envia uma mensagem de texto ao canal. Levanta HttpError se falhar."""
        if len(texto) > LIMITE_MENSAGEM:
            raise DiscordError(f"Mensagem com {len(texto)} caracteres (limite {LIMITE_MENSAGEM})")

        payload = {
            "content": texto,
            # Segurança: o texto vem de dados externos (FDA). Isso impede que um
            # "@everyone" dentro de um motivo de recall notifique o servidor inteiro.
            "allowed_mentions": {"parse": []},
        }
        url = f"{API_BASE}/channels/{self.channel_id}/messages"
        request_with_retry(self.http, "POST", url, json=payload)
        log.info("Discord: mensagem enviada (%d caracteres)", len(texto))
