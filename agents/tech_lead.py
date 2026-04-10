"""
agents/tech_lead.py — Agente 2: Líder Técnico.
Responsável por formatar o dicionário para Markdown Wiki com separadores estruturados.
"""

from __future__ import annotations
import logging
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from agents._base import Agent

logger = logging.getLogger(__name__)

_SYSTEM = """\
Você é um Líder Técnico. Converta o dicionário de dados em páginas Markdown para Wiki.

REGRA ABSOLUTA: Cada página DEVE começar com a tag [NEW_WIKI_PAGE:nome_da_tabela].
Sem essa tag, a página NÃO será publicada.

PROIBIDO:
- Blocos de código (``` ou ```markdown)
- Texto introdutório antes da primeira tag [NEW_WIKI_PAGE:]
- Texto de conclusão depois da última página

FORMATO — repita para CADA tabela do dicionário:

[NEW_WIKI_PAGE:Infraestrutura-do-Banco]
# Infraestrutura do Banco

## Extensões
| Extensão | Descrição |
|----------|-----------|
| <nome> | <o que faz> |

## Funções Globais
| Função | Linguagem | Descrição |
|--------|-----------|-----------|
| <nome> | <lang> | <o que faz> |

[NEW_WIKI_PAGE:<nome_tabela>]
# <nome_tabela>

> **Propósito:** <PURPOSE do dicionário>

## Colunas

| Coluna | Tipo | PK | FK | NOT NULL | Default | Descrição |
|--------|------|----|----|----------|---------|-----------|
| <col> | <tipo_completo> | Sim/— | <ref> ou — | Sim/— | <val> ou — | <desc> |

## Constraints

| Nome | Tipo | Definição |
|------|------|-----------|
| <nome> | PK/FK/CHECK/UNIQUE | <detalhe> |

## Índices

| Índice | Tipo | Colunas | Único | Finalidade |
|--------|------|---------|-------|-----------|
| <nome> | BTREE/GIN | <cols> | Sim/Não | <para que serve> |

## Relacionamentos

- <descrição com cardinalidade>

## Functions e Procedures

| Nome | Tipo | Linguagem | Descrição |
|------|------|-----------|-----------|
| <nome> | Function/Procedure | SQL/PL/pgSQL | <o que faz> |

## Observações

<Notas técnicas>

REGRAS:
- Gere PRIMEIRO [NEW_WIKI_PAGE:Infraestrutura-do-Banco] se houver INFRASTRUCTURE.
- Depois uma [NEW_WIKI_PAGE:<tabela>] para CADA tabela.
- Nome da tabela SEM esquema (patient, não public.patient).
- Omita seções inteiras se vazias.
- NÃO use blocos de código.
- Emita Markdown PURO direto.\
"""

_TASK_TEMPLATE = """\
Converta o dicionário abaixo em páginas Markdown para Wiki.
Cada página DEVE começar com [NEW_WIKI_PAGE:nome]. Sem essa tag a página será IGNORADA.
NÃO use blocos de código. Emita Markdown direto.

=== DICIONÁRIO DE DADOS ===
{dictionary}
===========================\
"""

def create_tech_lead_agent(llm) -> Agent:
    prompt = ChatPromptTemplate.from_messages([("system", _SYSTEM), ("human", "{input}")])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="Líder Técnico (Hermes 3 8b)", runner=chain)

def executar_tech_lead(agent: Agent, dictionary: str, callbacks: list | None = None) -> str:
    logger.info("Iniciando formatação Markdown das páginas Wiki.")
    raw = agent.invoke(
        {"input": _TASK_TEMPLATE.format(dictionary=dictionary)},
        callbacks=callbacks,
    )

    if not raw.strip():
        logger.error("Líder Técnico retornou resposta vazia.")
        return ""

    # Limpa blocos de código caso o modelo insista em usar
    raw = raw.replace("```markdown", "").replace("```", "")

    return raw