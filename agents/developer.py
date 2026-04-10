"""
agents/developer.py — Agente 3: Publicador de Wiki.

Publica páginas diretamente na Wiki do Azure DevOps usando Python.
Não usa LLM — a publicação é uma operação determinística.
"""

from __future__ import annotations
import logging
from tools import AzureDevOpsWikiTool

logger = logging.getLogger(__name__)


def publicar_paginas(pages: list[dict[str, str]]) -> str:
    """Publica uma lista de páginas na wiki.

    Args:
        pages: Lista de dicts com 'name' e 'content'.

    Returns:
        Resumo com status de cada página.
    """
    if not pages:
        return "Nenhuma página para publicar."

    tool = AzureDevOpsWikiTool()
    results = []

    logger.info("Iniciando publicação de %d páginas na Wiki.", len(pages))

    for page in pages:
        name = page["name"]
        content = page["content"]
        try:
            logger.info("Publicando: %s (%d chars)", name, len(content))
            result = tool._run(table_name=name, content=content)

            if "SUCESSO" in result:
                results.append(f"✅ {name}: Publicado")
                logger.info("✅ %s publicado com sucesso.", name)
            else:
                results.append(f"❌ {name}: {result}")
                logger.error("❌ %s falhou: %s", name, result)
        except Exception as e:
            logger.error("❌ Erro ao publicar %s: %s", name, e)
            results.append(f"❌ {name}: Falha ({e})")

    ok = sum(1 for r in results if r.startswith("✅"))
    fail = sum(1 for r in results if r.startswith("❌"))
    results.append(f"\nTotal: {ok} publicadas, {fail} falhas")

    return "\n".join(results)