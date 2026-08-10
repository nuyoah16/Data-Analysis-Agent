#!/usr/bin/env python3
"""Conservative SQL guard for the demo query runner.

This is intentionally fail-closed. Database read-only credentials remain the
authoritative security boundary; this module prevents common accidental writes
before a query reaches the database client.
"""

from __future__ import annotations

from dataclasses import dataclass


class SQLGuardError(ValueError):
    """Raised when a query is not safe for the read-only runner."""


@dataclass(frozen=True)
class Token:
    value: str
    kind: str

    @property
    def upper(self) -> str:
        return self.value.upper()


ALLOWED_ROOTS = {"SELECT", "WITH", "SHOW", "DESCRIBE", "DESC", "EXPLAIN"}

FORBIDDEN_KEYWORDS = {
    "ALTER",
    "ANALYZE",
    "ATTACH",
    "BEGIN",
    "CALL",
    "COMMIT",
    "COPY",
    "CREATE",
    "DELETE",
    "DETACH",
    "DO",
    "DROP",
    "EXEC",
    "EXECUTE",
    "GRANT",
    "HANDLER",
    "INSERT",
    "INTO",
    "KILL",
    "LOAD",
    "LOCK",
    "MERGE",
    "PRAGMA",
    "REPLACE",
    "RESET",
    "REVOKE",
    "ROLLBACK",
    "SAVEPOINT",
    "SET",
    "TRUNCATE",
    "UNLOAD",
    "UNLOCK",
    "UPDATE",
    "USE",
    "VACUUM",
}

FORBIDDEN_FUNCTIONS = {
    "BENCHMARK",
    "DBLINK_EXEC",
    "GET_LOCK",
    "LOAD_EXTENSION",
    "LOAD_FILE",
    "LO_EXPORT",
    "LO_IMPORT",
    "PG_READ_BINARY_FILE",
    "PG_READ_FILE",
    "PG_SLEEP",
    "PG_WRITE_FILE",
    "READFILE",
    "RELEASE_LOCK",
    "SLEEP",
    "WRITEFILE",
}


def _consume_quoted(sql: str, start: int, quote: str) -> int:
    index = start + 1
    while index < len(sql):
        if sql[index] == "\\" and index + 1 < len(sql):
            index += 2
            continue
        if sql[index] == quote:
            if index + 1 < len(sql) and sql[index + 1] == quote:
                index += 2
                continue
            return index + 1
        index += 1
    raise SQLGuardError("Unterminated quoted value")


def tokenize(sql: str) -> list[Token]:
    tokens: list[Token] = []
    index = 0

    while index < len(sql):
        char = sql[index]
        next_char = sql[index + 1] if index + 1 < len(sql) else ""

        if char.isspace():
            index += 1
            continue
        if char == "-" and next_char == "-":
            newline = sql.find("\n", index + 2)
            index = len(sql) if newline == -1 else newline + 1
            continue
        if char == "#":
            newline = sql.find("\n", index + 1)
            index = len(sql) if newline == -1 else newline + 1
            continue
        if char == "/" and next_char == "*":
            if index + 2 < len(sql) and sql[index + 2] == "!":
                raise SQLGuardError("Executable comments are not allowed")
            end = sql.find("*/", index + 2)
            if end == -1:
                raise SQLGuardError("Unterminated block comment")
            index = end + 2
            continue
        if char in {"'", '"'}:
            end = _consume_quoted(sql, index, char)
            tokens.append(Token(sql[index:end], "quoted"))
            index = end
            continue
        if char == "`":
            end = _consume_quoted(sql, index, char)
            tokens.append(Token(sql[index:end], "identifier"))
            index = end
            continue
        if char.isalpha() or char == "_":
            end = index + 1
            while end < len(sql) and (sql[end].isalnum() or sql[end] in {"_", "$"}):
                end += 1
            tokens.append(Token(sql[index:end], "word"))
            index = end
            continue

        tokens.append(Token(char, "symbol"))
        index += 1

    return tokens


def prepare_readonly_sql(sql: str, max_rows: int = 1_000) -> str:
    if max_rows <= 0:
        raise SQLGuardError("max_rows must be a positive integer")

    stripped = sql.strip()
    if not stripped:
        raise SQLGuardError("SQL query is empty")

    tokens = tokenize(stripped)
    if not tokens:
        raise SQLGuardError("SQL query contains no executable statement")

    semicolons = [position for position, token in enumerate(tokens) if token.value == ";"]
    if len(semicolons) > 1 or (semicolons and semicolons[0] != len(tokens) - 1):
        raise SQLGuardError("Only one SQL statement is allowed")
    if semicolons:
        if not stripped.endswith(";"):
            raise SQLGuardError("Comments after the statement terminator are not allowed")
        stripped = stripped[:-1].rstrip()
        tokens = tokens[:-1]

    word_tokens = [token for token in tokens if token.kind == "word"]
    if not word_tokens or word_tokens[0].upper not in ALLOWED_ROOTS:
        root = word_tokens[0].upper if word_tokens else "UNKNOWN"
        raise SQLGuardError(f"Statement type {root} is not allowed")

    keywords = {token.upper for token in word_tokens}
    forbidden = sorted(keywords & FORBIDDEN_KEYWORDS)
    if forbidden:
        raise SQLGuardError(f"Forbidden SQL keyword: {forbidden[0]}")

    forbidden_functions = sorted(keywords & FORBIDDEN_FUNCTIONS)
    if forbidden_functions:
        raise SQLGuardError(f"Forbidden SQL function: {forbidden_functions[0]}")

    root = word_tokens[0].upper
    if root == "WITH" and "SELECT" not in keywords:
        raise SQLGuardError("WITH statements must terminate in a SELECT query")
    if root == "EXPLAIN" and not ({"SELECT", "WITH"} & keywords):
        raise SQLGuardError("EXPLAIN is only allowed for SELECT queries")

    if root in {"SELECT", "WITH"}:
        return (
            "SELECT * FROM (\n"
            f"{stripped}\n"
            f") AS _openclaw_readonly_query LIMIT {max_rows};"
        )

    return f"{stripped};"
