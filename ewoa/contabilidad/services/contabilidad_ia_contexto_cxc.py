"""
Contexto JSON y líneas fijas para contabilización IA CxC.
"""

from __future__ import annotations

from typing import Any

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.services.contabilidad_ia_contexto_inventario import (
    cargar_cuentas_lineas,
    lineas_fijas_a_json,
    normalizar_entero,
    serializar_bloque,
)
from ewoa.contabilidad.services.contabilidad_ia_operacion_cxc import (
    resolver_operacion_contabilidad_ia_cxc,
)
from ewoa.contabilidad.services.motor_reglas_contables.cxc_v1 import MotorReglasCxcV1
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.cxc.models.recibo import ReciboCaja


def preparar_paquete_ia_cxc(recibo: ReciboCaja) -> tuple[ReciboCaja, str]:
    operacion = resolver_operacion_contabilidad_ia_cxc(recibo)
    return recibo, operacion


def generar_lineas_fijas_cxc(recibo: ReciboCaja) -> list[LineaAsientoPropuesta]:
    return MotorReglasCxcV1.generar_lineas(recibo)


def construir_contexto_json_cxc(recibo: ReciboCaja, operacion: str) -> dict[str, Any]:
    tercero = recibo.tercero
    facturas: list[dict[str, Any]] = []
    for det in recibo.facturas_pagadas.select_related("documento").all():
        doc = det.documento
        facturas.append(
            {
                "documento_id": doc.pk if doc else None,
                "prefijo": str(getattr(doc, "prefijo", "") or ""),
                "numero": str(getattr(doc, "numero_documento", "") or ""),
                "valor_pagado": normalizar_entero(det.valor_pagado),
                "descuento": normalizar_entero(det.valor_descuento),
                "retefuente": normalizar_entero(det.valor_retefuente),
                "reteica": normalizar_entero(det.valor_reteica),
                "ajuste_al_peso": normalizar_entero(det.ajuste_al_peso),
            }
        )
    cobros: list[dict[str, Any]] = []
    for mov in recibo.cuentas_bancarias.select_related("forma_pago").all():
        cobros.append(
            {
                "forma_pago_id": mov.forma_pago_id,
                "valor_recibido": normalizar_entero(mov.valor_recibido),
            }
        )
    return {
        "operacion": operacion,
        "origen": "cxc",
        "tipo_documento_recibo": str(recibo.tipo_documento_recibo or ""),
        "recibo_id": recibo.pk,
        "numero_recibo": recibo.numero_recibo,
        "fecha": recibo.fecha.isoformat() if recibo.fecha else "",
        "tercero": {
            "id": tercero.pk if tercero else None,
            "nit": str(getattr(tercero, "nit", "") or ""),
            "nombre": str(getattr(tercero, "descripcion", "") or ""),
        },
        "valor_excedente": normalizar_entero(recibo.valor_excedente),
        "valor_anticipo_aplicado": normalizar_entero(recibo.valor_anticipo_aplicado),
        "ajuste_al_peso_cabecera": normalizar_entero(recibo.ajuste_al_peso),
        "facturas_pagadas": facturas,
        "cobros": cobros,
    }


def preparar_lineas_fijas_json(
    recibo: ReciboCaja,
) -> tuple[list[LineaAsientoPropuesta], list]:
    lineas = generar_lineas_fijas_cxc(recibo)
    cuentas = cargar_cuentas_lineas(lineas)
    return lineas, lineas_fijas_a_json(lineas, cuentas)


def validar_operacion_cxc_ia(operacion: str) -> None:
    if operacion == "otro":
        raise ContabilizarDocumentoReglaError(
            "CTBIA_012",
            (
                "Este tipo de movimiento de cartera no admite contabilización "
                "con IA. Use parametrización (reglas) o contabilice el recibo "
                "manualmente desde Contabilidad."
            ),
        )


def armar_user_prompt_cxc(
    *,
    instrucciones: str,
    contexto: dict[str, Any],
    candidatas: list[dict[str, Any]],
    fijas: list[dict[str, Any]],
) -> str:
    return (
        f"<instrucciones_empresa>\n{instrucciones}\n</instrucciones_empresa>\n\n"
        f"<contexto>\n{serializar_bloque(contexto)}\n</contexto>\n\n"
        f"<cuentas_candidatas>\n{serializar_bloque(candidatas)}"
        "\n</cuentas_candidatas>\n\n"
        f"<lineas_fijas>\n{serializar_bloque(fijas)}\n</lineas_fijas>\n\n"
        "<ejemplos_memoria>\n[]\n</ejemplos_memoria>\n\n"
        "Operación de cartera CxC: el asiento completo está en lineas_fijas. "
        "No agregues líneas de contrapartida. Devuelve lineas vacío y "
        "confianza_global alta si las fijas cuadran. Responde solo JSON."
    )
