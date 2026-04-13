"""
agents/__init__.py — Ponto de entrada público do pacote de agentes.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  MAPA DE AGENTES E SUAS FUNÇÕES NO PIPELINE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  ETAPA 1 — DBA Sênior  (agents/dba.py, modelo: deepseek-r1)
  ┌──────────────────────┬────────────────────────────────────┐
  │ create_dba_infra_agent│ Factory do agente de infraestrutura│
  │ executar_dba_infra    │ Executa 1x: analisa infra do banco │
  ├──────────────────────┼────────────────────────────────────┤
  │ create_dba_agent      │ Factory do agente por tabela       │
  │ executar_dba_tabela   │ Executa Nx: analisa cada tabela    │
  └──────────────────────┴────────────────────────────────────┘

  ETAPA 2 — Líder Técnico  (agents/tech_lead.py, modelo: hermes3:8b)
  ┌────────────────────────────┬──────────────────────────────┐
  │ create_tech_lead_infra_agent│ Factory do agente de infra   │
  │ executar_tech_lead_infra    │ Executa 1x: página de infra  │
  ├────────────────────────────┼──────────────────────────────┤
  │ create_tech_lead_agent      │ Factory do agente por tabela │
  │ executar_tech_lead_tabela   │ Executa Nx: página por tabela│
  └────────────────────────────┴──────────────────────────────┘

  ETAPA 3 — Publicador  (agents/developer.py, sem LLM)
  ┌──────────────────┬────────────────────────────────────────┐
  │ publicar_paginas  │ Publica todas as páginas na wiki (1x)  │
  └──────────────────┴────────────────────────────────────────┘

  PRIMITIVO BASE  (agents/_base.py)
  ┌───────┬───────────────────────────────────────────────────┐
  │ Agent │ Wrapper de invocação — LCEL chain ou AgentExecutor│
  └───────┴───────────────────────────────────────────────────┘
"""

from agents.dba import (
    create_dba_agent,
    create_dba_infra_agent,
    executar_dba_tabela,
    executar_dba_infra,
)
from agents.tech_lead import (
    create_tech_lead_agent,
    create_tech_lead_infra_agent,
    executar_tech_lead_tabela,
    executar_tech_lead_infra,
)
from agents.developer import publicar_paginas

__all__ = [
    "Agent",
    "create_dba_agent",
    "create_dba_infra_agent",
    "executar_dba_tabela",
    "executar_dba_infra",
    "create_tech_lead_agent",
    "create_tech_lead_infra_agent",
    "executar_tech_lead_tabela",
    "executar_tech_lead_infra",
    "publicar_paginas",
]
