"""
agents/tech_lead.py — Agente 2: Líder Técnico (Etapa 2 do pipeline).

Dois agentes com escopos distintos, ambos usando hermes3:8b via LCEL chain:
  • `tl_infra_agent` — gera página Markdown de infraestrutura (executado 1×)
  • `tl_agent`       — gera página Markdown de uma tabela (executado N× em loop)

Ver README.md → seção "Líder Técnico" para entradas, saídas e padrões de invocação.
"""

from __future__ import annotations
import logging
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from agents._base import Agent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts do tl_agent — escopo: UMA tabela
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
# Prompts do tl_infra_agent — escopo: infraestrutura transversal do banco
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
# Factories — criam instâncias de Agent prontas para uso
# ---------------------------------------------------------------------------

def create_tech_lead_agent(llm) -> Agent:
    """Cria o tl_agent: gera a página Markdown de UMA tabela (escopo: tabela).

    Usado no loop da Etapa 2b do workflow. A mesma instância é reutilizada
    para todas as tabelas — apenas os dados em _TASK_DESCRIPTION mudam
    a cada invocação (table_context + semantic_analysis).
    """
    prompt = ChatPromptTemplate.from_messages([
        ("system", _AGENT_BACKGROUND),
        ("human", "{input}"),
    ])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="Líder Técnico (hermes3:8b)", runner=chain)


def create_tech_lead_infra_agent(llm) -> Agent:
    """Cria o tl_infra_agent: gera a página Markdown de infraestrutura.

    Invocado apenas 1 vez por execução do pipeline (Etapa 2a do workflow).
    """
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
    """Executa o tl_agent para UMA tabela e retorna o Markdown da página.

    Chamado N vezes pelo workflow (uma por tabela). O Markdown gerado é
    acumulado em pages_to_publish e enviado para a Etapa 3 (publicador).

    O hermes3 às vezes insiste em emitir blocos ```markdown; eles são
    removidos para garantir Markdown puro na wiki.
    """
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
    """Executa o tl_infra_agent e retorna o Markdown da página de infraestrutura.

    Chamado 1 vez pelo workflow (Etapa 2a). O Markdown gerado é adicionado
    como primeira entrada em pages_to_publish antes das páginas de tabela.
    """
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