"""
agents/developer.py — Agente 3: Publicador de Wiki (Etapa 3 do pipeline).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  RESPONSABILIDADE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Receber a lista de páginas geradas pelo Tech Lead e publicar
  cada uma no Azure DevOps Wiki via REST API.

  Diferente dos agentes anteriores, este módulo NÃO usa LLM.
  A publicação é uma operação determinística de escrita (GET/PUT
  na API do Azure DevOps), sem necessidade de raciocínio.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  POSIÇÃO NO PIPELINE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Etapa 1 (DBA)  →  Etapa 2 (Tech Lead)  →  ★ Etapa 3 (aqui) ★

  Recebe: pages_to_publish — lista de dicts [{name, content}]
            • "Infraestrutura-do-Banco" (se existir, vem primeiro)
            • uma entrada por tabela processada
  Produz: resumo de publicação com status ✅/❌ por página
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