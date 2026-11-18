from recall_watch.models import MudancaStatus
from recall_watch.processing import Processador, compilar_padroes, detectar, montar_resumo


def registro(**campos):
    """Registro no formato do openFDA, com valores padrão."""
    base = {
        "recall_number": "F-0001-2027",
        "recalling_firm": "Empresa X",
        "product_description": "Produto Y",
        "reason_for_recall": "undeclared milk",
        "classification": "Class II",
        "status": "Ongoing",
        "report_date": "20261111",
        "recall_initiation_date": "20261001",
        "termination_date": "",
        "distribution_pattern": "Nationwide",
        "state": "CA",
    }
    base.update(campos)
    return base


def test_deteccao_com_limite_de_palavra_e_plural():
    padroes = compilar_padroes({"Ovo": ["egg"], "Amendoim": ["peanut"], "E. coli": ["e. coli"]})
    assert detectar("contains EGGS and peanuts", padroes) == ["Ovo", "Amendoim"]
    assert detectar("roasted eggplant", padroes) == []           # não casa dentro de palavra
    assert detectar("possible E. coli O157", padroes) == ["E. coli"]
    assert detectar("possible Excoli", padroes) == []             # o ponto é literal


def test_config_real_castanhas_nao_confunde_amendoim(settings):
    p = Processador(settings)
    assert p.normalizar(registro(reason_for_recall="undeclared Pine Nuts")).alergenos == ["Castanhas"]
    assert p.normalizar(registro(reason_for_recall="undeclared peanuts")).alergenos == ["Amendoim"]
    assert p.normalizar(registro(reason_for_recall="Inaccurately declared nutrients")).alergenos == []


def test_normaliza_campos_e_datas(settings):
    r = Processador(settings).normalizar(registro(termination_date="20261115"))
    assert r.numero == "F-0001-2027"
    assert r.data_relatorio == "2026-11-11"
    assert r.data_encerramento == "2026-11-15"
    assert r.alergenos == ["Leite"]
    assert r.severidade == "moderado"


def test_mapeamento_de_severidade(settings):
    p = Processador(settings)
    assert p.normalizar(registro(classification="Class I")).severidade == "crítico"
    assert p.normalizar(registro(classification="Class III")).severidade == "baixo"
    assert p.normalizar(registro(classification="Not Yet Classified")).severidade == "indefinido"


def test_data_invalida_vira_none(settings):
    assert Processador(settings).normalizar(registro(report_date="11/11/2026")).data_relatorio is None


def test_registro_sem_numero_e_descartado(settings):
    assert Processador(settings).normalizar(registro(recall_number="")) is None


def test_descricao_nao_e_usada_por_padrao(settings):
    # "Milk Chocolate" recolhido por Salmonella NÃO deve ganhar o rótulo Leite
    r = Processador(settings).normalizar(registro(
        product_description="Milk Chocolate Bar",
        reason_for_recall="potential Salmonella contamination"))
    assert r.alergenos == []
    assert r.contaminantes == ["Salmonella"]


def test_processar_filtra_irrelevantes_e_deduplica(settings):
    registros = [
        registro(recall_number="F-1", reason_for_recall="undeclared soy"),
        registro(recall_number="F-1", reason_for_recall="undeclared soy", status="Terminated"),
        registro(recall_number="F-2", reason_for_recall="foreign material (plastic)"),
        registro(recall_number=""),
    ]
    relevantes = Processador(settings).processar(registros)
    assert [r.numero for r in relevantes] == ["F-1"]
    assert relevantes[0].status == "Terminated"  # a última ocorrência vence


def test_ordena_criticos_primeiro(settings):
    p = Processador(settings)
    recalls = [p.normalizar(registro(recall_number=n, classification=c)) for n, c in
               [("A", "Class III"), ("B", "Not Yet Classified"), ("C", "Class I"), ("D", "Class II")]]
    assert [r.numero for r in p.ordenar_por_severidade(recalls)] == ["C", "D", "A", "B"]


def test_resumo_agrega_por_severidade_e_alergeno(settings):
    p = Processador(settings)
    novos = [
        p.normalizar(registro(recall_number="A", classification="Class I", reason_for_recall="Listeria")),
        p.normalizar(registro(recall_number="B", reason_for_recall="undeclared milk and soy")),
        p.normalizar(registro(recall_number="C", reason_for_recall="undeclared milk")),
    ]
    mudanca = MudancaStatus(novos[0], "Ongoing")
    resumo = montar_resumo(50, novos, novos, [mudanca])
    assert resumo.total_coletado == 50
    assert resumo.relevantes == 3
    assert resumo.por_severidade == {"crítico": 1, "moderado": 2}
    assert resumo.por_alergeno == {"Leite": 2, "Listeria": 1, "Soja": 1}
    assert list(resumo.por_alergeno)[0] == "Leite"  # mais frequente primeiro
