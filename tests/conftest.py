"""Configuração compartilhada dos testes."""

import os

import pytest

from recall_watch.config import load_settings

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Variáveis que os testes controlam; limpamos para o .env real não interferir
VARIAVEIS = [
    "DISCORD_BOT_TOKEN", "DISCORD_CHANNEL_ID", "OPENFDA_API_KEY",
    "SAFEBITE_API_URL", "SAFEBITE_API_TOKEN", "LOOKBACK_DAYS", "RUN_AT",
    "DB_PATH", "HTTP_TIMEOUT_SECONDS", "LOG_LEVEL",
]


@pytest.fixture(autouse=True)
def ambiente_limpo(monkeypatch):
    for nome in VARIAVEIS:
        monkeypatch.delenv(nome, raising=False)
    # Retry sem espera nos testes, para não ficar dormindo
    monkeypatch.setattr("time.sleep", lambda s: None)


@pytest.fixture
def settings(monkeypatch, tmp_path):
    """Settings com valores falsos e banco temporário (nunca toca o .env real)."""
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token-de-teste")
    monkeypatch.setenv("DISCORD_CHANNEL_ID", "123")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "teste.db"))
    return load_settings(os.path.join(RAIZ, "config.yaml"), env_file=None)
