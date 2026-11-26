"""Operaciones de negocio sobre plantillas de campaña."""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.utils.text import slugify

from ewoa.marketing.models.plantilla import PlantillaMensajeMarketing

MAX_INTENTOS_CODIGO = 10


def generar_codigo_unico_plantilla(nombre: str) -> str:
    """Genera un slug único para una plantilla a partir del nombre."""
    base = slugify(nombre or "plantilla")[:45] or "plantilla"
    codigo = base
    n = 1
    while PlantillaMensajeMarketing.objects.filter(codigo=codigo).exists():
        sufijo = f"-{n}"
        codigo = f"{base[: max(1, 50 - len(sufijo))]}{sufijo}"
        n += 1
    return codigo


def crear_plantilla(**validated_data) -> PlantillaMensajeMarketing:
    """Crea plantilla capturando colisiones de código bajo concurrencia."""
    codigo = (validated_data.get("codigo") or "").strip()
    ultimo_error: IntegrityError | None = None

    for _ in range(MAX_INTENTOS_CODIGO):
        if not codigo:
            codigo = generar_codigo_unico_plantilla(validated_data.get("nombre", ""))
        payload = {**validated_data, "codigo": codigo}
        try:
            with transaction.atomic():
                return PlantillaMensajeMarketing.objects.create(**payload)
        except IntegrityError as error:
            ultimo_error = error
            codigo = ""
            continue

    raise IntegrityError(
        "No se pudo reservar un código único de plantilla."
    ) from ultimo_error
