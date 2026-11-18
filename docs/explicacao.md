# Roteiro de explicação do Recall Watch

Guia de estudo para a apresentação e a arguição: o caminho dos dados, o papel de cada
arquivo, onde cada requisito está atendido e as perguntas prováveis.

---

## 1. O caminho dos dados de ponta a ponta

Vamos seguir o que acontece quando rodo `python -m recall_watch run`:

1. **`recall_watch/__main__.py`** chama `main()`.
2. **`main.py` → `main()`**:
   - configura o stdout/stderr em UTF-8;
   - lê os argumentos com `argparse`;
   - carrega a configuração (`load_settings`);
   - liga o logging;
   - chama `comando_run`, que chama `pipeline.run_once`.
3. **`pipeline.py` → `run_once()`**: é o coração do programa.
   1. Calcula a janela de datas: hoje menos `LOOKBACK_DAYS`.
   2. Abre o banco (`Storage`) e cria o `Processador`, que compila os regex do `config.yaml`.
   3. Cria o `DiscordClient`. Se faltar token, o erro vai para a lista `erros` e o programa continua.
   4. **Coleta:** `OpenFDAClient.buscar_por_report_date` e `buscar_por_termination_date`.
      Cada chamada passa por `http_utils.request_with_retry`, que cuida do timeout e do retry.
   5. **Processa:** `Processador.processar` transforma o JSON em uma lista de `Recall`
      relevantes (normaliza, detecta, deduplica, filtra).
   6. **Classifica:** `classificar` consulta o banco e separa os **novos** das
      **mudanças de status**.
   7. **Ordena e resume:**
      - `ordenar_por_severidade` coloca os críticos primeiro;
      - `montar_resumo` conta por severidade e por alérgeno.
   8. **Saídas:**
      - salva os novos no banco;
      - monta o texto (`formatter.formatar_resumo`) e envia ao Discord;
      - **só depois do envio confirmado** marca `alertado_em` no banco;
      - em seguida envia ao SafeBite, se configurado.
   9. **Fechamento:**
      - se houve qualquer erro, manda o alerta de erro no Discord;
      - grava a execução na tabela `execucoes`;
      - devolve `True` ou `False`, que vira o código de saída 0 ou 1.

**Frase de resumo para a apresentação:** *"O agendador ou a CLI dispara o pipeline. Ele busca
o JSON no openFDA, transforma em objetos `Recall`, filtra por alérgenos usando regras do
YAML, compara com o SQLite para saber o que é novo e manda um resumo para o Discord pela API
do bot. Cada integração tem o próprio try/except, então uma falha vira alerta e não derruba
o resto."*

---

## 2. Papel de cada arquivo

| Arquivo | O que faz | Funções principais |
|---|---|---|
| `recall_watch/main.py` | CLI e logging; agendador | `main`, `criar_parser`, `comando_run`, `comando_schedule`, `comando_history`, `configurar_logging` |
| `recall_watch/pipeline.py` | orquestra uma execução, isola falhas | `run_once`, `classificar`, `_enviar_discord`, `_enviar_safebite`, `_montar_mensagem` |
| `recall_watch/config.py` | lê `.env` + `config.yaml`, valida | `load_settings`, `Settings`, `ConfigError` |
| `recall_watch/http_utils.py` | chamada HTTP com timeout, retry e backoff | `request_with_retry`, `_tempo_de_espera`, `HttpError` |
| `recall_watch/clients/openfda.py` | coleta paginada; 404 → vazio | `OpenFDAClient._buscar` |
| `recall_watch/clients/discord.py` | envio pelo bot | `DiscordClient.enviar` |
| `recall_watch/clients/safebite.py` | envio opcional | `SafeBiteClient.enviar_recall`, `montar_payload` |
| `recall_watch/models.py` | formatos internos | `Recall`, `MudancaStatus`, `ResumoExecucao` |
| `recall_watch/processing.py` | validação, transformação, filtro, agregação | `Processador.normalizar`, `processar`, `compilar_padroes`, `montar_resumo` |
| `recall_watch/formatter.py` | texto do Discord | `formatar_resumo`, `escapar`, `formatar_erro` |
| `recall_watch/storage.py` | SQLite | `Storage.salvar` (upsert), `buscar`, `marcar_alertados`, `registrar_execucao` |
| `config.yaml` | regras de negócio (não secretas) | alérgenos, contaminantes, severidade, limites |
| `.env.example` | modelo de todas as variáveis | — |
| `tests/` | 55 testes com HTTP simulado | `test_pipeline.py` cobre os cenários de ponta a ponta |
| `Dockerfile` / `docker-compose.yml` | container com o agendador e volume do banco | — |

---

## 3. Onde cada requisito está atendido

| # | Requisito | Onde |
|---|---|---|
| 1 | **Motor em Python** | Todo o pacote `recall_watch/`. Ponto de entrada: `main.py → main()`. |
| 2 | **≥ 2 integrações de rede** | openFDA: `clients/openfda.py → OpenFDAClient._buscar` (GET HTTPS). Discord: `clients/discord.py → DiscordClient.enviar` (POST HTTPS). SafeBite: `clients/safebite.py → enviar_recall` (opcional). Mais o SQLite em `storage.py`. |
| 3 | **Dados estruturados** | JSON: `processing.py → Processador.normalizar` (validação e transformação), `processar` (filtro e dedup), `montar_resumo` (agregação), `ordenar_por_severidade`. YAML: `config.py → load_settings` lê o `config.yaml`; `compilar_padroes` transforma as regras em regex. Condicionais: `classificar` (novo × mudança × ignorar) e `_montar_mensagem` (resumo × sem novidades × nada). |
| 4 | **Credenciais seguras** | `config.py → load_settings` usa `os.getenv` + `load_dotenv`. `.env` no `.gitignore` e no `.dockerignore`. `.env.example` sem valores reais. Token do Discord no header (`discord.py → __init__`). Bearer do SafeBite (`safebite.py → enviar_recall`). A `api_key` do openFDA não aparece nos logs: `main.py → configurar_logging` silencia o httpx e `http_utils._url_sem_query` limpa a query das mensagens de erro. |
| 5 | **Gatilho + ação verificável** | Agendado: `main.py → comando_schedule` (`schedule.every().day.at(RUN_AT)`). Manual: `main.py → comando_run` (`run`, `--force`, `--lookback`, `--dry-run`). Saída verificável: mensagem no Discord + linha na tabela `execucoes` (`storage.registrar_execucao`), visível com `history`. |
| 6 | **Erros e resiliência** | Timeout em todo `httpx.Client(timeout=...)`. Retry/backoff: `http_utils.request_with_retry` (5xx, 429 com `Retry-After`, erros de conexão; sem retry em 4xx). Isolamento: `pipeline.run_once`, um `try/except` por integração. Alerta de erro: `formatter.formatar_erro` + `_enviar_discord`. Nada silencioso: `logging` com níveis INFO/WARNING/ERROR, execução gravada com `sucesso=0`, código de saída 1. Recuperação: `alertado_em` e `safebite_em` só são gravados após o sucesso, então o que falhou é reenviado na próxima execução. |

---

## 4. Decisões que vale a pena saber justificar

- **Por que duas consultas ao openFDA?** Um recall de 2017 pode ser encerrado hoje sem que o
  `report_date` mude. Só a consulta por `termination_date` enxerga essa mudança. Recalls
  antigos que nunca acompanhamos são ignorados (`classificar`).
- **Por que 404 vira lista vazia?** É o comportamento real da API ("No matches found!"),
  verificado antes de implementar. Só o 404 com `code == "NOT_FOUND"` é tratado assim;
  qualquer outro 404 é erro.
- **Por que `LOOKBACK_DAYS=14`?** O openFDA atualiza uma vez por semana. Duas semanas de
  janela garantem que nenhuma atualização escape, e a deduplicação impede alertas repetidos.
- **Por que buscar só no motivo, e não na descrição?** Um "Milk Chocolate" recolhido por
  Salmonella seria marcado como "Leite" por engano. Para mudar, basta editar `campos_busca`
  no YAML.
- **Por que regex com `\b`?** Para "egg" não casar com "eggplant", nem "nut" com
  "nutrients" ou "peanut".
- **Por que `allowed_mentions: {"parse": []}`?** O texto vem de fonte externa. Isso impede
  que um "@everyone" num motivo de recall notifique o servidor inteiro.
- **Por que o limite de 1900 caracteres e não 2000?** Margem de segurança, porque emojis
  podem contar como 2 caracteres para o Discord.
- **Por que não usar tenacity/APScheduler?** Um loop `for` e a lib `schedule` fazem o
  necessário em poucas linhas que eu consigo explicar.

---

## 5. Perguntas prováveis de arguição

**1. O que acontece se o openFDA estiver fora do ar?**
O `request_with_retry` tenta 3 vezes, esperando 1s e depois 2s. Se continuar falhando,
levanta `HttpError`. O `run_once` captura, manda "falha na execução" no Discord, grava a
execução com `sucesso=0` e o programa sai com código 1. O agendador continua vivo para o
dia seguinte.

**2. E se o Discord falhar? O alerta se perde?**
Não. Os recalls novos são salvos com `alertado_em = NULL` antes do envio, e o
`marcar_alertados` só roda se o envio der certo. Na próxima execução eles continuam "novos"
e são enviados de novo. Há um teste para isso: `test_falha_no_discord_mantem_recall_pendente`.

**3. Por que não repetir em erro 4xx?**
Um 4xx significa que o pedido está errado (token inválido, payload ruim). Repetir dá o
mesmo resultado e só gasta tempo e limite da API. A exceção é o 429 (rate limit): ele é
temporário, então repetimos respeitando o `Retry-After`.

**4. Onde estão as credenciais e como você garante que não vazam?**
Só no `.env`, que está no `.gitignore` e no `.dockerignore`. O código lê com `os.getenv`.
O token do Discord vai no header, nunca na URL. A `api_key` do openFDA vai na query, por
isso silenciei o log do httpx e removo a query das mensagens de erro.

**5. Como funciona a deduplicação?**
A chave primária da tabela `recalls` é o `recall_number`. Antes de alertar,
`classificar` faz `storage.buscar(numero)`:
- não existe, ou ainda não foi alertado → **novo**;
- já foi alertado e o status mudou → **mudança**;
- caso contrário → ignora.

O `salvar` é um upsert (`ON CONFLICT DO UPDATE`), então nunca duplica.

**6. Qual o processamento sobre o JSON, já que não é só um repasse?**
- **Validação:** descarta registro sem `recall_number`, o que acontece na API real.
- **Transformação:** JSON vira `Recall`, e as datas `AAAAMMDD` viram ISO.
- **Enriquecimento:** detecta alérgenos por regex vindos do YAML e mapeia a severidade.
- **Filtro:** só os relevantes passam.
- **Agregação:** contagem por severidade e por alérgeno.
- **Ordenação:** críticos primeiro.

**7. Como trocar o SQLite por PostgreSQL?**
Todo o SQL está na classe `Storage`. Bastaria criar uma classe com os mesmos métodos usando
`psycopg`, trocando `?` por `%s`. O pipeline não muda.

**8. Por que o `--force` existe? Isso não quebra a deduplicação?**
É o modo demo: trata tudo da janela como novo para garantir um alerta ao vivo. Ele não apaga
nada do banco; só ignora o `alertado_em` naquela execução. Fica registrado na coluna
`forcada` da tabela `execucoes`.

---

## 6. Ajustes ao vivo que o professor pode pedir

| Pedido | Onde mexer |
|---|---|
| "Adicione o alérgeno mostarda" | `config.yaml` → em `alergenos`, nova linha `Mostarda: [mustard]` |
| "Procure também na descrição do produto" | `config.yaml` → `campos_busca`, adicionar `product_description` |
| "Mostre só 5 recalls na mensagem" | `config.yaml` → `discord.max_itens: 5` |
| "Não mande nada quando não houver novidade" | `config.yaml` → `discord.avisar_sem_novidades: false` |
| "Mude o horário para 7h30" | `.env` → `RUN_AT=07:30` |
| "Aumente o número de tentativas" | `http_utils.py` → `MAX_TENTATIVAS` |
| "Mude o emoji/ordem da severidade" | `formatter.py` → `EMOJI_SEVERIDADE`; ordem no `config.yaml` → `severidade` |
| "Mostre o que seria enviado sem enviar" | `python -m recall_watch run --dry-run` |

## 7. Roteiro da live demo (2 min)

1. Mostrar o `.env.example` e o `config.yaml` (10s).
2. `python -m recall_watch run --force --lookback 30`: os logs aparecem no terminal (30s).
3. Abrir o Discord e mostrar o alerta, com os críticos primeiro (30s).
4. `python -m recall_watch run`: chega "nenhum recall novo", provando a deduplicação (20s).
5. `python -m recall_watch history`: mostra as execuções gravadas no banco (20s).
6. (Se der tempo) colocar um token inválido no `.env` e rodar: aparece o erro 401 tratado,
   sem retry, com log ERROR e código de saída 1.
