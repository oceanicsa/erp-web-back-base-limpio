"""Resolución flexible de FK por texto (importación Excel)."""

import re
from decimal import Decimal
from typing import Any, Optional, Type

from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist
from django.db import models
from django.utils.text import slugify

from ewoa.inventory.models.tasa_impuestos import DianTarifaIva


def _normalize_label(value: str) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _extract_percent_number(value: str) -> Optional[Decimal]:
    match = re.search(r"(\d+(?:[.,]\d+)?)", str(value or ""))
    if not match:
        return None
    return Decimal(match.group(1).replace(",", "."))


def _descripcion_variants(text: str) -> tuple[str, ...]:
    """Variantes de texto para catálogos (ej. IVA 5 → IVA 5%)."""
    base = str(text or "").strip()
    if not base:
        return ()
    variants = [base]
    lower = _normalize_label(base)
    if lower != base:
        variants.append(lower)
    if re.match(r"^iva\s+\d+(?:[.,]\d+)?$", lower) and not base.endswith("%"):
        variants.append(f"{base}%")
    if re.match(r"^iva\s+\d+(?:[.,]\d+)?$", lower) and not base.endswith(" %"):
        variants.append(f"{base} %")
    return tuple(dict.fromkeys(variants))


def _extract_anio_from_text(value: Any) -> Optional[int]:
    match = re.search(r"(\d{4})", str(value or ""))
    if match:
        return int(match.group(1))
    text = str(value or "").strip()
    if text.isdigit():
        return int(text)
    return None


def resolve_ibua_tarifa(
    model_class: Type[models.Model],
    value: Any,
) -> models.Model:
    """Tarifa IBUA se identifica por año (no tiene descripción)."""
    anio = _extract_anio_from_text(value)
    if anio is None:
        raise ObjectDoesNotExist()
    qs = model_class.objects.filter(anio=anio)
    if qs.count() == 1:
        return qs.get()
    if qs.count() > 1:
        return qs.order_by("id").first()
    raise ObjectDoesNotExist()


def _parse_ciudad_region(text: str) -> tuple[str, Optional[str]]:
    """Separa 'Ciudad / Región', 'Ciudad - Región' o 'Ciudad, Región'."""
    for sep in (" / ", " - ", ", "):
        if sep in text:
            left, right = (p.strip() for p in text.split(sep, 1))
            if left and right:
                return left, right
    return text, None


def resolve_ciudad(
    value: Any,
    *,
    region_descripcion: Optional[str] = None,
) -> models.Model:
    """
    Resuelve Ciudad por descripción (y región si hace falta).

    En Colombia hay nombres repetidos (p. ej. La Unión). Si hay varias
    coincidencias sin región, lanza ValueError con mensaje accionable.
    """
    from ewoa.common.models.pais import Ciudad

    if value is None:
        raise ObjectDoesNotExist()
    text = str(value).strip()
    if not text:
        raise ObjectDoesNotExist()

    region_hint = str(region_descripcion or "").strip() or None
    ciudad_text, parsed_region = _parse_ciudad_region(text)
    if not region_hint and parsed_region:
        region_hint = parsed_region

    base_qs = _queryset_catalogo(Ciudad)

    # Código DANE (único cuando viene en la celda)
    if text.isdigit() or (len(text) <= 10 and text.replace("-", "").isdigit()):
        by_dane = base_qs.filter(codigo_dane=text)
        if by_dane.count() == 1:
            return by_dane.get()

    matches = base_qs.filter(descripcion__iexact=ciudad_text)
    if region_hint:
        matches = matches.filter(region__descripcion__iexact=region_hint)

    count = matches.count()
    if count == 1:
        return matches.get()
    if count == 0:
        # Reintento exacto case-sensitive (datos legacy)
        matches = base_qs.filter(descripcion=ciudad_text)
        if region_hint:
            matches = matches.filter(region__descripcion__iexact=region_hint)
        count = matches.count()
        if count == 1:
            return matches.get()
        if count == 0:
            raise ObjectDoesNotExist()

    regiones = [
        r
        for r in matches.select_related("region").values_list(
            "region__descripcion", flat=True
        )[:8]
        if r
    ]
    ejemplos = ", ".join(f"{ciudad_text} / {r}" for r in regiones) or ciudad_text
    raise ValueError(
        f"Hay varias ciudades llamadas '{ciudad_text}'. "
        f"Indique también la región, por ejemplo: {ejemplos}."
    )


def _campo_orden_catalogo(model_class: Type[models.Model]) -> str:
    for nombre in ("descripcion", "anio", "codigo"):
        try:
            model_class._meta.get_field(nombre)
            return nombre
        except FieldDoesNotExist:
            continue
    return "pk"


def _etiqueta_registro_catalogo(row: models.Model) -> str:
    if hasattr(row, "descripcion"):
        return str(row.descripcion)
    if hasattr(row, "anio"):
        extra = ""
        if hasattr(row, "tarifa"):
            extra = f" (tarifa {row.tarifa})"
        return f"Año {row.anio}{extra}"
    if hasattr(row, "codigo"):
        return str(row.codigo)
    return str(row)


def _queryset_catalogo(model_class: Type[models.Model]):
    qs = model_class.objects.all()
    try:
        model_class._meta.get_field("activo")
    except FieldDoesNotExist:
        return qs
    return qs.filter(activo=True)


def mensaje_catalogo_no_encontrado(
    value: Any,
    nombre_catalogo: str,
    model_class: Optional[Type[models.Model]] = None,
) -> str:
    """Mensaje de error con ejemplos del catálogo cuando la búsqueda falla."""
    texto = (
        f"No se encontró un registro en el catálogo para '{value}'. "
        f"Use el mismo código o descripción que aparece en el sistema "
        f"(listado de {nombre_catalogo})."
    )
    if model_class is None:
        return texto
    try:
        qs = _queryset_catalogo(model_class)
        total = qs.count()
        if total == 0:
            return (
                f"{texto} No hay registros en {nombre_catalogo}; "
                f"créelos en el ERP antes de importar productos."
            )
        orden = _campo_orden_catalogo(model_class)
        ejemplos = [_etiqueta_registro_catalogo(row) for row in qs.order_by(orden)[:10]]
        return f"{texto} Disponibles: {', '.join(ejemplos)}."
    except Exception:
        return texto


def resolve_by_descripcion(
    model_class: Type[models.Model],
    value: Any,
    *,
    lookup_fields: Optional[tuple] = None,
    percent_field: Optional[str] = None,
) -> models.Model:
    """
    Busca un registro por descripción (exacta, iexact) o por porcentaje en el texto (ej. IVA 5).
    """
    if value is None:
        raise ObjectDoesNotExist()
    text = str(value).strip()
    if not text:
        raise ObjectDoesNotExist()

    fields = lookup_fields or ("descripcion",)
    base_qs = _queryset_catalogo(model_class)
    for candidate in _descripcion_variants(text):
        for field_name in fields:
            qs = base_qs.filter(**{field_name: candidate})
            if qs.count() == 1:
                return qs.get()
            qs = base_qs.filter(**{f"{field_name}__iexact": candidate})
            if qs.count() == 1:
                return qs.get()

    slug = slugify(text)
    if slug and "codigo" in fields:
        qs = base_qs.filter(codigo=slug)
        if qs.count() == 1:
            return qs.get()
        qs = base_qs.filter(codigo__iexact=slug)
        if qs.count() == 1:
            return qs.get()

    if percent_field:
        pct = _extract_percent_number(text)
        if pct is not None:
            qs = base_qs.filter(**{percent_field: pct})
            if qs.count() == 1:
                return qs.get()

    if "descripcion" in fields:
        try:
            model_class._meta.get_field("descripcion")
            qs = base_qs.filter(descripcion__icontains=text.strip())
            if qs.count() == 1:
                return qs.get()
        except FieldDoesNotExist:
            pass
    if "codigo" in fields:
        qs = base_qs.filter(codigo__icontains=text.strip())
        if qs.count() == 1:
            return qs.get()

    raise ObjectDoesNotExist()


def _mensaje_varias_tarifas_iva_cero(qs) -> str:
    nombres = [
        str(d)
        for d in qs.order_by("descripcion").values_list("descripcion", flat=True)[:10]
    ]
    lista = ", ".join(nombres) if nombres else "(sin descripciones)"
    return (
        "Hay varias tarifas al 0 %. "
        "Use la descripción exacta del catálogo (ej. Exento, Excluido, IVA 0 %). "
        f"Disponibles: {lista}."
    )


def resolve_tarifa_iva_importacion(value: Any) -> DianTarifaIva:
    """
    Resuelve tarifa IVA en importación; desambigua 0 % (exento/excluido/IVA 0).
    """
    if value is None:
        raise ObjectDoesNotExist()
    text_orig = str(value).strip()
    if not text_orig:
        raise ObjectDoesNotExist()

    try:
        resolved = resolve_by_descripcion(
            DianTarifaIva, value, percent_field="porcentaje"
        )
        if isinstance(resolved, DianTarifaIva):
            return resolved
    except ObjectDoesNotExist:
        pass

    text = _normalize_label(text_orig)
    base_qs = _queryset_catalogo(DianTarifaIva)
    pct = _extract_percent_number(text_orig)
    if pct is None or pct != Decimal("0"):
        raise ObjectDoesNotExist()

    qs0 = base_qs.filter(porcentaje=Decimal("0"))
    if not qs0.exists():
        raise ObjectDoesNotExist()

    if "excluido" in text:
        cand = qs0.filter(excluido=True)
        if cand.count() == 1:
            return cand.get()
    if "exento" in text and "excluido" not in text:
        cand = qs0.filter(exento=True, excluido=False)
        if cand.count() == 1:
            return cand.get()

    plain = qs0.filter(exento=False, excluido=False)
    if qs0.count() == 1:
        return qs0.get()
    if plain.count() == 1 and (
        text in ("iva 0", "iva 0%", "0", "0%")
        or text_orig.lower().startswith("iva 0")
    ):
        return plain.get()

    raise ValueError(_mensaje_varias_tarifas_iva_cero(qs0))
