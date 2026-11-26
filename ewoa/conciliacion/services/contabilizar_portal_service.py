"""Servicio para contabilizar documentos/movimientos desde el Portal de Conciliación.

POST /api/contabilidad/contabilizar/

Casos:
1. Documento ya existente (cufe / referencia) → encola puente contable.
2. Movimiento bancario (gastos/ingresos) → valida cuentas, usa parametrización
   por concepto y genera DocumentoCt con contrapartida en la cuenta del banco.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.conciliacion.errors.errores_conciliacion import (
    ConciliacionCuentasInvalidasError,
    ConciliacionParametroRequeridoError,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtPermissionError
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.contabilizacion_automatica_service import (
    buscar_por_concepto,
)
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.inventory.models.documentos import Documento, DocumentoElectronico
from ewoa.inventory.services.documento_interfaz_contabilidad_service import (
    DocumentoInterfazContabilidadService,
)


def _resolver_documento(item: dict[str, Any]) -> Documento | None:
    cufe = str(item.get("cufe") or "").strip()
    if cufe:
        doc_e = (
            DocumentoElectronico.objects.select_related("documento")
            .filter(cufe=cufe)
            .first()
        )
        if doc_e and doc_e.documento_id:
            return doc_e.documento

    referencia = str(item.get("referencia") or "").strip()
    if referencia:
        return (
            Documento.objects.filter(documento_externo=referencia, anulado=False)
            .order_by("id")
            .first()
        )
    return None


def _es_movimiento_bancario(item: dict[str, Any]) -> bool:
    """
    Clasifica gasto/ingreso bancario: requiere cuentas (evita falsos positivos).
    """
    if str(item.get("cufe") or "").strip():
        return False
    tiene_banco = bool(_campo_item(item, "cuentaBanco", "cuenta_banco"))
    tiene_contrapartida = bool(
        _campo_item(item, "cuentaContable", "cuenta_contable")
        or _campo_item(item, "tipoMovimiento", "tipo_movimiento")
    )
    return tiene_banco and tiene_contrapartida


def _campo_item(item: dict[str, Any], *nombres: str) -> str:
    for nombre in nombres:
        valor = str(item.get(nombre) or "").strip()
        if valor:
            return valor
    return ""


def _validar_campos_movimiento_bancario(item: dict[str, Any], idx: int) -> str | None:
    faltantes = []
    if not _campo_item(item, "fecha"):
        faltantes.append("fecha")
    if item.get("valor") in (None, ""):
        faltantes.append("valor")
    if not _campo_item(item, "descripcion", "concepto"):
        faltantes.append("descripcion")
    if not _campo_item(item, "tipoMovimiento", "tipo_movimiento"):
        faltantes.append("tipoMovimiento")
    # referencia: opcional en grupos de gastos (sin ref. bancaria única).
    # Si falta, se genera una traza GRP-… al contabilizar.
    if not _campo_item(item, "cuentaBanco", "cuenta_banco"):
        faltantes.append("cuentaBanco")
    if not _campo_item(item, "cuentaContable", "cuenta_contable"):
        faltantes.append("cuentaContable")
    if faltantes:
        return (
            f"Item {idx}: faltan campos requeridos para movimiento bancario: "
            f"{', '.join(faltantes)}."
        )
    return None


def _resolver_referencia_movimiento(item: dict[str, Any], idx: int) -> str:
    """Referencia de traza para documento_externo.

    No exige referencia bancaria real: un grupo de gastos puede enviar
    GRP-<idPortal> o dejar vacío y el ERP genera una estable.
    """
    referencia = _campo_item(item, "referencia")
    if referencia:
        return referencia[:50]
    fecha = _campo_item(item, "fecha")[:10] or "sin-fecha"
    concepto = _campo_item(item, "descripcion", "concepto")[:20] or "grupo"
    concepto_safe = "".join(ch if ch.isalnum() else "-" for ch in concepto).strip("-")
    return f"GRP-{fecha}-{concepto_safe}-{idx}"[:50]


def _resolver_cuenta_por_codigo(codigo: str) -> tuple[PlanDeCuentas | None, str | None]:
    cuenta_codigo = str(codigo or "").strip()
    if not cuenta_codigo:
        return None, "está vacía"
    cuenta = PlanDeCuentas.objects.filter(cuenta_contable=cuenta_codigo).first()
    if cuenta is None:
        return None, "no existe en el plan de cuentas de la empresa"
    if not cuenta.activo:
        return None, "está inactiva"
    if not cuenta.es_tipo_detalle:
        return None, "no es cuenta de detalle y no se puede mover"
    return cuenta, None


def _naturaleza_movimiento(raw: str) -> str | None:
    valor = str(raw or "").strip().upper()
    valor = valor.replace("É", "E").replace("é", "E")
    if valor in ("DEBITO", "D"):
        return DebitoCreditoChoices.DEBITO
    if valor in ("CREDITO", "C"):
        return DebitoCreditoChoices.CREDITO
    return None


def _contrapartida(naturaleza: str) -> str:
    if naturaleza == DebitoCreditoChoices.DEBITO:
        return DebitoCreditoChoices.CREDITO
    return DebitoCreditoChoices.DEBITO


def _parse_fecha(fecha_str: str) -> date:
    raw = str(fecha_str or "").strip()[:10]
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return datetime.strptime(raw, "%Y/%m/%d").date()


def _parse_valor(raw: Any) -> Decimal:
    texto = str(raw or "0").strip().replace(",", ".")
    return Decimal(texto)


def _validar_cuentas_lote(movimientos: list[dict[str, Any]]) -> None:
    """
    Valida todas las cuentas del lote antes de generar ningún asiento.
    """
    invalidas: list[dict[str, Any]] = []
    vistas: set[tuple[str, str, int]] = set()

    for idx, item in enumerate(movimientos):
        if not isinstance(item, dict) or not _es_movimiento_bancario(item):
            continue
        pares = (
            ("cuentaContable", _campo_item(item, "cuentaContable", "cuenta_contable")),
            ("cuentaBanco", _campo_item(item, "cuentaBanco", "cuenta_banco")),
        )
        for campo, codigo in pares:
            clave = (campo, codigo, idx)
            if clave in vistas:
                continue
            vistas.add(clave)
            if not codigo:
                continue
            _cuenta, motivo = _resolver_cuenta_por_codigo(codigo)
            if motivo:
                invalidas.append(
                    {
                        "indice": idx,
                        "campo": campo,
                        "cuenta": codigo,
                        "motivo": motivo,
                    }
                )

    if invalidas:
        raise ConciliacionCuentasInvalidasError(invalidas)


def _generar_asiento_bancario(user, item: dict[str, Any], idx: int) -> dict[str, Any]:
    concepto = _campo_item(item, "concepto", "descripcion")
    parametrizacion = buscar_por_concepto(concepto)
    if parametrizacion is None:
        return {
            "indice": idx,
            "referencia": _campo_item(item, "referencia"),
            "concepto": concepto,
            "estado": "error",
            "mensaje": (
                f"No hay parametrización de Contabilización automática para el "
                f"concepto '{concepto}'. Configúrela en Contabilidad → Utilidades."
            ),
        }

    cuenta_gasto, motivo_gasto = _resolver_cuenta_por_codigo(
        _campo_item(item, "cuentaContable", "cuenta_contable")
    )
    cuenta_banco, motivo_banco = _resolver_cuenta_por_codigo(
        _campo_item(item, "cuentaBanco", "cuenta_banco")
    )
    if motivo_gasto or cuenta_gasto is None:
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": f"La cuenta {_campo_item(item, 'cuentaContable', 'cuenta_contable')} {motivo_gasto}.",
        }
    if motivo_banco or cuenta_banco is None:
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": f"La cuenta {_campo_item(item, 'cuentaBanco', 'cuenta_banco')} {motivo_banco}.",
        }

    naturaleza = _naturaleza_movimiento(
        _campo_item(item, "tipoMovimiento", "tipo_movimiento")
    )
    if naturaleza is None:
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": "tipoMovimiento debe ser DEBITO o CREDITO.",
        }

    try:
        valor = _parse_valor(item.get("valor"))
        if valor <= 0:
            raise InvalidOperation("valor <= 0")
    except (InvalidOperation, TypeError, ValueError):
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": "El campo valor debe ser un número mayor que cero.",
        }

    try:
        fecha = _parse_fecha(_campo_item(item, "fecha"))
    except ValueError:
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": "fecha inválida. Use YYYY-MM-DD.",
        }

    centro_costo_id = getattr(parametrizacion.bodega, "centro_costo_id", None)
    if cuenta_gasto.requiere_centro_costo and not centro_costo_id:
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": (
                f"La cuenta {cuenta_gasto.cuenta_contable} requiere centro de costo. "
                "Asócielo a la bodega de la parametrización."
            ),
        }
    if cuenta_banco.requiere_centro_costo and not centro_costo_id:
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": (
                f"La cuenta {cuenta_banco.cuenta_contable} requiere centro de costo. "
                "Asócielo a la bodega de la parametrización."
            ),
        }

    observaciones = parametrizacion.observaciones or concepto
    referencia = _resolver_referencia_movimiento(item, idx)
    if DocumentoCt.objects.filter(documento_externo=referencia, anulado=False).exists():
        return {
            "indice": idx,
            "referencia": referencia,
            "concepto": concepto,
            "estado": "omitido",
            "mensaje": "Ya existe documento CT con esa referencia.",
        }
    try:
        documento = DocumentoCtService.adicionar(
            user,
            {
                "tipo_comprobante": parametrizacion.tipo_comprobante_id,
                "prefijo": parametrizacion.bodega.prefijo,
                "anio": fecha.year,
                "mes": fecha.month,
                "dia": fecha.day,
                "tercero": parametrizacion.tercero_id,
                "documento_externo": referencia,
                "observaciones": observaciones,
            },
        )

        def _payload_item(
            cuenta: PlanDeCuentas, naturaleza_linea: str
        ) -> dict[str, Any]:
            payload: dict[str, Any] = {
                "documento": documento.pk,
                "cuenta_contable": cuenta.pk,
                "valor_movimiento": valor,
                "debito_credito": naturaleza_linea,
                "observaciones": concepto[:200],
                "tercero": parametrizacion.tercero_id,
            }
            if cuenta.requiere_centro_costo and centro_costo_id:
                payload["centro_costo"] = centro_costo_id
            return payload

        DocumentoCtItemService.adicionar(
            user,
            _payload_item(cuenta_gasto, naturaleza),
            registrar_ajuste_manual=False,
        )
        DocumentoCtItemService.adicionar(
            user,
            _payload_item(cuenta_banco, _contrapartida(naturaleza)),
            registrar_ajuste_manual=False,
        )
        cerrado = DocumentoCtService.cerrar_edicion(user, documento.pk)
    except DocumentoCtPermissionError:
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": "El usuario no tiene permiso para generar documentos contables.",
        }
    except (PeriodoClosedError, PeriodoNotFoundError) as exc:
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": str(getattr(exc, "detail", None) or exc),
        }
    except ContabilidadError as exc:
        detalle = getattr(exc, "detail", None)
        if isinstance(detalle, dict):
            mensaje = str(detalle.get("message") or detalle)
        else:
            mensaje = str(exc)
        return {
            "indice": idx,
            "estado": "error",
            "mensaje": mensaje,
        }

    return {
        "indice": idx,
        "referencia": referencia,
        "concepto": concepto,
        "documento_ct_id": cerrado.pk,
        "prefijo": cerrado.prefijo,
        "numero_documento": cerrado.numero_documento,
        "estado": "contabilizado",
        "mensaje": (
            f"Se generó {cerrado.prefijo}-{cerrado.numero_documento} "
            f"con contrapartida en {cuenta_banco.cuenta_contable}."
        ),
    }


def contabilizar_desde_portal(user, movimientos_raw: Any) -> list[dict[str, Any]]:
    """Valida el lote y contabiliza.

    Si hay cuentas inválidas, no genera nada.
    """
    if movimientos_raw is None:
        raise ConciliacionParametroRequeridoError(
            "Se requiere un array de movimientos/documentos en el body."
        )
    if not isinstance(movimientos_raw, list):
        raise ConciliacionParametroRequeridoError("El body debe ser un array JSON.")
    if not movimientos_raw:
        raise ConciliacionParametroRequeridoError(
            "La lista de movimientos/documentos está vacía."
        )

    _validar_cuentas_lote(movimientos_raw)

    resultados: list[dict[str, Any]] = []
    with transaction.atomic():
        for idx, item in enumerate(movimientos_raw):
            if not isinstance(item, dict):
                resultados.append(
                    {
                        "indice": idx,
                        "estado": "error",
                        "mensaje": "Cada item del body debe ser un objeto JSON.",
                    }
                )
                continue

            # Banco primero: evita que una referencia coincida con Documento.documento_externo
            # y encole inventario en lugar de generar el asiento bancario.
            if _es_movimiento_bancario(item):
                msg_validacion = _validar_campos_movimiento_bancario(item, idx)
                if msg_validacion:
                    resultados.append(
                        {
                            "indice": idx,
                            "estado": "error",
                            "mensaje": msg_validacion,
                        }
                    )
                    continue
                resultados.append(_generar_asiento_bancario(user, item, idx))
                continue

            documento = _resolver_documento(item)
            if documento is not None:
                resp = DocumentoInterfazContabilidadService.encolar_si_aplica(
                    user,
                    documento,
                    momento="cerrar",
                )
                resultados.append(
                    {
                        "indice": idx,
                        "documento_id": documento.id,
                        "cufe": str(item.get("cufe") or ""),
                        "referencia": str(item.get("referencia") or ""),
                        "estado": (
                            "encolado" if bool(resp.get("encolado")) else "omitido"
                        ),
                        "detalle": resp,
                    }
                )
                continue

            resultados.append(
                {
                    "indice": idx,
                    "cufe": str(item.get("cufe") or ""),
                    "referencia": str(item.get("referencia") or ""),
                    "estado": "no_encontrado",
                    "mensaje": "No se encontró documento en ERP por CUFE o referencia.",
                }
            )

        if any(r.get("estado") == "error" for r in resultados):
            transaction.set_rollback(True)
            for item_res in resultados:
                if item_res.get("estado") in ("contabilizado", "encolado"):
                    item_res["estado"] = "revertido"
                    item_res["mensaje"] = (
                        "No se generó la contabilización porque otro movimiento "
                        "del lote presentó error."
                    )

    return resultados
