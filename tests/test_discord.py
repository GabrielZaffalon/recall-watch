import json

import httpx
import pytest
import respx

from recall_watch.clients.discord import API_BASE, DiscordClient, DiscordError
from recall_watch.formatter import (LIMITE_SEGURO, escapar, formatar_erro, formatar_resumo,
                                    formatar_sem_novidades)
from recall_watch.http_utils import HttpError
from recall_watch.models import MudancaStatus, Recall, ResumoExecucao

URL = f"{API_BASE}/channels/123/messages"


def recall(numero="F-1", severidade="crítico", motivo="Listeria monocytogenes"):
    return Recall(
        numero=numero, empresa="Empresa *X*", produto="Queijo", motivo=motivo,
        classificacao="Class I", severidade=severidade, alergenos=[],
        contaminantes=["Listeria"], status="Ongoing", data_relatorio="2026-11-11",
        data_inicio=None, data_encerramento=None, distribuicao="", estado="CA",
    )


# ---------- cliente ----------

@respx.mock
def test_envia_com_header_de_bot_e_sem_mencoes():
    rota = respx.post(URL).mock(return_value=httpx.Response(200, json={"id": "1"}))
    DiscordClient("meu-token", "123").enviar("olá @everyone")
    requisicao = rota.calls[0].request
    assert requisicao.headers["Authorization"] == "Bot meu-token"
    corpo = json.loads(requisicao.content)
    assert corpo["content"] == "olá @everyone"
    assert corpo["allowed_mentions"] == {"parse": []}


@respx.mock
def test_retry_quando_discord_limita():
    rota = respx.post(URL).mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(200)])
    DiscordClient("t", "123").enviar("oi")
    assert rota.call_count == 2


@respx.mock
def test_token_invalido_nao_repete():
    rota = respx.post(URL).mock(return_value=httpx.Response(401))
    with pytest.raises(HttpError):
        DiscordClient("errado", "123").enviar("oi")
    assert rota.call_count == 1


def test_sem_configuracao_falha_com_mensagem_clara():
    with pytest.raises(DiscordError):
        DiscordClient("", "123")


def test_recusa_mensagem_grande_demais():
    with pytest.raises(DiscordError):
        DiscordClient("t", "123").enviar("x" * 2001)


# ---------- formatador ----------

def test_escapar_markdown_e_quebras():
    assert escapar("contains *nuts* | _x_") == r"contains \*nuts\* \| \_x\_"
    assert escapar("linha 1\nlinha 2") == "linha 1 linha 2"


def test_resumo_lista_itens_e_mudancas():
    resumo = ResumoExecucao(total_coletado=20, relevantes=2, novos=[recall()],
                            mudancas=[MudancaStatus(recall("F-9"), "Ongoing")],
                            por_severidade={"crítico": 1}, por_alergeno={"Listeria": 1})
    texto = formatar_resumo(resumo, "2026-11-04 a 2026-11-18", max_itens=10)
    assert "`F-1`" in texto
    assert r"Empresa \*X\*" in texto
    assert "Ongoing → **Ongoing**" in texto
    assert "🔴 crítico 1" in texto


def test_resumo_respeita_max_itens():
    novos = [recall(f"F-{i}") for i in range(15)]
    texto = formatar_resumo(ResumoExecucao(novos=novos), "janela", max_itens=10)
    assert "e mais 5 recall(s)" in texto


def test_resumo_respeita_limite_de_tamanho():
    novos = [recall(f"F-{i}", motivo="x" * 500) for i in range(40)]
    texto = formatar_resumo(ResumoExecucao(novos=novos), "janela", max_itens=40)
    assert len(texto) <= LIMITE_SEGURO
    assert "e mais" in texto


def test_mensagens_curtas():
    assert "nenhum recall novo" in formatar_sem_novidades(ResumoExecucao(), "janela")
    assert "falha" in formatar_erro(["openFDA fora do ar"])
