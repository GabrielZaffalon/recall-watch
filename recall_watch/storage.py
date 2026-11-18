"""Persistência em SQLite.

Todo o SQL do projeto está NESTA classe. O resto do código só chama métodos
(buscar, salvar, marcar_alertados...). Para trocar por PostgreSQL bastaria
escrever outra classe com os mesmos métodos usando psycopg (placeholders %s
no lugar de ?), sem mexer no pipeline.

Tabelas:
- recalls: um registro por recall_number (deduplicação) + controle de envio
- execucoes: histórico de cada execução (prova verificável do gatilho)
"""

import json
import os
import sqlite3
from datetime import datetime, timezone

from recall_watch.models import Recall, ResumoExecucao

ESQUEMA = """
CREATE TABLE IF NOT EXISTS recalls (
    numero            TEXT PRIMARY KEY,
    empresa           TEXT,
    produto           TEXT,
    motivo            TEXT,
    classificacao     TEXT,
    severidade        TEXT,
    alergenos         TEXT,  -- lista em JSON, ex.: ["Leite", "Soja"]
    contaminantes     TEXT,  -- lista em JSON
    status            TEXT,
    data_relatorio    TEXT,
    data_inicio       TEXT,
    data_encerramento TEXT,
    distribuicao      TEXT,
    estado            TEXT,
    primeira_vez      TEXT NOT NULL,  -- quando o Recall Watch viu pela 1ª vez
    atualizado_em     TEXT NOT NULL,
    alertado_em       TEXT,           -- NULL = ainda não foi para o Discord
    safebite_em       TEXT            -- NULL = ainda não foi para o SafeBite
);

CREATE TABLE IF NOT EXISTS execucoes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    inicio         TEXT NOT NULL,
    fim            TEXT NOT NULL,
    sucesso        INTEGER NOT NULL,  -- 1 = ok, 0 = falhou
    forcada        INTEGER NOT NULL,  -- 1 = rodou com --force
    total_coletado INTEGER,
    relevantes     INTEGER,
    novos          INTEGER,
    mudancas       INTEGER,
    erros          TEXT               -- mensagens de erro (se houver)
);
"""


def agora() -> str:
    """Data/hora atual em ISO, UTC (evita confusão de fuso no banco)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Storage:
    def __init__(self, caminho: str):
        pasta = os.path.dirname(caminho)
        if pasta:
            os.makedirs(pasta, exist_ok=True)  # cria data/ se não existir
        self.conexao = sqlite3.connect(caminho)
        # Row permite acessar colunas pelo nome: linha["status"]
        self.conexao.row_factory = sqlite3.Row
        self.conexao.executescript(ESQUEMA)

    def fechar(self) -> None:
        self.conexao.close()

    def buscar(self, numero: str) -> sqlite3.Row | None:
        cursor = self.conexao.execute("SELECT * FROM recalls WHERE numero = ?", (numero,))
        return cursor.fetchone()

    def salvar(self, recall: Recall) -> None:
        """Insere ou atualiza (upsert). Preserva primeira_vez, alertado_em e safebite_em."""
        momento = agora()
        # Parâmetros com "?" (nunca f-string) evitam SQL injection
        self.conexao.execute(
            """
            INSERT INTO recalls (numero, empresa, produto, motivo, classificacao, severidade,
                alergenos, contaminantes, status, data_relatorio, data_inicio,
                data_encerramento, distribuicao, estado, primeira_vez, atualizado_em)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(numero) DO UPDATE SET
                empresa = excluded.empresa,
                produto = excluded.produto,
                motivo = excluded.motivo,
                classificacao = excluded.classificacao,
                severidade = excluded.severidade,
                alergenos = excluded.alergenos,
                contaminantes = excluded.contaminantes,
                status = excluded.status,
                data_relatorio = excluded.data_relatorio,
                data_inicio = excluded.data_inicio,
                data_encerramento = excluded.data_encerramento,
                distribuicao = excluded.distribuicao,
                estado = excluded.estado,
                atualizado_em = excluded.atualizado_em
            """,
            (
                recall.numero, recall.empresa, recall.produto, recall.motivo,
                recall.classificacao, recall.severidade,
                json.dumps(recall.alergenos, ensure_ascii=False),
                json.dumps(recall.contaminantes, ensure_ascii=False),
                recall.status, recall.data_relatorio, recall.data_inicio,
                recall.data_encerramento, recall.distribuicao, recall.estado,
                momento, momento,
            ),
        )
        self.conexao.commit()

    def marcar_alertados(self, numeros: list[str]) -> None:
        """Chamado só DEPOIS que o Discord confirmou o envio."""
        momento = agora()
        self.conexao.executemany(
            "UPDATE recalls SET alertado_em = ? WHERE numero = ?",
            [(momento, n) for n in numeros],
        )
        self.conexao.commit()

    def marcar_safebite(self, numero: str) -> None:
        self.conexao.execute("UPDATE recalls SET safebite_em = ? WHERE numero = ?", (agora(), numero))
        self.conexao.commit()

    def pendentes_safebite(self, numeros: list[str]) -> set[str]:
        """Dentre os números informados, quais ainda não foram para o SafeBite."""
        pendentes = set()
        for numero in numeros:
            linha = self.buscar(numero)
            if linha is not None and linha["safebite_em"] is None:
                pendentes.add(numero)
        return pendentes

    def registrar_execucao(self, inicio: str, sucesso: bool, forcada: bool,
                           resumo: ResumoExecucao | None, erros: list[str]) -> int:
        resumo = resumo or ResumoExecucao()
        cursor = self.conexao.execute(
            """
            INSERT INTO execucoes (inicio, fim, sucesso, forcada, total_coletado,
                relevantes, novos, mudancas, erros)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (inicio, agora(), int(sucesso), int(forcada), resumo.total_coletado,
             resumo.relevantes, len(resumo.novos), len(resumo.mudancas),
             "\n".join(erros) or None),
        )
        self.conexao.commit()
        return cursor.lastrowid

    def ultimas_execucoes(self, limite: int = 10) -> list[sqlite3.Row]:
        cursor = self.conexao.execute(
            "SELECT * FROM execucoes ORDER BY id DESC LIMIT ?", (limite,))
        return cursor.fetchall()

    def contar_recalls(self) -> int:
        return self.conexao.execute("SELECT COUNT(*) FROM recalls").fetchone()[0]
