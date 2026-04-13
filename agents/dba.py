"""
agents/dba.py — Agente 1: DBA PostgreSQL Sênior.

Modelo:  deepseek-r1 via Ollama
Padrão:  LCEL (sem tool-calling)
Entrada: Contexto pré-parseado de UMA tabela (colunas, constraints, indexes,
         functions, procedures — já extraídos pelo ddl_parser.py)
Saída:   Documentação semântica daquela tabela em formato estruturado

O DBA recebe contexto já segmentado por tabela, eliminando a necessidade
de cross-referenciar um DDL de 60K+ chars. O parser Python faz esse
trabalho de forma determinística.
"""

from __future__ import annotations
import logging
import re
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from agents._base import Agent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompt para análise de UMA tabela
# ---------------------------------------------------------------------------

_AGENT_BACKGROUND = """\
Você é um DBA PostgreSQL Sênior. Responda SEMPRE em português brasileiro.

Você receberá o contexto técnico COMPLETO de UMA tabela PostgreSQL, incluindo:
colunas, tipos, constraints, índices, sequences, functions e procedures associadas.

Sua tarefa: produzir a documentação SEMÂNTICA dessa tabela — explicar o SIGNIFICADO \
de negócio de cada elemento, não apenas repetir o que está escrito.

FORMATO OBRIGATÓRIO (emita SOMENTE isto, sem texto antes ou depois):

PURPOSE: <1-2 frases sobre o papel da tabela no domínio de negócio>
COLS:
  <coluna>:
    desc: <significado de negócio — o que esse dado representa>
    detail: <detalhes técnicos relevantes: precisão, limites, implicações>
RELS:
  <para cada FK: cardinalidade (1:N, N:M), semântica do relacionamento>
IDX_NOTES:
  <para cada índice: por que existe, que tipo de consulta otimiza>
FUNC_NOTES:
  <para cada function/procedure: o que faz no negócio, quando é chamada>
PATTERNS:
  <padrões identificados: auditoria (create_utc/update_utc), soft-delete, \
bitmask permissions, surrogate keys, computed columns, etc.>

REGRAS:
- NÃO repita tipos/constraints — os dados técnicos já estão no contexto.
- FOQUE no significado de negócio e nas implicações.
- Omita seções vazias.
- Para GENERATED columns: explique a expressão e por que é computada.
- Para CHECK: explique os valores permitidos e seu significado.
- Para bitmask (item_type_permission & ...): explique o pattern de permissão.
- Para campos como external_id, external_uid: explique integração externa.\
"""

_TASK_DESCRIPTION = """\
Analise esta tabela PostgreSQL e produza a documentação semântica. \
Foque no SIGNIFICADO DE NEGÓCIO, não repita os dados técnicos.

=== CONTEXTO DA TABELA ===
{table_context}
==========================\
"""

# ---------------------------------------------------------------------------
# Prompt para infraestrutura
# ---------------------------------------------------------------------------

_INFRA_AGENT_BACKGROUND = """\
Você é um DBA PostgreSQL Sênior. Responda SEMPRE em português brasileiro.

Você receberá informações sobre extensões, funções utilitárias globais e grants \
de um banco PostgreSQL. Documente cada item explicando:
- O que é e para que serve
- Por que foi instalado/criado
- Como impacta o funcionamento do banco

FORMATO OBRIGATÓRIO:
EXTENSIONS:
  <nome>: <descrição detalhada — o que faz, para que serve, impacto>
GLOBAL_FUNCTIONS:
  <nome>: <o que faz, por que existe, onde é usada>
GRANTS:
  <resumo das permissões configuradas e suas implicações>

REGRAS: Emita SOMENTE o formato acima. Sem texto livre.\
"""

_INFRA_TASK_DESCRIPTION = """\
Documente a infraestrutura deste banco PostgreSQL.

=== CONTEXTO ===
{infra_context}
================\
"""

# ---------------------------------------------------------------------------
# Factory e executor
# ---------------------------------------------------------------------------

def create_dba_agent(llm) -> Agent:
    """Cria o agente DBA usando LCEL (sem tools)."""
    prompt = ChatPromptTemplate.from_messages([
        ("system", _AGENT_BACKGROUND),
        ("human", "{input}"),
    ])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="DBA Sênior (deepseek-r1)", runner=chain)


def create_dba_infra_agent(llm) -> Agent:
    """Cria um agente DBA específico para documentar infraestrutura."""
    prompt = ChatPromptTemplate.from_messages([
        ("system", _INFRA_AGENT_BACKGROUND),
        ("human", "{input}"),
    ])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="DBA Sênior — Infra (deepseek-r1)", runner=chain)


def executar_dba_tabela(
    agent: Agent,
    table_context: str,
    callbacks: list | None = None,
) -> str:
    """Executa o DBA para UMA tabela e retorna documentação semântica limpa."""
    raw = agent.invoke(
        {"input": _TASK_DESCRIPTION.format(table_context=table_context)},
        callbacks=callbacks,
    )
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    return cleaned


def executar_dba_infra(
    agent: Agent,
    infra_context: str,
    callbacks: list | None = None,
) -> str:
    """Executa o DBA para documentar infraestrutura."""
    raw = agent.invoke(
        {"input": _INFRA_TASK_DESCRIPTION.format(infra_context=infra_context)},
        callbacks=callbacks,
    )
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    return cleaned