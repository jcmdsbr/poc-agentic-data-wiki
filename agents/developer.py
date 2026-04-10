"""
agents/developer.py — Agente 3: Desenvolvedor.
Publica páginas na Wiki do Azure DevOps usando orquestração externa (Python Loop).
"""

from __future__ import annotations
import logging
import re
from langchain_core.tools import BaseTool
from agents._base import Agent, make_tool_agent

logger = logging.getLogger(__name__)

_SYSTEM = """\
Você é um Engenheiro DevOps. Sua tarefa é publicar UMA página por vez na Wiki do Azure DevOps.
Use a ferramenta 'create_wiki_page'.

### REGRAS:
- 'table_name': Nome limpo da página (substitua espaços/pontos por hífens).
- 'content': O Markdown integral que você recebeu.
- Não altere, não resuma e não formate o conteúdo. Apenas publique.
"""

def create_developer_agent(llm, tool: BaseTool) -> Agent:
    # Como o Python controla o loop, o agente só precisa de poucas iterações por página.
    return make_tool_agent(
        role="DevOps Developer (Hermes 3 8b)",
        llm=llm,
        tool=tool,
        system=_SYSTEM,
        max_iterations=5, 
    )

def executar_developer(agent: Agent, pages_content: str, callbacks: list | None = None) -> str:
    """
    Orquestrador Python: Divide o blocão de Markdown em páginas individuais
    e chama o agente Developer para publicar cada uma de forma atômica.
    """
    if not pages_content.strip():
        return "Nenhum conteúdo para publicar."

    # Split baseado no delimitador [NEW_WIKI_PAGE:nome]
    chunks = re.split(r"\[NEW_WIKI_PAGE:(.*?)\]", pages_content)
    
    pages = []
    # O split gera [lixo_inicial, nome1, conteudo1, nome2, conteudo2...]
    for i in range(1, len(chunks), 2):
        name = chunks[i].strip().replace(" ", "-").replace(".", "-")
        content = chunks[i+1].strip() if (i+1) < len(chunks) else ""
        if name and content:
            pages.append({"name": name, "content": content})

    logger.info(f"Iniciando publicação de {len(pages)} páginas na Wiki.")
    results = []

    for page in pages:
        try:
            logger.info(f"Publicando página: {page['name']}...")
            task = f"Publique a página '{page['name']}' com este conteúdo:\n\n{page['content']}"
            
            # Chamada atômica: O agente foca em apenas UMA tarefa de cada vez
            agent.invoke({"input": task}, callbacks=callbacks)
            results.append(f"✅ {page['name']}: Publicado")
        except Exception as e:
            logger.error(f"Erro ao publicar {page['name']}: {e}")
            results.append(f"❌ {page['name']}: Falha ({str(e)})")

    return "\n".join(results)