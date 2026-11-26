"""
Helpers del paso 4 — facturación electrónica (tipos de documento FV, FC, NC).
"""

from __future__ import annotations

import re
from typing import Any

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import TipoDocumento

CONFIG_EMPRESA_MANEJA_FACTURACION_ELECTRONICA = "empresa_maneja_facturacion_electronica"
CONFIG_FE_DESCRIPCION_SNAPSHOT_PREFIX = "param_fe_desc_"


def _snapshot_config_key(tipo_id: int) -> str:
    return f"{CONFIG_FE_DESCRIPCION_SNAPSHOT_PREFIX}{tipo_id}"


CLASES_DOCUMENTO_FACTURACION_ELECTRONICA = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
)

_RE_MARCA_ELECTRONICA = re.compile(r"\s*[Ee]lectr[oó]nic[oa]", re.UNICODE)


def quitar_marca_electronica(descripcion: str) -> str:
    """Elimina la palabra 'electrónico/a' del nombre del tipo de documento."""
    return _RE_MARCA_ELECTRONICA.sub("", descripcion or "").strip()


def _cargar_snapshot_descripciones(db_alias: str) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    prefix = CONFIG_FE_DESCRIPCION_SNAPSHOT_PREFIX
    for cfg in ConfiguracionGeneral.objects.using(db_alias).filter(
        configuracion__startswith=prefix
    ):
        tipo_id = cfg.configuracion[len(prefix) :]
        if tipo_id.isdigit() and cfg.valor_texto:
            snapshot[tipo_id] = cfg.valor_texto
    return snapshot


def _guardar_descripcion_snapshot(
    db_alias: str, tipo_id: int, descripcion: str
) -> None:
    ConfiguracionGeneral.objects.using(db_alias).update_or_create(
        configuracion=_snapshot_config_key(tipo_id),
        defaults={
            "valor_texto": (descripcion or "")[:100],
            "valor_booleano": None,
            "valor_numero": None,
        },
    )


def _serializar_tipo_documento(tipo: TipoDocumento) -> dict[str, Any]:
    return {
        "id": tipo.id,
        "codigo": tipo.codigo,
        "descripcion": tipo.descripcion,
        "clase_documento": tipo.clase_documento,
        "es_documento_electronico": tipo.es_documento_electronico,
    }


def listar_tipos_documento_facturacion_electronica(
    db_alias: str,
) -> list[dict[str, Any]]:
    tipos = (
        TipoDocumento.objects.using(db_alias)
        .filter(clase_documento__in=CLASES_DOCUMENTO_FACTURACION_ELECTRONICA)
        .order_by("clase_documento", "codigo")
    )
    return [_serializar_tipo_documento(t) for t in tipos]


def deshabilitar_tipos_documento_electronico(db_alias: str) -> list[dict[str, Any]]:
    """
    Marca FV/FC/NC como no electrónicos y quita 'electrónico' del nombre.
    Guarda snapshot de descripciones originales para poder restaurar.
    """
    snapshot = _cargar_snapshot_descripciones(db_alias)
    actualizados: list[dict[str, Any]] = []

    tipos = TipoDocumento.objects.using(db_alias).filter(
        clase_documento__in=CLASES_DOCUMENTO_FACTURACION_ELECTRONICA
    )
    for tipo in tipos:
        tipo_id = str(tipo.id)
        if tipo_id not in snapshot:
            snapshot[tipo_id] = tipo.descripcion
            _guardar_descripcion_snapshot(db_alias, tipo.id, tipo.descripcion)

        nueva_descripcion = quitar_marca_electronica(tipo.descripcion)
        cambio = tipo.es_documento_electronico or tipo.descripcion != nueva_descripcion
        if not cambio:
            continue

        tipo.es_documento_electronico = False
        tipo.descripcion = nueva_descripcion
        tipo.save(
            update_fields=["es_documento_electronico", "descripcion", "updated_at"]
        )
        actualizados.append(_serializar_tipo_documento(tipo))

    return actualizados


def restaurar_tipos_documento_electronico(db_alias: str) -> list[dict[str, Any]]:
    """Restaura flag electrónico y descripciones desde snapshot (tras haber respondido No)."""
    snapshot = _cargar_snapshot_descripciones(db_alias)
    actualizados: list[dict[str, Any]] = []

    tipos = TipoDocumento.objects.using(db_alias).filter(
        clase_documento__in=CLASES_DOCUMENTO_FACTURACION_ELECTRONICA
    )
    for tipo in tipos:
        tipo_id = str(tipo.id)
        descripcion = snapshot.get(tipo_id, tipo.descripcion)
        if (
            tipo.es_documento_electronico
            and tipo.descripcion == descripcion
            and not snapshot
        ):
            continue

        tipo.es_documento_electronico = True
        tipo.descripcion = descripcion
        tipo.save(
            update_fields=["es_documento_electronico", "descripcion", "updated_at"]
        )
        actualizados.append(_serializar_tipo_documento(tipo))

    return actualizados
