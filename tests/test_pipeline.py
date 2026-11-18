"""Testes de ponta a ponta do pipeline, com as 3 APIs simuladas pelo respx."""

import json
from dataclasses import replace
from datetime import date

import httpx
import pytest
import respx

from recall_watch.clients.discord import API_BASE
from recall_watch.clients.openfda import URL as URL_FDA
from recall_watch.pipeline import run_once
from recall_watch.storage import Storage

URL_DISCORD = f"{API_BASE}/channels/123/messages"
URL_SAFEBITE = "https://safebite.test/api/recalls"
HOJE = date(2026, 11, 18)


def registro(numero, motivo="undeclared milk", status="Ongoing", classe="Class II",
             report_date="20261111", termination_date=""):
    return {"recall_number": numero, "recalling_firm": f"Empresa {numero}",
            "product_description": "Produto", "reason_for_recall": motivo,
            "classification": classe, "status": status, "report_date": report_date,
            "recall_initiation_date": "20261001", "termination_date": termination_date,
            "distribution_pattern": "CA", "state": "CA"}


def resposta_fda(registros):
    if not registros:
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "No matches found!"}})
    return httpx.Response(200, json={"meta": {"results": {"total": len(registros)}},
                                     "results": registros})


def simular_fda(publicados, encerrados=()):
    """Responde conforme a consulta: report_date -> publicados, termination_date -> encerrados."""
    def responder(request):
        busca = request.url.params["search"]
        return resposta_fda(list(publicados) if busca.startswith("report_date") else list(encerrados))
    return respx.get(URL_FDA).mock(side_effect=responder)


def mensagens(rota):
    return [json.loads(c.request.content)["content"] for c in rota.calls]


@pytest.fixture
def banco(settings):
    s = Storage(settings.db_path)
    yield s
    s.fechar()


@respx.mock
def test_primeira_execucao_alerta_e_registra(settings, banco):
    simular_fda([registro("F-1", classe="Class I", motivo="Listeria"),
                 registro("F-2"),
                 registro("F-3", motivo="foreign material")])  # irrelevante
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))

    assert run_once(settings, hoje=HOJE) is True

    texto = mensagens(discord)[0]
    assert "2 novo(s)" in texto
    assert texto.index("F-1") < texto.index("F-2")  # crítico primeiro
    assert "F-3" not in texto
    assert banco.buscar("F-1")["alertado_em"] is not None
    assert banco.buscar("F-3") is None
    execucao = banco.ultimas_execucoes()[0]
    assert execucao["sucesso"] == 1 and execucao["novos"] == 2


@respx.mock
def test_segunda_execucao_nao_repete_alerta(settings):
    simular_fda([registro("F-1")])
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))

    run_once(settings, hoje=HOJE)
    run_once(settings, hoje=HOJE)

    assert "nenhum recall novo" in mensagens(discord)[1]


@respx.mock
def test_sem_novidades_pode_ficar_em_silencio(settings):
    settings = replace(settings, avisar_sem_novidades=False)
    simular_fda([])
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))
    assert run_once(settings, hoje=HOJE) is True
    assert discord.call_count == 0


@respx.mock
def test_mudanca_de_status_de_recall_antigo(settings, banco):
    # 1ª execução: recall publicado e alertado
    simular_fda([registro("F-1")])
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))
    run_once(settings, hoje=HOJE)

    # Semanas depois: some da janela de report_date, mas aparece como encerrado
    respx.routes.clear()
    simular_fda([], encerrados=[registro("F-1", status="Terminated", termination_date="20261201"),
                                registro("F-OLD", status="Terminated")])  # nunca visto
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))
    run_once(settings, hoje=date(2026, 12, 20))

    texto = mensagens(discord)[0]
    assert "Ongoing → **Terminated**" in texto
    assert "F-OLD" not in texto  # recall antigo desconhecido não vira alerta
    assert banco.buscar("F-1")["status"] == "Terminated"


@respx.mock
def test_falha_no_discord_mantem_recall_pendente(settings, banco):
    simular_fda([registro("F-1")])
    respx.post(URL_DISCORD).mock(return_value=httpx.Response(503))

    assert run_once(settings, hoje=HOJE) is False
    assert banco.buscar("F-1")["alertado_em"] is None
    assert banco.ultimas_execucoes()[0]["sucesso"] == 0

    # Discord volta: o recall é alertado como novo na execução seguinte
    respx.routes.clear()
    simular_fda([registro("F-1")])
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))
    assert run_once(settings, hoje=HOJE) is True
    assert "1 novo(s)" in mensagens(discord)[0]


@respx.mock
def test_falha_no_openfda_envia_alerta_de_erro(settings, banco):
    respx.get(URL_FDA).mock(return_value=httpx.Response(500))
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))

    assert run_once(settings, hoje=HOJE) is False
    assert "falha na execução" in mensagens(discord)[0]
    assert "openFDA" in banco.ultimas_execucoes()[0]["erros"]


@respx.mock
def test_force_realerta_tudo(settings):
    simular_fda([registro("F-1")])
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))
    run_once(settings, hoje=HOJE)
    run_once(settings, hoje=HOJE, force=True)
    assert "1 novo(s)" in mensagens(discord)[1]


@respx.mock
def test_dry_run_nao_envia_nem_grava(settings, banco, capsys):
    simular_fda([registro("F-1")])
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))

    assert run_once(settings, hoje=HOJE, dry_run=True) is True
    assert discord.call_count == 0
    assert "F-1" in capsys.readouterr().out
    assert banco.buscar("F-1") is None
    assert banco.ultimas_execucoes() == []


@respx.mock
def test_safebite_recebe_novos(settings, banco):
    settings = replace(settings, safebite_api_url="https://safebite.test/api", safebite_api_token="t")
    simular_fda([registro("F-1"), registro("F-2")])
    respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))
    safebite = respx.post(URL_SAFEBITE).mock(return_value=httpx.Response(201))

    assert run_once(settings, hoje=HOJE) is True
    assert safebite.call_count == 2
    assert banco.buscar("F-1")["safebite_em"] is not None

    run_once(settings, hoje=HOJE)
    assert safebite.call_count == 2  # nada pendente: não reenvia


@respx.mock
def test_safebite_fora_do_ar_nao_derruba_discord(settings, banco):
    settings = replace(settings, safebite_api_url="https://safebite.test/api", safebite_api_token="t")
    simular_fda([registro("F-1"), registro("F-2")])
    discord = respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))
    safebite = respx.post(URL_SAFEBITE).mock(return_value=httpx.Response(503))

    assert run_once(settings, hoje=HOJE) is False
    textos = mensagens(discord)
    assert "2 novo(s)" in textos[0]            # o resumo saiu normalmente
    assert "SafeBite" in textos[1]             # e depois o alerta de erro
    assert safebite.call_count == 3            # 3 tentativas no 1º recall, depois parou
    assert banco.buscar("F-1")["alertado_em"] is not None
    assert banco.buscar("F-2")["safebite_em"] is None  # pendente para a próxima


@respx.mock
def test_safebite_nao_configurado_e_pulado(settings):
    simular_fda([registro("F-1")])
    respx.post(URL_DISCORD).mock(return_value=httpx.Response(200))
    # respx bloqueia qualquer chamada não simulada: se tentasse o SafeBite, falharia
    assert run_once(settings, hoje=HOJE) is True
