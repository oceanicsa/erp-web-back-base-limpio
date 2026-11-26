from django.db import IntegrityError, transaction
from django.utils import timezone

from ewoa.informes_personalizables.errors import (
    InformePersonalizableDatosInvalidosError,
    InformePersonalizableNotFoundError,
)
from ewoa.informes_personalizables.models import EstructuraInforme
from ewoa.informes_personalizables.selectors.estructura_informe_selectors import (
    obtener_de_usuario,
)


def _obtener_o_404(usuario, estructura_id: int) -> EstructuraInforme:
    estructura = obtener_de_usuario(usuario, estructura_id)
    if estructura is None:
        raise InformePersonalizableNotFoundError()
    return estructura


@transaction.atomic
def crear_estructura(usuario, datos: dict) -> EstructuraInforme:
    if EstructuraInforme.objects.filter(
        usuario=usuario, nombre=datos["nombre"], activo=True
    ).exists():
        raise InformePersonalizableDatosInvalidosError(
            "Ya tiene un informe con ese nombre.",
            campo="nombre",
        )
    try:
        return EstructuraInforme.objects.create(usuario=usuario, **datos)
    except IntegrityError as exc:
        raise InformePersonalizableDatosInvalidosError(
            "Ya tiene un informe con ese nombre.",
            campo="nombre",
        ) from exc


@transaction.atomic
def actualizar_estructura(
    usuario, estructura_id: int, datos: dict
) -> EstructuraInforme:
    estructura = _obtener_o_404(usuario, estructura_id)
    if "nombre" in datos:
        existe = (
            EstructuraInforme.objects.filter(
                usuario=usuario, nombre=datos["nombre"], activo=True
            )
            .exclude(pk=estructura.pk)
            .exists()
        )
        if existe:
            raise InformePersonalizableDatosInvalidosError(
                "Ya tiene un informe con ese nombre.",
                campo="nombre",
            )
    for campo, valor in datos.items():
        setattr(estructura, campo, valor)
    try:
        estructura.save()
    except IntegrityError as exc:
        raise InformePersonalizableDatosInvalidosError(
            "Ya tiene un informe con ese nombre.",
            campo="nombre",
        ) from exc
    return estructura


@transaction.atomic
def eliminar_estructura(usuario, estructura_id: int) -> None:
    estructura = _obtener_o_404(usuario, estructura_id)
    estructura.activo = False
    estructura.save(update_fields=["activo", "updated_at"])


def marcar_ejecucion(estructura: EstructuraInforme) -> None:
    estructura.ultima_ejecucion_at = timezone.now()
    estructura.save(update_fields=["ultima_ejecucion_at", "updated_at"])
