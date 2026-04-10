"""
logging_config.py — Logging estruturado + LangChain Callback Handler.

PipelineCallbackHandler:
  - Hook nativo do LangChain (BaseCallbackHandler)
  - Captura: LLM start/end, tool start/end, agent actions
  - Mede duração de cada chamada LLM e tool
  - Loga tudo via módulo `logging` padrão do Python

setup_logging():
  - Configura o root logger com formato estruturado
  - Nível controlável via variável LOG_LEVEL (default: INFO)
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

# ---------------------------------------------------------------------------
# Setup do logging
# ---------------------------------------------------------------------------

_LOG_FORMAT = (
    "%(asctime)s │ %(levelname)-7s │ %(name)-20s │ %(message)s"
)
_DATE_FORMAT = "%H:%M:%S"


def setup_logging() -> None:
    """Configura logging global. Chamar UMA VEZ no início do workflow."""
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format=_LOG_FORMAT,
        datefmt=_DATE_FORMAT,
    )
    # Reduz verbosidade de libs externas
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Callback Handler — rastreia LLM, tools e agent actions
# ---------------------------------------------------------------------------


class PipelineCallbackHandler(BaseCallbackHandler):
    """Callback que loga eventos do LangChain com duração e conteúdo.

    Uso:
        handler = PipelineCallbackHandler("DBA Sênior")
        agent.invoke(inputs, config={"callbacks": [handler]})
    """

    def __init__(self, agent_name: str) -> None:
        self.agent_name = agent_name
        self.logger = logging.getLogger(f"agent.{agent_name}")
        self._llm_start: float | None = None
        self._tool_start: float | None = None
        self._step = 0

    # -- LLM ---------------------------------------------------------------

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        self._llm_start = time.perf_counter()
        model = (
            serialized.get("kwargs", {}).get("model")
            or serialized.get("kwargs", {}).get("model_name")
            or serialized.get("name")
            or serialized.get("id", ["?"])[-1]
        )
        self.logger.info("LLM chamado  │ modelo=%s", model)

    def on_llm_end(self, response: Any, *, run_id: UUID, **kwargs: Any) -> None:
        elapsed = (
            f"{time.perf_counter() - self._llm_start:.1f}s"
            if self._llm_start
            else "?"
        )
        text = ""
        if hasattr(response, "generations") and response.generations:
            gen = response.generations[0]
            if gen:
                text = gen[0].text if hasattr(gen[0], "text") else str(gen[0])

        preview = text[:200].replace("\n", " ") if text else "(sem texto)"
        self.logger.info("LLM respondeu │ %s │ preview: %s", elapsed, preview)

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self.logger.error("LLM ERRO │ %s", error)

    # -- Tools -------------------------------------------------------------

    def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        self._tool_start = time.perf_counter()
        self._step += 1
        tool_name = serialized.get("name", "?")
        preview = str(input_str)[:150].replace("\n", " ")
        self.logger.info(
            "Tool [%d] chamada │ %s │ input: %s", self._step, tool_name, preview
        )

    def on_tool_end(self, output: str, *, run_id: UUID, **kwargs: Any) -> None:
        elapsed = (
            f"{time.perf_counter() - self._tool_start:.1f}s"
            if self._tool_start
            else "?"
        )
        preview = str(output)[:200].replace("\n", " ")
        self.logger.info("Tool [%d] resultado │ %s │ %s", self._step, elapsed, preview)

    def on_tool_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self.logger.error("Tool [%d] ERRO │ %s", self._step, error)

    # -- Agent actions (tool-calling) --------------------------------------

    def on_agent_action(self, action: Any, *, run_id: UUID, **kwargs: Any) -> None:
        self.logger.info(
            "Agent action │ tool=%s │ input=%s",
            getattr(action, "tool", "?"),
            str(getattr(action, "tool_input", ""))[:150],
        )

    def on_agent_finish(self, finish: Any, *, run_id: UUID, **kwargs: Any) -> None:
        preview = str(getattr(finish, "return_values", ""))[:200]
        self.logger.info("Agent finalizado │ output: %s", preview)
