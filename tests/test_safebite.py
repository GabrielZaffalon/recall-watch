import json

import httpx
import respx

from recall_watch.clients.safebite import SafeBiteClient
from recall_watch.models import Recall

URL = "https://safebite.test/api"


def recall():
    return Recall(
        numero="F-1", empresa="Empresa", produto="Produto", motivo="undeclared milk",
        classificacao="Class II", severidade="moderado", alergenos=["Leite"],
        contaminantes=[], status="Ongoing", data_relatorio="2026-11-11",
        data_inicio=None, data_encerramento=None, distribuicao="CA",
    )


def test_nao_configurado_sem_url():
    assert SafeBiteClient("", "").configurado is False
    assert SafeBiteClient(URL, "t").configurado is True


@respx.mock
def test_envia_payload_com_bearer():
    rota = respx.post(f"{URL}/recalls").mock(return_value=httpx.Response(201))
    SafeBiteClient(URL, "segredo").enviar_recall(recall())
    requisicao = rota.calls[0].request
    assert requisicao.headers["Authorization"] == "Bearer segredo"
    corpo = json.loads(requisicao.content)
    assert corpo["recallNumber"] == "F-1"
    assert corpo["allergens"] == ["Leite"]
    assert corpo["source"] == "openFDA"
