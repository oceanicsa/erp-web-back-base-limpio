"""Emisión, validación y redención de cupones."""

from __future__ import annotations

import logging
import secrets
import string
from datetime import timedelta
from decimal import Decimal
from typing import Optional

from django.db import IntegrityError, transaction
from django.utils import timezone

from ewoa.marketing.errors.errores_marketing import (
    CuponNotFoundError,
    CuponNoValidoError,
    LimiteRedencionesError,
)
from ewoa.marketing.models.base import (
    EstadoCuponChoices,
    TipoCampaniaChoices,
    TipoDescuentoChoices,
)
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.regla import ReglaCampania
from ewoa.marketing.services.documento_marketing_service import (
    validar_documento_de_tercero,
)
from ewoa.marketing.services.evento_campania_service import registrar_cupon_redimido

logger = logging.getLogger(__name__)

ALFABETO_CODIGO = string.ascii_uppercase + string.digits
LONGITUD_CODIGO = 8
MAX_INTENTOS_CODIGO = 10


def _regla_cupones_por_visitas() -> ReglaCampania:
    """Regla interna para cupones emitidos por programas de visitas (no campaña)."""
    regla = ReglaCampania.objects.filter(
        tipo=TipoCampaniaChoices.VISITAS,
        nombre="Cupones por visitas (interno)",
    ).first()
    if regla:
        return regla

    from ewoa.marketing.models.plantilla import PlantillaMensajeMarketing

    plantilla = (
        PlantillaMensajeMarketing.objects.filter(
            activa=True,
            tipo_campania=TipoCampaniaChoices.VISITAS,
        )
        .order_by("id")
        .first()
    )
    if not plantilla:
        plantilla = (
            PlantillaMensajeMarketing.objects.filter(activa=True).order_by("id").first()
        )
    if not plantilla:
        raise CuponNoValidoError(
            mensaje="No hay plantilla de correo para emitir el cupón",
            solucion="Cree una plantilla activa en Servicio al cliente",
        )

    return ReglaCampania.objects.create(
        nombre="Cupones por visitas (interno)",
        tipo=TipoCampaniaChoices.VISITAS,
        plantilla=plantilla,
        activa=False,
        tipo_descuento=TipoDescuentoChoices.PORCENTAJE,
        valor_descuento=0,
        vigencia_cupon_dias=7,
        visitas_requeridas=1,
        canal="EMAIL",
    )


def _generar_codigo_aleatorio() -> str:
    return "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(LONGITUD_CODIGO))


def generar_codigo_cupon() -> str:
    """Código corto, legible y difícil de adivinar."""
    for _ in range(MAX_INTENTOS_CODIGO):
        codigo = _generar_codigo_aleatorio()
        if not Cupon.objects.filter(codigo=codigo).exists():
            return codigo
    raise CuponNoValidoError(
        mensaje="No se pudo generar un código de cupón único",
        solucion="Intente nuevamente en unos segundos",
    )


def _redenciones_del_cliente(regla: ReglaCampania, tercero_id: int) -> int:
    return Cupon.objects.filter(
        regla=regla,
        tercero_id=tercero_id,
        estado=EstadoCuponChoices.REDIMIDO,
    ).count()


def _descuento_desde_regla(regla: ReglaCampania) -> tuple[str, Decimal]:
    """El descuento del cupón se toma de la campaña (regla)."""
    return regla.tipo_descuento, regla.valor_descuento


def emitir_cupon(regla: ReglaCampania, tercero_id: int) -> Cupon:
    """
    Crea un cupón vigente para el cliente según los parámetros de la regla.

    Raises:
        LimiteRedencionesError: si el cliente ya agotó las redenciones permitidas.
    """
    if regla.limite_redenciones_cliente is not None:
        if (
            _redenciones_del_cliente(regla, tercero_id)
            >= regla.limite_redenciones_cliente
        ):
            raise LimiteRedencionesError()

    hoy = timezone.localdate()
    ultimo_error: IntegrityError | None = None
    tipo_descuento, valor_descuento = _descuento_desde_regla(regla)

    for _ in range(MAX_INTENTOS_CODIGO):
        codigo = _generar_codigo_aleatorio()
        try:
            with transaction.atomic():
                return Cupon.objects.create(
                    codigo=codigo,
                    tercero_id=tercero_id,
                    regla=regla,
                    tipo_descuento=tipo_descuento,
                    valor_descuento=valor_descuento,
                    vigencia_desde=hoy,
                    vigencia_hasta=hoy + timedelta(days=regla.vigencia_cupon_dias),
                    estado=EstadoCuponChoices.EMITIDO,
                )
        except IntegrityError as error:
            ultimo_error = error
            continue

    raise CuponNoValidoError(
        mensaje="No se pudo generar un código de cupón único",
        solucion="Intente nuevamente en unos segundos",
    ) from ultimo_error


def emitir_cupon_programa(programa, tercero_id: int) -> Cupon:
    """Crea un cupón vigente asociado a un programa de visitas."""
    from ewoa.marketing.models.programa_cupon import ProgramaCuponVisita

    if not isinstance(programa, ProgramaCuponVisita):
        programa = ProgramaCuponVisita.objects.get(pk=programa)

    hoy = timezone.localdate()
    ultimo_error: IntegrityError | None = None

    for _ in range(MAX_INTENTOS_CODIGO):
        codigo = _generar_codigo_aleatorio()
        try:
            with transaction.atomic():
                return Cupon.objects.create(
                    codigo=codigo,
                    tercero_id=tercero_id,
                    regla=_regla_cupones_por_visitas(),
                    tipo_descuento=programa.tipo_descuento,
                    valor_descuento=programa.valor_descuento,
                    vigencia_desde=hoy,
                    vigencia_hasta=hoy + timedelta(days=programa.vigencia_cupon_dias),
                    estado=EstadoCuponChoices.EMITIDO,
                )
        except IntegrityError as error:
            ultimo_error = error
            continue

    raise CuponNoValidoError(
        mensaje="No se pudo generar un código de cupón único",
        solucion="Intente nuevamente en unos segundos",
    ) from ultimo_error


def obtener_cupon(codigo: str) -> Cupon:
    cupon = (
        Cupon.objects.select_related("regla")
        .filter(codigo=(codigo or "").strip().upper())
        .first()
    )
    if not cupon:
        raise CuponNotFoundError()
    return cupon


def validar_cupon(codigo: str, tercero_id: Optional[int] = None) -> Cupon:
    """
    Verifica que el cupón exista, esté emitido, vigente y sea del cliente indicado.

    Raises:
        CuponNotFoundError, CuponNoValidoError
    """
    cupon = obtener_cupon(codigo)

    if cupon.regla_id and cupon.regla.tipo != TipoCampaniaChoices.VISITAS:
        raise CuponNoValidoError(
            mensaje="Solo se aceptan cupones de programas por visitas"
        )

    if cupon.estado == EstadoCuponChoices.REDIMIDO:
        raise CuponNoValidoError(mensaje="El cupón ya fue redimido")
    if cupon.estado == EstadoCuponChoices.ANULADO:
        raise CuponNoValidoError(mensaje="El cupón está anulado")

    hoy = timezone.localdate()
    if cupon.vigencia_hasta < hoy:
        if cupon.estado != EstadoCuponChoices.VENCIDO:
            cupon.estado = EstadoCuponChoices.VENCIDO
            cupon.save(update_fields=["estado", "updated_at"])
        raise CuponNoValidoError(mensaje="El cupón está vencido")
    if cupon.vigencia_desde > hoy:
        raise CuponNoValidoError(mensaje="El cupón aún no está vigente")

    if tercero_id is not None and cupon.tercero_id != int(tercero_id):
        raise CuponNoValidoError(
            mensaje="El cupón pertenece a otro cliente",
            solucion="Verifique el cliente del documento",
        )

    return cupon


def redimir_cupon(
    codigo: str,
    documento_id: Optional[int] = None,
    tercero_id: Optional[int] = None,
) -> Cupon:
    """Marca el cupón como redimido y lo asocia al documento de venta."""
    validar_documento_de_tercero(documento_id, tercero_id)
    codigo_normalizado = (codigo or "").strip().upper()

    with transaction.atomic():
        cupon = (
            Cupon.objects.select_for_update().filter(codigo=codigo_normalizado).first()
        )
        if not cupon:
            raise CuponNotFoundError()

        cupon = validar_cupon(cupon.codigo, tercero_id=tercero_id)
        cupon.estado = EstadoCuponChoices.REDIMIDO
        cupon.redimido_en = timezone.now()
        if documento_id:
            cupon.documento_redencion_id = documento_id
        cupon.save(
            update_fields=[
                "estado",
                "redimido_en",
                "documento_redencion",
                "updated_at",
            ]
        )
        registrar_cupon_redimido(cupon)
        return cupon


def vencer_cupones_expirados() -> int:
    """Pasa a VENCIDO los cupones emitidos cuya vigencia ya terminó."""
    return Cupon.objects.filter(
        estado=EstadoCuponChoices.EMITIDO,
        vigencia_hasta__lt=timezone.localdate(),
    ).update(estado=EstadoCuponChoices.VENCIDO, updated_at=timezone.now())
