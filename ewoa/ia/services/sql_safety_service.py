"""Validación de consultas SQL de solo lectura antes de ejecutar."""

from __future__ import annotations

import re
from typing import FrozenSet

from ewoa.ia.errors.errores_ia import IaSqlNoSeguraError

# Palabras prohibidas (DDL/DML y ejecución)
_FORBIDDEN_KEYWORDS: FrozenSet[str] = frozenset(
    {
        "insert",
        "update",
        "delete",
        "drop",
        "truncate",
        "alter",
        "create",
        "exec",
        "execute",
        "call",
        "grant",
        "revoke",
        "copy",
        "merge",
        "replace",
        "into",
        "attach",
        "detach",
        "pragma",
        "vacuum",
    }
)

# Tablas permitidas (nombres físicos PostgreSQL; ver schema_metadata_nefer.json v1.1)
_DEFAULT_ALLOWED_TABLES: FrozenSet[str] = frozenset(
    {
        # Catálogos (resolución nombre → id para reportes y chat)
        "inp_producto",
        "inp_producto_grupo",
        "inp_producto_subgrupo",
        "inp_bodega",
        "inp_tipo_documento",
        "inp_unidad_medida",
        "inp_tipo_inventario",
        "common_tercero",
        "ttp_vendedor",
        "ttp_forma_pago",
        "ttp_dian_tarifa_iva",
        "ttp_ciudad",
        "ttp_tipo_tercero",
        "ttp_dian_tipo_identificacion",
        # Documentos y ventas (consultas analíticas)
        "inm_documento",
        "inm_documento_item",
        "ine_saldo_producto",
        # Otros
        "ttp_periodo",
    }
)

_MAX_SQL_LENGTH = 8000
_DEFAULT_ROW_LIMIT = 500

# Funciones SQL cuyo argumento incluye la palabra FROM (no es cláusula FROM).
_FUNCTIONS_WITH_INNER_FROM: FrozenSet[str] = frozenset(
    {"extract", "substring", "trim", "overlay", "position", "xmlserialize"}
)


class IaSqlSafetyService:
    @staticmethod
    def validate(sql: str, *, allowed_tables: FrozenSet[str] | None = None) -> str:
        if not sql or not str(sql).strip():
            raise IaSqlNoSeguraError(motivo="consulta vacía")

        normalized = " ".join(str(sql).strip().split())
        if len(normalized) > _MAX_SQL_LENGTH:
            raise IaSqlNoSeguraError(motivo="consulta demasiado larga")

        if ";" in normalized.rstrip(";"):
            raise IaSqlNoSeguraError(motivo="solo se permite una sentencia SQL")

        lower = normalized.lower()
        if not (lower.startswith("select ") or lower.startswith("with ")):
            raise IaSqlNoSeguraError(motivo="solo se permiten consultas SELECT")

        tokens = re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", lower)
        for token in tokens:
            if token in _FORBIDDEN_KEYWORDS:
                raise IaSqlNoSeguraError(
                    motivo=f"palabra clave no permitida: {token.upper()}"
                )

        allow = allowed_tables or _DEFAULT_ALLOWED_TABLES
        referenced = IaSqlSafetyService._extract_table_names(lower)
        cte_names = IaSqlSafetyService._extract_cte_names(lower)
        referenced -= cte_names
        if referenced:
            desconocidas = referenced - allow
            if desconocidas:
                raise IaSqlNoSeguraError(
                    motivo=f"tablas no permitidas: {', '.join(sorted(desconocidas))}"
                )

        IaSqlSafetyService._reject_limit_before_set_operator(lower)
        return IaSqlSafetyService._ensure_limit(normalized)

    @staticmethod
    def _reject_limit_before_set_operator(sql_lower: str) -> None:
        """PostgreSQL no permite LIMIT en una rama antes de UNION/INTERSECT/EXCEPT."""
        if re.search(
            r"\blimit\s+\d+\s+(union\s+(all\s+)?|intersect|except\b)",
            sql_lower,
        ):
            raise IaSqlNoSeguraError(
                motivo=(
                    "LIMIT no puede ir antes de UNION/INTERSECT/EXCEPT. "
                    "Use una sola SELECT o aplique LIMIT al final de toda la consulta."
                )
            )

    @staticmethod
    def _extract_cte_names(sql_lower: str) -> set[str]:
        """
        Nombres definidos en WITH ... AS (...).
        No son tablas físicas; se excluyen de la lista de tablas referenciadas.
        """
        sql = sql_lower.strip()
        if not sql.startswith("with "):
            return set()

        pos = 5
        if sql[pos:].startswith("recursive "):
            pos += len("recursive ")

        ctes: set[str] = set()
        while pos < len(sql):
            while pos < len(sql) and sql[pos] in " \t\n\r,":
                pos += 1
            if pos >= len(sql):
                break

            id_match = re.match(r"[a-z_][a-z0-9_]*", sql[pos:])
            if not id_match:
                break
            cte_name = id_match.group(0)
            pos += id_match.end()

            while pos < len(sql) and sql[pos] in " \t\n\r":
                pos += 1

            as_paren = re.match(r"as\s*\(", sql[pos:], re.IGNORECASE)
            if not as_paren:
                break
            ctes.add(cte_name)
            pos += as_paren.end()

            depth = 1
            while pos < len(sql) and depth > 0:
                if sql[pos] == "(":
                    depth += 1
                elif sql[pos] == ")":
                    depth -= 1
                pos += 1

            # Siguiente CTE (tras coma) o SELECT principal (sale del bucle) .
            continue

        return ctes

    @staticmethod
    def _strip_function_calls_with_inner_from(sql_lower: str) -> str:
        """
        Elimina llamadas como EXTRACT(ISODOW FROM fecha) antes de buscar tablas,
        para que FROM dentro de la función no se confunda con cláusula FROM.
        """
        result: list[str] = []
        i = 0
        length = len(sql_lower)

        while i < length:
            matched = False
            for fn_name in _FUNCTIONS_WITH_INNER_FROM:
                if not sql_lower.startswith(fn_name, i):
                    continue
                if i > 0 and (sql_lower[i - 1].isalnum() or sql_lower[i - 1] == "_"):
                    continue
                j = i + len(fn_name)
                while j < length and sql_lower[j] in " \t\n\r":
                    j += 1
                if j >= length or sql_lower[j] != "(":
                    continue

                depth = 0
                k = j
                while k < length:
                    char = sql_lower[k]
                    if char == "(":
                        depth += 1
                    elif char == ")":
                        depth -= 1
                        if depth == 0:
                            result.append(" ")
                            i = k + 1
                            matched = True
                            break
                    k += 1
                break

            if matched:
                continue
            result.append(sql_lower[i])
            i += 1

        return "".join(result)

    @staticmethod
    def _extract_table_names(sql_lower: str) -> set[str]:
        sql_for_scan = IaSqlSafetyService._strip_function_calls_with_inner_from(
            sql_lower
        )
        tables: set[str] = set()
        for match in re.finditer(
            r"\b(?:from|join)\s+([a-z_][a-z0-9_]*)",
            sql_for_scan,
            flags=re.IGNORECASE,
        ):
            tables.add(match.group(1))
        return tables

    @staticmethod
    def _ensure_limit(sql: str) -> str:
        lower = sql.lower()
        has_set_operator = bool(
            re.search(r"\bunion\s+(all\s+)?|\bintersect\b|\bexcept\b", lower)
        )
        if has_set_operator:
            if re.search(r"\blimit\s+\d+\s*$", sql.rstrip(), flags=re.IGNORECASE):
                return sql
            return f"{sql.rstrip()} LIMIT {_DEFAULT_ROW_LIMIT}"
        if re.search(r"\blimit\s+\d+", sql, flags=re.IGNORECASE):
            return sql
        return f"{sql.rstrip()} LIMIT {_DEFAULT_ROW_LIMIT}"
