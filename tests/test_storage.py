import json

import pytest

from recall_watch.models import Recall, ResumoExecucao
from recall_watch.storage import Storage


def recall(numero="F-1", status="Ongoing"):
    return Recall(
        numero=numero, empresa="Empresa", produto="Produto", motivo="undeclared milk",
        classificacao="Class II", severidade="moderado", alergenos=["Leite"],
        contaminantes=[], status=status, data_relatorio="2026-11-11",
        data_inicio="2026-10-01", data_encerramento=None, distribuicao="CA",
    )


@pytest.fixture
def storage(tmp_path):
    s = Storage(str(tmp_path / "sub" / "teste.db"))  # testa a criação da pasta
    yield s
    s.fechar()


def test_salvar_e_buscar(storage):
    storage.salvar(recall())
    linha = storage.buscar("F-1")
    assert linha["status"] == "Ongoing"
    assert json.loads(linha["alergenos"]) == ["Leite"]
    assert linha["alertado_em"] is None
    assert storage.buscar("NAO-EXISTE") is None


def test_upsert_atualiza_status_e_preserva_controle(storage):
    storage.salvar(recall())
    storage.marcar_alertados(["F-1"])
    primeira = storage.buscar("F-1")

    storage.salvar(recall(status="Terminated"))
    linha = storage.buscar("F-1")
    assert linha["status"] == "Terminated"
    assert linha["alertado_em"] == primeira["alertado_em"]    # não perdeu o controle
    assert linha["primeira_vez"] == primeira["primeira_vez"]
    assert storage.contar_recalls() == 1                      # não duplicou


def test_marcar_safebite(storage):
    storage.salvar(recall())
    storage.marcar_safebite("F-1")
    assert storage.buscar("F-1")["safebite_em"] is not None


def test_registrar_execucao(storage):
    resumo = ResumoExecucao(total_coletado=10, relevantes=3, novos=[recall()])
    storage.registrar_execucao("2026-11-18T08:00:00+00:00", True, False, resumo, [])
    storage.registrar_execucao("2026-11-18T09:00:00+00:00", False, True, None, ["openFDA fora"])
    ultimas = storage.ultimas_execucoes()
    assert [e["sucesso"] for e in ultimas] == [0, 1]   # mais recente primeiro
    assert ultimas[0]["erros"] == "openFDA fora"
    assert ultimas[1]["novos"] == 1
