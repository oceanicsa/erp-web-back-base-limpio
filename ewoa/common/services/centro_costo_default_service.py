"""
Centro de costo 01 por defecto y vínculo con bodega principal.
"""

from __future__ import annotations

from django.db import transaction

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.inventory.models.bodega import Bodega

CENTRO_COSTO_DEFAULT_DESCRIPCION = "01"
BODEGA_PRINCIPAL_DESCRIPCION = "Principal"
BODEGA_PRINCIPAL_PREFIJO = "01"


def _reactivar_si_inactiva(bodega: Bodega) -> Bodega:
    if bodega.activo:
        return bodega
    bodega.activo = True
    bodega.save(update_fields=["activo", "updated_at"])
    return bodega


def _resolver_bodega_activa() -> Bodega | None:
    """Principal activa (01 / «Principal») o, si no hay, la primera bodega activa."""
    return (
        Bodega.objects.filter(prefijo=BODEGA_PRINCIPAL_PREFIJO, activo=True)
        .order_by("id")
        .first()
        or Bodega.objects.filter(
            descripcion__iexact=BODEGA_PRINCIPAL_DESCRIPCION, activo=True
        )
        .order_by("id")
        .first()
        or Bodega.objects.filter(activo=True).order_by("id").first()
    )


def _resolver_bodega_inactiva_a_reactivar() -> Bodega | None:
    """Sin bodegas activas: reactivar 01, «Principal» o la primera existente."""
    return (
        Bodega.objects.filter(prefijo=BODEGA_PRINCIPAL_PREFIJO, activo=False)
        .order_by("id")
        .first()
        or Bodega.objects.filter(
            descripcion__iexact=BODEGA_PRINCIPAL_DESCRIPCION, activo=False
        )
        .order_by("id")
        .first()
        or Bodega.objects.filter(activo=False).order_by("id").first()
    )


def _crear_bodega_principal() -> tuple[Bodega, bool]:
    bodega, creada = Bodega.objects.get_or_create(
        prefijo=BODEGA_PRINCIPAL_PREFIJO,
        defaults={
            "descripcion": BODEGA_PRINCIPAL_DESCRIPCION,
            "activo": True,
            "maneja_existencias": True,
        },
    )
    cambios = False
    if not bodega.activo:
        bodega.activo = True
        cambios = True
    if not bodega.maneja_existencias:
        bodega.maneja_existencias = True
        cambios = True
    if bodega.descripcion != BODEGA_PRINCIPAL_DESCRIPCION:
        bodega.descripcion = BODEGA_PRINCIPAL_DESCRIPCION
        cambios = True
    if cambios:
        bodega.save(
            update_fields=[
                "activo",
                "maneja_existencias",
                "descripcion",
                "updated_at",
            ]
        )
    return bodega, creada


def _asegurar_bodega_destino() -> tuple[Bodega, bool, bool]:
    """
    Resuelve bodega para el CC 01.

    Returns:
        (bodega, bodega_creada, bodega_reactivada)
    """
    bodega = _resolver_bodega_activa()
    if bodega is not None:
        return bodega, False, False

    inactiva = _resolver_bodega_inactiva_a_reactivar()
    if inactiva is not None:
        return _reactivar_si_inactiva(inactiva), False, True

    bodega, creada = _crear_bodega_principal()
    return bodega, creada, False


def asegurar_centro_costo_default_bodega() -> dict[str, int | bool | str | None]:
    """Crea centro «01» y lo asigna a la bodega destino (Contabilidad / provisioning).

    Orden bodega: activa 01 → activa «Principal» → cualquier activa → reactivar
    inactiva (mismo orden) → crear Principal 01 solo si no existe ninguna bodega.
    Siempre deja esa bodega con centro de costo «01».
    """
    bodega, bodega_creada, bodega_reactivada = _asegurar_bodega_destino()

    with transaction.atomic():
        centro = CentroDeCosto.objects.filter(
            descripcion__iexact=CENTRO_COSTO_DEFAULT_DESCRIPCION,
        ).first()
        centro_creado = False
        if centro is None:
            centro = CentroDeCosto.objects.create(
                descripcion=CENTRO_COSTO_DEFAULT_DESCRIPCION,
                activo=True,
            )
            centro_creado = True
        elif not centro.activo:
            centro.activo = True
            centro.save(update_fields=["activo", "updated_at"])

        bodega_asociada = False
        if bodega.centro_costo_id != centro.id:
            bodega.centro_costo = centro
            bodega.save(update_fields=["centro_costo_id", "updated_at"])
            bodega_asociada = True

    return {
        "omitido": False,
        "motivo": None,
        "centro_costo_id": centro.id,
        "centro_costo_creado": centro_creado,
        "bodega_id": bodega.id,
        "bodega_creada": bodega_creada,
        "bodega_reactivada": bodega_reactivada,
        "bodega_asociada": bodega_asociada,
    }


def anexar_centro_costo_default_a_vincular_contabilidad(
    resultado: dict[str, int | bool | str | None],
) -> dict[str, int | bool | str | None]:
    """
    Tras vincular tipos INV↔contabilidad, asegura centro 01 en bodega.
    """
    resultado = dict(resultado)
    resultado["centro_costo_default"] = asegurar_centro_costo_default_bodega()
    return resultado
