#!/usr/bin/env python3
"""
workflow.py — Ponto de entrada do pipeline DDL → Wiki.

Pipeline:
  Entrada: arquivo DDL PostgreSQL (arg ou stdin)
    → Agente 1 (DBA Sênior / deepseek-r1):
        lê o DDL e produz dicionário de dados compacto
    → Agente 2 (Líder Técnico / llama3.2:1b):
        lê o dicionário e gera markdown de cada página
    → Agente 3 (Desenvolvedor / hermes3:8b):
        recebe as páginas e publica na wiki via tool-calling

Uso:
  python workflow.py caminho/para/schema.sql
  cat schema.sql | python workflow.py
"""

from __future__ import annotations

import logging
import sys
import time

from config import (
    create_dba_llm,
    create_developer_llm,
    create_tech_lead_llm,
    validate_config,
)
from logging_config import PipelineCallbackHandler, setup_logging
from tools import AzureDevOpsWikiTool
from agents import (
    create_dba_agent,
    executar_dba,
    create_tech_lead_agent,
    executar_tech_lead,
    create_developer_agent,
    executar_developer,
)

logger = logging.getLogger("pipeline")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_ddl(path: str | None) -> str:
    """Lê o DDL de um arquivo ou de stdin."""
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    print("[Pipeline] Nenhum arquivo informado — aguardando DDL via stdin (Ctrl+D)...")
    return sys.stdin.read()


def _separator(title: str = "", width: int = 60) -> str:
    if title:
        pad = max(0, width - len(title) - 2)
        return "=" * (pad // 2) + f" {title} " + "=" * (pad - pad // 2)
    return "=" * width


# ---------------------------------------------------------------------------
# Pipeline principal
# ---------------------------------------------------------------------------


def main() -> None:
    setup_logging()

    # 1. Valida variáveis obrigatórias antes de qualquer LLM call
    validate_config()
    logger.info("Configuração validada")

    # 2. Carrega DDL
    ddl_path = sys.argv[1] if len(sys.argv) > 1 else None
    ddl = _load_ddl(ddl_path)

    if not ddl.strip():
        logger.error("DDL vazio ou não informado.")
        sys.exit(1)

    logger.info("DDL carregado — %d caracteres", len(ddl))

    # -----------------------------------------------------------------------
    # Etapa 1 — DBA Sênior: analisa o DDL e produz o dicionário de dados
    # -----------------------------------------------------------------------
    logger.info(_separator("Etapa 1 — DBA Sênior"))
    dba_cb = PipelineCallbackHandler("DBA")

    t0 = time.perf_counter()
    dba_llm = create_dba_llm()
    dba_agent = create_dba_agent(dba_llm)
    dictionary = executar_dba(dba_agent, ddl, callbacks=[dba_cb])
    t1 = time.perf_counter()

    logger.info("Etapa 1 concluída em %.1fs", t1 - t0)
    logger.info(
        "Output do DBA (será passado ao Líder Técnico):\n%s",
        dictionary,
    )

    if not dictionary.strip():
        logger.error("O DBA não produziu dicionário. Abortando.")
        sys.exit(1)

    # -----------------------------------------------------------------------
    # Etapa 2 — Líder Técnico: gera markdown para cada tabela
    # -----------------------------------------------------------------------
    logger.info(_separator("Etapa 2 — Líder Técnico"))
    tl_cb = PipelineCallbackHandler("TechLead")

    t2 = time.perf_counter()
    tech_lead_llm = create_tech_lead_llm()
    tech_lead_agent = create_tech_lead_agent(tech_lead_llm)
    pages = executar_tech_lead(tech_lead_agent, dictionary, callbacks=[tl_cb])
    t3 = time.perf_counter()

    logger.info("Etapa 2 concluída em %.1fs", t3 - t2)

    if not pages.strip():
        logger.error("O Líder Técnico não produziu páginas. Abortando.")
        sys.exit(1)

    logger.info(
        "Output do Líder Técnico (será passado ao Desenvolvedor) — %d chars:\n%s",
        len(pages),
        pages[:500],
    )

    # -----------------------------------------------------------------------
    # Etapa 3 — Desenvolvedor: publica na wiki via tool-calling
    # -----------------------------------------------------------------------
    logger.info(_separator("Etapa 3 — Desenvolvedor"))
    dev_cb = PipelineCallbackHandler("Developer")

    t4 = time.perf_counter()
    developer_llm = create_developer_llm()
    wiki_tool = AzureDevOpsWikiTool()
    developer_agent = create_developer_agent(developer_llm, wiki_tool)
    result = executar_developer(developer_agent, pages, callbacks=[dev_cb])
    t5 = time.perf_counter()

    logger.info("Etapa 3 concluída em %.1fs", t5 - t4)
    logger.info("Resultado final:\n%s", result)
    logger.info("Pipeline total: %.1fs", t5 - t0)


if __name__ == "__main__":
    main()
