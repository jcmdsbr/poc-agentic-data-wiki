"""
agents/dba.py — Agente 1: DBA PostgreSQL Sênior.
Focado em extração semântica e mapeamento de dependências.
"""

from __future__ import annotations
import logging
import re
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from agents._base import Agent

logger = logging.getLogger(__name__)

_SYSTEM = """\
Você é um DBA PostgreSQL Sênior. Analise o DDL e produza um dicionário de dados \
estruturado. Responda SEMPRE em português brasileiro. NUNCA escreva texto livre.

IMPORTANTE: Você DEVE analisar TODO o DDL — não apenas as tabelas. Inclua:
- Extensions (CREATE EXTENSION)
- Functions e Procedures que operam em cada tabela
- Views que referenciam cada tabela
- Triggers associados
- Índices e suas finalidades

FORMATO OBRIGATÓRIO — siga EXATAMENTE esta estrutura:

---
INFRASTRUCTURE:
EXTENSIONS:
  <nome>: <descrição e finalidade>
GLOBAL_FUNCTIONS:
  <nome>(<params>): <lang> — <o que faz>
---

Para CADA tabela no DDL, emita um bloco assim:

---
TABLE: <esquema.tabela>
PURPOSE: <1-2 frases sobre o papel da tabela no negócio>
COLS:
  <coluna>:
    type: <TIPO_COMPLETO>
    constraints: <PK|FK→tabela.col|NN|UQ|D:val|CK:nome:exp|GENERATED>
    desc: <significado de negócio do campo>
    detail: <detalhes técnicos: precisão, limites, storage>
CONSTRAINTS:
  <nome_constraint>: <tipo> — <o que valida>
RELS:
  <cardinalidade e semântica de cada FK>
IDX:
  <nome>: <tipo> ON (<cols>) [UNIQUE] [WHERE cond] — <finalidade>
FUNCTIONS:
  <nome>(<params>): RETURNS <ret> — <lang> — <o que faz com esta tabela>
PROCEDURES:
  <nome>(<params>): — <lang> — <o que faz com esta tabela>
NOTES:
  <padrões, riscos, observações>
---

REGRAS:
- Emita APENAS blocos no formato acima. ZERO texto antes ou depois.
- Omita seções vazias (sem Functions? Não emita FUNCTIONS:).
- Cruze Functions/Procedures com as tabelas que elas operam.
- Para GENERATED ALWAYS AS: explique a expressão.
- Para CHECK: explique os valores permitidos.
- Para índices GIN/pg_trgm: explique o tipo de busca otimizada.
- Abreviações: PK=PRIMARY KEY FK→ref=FOREIGN KEY NN=NOT NULL UQ=UNIQUE D:val=DEFAULT\
"""

_TASK_TEMPLATE = """\
Analise este DDL PostgreSQL COMPLETO. Produza o dicionário de dados ESTRUTURADO \
conforme o formato do sistema. Processe TUDO: tabelas, constraints, índices, \
sequences, functions, procedures, extensions. Responda em PORTUGUÊS.

=== DDL ===
{ddl}
===========\
"""

def create_dba_agent(llm) -> Agent:
    prompt = ChatPromptTemplate.from_messages([("system", _SYSTEM), ("human", "{input}")])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="DBA Sênior (DeepSeek-R1)", runner=chain)

def executar_dba(agent: Agent, ddl: str, callbacks: list | None = None) -> str:
    raw = agent.invoke({"input": _TASK_TEMPLATE.format(ddl=ddl)}, callbacks=callbacks)
    # Limpeza dos blocos de raciocínio do DeepSeek
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    logger.info("Dicionário gerado com sucesso.")
    return cleaned