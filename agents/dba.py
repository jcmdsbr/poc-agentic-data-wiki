"""
agents/dba.py — Agente 1: DBA PostgreSQL Sênior (Etapa 1 do pipeline).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  RESPONSABILIDADE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Produzir análise SEMÂNTICA do banco: explicar o significado de
  negócio de cada elemento, não apenas repetir os dados técnicos
  que já estão no DDL.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  DOIS AGENTES — UM POR ESCOPO
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  ┌─────────────────────────────────────────────────────────────┐
  │  ① dba_infra_agent  (create_dba_infra_agent)                │
  │     Escopo: infraestrutura do banco (transversal)           │
  │     Entrada: extensões instaladas + funções globais +       │
  │              configurações de grants                        │
  │     Saída:   análise explicando o papel de cada extensão,   │
  │              função utilitária e bloco de permissões        │
  │     Invocado: 1 vez por execução do pipeline                │
  │     Executor: executar_dba_infra()                          │
  └─────────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────────┐
  │  ② dba_agent  (create_dba_agent)                            │
  │     Escopo: uma tabela por vez                              │
  │     Entrada: contexto isolado da tabela (colunas, tipos,    │
  │              constraints, índices, sequences, functions,    │
  │              procedures — extraídos pelo ddl_parser.py)     │
  │     Saída:   documentação semântica estruturada:            │
  │              PURPOSE / COLS / RELS / IDX_NOTES /            │
  │              FUNC_NOTES / PATTERNS                          │
  │     Invocado: N vezes (uma por tabela) em loop no workflow  │
  │     Executor: executar_dba_tabela()                         │
  └─────────────────────────────────────────────────────────────┘

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  MODELO / PADRÃO DE EXECUÇÃO
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Modelo:  deepseek-r1 via Ollama  (configurado em llm_factory.py)
  Padrão:  LCEL sem tool-calling → prompt | llm | StrOutputParser()
  Nota:    deepseek-r1 emite blocos <think>...</think> com seu
           raciocínio interno. Os executores removem esses blocos
           antes de retornar a análise ao workflow.
"""

from __future__ import annotations
import logging
import re
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from agents._base import Agent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts do dba_agent — escopo: UMA tabela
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
# Prompts do dba_infra_agent — escopo: infraestrutura transversal do banco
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
# Factories — criam instâncias de Agent prontas para uso
# ---------------------------------------------------------------------------

def create_dba_agent(llm) -> Agent:
    """Cria o dba_agent: analisa UMA tabela por vez (escopo: tabela).

    Usado no loop da Etapa 1b do workflow. A mesma instância é reutilizada
    para todas as tabelas — apenas o conteúdo de _TASK_DESCRIPTION muda
    a cada invocação.
    """
    prompt = ChatPromptTemplate.from_messages([
        ("system", _AGENT_BACKGROUND),
        ("human", "{input}"),
    ])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="DBA Sênior (deepseek-r1)", runner=chain)


def create_dba_infra_agent(llm) -> Agent:
    """Cria o dba_infra_agent: analisa infraestrutura do banco (escopo: banco).

    Invocado apenas 1 vez por execução do pipeline (Etapa 1a do workflow).
    Cobre extensões, funções globais e grants — informações transversais
    que não pertencem a nenhuma tabela específica.
    """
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
    """Executa o dba_agent para UMA tabela e retorna a análise semântica.

    Chamado N vezes pelo workflow (uma por tabela). A saída alimenta o
    tl_agent na Etapa 2b como semantic_analysis.

    O deepseek-r1 emite blocos <think>...</think> com raciocínio interno;
    eles são removidos antes de retornar para manter a saída limpa.
    """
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
    """Executa o dba_infra_agent e retorna a análise de infraestrutura.

    Chamado 1 vez pelo workflow (Etapa 1a). A saída alimenta o
    tl_infra_agent na Etapa 2a como infra_analysis.
    """
    raw = agent.invoke(
        {"input": _INFRA_TASK_DESCRIPTION.format(infra_context=infra_context)},
        callbacks=callbacks,
    )
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    return cleaned