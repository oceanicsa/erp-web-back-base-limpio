"""
Normalización del body de productos antes de ProductoService (mismo contrato que POST
/api/inventario/productos/).
"""

from __future__ import annotations

import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import models

from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.models.tipo_inventario import (
    TipoDeInventario,
    TipoInventarioClasificacionChoices,
)

_ALIASES_PASARELA = {
    "grupo_codigo": "grupo",
    "subgrupo_codigo": "subgrupo",
    "unidad_medida_codigo": "unidad_medida",
}

_ENUM_TIPO_INVENTARIO = {
    "producto": TipoInventarioClasificacionChoices.MERCANCIA,
    "mercancia": TipoInventarioClasificacionChoices.MERCANCIA,
    "mercancía": TipoInventarioClasificacionChoices.MERCANCIA,
    "servicio": TipoInventarioClasificacionChoices.SERVICIO,
    "materia_prima": TipoInventarioClasificacionChoices.MATERIA_PRIMA,
    "activo_fijo": TipoInventarioClasificacionChoices.ACTIVO_FIJO,
}


def normalizar_payload_producto_entrada(
    raw: dict[str, Any],
    *,
    db_alias: str,
) -> dict[str, Any]:
    """
    Copia el dict y resuelve alias legacy / pasarela sin tocar el contrato REST principal.
    """
    payload = dict(raw)
    for origen, destino in _ALIASES_PASARELA.items():
        if origen in payload and destino not in payload:
            payload[destino] = payload[origen]
    tarifa_id = _resolver_tarifa_iva_id(payload, db_alias=db_alias)
    if tarifa_id is not None:
        payload["tarifa_iva"] = tarifa_id
    _resolver_fks_catalogo(payload, db_alias=db_alias)
    return payload


def _resolver_fks_catalogo(payload: dict[str, Any], *, db_alias: str) -> None:
    if "grupo" in payload:
        payload["grupo"] = _resolver_fk_grupo(payload.get("grupo"), db_alias=db_alias)
    if "subgrupo" in payload:
        payload["subgrupo"] = _resolver_fk_subgrupo(
            payload.get("subgrupo"), db_alias=db_alias
        )
    if "unidad_medida" in payload:
        payload["unidad_medida"] = _resolver_fk_unidad_medida(
            payload.get("unidad_medida"), db_alias=db_alias
        )
    if "tipo_inventario" in payload:
        payload["tipo_inventario"] = _resolver_fk_tipo_inventario(
            payload.get("tipo_inventario"), db_alias=db_alias
        )


def _es_id_numerico(valor: Any) -> bool:
    if isinstance(valor, bool):
        return False
    if isinstance(valor, int):
        return True
    if isinstance(valor, str) and valor.strip().isdigit():
        return True
    return False


def _a_id_si_numerico(valor: Any) -> int | None:
    if valor in (None, ""):
        return None
    if _es_id_numerico(valor):
        return int(valor)
    return None


def _qs_activo(modelo: type[models.Model], db_alias: str):
    qs = modelo.objects.using(db_alias)
    try:
        modelo._meta.get_field("activo")
    except models.FieldDoesNotExist:
        return qs
    return qs.filter(activo=True)


def _texto_normalizado(valor: Any) -> str:
    """Trim + espacios internos; sin cambiar mayúsculas (la comparación usa iexact)."""
    return " ".join(str(valor or "").strip().split())


def _clave_comparacion(valor: Any) -> str:
    """
    Igualdad «exacta» ignorando mayúsculas y tildes (Mercancia = Mercancía).
    """
    texto = _texto_normalizado(valor).casefold()
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def _resolver_por_descripcion_o_codigo(
    valor: Any,
    *,
    modelo: type[models.Model],
    db_alias: str,
    nombre_catalogo: str,
    campos: tuple[str, ...] = ("descripcion",),
) -> int | None:
    pk = _a_id_si_numerico(valor)
    if pk is not None:
        return pk
    if valor in (None, ""):
        return None
    texto = _texto_normalizado(valor)
    qs = _qs_activo(modelo, db_alias)
    clave = _clave_comparacion(texto)
    for campo in campos:
        fila = qs.filter(**{f"{campo}__iexact": texto}).first()
        if fila is not None:
            return int(fila.pk)
    if "codigo" in campos or hasattr(modelo, "codigo"):
        fila = qs.filter(codigo__iexact=texto).first()
        if fila is not None:
            return int(fila.pk)
    coincidencias: dict[int, models.Model] = {}
    for fila in qs:
        for campo in campos:
            valor_campo = getattr(fila, campo, None)
            if valor_campo is not None and _clave_comparacion(valor_campo) == clave:
                coincidencias[int(fila.pk)] = fila
                break
        else:
            if hasattr(fila, "codigo") and fila.codigo:
                if _clave_comparacion(fila.codigo) == clave:
                    coincidencias[int(fila.pk)] = fila
    if len(coincidencias) == 1:
        return int(next(iter(coincidencias)))
    if len(coincidencias) > 1:
        raise IntegracionNegocioError(
            (
                f"Hay varios registros de {nombre_catalogo} que coinciden con "
                f"«{texto}»; use el id numérico."
            ),
            code="INTEGRACION_PRODUCTO",
        )
    raise IntegracionNegocioError(
        (
            f"No se encontró {nombre_catalogo} para «{texto}». "
            "Use el id numérico del catálogo o la descripción/código exacta del ERP."
        ),
        code="INTEGRACION_PRODUCTO",
    )


def _resolver_fk_grupo(valor: Any, *, db_alias: str) -> int | None:
    return _resolver_por_descripcion_o_codigo(
        valor,
        modelo=Grupo,
        db_alias=db_alias,
        nombre_catalogo="grupo de inventario",
        campos=("descripcion",),
    )


def _resolver_fk_subgrupo(valor: Any, *, db_alias: str) -> int | None:
    return _resolver_por_descripcion_o_codigo(
        valor,
        modelo=Subgrupo,
        db_alias=db_alias,
        nombre_catalogo="subgrupo",
        campos=("descripcion",),
    )


def _resolver_fk_unidad_medida(valor: Any, *, db_alias: str) -> int | None:
    return _resolver_por_descripcion_o_codigo(
        valor,
        modelo=UnidadDeMedida,
        db_alias=db_alias,
        nombre_catalogo="unidad de medida",
        campos=("descripcion", "codigo"),
    )


def _resolver_fk_tipo_inventario(valor: Any, *, db_alias: str) -> int | None:
    pk = _a_id_si_numerico(valor)
    if pk is not None:
        return pk
    if valor in (None, ""):
        return None
    texto = _texto_normalizado(valor)
    clave = _clave_comparacion(texto).replace(" ", "_")
    if clave == "kit":
        fila = _qs_activo(TipoDeInventario, db_alias).filter(es_combo=True).first()
        if fila is not None:
            return int(fila.id)
    clasificacion = _ENUM_TIPO_INVENTARIO.get(clave)
    if clasificacion is not None:
        fila = (
            _qs_activo(TipoDeInventario, db_alias)
            .filter(tipo_inventario=clasificacion)
            .order_by("id")
            .first()
        )
        if fila is not None:
            return int(fila.id)
    return _resolver_por_descripcion_o_codigo(
        valor,
        modelo=TipoDeInventario,
        db_alias=db_alias,
        nombre_catalogo="tipo de inventario (contabilización)",
        campos=("descripcion",),
    )


def _resolver_tarifa_iva_id(
    payload: dict[str, Any],
    *,
    db_alias: str,
) -> int | None:
    tarifa = payload.get("tarifa_iva")
    pct = payload.get("porcentaje_iva")
    if tarifa not in (None, ""):
        try:
            tid = int(tarifa)
        except (TypeError, ValueError) as exc:
            raise IntegracionNegocioError(
                f"tarifa_iva inválida: {tarifa}",
                code="INTEGRACION_PRODUCTO",
            ) from exc
        if DianTarifaIva.objects.using(db_alias).filter(pk=tid).exists():
            return tid
        return _tarifa_iva_id_desde_porcentaje(tarifa, db_alias=db_alias)
    if pct not in (None, ""):
        return _tarifa_iva_id_desde_porcentaje(pct, db_alias=db_alias)
    return None


def _tarifa_iva_id_desde_porcentaje(valor: Any, *, db_alias: str) -> int:
    try:
        pct = Decimal(str(valor).strip())
    except (InvalidOperation, ValueError) as exc:
        raise IntegracionNegocioError(
            f"porcentaje_iva inválido: {valor}",
            code="INTEGRACION_PRODUCTO",
        ) from exc
    tarifa = (
        DianTarifaIva.objects.using(db_alias)
        .filter(porcentaje=pct)
        .order_by("id")
        .first()
    )
    if tarifa is None:
        raise IntegracionNegocioError(
            (
                f"No hay tarifa de IVA con porcentaje {pct} en el tenant. "
                "Use tarifa_iva (id) como en POST /api/inventario/productos/."
            ),
            code="INTEGRACION_PRODUCTO_TARIFA_IVA",
        )
    return int(tarifa.id)
