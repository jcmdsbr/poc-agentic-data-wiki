"""
agents/_base.py — Primitivos reutilizáveis para todos os agentes do pipeline.

Agent:
  - Wrapper fino que padroniza a interface de invocação (LCEL chain ou AgentExecutor).

make_tool_agent:
  - Factory que monta um AgentExecutor com tool-calling, eliminando boilerplate.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.prompts import ChatPromptTemplate

logger = logging.getLogger(__name__)


class Agent:
    """Interface uniforme para agentes LCEL e agentes com tool-calling."""

    __slots__ = ("role", "_runner")

    def __init__(self, role: str, runner: Any) -> None:
        self.role = role
        self._runner = runner

    def invoke(self, inputs: dict, callbacks: list | None = None) -> str:
        config = {"callbacks": callbacks} if callbacks else {}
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
