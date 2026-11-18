"""Cliente da API do SafeBite (integração OPCIONAL).

Se SAFEBITE_API_URL não estiver no .env, a integração é pulada sem erro.
O contrato esperado do endpoint está em docs/safebite-contract.md.
"""

import logging

import httpx

from recall_watch.http_utils import request_with_retry
from recall_watch.models import Recall

log = logging.getLogger(__name__)


class SafeBiteClient:
    def __init__(self, url: str, token: str, timeout: float = 15.0):
        self.url = url
        self.token = token
        self.http = httpx.Client(timeout=timeout)

    @property
    def configurado(self) -> bool:
        return bool(self.url)

    def enviar_recall(self, recall: Recall) -> None:
        """POST {url}/recalls. Idempotente no servidor: reenviar o mesmo recall_number
        atualiza o registro em vez de duplicar. Levanta HttpError se falhar."""
        headers = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request_with_retry(self.http, "POST", f"{self.url}/recalls",
                           json=montar_payload(recall), headers=headers)
        log.debug("SafeBite: recall %s enviado", recall.numero)


def montar_payload(r: Recall) -> dict:
    """Formato combinado em docs/safebite-contract.md (camelCase, padrão do Node)."""
    return {
        "recallNumber": r.numero,
        "source": "openFDA",
        "firm": r.empresa,
        "product": r.produto,
        "reason": r.motivo,
        "classification": r.classificacao,
        "severity": r.severidade,
        "allergens": r.alergenos,
        "contaminants": r.contaminantes,
        "status": r.status,
        "reportDate": r.data_relatorio,
        "initiationDate": r.data_inicio,
        "terminationDate": r.data_encerramento,
        "distribution": r.distribuicao,
        "state": r.estado,
    }
