"""
agents/developer.py — Agente 3: Publicador de Wiki (Etapa 3 do pipeline).

Não usa LLM — operação determinística de escrita via AzureDevOpsWikiTool (REST API).
Recebe `pages_to_publish` do Tech Lead e publica cada página na wiki do Azure DevOps.

Ver README.md → seção "Publicador" para detalhes de tratamento de falhas.
"""

from __future__ import annotations
import logging
from tools import AzureDevOpsWikiTool

logger = logging.getLogger(__name__)


def publicar_paginas(pages: list[dict[str, str]]) -> str:
    """Publica todas as páginas geradas pelo Tech Lead na wiki (Etapa 3).

    Itera sobre pages_to_publish em ordem — infraestrutura primeiro,
    depois as tabelas — e envia cada página via AzureDevOpsWikiTool.
    Se uma página falhar, o erro é registrado e o loop continua para
    não interromper a publicação das demais.

    Args:
        pages: Lista de dicts com 'name' (título da página na wiki)
               e 'content' (Markdown gerado pelo Tech Lead).

    Returns:
        Resumo textual com status ✅/❌ de cada página e totalizador.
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