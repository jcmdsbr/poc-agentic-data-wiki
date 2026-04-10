# poc-agentic-data-wiki

> **Prova de conceito** — gerador automatizado de documentação de banco de dados a partir de DDL PostgreSQL, publicando páginas Markdown diretamente no **Azure DevOps Wiki** via agentes LLM locais (Ollama).

---

## Visão Geral

O pipeline transforma um script DDL PostgreSQL em páginas de wiki ricas em contexto semântico, sem enviar dados para APIs externas. Todo o processamento de LLM é feito localmente via Ollama.

```
DDL (arquivo ou stdin)
        │
┌───────▼───────────────────────────────────────────┐
│  ETAPA 0 — Parser DDL (Python, determinístico)    │
│  Extrai tabelas, colunas, constraints, índices,   │
│  sequences, funções, procedures, extensions,       │
│  grants e COMMENT ON. Mapeia callables → tabelas. │
└───────┬───────────────────────────────────────────┘
        ↓ ParsedDDL (dataclasses estruturados)
┌───────▼──────────────────────────────────────────┐
│  ETAPA 1 — Agente DBA Sênior (deepseek-r1)       │
│  Analisa uma tabela por vez e produz:             │
│  PURPOSE · COLS · RELS · IDX_NOTES               │
│  FUNC_NOTES · PATTERNS                           │
│  Também gera: página de Infraestrutura            │
└───────┬──────────────────────────────────────────┘
        ↓ Análise semântica por tabela (texto)
┌───────▼──────────────────────────────────────────┐
│  ETAPA 2 — Agente Tech Lead (hermes3:8b)         │
│  Input: contexto técnico + análise do DBA        │
│  Output: página Markdown completa e formatada    │
└───────┬──────────────────────────────────────────┘
        ↓ list[{name, content}]
┌───────▼──────────────────────────────────────────┐
│  ETAPA 3 — Publisher (Python, sem LLM)           │
│  AzureDevOpsWikiTool → PUT REST API              │
│  Cria página se nova; força sobrescrita (412→retry)│
└──────────────────────────────────────────────────┘
```

A resolução de dependências (funções ↔ tabelas) é feita em Python de forma determinística, eliminando alucinações comuns do LLM em arquivos DDL grandes.

---

## Estrutura do Projeto

```
poc-wiki-dados/
├── workflow.py                 # Orquestrador principal do pipeline
├── Dockerfile                  # Imagem python:3.12-slim (non-root)
├── requirements.txt            # Dependências pinadas
│
├── agents/
│   ├── _base.py                # Classe Agent + factory make_tool_agent
│   ├── dba.py                  # DBA Sênior (LCEL chain, deepseek-r1)
│   ├── developer.py            # Publisher determinístico (sem LLM)
│   └── tech_lead.py            # Tech Lead (LCEL chain, hermes3:8b)
│
├── helpers/
│   ├── ddl_parser.py           # Parser DDL regex (9 etapas)
│   ├── ddl_formatter.py        # Serializador de contexto para os prompts
│   ├── llm_factory.py          # Factory com _ResilientLLM (retry exponencial)
│   └── logging_config.py       # Logging + PipelineCallbackHandler
│
├── models/
│   ├── ddl.py                  # Dataclasses: Table, Column, Constraint, etc.
│   └── wiki.py                 # Pydantic WikiPageInput (normalização de chaves)
│
├── tools/
│   └── azure_devops_wiki.py    # AzureDevOpsWikiTool (BaseTool, Basic Auth + PAT)
│
└── scripts/
    └── scheduling_db.sql       # DDL de exemplo: sistema de agendamento médico
```

---

## Tecnologias

| Tecnologia | Versão | Uso |
|---|---|---|
| Python | 3.12 | Runtime |
| LangChain | `>=0.3,<1.0` | Orquestração dos agentes |
| LangChain-Ollama | `>=0.2,<1.0` | Provider `ChatOllama` |
| Ollama | externo | Servidor LLM local |
| deepseek-r1 | — | Análise semântica (DBA) |
| hermes3:8b | — | Geração de Markdown (Tech Lead) |
| requests | `>=2.31,<3.0` | Chamadas REST ao Azure DevOps |
| python-dotenv | `>=1.0.1,<2.0` | Carregamento do `.env` |
| Pydantic | (transitivo) | Validação `WikiPageInput` |

---

## Agentes

### DBA Sênior (`agents/dba.py`)
- **Modelo**: `deepseek-r1` (modelo de raciocínio)
- **Padrão**: LCEL chain — sem tool-calling, entrada/saída em texto
- **Entrada**: contexto de UMA tabela formatado por `ddl_formatter.py`
- **Saída**: documentação semântica com seções `PURPOSE`, `COLS`, `RELS`, `IDX_NOTES`, `FUNC_NOTES`, `PATTERNS`
- **Pós-processamento**: remove blocos `<think>…</think>` emitidos pelo deepseek-r1
- Variante: prompt separado para página de infraestrutura (extensions, funções globais, grants)

### Tech Lead (`agents/tech_lead.py`)
- **Modelo**: `hermes3:8b` (geração eficiente de Markdown)
- **Padrão**: LCEL chain — sem tool-calling
- **Entrada**: contexto técnico (parser) + análise semântica (DBA)
- **Saída**: página Markdown completa seguindo template rígido com seções: Colunas, Detalhes Técnicos, Constraints, Índices, Sequences, Functions, Procedures, Padrões, Observações
- **Pós-processamento**: remove wrappers ` ```markdown ``` ` que o modelo pode emitir

### Developer / Publisher (`agents/developer.py`)
- **Sem LLM** — Python determinístico
- Itera `pages_to_publish`, chama `AzureDevOpsWikiTool._run()` para cada página
- Retorna resumo: `✅ X publicadas, ❌ Y falhas`

---

## Pré-requisitos

- Python 3.12+
- [Ollama](https://ollama.ai) rodando localmente
- Modelos baixados:
  ```bash
  ollama pull deepseek-r1
  ollama pull hermes3:8b
  ```
- Conta no Azure DevOps com uma Wiki criada e um PAT com permissão de escrita

---

## Configuração

Crie um arquivo `.env` na raiz do projeto:

```env
# Azure DevOps (obrigatório)
AZURE_DEVOPS_ORG=minha-organizacao
AZURE_DEVOPS_PROJECT=meu-projeto
AZURE_DEVOPS_WIKI_IDENTIFIER=meu-wiki
AZURE_DEVOPS_PAT=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# Ollama (opcional)
OLLAMA_BASE_URL=http://localhost:11434
DBA_MODEL=deepseek-r1
TECH_LEAD_MODEL=hermes3:8b

# Retry exponencial (opcional)
LLM_MAX_RETRIES=5
LLM_RETRY_BASE_DELAY=2
LLM_RETRY_MAX_DELAY=30

# Log (opcional)
LOG_LEVEL=INFO
```

### Todas as variáveis disponíveis

| Variável | Obrigatória | Padrão | Descrição |
|---|---|---|---|
| `AZURE_DEVOPS_ORG` | ✔ | — | Nome da organização Azure DevOps |
| `AZURE_DEVOPS_PROJECT` | ✔ | — | Nome do projeto |
| `AZURE_DEVOPS_WIKI_IDENTIFIER` | ✔ | — | Identificador da wiki (nome ou GUID) |
| `AZURE_DEVOPS_PAT` | ✔ | — | Personal Access Token |
| `OLLAMA_BASE_URL` | — | `http://localhost:11434` | URL do servidor Ollama |
| `DBA_MODEL` | — | `deepseek-r1` | Modelo do agente DBA |
| `TECH_LEAD_MODEL` | — | `hermes3:8b` | Modelo do agente Tech Lead |
| `DEVELOPER_MODEL` | — | `hermes3:8b` | Modelo do agente Developer |
| `LLM_MAX_RETRIES` | — | `5` | Tentativas máximas por chamada LLM |
| `LLM_RETRY_BASE_DELAY` | — | `2` | Delay base (segundos) para backoff exponencial |
| `LLM_RETRY_MAX_DELAY` | — | `30` | Delay máximo (segundos) |
| `LOG_LEVEL` | — | `INFO` | Nível de log do Python |

---

## Como Executar

### Python direto

```bash
# Instalar dependências
pip install -r requirements.txt

# Executar com arquivo DDL
python workflow.py scripts/scheduling_db.sql

# Ou via stdin
cat scripts/scheduling_db.sql | python workflow.py
```

### Docker

```bash
# Build da imagem
docker build -t poc-wiki-dados .

# Executar (montar o DDL no container)
docker run --env-file .env \
  -v $(pwd)/scripts:/app/scripts \
  poc-wiki-dados scripts/scheduling_db.sql
```

---

## DDL de Exemplo

O arquivo `scripts/scheduling_db.sql` contém um dump completo **PostgreSQL 17.9** de um sistema de agendamento médico, com:

- **20 tabelas**: `patient`, `schedule`, `organization`, `insurance_plan`, `item`, `service_unit`, entre outras
- **Extensions**: `pg_trgm` (busca por similaridade) e `unaccent` (normalização de texto)
- **~30 funções e procedures**: `get_patient`, `sp_insert_schedule`, `normalize_string` (IMMUTABLE, usada em colunas GENERATED), etc.
- **Padrões avançados**:
  - Colunas `GENERATED ALWAYS AS (normalize_string(name)) STORED`
  - Campos `item_type_permission smallint` como **bitmask**
  - Colunas de auditoria `create_utc` / `update_utc` em UTC
  - Chaves de integração externa `external_id` (28 chars) e `external_uid` (UUID)
  - Índices GIN trigram para busca em nome normalizado

---

## Decisões de Design

| Decisão | Justificativa |
|---|---|
| Parser DDL em Python puro (regex, sem biblioteca SQL) | Controle total sobre o parsing; suporte a dollar-quoting PostgreSQL; sem dependências pesadas |
| Mapeamento callable→tabela feito em Python | Elimina alucinações do LLM em arquivos DDL grandes; determinístico e rastreável |
| `_ResilientLLM` como wrapper (não herda `BaseModel`) | Evita conflito de `__setattr__` do Pydantic com `AgentExecutor` do LangChain |
| Dois modelos separados (deepseek-r1 + hermes3:8b) | deepseek-r1 tem raciocínio profundo para análise; hermes3:8b é mais rápido para geração de texto |
| `If-Match: *` no Azure DevOps PUT | Força sobrescrita de páginas existentes sem precisar buscar o ETag atual |

---

## Estudos e Aprendizados

Este repositório documenta estudos sobre:

- **Agentes LLM com LangChain** (LCEL chains, callbacks, retry)
- **Execução local de LLMs** com Ollama (deepseek-r1, hermes3)
- **Integração com Azure DevOps Wiki** via REST API
- **Parsing determinístico de DDL PostgreSQL** com regex
- **Arquitetura de pipeline multi-agente** com separação de responsabilidades
- **Boas práticas de containerização** com Docker (non-root, imagem slim)

---

## Licença

Projeto de estudos pessoais — sem licença formal.
