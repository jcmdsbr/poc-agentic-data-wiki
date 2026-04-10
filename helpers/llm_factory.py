"""
helpers/llm_factory.py — Fábricas de LLM com retry e validação de ambiente.

Modelos via Ollama:
  - DBA Sênior:     deepseek-r1  (análise + raciocínio pesado)
  - Líder Técnico:  hermes3:8b   (geração de markdown)
  - Desenvolvedor:  hermes3:8b   (tool-calling)

_ResilientLLM:
  Wrapper com retry exponencial que contorna conflitos de __setattr__ do Pydantic
  ao herdar de Runnable em vez de BaseModel.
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
# Perfis de LLM disponíveis
# ---------------------------------------------------------------------------

_OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")


class LLMProfile:
    """Perfil de configuração de um LLM: env var + modelo padrão."""

    __slots__ = ("env_var", "default_model")

    def __init__(self, env_var: str, default_model: str) -> None:
        self.env_var = env_var
        self.default_model = default_model


# Perfis conhecidos — adicionar novos agentes aqui, sem tocar em create_llm()
DBA_PROFILE = LLMProfile("DBA_MODEL", "deepseek-r1")
TECH_LEAD_PROFILE = LLMProfile("TECH_LEAD_MODEL", "hermes3:8b")
DEVELOPER_PROFILE = LLMProfile("DEVELOPER_MODEL", "hermes3:8b")


# ---------------------------------------------------------------------------
# Fábrica única
# ---------------------------------------------------------------------------


def create_llm(profile: LLMProfile) -> _ResilientLLM:
    """Instancia um LLM Ollama com retry a partir de um LLMProfile.

    O modelo efetivo é lido da variável de ambiente definida no perfil;
    se ausente, usa o modelo padrão do perfil.
    """
    model = os.getenv(profile.env_var, profile.default_model)
    llm = ChatOllama(model=model, base_url=_OLLAMA_BASE_URL, temperature=0)
    return _ResilientLLM(llm)


# ---------------------------------------------------------------------------
# Aliases nomeados (conveniência para os callers)
# ---------------------------------------------------------------------------

def create_dba_llm() -> _ResilientLLM:
    return create_llm(DBA_PROFILE)


def create_tech_lead_llm() -> _ResilientLLM:
    return create_llm(TECH_LEAD_PROFILE)


def create_developer_llm() -> _ResilientLLM:
    return create_llm(DEVELOPER_PROFILE)
