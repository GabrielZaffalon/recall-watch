FROM python:3.12-slim

# Sem .pyc e com logs aparecendo na hora (sem buffer) no "docker compose logs"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# tzdata: para a variável TZ (ex.: America/Sao_Paulo) valer e o RUN_AT
# ser interpretado no horário de Brasília, não em UTC
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Instala as dependências antes de copiar o código: assim o Docker reaproveita
# esta camada em cache quando só o código muda
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY recall_watch/ recall_watch/
COPY config.yaml .

# Roda como usuário comum (não root): boa prática de segurança
RUN useradd --create-home recallwatch \
    && mkdir -p /app/data \
    && chown recallwatch /app/data
USER recallwatch

# Padrão: agendador diário. Para execução manual, veja o README.
CMD ["python", "-m", "recall_watch", "schedule"]
