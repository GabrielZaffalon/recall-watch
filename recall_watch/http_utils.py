"""Chamada HTTP com retry e backoff exponencial, usada por todos os clientes.

Regra de retry:
- 5xx (servidor caiu/instável) e 429 (rate limit): tenta de novo.
- Erro de conexão ou timeout: tenta de novo.
- Outros 4xx (ex.: 400, 401, 403): NÃO tenta de novo, porque repetir o mesmo
  pedido errado vai dar o mesmo erro. Falha na hora.
"""

import logging
import time

import httpx

log = logging.getLogger(__name__)

# Códigos que valem a pena repetir
STATUS_RETENTAVEIS = {429, 500, 502, 503, 504}
MAX_TENTATIVAS = 3
ESPERA_BASE = 1.0      # segundos: espera 1s, 2s, 4s... (dobra a cada tentativa)
ESPERA_MAXIMA = 60.0   # nunca espera mais que isso, mesmo se o servidor pedir


class HttpError(Exception):
    """Falha definitiva numa chamada HTTP (depois dos retries, se houver)."""

    def __init__(self, mensagem: str, status_code: int | None = None):
        super().__init__(mensagem)
        self.status_code = status_code


def _tempo_de_espera(tentativa: int, resposta: httpx.Response | None) -> float:
    """Backoff exponencial; se o servidor mandar Retry-After (comum no 429), respeita."""
    if resposta is not None and "Retry-After" in resposta.headers:
        try:
            return min(float(resposta.headers["Retry-After"]), ESPERA_MAXIMA)
        except ValueError:
            pass  # cabeçalho em formato de data: ignora e usa o backoff normal
    return min(ESPERA_BASE * (2 ** (tentativa - 1)), ESPERA_MAXIMA)


def request_with_retry(
    client: httpx.Client,
    metodo: str,
    url: str,
    aceitar: tuple = (),
    **kwargs,
) -> httpx.Response:
    """Faz a requisição e devolve a resposta.

    Devolve a resposta se o status for < 400 ou estiver em `aceitar`
    (ex.: o openFDA usa 404 para "nenhum resultado", então ele passa aceitar=(404,)).
    Em qualquer outro caso levanta HttpError.
    O timeout vem do httpx.Client, que cada cliente cria com timeout explícito.
    """
    for tentativa in range(1, MAX_TENTATIVAS + 1):
        resposta = None
        try:
            resposta = client.request(metodo, url, **kwargs)
        except (httpx.TimeoutException, httpx.TransportError) as erro:
            # TransportError cobre conexão recusada, DNS, conexão caída etc.
            motivo = f"{type(erro).__name__}: {erro}"
        else:
            if resposta.status_code < 400 or resposta.status_code in aceitar:
                return resposta
            if resposta.status_code not in STATUS_RETENTAVEIS:
                # 4xx "de verdade": erro nosso, repetir não adianta
                raise HttpError(
                    f"{metodo} {_url_sem_query(url)} -> HTTP {resposta.status_code}: "
                    f"{resposta.text[:300]}",
                    resposta.status_code,
                )
            motivo = f"HTTP {resposta.status_code}"

        if tentativa == MAX_TENTATIVAS:
            raise HttpError(
                f"{metodo} {_url_sem_query(url)} falhou após {MAX_TENTATIVAS} tentativas ({motivo})",
                resposta.status_code if resposta is not None else None,
            )

        espera = _tempo_de_espera(tentativa, resposta)
        log.warning(
            "%s %s falhou (%s). Tentativa %d/%d; nova tentativa em %.1fs",
            metodo, _url_sem_query(url), motivo, tentativa, MAX_TENTATIVAS, espera,
        )
        time.sleep(espera)

    raise AssertionError("inalcançável")  # o laço sempre retorna ou levanta


def _url_sem_query(url: str) -> str:
    """Remove a query string antes de logar: ela pode conter a api_key."""
    return url.split("?", 1)[0]
