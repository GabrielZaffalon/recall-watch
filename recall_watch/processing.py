"""Processamento dos dados: JSON do openFDA -> Recall -> filtro -> resumo.

Aqui está o requisito 3 (manipulação de dados estruturados):
- validação: registros sem recall_number são descartados; datas inválidas viram None
- transformação: JSON cru -> dataclass Recall, datas AAAAMMDD -> AAAA-MM-DD
- filtragem: só fica quem tem alérgeno/contaminante detectado
- agregação: contagem por severidade e por alérgeno
"""

import logging
import re
from collections import Counter
from datetime import datetime

from recall_watch.config import Settings
from recall_watch.models import MudancaStatus, Recall, ResumoExecucao

log = logging.getLogger(__name__)


def compilar_padroes(regras: dict) -> dict[str, re.Pattern]:
    """Transforma {"Leite": ["milk", "whey"]} em {"Leite": regex}.

    O regex fica assim: \\b(milk|whey)s?\\b
    - \\b = limite de palavra: "egg" não casa com "eggplant"
    - s?  = aceita plural: "peanut" casa com "peanuts"
    - re.escape: "e. coli" tem ponto, que no regex significa "qualquer caractere"
    """
    padroes = {}
    for rotulo, palavras in regras.items():
        alternativas = "|".join(re.escape(p) for p in palavras)
        padroes[rotulo] = re.compile(rf"\b(?:{alternativas})s?\b", re.IGNORECASE)
    return padroes


def detectar(texto: str, padroes: dict[str, re.Pattern]) -> list[str]:
    """Devolve os rótulos cujo padrão aparece no texto, na ordem do config.yaml."""
    return [rotulo for rotulo, padrao in padroes.items() if padrao.search(texto)]


def severidade_de(classificacao: str, settings: Settings) -> str:
    return settings.severidade.get(classificacao, settings.severidade_padrao)


def _data_iso(valor: str | None) -> str | None:
    """'20261111' -> '2026-11-11'. Valor vazio ou inválido -> None (com aviso)."""
    if not valor:
        return None
    try:
        return datetime.strptime(valor, "%Y%m%d").date().isoformat()
    except ValueError:
        log.warning("Data em formato inesperado ignorada: %r", valor)
        return None


class Processador:
    """Guarda os regex já compilados (compilar uma vez só é mais rápido)."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.padroes_alergenos = compilar_padroes(settings.alergenos)
        self.padroes_contaminantes = compilar_padroes(settings.contaminantes)

    def normalizar(self, registro: dict) -> Recall | None:
        """Converte um registro cru do openFDA em Recall. None se for inválido."""
        numero = (registro.get("recall_number") or "").strip()
        if not numero:
            log.warning("Registro sem recall_number descartado: %s", str(registro)[:120])
            return None

        # Junta só os campos configurados em campos_busca (config.yaml)
        texto = " ".join(str(registro.get(campo, "")) for campo in self.settings.campos_busca)
        classificacao = (registro.get("classification") or "").strip()

        return Recall(
            numero=numero,
            empresa=(registro.get("recalling_firm") or "").strip(),
            produto=(registro.get("product_description") or "").strip(),
            motivo=(registro.get("reason_for_recall") or "").strip(),
            classificacao=classificacao,
            severidade=severidade_de(classificacao, self.settings),
            alergenos=detectar(texto, self.padroes_alergenos),
            contaminantes=detectar(texto, self.padroes_contaminantes),
            status=(registro.get("status") or "").strip(),
            data_relatorio=_data_iso(registro.get("report_date")),
            data_inicio=_data_iso(registro.get("recall_initiation_date")),
            data_encerramento=_data_iso(registro.get("termination_date")),
            distribuicao=(registro.get("distribution_pattern") or "").strip(),
            estado=(registro.get("state") or "").strip(),
        )

    def processar(self, registros: list[dict]) -> list[Recall]:
        """Normaliza, remove duplicados do lote e devolve só os relevantes."""
        por_numero: dict[str, Recall] = {}
        for registro in registros:
            recall = self.normalizar(registro)
            if recall is not None:
                # O mesmo recall pode vir nas duas consultas (report_date e
                # termination_date); o dicionário garante um só por número.
                por_numero[recall.numero] = recall

        relevantes = [r for r in por_numero.values() if r.relevante]
        log.info("Processamento: %d válidos, %d relevantes", len(por_numero), len(relevantes))
        return relevantes

    def ordenar_por_severidade(self, recalls: list[Recall]) -> list[Recall]:
        """Críticos primeiro, na ordem definida em config.yaml; indefinido por último."""
        ordem = list(self.settings.severidade.values())

        def chave(r: Recall):
            posicao = ordem.index(r.severidade) if r.severidade in ordem else len(ordem)
            return (posicao, r.numero)

        return sorted(recalls, key=chave)


def montar_resumo(total_coletado: int, relevantes: list[Recall], novos: list[Recall],
                  mudancas: list[MudancaStatus]) -> ResumoExecucao:
    """Agregação: conta os recalls NOVOS por severidade e por alérgeno/contaminante."""
    por_severidade = Counter(r.severidade for r in novos)
    por_alergeno = Counter(rotulo for r in novos for rotulo in r.alergenos + r.contaminantes)
    return ResumoExecucao(
        total_coletado=total_coletado,
        relevantes=len(relevantes),
        novos=novos,
        mudancas=mudancas,
        por_severidade=dict(por_severidade),
        # most_common: do mais frequente para o menos frequente
        por_alergeno=dict(por_alergeno.most_common()),
    )
