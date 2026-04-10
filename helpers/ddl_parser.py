"""
helpers/ddl_parser.py — Parser determinístico de DDL PostgreSQL.

Extrai e segmenta o DDL em objetos estruturados:
  - Extensões (CREATE EXTENSION)
  - Tabelas (CREATE TABLE) com colunas, defaults, constraints inline
  - Constraints nomeadas (ALTER TABLE ADD CONSTRAINT)
  - Índices (CREATE INDEX / CREATE UNIQUE INDEX)
  - Sequences (CREATE SEQUENCE)
  - Functions (CREATE FUNCTION)
  - Procedures (CREATE PROCEDURE)
  - Grants (GRANT)
  - Comentários (COMMENT ON)

Depois cruza functions/procedures com tabelas analisando o corpo SQL,
produzindo um mapa {tabela: {cols, constraints, indexes, functions, procedures, ...}}.
"""

from __future__ import annotations

import logging
import re

from models.ddl import (
    Column,
    Constraint,
    Extension,
    Index,
    ParsedDDL,
    SQLCallable,
    Sequence,
    Table,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------


def _normalize_table_name(raw: str) -> str:
    """Remove aspas e retorna 'schema.table' ou 'public.table'."""
    raw = raw.replace('"', '').strip()
    if '.' not in raw:
        raw = f"public.{raw}"
    return raw.lower()


def _short_name(full_name: str) -> str:
    """Extrai nome curto da tabela (sem esquema)."""
    return full_name.split(".")[-1]


def _extract_blocks(ddl: str, pattern: str) -> list[str]:
    """Extrai blocos SQL que começam com pattern e terminam em ';' ou '$$;'."""
    results = []
    for m in re.finditer(pattern, ddl, re.IGNORECASE):
        start = m.start()
        rest = ddl[start:]
        end_match = re.search(r'\$\$\s*;', rest)
        if end_match:
            results.append(rest[:end_match.end()])
        else:
            end_idx = rest.find(';')
            if end_idx != -1:
                results.append(rest[:end_idx + 1])
    return results


def _parse_table_body(body: str, table: Table) -> None:
    """Parse do corpo de CREATE TABLE — colunas e constraints inline."""
    parts = _split_respecting_parens(body)

    for part in parts:
        part = part.strip()
        if not part:
            continue

        # Constraint inline (CONSTRAINT ck_...)
        cm = re.match(r'CONSTRAINT\s+(\w+)\s+(.*)', part, re.IGNORECASE | re.DOTALL)
        if cm:
            cname = cm.group(1)
            cdef = cm.group(2).strip()
            if re.match(r'CHECK', cdef, re.IGNORECASE):
                table.constraints.append(Constraint(name=cname, kind="CHECK", definition=cdef))
            continue

        # Coluna
        col_match = re.match(r'(\w+)\s+(.*)', part, re.DOTALL)
        if col_match:
            col_name = col_match.group(1)
            col_rest = col_match.group(2).strip()

            if col_name.upper() in ('CONSTRAINT', 'PRIMARY', 'FOREIGN', 'UNIQUE', 'CHECK', 'EXCLUDE'):
                continue

            col = Column(name=col_name, type="")

            type_match = re.match(
                r'(.*?)(?:\s+(?:NOT\s+NULL|NULL|DEFAULT|GENERATED|CONSTRAINT|CHECK)\b|$)',
                col_rest, re.IGNORECASE | re.DOTALL,
            )
            if type_match:
                col.type = type_match.group(1).strip()

            if re.search(r'\bNOT\s+NULL\b', col_rest, re.IGNORECASE):
                col.nullable = False

            def_match = re.search(
                r'\bDEFAULT\s+(.*?)(?:\s+NOT\s+NULL|\s+GENERATED|\s+CONSTRAINT|$)',
                col_rest, re.IGNORECASE | re.DOTALL,
            )
            if def_match:
                col.default = def_match.group(1).strip().rstrip(',')

            gen_match = re.search(
                r'GENERATED\s+ALWAYS\s+AS\s+\((.*?)\)\s+STORED',
                col_rest, re.IGNORECASE | re.DOTALL,
            )
            if gen_match:
                col.generated_expr = gen_match.group(1).strip()

            table.columns.append(col)


def _split_respecting_parens(text: str) -> list[str]:
    """Divide por vírgula respeitando parênteses aninhados."""
    parts = []
    depth = 0
    current: list[str] = []
    for ch in text:
        if ch == '(':
            depth += 1
            current.append(ch)
        elif ch == ')':
            depth -= 1
            current.append(ch)
        elif ch == ',' and depth == 0:
            parts.append(''.join(current))
            current = []
        else:
            current.append(ch)
    if current:
        parts.append(''.join(current))
    return parts


def _parse_callables(ddl: str) -> list[SQLCallable]:
    """Extrai todas as functions e procedures do DDL.

    Suporta dollar-quoting variável: $$, $_$, $BODY$, etc.
    Suporta keywords extras entre LANGUAGE e AS (IMMUTABLE, STRICT, etc.).
    """
    callables = []

    pattern = re.compile(
        r'CREATE\s+(FUNCTION|PROCEDURE)\s+([\w.]+)\s*\((.*?)\)\s*'
        r'(?:RETURNS\s+(.*?)\s+)?'
        r'LANGUAGE\s+(\w+)\s+.*?'
        r'AS\s+(\$\w*\$)\s*'       # captura o dollar-quote tag ($$, $_$, etc.)
        r'(.*?)'                     # captura o body (lazy)
        r'\6',                       # fecha com o mesmo dollar-quote tag
        re.IGNORECASE | re.DOTALL,
    )

    for m in pattern.finditer(ddl):
        kind = m.group(1).upper()
        name = m.group(2).replace('"', '').strip()
        if '.' in name:
            name = name.split('.')[-1]
        params = m.group(3).strip()
        returns = (m.group(4) or "").strip()
        language = m.group(5).strip()
        body = m.group(7).strip()

        callables.append(SQLCallable(
            name=name, kind=kind, params=params,
            returns=returns, language=language, body=body,
        ))

    return callables


def _find_primary_table(body: str, candidates: list[str]) -> str:
    """Dado o body de uma function, encontra a tabela 'principal'.

    Prioridade: INSERT INTO > UPDATE > DELETE FROM > FROM (primeiro).
    """
    body_lower = body.lower()

    for keyword in [r'insert\s+into', r'update\s+', r'delete\s+from']:
        for c in candidates:
            short = c.split('.')[-1]
            if re.search(keyword + r'\s+(?:[\w.]*\.)?' + re.escape(short) + r'\b', body_lower):
                return c

    for c in candidates:
        short = c.split('.')[-1]
        if re.search(r'\bfrom\s+(?:[\w.]*\.)?' + re.escape(short) + r'\b', body_lower):
            return c

    return candidates[0]


# ---------------------------------------------------------------------------
# Parser principal
# ---------------------------------------------------------------------------


def parse_ddl(ddl: str) -> ParsedDDL:
    """Faz parse do DDL PostgreSQL e retorna estrutura segmentada."""
    result = ParsedDDL()

    # --- 1. Extensions ---
    for m in re.finditer(
        r'CREATE\s+EXTENSION\s+IF\s+NOT\s+EXISTS\s+(\w+)(?:\s+WITH\s+SCHEMA\s+(\w+))?',
        ddl, re.IGNORECASE,
    ):
        ext = Extension(name=m.group(1), schema=m.group(2) or "public")
        result.extensions.append(ext)

    for m in re.finditer(
        r"COMMENT\s+ON\s+EXTENSION\s+(\w+)\s+IS\s+'([^']*)'",
        ddl, re.IGNORECASE,
    ):
        for ext in result.extensions:
            if ext.name == m.group(1):
                ext.comment = m.group(2)

    # --- 2. Sequences ---
    seq_map: dict[str, Sequence] = {}
    for m in re.finditer(
        r'CREATE\s+SEQUENCE\s+([\w.]+)\s*(.*?)(?=;)',
        ddl, re.IGNORECASE | re.DOTALL,
    ):
        seq_name = _normalize_table_name(m.group(1))
        body = m.group(2)
        seq = Sequence(name=seq_name)
        sm = re.search(r'START\s+WITH\s+(\d+)', body, re.IGNORECASE)
        if sm:
            seq.start = sm.group(1)
        sm = re.search(r'INCREMENT\s+BY\s+(\d+)', body, re.IGNORECASE)
        if sm:
            seq.increment = sm.group(1)
        sm = re.search(r'MAXVALUE\s+(\d+)', body, re.IGNORECASE)
        if sm:
            seq.maxvalue = sm.group(1)
        sm = re.search(r'CACHE\s+(\d+)', body, re.IGNORECASE)
        if sm:
            seq.cache = sm.group(1)
        seq_map[seq_name] = seq

    # --- 3. Tables ---
    for m in re.finditer(
        r'CREATE\s+TABLE\s+([\w.]+)\s*\((.*?)\)\s*;',
        ddl, re.IGNORECASE | re.DOTALL,
    ):
        full_name = _normalize_table_name(m.group(1))
        schema = full_name.split('.')[0]
        name = full_name.split('.')[-1]
        table = Table(schema=schema, name=name, full_name=full_name)

        body = m.group(2)
        _parse_table_body(body, table)

        for col in table.columns:
            if 'nextval' in col.default.lower():
                seq_ref = re.search(r"nextval\('([^']+)'", col.default)
                if seq_ref:
                    seq_full = _normalize_table_name(
                        seq_ref.group(1).replace("::regclass", "")
                    )
                    if seq_full in seq_map:
                        table.sequences.append(seq_map[seq_full])

        result.tables[full_name] = table

    # --- 4. ALTER TABLE constraints ---
    for m in re.finditer(
        r'ALTER\s+TABLE\s+(?:ONLY\s+)?([\w.]+)\s+ADD\s+CONSTRAINT\s+(\w+)\s+(.*?)(?=;)',
        ddl, re.IGNORECASE | re.DOTALL,
    ):
        tbl_name = _normalize_table_name(m.group(1))
        cname = m.group(2)
        cdef = m.group(3).strip()

        if tbl_name not in result.tables:
            continue

        table = result.tables[tbl_name]

        if re.match(r'PRIMARY\s+KEY', cdef, re.IGNORECASE):
            cols = re.search(r'\(([^)]+)\)', cdef)
            table.constraints.append(Constraint(
                name=cname, kind="PRIMARY KEY",
                definition=cols.group(1).strip() if cols else "",
            ))
        elif re.match(r'FOREIGN\s+KEY', cdef, re.IGNORECASE):
            fk_match = re.search(
                r'FOREIGN\s+KEY\s*\(([^)]+)\)\s*REFERENCES\s+([\w.]+)\s*\(([^)]+)\)',
                cdef, re.IGNORECASE,
            )
            if fk_match:
                table.constraints.append(Constraint(
                    name=cname, kind="FOREIGN KEY",
                    definition=fk_match.group(1).strip(),
                    references=(
                        f"{fk_match.group(2).strip()}({fk_match.group(3).strip()})"
                    ),
                ))
        elif re.match(r'UNIQUE', cdef, re.IGNORECASE):
            cols = re.search(r'\(([^)]+)\)', cdef)
            table.constraints.append(Constraint(
                name=cname, kind="UNIQUE",
                definition=cols.group(1).strip() if cols else "",
            ))
        elif re.match(r'CHECK', cdef, re.IGNORECASE):
            table.constraints.append(Constraint(
                name=cname, kind="CHECK", definition=cdef,
            ))

    # --- 5. Indexes ---
    for m in re.finditer(
        r'CREATE\s+(UNIQUE\s+)?INDEX\s+(\w+)\s+ON\s+([\w.]+)\s+USING\s+(\w+)\s*\(([^)]+)\)(.*?)(?=;)',
        ddl, re.IGNORECASE | re.DOTALL,
    ):
        is_unique = bool(m.group(1))
        idx_name = m.group(2)
        tbl_name = _normalize_table_name(m.group(3))
        method = m.group(4).strip().upper()
        columns = m.group(5).strip()
        rest = m.group(6).strip()

        where_clause = ""
        wm = re.search(r'WHERE\s+\(?(.*)', rest, re.IGNORECASE)
        if wm:
            where_clause = wm.group(1).rstrip(')')

        idx = Index(
            name=idx_name, table=tbl_name, columns=columns,
            unique=is_unique, method=method, where=where_clause,
        )
        if tbl_name in result.tables:
            result.tables[tbl_name].indexes.append(idx)

    # --- 6. Functions & Procedures ---
    callables = _parse_callables(ddl)

    # --- 7. Mapear callables → tabelas ---
    for c in callables:
        body_lower = c.body.lower()
        matched_tables: list[str] = []

        for full_name, table in result.tables.items():
            patterns = [
                table.full_name.lower(),
                table.name.lower(),
                f"{table.schema}.{table.name}".lower(),
            ]
            for pat in patterns:
                if re.search(r'\b' + re.escape(pat) + r'\b', body_lower):
                    matched_tables.append(full_name)
                    break

        if matched_tables:
            primary = _find_primary_table(c.body, matched_tables)
            table_obj = result.tables[primary]
            if c.kind == "FUNCTION":
                table_obj.functions.append(c)
            else:
                table_obj.procedures.append(c)
        else:
            result.global_functions.append(c)

    # --- 8. Grants ---
    for m in re.finditer(r'GRANT\s+(.*?)(?=;)', ddl, re.IGNORECASE | re.DOTALL):
        grant_text = m.group(1).strip()
        matched = False
        for full_name, table in result.tables.items():
            if table.name.lower() in grant_text.lower():
                table.grants.append(f"GRANT {grant_text}")
                matched = True
                break
        if not matched:
            result.global_grants.append(f"GRANT {grant_text}")

    # --- 9. Comments ---
    for m in re.finditer(
        r"COMMENT\s+ON\s+(TABLE|COLUMN)\s+([\w.]+)\s+IS\s+'([^']*)'",
        ddl, re.IGNORECASE,
    ):
        kind = m.group(1).upper()
        target = m.group(2).strip()
        comment = m.group(3)

        if kind == "TABLE":
            tbl = _normalize_table_name(target)
            if tbl in result.tables:
                result.tables[tbl].comments["_table"] = comment
        elif kind == "COLUMN":
            parts = target.rsplit(".", 1)
            if len(parts) == 2:
                tbl = _normalize_table_name(parts[0])
                col = parts[1]
                if tbl in result.tables:
                    result.tables[tbl].comments[col] = comment

    logger.info(
        "DDL parseado: %d extensões, %d tabelas, %d funções globais",
        len(result.extensions), len(result.tables), len(result.global_functions),
    )
    for full_name, tbl in result.tables.items():
        logger.debug(
            "  %s: %d cols, %d constraints, %d idx, %d funcs, %d procs",
            full_name, len(tbl.columns), len(tbl.constraints),
            len(tbl.indexes), len(tbl.functions), len(tbl.procedures),
        )

    return result
