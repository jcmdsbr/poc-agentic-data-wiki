"""
models/wiki.py — Schema de entrada para publicação na Wiki do Azure DevOps.
"""

from __future__ import annotations

from pydantic import BaseModel, model_validator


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
