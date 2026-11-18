"""Modelos internos. O resto do código só conhece estes formatos,
nunca o JSON cru do openFDA (isso fica isolado em processing.normalizar)."""

from dataclasses import asdict, dataclass, field


@dataclass
class Recall:
    numero: str               # recall_number, ex.: "F-0123-2027" (chave única)
    empresa: str              # recalling_firm
    produto: str              # product_description
    motivo: str               # reason_for_recall
    classificacao: str        # "Class I", "Class II", "Class III"...
    severidade: str           # crítico / moderado / baixo / indefinido
    alergenos: list[str]      # rótulos em português detectados, ex.: ["Leite", "Soja"]
    contaminantes: list[str]  # ex.: ["Listeria"]
    status: str               # Ongoing / Completed / Terminated
    data_relatorio: str | None    # report_date em ISO (AAAA-MM-DD)
    data_inicio: str | None       # recall_initiation_date em ISO
    data_encerramento: str | None # termination_date em ISO (None se não encerrado)
    distribuicao: str         # distribution_pattern
    estado: str = ""          # UF da empresa (state)

    @property
    def relevante(self) -> bool:
        """Só interessa se tiver algum alérgeno ou contaminante detectado."""
        return bool(self.alergenos or self.contaminantes)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MudancaStatus:
    recall: Recall
    status_anterior: str


@dataclass
class ResumoExecucao:
    total_coletado: int = 0
    relevantes: int = 0
    novos: list[Recall] = field(default_factory=list)
    mudancas: list[MudancaStatus] = field(default_factory=list)
    por_severidade: dict[str, int] = field(default_factory=dict)
    por_alergeno: dict[str, int] = field(default_factory=dict)
