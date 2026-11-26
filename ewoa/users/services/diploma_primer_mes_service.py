from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from typing import Any

from django.contrib.auth.models import AbstractBaseUser
from django.db import ProgrammingError
from django.db.models import Sum
from django.utils import timezone

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, DocumentoItem
from ewoa.users.models import OceanicDiplomaNotificacionVisto, OceanicDiplomaPrimerMes
from ewoa.users.oceanic_common import (
    format_fecha_es,
    get_fecha_registro_cuenta,
    schedule_after_commit,
)
from ewoa.users.services.diploma_primer_mes_pdf import generar_diploma_pdf_bytes

logger = logging.getLogger(__name__)

DIAS_PRIMER_MES = 30

NOTIF_TITULO = "Cumpliste tu primer mes en Oceanic 📜"
NOTIF_CUERPO = (
    "Ya tienes tu diploma. Es un reconocimiento a que empezaste, y a que seguiste."
)
NOTIF_BOTON = "Ver mi diploma"

REACTIVACION_TITULO = "Tu primer mes en Oceanic te espera 🌊"
REACTIVACION_CUERPO = (
    "Cumpliste 30 días con nosotros. Registra tu primer movimiento para desbloquear "
    "tu diploma cuando retomes el ritmo."
)


class DiplomaSchemaNotReady(Exception):
    """Tablas diploma primer mes aún no migradas en el tenant."""


def _is_missing_schema(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return "oceanic_diploma" in msg or ("does not exist" in msg and "diploma" in msg)


def _format_fecha_es(fecha) -> str:
    return format_fecha_es(fecha, include_year=True)


def _get_nombre_negocio(user: AbstractBaseUser) -> str:
    empresa = getattr(user, "empresa", None)
    razon = getattr(empresa, "razon_social", None) if empresa else None
    if razon:
        return str(razon)
    name = getattr(user, "name", None) or getattr(user, "get_full_name", lambda: "")()
    return name or "Tu negocio"


def _contar_movimientos_periodo(inicio, fin) -> int:
    return Documento.objects.filter(
        anulado=False,
        fecha__gte=inicio,
        fecha__lte=fin,
    ).count()


ESTADISTICAS_KEYS = (
    "movimientos",
    "ventas",
    "clientes_atendidos",
    "unidades_vendidas",
)


def _calcular_estadisticas_periodo(inicio, fin) -> dict[str, int]:
    base_qs = Documento.objects.filter(
        anulado=False,
        fecha__gte=inicio,
        fecha__lte=fin,
    )
    ventas_qs = base_qs.filter(
        tipo_de_documento__clase_documento__in=TipoDocumentoConstants.get_clases_venta(),
    )
    unidades = (
        DocumentoItem.objects.filter(documento__in=ventas_qs).aggregate(
            total=Sum("cantidad")
        )["total"]
        or 0
    )
    return {
        "movimientos": base_qs.count(),
        "ventas": ventas_qs.count(),
        "clientes_atendidos": ventas_qs.exclude(tercero_id__isnull=True)
        .values("tercero_id")
        .distinct()
        .count(),
        "unidades_vendidas": int(unidades),
    }


def _build_estadisticas_diploma(
    *, fecha_inicio_texto: str, stats: dict[str, int]
) -> list[dict[str, str]]:
    catalogo = (
        ("movimientos", "Movimientos registrados"),
        ("ventas", "Ventas realizadas"),
        ("clientes_atendidos", "Clientes atendidos"),
        ("unidades_vendidas", "Unidades vendidas"),
    )
    items: list[dict[str, str]] = [
        {"etiqueta": "Fecha de inicio", "valor": fecha_inicio_texto}
    ]
    for key, etiqueta in catalogo:
        valor = stats.get(key, 0)
        if key != "movimientos" and valor <= 0:
            continue
        items.append({"etiqueta": etiqueta, "valor": str(valor)})
    return items[:4]


def _join_metricas(metricas: list[str]) -> str:
    if not metricas:
        return ""
    if len(metricas) == 1:
        return metricas[0]
    if len(metricas) == 2:
        return f"{metricas[0]} y {metricas[1]}"
    return f"{', '.join(metricas[:-1])} y {metricas[-1]}"


def _build_diploma_cuerpo(nombre_negocio: str, stats: dict[str, int]) -> str:
    metricas: list[str] = []
    if stats.get("movimientos", 0) > 0:
        movimientos = stats["movimientos"]
        etiqueta = (
            "movimiento registrado" if movimientos == 1 else "movimientos registrados"
        )
        metricas.append(f"{movimientos} {etiqueta}")
    if stats.get("ventas", 0) > 0:
        ventas = stats["ventas"]
        etiqueta = "venta realizada" if ventas == 1 else "ventas realizadas"
        metricas.append(f"{ventas} {etiqueta}")
    if stats.get("clientes_atendidos", 0) > 0:
        clientes = stats["clientes_atendidos"]
        etiqueta = "cliente atendido" if clientes == 1 else "clientes atendidos"
        metricas.append(f"{clientes} {etiqueta}")
    if stats.get("unidades_vendidas", 0) > 0:
        unidades = stats["unidades_vendidas"]
        etiqueta = "unidad vendida" if unidades == 1 else "unidades vendidas"
        metricas.append(f"{unidades} {etiqueta}")

    cuerpo = (
        f"Se confiere el presente reconocimiento a {nombre_negocio} "
        "por haber completado su primer mes de operación en Oceanic ERP."
    )
    if metricas:
        cuerpo += f" Durante este periodo alcanzó {_join_metricas(metricas)}."
    return cuerpo


DIPLOMA_CIERRE = "Este logro marca el inicio de un camino de crecimiento continuo."


def _resolver_stats_diploma(diploma: OceanicDiplomaPrimerMes) -> dict[str, int]:
    """El snapshot manda: un certificado no cambia si el periodo se recalcula."""
    datos_extra = diploma.datos_extra or {}
    snapshot = datos_extra.get("estadisticas")
    if isinstance(snapshot, dict) and snapshot:
        return {key: int(snapshot.get(key, 0) or 0) for key in ESTADISTICAS_KEYS}

    fin_periodo = datos_extra.get("fin_periodo")
    if fin_periodo:
        fin = date.fromisoformat(fin_periodo)
        return _calcular_estadisticas_periodo(diploma.fecha_inicio, fin)
    return {
        "movimientos": diploma.movimientos_periodo,
        "ventas": 0,
        "clientes_atendidos": 0,
        "unidades_vendidas": 0,
    }


def _enviar_push_diploma(
    user: AbstractBaseUser,
    *,
    titulo: str,
    cuerpo: str,
    incluir_boton_descarga: bool = False,
) -> None:
    user_id = getattr(user, "pk", None)
    if not user_id:
        return
    try:
        from ewoa.core.services.notification_service import enviar_notificacion_usuario

        metadata: dict[str, str] = {
            "nivel": "success",
            "evento": "diploma_primer_mes",
        }
        if incluir_boton_descarga:
            metadata["boton"] = NOTIF_BOTON

        enviar_notificacion_usuario(
            user_id,
            titulo,
            cuerpo,
            **metadata,
        )
    except Exception:
        logger.exception("Push diploma primer mes falló user=%s", user_id)


def _serialize_diploma(
    diploma: OceanicDiplomaPrimerMes, user: AbstractBaseUser
) -> dict[str, Any]:
    notif_vista = OceanicDiplomaNotificacionVisto.objects.filter(
        usuario=user, diploma=diploma
    ).exists()
    entregado = diploma.estado == OceanicDiplomaPrimerMes.Estado.ENTREGADO
    stats = _resolver_stats_diploma(diploma)
    estadisticas = _build_estadisticas_diploma(
        fecha_inicio_texto=_format_fecha_es(diploma.fecha_inicio),
        stats=stats,
    )
    return {
        "id": diploma.id,
        "estado": diploma.estado,
        "nombre_negocio": diploma.nombre_negocio,
        "fecha_inicio": diploma.fecha_inicio.isoformat(),
        "fecha_inicio_texto": _format_fecha_es(diploma.fecha_inicio),
        "movimientos_periodo": diploma.movimientos_periodo,
        "estadisticas": estadisticas,
        "procesado_en": diploma.procesado_en.isoformat(),
        "disponible_descarga": entregado,
        "notificacion": {
            "titulo": NOTIF_TITULO if entregado else REACTIVACION_TITULO,
            "cuerpo": NOTIF_CUERPO if entregado else REACTIVACION_CUERPO,
            "boton": NOTIF_BOTON if entregado else None,
            "vista": notif_vista,
            "show_card": not notif_vista,
        },
        "diploma_texto": (
            {
                "encabezado": "Diploma al Primer Mes",
                "cuerpo": _build_diploma_cuerpo(diploma.nombre_negocio, stats),
                "cierre": DIPLOMA_CIERRE,
            }
            if entregado
            else None
        ),
    }


@atomic_tenant
def _upgrade_reactivacion_a_entregado(
    diploma: OceanicDiplomaPrimerMes, user: AbstractBaseUser
) -> OceanicDiplomaPrimerMes:
    datos = diploma.datos_extra or {}
    fin_periodo_str = datos.get("fin_periodo")
    if not fin_periodo_str:
        return diploma

    fin_periodo = date.fromisoformat(fin_periodo_str)
    movimientos = _contar_movimientos_periodo(diploma.fecha_inicio, fin_periodo)
    if movimientos < 1:
        return diploma

    stats = _calcular_estadisticas_periodo(diploma.fecha_inicio, fin_periodo)
    diploma.estado = OceanicDiplomaPrimerMes.Estado.ENTREGADO
    diploma.movimientos_periodo = movimientos
    diploma.datos_extra = {**datos, "estadisticas": stats}
    diploma.save(update_fields=["estado", "movimientos_periodo", "datos_extra"])

    schedule_after_commit(
        lambda: _enviar_push_diploma(
            user,
            titulo=NOTIF_TITULO,
            cuerpo=NOTIF_CUERPO,
            incluir_boton_descarga=True,
        )
    )
    return diploma


@atomic_tenant
def _procesar_diploma_si_aplica(
    user: AbstractBaseUser,
) -> OceanicDiplomaPrimerMes | None:
    existente = OceanicDiplomaPrimerMes.objects.order_by("-procesado_en").first()
    if existente:
        if existente.estado == OceanicDiplomaPrimerMes.Estado.REACTIVACION:
            return _upgrade_reactivacion_a_entregado(existente, user)
        return existente

    fecha_registro = get_fecha_registro_cuenta(user)
    inicio = fecha_registro.date()
    fin_periodo = inicio + timedelta(days=DIAS_PRIMER_MES)
    hoy = timezone.now().date()

    if hoy < fin_periodo:
        return None

    movimientos = _contar_movimientos_periodo(inicio, fin_periodo)
    stats = _calcular_estadisticas_periodo(inicio, fin_periodo)
    nombre_negocio = _get_nombre_negocio(user)
    now = timezone.now()

    if movimientos >= 1:
        diploma = OceanicDiplomaPrimerMes.objects.create(
            estado=OceanicDiplomaPrimerMes.Estado.ENTREGADO,
            nombre_negocio=nombre_negocio,
            fecha_inicio=inicio,
            movimientos_periodo=movimientos,
            procesado_en=now,
            datos_extra={
                "fin_periodo": fin_periodo.isoformat(),
                "estadisticas": stats,
            },
        )
        schedule_after_commit(
            lambda: _enviar_push_diploma(
                user,
                titulo=NOTIF_TITULO,
                cuerpo=NOTIF_CUERPO,
                incluir_boton_descarga=True,
            )
        )
        return diploma

    diploma = OceanicDiplomaPrimerMes.objects.create(
        estado=OceanicDiplomaPrimerMes.Estado.REACTIVACION,
        nombre_negocio=nombre_negocio,
        fecha_inicio=inicio,
        movimientos_periodo=0,
        procesado_en=now,
        datos_extra={"fin_periodo": fin_periodo.isoformat()},
    )
    schedule_after_commit(
        lambda: _enviar_push_diploma(
            user, titulo=REACTIVACION_TITULO, cuerpo=REACTIVACION_CUERPO
        )
    )
    return diploma


def intentar_upgrade_diploma_reactivacion(user: AbstractBaseUser) -> None:
    """Tras registrar movimiento: promueve REACTIVACION → ENTREGADO si aplica."""
    try:
        diploma = OceanicDiplomaPrimerMes.objects.filter(
            estado=OceanicDiplomaPrimerMes.Estado.REACTIVACION
        ).first()
        if diploma is None:
            return
        _upgrade_reactivacion_a_entregado(diploma, user)
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise DiplomaSchemaNotReady from exc
        raise


def get_estado_diploma_primer_mes(user: AbstractBaseUser) -> dict[str, Any]:
    try:
        diploma = _procesar_diploma_si_aplica(user)
        if diploma is None:
            return {"diploma_primer_mes": None}
        return {"diploma_primer_mes": _serialize_diploma(diploma, user)}
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise DiplomaSchemaNotReady from exc
        raise


@atomic_tenant
def marcar_notificacion_vista(user: AbstractBaseUser, diploma_id: int) -> None:
    try:
        diploma = OceanicDiplomaPrimerMes.objects.get(pk=diploma_id)
        OceanicDiplomaNotificacionVisto.objects.get_or_create(
            usuario=user, diploma=diploma
        )
    except OceanicDiplomaPrimerMes.DoesNotExist as exc:
        raise ValueError(f"Diploma no encontrado: {diploma_id}") from exc
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise DiplomaSchemaNotReady from exc
        raise


def _slug_filename(valor: str) -> str:
    """Slug ASCII: evita comillas y CR/LF en Content-Disposition."""
    slug = re.sub(r"[^a-z0-9]+", "-", valor.lower()).strip("-")
    return slug[:40] or "diploma"


def generar_pdf_diploma(user: AbstractBaseUser) -> tuple[bytes, str]:
    try:
        diploma = OceanicDiplomaPrimerMes.objects.filter(
            estado=OceanicDiplomaPrimerMes.Estado.ENTREGADO
        ).first()
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise DiplomaSchemaNotReady from exc
        raise
    if diploma is None:
        raise ValueError("Diploma no disponible")

    stats = _resolver_stats_diploma(diploma)
    pdf_bytes = generar_diploma_pdf_bytes(
        nombre_negocio=diploma.nombre_negocio,
        fecha_inicio_texto=_format_fecha_es(diploma.fecha_inicio),
        movimientos=diploma.movimientos_periodo,
        certificado_numero=str(diploma.id).zfill(8),
        cuerpo=_build_diploma_cuerpo(diploma.nombre_negocio, stats),
        cierre=DIPLOMA_CIERRE,
        estadisticas=_build_estadisticas_diploma(
            fecha_inicio_texto=_format_fecha_es(diploma.fecha_inicio),
            stats=stats,
        ),
    )
    filename = (
        f"diploma-primer-mes-oceanic-{_slug_filename(diploma.nombre_negocio)}.pdf"
    )
    return pdf_bytes, filename
