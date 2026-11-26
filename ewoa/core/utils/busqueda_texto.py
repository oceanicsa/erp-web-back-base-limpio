"""
Reglas de coincidencia para búsqueda de terceros y productos (POS / autocompletados).
"""

from __future__ import annotations

import re
import unicodedata
from typing import TYPE_CHECKING, Iterable

from django.db.models import Q

if TYPE_CHECKING:
    from ewoa.common.models.tercero import Tercero
    from ewoa.inventory.models.productos import Producto

MIN_CARACTERES_BUSQUEDA_TERCERO = 2


def normalizar_texto_busqueda(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    sin_tildes = "".join(c for c in nfkd if not unicodedata.combining(c))
    return sin_tildes.lower().strip()


def normalizar_nit_busqueda(texto: str) -> str:
    """
    Quita solo separadores NIT (espacio, punto, guion), no letras.
    """
    return re.sub(r"[\s.\-]", "", (texto or "").strip())


def _identificacion_solo_numerica(identificacion: str) -> bool:
    limpio = normalizar_nit_busqueda(identificacion)
    return bool(limpio) and limpio.isdigit()


def tokenizar_busqueda(texto: str) -> list[str]:
    norm = normalizar_texto_busqueda(texto)
    return [t for t in re.split(r"\s+", norm) if t]


def palabras_de_texto(texto: str) -> list[str]:
    return tokenizar_busqueda(texto)


def palabra_inicia_con_alguna_palabra(texto: str, token: str) -> bool:
    tok = normalizar_texto_busqueda(token)
    if not tok:
        return False
    for palabra in palabras_de_texto(texto):
        if palabra.startswith(tok):
            return True
    return False


def nit_inicia_con(identificacion: str, consulta: str) -> bool:
    nit_busqueda = normalizar_nit_busqueda(consulta)
    if not nit_busqueda.isdigit():
        return False
    if not _identificacion_solo_numerica(identificacion):
        return False
    nit_registro = normalizar_nit_busqueda(identificacion)
    return nit_registro.startswith(nit_busqueda)


def consulta_es_busqueda_nit(texto: str) -> bool:
    compacto = re.sub(r"[\s.\-]", "", (texto or "").strip())
    return bool(compacto) and compacto.isdigit()


def texto_nombre_tercero(
    *,
    descripcion: str = "",
    nombre_1: str = "",
    nombre_2: str = "",
    apellido_1: str = "",
    apellido_2: str = "",
) -> str:
    partes = [
        p.strip()
        for p in (nombre_1, nombre_2, apellido_1, apellido_2, descripcion)
        if (p or "").strip()
    ]
    return " ".join(partes)


def tercero_coincide_busqueda(  # pylint: disable=too-many-arguments
    *,
    identificacion: str,
    descripcion: str = "",
    nombre_1: str = "",
    nombre_2: str = "",
    apellido_1: str = "",
    apellido_2: str = "",
    consulta: str,
) -> bool:
    termino = (consulta or "").strip()
    if len(termino) < MIN_CARACTERES_BUSQUEDA_TERCERO:
        return False

    if consulta_es_busqueda_nit(termino):
        return nit_inicia_con(identificacion or "", termino)

    nombre = texto_nombre_tercero(
        descripcion=descripcion,
        nombre_1=nombre_1,
        nombre_2=nombre_2,
        apellido_1=apellido_1,
        apellido_2=apellido_2,
    )
    tokens = tokenizar_busqueda(termino)
    if not tokens:
        return False
    return all(palabra_inicia_con_alguna_palabra(nombre, t) for t in tokens)


def tercero_instancia_coincide(tercero: "Tercero", consulta: str) -> bool:
    return tercero_coincide_busqueda(
        identificacion=tercero.identificacion or "",
        descripcion=tercero.descripcion or "",
        nombre_1=tercero.nombre_1 or "",
        nombre_2=tercero.nombre_2 or "",
        apellido_1=tercero.apellido_1 or "",
        apellido_2=tercero.apellido_2 or "",
        consulta=consulta,
    )


def producto_coincide_busqueda_texto(
    *,
    descripcion: str,
    codigo: str = "",
    referencia: str = "",
    codigos_barra: Iterable[str] | None = None,
    consulta: str,
) -> bool:
    termino = (consulta or "").strip()
    if not termino:
        return True

    norm_q = normalizar_texto_busqueda(termino)
    codigos_barra = list(codigos_barra or [])

    for campo in (codigo, referencia, *codigos_barra):
        c_norm = normalizar_texto_busqueda(campo)
        if c_norm and c_norm.startswith(norm_q):
            return True

    tokens = tokenizar_busqueda(termino)
    if not tokens:
        return False
    return all(palabra_inicia_con_alguna_palabra(descripcion, t) for t in tokens)


def producto_instancia_coincide(producto: "Producto", consulta: str) -> bool:
    barcodes: list[str] = []
    if hasattr(producto, "producto_codigo_barra"):
        barcodes = [cb.codigo_barra for cb in producto.producto_codigo_barra.all()]
    return producto_coincide_busqueda_texto(
        descripcion=producto.descripcion or "",
        codigo=producto.codigo or "",
        referencia=getattr(producto, "referencia", "") or "",
        codigos_barra=barcodes,
        consulta=consulta,
    )


def _q_campo_palabra_inicia(campo: str, token: str) -> Q:
    seguro = re.escape(normalizar_texto_busqueda(token))
    return Q(**{f"{campo}__iregex": rf"(^|\s){seguro}"})


def q_prefiltro_tercero_nombre(search: str) -> Q:
    tokens = tokenizar_busqueda(search)
    if not tokens:
        return Q(pk__in=[])
    token0 = tokens[0]
    query = Q()
    for campo in (
        "descripcion",
        "nombre_1",
        "nombre_2",
        "apellido_1",
        "apellido_2",
    ):
        query |= _q_campo_palabra_inicia(campo, token0)
    return query


def filtrar_terceros_queryset(qs, consulta: str, *, limite: int = 50):
    termino = (consulta or "").strip()
    if len(termino) < MIN_CARACTERES_BUSQUEDA_TERCERO:
        return qs.none()

    tabla = qs.model._meta.db_table
    if consulta_es_busqueda_nit(termino):
        nit = normalizar_nit_busqueda(termino)
        qs = qs.extra(
            where=[
                (f"{tabla}.identificacion !~ " "'[A-Za-zÁÉÍÓÚÑáéíóúñ]'"),
                (
                    f"regexp_replace({tabla}.identificacion, "
                    "'[^0-9]', '', 'g') LIKE %s"
                ),
            ],
            params=[f"{nit}%"],
        )
    else:
        qs = qs.filter(q_prefiltro_tercero_nombre(termino))

    tope_candidatos = max(limite * 6, 120)
    candidatos = list(qs[:tope_candidatos])
    ids = [t.id for t in candidatos if tercero_instancia_coincide(t, termino)][:limite]
    if not ids:
        return qs.none()

    from django.db.models import Case, When

    orden = Case(*[When(pk=pk, then=pos) for pos, pk in enumerate(ids)])
    return qs.model.objects.filter(pk__in=ids).order_by(orden)
