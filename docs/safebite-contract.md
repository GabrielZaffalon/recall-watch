# Contrato da API SafeBite: `POST /recalls`

Este documento define o endpoint que o **Recall Watch** chama para alimentar o SafeBite.
O endpoint ainda não existe; ele deve ser implementado no backend do SafeBite
(Node/Express/PostgreSQL) seguindo este contrato.

## Visão geral

| Item | Valor |
|---|---|
| Método e caminho | `POST {SAFEBITE_API_URL}/recalls` |
| Autenticação | `Authorization: Bearer {SAFEBITE_API_TOKEN}` |
| Corpo | JSON (`Content-Type: application/json`), **um recall por requisição** |
| Idempotência | pela chave `recallNumber` (upsert) |

O Recall Watch chama o endpoint:
- para cada recall relevante da janela que **ainda não** foi aceito pelo SafeBite;
- para cada recall que **mudou de status** (ex.: `Ongoing` → `Terminated`);
- para todos os recalls da janela quando rodado com `--force` (modo demo).

Por isso o endpoint **precisa ser idempotente**: receber o mesmo `recallNumber` várias
vezes não pode criar duplicatas.

## Payload

```json
{
  "recallNumber": "H-0176-2027",
  "source": "openFDA",
  "firm": "FORTUNA MARKETING, INC",
  "product": "ZestiGreens Broccoli Seeds for Sprouting & Microgreens; 8 OZ",
  "reason": "Broccoli seeds potentially contaminated with Salmonella",
  "classification": "Class I",
  "severity": "crítico",
  "allergens": [],
  "contaminants": ["Salmonella"],
  "status": "Ongoing",
  "reportDate": "2026-11-11",
  "initiationDate": "2026-10-20",
  "terminationDate": null,
  "distribution": "Nationwide",
  "state": "CA"
}
```

| Campo | Tipo | Obrigatório | Observação |
|---|---|---|---|
| `recallNumber` | string | sim | Chave única (ex.: `F-0123-2027`). Usar como chave do upsert. |
| `source` | string | sim | Sempre `"openFDA"` por enquanto (no futuro: `"anvisa"`). |
| `firm` | string | sim | Empresa responsável. |
| `product` | string | sim | Descrição do produto (texto livre, pode ser longo). |
| `reason` | string | sim | Motivo do recall (texto livre). |
| `classification` | string | sim | Valor bruto da FDA: `Class I`, `Class II`, `Class III` ou `Not Yet Classified`. **Campo canônico** para regras. |
| `severity` | string | sim | Rótulo em português derivado da classificação: `crítico`, `moderado`, `baixo`, `indefinido`. Para exibição. |
| `allergens` | string[] | sim | Rótulos em português (ex.: `["Leite", "Soja"]`). Pode ser vazio. |
| `contaminants` | string[] | sim | Rótulos (ex.: `["Listeria"]`). Pode ser vazio. |
| `status` | string | sim | `Ongoing`, `Completed` ou `Terminated`. |
| `reportDate` | string \| null | não | Data ISO `AAAA-MM-DD`. |
| `initiationDate` | string \| null | não | Data ISO. |
| `terminationDate` | string \| null | não | Data ISO; `null` enquanto não encerrado. |
| `distribution` | string | não | Padrão de distribuição (texto livre). |
| `state` | string | não | UF/estado da empresa nos EUA. |

Pelo menos um entre `allergens` e `contaminants` vem preenchido (o Recall Watch só
envia recalls relevantes).

## Respostas esperadas

| Código | Quando | O que o Recall Watch faz |
|---|---|---|
| `201 Created` | `recallNumber` novo, registro criado | marca como enviado |
| `200 OK` | `recallNumber` já existia; registro atualizado (ou idêntico) | marca como enviado |
| `400 Bad Request` | payload inválido (campo obrigatório ausente, tipo errado) | registra erro, **não repete**, segue para o próximo recall |
| `401 Unauthorized` | token ausente ou inválido | registra erro, não repete |
| `403 Forbidden` | token válido sem permissão de escrita | registra erro, não repete |
| `429 Too Many Requests` | rate limit (pode enviar `Retry-After` em segundos) | **repete** com backoff, respeitando `Retry-After` |
| `5xx` | erro interno / indisponível | **repete** até 3 vezes; se persistir, para os envios desta execução e tenta de novo na próxima |

Corpo de erro sugerido (qualquer 4xx/5xx):

```json
{ "error": { "code": "VALIDATION_ERROR", "message": "recallNumber é obrigatório" } }
```

Corpo de sucesso sugerido (opcional, o Recall Watch não lê):

```json
{ "id": 42, "recallNumber": "H-0176-2027", "created": true }
```

## Regras de idempotência (lado SafeBite)

- Upsert por `recallNumber`. No PostgreSQL, por exemplo:
  `INSERT ... ON CONFLICT (recall_number) DO UPDATE SET status = EXCLUDED.status, ...`
- Atualizar `status`, `terminationDate` e demais campos com os valores mais recentes.
- Se o status mudou, o SafeBite pode disparar o alerta na extensão (ver roadmap).

## Sugestão de tabela (PostgreSQL)

```sql
CREATE TABLE recalls (
  id               SERIAL PRIMARY KEY,
  recall_number    TEXT UNIQUE NOT NULL,
  source           TEXT NOT NULL,
  firm             TEXT NOT NULL,
  product          TEXT NOT NULL,
  reason           TEXT NOT NULL,
  classification   TEXT NOT NULL,
  severity         TEXT NOT NULL,
  allergens        TEXT[] NOT NULL DEFAULT '{}',
  contaminants     TEXT[] NOT NULL DEFAULT '{}',
  status           TEXT NOT NULL,
  report_date      DATE,
  initiation_date  DATE,
  termination_date DATE,
  distribution     TEXT,
  state            TEXT,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

## Segurança

- O token (`SAFEBITE_API_TOKEN`) fica só no `.env` do Recall Watch e nas variáveis de
  ambiente do SafeBite. Gere um valor aleatório longo (ex.: `openssl rand -hex 32`).
- Use HTTPS em produção; o token trafega no header.
- O SafeBite deve validar e limitar o tamanho dos campos de texto (vêm de fonte externa).
