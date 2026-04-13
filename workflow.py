#!/usr/bin/env python3
"""
workflow.py — Orquestrador principal do pipeline DDL → Wiki.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  VISÃO GERAL DO PIPELINE SEQUENCIAL
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Entrada: arquivo DDL PostgreSQL (ou stdin)
  Saída:   páginas publicadas no Azure DevOps Wiki

  ┌─────────────────────────────────────────────────────────────┐
  │  ETAPA 0 — Parser DDL (Python, determinístico, sem LLM)     │
  │  Lê o DDL bruto e segmenta em estruturas tipadas:           │
  │    • parsed.tables        → dict[nome → TableDDL]           │
  │    • parsed.extensions    → lista de extensões instaladas   │
  │    • parsed.global_functions → funções utilitárias do banco │
  └──────────────────────────┬──────────────────────────────────┘
                             │ ParsedDDL
  ┌──────────────────────────▼──────────────────────────────────┐
  │  ETAPA 1 — DBA Sênior (deepseek-r1 via Ollama)              │
  │                                                             │
  │  CADA PAPEL TEM DOIS AGENTES ESPECIALIZADOS:                │
  │                                                             │
  │  ① dba_infra_agent  →  analisa infraestrutura do banco      │
  │     Entrada: extensões + funções globais + grants           │
  │     Saída:   infra_analysis (texto estruturado)             │
  │                                                             │
  │  ② dba_agent  →  analisa UMA tabela por vez (loop)          │
  │     Entrada: contexto isolado de 1 tabela (colunas,         │
  │              constraints, índices, functions, procedures)   │
  │     Saída:   semantic_analysis por tabela                   │
  └──────────────────────────┬──────────────────────────────────┘
                             │ análises semânticas
  ┌──────────────────────────▼──────────────────────────────────┐
  │  ETAPA 2 — Líder Técnico (hermes3:8b via Ollama)            │
  │                                                             │
  │  MESMO PADRÃO DE DOIS AGENTES:                              │
  │                                                             │
  │  ① tl_infra_agent  →  gera página Markdown de infra         │
  │     Entrada: infra_context + infra_analysis (do DBA)        │
  │     Saída:   página Markdown "Infraestrutura-do-Banco"      │
  │                                                             │
  │  ② tl_agent  →  gera UMA página Markdown por tabela (loop)  │
  │     Entrada: table_context + semantic_analysis (do DBA)     │
  │     Saída:   página Markdown da tabela                      │
  └──────────────────────────┬──────────────────────────────────┘
                             │ pages_to_publish
  ┌──────────────────────────▼──────────────────────────────────┐
  │  ETAPA 3 — Publicador (Python, sem LLM)                     │
  │  Itera sobre pages_to_publish e envia cada página via       │
  │  AzureDevOpsWikiTool (REST API).                            │
  └─────────────────────────────────────────────────────────────┘

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  POR QUE DOIS AGENTES POR PAPEL?
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  A infraestrutura (extensões, funções globais, grants) é informação
  transversal ao banco e não pertence a nenhuma tabela específica.
  Usar um agente dedicado para ela evita poluir o contexto dos
  agentes de tabela e permite prompts e formatos de saída distintos.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  POR QUE O PARSER PYTHON E NÃO O LLM?
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  DDLs reais podem ter 60K+ caracteres. Entregar o DDL inteiro ao LLM
  gera alucinações e perde contexto. O parser extrai e isola o contexto
  de cada tabela deterministicamente, e o LLM recebe apenas o fragmento
  relevante para a tarefa em mãos.
"""

from __future__ import annotations

import logging
import sys
import time

from helpers.llm_factory import create_dba_llm, create_tech_lead_llm, validate_config
from helpers.logging_config import PipelineCallbackHandler, setup_logging
from helpers.ddl_parser import parse_ddl
from helpers.ddl_formatter import format_table_context, format_infrastructure_context
from agents import (
    create_dba_agent,
    create_dba_infra_agent,
    executar_dba_tabela,
    executar_dba_infra,
    create_tech_lead_agent,
    create_tech_lead_infra_agent,
    executar_tech_lead_tabela,
    executar_tech_lead_infra,
    publicar_paginas,
)

logger = logging.getLogger("pipeline")


def _load_ddl(path: str | None) -> str:
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    print("[Pipeline] Aguardando DDL via stdin (Ctrl+D para processar)...")
    return sys.stdin.read()


def _sep(title: str, width: int = 60) -> str:
    pad = max(0, width - len(title) - 2)
    return "\n" + "=" * (pad // 2) + f" {title} " + "=" * (pad - pad // 2)


def main() -> None:
    setup_logging()
    validate_config()
    logger.info("🚀 Pipeline iniciado.")

    ddl_path = sys.argv[1] if len(sys.argv) > 1 else None
    ddl = _load_ddl(ddl_path)
    if not ddl.strip():
        logger.error("DDL vazio.")
        sys.exit(1)
    logger.info("DDL carregado — %d caracteres", len(ddl))

    t_start = time.perf_counter()

    # ==================================================================
    # ETAPA 0 — Parser DDL (Python, determinístico, sem LLM)
    # ------------------------------------------------------------------
    # Lê o DDL bruto e devolve um ParsedDDL com:
    #   • parsed.tables          → dict[schema.tabela → TableDDL]
    #   • parsed.extensions      → extensões instaladas no banco
    #   • parsed.global_functions → funções utilitárias não ligadas a
    #                               nenhuma tabela específica
    #
    # Fazer isso em Python (e não no LLM) garante precisão total e evita
    # alucinações ao lidar com DDLs grandes (60K+ caracteres).
    # ==================================================================
    logger.info(_sep("ETAPA 0: PARSER DDL (PYTHON)"))
    t0 = time.perf_counter()
    parsed = parse_ddl(ddl)
    t1 = time.perf_counter()

    table_names = sorted(parsed.tables.keys())
    logger.info(
        "Parse concluído em %.1fs — %d tabelas, %d extensões, %d funções globais",
        t1 - t0, len(table_names), len(parsed.extensions), len(parsed.global_functions),
    )
    for tname in table_names:
        tbl = parsed.tables[tname]
        logger.info(
            "  📋 %s: %d cols, %d constraints, %d idx, %d funcs, %d procs",
            tbl.name, len(tbl.columns), len(tbl.constraints),
            len(tbl.indexes), len(tbl.functions), len(tbl.procedures),
        )

    # ==================================================================
    # ETAPA 1 — DBA Sênior (deepseek-r1) — análise semântica
    # ------------------------------------------------------------------
    # O DBA Sênior possui DOIS agentes com responsabilidades distintas:
    #
    #   • dba_infra_agent  (instanciado 1 vez)
    #       Analisa a infraestrutura transversal do banco:
    #       extensões, funções utilitárias globais e grants.
    #       Produz: infra_analysis (texto estruturado)
    #
    #   • dba_agent  (instanciado 1 vez, invocado N vezes em loop)
    #       Analisa UMA tabela por vez, recebendo apenas o contexto
    #       isolado daquela tabela (sem o DDL completo).
    #       Produz: semantic_analysis por tabela (significado de negócio
    #               de cada coluna, FK, índice, function, padrões)
    #
    # Ambos usam o mesmo LLM (deepseek-r1) mas têm _AGENT_BACKGROUND
    # e _TASK_DESCRIPTION diferentes, ajustados para cada escopo.
    # ==================================================================
    logger.info(_sep("ETAPA 1: DBA SÊNIOR (ANÁLISE SEMÂNTICA)"))
    dba_cb = PipelineCallbackHandler("DBA")
    dba_llm = create_dba_llm()
    dba_agent = create_dba_agent(dba_llm)
    dba_infra_agent = create_dba_infra_agent(dba_llm)

    # 1a. Infraestrutura — agente dedicado para escopo transversal
    infra_context = format_infrastructure_context(parsed)
    infra_analysis = ""
    if infra_context.strip():
        logger.info("Analisando infraestrutura (extensões, funções globais)...")
        t2 = time.perf_counter()
        infra_analysis = executar_dba_infra(dba_infra_agent, infra_context, callbacks=[dba_cb])
        logger.info("Infraestrutura analisada em %.1fs", time.perf_counter() - t2)

    # 1b. Tabelas — dba_agent invocado uma vez por tabela (loop sequencial)
    table_analyses: dict[str, tuple[str, str]] = {}  # full_name -> (context, analysis)
    for i, full_name in enumerate(table_names, 1):
        table = parsed.tables[full_name]
        logger.info("[%d/%d] Analisando tabela: %s", i, len(table_names), table.name)

        table_ctx = format_table_context(table, parsed.extensions)
        t2 = time.perf_counter()
        analysis = executar_dba_tabela(dba_agent, table_ctx, callbacks=[dba_cb])
        elapsed = time.perf_counter() - t2

        if analysis.strip():
            table_analyses[full_name] = (table_ctx, analysis)
            logger.info("  ✅ %s analisada em %.1fs (%d chars)", table.name, elapsed, len(analysis))
        else:
            logger.warning("  ⚠️ %s — DBA retornou vazio, usando apenas contexto técnico.", table.name)
            table_analyses[full_name] = (table_ctx, "Análise semântica não disponível.")

    t_dba = time.perf_counter()
    logger.info("Etapa 1 concluída em %.1fs — %d tabelas analisadas", t_dba - t1, len(table_analyses))

    # ==================================================================
    # ETAPA 2 — Líder Técnico (hermes3:8b) — geração de Markdown
    # ------------------------------------------------------------------
    # O Líder Técnico também possui DOIS agentes, espelhando o DBA:
    #
    #   • tl_infra_agent  (instanciado 1 vez)
    #       Recebe: infra_context (parser) + infra_analysis (DBA)
    #       Produz: página Markdown "Infraestrutura-do-Banco"
    #
    #   • tl_agent  (instanciado 1 vez, invocado N vezes em loop)
    #       Recebe: table_context (parser) + semantic_analysis (DBA)
    #       Produz: página Markdown completa da tabela, com seções de
    #               Colunas, Constraints, Índices, Functions, Padrões
    #
    # As páginas geradas são acumuladas em pages_to_publish e passadas
    # integralmente para a Etapa 3.
    # ==================================================================
    logger.info(_sep("ETAPA 2: LÍDER TÉCNICO (MARKDOWN)"))
    tl_cb = PipelineCallbackHandler("TechLead")
    tl_llm = create_tech_lead_llm()
    tl_agent = create_tech_lead_agent(tl_llm)
    tl_infra_agent = create_tech_lead_infra_agent(tl_llm)

    pages_to_publish: list[dict[str, str]] = []

    # 2a. Página de infraestrutura — agente dedicado
    if infra_context.strip():
        logger.info("Gerando página de infraestrutura...")
        t3 = time.perf_counter()
        infra_md = executar_tech_lead_infra(
            tl_infra_agent, infra_context, infra_analysis, callbacks=[tl_cb],
        )
        if infra_md.strip():
            pages_to_publish.append({"name": "Infraestrutura-do-Banco", "content": infra_md})
            logger.info("  ✅ Infraestrutura gerada em %.1fs", time.perf_counter() - t3)

    # 2b. Tabelas — tl_agent invocado uma vez por tabela (loop sequencial)
    for i, full_name in enumerate(table_names, 1):
        table = parsed.tables[full_name]
        table_ctx, analysis = table_analyses[full_name]

        logger.info("[%d/%d] Gerando página: %s", i, len(table_names), table.name)
        t3 = time.perf_counter()
        page_md = executar_tech_lead_tabela(
            tl_agent, table_ctx, analysis, callbacks=[tl_cb],
        )
        elapsed = time.perf_counter() - t3

        if page_md.strip():
            pages_to_publish.append({"name": table.name, "content": page_md})
            logger.info("  ✅ %s gerada em %.1fs", table.name, elapsed)
        else:
            logger.warning("  ⚠️ %s — Tech Lead retornou vazio.", table.name)

    t_tl = time.perf_counter()
    logger.info(
        "Etapa 2 concluída em %.1fs — %d páginas geradas",
        t_tl - t_dba, len(pages_to_publish),
    )

    # ==================================================================
    # ETAPA 3 — Publicador (Python, sem LLM)
    # ------------------------------------------------------------------
    # Itera sobre pages_to_publish e envia cada página ao Azure DevOps
    # Wiki via REST API (AzureDevOpsWikiTool).
    # Não envolve LLM — é uma operação determinística de escrita.
    # ==================================================================
    logger.info(_sep("ETAPA 3: PUBLICAÇÃO WIKI"))
    t4 = time.perf_counter()
    result_summary = publicar_paginas(pages_to_publish)
    t5 = time.perf_counter()

    logger.info("Etapa 3 concluída em %.1fs", t5 - t4)
    logger.info(_sep("RESULTADO FINAL"))
    print(result_summary)

    logger.info("Pipeline total: %.1fs", t5 - t_start)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.warning("\nInterrompido pelo usuário.")
        sys.exit(0)
    except Exception as e:
        logger.critical("Erro fatal: %s", str(e), exc_info=True)
        sys.exit(1)