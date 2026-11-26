"""Importación masiva de plan de cuentas desde Excel (orden jerárquico PUC)."""

from __future__ import annotations

from typing import Any

from django.db import transaction

from ewoa.contabilidad.errors import PlanDeCuentasDatosInvalidosError
from ewoa.contabilidad.services.poblar_plan_de_cuentas_loader import (
    cargar_plan_de_cuentas_desde_registros,
)
from ewoa.contabilidad.utils.puc_cuenta import ordenar_staging_plan_de_cuentas
from ewoa.importer.models.contabilidad import ImportarContabilidadPlanDeCuentas
from ewoa.importer.utils import _fila_excel_importacion, obtener_titulo_campo


def importar_plan_de_cuentas_masivo(
    instances: list[ImportarContabilidadPlanDeCuentas],
    *,
    errores_parsing: list[dict[str, Any]],
    only_create: bool = False,
) -> dict[str, Any]:
    ordenar_staging_plan_de_cuentas(instances)

    errores_detalle = list(errores_parsing)
    registros: list[dict[str, Any]] = []
    cant_con_error = len(errores_parsing)

    for import_instance in instances:
        fila = _fila_excel_importacion(import_instance, 0)
        try:
            registros.append(import_instance.obtener_registro_carga_masiva())
        except PlanDeCuentasDatosInvalidosError as exc:
            cant_con_error += 1
            campo = "cuenta_contable"
            errs = (getattr(exc, "detail", None) or {}).get("errors") or []
            if errs and errs[0].get("field"):
                campo = str(errs[0]["field"])
            titulo = obtener_titulo_campo(import_instance, campo)
            errores_detalle.append(
                {
                    "fila": fila,
                    "columna": titulo,
                    "valor": getattr(import_instance, campo, ""),
                    "error": errs[0]["message"] if errs else str(exc),
                    "tipo_error": "Validación",
                }
            )

    cant_creados = 0
    if registros:
        with transaction.atomic():
            procesados, duplicados = cargar_plan_de_cuentas_desde_registros(
                registros,
                only_create=only_create,
            )
            cant_creados = procesados
            for codigo in duplicados:
                cant_con_error += 1
                errores_detalle.append(
                    {
                        "fila": 0,
                        "columna": "Cuenta contable",
                        "valor": codigo,
                        "error": f'Ya existe cuenta contable "{codigo}".',
                        "tipo_error": "Duplicado",
                    }
                )

    return {
        "cant_procesados": len(instances) + len(errores_parsing),
        "cant_creados": cant_creados,
        "cant_con_error": cant_con_error,
        "errores_detalle": errores_detalle,
    }
