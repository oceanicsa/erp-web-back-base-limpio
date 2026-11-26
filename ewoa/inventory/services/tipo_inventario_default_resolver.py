"""Resolver tipo de contabilización por clasificación (parametrización)."""

from __future__ import annotations

from django.utils.translation import gettext as _

from ewoa.inventory.models.tipo_inventario import (
    TipoDeInventario,
    TipoInventarioClasificacionChoices,
)

_DESCRIPCION_POR_CLASIFICACION: dict[int, str] = {
    int(TipoInventarioClasificacionChoices.MERCANCIA): "Mercancía",
    int(TipoInventarioClasificacionChoices.SERVICIO): "Servicio",
}


def resolver_tipo_inventario_id_por_clasificacion(
    clasificacion: int,
    *,
    using_db: str | None = None,
) -> int:
    """
    Devuelve el id de TipoDeInventario activo para Mercancía (1) o Servicio (2).
    """
    permitidas = (
        int(TipoInventarioClasificacionChoices.MERCANCIA),
        int(TipoInventarioClasificacionChoices.SERVICIO),
    )
    if clasificacion not in permitidas:
        raise ValueError(_("La clasificación debe ser Mercancía o Servicio."))

    qs = TipoDeInventario.objects.filter(activo=True, tipo_inventario=clasificacion)
    if using_db:
        qs = qs.using(using_db)

    desc_objetivo = _DESCRIPCION_POR_CLASIFICACION.get(clasificacion, "")
    if desc_objetivo:
        exacta = qs.filter(descripcion__iexact=desc_objetivo).order_by("id").first()
        if exacta:
            return int(exacta.id)

    candidato = qs.order_by("id").first()
    if not candidato:
        label = str(
            TipoInventarioClasificacionChoices(clasificacion).label
        )
        raise LookupError(
            _("No hay un tipo de contabilización activo para %(tipo)s.")
            % {"tipo": label}
        )
    return int(candidato.id)