"""
agents/developer.py — Agente 3: Desenvolvedor.

Modelo:  hermes3:8b via Ollama
Padrão:  AgentExecutor com tool-calling real
Entrada: Output bruto do Líder Técnico (Markdown por tabela)
Saída:   Páginas publicadas na wiki do Azure DevOps via AzureDevOpsWikiTool

hermes3:8b (NousResearch) é treinado para function calling nativo.
Ele interpreta o Markdown recebido, identifica cada tabela e chama
create_wiki_page com table_name + content corretos.
"""

from __future__ import annotations

import logging

from langchain_core.tools import BaseTool

from agents._base import Agent, make_tool_agent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

_SYSTEM = """\
Você é um Desenvolvedor responsável por publicar páginas na wiki do Azure DevOps.

Você receberá um texto contendo a documentação de várias tabelas de banco de dados.\
Cada tabela está descrita em Markdown, separada da próxima por "---" ou por um \
novo título "# <tabela>".

SUA TAREFA:
1. Identifique cada tabela no texto (cada seção começando com "# <nome>").
2. Para CADA tabela, chame a ferramenta 'create_wiki_page' com:
   - table_name: o nome da tabela extraído do título "# <nome>" \
(ex: "clientes", "pedidos"). Apenas o nome, sem esquema, sem "#".
   - content: o Markdown COMPLETO daquela tabela (do "# <nome>" até \
antes do próximo "---" ou "# <outra>" ou fim do texto).
3. Aguarde a resposta ("SUCESSO" ou "ERRO") antes de processar a próxima tabela.
4. Ao final, informe quantas páginas foram criadas/atualizadas e quantas falharam.

REGRAS:
- Chame create_wiki_page UMA VEZ por tabela.
- Não modifique, resuma ou reformate o conteúdo — passe exatamente como recebido.
- Se uma chamada retornar ERRO, registre e continue com a próxima tabela.
- Processe TODAS as tabelas do texto, não pule nenhuma.\
"""

_TASK_TEMPLATE = """\
Publique TODAS as tabelas abaixo na wiki do Azure DevOps.
Para cada seção Markdown que começa com "# <tabela>", chame 'create_wiki_page' \
com o table_name e o content daquela seção.

=== PÁGINAS PARA PUBLICAR ===
{pages_content}
=============================\
"""


# ---------------------------------------------------------------------------
# Factory e executor
# ---------------------------------------------------------------------------


def create_developer_agent(llm, tool: BaseTool) -> Agent:
    """Cria o agente Desenvolvedor com tool-calling (hermes3:8b).

    max_iterations: (nº tabelas × 2 iterações) + margem.
    Default 60 suporta ~30 tabelas.
    """
    return make_tool_agent(
        role="Desenvolvedor (hermes3:8b)",
        llm=llm,
        tool=tool,
        system=_SYSTEM,
        max_iterations=60,
    )


def executar_developer(
    agent: Agent,
    pages_content: str,
    callbacks: list | None = None,
) -> str:
    """Executa o Developer para publicar páginas na wiki via tool-calling.

    Args:
        agent:          Agent com tool-calling configurado.
        pages_content:  Output bruto do Líder Técnico (Markdown das páginas).
        callbacks:      Callbacks do LangChain para logging.

    Returns:
        Resumo da publicação retornado pelo agente.
    """
    if not pages_content.strip():
        logger.warning("Nenhum conteúdo para publicar.")
        return "Nenhuma página recebida para publicação."

    logger.info(
        "Recebido output do Líder Técnico (%d chars) para publicação via tool-calling",
        len(pages_content),
    )

    task = _TASK_TEMPLATE.format(pages_content=pages_content)
    logger.debug("Input para o Developer (%d chars):\n%s", len(task), task[:500])

    result = agent.invoke({"input": task}, callbacks=callbacks)

    logger.info("Developer finalizou: %s", result[:300])
    return result
