"""
agents/_base.py — Primitivos compartilhados por todos os agentes do pipeline.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Agent  (classe)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Wrapper fino que unifica a interface de invocação para dois
  padrões internos de execução:

    • LCEL chain   → usado por DBA e Tech Lead (sem tools)
        prompt | llm | StrOutputParser()
        → retorna str diretamente

    • AgentExecutor → usado quando o agente precisa chamar tools
        → retorna dict com chave "output"

  O chamador (workflow.py) sempre recebe uma str, independentemente
  do padrão interno.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  make_tool_agent  (factory)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Utilitário para criar agentes com tool-calling (AgentExecutor).
  Elimina o boilerplate de montar prompt + AgentExecutor toda vez.
  Não é usado pelos agentes LCEL atuais (DBA / Tech Lead), mas está
  disponível para agentes futuros que precisem chamar ferramentas.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.prompts import ChatPromptTemplate

logger = logging.getLogger(__name__)


class Agent:
    """Interface uniforme para agentes LCEL e agentes com tool-calling.

    Independentemente de como o agente foi construído internamente
    (LCEL chain ou AgentExecutor), o workflow sempre chama `.invoke()`
    e recebe uma str de volta.

    Atributos:
        role:    Nome descritivo do agente, usado em logs para identificar
                 qual agente processou determinada etapa.
        _runner: Objeto interno que executa a lógica — pode ser uma LCEL
                 chain ou um AgentExecutor.
    """

    __slots__ = ("role", "_runner")

    def __init__(self, role: str, runner: Any) -> None:
        self.role = role
        self._runner = runner

    def invoke(self, inputs: dict, callbacks: list | None = None) -> str:
        """Invoca o agente e normaliza a saída para str.

        LCEL chains já retornam str via StrOutputParser.
        AgentExecutors retornam dict — extraímos a chave "output".
        """
        result = self._runner.invoke(inputs, config=config)
        # AgentExecutor retorna dict; LCEL chain retorna str
        if isinstance(result, dict):
            return result.get("output", str(result))
        return str(result)


def make_tool_agent(
    role: str,
    llm: Any,
    tool: Any,
    agent_background: str,
    max_iterations: int = 15,
) -> Agent:
    """Cria um Agent com tool-calling usando AgentExecutor.

    Args:
        role:             Nome/papel do agente (para logs).
        llm:              LLM já instanciado (ex: _ResilientLLM).
        tool:             BaseTool que o agente pode chamar.
        agent_background: System prompt — persona, contexto e regras do agente.
        max_iterations:   Limite de iterações do AgentExecutor.
                        Regra: (nº máximo de itens × 2) + 20% de margem.
    """
    prompt = ChatPromptTemplate.from_messages([
        ("system", agent_background),
        ("human", "{input}"),
        ("placeholder", "{agent_scratchpad}"),  # obrigatório para tool-calling
    ])
    executor = AgentExecutor(
        agent=create_tool_calling_agent(llm, [tool], prompt),
        tools=[tool],
        verbose=False,
        max_iterations=max_iterations,
        handle_parsing_errors=True,
    )
    return Agent(role=role, runner=executor)
