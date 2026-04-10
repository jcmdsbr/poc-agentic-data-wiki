"""
tools.py — Ferramenta de publicação na Wiki do Azure DevOps.

AzureDevOpsWikiTool:
  - Recebe nome da tabela + conteúdo Markdown
  - Cria a página se não existir; força overwrite se já existir (If-Match: *)
  - Páginas são criadas na raiz da wiki: /<table_name>
  - Retorna string descritiva que o LLM usa para continuar o fluxo
"""

from __future__ import annotations

import base64
import logging
import os

import requests
from langchain_core.tools import BaseTool
from pydantic import BaseModel, model_validator

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Input Schema
# ---------------------------------------------------------------------------


class WikiPageInput(BaseModel):
    table_name: str
    content: str

    @model_validator(mode="before")
    @classmethod
    def normalize_input(cls, data: dict) -> dict:
        """Normaliza variações de nome de campo que o LLM pode enviar."""
        key_map = {
            "table_name": "table_name",
            "tableName": "table_name",
            "TableName": "table_name",
            "table": "table_name",
            "name": "table_name",
            "page_name": "table_name",
            "pageName": "table_name",
            "content": "content",
            "Content": "content",
            "markdown": "content",
            "page_content": "content",
            "pageContent": "content",
            "body": "content",
        }
        return {key_map[k]: v for k, v in data.items() if k in key_map}


# ---------------------------------------------------------------------------
# Tool principal
# ---------------------------------------------------------------------------


class AzureDevOpsWikiTool(BaseTool):
    name: str = "create_wiki_page"
    description: str = (
        "Cria ou atualiza uma página Markdown na wiki do Azure DevOps para uma tabela "
        "do banco de dados. Use esta ferramenta UMA VEZ para cada tabela presente no "
        "dicionário de dados. "
        "Parâmetro 'table_name': nome da tabela (sem esquema), usado como título da página. "
        "Parâmetro 'content': conteúdo completo da página em Markdown."
    )
    args_schema: type[BaseModel] = WikiPageInput

    # ------------------------------------------------------------------
    # Helpers internos
    # ------------------------------------------------------------------

    @staticmethod
    def _auth_headers() -> dict[str, str]:
        pat = os.getenv("AZURE_DEVOPS_PAT", "")
        token = base64.b64encode(f":{pat}".encode()).decode()
        return {
            "Authorization": f"Basic {token}",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _page_url(page_path: str) -> str:
        org = os.getenv("AZURE_DEVOPS_ORG", "")
        project = os.getenv("AZURE_DEVOPS_PROJECT", "")
        wiki_id = os.getenv("AZURE_DEVOPS_WIKI_IDENTIFIER", "")
        encoded = requests.utils.quote(page_path, safe="/")
        return (
            f"https://dev.azure.com/{org}/{project}"
            f"/_apis/wiki/wikis/{wiki_id}/pages"
            f"?path={encoded}&api-version=7.1"
        )

    # ------------------------------------------------------------------
    # _run
    # ------------------------------------------------------------------

    def _run(self, table_name: str, content: str) -> str:
        org = os.getenv("AZURE_DEVOPS_ORG", "")
        project = os.getenv("AZURE_DEVOPS_PROJECT", "")
        wiki_id = os.getenv("AZURE_DEVOPS_WIKI_IDENTIFIER", "")
        pat = os.getenv("AZURE_DEVOPS_PAT", "")

        if not all([org, project, wiki_id, pat]):
            return (
                "ERRO: variáveis de ambiente não configuradas — verifique "
                "AZURE_DEVOPS_ORG, AZURE_DEVOPS_PROJECT, "
                "AZURE_DEVOPS_WIKI_IDENTIFIER e AZURE_DEVOPS_PAT."
            )

        headers = self._auth_headers()

        page_path = f"/{table_name}"
        url = self._page_url(page_path)
        logger.info("Wiki PUT │ página='%s' │ content=%d chars", table_name, len(content))

        # Primeira tentativa: PUT sem If-Match (cria se não existir)
        try:
            resp = requests.put(
                url,
                headers=headers,
                json={"content": content},
                timeout=30,
            )
        except requests.RequestException as exc:
            return f"ERRO de rede ao publicar página '{table_name}': {exc}"

        # 412 = página já existe e exige ETag — força overwrite com If-Match: *
        if resp.status_code == 412:
            force_headers = {**headers, "If-Match": "*"}
            try:
                resp = requests.put(
                    url,
                    headers=force_headers,
                    json={"content": content},
                    timeout=30,
                )
            except requests.RequestException as exc:
                return f"ERRO de rede ao forçar atualização de '{table_name}': {exc}"

        if resp.status_code in (200, 201):
            action = "atualizada" if resp.status_code == 200 else "criada"
            page_url = resp.json().get("remoteUrl", page_path)
            logger.info("Wiki %s │ '%s' │ %s", action.upper(), table_name, page_url)
            return (
                f"SUCESSO: página '{table_name}' {action} na wiki. "
                f"URL: {page_url}"
            )

        logger.error("Wiki ERRO %d │ '%s' │ %s", resp.status_code, table_name, resp.text[:200])
        return (
            f"ERRO {resp.status_code} ao publicar '{table_name}': "
            f"{resp.text[:400]}"
        )
