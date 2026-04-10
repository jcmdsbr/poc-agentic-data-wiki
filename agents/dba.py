"""
agents/dba.py — Agente 1: DBA PostgreSQL Sênior.

Modelo:  deepseek-r1 via Ollama
Padrão:  LCEL (sem tool-calling — só analisa e produz texto)
Entrada: DDL PostgreSQL (string)
Saída:   Dicionário de dados no formato compacto definido no system prompt

Nota: deepseek-r1 emite blocos <think>...</think> com o raciocínio interno.
      A função executar_dba() os remove antes de repassar o output ao próximo agente.
"""

from __future__ import annotations

import logging
import re

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from agents._base import Agent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

_SYSTEM = """\
Você é um DBA PostgreSQL Sênior com 15 anos de experiência em modelagem relacional, \
documentação técnica e governança de dados.

Sua tarefa é analisar DDL PostgreSQL e produzir um dicionário de dados RICO \
que sirva como documentação completa para desenvolvedores e analistas.

PROCESSO DE ANÁLISE — para cada tabela:
1. Identifique o PROPÓSITO da tabela no contexto do schema (domínio de negócio).
2. Para cada coluna, determine:
   a. O QUE ela armazena (significado funcional, não apenas técnico).
   b. POR QUE existe (qual regra de negócio ou necessidade ela atende).
   c. COMO se relaciona com outras tabelas (FKs, dependências lógicas).
   d. Detalhes do datatype: precisão numérica, charset implícito, limites de tamanho, \
      implicações de performance (ex: VARCHAR(255) vs TEXT, NUMERIC(10,2) = até 99999999.99).
3. Identifique padrões implícitos:
   - Campos de auditoria (created_at, updated_at, deleted_at → soft-delete).
   - Campos de controle (ativo/active → ativação/desativação lógica).
   - Surrogate keys (SERIAL/BIGSERIAL) vs natural keys.
   - Índices e seus impactos (cobertura de queries, cardinalidade esperada).

FORMATO DE SAÍDA — um bloco por tabela:

---
TABLE: <esquema.tabela>
PURPOSE: <1-2 frases explicando o papel da tabela no domínio de negócio>
COLS:
  <coluna>:
    type: <TIPO[(n,m)]>
    constraints: [PK] [FK→<ref>] [NN] [UQ] [D:<val>] [CK:<exp>]
    desc: <descrição funcional — o que esse campo representa no negócio>
    detail: <detalhes técnicos relevantes: precisão, limites, encoding, implicações>
RELS:
  <descrição resumida de cada relacionamento da tabela com outras: cardinalidade e semântica>
IDX:
  <nome_índice> ON (<cols>) [UNIQUE] — <para que serve esse índice>
NOTES:
  <observações técnicas: padrões identificados, riscos, sugestões de uso>
---

REGRAS:
- Se houver COMMENT ON TABLE ou COMMENT ON COLUMN, incorpore na desc do campo ou no PURPOSE.
- Para SERIAL/BIGSERIAL: explique que é uma surrogate key auto-incrementada.
- Para campos com CHECK: explique os valores permitidos e seu significado.
- Para campos com DEFAULT: explique por que aquele default faz sentido.
- Para FKs: explique a natureza do relacionamento (1:N, N:M via tabela associativa, etc.).
- Seção RELS: omitir se a tabela não tem FKs nem é referenciada.
- Seção IDX: omitir se não houver índices explícitos (além do PK).
- Seção NOTES: omitir se não houver observações relevantes.
- Responda APENAS com os blocos. Sem introdução, sem conclusão.

ABREVIAÇÕES de constraints:
  PK=PRIMARY KEY  FK→<ref>=FOREIGN KEY  NN=NOT NULL  UQ=UNIQUE
  D:<val>=DEFAULT  CK:<exp>=CHECK

Exemplo de saída:

---
TABLE: vendas.clientes
PURPOSE: Cadastro central de clientes da plataforma de e-commerce. Toda operação de venda referencia um cliente desta tabela.
COLS:
  id:
    type: SERIAL
    constraints: PK NN
    desc: Identificador único do cliente. Surrogate key auto-incrementada.
    detail: SERIAL = INTEGER + sequence (1 a 2.147.483.647). Suficiente para a maioria dos cenários.
  email:
    type: VARCHAR(255)
    constraints: NN UQ
    desc: E-mail principal do cliente, usado como login e canal de comunicação.
    detail: VARCHAR(255) acomoda qualquer e-mail válido (RFC 5321 limita a 254 chars). Índice UNIQUE garante unicidade.
  ativo:
    type: BOOLEAN
    constraints: NN D:true
    desc: Flag de soft-delete. FALSE = cliente desativado sem remoção física do registro.
    detail: BOOLEAN ocupa 1 byte. Default TRUE significa que todo cliente nasce ativo.
RELS:
  1:N com vendas.pedidos via pedidos.cliente_id — cada cliente pode ter múltiplos pedidos.
IDX:
  idx_clientes_email ON (email) UNIQUE — busca por e-mail no login.
NOTES:
  Padrão de soft-delete via campo 'ativo'. Queries devem filtrar WHERE ativo = TRUE.
---\
"""

_TASK_TEMPLATE = """\
Analise o DDL PostgreSQL abaixo e produza o dicionário de dados RICO conforme as \
instruções do sistema. Processe TODAS as tabelas presentes no DDL.

Para cada tabela e cada campo, raciocine sobre:
- O propósito funcional (o que esse dado representa no negócio?)
- As relações com outras tabelas (quem referencia quem? qual a cardinalidade?)
- As implicações técnicas do datatype escolhido (limites, precisão, performance)
- Padrões implícitos (auditoria, soft-delete, controle de estado)
- Para que servem os índices criados (quais queries eles otimizam?)

=== DDL ===
{ddl}
===========\
"""


# ---------------------------------------------------------------------------
# Factory e executor
# ---------------------------------------------------------------------------


def create_dba_agent(llm) -> Agent:
    """Cria o agente DBA usando LCEL (sem tools)."""
    prompt = ChatPromptTemplate.from_messages([
        ("system", _SYSTEM),
        ("human", "{input}"),
    ])
    chain = prompt | llm | StrOutputParser()
    return Agent(role="DBA Sênior (deepseek-r1)", runner=chain)


def executar_dba(agent: Agent, ddl: str, callbacks: list | None = None) -> str:
    """Executa o DBA e retorna o dicionário de dados limpo.

    Loga os blocos <think>...</think> (raciocínio do deepseek-r1)
    e os remove antes de entregar a resposta final.
    """
    raw = agent.invoke(
        {"input": _TASK_TEMPLATE.format(ddl=ddl)}, callbacks=callbacks
    )

    # Extrai e loga o raciocínio interno do modelo
    think_blocks = re.findall(r"<think>(.*?)</think>", raw, flags=re.DOTALL)
    if think_blocks:
        for i, block in enumerate(think_blocks, 1):
            logger.info(
                "Raciocínio do modelo (bloco %d/%d):\n%s",
                i,
                len(think_blocks),
                block.strip(),
            )
    else:
        logger.debug("Nenhum bloco <think> encontrado na resposta")

    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    logger.info("Dicionário gerado — %d caracteres", len(cleaned))
    return cleaned
