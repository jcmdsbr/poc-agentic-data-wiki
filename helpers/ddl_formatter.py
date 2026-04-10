"""
helpers/ddl_formatter.py — Formata contexto DDL para envio aos agentes LLM.

format_table_context():
  Serializa uma Table (com colunas, constraints, indexes, functions, procedures)
  em texto estruturado legível para o DBA e Tech Lead.

format_infrastructure_context():
  Serializa extensões, funções globais e grants para a análise de infraestrutura.
"""

from __future__ import annotations

from models.ddl import Extension, ParsedDDL, Table


def format_table_context(table: Table, extensions: list[Extension]) -> str:
    """Formata o contexto completo de UMA tabela para enviar ao LLM.

    Inclui colunas, constraints, indexes, sequences, functions, procedures
    tudo já segmentado — o LLM só precisa gerar a documentação semântica.
    """
    lines: list[str] = []
    lines.append(f"TABELA: {table.schema}.{table.name}")
    if table.comments.get("_table"):
        lines.append(f"COMENTÁRIO: {table.comments['_table']}")
    lines.append("")

    # Colunas
    lines.append("COLUNAS:")
    for col in table.columns:
        parts = [f"  {col.name}: {col.type}"]
        attrs = []
        if not col.nullable:
            attrs.append("NOT NULL")
        if col.default:
            attrs.append(f"DEFAULT {col.default}")
        if col.generated_expr:
            attrs.append(f"GENERATED ALWAYS AS ({col.generated_expr}) STORED")
        if attrs:
            parts.append(f"    [{', '.join(attrs)}]")
        if col.name in table.comments:
            parts.append(f"    COMMENT: {table.comments[col.name]}")
        lines.append("\n".join(parts))
    lines.append("")

    # Constraints
    if table.constraints:
        lines.append("CONSTRAINTS:")
        for c in table.constraints:
            ref_part = f" → {c.references}" if c.references else ""
            lines.append(f"  {c.name}: {c.kind} ({c.definition}){ref_part}")
        lines.append("")

    # Indexes
    if table.indexes:
        lines.append("ÍNDICES:")
        for idx in table.indexes:
            unique = "UNIQUE " if idx.unique else ""
            where = f" WHERE {idx.where}" if idx.where else ""
            lines.append(f"  {idx.name}: {unique}{idx.method} ({idx.columns}){where}")
        lines.append("")

    # Sequences
    if table.sequences:
        lines.append("SEQUENCES:")
        for seq in table.sequences:
            lines.append(
                f"  {seq.name}: START {seq.start}, INCREMENT {seq.increment}, "
                f"CACHE {seq.cache}"
                + (f", MAX {seq.maxvalue}" if seq.maxvalue else "")
            )
        lines.append("")

    # Functions
    if table.functions:
        lines.append("FUNCTIONS ASSOCIADAS:")
        for fn in table.functions:
            ret = f" RETURNS {fn.returns}" if fn.returns else ""
            lines.append(f"  {fn.name}({fn.params}):{ret} — LANGUAGE {fn.language}")
            body_lines = [ln for ln in fn.body.splitlines() if ln.strip()][:8]
            for bl in body_lines:
                lines.append(f"    {bl.strip()}")
            lines.append("")

    # Procedures
    if table.procedures:
        lines.append("PROCEDURES ASSOCIADAS:")
        for proc in table.procedures:
            lines.append(f"  {proc.name}({proc.params}) — LANGUAGE {proc.language}")
            body_lines = [ln for ln in proc.body.splitlines() if ln.strip()][:8]
            for bl in body_lines:
                lines.append(f"    {bl.strip()}")
            lines.append("")

    # Grants
    if table.grants:
        lines.append("GRANTS:")
        for g in table.grants:
            lines.append(f"  {g}")
        lines.append("")

    return "\n".join(lines)


def format_infrastructure_context(parsed: ParsedDDL) -> str:
    """Formata o contexto de infraestrutura (extensions, funções globais, grants)."""
    lines: list[str] = []

    if parsed.extensions:
        lines.append("EXTENSÕES INSTALADAS:")
        for ext in parsed.extensions:
            comment = f" — {ext.comment}" if ext.comment else ""
            lines.append(f"  {ext.name} (schema: {ext.schema}){comment}")
        lines.append("")

    if parsed.global_functions:
        lines.append("FUNÇÕES GLOBAIS (não associadas a nenhuma tabela):")
        for fn in parsed.global_functions:
            ret = f" RETURNS {fn.returns}" if fn.returns else ""
            lines.append(f"  {fn.name}({fn.params}):{ret} — LANGUAGE {fn.language}")
            body_lines = [ln for ln in fn.body.splitlines() if ln.strip()][:5]
            for bl in body_lines:
                lines.append(f"    {bl.strip()}")
            lines.append("")

    if parsed.global_grants:
        lines.append("GRANTS GLOBAIS:")
        for g in parsed.global_grants:
            lines.append(f"  {g}")
        lines.append("")

    return "\n".join(lines)
