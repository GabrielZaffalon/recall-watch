"""Carrega a configuração do projeto.

Duas fontes, com papéis diferentes:
- .env (variáveis de ambiente): segredos e parâmetros de execução. Nunca vai para o Git.
- config.yaml: regras de negócio (alérgenos, severidade). Vai para o Git.
"""

import os
import re
from dataclasses import dataclass

import yaml
from dotenv import load_dotenv


class ConfigError(Exception):
    """Erro de configuração (variável faltando ou com valor inválido)."""


@dataclass
class Settings:
    # Segredos e conexões (vêm do .env)
    discord_bot_token: str
    discord_channel_id: str
    openfda_api_key: str
    safebite_api_url: str
    safebite_api_token: str

    # Execução (vêm do .env)
    lookback_days: int
    run_at: str
    db_path: str
    http_timeout: float
    log_level: str

    # Regras de negócio (vêm do config.yaml)
    alergenos: dict          # {"Leite": ["milk", ...], ...}
    contaminantes: dict      # {"Listeria": ["listeria"], ...}
    campos_busca: list       # ["reason_for_recall", ...]
    severidade: dict         # {"Class I": "crítico", ...}
    severidade_padrao: str
    max_itens_discord: int
    avisar_sem_novidades: bool


def _int_env(nome: str, padrao: int) -> int:
    """Lê uma variável inteira do ambiente, com mensagem clara se for inválida."""
    valor = os.getenv(nome, "").strip()
    if valor == "":
        return padrao
    try:
        return int(valor)
    except ValueError:
        raise ConfigError(f"{nome} deve ser um número inteiro, recebido: {valor!r}")


def load_settings(yaml_path: str = "config.yaml", env_file: str | None = ".env") -> Settings:
    """Lê o .env e o config.yaml e devolve um objeto Settings validado."""
    # override=False: se a variável já existir no ambiente (ex.: Docker), ela vence o .env
    if env_file:
        load_dotenv(env_file, override=False)

    try:
        with open(yaml_path, encoding="utf-8") as f:
            regras = yaml.safe_load(f) or {}
    except FileNotFoundError:
        raise ConfigError(f"Arquivo de regras não encontrado: {yaml_path}")
    except yaml.YAMLError as erro:
        raise ConfigError(f"config.yaml inválido: {erro}")

    lookback = _int_env("LOOKBACK_DAYS", 14)
    if lookback < 1:
        raise ConfigError("LOOKBACK_DAYS deve ser pelo menos 1")

    run_at = os.getenv("RUN_AT", "08:00").strip()
    # Valida o formato HH:MM antes de chegar no agendador
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", run_at):
        raise ConfigError(f"RUN_AT deve estar no formato HH:MM, recebido: {run_at!r}")

    discord_cfg = regras.get("discord", {})

    return Settings(
        discord_bot_token=os.getenv("DISCORD_BOT_TOKEN", "").strip(),
        discord_channel_id=os.getenv("DISCORD_CHANNEL_ID", "").strip(),
        openfda_api_key=os.getenv("OPENFDA_API_KEY", "").strip(),
        # rstrip("/") evita URL com barra dupla ao montar f"{url}/recalls"
        safebite_api_url=os.getenv("SAFEBITE_API_URL", "").strip().rstrip("/"),
        safebite_api_token=os.getenv("SAFEBITE_API_TOKEN", "").strip(),
        lookback_days=lookback,
        run_at=run_at,
        db_path=os.getenv("DB_PATH", "data/recall_watch.db").strip(),
        http_timeout=float(_int_env("HTTP_TIMEOUT_SECONDS", 15)),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
        alergenos=regras.get("alergenos", {}),
        contaminantes=regras.get("contaminantes", {}),
        campos_busca=regras.get("campos_busca", ["reason_for_recall"]),
        severidade=regras.get("severidade", {}),
        severidade_padrao=regras.get("severidade_padrao", "indefinido"),
        max_itens_discord=int(discord_cfg.get("max_itens", 10)),
        avisar_sem_novidades=bool(discord_cfg.get("avisar_sem_novidades", True)),
    )
