"""Cliente da API openFDA (recalls de alimentos / Food Enforcement Reports).

DocumentaÃ§Ã£o: https://open.fda.gov/apis/food/enforcement/
Comportamentos verificados chamando a API real:
- Datas sÃ£o texto no formato AAAAMMDD (ex.: "20261111").
- Busca por intervalo: search=report_date:[20261101 TO 20261118].
- Sem resultados: HTTP 404 com {"error": {"code": "NOT_FOUND"}} -> tratamos como lista vazia.
- limit mÃ¡ximo 1000; skip mÃ¡ximo 25000 (acima disso a API devolve 400).
- Os dados sÃ£o atualizados 1x por semana.
"""

import logging
from datetime import date

import httpx

from recall_watch.http_utils import HttpError, request_with_retry

log = logging.getLogger(__name__)

URL = "https://api.fda.gov/food/enforcement.json"
TAMANHO_PAGINA = 1000   # mÃ¡ximo permitido pela API
SKIP_MAXIMO = 25000     # limite da API para paginaÃ§Ã£o com skip


class OpenFDAError(Exception):
    """Resposta do openFDA fora do formato esperado."""


class OpenFDAClient:
    def __init__(self, api_key: str = "", timeout: float = 15.0):
        self.api_key = api_key
        self.http = httpx.Client(timeout=timeout)

    def buscar_por_report_date(self, inicio: date, fim: date) -> list[dict]:
        """Recalls publicados (report_date) no intervalo. Ã‰ a coleta principal."""
        return self._buscar("report_date", inicio, fim)

    def buscar_por_termination_date(self, inicio: date, fim: date) -> list[dict]:
        """Recalls ENCERRADOS no intervalo.

        Por que existe: um recall antigo (report_date de 2017, por exemplo) pode
        mudar para "Terminated" hoje sem mudar o report_date. Sem esta consulta,
        nunca verÃ­amos essa mudanÃ§a de status.
        """
        return self._buscar("termination_date", inicio, fim)

    def _buscar(self, campo: str, inicio: date, fim: date) -> list[dict]:
        busca = f"{campo}:[{inicio:%Y%m%d} TO {fim:%Y%m%d}]"
        resultados: list[dict] = []
        skip = 0

        # PaginaÃ§Ã£o: pede de 1000 em 1000 atÃ© ter tudo (meta.results.total)
        while True:
            params = {"search": busca, "limit": TAMANHO_PAGINA, "skip": skip}
            if self.api_key:
                params["api_key"] = self.api_key  # chave opcional, vai na query

            resposta = request_with_retry(self.http, "GET", URL, params=params, aceitar=(404,))

            if resposta.status_code == 404:
                # A API usa 404 para "busca sem resultados". SÃ³ esse caso Ã© lista vazia;
                # qualquer outro 404 Ã© erro de verdade.
                codigo = _codigo_de_erro(resposta)
                if codigo == "NOT_FOUND":
                    log.info("openFDA: nenhum recall para %s", busca)
                    return resultados
                raise HttpError(f"openFDA 404 inesperado: {resposta.text[:300]}", 404)

            dados = _ler_json(resposta)
            pagina = dados.get("results")
            if not isinstance(pagina, list):
                raise OpenFDAError("Resposta do openFDA sem a lista 'results'")
            try:
                total = int(dados["meta"]["results"]["total"])
            except (KeyError, TypeError, ValueError):
                raise OpenFDAError("Resposta do openFDA sem meta.results.total")

            resultados.extend(pagina)
            log.debug("openFDA: pÃ¡gina skip=%d trouxe %d (total %d)", skip, len(pagina), total)

            skip += TAMANHO_PAGINA
            if len(pagina) == 0 or skip >= total:
                break
            if skip > SKIP_MAXIMO:
                # SÃ³ aconteceria com um lookback de muitos anos. Avisamos em vez de quebrar.
                log.warning("openFDA: limite de paginaÃ§Ã£o atingido; %d de %d coletados",
                            len(resultados), total)
                break

        log.info("openFDA: %d recalls para %s", len(resultados), busca)
        return resultados


def _ler_json(resposta: httpx.Response) -> dict:
    try:
        dados = resposta.json()
    except ValueError:
        raise OpenFDAError("openFDA devolveu algo que nÃ£o Ã© JSON")
    if not isinstance(dados, dict):
        raise OpenFDAError("openFDA devolveu JSON em formato inesperado")
    return dados


def _codigo_de_erro(resposta: httpx.Response) -> str:
    try:
        return resposta.json().get("error", {}).get("code", "")
    except (ValueError, AttributeError):
        return ""
