#!/usr/bin/env python3
"""
workflow.py — Ponto de entrada do pipeline DDL → Wiki.
Versão Otimizada: Suporta orquestração de alta volumetria e modelos 8b.
"""

from __future__ import annotations

import logging
import sys
import time
import re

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
    print("[Pipeline] Aguardando DDL via stdin (Ctrl+D para processar)...")
    return sys.stdin.read()

def _separator(title: str = "", width: int = 60) -> str:
    if title:
        pad = max(0, width - len(title) - 2)
        return "\n" + "=" * (pad // 2) + f" {title} " + "=" * (pad - pad // 2)
    return "\n" + "=" * width

# ---------------------------------------------------------------------------
# Pipeline principal
# ---------------------------------------------------------------------------

def main() -> None:
    setup_logging()

    # 1. Valida ambiente
    validate_config()
    logger.info("🚀 Configuração validada. Iniciando pipeline...")

    # 2. Carrega DDL
    ddl_path = sys.argv[1] if len(sys.argv) > 1 else None
    ddl = _load_ddl(ddl_path)

    if not ddl.strip():
        logger.error("ERRO: DDL vazio ou não informado.")
        sys.exit(1)

    logger.info("DDL carregado — %d caracteres", len(ddl))

    # -----------------------------------------------------------------------
    # Etapa 1 — DBA Sênior (DeepSeek-R1)
    # -----------------------------------------------------------------------
    logger.info(_separator("ETAPA 1: DBA SÊNIORE (REVERSE MAPPING)"))
    dba_cb = PipelineCallbackHandler("DBA")

    t0 = time.perf_counter()
    # DeepSeek exige contexto alto para analisar dependências no dump inteiro
    dba_llm = create_dba_llm() 
    dba_agent = create_dba_agent(dba_llm)
    
    dictionary = executar_dba(dba_agent, ddl, callbacks=[dba_cb])
    t1 = time.perf_counter()

    if not dictionary.strip():
        logger.error("O DBA não produziu dicionário. Abortando.")
        sys.exit(1)

    logger.info("Etapa 1 concluída em %.1fs", t1 - t0)

    # -----------------------------------------------------------------------
    # Etapa 2 — Líder Técnico (Hermes 3 8b)
    # -----------------------------------------------------------------------
    logger.info(_separator("ETAPA 2: LÍDER TÉCNICO (GERAÇÃO DE MARKDOWN)"))
    tl_cb = PipelineCallbackHandler("TechLead")

    t2 = time.perf_counter()
    tech_lead_llm = create_tech_lead_llm()
    tech_lead_agent = create_tech_lead_agent(tech_lead_llm)
    
    # Este agente gera o conteúdo com as tags [NEW_WIKI_PAGE:nome]
    pages_content = executar_tech_lead(tech_lead_agent, dictionary, callbacks=[tl_cb])
    t3 = time.perf_counter()

    if not pages_content.strip():
        logger.error("O Líder Técnico não produziu páginas. Abortando.")
        sys.exit(1)

    # Verificação de saúde do output
    num_pages = len(re.findall(r"\[NEW_WIKI_PAGE:", pages_content))
    if num_pages == 0:
        logger.warning(
            "ATENÇÃO: Tech Lead NÃO usou delimitadores [NEW_WIKI_PAGE:]. "
            "Tentando fallback por headings '# '..."
        )
        # Fallback: converte headings "# nome" em "[NEW_WIKI_PAGE:nome]\n# nome"
        def _heading_to_tag(m):
            name = m.group(1).strip().replace(" ", "-")
            return f"[NEW_WIKI_PAGE:{name}]\n# {m.group(1)}"
        pages_content = re.sub(r"^# (.+)$", _heading_to_tag, pages_content, flags=re.MULTILINE)
        num_pages = len(re.findall(r"\[NEW_WIKI_PAGE:", pages_content))

    logger.info("Etapa 2 concluída em %.1fs. Detectadas %d páginas para publicação.", t3 - t2, num_pages)

    # -----------------------------------------------------------------------
    # Etapa 3 — Desenvolvedor (Hermes 3 8b + Tool Calling)
    # -----------------------------------------------------------------------
    logger.info(_separator("ETAPA 3: DESENVOLVEDOR (PUBLICAÇÃO WIKI)"))
    dev_cb = PipelineCallbackHandler("Developer")

    t4 = time.perf_counter()
    developer_llm = create_developer_llm()
    wiki_tool = AzureDevOpsWikiTool()
    developer_agent = create_developer_agent(developer_llm, wiki_tool)
    
    # A função executar_developer agora contém o LOOP PYTHON que evita o 
    # transbordo de contexto e alucinações de repetição do LLM.
    result_summary = executar_developer(developer_agent, pages_content, callbacks=[dev_cb])
    t5 = time.perf_counter()

    logger.info("Etapa 3 concluída em %.1fs", t5 - t4)
    logger.info(_separator("RESULTADO FINAL DO DEPLOY"))
    print(result_summary)
    
    logger.info("Pipeline total finalizado em %.1fs", t5 - t0)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.warning("\nInterrompido pelo usuário.")
        sys.exit(0)
    except Exception as e:
        logger.critical("Erro fatal no pipeline: %s", str(e), exc_info=True)
        sys.exit(1)