"""Resolución de FKs por nombre/código para OceanicIA (sin pedir IDs al usuario)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from django.db.models import Q

from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.productos import Producto


def es_fk_numerica(valor: Any) -> bool:
    if valor in (None, ""):
        return False
    if isinstance(valor, bool):
        return False
    if isinstance(valor, int):
        return True
    text = str(valor).strip()
    return text.isdigit()


def _normalizar_identificacion(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def _buscar_terceros_por_texto(texto: str) -> list[Tercero]:
    """Busca terceros activos por NIT/cédula (exacto o normalizado) o por nombre."""
    texto = str(texto or "").strip()
    if not texto:
        return []

    por_ident = Tercero.objects.filter(
        identificacion__iexact=texto, activo=True
    ).first()
    if por_ident:
        return [por_ident]

    norm = _normalizar_identificacion(texto)
    if norm:
        candidatos = list(
            Tercero.objects.filter(activo=True)
            .filter(Q(identificacion__icontains=norm) | Q(identificacion__iexact=texto))
            .order_by("id")[:12]
        )
        exactos = [
            t
            for t in candidatos
            if _normalizar_identificacion(t.identificacion or "") == norm
        ]
        if len(exactos) == 1:
            return exactos
        if len(exactos) > 1:
            return exactos[:6]
        if len(candidatos) == 1:
            return candidatos

    matches = list(
        Tercero.objects.filter(activo=True)
        .filter(
            Q(descripcion__iexact=texto)
            | Q(descripcion__icontains=texto)
            | Q(nombre_1__icontains=texto)
            | Q(apellido_1__icontains=texto)
            | Q(nombre_2__icontains=texto)
            | Q(apellido_2__icontains=texto)
        )
        .order_by("descripcion", "id")[:6]
    )
    if matches:
        return matches

    return _buscar_terceros_por_tokens(texto)


def _buscar_terceros_por_tokens(texto: str) -> list[Tercero]:
    """Busca terceros cuyos campos de nombre contengan cada palabra del texto."""
    tokens = [t for t in re.split(r"\s+", texto.strip()) if len(t) >= 2]
    if len(tokens) < 2:
        return []

    qs = Tercero.objects.filter(activo=True)
    for token in tokens:
        qs = qs.filter(
            Q(descripcion__icontains=token)
            | Q(nombre_1__icontains=token)
            | Q(nombre_2__icontains=token)
            | Q(apellido_1__icontains=token)
            | Q(apellido_2__icontains=token)
        )
    return list(qs.order_by("descripcion", "id")[:6])


def _normalizar_texto_busqueda(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _buscar_productos_por_descripcion(texto: str) -> list[Producto]:
    """Busca productos por descripción (exacto, parcial y sin tildes)."""
    texto = str(texto or "").strip()
    if not texto:
        return []

    matches = list(
        Producto.objects.filter(activo=True, descripcion__iexact=texto).order_by("id")[
            :6
        ]
    )
    if not matches:
        matches = list(
            Producto.objects.filter(activo=True, descripcion__icontains=texto).order_by(
                "descripcion", "id"
            )[:6]
        )
    if matches:
        return matches

    norm_busqueda = _normalizar_texto_busqueda(texto).lower()
    tokens = [t for t in re.split(r"\s+", norm_busqueda) if len(t) >= 2]
    primer_token = tokens[0] if tokens else norm_busqueda
    candidatos = list(
        Producto.objects.filter(
            activo=True, descripcion__icontains=primer_token
        ).order_by("descripcion", "id")[:50]
    )
    matches = [
        p
        for p in candidatos
        if _normalizar_texto_busqueda(p.descripcion or "").lower() == norm_busqueda
        or norm_busqueda in _normalizar_texto_busqueda(p.descripcion or "").lower()
    ]
    if len(matches) > 1:
        exactos = [
            p
            for p in matches
            if _normalizar_texto_busqueda(p.descripcion or "").lower() == norm_busqueda
        ]
        if len(exactos) == 1:
            return exactos
    return matches[:6]


def resolver_producto_fk(valor: Any, *, idx: int | None = None) -> int:
    """Resuelve inp_producto.id desde id numérico, código o descripción."""
    pref = f"item #{idx}: " if idx is not None else ""
    if valor in (None, ""):
        raise IaAccionNoEjecutableError(
            motivo=f"{pref}para continuar, indícame el producto (nombre, código o referencia)."
        )
    if es_fk_numerica(valor):
        producto_id = int(str(valor).strip())
        if not Producto.objects.filter(id=producto_id, activo=True).exists():
            raise IaAccionNoEjecutableError(
                motivo=f"{pref}para continuar, indícame un producto activo válido."
            )
        return producto_id

    texto = str(valor).strip()
    por_codigo = Producto.objects.filter(codigo__iexact=texto, activo=True).first()
    if por_codigo:
        return por_codigo.id

    matches = _buscar_productos_por_descripcion(texto)
    if not matches:
        raise IaAccionNoEjecutableError(
            motivo=(
                f"{pref}para continuar, verifica el nombre del producto «{texto}» "
                "o créalo antes de facturar."
            )
        )
    if len(matches) > 1:
        opciones = ", ".join(f"«{p.codigo}» {p.descripcion}" for p in matches[:5])
        raise IaAccionNoEjecutableError(
            motivo=(
                f"{pref}hay varios productos parecidos a «{texto}»: {opciones}. "
                "Indica cuál usando el nombre completo o el código del producto."
            )
        )
    return matches[0].id


def resolver_tercero_fk(valor: Any) -> int:
    if valor in (None, ""):
        raise IaAccionNoEjecutableError(
            motivo="para continuar, indícame el tercero (identificación o nombre)."
        )

    texto = str(valor).strip()
    # NIT/cédula numéricos (>= 6 dígitos) no son ids internos del ERP.
    if es_fk_numerica(valor) and len(_normalizar_identificacion(texto)) >= 6:
        matches = _buscar_terceros_por_texto(texto)
        if len(matches) == 1:
            return matches[0].id
        if len(matches) > 1:
            opciones = ", ".join(
                f"{t.nombre_completo} ({t.identificacion})" for t in matches[:5]
            )
            raise IaAccionNoEjecutableError(
                motivo=(
                    f"hay varios terceros parecidos a «{texto}»: {opciones}. "
                    "Indica cuál usando la identificación o el nombre completo."
                )
            )

    if es_fk_numerica(valor):
        tercero_id = int(texto)
        if not Tercero.objects.filter(id=tercero_id, activo=True).exists():
            raise IaAccionNoEjecutableError(
                motivo="para continuar, indícame un tercero activo válido."
            )
        return tercero_id

    matches = _buscar_terceros_por_texto(texto)
    if not matches:
        raise IaAccionNoEjecutableError(
            motivo=(
                f"para continuar con «{texto}», indícame la identificación "
                "(NIT/cédula) o el nombre completo del tercero."
            )
        )
    if len(matches) > 1:
        opciones = ", ".join(
            f"{t.nombre_completo} ({t.identificacion})" for t in matches[:5]
        )
        raise IaAccionNoEjecutableError(
            motivo=(
                f"hay varios terceros parecidos a «{texto}»: {opciones}. "
                "Indica cuál usando la identificación o el nombre completo."
            )
        )
    return matches[0].id


def resolver_bodega_fk(valor: Any, *, idx: int | None = None) -> int:
    """Resuelve inp_bodega.id desde id numérico, prefijo o descripción."""
    pref = f"item #{idx}: " if idx is not None else ""
    if valor in (None, ""):
        raise IaAccionNoEjecutableError(
            motivo=f"{pref}para continuar, indícame la bodega (nombre, prefijo o referencia)."
        )
    if es_fk_numerica(valor):
        bodega_id = int(str(valor).strip())
        if not Bodega.objects.filter(id=bodega_id, activo=True).exists():
            raise IaAccionNoEjecutableError(
                motivo=f"{pref}para continuar, indícame una bodega activa válida."
            )
        return bodega_id

    texto = str(valor).strip()
    por_prefijo = Bodega.objects.filter(prefijo__iexact=texto, activo=True).first()
    if por_prefijo:
        return por_prefijo.id

    matches = list(
        Bodega.objects.filter(activo=True, descripcion__iexact=texto).order_by("id")[:6]
    )
    if not matches:
        matches = list(
            Bodega.objects.filter(activo=True, descripcion__icontains=texto).order_by(
                "descripcion", "id"
            )[:6]
        )
    if not matches:
        raise IaAccionNoEjecutableError(
            motivo=(
                f"{pref}para continuar, verifica el nombre o el prefijo de la "
                f"bodega «{texto}»."
            )
        )
    if len(matches) > 1:
        opciones = ", ".join(f"«{b.prefijo}» {b.descripcion}" for b in matches[:5])
        raise IaAccionNoEjecutableError(
            motivo=(
                f"{pref}hay varias bodegas parecidas a «{texto}»: {opciones}. "
                "Indica cuál usando el nombre completo o el prefijo."
            )
        )
    return matches[0].id


def resolver_vendedor_fk(valor: Any) -> int:
    """Resuelve ttp_vendedor.id desde id numérico, identificación o nombre."""
    if valor in (None, ""):
        raise IaAccionNoEjecutableError(
            motivo="Para completar la factura, indícame el vendedor por nombre."
        )
    texto = str(valor).strip()
    if es_fk_numerica(valor):
        vendedor_id = int(texto)
        if not Vendedores.objects.filter(id=vendedor_id, activo=True).exists():
            raise IaAccionNoEjecutableError(
                motivo=("Para completar la factura, indícame el nombre del vendedor.")
            )
        return vendedor_id

    por_ident = Vendedores.objects.filter(
        identificacion__iexact=texto, activo=True
    ).first()
    if por_ident:
        return por_ident.id

    matches = list(
        Vendedores.objects.filter(activo=True, nombre__iexact=texto).order_by("id")[:6]
    )
    if not matches:
        matches = list(
            Vendedores.objects.filter(activo=True, nombre__icontains=texto).order_by(
                "nombre", "id"
            )[:6]
        )
    if not matches:
        raise IaAccionNoEjecutableError(
            motivo=(
                "Para completar la factura, indícame el nombre exacto de un "
                f"vendedor activo (probé con «{texto}»)."
            )
        )
    if len(matches) > 1:
        opciones = ", ".join(v.nombre for v in matches[:5])
        raise IaAccionNoEjecutableError(
            motivo=(
                f"Hay varios vendedores parecidos a «{texto}»: {opciones}. "
                "Indica cuál usando el nombre completo."
            )
        )
    return matches[0].id


def _resolver_por_descripcion_catalogo(
    *,
    modelo: type,
    valor: Any,
    etiqueta: str,
    pref: str = "",
    solo_activos: bool = True,
    campo_codigo: str | None = "codigo",
) -> int:
    """ID de catálogo por pk, código o descripción (activos)."""
    prefijo = pref or ""
    if valor in (None, ""):
        raise IaAccionNoEjecutableError(
            motivo=f"{prefijo}indica {etiqueta} por nombre o código."
        )
    qs = modelo.objects.all()
    if solo_activos and hasattr(modelo, "activo"):
        qs = qs.filter(activo=True)

    if es_fk_numerica(valor):
        pk = int(str(valor).strip())
        if qs.filter(pk=pk).exists():
            return pk

    texto = str(valor).strip()
    if campo_codigo:
        por_codigo = qs.filter(**{f"{campo_codigo}__iexact": texto}).first()
        if por_codigo:
            return por_codigo.id

    matches = list(qs.filter(descripcion__iexact=texto).order_by("id")[:6])
    if not matches:
        matches = list(
            qs.filter(descripcion__icontains=texto).order_by("descripcion", "id")[:6]
        )
    if not matches:
        raise IaAccionNoEjecutableError(
            motivo=(
                f"{prefijo}no encontré {etiqueta} activo con «{texto}». "
                "Usa el nombre exacto del catálogo."
            )
        )
    if len(matches) > 1:
        opciones = ", ".join(f"«{m.descripcion}»" for m in matches[:5])
        raise IaAccionNoEjecutableError(
            motivo=(
                f"{prefijo}hay varias opciones de {etiqueta} para «{texto}»: "
                f"{opciones}. Indica el nombre completo."
            )
        )
    return matches[0].id


def resolver_forma_pago_fk(valor: Any) -> int:
    from ewoa.inventory.models.forma_pago import FormaDePago

    return _resolver_por_descripcion_catalogo(
        modelo=FormaDePago,
        valor=valor,
        etiqueta="la forma de pago",
        campo_codigo=None,
    )


def resolver_unidad_medida_fk(valor: Any) -> int:
    from ewoa.core.models.unidad_medida import UnidadDeMedida

    return _resolver_por_descripcion_catalogo(
        modelo=UnidadDeMedida,
        valor=valor,
        etiqueta="la unidad de medida",
    )


def resolver_grupo_fk(valor: Any) -> int:
    from ewoa.inventory.models.grupo import Grupo

    return _resolver_por_descripcion_catalogo(
        modelo=Grupo,
        valor=valor,
        etiqueta="el grupo del producto",
        campo_codigo=None,
    )


def resolver_subgrupo_fk(valor: Any) -> int:
    from ewoa.inventory.models.grupo import Subgrupo

    return _resolver_por_descripcion_catalogo(
        modelo=Subgrupo,
        valor=valor,
        etiqueta="el subgrupo del producto",
        solo_activos=False,
        campo_codigo=None,
    )
