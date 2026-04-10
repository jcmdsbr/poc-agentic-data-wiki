"""
agents/tech_lead.py — Agente 2: Líder Técnico.

Modelo:  llama3.2:1b via Ollama
Padrão:  LCEL (sem tool-calling)
Entrada: Dicionário de dados compacto (output do Agente 1)
Saída:   Conteúdo Markdown para cada tabela (texto bruto)

O output bruto é repassado ao Agente 3 (Developer) que faz o tool-calling real.
"""

from __future__ import annotations

import logging

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from agents._base import Agent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

_SYSTEM = """\
Você é um Líder Técnico responsável por documentar o banco de dados.

Você receberá um dicionário de dados rico e detalhado e deverá gerar o conteúdo \
Markdown de UMA PÁGINA para cada tabela.

Para cada tabela, gere o Markdown seguindo este template:

# <nome_da_tabela>

<descrição do propósito da tabela extraída do campo PURPOSE>

## Colunas

| Coluna | Tipo | Restrições | Padrão | Descrição |
|--------|------|-----------|--------|-----------|
| <col> | <TIPO> | <constraints legíveis> | <valor ou —> | <desc do campo> |

## Detalhes Técnicos

Para cada coluna que tenha informação relevante no campo "detail", liste:

- **<coluna>**: <detail — informações técnicas sobre precisão, limites, encoding, etc.>

## Relacionamentos

<Lista dos relacionamentos da tabela (seção RELS do dicionário), um por linha:>

- <descrição do relacionamento com cardinalidade>

## Índices

| Índice | Colunas | Único | Finalidade |
|--------|---------|-------|-----------|
| <nome> | <colunas> | Sim / Não | <para que serve> |

## Observações

<Conteúdo da seção NOTES, se houver>

REGRAS:
- Gere UMA seção por tabela, separadas por "---".
- Use apenas o nome da tabela SEM esquema (ex: "clientes", não "vendas.clientes").
- Omita seções inteiras se não houver dados (sem Índices? Sem Relacionamentos? Sem Observações? Não gere a seção).
- Coluna "Restrições": traduza abreviações — PK→PRIMARY KEY, NN→NOT NULL, UQ→UNIQUE.
- Na coluna "Descrição": use a desc do dicionário, não invente.
- NÃO use blocos de código (```). Emita Markdown puro.
- NÃO adicione introduções ou conclusões.\
"""

_TASK_TEMPLATE = """\
Gere as páginas wiki para TODAS as tabelas do dicionário abaixo.
Cada tabela deve ter seu próprio bloco Markdown separado por "---".

=== DICIONÁRIO DE DADOS ===
{dictionary}
===========================\
"""


# ---------------------------------------------------------------------------
# Factory e executor
# ---------------------------------------------------------------------------


def create_tech_lead_agent(llm) -> Agent:
    """Cria o agente Líder Técnico usando LCEL (sem tool-calling)."""
    prompt = ChatPromptTemplate.from_messages([
        ("system", _SYSTEM),
        ("human", "{input}"),
    ])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="Líder Técnico (llama3.2:1b)", runner=chain)


def executar_tech_lead(
    agent: Agent,
    dictionary: str,
    callbacks: list | None = None,
) -> str:
    """Executa o Líder Técnico e retorna o output bruto (Markdown das páginas).

    O output é repassado diretamente ao Agente 3 (Developer).
    """
    logger.info("Gerando markdown — input com %d caracteres", len(dictionary))

    raw = agent.invoke(
        {"input": _TASK_TEMPLATE.format(dictionary=dictionary)},
        callbacks=callbacks,
    )

    logger.info("LLM gerou resposta com %d caracteres", len(raw))
    logger.debug("Resposta bruta do LLM:\n%s", raw)

    if not raw.strip():
        logger.error("Líder Técnico não produziu output.")
        return ""

    return raw
