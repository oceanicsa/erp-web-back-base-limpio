from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.models.pais import Ciudad
from ewoa.common.models.periodo import Periodo
from ewoa.common.models.tercero import Tercero, TipoTercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.utils.informe_tabla_alineacion import alineacion_css_por_tipo
from ewoa.informes_personalizables.catalogo import (
    POSICIONES_PDF_DEFAULT,
    campo_por_key,
    deduplicar_bloques_pdf_estandar,
    es_bloque_texto_libre,
    filtros_habilitados_efectivos,
    id_desde_bloque_texto_libre,
    layout_pdf_default,
    mapa_filtros,
    tabla_label,
)
from ewoa.informes_personalizables.models import EstructuraInforme
from ewoa.informes_personalizables.services import informe_query_service
from ewoa.informes_personalizables.services.informe_query_service import ESTADO_LABEL
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.grupo import Grupo
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)

_PREVIEW_FILAS = 5


def _alineacion_columna(tipo: str) -> str:
    return alineacion_css_por_tipo(tipo)


def _peso_ancho_columna(tipo: str) -> float:
    if tipo in {"numero", "fecha"}:
        return 1.0
    if tipo == "booleano":
        return 0.75
    return 2.0


def _columnas_con_alineacion(columnas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not columnas:
        return []

    pesos = [_peso_ancho_columna(columna.get("tipo", "texto")) for columna in columnas]
    total_peso = sum(pesos) or 1

    resultado = []
    for columna, peso in zip(columnas, pesos):
        item = dict(columna)
        item["align"] = _alineacion_columna(columna.get("tipo", "texto"))
        item["width_pct"] = round(peso / total_peso * 100, 2)
        resultado.append(item)
    return resultado


def _celdas_fila(fila: dict, columnas: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    celdas = []
    for columna in columnas:
        celdas.append(
            {
                "valor": fila.get(columna["key"], ""),
                "align": columna.get(
                    "align", _alineacion_columna(columna.get("tipo", "texto"))
                ),
            }
        )
    return celdas


def _filas_ordenadas(resultado: dict, columnas: List[Dict[str, Any]]) -> list:
    filas = []
    for fila in resultado["filas"]:
        filas.append({"celdas": _celdas_fila(fila, columnas)})
    return filas


def _totales_ordenados(resultado: dict, columnas: List[Dict[str, Any]]) -> list:
    totales = resultado.get("totales") or {}
    label_index = resultado.get("totales_label_index", 0)
    celdas = []
    for index, columna in enumerate(columnas):
        if index == label_index:
            valor = "Totales"
        else:
            valor = totales.get(columna["key"], "")
        celdas.append(
            {
                "valor": valor,
                "align": columna.get(
                    "align", _alineacion_columna(columna.get("tipo", "texto"))
                ),
            }
        )
    return celdas


def _as_int_list(valor: Any) -> List[int]:
    if valor is None or valor == "":
        return []
    if isinstance(valor, list):
        resultado = []
        for item in valor:
            try:
                resultado.append(int(item))
            except (TypeError, ValueError):
                continue
        return resultado
    try:
        return [int(valor)]
    except (TypeError, ValueError):
        return []


def _valor_filtro_legible(valor: Any) -> str:
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, list):
        return ", ".join(str(item) for item in valor)
    return str(valor)


def _etiquetas_por_ids(modelo, ids: List[int], campo: str = "descripcion") -> str:
    if not ids:
        return "—"
    etiquetas = list(
        modelo.objects.filter(pk__in=ids).order_by(campo).values_list(campo, flat=True)
    )
    if not etiquetas:
        return "—"
    return ", ".join(str(item) for item in etiquetas)


def _valor_rango_fechas(filtros: dict) -> str:
    desde = filtros.get("fecha_desde")
    hasta = filtros.get("fecha_hasta")
    if desde and hasta:
        return f"{desde} — {hasta}"
    if desde or hasta:
        return _valor_filtro_legible(desde or hasta)
    return "—"


def _valor_filtro_por_componente(
    componente: str,
    tipo: str,
    valor: Any,
    filtros: dict,
    key: str,
) -> str:
    if key == "fecha_desde" or componente == "rango_fechas":
        return _valor_rango_fechas(filtros)
    if tipo == "booleano" or isinstance(valor, bool):
        return _valor_filtro_legible(valor)
    if componente == "estados_cartera":
        estados = valor if isinstance(valor, list) else [valor]
        etiquetas = [ESTADO_LABEL.get(str(item), str(item)) for item in estados if item]
        return ", ".join(etiquetas) if etiquetas else "—"

    lookup_por_componente = {
        "ciudad": (Ciudad, "descripcion"),
        "tipo_tercero": (TipoTercero, "descripcion"),
        "tercero": (Tercero, "descripcion"),
        "vendedores": (Vendedores, "nombre"),
        "grupos": (Grupo, "descripcion"),
        "producto": (Producto, "descripcion"),
        "tipos_inventario": (TipoDeInventario, "descripcion"),
        "bodegas": (Bodega, "descripcion"),
        "tipos_documento": (TipoDocumento, "descripcion"),
        "formas_pago": (FormaDePago, "descripcion"),
        "periodo": (Periodo, "descripcion"),
    }
    config = lookup_por_componente.get(componente)
    if config:
        modelo, campo = config
        return _etiquetas_por_ids(modelo, _as_int_list(valor), campo)

    return _valor_filtro_legible(valor)


def _filtros_items(tabla_base: str, filtros: dict) -> List[Dict[str, str]]:
    labels = mapa_filtros(tabla_base)
    filtros = dict(filtros or {})
    items = []
    for key, valor in filtros.items():
        if valor in (None, "", [], False):
            continue
        if key == "fecha_hasta" and filtros.get("fecha_desde"):
            continue
        meta = labels.get(key, {})
        componente = str(meta.get("componente", ""))
        tipo = str(meta.get("tipo", "lista"))
        items.append(
            {
                "label": meta.get("label", key.replace("_", " ").title()),
                "valor": _valor_filtro_por_componente(
                    componente, tipo, valor, filtros, key
                ),
            }
        )
    return items


def _valor_filtro_preview(key: str, defaults: dict) -> str:
    if key == "fecha_desde":
        desde = defaults.get("fecha_desde")
        hasta = defaults.get("fecha_hasta")
        if desde and hasta:
            return f"{desde} — {hasta}"
        if desde or hasta:
            return _valor_filtro_legible(desde or hasta)
        return "—"
    valor = defaults.get(key)
    if valor in (None, "", [], False):
        return "—"
    return _valor_filtro_legible(valor)


def _filtros_items_preview(estructura: EstructuraInforme) -> List[Dict[str, str]]:
    labels = mapa_filtros(estructura.tabla_base)
    defaults = dict(estructura.filtros_default or {})
    items = []
    for key in filtros_habilitados_efectivos(estructura):
        meta = labels.get(key, {})
        items.append(
            {
                "label": meta.get("label", key.replace("_", " ").title()),
                "valor": _valor_filtro_preview(key, defaults),
            }
        )
    return items


def _layout_efectivo(
    estructura: EstructuraInforme, layout_override: Optional[dict]
) -> dict:
    base = deepcopy(estructura.layout_pdf or layout_pdf_default())
    if not layout_override:
        return base
    if isinstance(layout_override.get("bloques"), list):
        base["bloques"] = layout_override["bloques"]
    if isinstance(layout_override.get("estilos"), dict):
        base["estilos"] = {**base.get("estilos", {}), **layout_override["estilos"]}
    if isinstance(layout_override.get("opciones"), dict):
        base["opciones"] = {**base.get("opciones", {}), **layout_override["opciones"]}
    if isinstance(layout_override.get("posiciones"), dict):
        override_pos = layout_override["posiciones"]
        base_pos = base.get("posiciones") or POSICIONES_PDF_DEFAULT
        base["posiciones"] = {
            **POSICIONES_PDF_DEFAULT,
            **base_pos,
            **override_pos,
            "encabezado": {
                **POSICIONES_PDF_DEFAULT["encabezado"],
                **(base_pos.get("encabezado") or {}),
                **(override_pos.get("encabezado") or {}),
            },
        }
    textos_override = layout_override.get("textos_libres")
    if textos_override is None:
        textos_override = layout_override.get("textosLibres")
    if isinstance(textos_override, list):
        base["textos_libres"] = textos_override
    orden_override = layout_override.get("orden_columnas")
    if orden_override is None:
        orden_override = layout_override.get("ordenColumnas")
    if isinstance(orden_override, list):
        base["orden_columnas"] = orden_override
    return base


def _ordenar_columnas(
    columnas: List[Dict[str, Any]], layout: dict
) -> List[Dict[str, Any]]:
    orden = layout.get("orden_columnas") or []
    if not orden:
        return columnas
    mapa = {columna["key"]: columna for columna in columnas}
    ordenadas = [mapa[key] for key in orden if key in mapa]
    for columna in columnas:
        if columna["key"] not in orden:
            ordenadas.append(columna)
    return ordenadas


def _mapa_textos_libres(layout: dict) -> Dict[str, Dict[str, str]]:
    textos = layout.get("textos_libres") or []
    return {
        str(item.get("id")): {
            "contenido": str(item.get("contenido", "")),
            "alineacion": str(item.get("alineacion", "left")),
        }
        for item in textos
        if isinstance(item, dict) and item.get("id")
    }


def _bloques_ordenados(layout: dict) -> List[str]:
    bloques = list(layout.get("bloques") or [])
    textos_map = _mapa_textos_libres(layout)
    limpios = []
    for bloque in bloques:
        if bloque in limpios:
            continue
        if es_bloque_texto_libre(bloque):
            identificador = id_desde_bloque_texto_libre(bloque)
            if identificador and identificador in textos_map:
                limpios.append(bloque)
            continue
        limpios.append(bloque)
    if "tabla_datos" not in limpios:
        limpios.append("tabla_datos")
    return deduplicar_bloques_pdf_estandar(limpios)


def _bloques_render(layout: dict) -> List[Dict[str, Any]]:
    textos_map = _mapa_textos_libres(layout)
    items: List[Dict[str, Any]] = []
    for bloque in _bloques_ordenados(layout):
        if es_bloque_texto_libre(bloque):
            identificador = id_desde_bloque_texto_libre(bloque)
            if not identificador:
                continue
            texto = textos_map.get(identificador)
            if not texto:
                continue
            items.append({"tipo": "texto_libre", "texto": texto})
            continue
        items.append({"tipo": bloque})
    return items


def _valor_muestra(tipo: str, index: int) -> str:
    if tipo == "numero":
        return format(1250.75 * (index + 1), ",.2f")
    if tipo == "fecha":
        return f"2026-08-{10 + index:02d}"
    if tipo == "booleano":
        return "Sí" if index % 2 == 0 else "No"
    if tipo == "lista":
        return f"Opción demo {index + 1}"
    return f"Ejemplo {index + 1}"


def _resultado_muestra(estructura: EstructuraInforme) -> dict:
    columnas = []
    for item in sorted(estructura.campos or [], key=lambda c: c.get("orden", 0)):
        meta = campo_por_key(estructura.tabla_base, item.get("key"))
        if not meta:
            continue
        columnas.append(
            {
                "key": meta["key"],
                "label": meta["label"],
                "tipo": meta["tipo"],
                "numeric": meta.get("numeric", False),
            }
        )
    columnas = _columnas_con_alineacion(columnas)
    filas = []
    for index in range(_PREVIEW_FILAS):
        fila = {}
        for columna in columnas:
            fila[columna["key"]] = _valor_muestra(columna["tipo"], index)
        filas.append(fila)
    totales = {}
    for columna in columnas:
        if columna.get("numeric"):
            acumulado = sum(
                float(str(fila.get(columna["key"], "0")).replace(",", ""))
                for fila in filas
            )
            totales[columna["key"]] = format(acumulado, ",.2f")
    filtros = dict(estructura.filtros_default or {})
    # pylint: disable=protected-access
    totales_label_index = informe_query_service._indice_columna_etiqueta_totales(
        columnas
    )
    return {
        "columnas": columnas,
        "filas": filas,
        "totales": totales,
        "totales_label_index": totales_label_index,
        "count": len(filas),
        "filtros_aplicados": filtros,
        "filtros_items": _filtros_items_preview(estructura),
    }


def _render_contexto(
    estructura: EstructuraInforme,
    request,
    resultado: dict,
    layout: dict,
) -> dict:
    columnas = _ordenar_columnas(
        _columnas_con_alineacion(resultado["columnas"]), layout
    )
    opciones = layout.get("opciones") or {}
    logo_ctx = DocumentoImpresionService.get_logo_context(request)
    empresa = DocumentoImpresionService.get_datos_empresa(request)
    textos_map = _mapa_textos_libres(layout)
    return {
        "empresa": empresa,
        **logo_ctx,
        "titulo": estructura.nombre,
        "tabla_label": tabla_label(estructura.tabla_base),
        "columnas": columnas,
        "filas_ordenadas": _filas_ordenadas(resultado, columnas),
        "totales_ordenados": _totales_ordenados(resultado, columnas),
        "filtros_items": resultado.get("filtros_items")
        or _filtros_items(estructura.tabla_base, resultado["filtros_aplicados"]),
        "bloques": layout.get("bloques")
        or ["encabezado", "filtros_aplicados", "tabla_datos"],
        "bloques_ordenados": _bloques_ordenados(layout),
        "bloques_render": _bloques_render(layout),
        "textos_libres_map": textos_map,
        "estilos": layout.get("estilos") or {},
        "opciones": opciones,
        "posiciones": {
            **POSICIONES_PDF_DEFAULT,
            **(layout.get("posiciones") or {}),
            "encabezado": {
                **POSICIONES_PDF_DEFAULT["encabezado"],
                **((layout.get("posiciones") or {}).get("encabezado") or {}),
            },
        },
        "sin_datos": len(resultado["filas"]) == 0,
        "tiene_totales": bool(resultado.get("totales")),
        "total_registros": resultado.get("count", len(resultado["filas"])),
        "fecha_generacion": timezone.localtime(timezone.now()),
    }


def _render_html(contexto: dict) -> str:
    return render_to_string("pdf_templates/informe_personalizable.html", contexto)


def _write_pdf(html: str, request) -> bytes:
    base_url = request.build_absolute_uri("/") if request else "."
    return HTML(string=html, base_url=base_url).write_pdf()


def generar_pdf_bytes(
    estructura: EstructuraInforme,
    request,
    filtros_override=None,
    *,
    preview: bool = False,
    layout_override: Optional[dict] = None,
) -> tuple[bytes, str]:
    layout = _layout_efectivo(estructura, layout_override)
    if preview:
        resultado = _resultado_muestra(estructura)
    else:
        resultado = informe_query_service.ejecutar(
            estructura, filtros_override=filtros_override, para_export=True
        )
    contexto = _render_contexto(estructura, request, resultado, layout)
    pdf_bytes = _write_pdf(_render_html(contexto), request)
    return pdf_bytes, estructura.nombre


def generar_pdf_desde_payload_bytes(request, payload: dict) -> tuple[bytes, str]:
    """
    Preview PDF sin estructura persistida (wizard paso PDF).
    """
    estructura = EstructuraInforme(
        nombre=payload.get("nombre") or "Vista previa",
        tabla_base=payload["tabla_base"],
        campos=payload.get("campos") or [],
        filtros_habilitados=payload.get("filtros_habilitados") or [],
        filtros_default=payload.get("filtros_default") or {},
        layout_pdf=payload.get("layout_pdf") or layout_pdf_default(),
    )
    return generar_pdf_bytes(estructura, request, preview=True)
