"""
models/ddl.py — Dataclasses que representam objetos DDL do PostgreSQL.

Usados pelo helpers/ddl_parser.py para estruturar o resultado do parse.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Extension:
    name: str
    schema: str
    comment: str = ""


@dataclass
class Column:
    name: str
    type: str
    nullable: bool = True
    default: str = ""
    generated_expr: str = ""
    check_inline: str = ""


@dataclass
class Constraint:
    name: str
    kind: str  # PRIMARY KEY, FOREIGN KEY, UNIQUE, CHECK
    definition: str  # colunas ou expressão
    references: str = ""  # para FK: tabela(col) referenciada


@dataclass
class Index:
    name: str
    table: str
    columns: str
    unique: bool = False
    method: str = "btree"
    where: str = ""


@dataclass
class Sequence:
    name: str
    start: str = "1"
    increment: str = "1"
    minvalue: str = ""
    maxvalue: str = ""
    cache: str = "1"


@dataclass
class SQLCallable:
    """Representa uma Function ou Procedure."""
    name: str
    kind: str  # "FUNCTION" ou "PROCEDURE"
    params: str
    returns: str = ""
    language: str = ""
    body: str = ""


@dataclass
class Table:
    schema: str
    name: str
    full_name: str
    columns: list[Column] = field(default_factory=list)
    constraints: list[Constraint] = field(default_factory=list)
    indexes: list[Index] = field(default_factory=list)
    sequences: list[Sequence] = field(default_factory=list)
    functions: list[SQLCallable] = field(default_factory=list)
    procedures: list[SQLCallable] = field(default_factory=list)
    grants: list[str] = field(default_factory=list)
    comments: dict[str, str] = field(default_factory=dict)  # col_or_table -> comment


@dataclass
class ParsedDDL:
    extensions: list[Extension] = field(default_factory=list)
    tables: dict[str, Table] = field(default_factory=dict)  # full_name -> Table
    global_functions: list[SQLCallable] = field(default_factory=list)
    global_grants: list[str] = field(default_factory=list)
