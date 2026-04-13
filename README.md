# poc-agentic-data-wiki

> **Prova de conceito** — gerador automatizado de documentação de banco de dados a partir de DDL PostgreSQL, publicando páginas Markdown diretamente no **Azure DevOps Wiki** via agentes LLM locais (Ollama).

---

## Visão Geral

O pipeline transforma um script DDL PostgreSQL em páginas de wiki ricas em contexto semântico, sem enviar dados para APIs externas. Todo o processamento de LLM é feito localmente via Ollama.

```
DDL (arquivo ou stdin)
        │
┌───────▼───────────────────────────────────────────────────────┐
│  ETAPA 0 — Parser DDL  (Python, determinístico, sem LLM)      │
│  Extrai tabelas, colunas, constraints, índices, sequences,    │
│  funções, procedures, extensions, grants, COMMENT ON.         │
│  Mapeia callables → tabelas deterministicamente.              │
│  Saída: ParsedDDL (dataclasses estruturados)                  │
└───────┬───────────────────────────────────────────────────────┘
        │ ParsedDDL
┌───────▼───────────────────────────────────────────────────────┐
│  ETAPA 1 — DBA Sênior  (deepseek-r1 via Ollama)               │
│                                                               │
│  ① dba_infra_agent  — executado 1x                           │
│     Entrada: extensões + funções globais + grants             │
│     Saída:   infra_analysis (análise da infraestrutura)       │
│                                                               │
│  ② dba_agent  — executado N× (uma vez por tabela, em loop)   │
│     Entrada: contexto isolado de 1 tabela                     │
│     Saída:   semantic_analysis com PURPOSE / COLS / RELS /    │
│              IDX_NOTES / FUNC_NOTES / PATTERNS                │
└───────┬───────────────────────────────────────────────────────┘
        │ análises semânticas
┌───────▼───────────────────────────────────────────────────────┐
│  ETAPA 2 — Líder Técnico  (hermes3:8b via Ollama)             │
│                                                               │
│  ① tl_infra_agent  — executado 1x                            │
│     Entrada: infra_context (parser) + infra_analysis (DBA)    │
│     Saída:   Markdown da página "Infraestrutura-do-Banco"     │
│                                                               │
│  ② tl_agent  — executado N× (uma vez por tabela, em loop)    │
│     Entrada: table_context (parser) + semantic_analysis (DBA) │
│     Saída:   Markdown completo da página da tabela            │
│              (Colunas · Constraints · Índices · Functions...  │
└───────┬───────────────────────────────────────────────────────┘
        │ pages_to_publish  list[{name, content}]
┌───────▼───────────────────────────────────────────────────────┐
│  ETAPA 3 — Publicador  (Python, sem LLM)                      │
│  Itera pages_to_publish → AzureDevOpsWikiTool → PUT REST API  │
│  Cria página se nova; força sobrescrita via If-Match: *.      │
└───────────────────────────────────────────────────────────────┘
```

### Por que dois agentes por papel?

Cada etapa LLM (DBA e Tech Lead) usa **dois agentes com escopos distintos**: um para a infraestrutura transversal do banco (extensões, funções globais, grants) e outro para processar as tabelas individualmente em loop. Isso evita misturar dois contextos completamente diferentes no mesmo prompt e permite que cada agente tenha seu próprio `_AGENT_BACKGROUND` e `_TASK_DESCRIPTION` ajustados para o escopo.

### Por que o parser Python e não o LLM?

DDLs reais podem ter 60K+ caracteres. Entregar o DDL inteiro ao LLM gera alucinações e perde contexto (especialmente entre funções e as tabelas que elas referenciam). O parser extrai e isola o contexto de cada tabela deterministicamente — o LLM recebe apenas o fragmento relevante para a tarefa em mãos.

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

Cada papel LLM é implementado com **dois agentes especializados**: um para infraestrutura (executado 1×) e outro para tabelas (executado N×). Todos os agentes usam LCEL chain (`prompt | llm | StrOutputParser()`) sem tool-calling.

### DBA Sênior (`agents/dba.py`) — Etapa 1

Modelo: `deepseek-r1` | Padrão: LCEL chain | Pós-proc: remove blocos `<think>…</think>`

| Agente | Função | Invocações | Entrada | Saída |
|---|---|---|---|---|
| `dba_infra_agent` | Analisa infraestrutura do banco | 1× por execução | Extensões + funções globais + grants | `infra_analysis` (texto estruturado) |
| `dba_agent` | Analisa uma tabela | N× (loop) | Contexto isolado da tabela | `semantic_analysis` com PURPOSE / COLS / RELS / IDX_NOTES / FUNC_NOTES / PATTERNS |

### Líder Técnico (`agents/tech_lead.py`) — Etapa 2

Modelo: `hermes3:8b` | Padrão: LCEL chain | Pós-proc: remove wrappers ` ```markdown ``` `

| Agente | Função | Invocações | Entrada | Saída |
|---|---|---|---|---|
| `tl_infra_agent` | Gera página de infraestrutura | 1× por execução | `infra_context` + `infra_analysis` | Markdown da página "Infraestrutura-do-Banco" |
| `tl_agent` | Gera página de uma tabela | N× (loop) | `table_context` + `semantic_analysis` | Markdown completo da tabela (Colunas · Constraints · Índices · Sequences · Functions · Padrões) |

### Publicador (`agents/developer.py`) — Etapa 3

Sem LLM — Python determinístico. Itera `pages_to_publish` e chama `AzureDevOpsWikiTool._run()` para cada página. Retorna resumo: `✅ X publicadas, ❌ Y falhas`.

### Primitivo Base (`agents/_base.py`)

A classe `Agent` é um wrapper fino que unifica a interface de invocação para dois padrões internos:

| Padrão | Quando usar | Retorna |
|---|---|---|
| LCEL chain | Agentes sem tools (DBA, Tech Lead) | `str` diretamente via `StrOutputParser` |
| `AgentExecutor` | Agentes com tool-calling (futuro) | `dict["output"]` → normalizado para `str` |

A factory `make_tool_agent` elimina o boilerplate de montar prompt + `AgentExecutor` para agentes com tools.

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
