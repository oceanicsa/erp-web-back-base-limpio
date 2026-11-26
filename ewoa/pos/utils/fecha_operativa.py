"""Fecha operativa unificada para POS (documentos, KDS, consultas del día).

Usa ``PosControlDiario`` aperturado cuando existe; si no hay turno abierto, cae en la
fecha local del proyecto (compatibilidad con pantallas que aún no validan control
diario).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from django.db.models import Q
from django.utils import timezone

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.pos.models.control_diario import PosControlDiario

_CLASES_DOCUMENTO_POS = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
)


def obtener_fecha_operativa_pos(
    user: Any | None = None, bodega_id: int | None = None
) -> date:
    """Fecha contable/operativa del turno POS abierto; si no hay ninguno, fecha local.

    Si se recibe ``user`` (o ``bodega_id``), se restringe por esa bodega. Coincide con
    ``PosControlDiario.fecha`` del turno aperturado más reciente (varios abiertos poco
    habituales: se toma el de ``fecha`` mayor).
    """
    bodega_id_filtrar = bodega_id
    if bodega_id_filtrar is None and user is not None:
        bodega_id_filtrar = getattr(user, "bodega_id", None)

    filtros: dict[str, Any] = {"esta_aperturado": True}
    if bodega_id_filtrar:
        filtros["bodega_id"] = bodega_id_filtrar

    fecha_turno = (
        PosControlDiario.objects.filter(**filtros)
        .order_by("-fecha")
        .values_list("fecha", flat=True)
        .first()
    )
    if fecha_turno is not None:
        return fecha_turno
    return timezone.localdate()


def construir_q_documentos_por_turnos_pos_abiertos(
    user: Any | None = None, bodega_id: int | None = None
) -> Q | None:
    """Restricción para ``Documento``: ``prefijo`` + ``fecha_cierre`` alineados con
    ``PosControlDiario`` abierto. Si llega ``user`` o ``bodega_id``, se restringe a esa
    bodega.

    Returns:
        Combinación de Q con OR entre turnos/bodegas, o ``None`` si no hay turnos
        abiertos o ninguna bodega tiene prefijo usable.
    """
    bodega_id_filtrar = bodega_id
    if bodega_id_filtrar is None and user is not None:
        bodega_id_filtrar = getattr(user, "bodega_id", None)

    filtros: dict[str, Any] = {"esta_aperturado": True}
    if bodega_id_filtrar:
        filtros["bodega_id"] = bodega_id_filtrar

    controles = list(
        PosControlDiario.objects.filter(**filtros).select_related("bodega")
    )
    if not controles:
        return None
    terms: list[Q] = []
    for control in controles:
        prefijo = (control.bodega.prefijo or "").strip()
        if not prefijo:
            continue
        terms.append(Q(prefijo=prefijo, fecha_cierre=control.fecha))
    if not terms:
        return None
    q = terms[0]
    for t in terms[1:]:
        q |= t
    return q


def q_fecha_operativa_documento(
    fecha_d: date,
    *,
    prefijo: Optional[str] = None,
    field_prefix: str = "",
) -> Q:
    """Filtro por día operativo: ``fecha_cierre`` del turno o, si falta, ``fecha``.

    ``field_prefix`` permite usarlo en relaciones (ej. ``documento__``).
    """
    p = field_prefix
    q = Q(**{f"{p}fecha_cierre": fecha_d}) | Q(
        **{f"{p}fecha_cierre__isnull": True, f"{p}fecha": fecha_d}
    )
    if prefijo is not None:
        q &= Q(**{f"{p}prefijo": prefijo})
    return q


def q_fecha_operativa_documento_rango(
    fecha_inicial: date,
    fecha_final: date,
    *,
    prefijo: Optional[str] = None,
    field_prefix: str = "",
) -> Q:
    """Rango inclusive por día operativo: ``fecha_cierre`` si existe; si no, ``fecha``.

    Equivale a filtrar ``Coalesce(fecha_cierre, fecha)`` entre ``fecha_inicial`` y
    ``fecha_final``.
    """
    p = field_prefix
    q = Q(
        **{
            f"{p}fecha_cierre__gte": fecha_inicial,
            f"{p}fecha_cierre__lte": fecha_final,
        }
    ) | Q(
        **{
            f"{p}fecha_cierre__isnull": True,
            f"{p}fecha__gte": fecha_inicial,
            f"{p}fecha__lte": fecha_final,
        }
    )
    if prefijo is not None:
        q &= Q(**{f"{p}prefijo": prefijo})
    return q


def q_fecha_documento_rango_historial(
    fecha_inicial: date,
    fecha_final: date,
    *,
    prefijo: Optional[str] = None,
    field_prefix: str = "",
) -> Q:
    """Rango para historiales que muestran ``fecha`` en UI.

    Incluye el documento si **cualquiera** de estas fechas cae en el rango:
    - ``fecha_cierre`` (día operativo POS), o
    - ``fecha`` (calendario del documento).

    Así un doc con ``fecha=14`` y ``fecha_cierre=13`` aparece al filtrar el 14
    (lo que el usuario ve) y también al filtrar el 13 (turno operativo).
    """
    p = field_prefix
    q = Q(
        **{
            f"{p}fecha_cierre__gte": fecha_inicial,
            f"{p}fecha_cierre__lte": fecha_final,
        }
    ) | Q(
        **{
            f"{p}fecha__gte": fecha_inicial,
            f"{p}fecha__lte": fecha_final,
        }
    )
    if prefijo is not None:
        q &= Q(**{f"{p}prefijo": prefijo})
    return q


def q_fecha_operativa_documento_gte(
    fecha_inicial: date, *, field_prefix: str = ""
) -> Q:
    """
    ``Coalesce(fecha_cierre, fecha) >= fecha_inicial``.
    """
    p = field_prefix
    return Q(**{f"{p}fecha_cierre__gte": fecha_inicial}) | Q(
        **{f"{p}fecha_cierre__isnull": True, f"{p}fecha__gte": fecha_inicial}
    )


def q_fecha_operativa_documento_lte(fecha_final: date, *, field_prefix: str = "") -> Q:
    """
    ``Coalesce(fecha_cierre, fecha) <= fecha_final``.
    """
    p = field_prefix
    return Q(**{f"{p}fecha_cierre__lte": fecha_final}) | Q(
        **{f"{p}fecha_cierre__isnull": True, f"{p}fecha__lte": fecha_final}
    )


def fecha_operativa_de_documento(documento: Any) -> date | None:
    """
    ``fecha_cierre`` del documento o, si falta, ``fecha``.
    """
    if documento is None:
        return None
    return getattr(documento, "fecha_cierre", None) or getattr(documento, "fecha", None)


def resolver_fecha_cierre_para_documento_pos(
    documento: Any,
    *,
    user: Any | None = None,
    bodega_id: int | None = None,
) -> date | None:
    """Resuelve ``fecha_cierre``.

    Nunca queda vacía si el documento tiene ``fecha``.     POS (FV/NC/ND con pago
    múltiple): factura origen (NC/ND) → control diario     abierto (prefijo bodega) →
    ``fecha`` del documento.

    Sin día aperturado (u otro tipo de documento): la misma ``fecha``.
    """
    fecha_documento = getattr(documento, "fecha", None)
    tipo = getattr(documento, "tipo_de_documento", None)
    if tipo is None:
        return fecha_documento

    if (
        tipo.cab_req_forma_pago == CabReqFormaPagoChoices.SI_MULTIPLE
        and tipo.clase_documento in _CLASES_DOCUMENTO_POS
    ):
        if tipo.clase_documento in (
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        ):
            factura_origen = getattr(documento, "factura_origen", None)
            if factura_origen is not None:
                return (
                    factura_origen.fecha_cierre
                    or factura_origen.fecha
                    or fecha_documento
                )

        prefijo = (documento.prefijo or "").strip()
        if prefijo:
            filtros: dict[str, Any] = {
                "esta_aperturado": True,
                "bodega__prefijo__iexact": prefijo,
            }
            bid = bodega_id
            if bid is None and user is not None:
                bid = getattr(user, "bodega_id", None)
            if bid:
                filtros["bodega_id"] = bid
            control = (
                PosControlDiario.objects.filter(**filtros).order_by("-fecha").first()
            )
            if control is not None:
                return control.fecha

    return fecha_documento


def _es_documento_pos_multipago(documento: Any) -> bool:
    tipo = getattr(documento, "tipo_de_documento", None)
    return bool(
        tipo is not None
        and tipo.cab_req_forma_pago == CabReqFormaPagoChoices.SI_MULTIPLE
        and tipo.clase_documento in _CLASES_DOCUMENTO_POS
    )


def asignar_fecha_cierre_pos_si_falta(
    documento: Any,
    *,
    user: Any | None = None,
    bodega_id: int | None = None,
    save: bool = True,
) -> bool:
    """Persiste ``fecha_cierre``.

    Si no hay día aperturado, usa la misma ``fecha``.     En POS, si ya hay un cierre
    distinto a ``fecha`` (turno que cruza medianoche),     no lo pisa.
    """
    fecha_cierre = resolver_fecha_cierre_para_documento_pos(
        documento,
        user=user,
        bodega_id=bodega_id,
    )
    if fecha_cierre is None:
        return False

    actual = documento.fecha_cierre
    if actual == fecha_cierre:
        return False

    if (
        actual is not None
        and _es_documento_pos_multipago(documento)
        and actual != getattr(documento, "fecha", None)
    ):
        return False

    documento.fecha_cierre = fecha_cierre
    if save:
        documento.save(update_fields=["fecha_cierre", "updated_at"])
    return True


def filtro_kpi_ventas_hoy_documento(
    *,
    usa_proceso_diario: bool,
    bodega_id: int | None = None,
    field_prefix: str = "",
) -> Q:
    """
    Filtro del KPI «ventas hoy» del dashboard.

    Sin proceso diario: ``fecha`` = calendario Colombia (``timezone.localdate()``).
    Con proceso diario y turno abierto: fecha operativa + prefijo de caja.
    Con proceso diario sin turno abierto: misma fecha calendario Colombia.
    """
    p = field_prefix
    fecha_calendario = timezone.localdate()
    if not usa_proceso_diario:
        return Q(**{f"{p}fecha": fecha_calendario})

    filtros: dict[str, Any] = {"esta_aperturado": True}
    if bodega_id:
        filtros["bodega_id"] = bodega_id

    controles = list(
        PosControlDiario.objects.filter(**filtros).select_related("bodega")
    )
    if not controles:
        return Q(**{f"{p}fecha": fecha_calendario})

    terms: list[Q] = []
    for control in controles:
        prefijo = (control.bodega.prefijo or "").strip()
        if not prefijo:
            continue
        terms.append(
            q_fecha_operativa_documento(
                control.fecha,
                prefijo=prefijo,
                field_prefix=p,
            )
        )
    if not terms:
        return Q(**{f"{p}fecha": fecha_calendario})

    q = terms[0]
    for term in terms[1:]:
        q |= term
    return q
