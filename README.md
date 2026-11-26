# 🚨 Recall Watch

Automação em Python que monitora os **recalls de alimentos da FDA** (EUA), filtra os que
envolvem **alérgenos e contaminantes**, classifica a severidade, guarda o histórico e
envia um **alerta formatado no Discord**. Opcionalmente, alimenta o **SafeBite**, minha
plataforma pessoal de segurança alimentar.

> Trabalho final da disciplina **Automação e Programabilidade em Redes** (UniSenac Pelotas).

---

## 1. Sobre o Projeto e Problema Resolvido

**A dor:** quem tem alergia alimentar (ou cuida de alguém que tem) depende de saber rápido
quando um produto é recolhido por alérgeno não declarado ou por contaminação (Listeria,
Salmonella, E. coli). A FDA publica esses recalls toda semana, mas acompanhar é manual:
abrir o site, ler dezenas de registros em inglês e descobrir quais importam. Na prática,
ninguém faz isso com regularidade, e o recall passa despercebido.

**A solução:** o Recall Watch faz esse trabalho todos os dias, sozinho:
- busca os recalls recentes na API pública do **openFDA**;
- detecta alérgenos e contaminantes no motivo do recall, com regras configuráveis em YAML;
- classifica a severidade (Classe I → **crítico**, II → **moderado**, III → **baixo**);
- deduplica: o mesmo recall não gera alerta duas vezes, mas uma **mudança de status**
  (ex.: `Ongoing` → `Terminated`) é avisada;
- envia **uma mensagem de resumo** no Discord, com os críticos primeiro;
- registra cada execução num banco SQLite (prova auditável do que rodou e quando).

**Ganho prático:** em vez de minutos de leitura manual por semana (que na prática não
aconteciam), recebo no celular só o que importa, já em português e ordenado por gravidade.
Os mesmos dados alimentam o SafeBite, para que a extensão possa alertar o usuário final.

---

## 2. Arquitetura e Fluxo de Funcionamento

**Gatilho → Processamento → Saída**

```mermaid
flowchart LR
    subgraph Gatilho
        A[⏰ Agendador diário<br/>schedule · RUN_AT]
        B[⌨️ CLI manual<br/>run --force / --dry-run]
    end

    subgraph Coleta
        C[(openFDA<br/>food/enforcement<br/>HTTPS + api_key)]
    end

    subgraph Processamento
        D[Normalizar JSON<br/>→ dataclass Recall]
        E[Detectar alérgenos/<br/>contaminantes<br/>regras do config.yaml]
        F[Severidade +<br/>filtro de relevantes]
        G[Deduplicar e detectar<br/>mudança de status]
        H[Agregar resumo]
    end

    subgraph Saídas
        I[(SQLite<br/>recalls + execuções)]
        J[💬 Discord Bot API<br/>Authorization: Bot]
        K[🛡️ SafeBite API<br/>Bearer · opcional]
    end

    A --> C
    B --> C
    C -->|JSON| D --> E --> F --> G --> H
    G <--> I
    H --> J
    H --> K
    H --> I
    J -. falha .-> L[❌ alerta de erro<br/>no Discord + log]
    K -. falha .-> L
    C -. falha .-> L
```

**Caminho dos dados, passo a passo:**

1. **Gatilho:** o agendador dispara todo dia no horário `RUN_AT`, ou eu rodo `run` na mão.
2. **Coleta:** duas consultas HTTPS ao openFDA:
   - recalls **publicados** na janela (`report_date`);
   - recalls **encerrados** na janela (`termination_date`), para detectar mudança de status
     de recalls antigos.

   O cliente pagina com `limit`/`skip` e trata o `404 NOT_FOUND` da API como "lista vazia".
3. **Processamento:** o JSON vira um `Recall` (dataclass). Em seguida:
   - as datas `AAAAMMDD` viram ISO;
   - os regex do `config.yaml` detectam alérgenos e contaminantes;
   - a classificação da FDA vira severidade;
   - os recalls irrelevantes são descartados.
4. **Deduplicação:** o banco diz se o recall já foi alertado. Novo → alerta. Já alertado com
   status diferente → mudança de status.
5. **Saídas:**
   - a mensagem de resumo vai para o Discord;
   - os recalls novos vão para o SafeBite (se configurado);
   - tudo fica registrado no SQLite.
6. **Erros:** cada integração tem o próprio `try/except`. Se algo falha, as outras continuam,
   um alerta de erro vai para o Discord e a execução fica marcada como falha no banco.

| Arquivo | Responsabilidade |
|---|---|
| `recall_watch/main.py` | CLI (`run`, `schedule`, `history`) e logging |
| `recall_watch/pipeline.py` | orquestra uma execução e isola falhas |
| `recall_watch/clients/openfda.py` | coleta com paginação |
| `recall_watch/clients/discord.py` | envio da mensagem via bot |
| `recall_watch/clients/safebite.py` | envio opcional ao SafeBite |
| `recall_watch/http_utils.py` | timeout + retry com backoff exponencial |
| `recall_watch/processing.py` | normalização, detecção, severidade, agregação |
| `recall_watch/formatter.py` | texto da mensagem (escape, limite de tamanho) |
| `recall_watch/storage.py` | SQLite (todo o SQL fica aqui) |
| `recall_watch/config.py` | lê `.env` e `config.yaml` |
| `config.yaml` | regras de negócio (palavras-chave, severidade) |

---

## 3. Tecnologias e APIs Utilizadas

**Linguagem e bibliotecas**
- **Python 3.12**
- [`httpx`](https://www.python-httpx.org/): cliente HTTP com timeout
- [`PyYAML`](https://pyyaml.org/): leitura das regras em YAML
- [`python-dotenv`](https://github.com/theskumar/python-dotenv): credenciais via `.env`
- [`schedule`](https://schedule.readthedocs.io/): agendamento diário
- `sqlite3` (biblioteca padrão): persistência
- [`pytest`](https://pytest.org/) + [`respx`](https://lundberg.github.io/respx/): testes com HTTP simulado

**APIs e protocolos**

| Serviço | Protocolo | Autenticação | Uso |
|---|---|---|---|
| [openFDA Food Enforcement](https://open.fda.gov/apis/food/enforcement/) | REST / HTTPS, JSON | API key opcional (query `api_key`) | fonte dos recalls |
| [Discord API v10](https://discord.com/developers/docs/resources/message#create-message) | REST / HTTPS, JSON | `Authorization: Bot <token>` | alerta formatado |
| SafeBite (próprio) | REST / HTTPS, JSON | `Authorization: Bearer <token>` | integração opcional ([contrato](docs/safebite-contract.md)) |

**Infra:** Docker + Docker Compose (agendador como serviço, volume para o SQLite).

---

## 4. Pré-requisitos e Como Executar

### Pré-requisitos
- Python 3.12+ e Git
- Uma conta no Discord e um servidor onde você possa adicionar bots
- (Opcional) Docker + Docker Compose
- (Opcional) [API key do openFDA](https://open.fda.gov/apis/authentication/): sem ela o limite é de 1.000 requisições por dia, o que já é suficiente

### 4.1 Clonar e instalar

```bash
git clone https://github.com/<seu-usuario>/recall-watch.git
cd recall-watch
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Linux/Mac: source .venv/bin/activate
pip install -r requirements-dev.txt
```

### 4.2 Criar o bot no Discord

1. Acesse o [Discord Developer Portal](https://discord.com/developers/applications) → **New Application** → dê um nome (ex.: *Recall Watch*).
2. Menu **Bot** → **Reset Token** → copie o token. Ele vai para `DISCORD_BOT_TOKEN`.
   *Não é preciso ligar nenhum "Privileged Gateway Intent".*
3. Menu **OAuth2 → URL Generator**:
   - em *Scopes*, marque `bot`;
   - em *Bot Permissions*, marque `View Channels` e `Send Messages`;
   - abra a URL gerada e adicione o bot ao seu servidor.
4. No app do Discord, ative **Configurações de usuário → Avançado → Modo desenvolvedor**.
5. Clique com o botão direito no canal de alertas → **Copiar ID do canal**. Ele vai para `DISCORD_CHANNEL_ID`.

> O bot aparece **offline**, e isso é normal: o Recall Watch usa só a API REST para enviar
> mensagens e não mantém conexão com o gateway.

### 4.3 Configurar o `.env`

```bash
cp .env.example .env      # Windows: copy .env.example .env
```

Preencha pelo menos `DISCORD_BOT_TOKEN` e `DISCORD_CHANNEL_ID`. Todas as variáveis estão
documentadas no [`.env.example`](.env.example). As regras de detecção ficam no
[`config.yaml`](config.yaml).

### 4.4 Rodar localmente

```bash
# Testes (não fazem nenhuma chamada real)
python -m pytest

# Ver a mensagem que seria enviada, sem enviar nem gravar nada
python -m recall_watch run --dry-run

# Execução real imediata
python -m recall_watch run

# Agendador diário (horário em RUN_AT); Ctrl+C para sair
python -m recall_watch schedule

# Histórico de execuções gravado no SQLite
python -m recall_watch history
```

### 4.5 Rodar com Docker

```bash
docker compose up -d --build          # sobe o agendador em segundo plano
docker compose logs -f                # acompanha os logs
docker compose exec recall-watch python -m recall_watch run --force   # disparo manual
docker compose exec recall-watch python -m recall_watch history
```

O banco fica no volume `recall-data` e sobrevive a rebuilds.

### 4.6 Modo demo (apresentação)

```bash
python -m recall_watch run --force --lookback 30
```

- `--force` ignora a deduplicação, então **sempre** chega um alerta real no Discord, mesmo que tudo já tenha sido avisado.
- `--lookback 30` aumenta a janela para garantir conteúdo. O openFDA atualiza **uma vez por semana**.

Depois, rode `python -m recall_watch history` para mostrar o registro gravado no banco.

---

## 5. Demonstração (Resultados)

**Alerta de resumo no Discord**

Execução real com `run --force --lookback 30` (janela de 27/10 a 26/11/2026). Dos 112 recalls
coletados, 82 eram relevantes. A mensagem traz a contagem por severidade e por alérgeno, lista os
críticos primeiro e resume o restante em "e mais 78…", para caber no limite de tamanho do Discord.

![Alerta de resumo no Discord: 82 recalls novos, críticos listados primeiro](docs/img/discord-resumo.png)

> 📸 *Prints abaixo a adicionar.*

**Mensagem "nenhum recall novo"**

![Sem novidades](docs/img/discord-sem-novidades.png)

**Alerta de erro (ex.: API fora do ar)**

![Alerta de erro](docs/img/discord-erro.png)

**Log da execução e histórico no banco (`history`)**

![Terminal](docs/img/terminal-execucao.png)

**GIF da execução ao vivo (`run --force`)**

![Demo](docs/img/demo.gif)

---

## 6. Melhorias Futuras (Roadmap)

1. **Alertas da Anvisa:** coletar os alertas e recolhimentos de alimentos publicados pela
   Anvisa (via scraping, já que não há API pública) e unificar no mesmo modelo `Recall`,
   cobrindo produtos vendidos no Brasil.
2. **Feed de recalls no SafeBite:** implementar o endpoint `POST /recalls`
   ([contrato pronto](docs/safebite-contract.md)) e exibir os recalls na plataforma web,
   com alerta na extensão do Chrome quando o usuário visitar um produto afetado.
3. **Notificações personalizadas por perfil de alergia:** cada usuário escolhe seus
   alérgenos e recebe apenas os recalls que o afetam (DM no Discord ou push no SafeBite).
