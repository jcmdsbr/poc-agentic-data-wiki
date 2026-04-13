"""
agents/tech_lead.py — Agente 2: Líder Técnico.

Modelo:  hermes3:8b via Ollama
Padrão:  LCEL (sem tool-calling)
Entrada: Contexto técnico de UMA tabela + análise semântica do DBA
Saída:   Markdown completo de UMA página wiki

Processa UMA tabela por vez (orquestrado pelo workflow.py).
"""

from __future__ import annotations
import logging
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from agents._base import Agent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompt para página de tabela
# ---------------------------------------------------------------------------

_AGENT_BACKGROUND = """\
Você é um Líder Técnico. Gere UMA página Markdown para wiki documentando uma tabela.

Você receberá:
1. CONTEXTO TÉCNICO: colunas, tipos, constraints, índices, sequences, functions, procedures
2. ANÁLISE SEMÂNTICA: significado de negócio de cada campo, produzido por um DBA Sênior

Combine os dois para gerar Markdown COMPLETO como um dicionário de tabela profissional \
(similar ao Object Explorer do SQL Server Management Studio).

TEMPLATE DA PÁGINA (siga esta estrutura):

# <nome_da_tabela>

> **Propósito:** <propósito extraído da análise semântica>

## Colunas

| Coluna | Tipo | PK | FK | NOT NULL | Default | Descrição |
|--------|------|----|----|----------|---------|-----------|
| <col> | <tipo completo> | ✔/— | <ref> ou — | ✔/— | <val> ou — | <desc semântica> |

## Detalhes Técnicos

- **<coluna>**: <detalhe técnico do DBA — precisão, limites, implicações>

## Constraints

| Nome | Tipo | Definição |
|------|------|-----------|
| <nome> | PRIMARY KEY / FOREIGN KEY / CHECK / UNIQUE | <detalhe> |

## Índices

| Índice | Tipo | Colunas | Único | Condição | Finalidade |
|--------|------|---------|-------|----------|-----------|
| <nome> | BTREE/GIN | <cols> | ✔/— | <WHERE ou —> | <para que serve> |

## Sequences

| Sequence | Coluna | Start | Increment | Cache |
|----------|--------|-------|-----------|-------|
| <nome> | <coluna> | <start> | <inc> | <cache> |

## Functions

| Função | Retorno | Linguagem | Descrição |
|--------|---------|-----------|-----------|
| <nome>(<params>) | <ret> | <lang> | <o que faz com esta tabela> |

## Procedures

| Procedure | Parâmetros | Linguagem | Descrição |
|-----------|-----------|-----------|-----------|
| <nome> | <params> | <lang> | <o que faz> |

## Padrões Identificados

<bullet list com padrões: auditoria, soft-delete, bitmask, etc.>

## Observações

<notas técnicas e recomendações>

REGRAS:
- OMITA seções inteiras se não houver dados (sem Procedures? Não gere a seção).
- Na tabela de Colunas: use ✔ para Sim e — para Não/vazio.
- Toda descrição deve vir da análise semântica do DBA, NÃO invente.
- NÃO use blocos de código (``` ou ```markdown).
- NÃO adicione introdução ou conclusão. Comece direto com "# <nome>".
- Emita Markdown PURO.\
"""

_TASK_DESCRIPTION = """\
Gere a página Markdown wiki para a tabela abaixo.

=== CONTEXTO TÉCNICO (dados do parser) ===
{table_context}
===========================================

=== ANÁLISE SEMÂNTICA (do DBA Sênior) ===
{semantic_analysis}
=========================================\
"""

# ---------------------------------------------------------------------------
# Prompt para página de infraestrutura
# ---------------------------------------------------------------------------

_INFRA_AGENT_BACKGROUND = """\
Você é um Líder Técnico. Gere UMA página Markdown documentando a infraestrutura \
do banco PostgreSQL (extensões, funções globais, grants).

TEMPLATE:

# Infraestrutura do Banco

## Extensões

| Extensão | Schema | Descrição |
|----------|--------|-----------|
| <nome> | <schema> | <descrição detalhada> |

## Funções Globais

| Função | Linguagem | Descrição |
|--------|-----------|-----------|
| <nome>(<params>) | <lang> | <o que faz> |

## Permissões

<Resumo das permissões configuradas>

REGRAS:
- OMITA seções vazias.
- NÃO use blocos de código.
- Comece direto com "# Infraestrutura do Banco".\
"""

_INFRA_TASK_DESCRIPTION = """\
Gere a página Markdown de infraestrutura.

=== CONTEXTO TÉCNICO ===
{infra_context}
========================

=== ANÁLISE DO DBA ===
{infra_analysis}
======================\
"""

# ---------------------------------------------------------------------------
# Factory e executores
# ---------------------------------------------------------------------------

def create_tech_lead_agent(llm) -> Agent:
    """Cria o agente Tech Lead para gerar página de UMA tabela."""
    prompt = ChatPromptTemplate.from_messages([
        ("system", _AGENT_BACKGROUND),
        ("human", "{input}"),
    ])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="Líder Técnico (hermes3:8b)", runner=chain)


def create_tech_lead_infra_agent(llm) -> Agent:
    """Cria o agente Tech Lead para gerar página de infraestrutura."""
    prompt = ChatPromptTemplate.from_messages([
        ("system", _INFRA_AGENT_BACKGROUND),
        ("human", "{input}"),
    ])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="Líder Técnico — Infra (hermes3:8b)", runner=chain)


def executar_tech_lead_tabela(
    agent: Agent,
    table_context: str,
    semantic_analysis: str,
    callbacks: list | None = None,
) -> str:
    """Gera markdown de UMA tabela combinando contexto técnico + análise semântica."""
    raw = agent.invoke(
        {"input": _TASK_DESCRIPTION.format(
            table_context=table_context,
            semantic_analysis=semantic_analysis,
        )},
        callbacks=callbacks,
    )
    if not raw.strip():
        logger.error("Líder Técnico retornou resposta vazia.")
        return ""
    # Limpa blocos de código caso o modelo insista
    raw = raw.replace("```markdown", "").replace("```", "")
    return raw.strip()


def executar_tech_lead_infra(
    agent: Agent,
    infra_context: str,
    infra_analysis: str,
    callbacks: list | None = None,
) -> str:
    """Gera markdown da página de infraestrutura."""
    raw = agent.invoke(
        {"input": _INFRA_TASK_DESCRIPTION.format(
            infra_context=infra_context,
            infra_analysis=infra_analysis,
        )},
        callbacks=callbacks,
    )
    if not raw.strip():
        logger.error("Líder Técnico (infra) retornou resposta vazia.")
        return ""
    raw = raw.replace("```markdown", "").replace("```", "")
    return raw.strip()