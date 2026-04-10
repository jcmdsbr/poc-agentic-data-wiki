"""
config.py — Fábricas de LLM e validação de configuração.

Modelos via Ollama:
  - DBA Sênior:     deepseek-r1  (análise + raciocínio pesado)
  - Líder Técnico:  hermes3:8b   (geração de markdown)
  - Desenvolvedor:  hermes3:8b   (tool-calling)
"""

from __future__ import annotations

import os
import time

from dotenv import load_dotenv
from langchain_core.runnables import Runnable
from langchain_ollama import ChatOllama

load_dotenv()

# ---------------------------------------------------------------------------
# Variáveis obrigatórias
# ---------------------------------------------------------------------------

_REQUIRED_VARS = [
    "AZURE_DEVOPS_ORG",
    "AZURE_DEVOPS_PROJECT",
    "AZURE_DEVOPS_WIKI_IDENTIFIER",
    "AZURE_DEVOPS_PAT",
]

# ---------------------------------------------------------------------------
# Parâmetros de retry (sem rate-limit — Ollama é local)
# ---------------------------------------------------------------------------

_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "5"))
_RETRY_BASE_DELAY = float(os.getenv("LLM_RETRY_BASE_DELAY", "2"))
_RETRY_MAX_DELAY = float(os.getenv("LLM_RETRY_MAX_DELAY", "30"))


def validate_config() -> None:
    """Valida que todas as variáveis obrigatórias estão definidas."""
    missing = [v for v in _REQUIRED_VARS if not os.getenv(v)]
    if missing:
        raise EnvironmentError(
            f"Variáveis obrigatórias não definidas: {', '.join(missing)}"
        )


# ---------------------------------------------------------------------------
# Wrapper com retry exponencial
# ---------------------------------------------------------------------------


class _ResilientLLM(Runnable):
    """Envolve um ChatOllama adicionando retry com backoff exponencial.

    Herda de Runnable (não de Pydantic) para que bind_tools funcione
    corretamente com AgentExecutor sem conflitos de __setattr__.
    """

    def __init__(self, llm) -> None:
        self._llm = llm

    def invoke(self, input, config=None, **kwargs):
        last_exc: Exception | None = None
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                return self._llm.invoke(input, config=config, **kwargs)
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt == _MAX_RETRIES:
                    break
                delay = min(_RETRY_BASE_DELAY * (2 ** (attempt - 1)), _RETRY_MAX_DELAY)
                print(
                    f"[LLM retry {attempt}/{_MAX_RETRIES}] {exc} "
                    f"— aguardando {delay:.1f}s"
                )
                time.sleep(delay)
        raise last_exc  # type: ignore[misc]

    def bind_tools(self, tools, **kwargs):
        """Propaga bind_tools para o LLM real e preserva o wrapper."""
        bound = self._llm.bind_tools(tools, **kwargs)
        return _ResilientLLM(bound)

    def __getattr__(self, name):
        return getattr(self._llm, name)


# ---------------------------------------------------------------------------
# Fábricas públicas
# ---------------------------------------------------------------------------


def create_dba_llm() -> _ResilientLLM:
    """LLM do Agente 1 — DBA Sênior: deepseek-r1 via Ollama."""
    model = os.getenv("DBA_MODEL", "deepseek-r1")
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    llm = ChatOllama(model=model, base_url=base_url, temperature=0)
    return _ResilientLLM(llm)


def create_tech_lead_llm() -> _ResilientLLM:
    """LLM do Agente 2 — Líder Técnico: hermes3:8b via Ollama."""
    model = os.getenv("TECH_LEAD_MODEL", "hermes3:8b")
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    llm = ChatOllama(model=model, base_url=base_url, temperature=0)
    return _ResilientLLM(llm)


def create_developer_llm() -> _ResilientLLM:
    """LLM do Agente 3 — Desenvolvedor: hermes3:8b via Ollama."""
    model = os.getenv("DEVELOPER_MODEL", "hermes3:8b")
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    llm = ChatOllama(model=model, base_url=base_url, temperature=0)
    return _ResilientLLM(llm)
