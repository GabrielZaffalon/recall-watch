from datetime import date

import httpx
import pytest
import respx

from recall_watch.clients.openfda import URL, OpenFDAClient, OpenFDAError
from recall_watch.http_utils import HttpError

INICIO, FIM = date(2026, 11, 4), date(2026, 11, 18)


def pagina(registros, total):
    return {"meta": {"results": {"skip": 0, "limit": 1000, "total": total}}, "results": registros}


@respx.mock
def test_busca_monta_query_de_datas():
    rota = respx.get(URL).mock(return_value=httpx.Response(200, json=pagina([{"recall_number": "F-1"}], 1)))
    resultado = OpenFDAClient().buscar_por_report_date(INICIO, FIM)
    assert resultado == [{"recall_number": "F-1"}]
    params = rota.calls[0].request.url.params
    assert params["search"] == "report_date:[20261104 TO 20261118]"
    assert "api_key" not in params


@respx.mock
def test_api_key_vai_na_query():
    rota = respx.get(URL).mock(return_value=httpx.Response(200, json=pagina([], 0)))
    OpenFDAClient(api_key="minha-chave").buscar_por_report_date(INICIO, FIM)
    assert rota.calls[0].request.url.params["api_key"] == "minha-chave"


@respx.mock
def test_404_not_found_vira_lista_vazia():
    corpo = {"error": {"code": "NOT_FOUND", "message": "No matches found!"}}
    respx.get(URL).mock(return_value=httpx.Response(404, json=corpo))
    assert OpenFDAClient().buscar_por_report_date(INICIO, FIM) == []


@respx.mock
def test_outro_404_e_erro():
    respx.get(URL).mock(return_value=httpx.Response(404, text="pagina nao existe"))
    with pytest.raises(HttpError):
        OpenFDAClient().buscar_por_report_date(INICIO, FIM)


@respx.mock
def test_paginacao_com_skip():
    pagina1 = pagina([{"recall_number": f"F-{i}"} for i in range(1000)], 1500)
    pagina2 = pagina([{"recall_number": f"F-{i}"} for i in range(1000, 1500)], 1500)
    rota = respx.get(URL).mock(side_effect=[httpx.Response(200, json=pagina1),
                                            httpx.Response(200, json=pagina2)])
    resultado = OpenFDAClient().buscar_por_report_date(INICIO, FIM)
    assert len(resultado) == 1500
    assert [c.request.url.params["skip"] for c in rota.calls] == ["0", "1000"]


@respx.mock
def test_json_sem_results_e_erro():
    respx.get(URL).mock(return_value=httpx.Response(200, json={"meta": {}}))
    with pytest.raises(OpenFDAError):
        OpenFDAClient().buscar_por_report_date(INICIO, FIM)


@respx.mock
def test_busca_por_termination_date():
    rota = respx.get(URL).mock(return_value=httpx.Response(200, json=pagina([], 0)))
    OpenFDAClient().buscar_por_termination_date(INICIO, FIM)
    assert rota.calls[0].request.url.params["search"].startswith("termination_date:[")
