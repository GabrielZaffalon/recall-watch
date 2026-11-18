import httpx
import pytest
import respx

from recall_watch.http_utils import HttpError, request_with_retry

URL = "https://api.exemplo.test/x"


@respx.mock
def test_retry_em_500_e_depois_sucesso():
    rota = respx.get(URL).mock(side_effect=[httpx.Response(500), httpx.Response(200, json={})])
    resposta = request_with_retry(httpx.Client(), "GET", URL)
    assert resposta.status_code == 200
    assert rota.call_count == 2


@respx.mock
def test_retry_em_429():
    rota = respx.get(URL).mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": "0.5"}),
        httpx.Response(200),
    ])
    assert request_with_retry(httpx.Client(), "GET", URL).status_code == 200
    assert rota.call_count == 2


@respx.mock
def test_retry_em_erro_de_conexao():
    rota = respx.get(URL).mock(side_effect=[httpx.ConnectError("caiu"), httpx.Response(200)])
    assert request_with_retry(httpx.Client(), "GET", URL).status_code == 200
    assert rota.call_count == 2


@respx.mock
def test_desiste_depois_de_3_tentativas():
    rota = respx.get(URL).mock(return_value=httpx.Response(503))
    with pytest.raises(HttpError) as erro:
        request_with_retry(httpx.Client(), "GET", URL)
    assert rota.call_count == 3
    assert erro.value.status_code == 503


@respx.mock
def test_nao_repete_em_4xx():
    rota = respx.get(URL).mock(return_value=httpx.Response(401))
    with pytest.raises(HttpError) as erro:
        request_with_retry(httpx.Client(), "GET", URL)
    assert rota.call_count == 1
    assert erro.value.status_code == 401


@respx.mock
def test_status_aceito_nao_levanta():
    respx.get(URL).mock(return_value=httpx.Response(404))
    assert request_with_retry(httpx.Client(), "GET", URL, aceitar=(404,)).status_code == 404


@respx.mock
def test_mensagem_de_erro_nao_vaza_query_string():
    respx.get(URL).mock(return_value=httpx.Response(400))
    with pytest.raises(HttpError) as erro:
        request_with_retry(httpx.Client(), "GET", URL + "?api_key=SEGREDO")
    assert "SEGREDO" not in str(erro.value)
