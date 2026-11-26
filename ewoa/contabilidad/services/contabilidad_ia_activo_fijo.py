"""
Preparación y validación AF para contabilización IA (sin cuenta activo fija).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContable,
)
from ewoa.contabilidad.services.motor_reglas_contables.activo_fijo_reglas_v1 import (
    ParametrosLineaActivoFijo,
    _codigo_activo,
    _obtener_y_validar_activo,
    _obtener_y_validar_tipo_activo,
    _obtener_y_validar_valor_activo,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_documento,
)

if TYPE_CHECKING:
    from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (  # noqa: E501
        ContextoMotorInventario,
    )


def _resolver_registro_ia(
    tipo_id: int,
    *,
    activo,
    doc_label: str,
    valor_iva,
) -> TipoActivoFijoCuentaContable:
    registro = (
        TipoActivoFijoCuentaContable.objects.filter(tipo_activo_fijo_id=tipo_id)
        .select_related(
            "tipo_activo_fijo",
            "cuenta_contable_activo",
            "cuenta_contable_iva",
        )
        .first()
    )
    if registro is not None:
        return registro
    if valor_iva > 0:
        codigo_activo = _codigo_activo(activo)
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_041",
            (
                f'En {doc_label}, el activo fijo "{codigo_activo}" tiene IVA, '
                "pero su tipo no tiene cuenta de IVA configurada. "
                "Asigne la cuenta de IVA en Contabilidad → Utilidades → "
                "Parámetros → Tipos activo fijo o quite el IVA del detalle."
            ),
        )
    return TipoActivoFijoCuentaContable(tipo_activo_fijo_id=tipo_id)


def preparar_activo_fijo_ia(
    ctx: ContextoMotorInventario,
) -> list[ParametrosLineaActivoFijo]:
    """
    Parametrización por línea sin exigir cuenta del activo (contrapartida IA).
    """
    if not ctx.lineas_af:
        return []

    doc_label = etiqueta_documento(ctx.documento)
    params: list[ParametrosLineaActivoFijo] = []
    for linea in ctx.lineas_af:
        activo = _obtener_y_validar_activo(linea, doc_label=doc_label)
        tipo_id = _obtener_y_validar_tipo_activo(activo, doc_label=doc_label)
        base, valor_iva = _obtener_y_validar_valor_activo(
            linea,
            activo=activo,
            doc_label=doc_label,
        )
        registro = _resolver_registro_ia(
            tipo_id,
            activo=activo,
            doc_label=doc_label,
            valor_iva=valor_iva,
        )
        params.append(
            ParametrosLineaActivoFijo(
                linea_af=linea,
                registro=registro,
                base=base,
                valor_iva=valor_iva,
            )
        )
    return params


def validar_activo_fijo_ia(ctx: ContextoMotorInventario) -> None:
    """
    Como ``validar_activo_fijo``, sin exigir cuenta contable del activo.
    """
    if not getattr(ctx, "params_af", None):
        return
    doc_label = etiqueta_documento(ctx.documento)
    for param in ctx.params_af:
        registro = param.registro
        activo = param.linea_af.activo_fijo
        codigo_activo = (
            (getattr(activo, "codigo", None) or "").strip()
            if activo is not None
            else ""
        ) or "sin código"
        tipo_desc = registro.tipo_activo_fijo_desc or "sin nombre"

        if param.valor_iva > 0 and registro.cuenta_contable_iva_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_041",
                (
                    f'En {doc_label}, el activo fijo "{codigo_activo}" tiene IVA, '
                    f'pero el tipo "{tipo_desc}" no tiene cuenta de IVA configurada. '
                    "Asigne la cuenta de IVA en Contabilidad → Utilidades → "
                    "Parámetros → Tipos activo fijo o quite el IVA del detalle."
                ),
            )
