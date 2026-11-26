"""Carga del PUC base desde CSV al modelo PlanDeCuentas.

Fuente operativa: contabilidad/sql/PUC.csv (export del plan-de-cuentas.xlsx).
El admin SaaS invoca `poblar_plan_de_cuentas` al provisionar cada empresa nueva.
"""

from __future__ import annotations

import csv
import os
from typing import Any

from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)

_CLASES_PUC: tuple[tuple[str, str, str], ...] = (
    ("1", "Activo", NaturalezaChoices.DEBITO),
    ("2", "Pasivo", NaturalezaChoices.CREDITO),
    ("3", "Patrimonio", NaturalezaChoices.CREDITO),
    ("4", "Ingresos", NaturalezaChoices.CREDITO),
    ("5", "Gastos", NaturalezaChoices.DEBITO),
    ("6", "Costos de venta", NaturalezaChoices.DEBITO),
    ("7", "Costos de producción u operación", NaturalezaChoices.DEBITO),
    ("8", "Cuentas de orden deudoras", NaturalezaChoices.DEBITO),
    ("9", "Cuentas de orden acreedoras", NaturalezaChoices.CREDITO),
)

_CUENTA_MARCA_CARGA = "110505"


def ruta_csv_puc() -> str:
    return os.path.join(
        os.path.dirname(__file__),
        "..",
        "sql",
        "PUC.csv",
    )


def puc_ya_cargado() -> bool:
    return PlanDeCuentas.objects.filter(cuenta_contable=_CUENTA_MARCA_CARGA).exists()


def _codigo_padre(cuenta: str) -> str | None:
    if len(cuenta) <= 1:
        return None
    if len(cuenta) == 2:
        return cuenta[0]
    return cuenta[:-2]


def _tipo_por_codigo(cuenta: str, tipo_csv: str = "") -> str:
    if len(cuenta) in (1, 2, 4):
        return TipoCuentaChoices.MAYOR
    tipo_norm = (tipo_csv or "").strip().upper()
    if tipo_norm in ("S", TipoCuentaChoices.MAYOR):
        return TipoCuentaChoices.MAYOR
    return TipoCuentaChoices.DETALLE


def _naturaleza_por_codigo(cuenta: str, valor_origen: str) -> str:
    valor = (valor_origen or "").strip().upper()
    if valor in (NaturalezaChoices.DEBITO, NaturalezaChoices.CREDITO):
        return valor
    clase = cuenta[0]
    if clase in "2349":
        return NaturalezaChoices.CREDITO
    return NaturalezaChoices.DEBITO


def _flag_sn(valor: str) -> bool:
    return (valor or "").strip().upper() == "S"


def _leer_filas_csv(ruta: str) -> list[dict[str, str]]:
    filas: list[dict[str, str]] = []
    with open(ruta, newline="", encoding="latin-1") as archivo:
        for row in csv.DictReader(archivo):
            filas.append(
                {
                    "cuenta": (row.get("CUENTA") or "").strip().strip('"'),
                    "descripcion": (row.get("DESCRIPCION") or "").strip().strip('"'),
                    "tipo_cuenta": (row.get("TIPOCUENTA") or "").strip().strip('"'),
                    "naturaleza": (row.get("NATURALEZA") or "").strip().strip('"'),
                    "requiere_nit": (row.get("REQUIERENIT") or "").strip().strip('"'),
                    "requiere_centro_costo": (row.get("REQUIERECENTRODECOSTO") or "")
                    .strip()
                    .strip('"'),
                }
            )
    return [f for f in filas if f["cuenta"]]


def _construir_registros(filas_csv: list[dict[str, str]]) -> list[dict[str, Any]]:
    registros: list[dict[str, Any]] = []

    for codigo, descripcion, naturaleza in _CLASES_PUC:
        registros.append(
            {
                "cuenta": codigo,
                "descripcion": descripcion,
                "tipo_cuenta": TipoCuentaChoices.MAYOR,
                "naturaleza": naturaleza,
                "requiere_nit": False,
                "requiere_centro_costo": False,
            }
        )

    for fila in filas_csv:
        cuenta = fila["cuenta"]
        tipo = _tipo_por_codigo(cuenta, fila.get("tipo_cuenta", ""))

        if tipo == TipoCuentaChoices.MAYOR:
            requiere_nit = False
            requiere_centro = False
        elif cuenta[0] in "4567":
            # Todas las cuentas de detalle de las clases 4, 5, 6 y 7 deben pedir NIT y centro de costo
            requiere_nit = True
            requiere_centro = True
        else:
            requiere_nit = _flag_sn(fila["requiere_nit"])
            requiere_centro = _flag_sn(fila["requiere_centro_costo"])

        registros.append(
            {
                "cuenta": cuenta,
                "descripcion": fila["descripcion"][:250],
                "tipo_cuenta": tipo,
                "naturaleza": _naturaleza_por_codigo(cuenta, fila["naturaleza"]),
                "requiere_nit": requiere_nit,
                "requiere_centro_costo": requiere_centro,
            }
        )

    return sorted(registros, key=lambda item: (len(item["cuenta"]), item["cuenta"]))


def cargar_plan_de_cuentas_desde_registros(
    registros: list[dict[str, Any]],
    *,
    using: str | None = None,
    only_create: bool = False,
) -> tuple[int, list[str]]:
    """Inserta o actualiza cuentas en orden jerárquico (padre antes que hijo)."""
    cuentas_por_codigo: dict[str, PlanDeCuentas] = {}
    manager = PlanDeCuentas.objects.using(using) if using else PlanDeCuentas.objects
    duplicados: list[str] = []
    aplicadas = 0

    ordenados = sorted(
        registros,
        key=lambda item: (len(item["cuenta"]), item["cuenta"]),
    )

    for datos in ordenados:
        codigo = datos["cuenta"]
        if only_create and manager.filter(cuenta_contable=codigo).exists():
            duplicados.append(codigo)
            continue

        padre_codigo = _codigo_padre(codigo)
        cuenta_padre = (
            cuentas_por_codigo.get(padre_codigo) if padre_codigo else None
        )

        cuenta, _ = manager.update_or_create(
            cuenta_contable=codigo,
            defaults={
                "descripcion": datos["descripcion"],
                "tipo_cuenta": datos["tipo_cuenta"],
                "naturaleza": datos["naturaleza"],
                "requiere_nit": datos["requiere_nit"],
                "requiere_centro_costo": datos["requiere_centro_costo"],
                "cuenta_padre": cuenta_padre,
                "activo": True,
            },
        )
        cuentas_por_codigo[codigo] = cuenta
        aplicadas += 1

    return aplicadas, duplicados


def cargar_plan_de_cuentas_desde_csv(
    ruta: str | None = None,
    *,
    using: str | None = None,
) -> tuple[int, int]:
    """
    Inserta o actualiza el PUC completo.

    Args:
        ruta: Ruta al CSV; por defecto contabilidad/sql/PUC.csv.
        using: Alias de BD (ej. empresa_15). Si es None, usa la conexión activa.

    Returns:
        (registros_procesados, total_en_tabla)
    """
    ruta_final = ruta or ruta_csv_puc()
    if not os.path.exists(ruta_final):
        raise FileNotFoundError(f"No se encontró el archivo PUC: {ruta_final}")

    registros = _construir_registros(_leer_filas_csv(ruta_final))
    aplicadas, _ = cargar_plan_de_cuentas_desde_registros(registros, using=using)
    manager = PlanDeCuentas.objects.using(using) if using else PlanDeCuentas.objects
    return aplicadas, manager.count()
