import os

import pytest

from recall_watch.config import ConfigError, load_settings
from tests.conftest import RAIZ

YAML = os.path.join(RAIZ, "config.yaml")


def test_carrega_padroes_e_yaml():
    s = load_settings(YAML, env_file=None)
    assert s.lookback_days == 14
    assert s.run_at == "08:00"
    assert s.severidade["Class I"] == "crítico"
    assert "milk" in s.alergenos["Leite"]


def test_lookback_invalido(monkeypatch):
    monkeypatch.setenv("LOOKBACK_DAYS", "abc")
    with pytest.raises(ConfigError):
        load_settings(YAML, env_file=None)


def test_run_at_invalido(monkeypatch):
    monkeypatch.setenv("RUN_AT", "25:00")
    with pytest.raises(ConfigError):
        load_settings(YAML, env_file=None)


def test_url_safebite_sem_barra_final(monkeypatch):
    monkeypatch.setenv("SAFEBITE_API_URL", "https://exemplo.test/api/")
    assert load_settings(YAML, env_file=None).safebite_api_url == "https://exemplo.test/api"
