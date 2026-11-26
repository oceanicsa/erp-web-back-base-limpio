from __future__ import annotations

import re

from rest_framework import serializers

from ewoa.informes_personalizables.catalogo import (
    BLOQUES_PDF_PERMITIDOS,
    ELEMENTOS_ENCABEZADO_PERMITIDOS,
    ESTILOS_PDF_DEFAULT,
    FUENTES_PDF_PERMITIDAS,
    OPCIONES_PDF_DEFAULT,
    POSICIONES_ENCABEZADO_DEFAULT,
    POSICIONES_PDF_DEFAULT,
    TAMANOS_FUENTE_PDF,
    deduplicar_bloques_pdf_estandar,
    es_bloque_texto_libre,
    filtros_habilitados_efectivos,
    id_desde_bloque_texto_libre,
    keys_campos_validos,
    keys_filtros_validos,
    layout_pdf_default,
    tabla_label,
    validar_filtros_habilitados,
)
from ewoa.informes_personalizables.errors import (
    InformePersonalizableDatosInvalidosError,
)
from ewoa.informes_personalizables.models import EstructuraInforme, TablaBaseChoices

HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _validar_campos(tabla_base: str, campos) -> list:
    if not isinstance(campos, list) or not campos:
        raise InformePersonalizableDatosInvalidosError(
            "Debe seleccionar al menos un campo.",
            campo="campos",
        )
    validos = keys_campos_validos(tabla_base)
    vistos = set()
    normalizados = []
    for index, item in enumerate(campos):
        if isinstance(item, str):
            key = item
            orden = index
        elif isinstance(item, dict):
            key = item.get("key")
            orden = item.get("orden", index)
        else:
            raise InformePersonalizableDatosInvalidosError(
                "Cada campo debe ser una clave o un objeto {key, orden}.",
                campo="campos",
            )
        if key not in validos:
            raise InformePersonalizableDatosInvalidosError(
                f"El campo '{key}' no pertenece a la tabla {tabla_base}.",
                campo="campos",
            )
        if key in vistos:
            continue
        vistos.add(key)
        try:
            orden_normalizado = int(orden)
        except (TypeError, ValueError) as exc:
            raise InformePersonalizableDatosInvalidosError(
                f"El orden del campo '{key}' debe ser un número entero.",
                campo="campos",
            ) from exc
        normalizados.append({"key": key, "orden": orden_normalizado})
    normalizados.sort(key=lambda c: c["orden"])
    for index, item in enumerate(normalizados):
        item["orden"] = index
    return normalizados


def _validar_filtros(tabla_base: str, filtros) -> dict:
    if filtros is None:
        return {}
    if not isinstance(filtros, dict):
        raise InformePersonalizableDatosInvalidosError(
            "Los filtros deben ser un objeto.",
            campo="filtros_default",
        )
    permitidos = keys_filtros_validos(tabla_base)
    return {key: valor for key, valor in filtros.items() if key in permitidos}


def _validar_color_hex(valor: str, campo: str) -> str:
    if not isinstance(valor, str) or not HEX_COLOR.match(valor.strip()):
        raise InformePersonalizableDatosInvalidosError(
            f"El color '{campo}' debe ser hexadecimal (#RRGGBB).",
            campo="layout_pdf",
        )
    return valor.strip().lower()


def _validar_coordenada(valor, fallback: float) -> float:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return fallback
    return round(max(0.0, min(95.0, numero)), 1)


def _validar_posiciones(posiciones) -> dict:
    base = dict(POSICIONES_PDF_DEFAULT)
    if posiciones is None:
        return base
    if not isinstance(posiciones, dict):
        raise InformePersonalizableDatosInvalidosError(
            "Las posiciones PDF deben ser un objeto.",
            campo="layout_pdf",
        )
    encabezado = dict(POSICIONES_ENCABEZADO_DEFAULT)
    raw_enc = posiciones.get("encabezado")
    if isinstance(raw_enc, dict):
        for clave in ELEMENTOS_ENCABEZADO_PERMITIDOS:
            item = raw_enc.get(clave)
            if not isinstance(item, dict):
                continue
            encabezado[clave] = {
                "x": _validar_coordenada(item.get("x"), encabezado[clave]["x"]),
                "y": _validar_coordenada(item.get("y"), encabezado[clave]["y"]),
            }
    base["encabezado"] = encabezado
    return base


def _validar_textos_libres(textos) -> list:
    if textos is None:
        return []
    if not isinstance(textos, list):
        raise InformePersonalizableDatosInvalidosError(
            "Los textos libres PDF deben ser una lista.",
            campo="layout_pdf",
        )
    vistos = set()
    limpios = []
    for item in textos:
        if not isinstance(item, dict):
            continue
        identificador = str(item.get("id", "")).strip()
        if not identificador or identificador in vistos:
            continue
        vistos.add(identificador)
        alineacion = str(item.get("alineacion", "left")).strip().lower()
        if alineacion not in {"left", "center", "right"}:
            alineacion = "left"
        contenido = str(item.get("contenido", ""))[:2000]
        limpios.append(
            {"id": identificador, "contenido": contenido, "alineacion": alineacion}
        )
    return limpios


def _validar_orden_columnas(orden, campos_validos: frozenset | None = None) -> list:
    if orden is None:
        return []
    if not isinstance(orden, list):
        raise InformePersonalizableDatosInvalidosError(
            "El orden de columnas PDF debe ser una lista.",
            campo="layout_pdf",
        )
    limpios = []
    for key in orden:
        if not isinstance(key, str) or not key.strip():
            continue
        if campos_validos is not None and key not in campos_validos:
            continue
        if key not in limpios:
            limpios.append(key)
    return limpios


def _validar_layout(layout, campos_validos: frozenset | None = None) -> dict:
    base = layout_pdf_default()
    if layout is None:
        return base
    if not isinstance(layout, dict):
        raise InformePersonalizableDatosInvalidosError(
            "El layout PDF debe ser un objeto.",
            campo="layout_pdf",
        )
    bloques = layout.get("bloques", base["bloques"])
    if not isinstance(bloques, list) or not bloques:
        raise InformePersonalizableDatosInvalidosError(
            "Debe incluir al menos un bloque PDF.",
            campo="layout_pdf",
        )
    permitidos = set(BLOQUES_PDF_PERMITIDOS)
    textos_libres = _validar_textos_libres(
        layout.get("textos_libres") or layout.get("textosLibres")
    )
    textos_ids = {item["id"] for item in textos_libres}
    limpios = []
    for bloque in bloques:
        if bloque in permitidos:
            if bloque not in limpios:
                limpios.append(bloque)
            continue
        if es_bloque_texto_libre(bloque):
            identificador = id_desde_bloque_texto_libre(bloque)
            if identificador and identificador in textos_ids and bloque not in limpios:
                limpios.append(bloque)
            continue
        raise InformePersonalizableDatosInvalidosError(
            f"El bloque PDF '{bloque}' no está permitido.",
            campo="layout_pdf",
        )
    if "tabla_datos" not in limpios:
        raise InformePersonalizableDatosInvalidosError(
            "El layout PDF debe incluir el bloque tabla_datos.",
            campo="layout_pdf",
        )
    limpios = deduplicar_bloques_pdf_estandar(limpios)
    estilos = dict(ESTILOS_PDF_DEFAULT)
    if isinstance(layout.get("estilos"), dict):
        for clave, valor in layout["estilos"].items():
            if clave in estilos and clave != "fontFamily" and isinstance(valor, str):
                estilos[clave] = _validar_color_hex(valor, clave)
            if clave == "fontFamily" and isinstance(valor, str):
                fuente = valor.strip()
                if fuente not in FUENTES_PDF_PERMITIDAS:
                    raise InformePersonalizableDatosInvalidosError(
                        "La fuente PDF seleccionada no está permitida.",
                        campo="layout_pdf",
                    )
                estilos["fontFamily"] = fuente
    opciones = dict(OPCIONES_PDF_DEFAULT)
    if isinstance(layout.get("opciones"), dict):
        for clave, valor in layout["opciones"].items():
            if clave in {
                "filasAlternadas",
                "densidadCompacta",
                "mostrarNumeracionPaginas",
                "bordesTablaCompletos",
            } and isinstance(valor, bool):
                opciones[clave] = valor
            if (
                clave == "tamanoFuente"
                and isinstance(valor, str)
                and valor in TAMANOS_FUENTE_PDF
            ):
                opciones["tamanoFuente"] = valor
    posiciones = _validar_posiciones(layout.get("posiciones"))
    orden_columnas = _validar_orden_columnas(
        layout.get("orden_columnas") or layout.get("ordenColumnas"),
        campos_validos,
    )
    return {
        "bloques": limpios,
        "estilos": estilos,
        "opciones": opciones,
        "posiciones": posiciones,
        "textos_libres": textos_libres,
        "orden_columnas": orden_columnas,
    }


def _validar_filtros_habilitados(tabla_base: str, filtros) -> list:
    try:
        return validar_filtros_habilitados(tabla_base, filtros)
    except TypeError as exc:
        raise InformePersonalizableDatosInvalidosError(
            str(exc),
            campo="filtros_habilitados",
        ) from exc


class _EstructuraInformeBaseSerializer(serializers.Serializer):
    tabla_base = serializers.ChoiceField(choices=TablaBaseChoices.choices)
    campos = serializers.JSONField()
    filtros_habilitados = serializers.JSONField(required=False, default=list)
    filtros_default = serializers.JSONField(required=False, default=dict)
    layout_pdf = serializers.JSONField(required=False)

    def validate(self, attrs):
        tabla_base = attrs["tabla_base"]
        attrs["campos"] = _validar_campos(tabla_base, attrs.get("campos"))
        attrs["filtros_habilitados"] = _validar_filtros_habilitados(
            tabla_base, attrs.get("filtros_habilitados")
        )
        attrs["filtros_default"] = _validar_filtros(
            tabla_base, attrs.get("filtros_default")
        )
        attrs["layout_pdf"] = _validar_layout(
            attrs.get("layout_pdf"), keys_campos_validos(tabla_base)
        )
        return attrs


class EstructuraInformeWriteSerializer(_EstructuraInformeBaseSerializer):
    nombre = serializers.CharField(max_length=150)


class EstructuraInformePreviewPdfSerializer(_EstructuraInformeBaseSerializer):
    nombre = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if not attrs.get("nombre", "").strip():
            attrs["nombre"] = "Vista previa"
        return attrs


class EstructuraInformeUpdateSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=150, required=False)
    campos = serializers.JSONField(required=False)
    filtros_habilitados = serializers.JSONField(required=False)
    filtros_default = serializers.JSONField(required=False)
    layout_pdf = serializers.JSONField(required=False)

    def validate(self, attrs):
        instancia: EstructuraInforme = self.context["estructura"]
        tabla_base = instancia.tabla_base
        if "campos" in attrs:
            attrs["campos"] = _validar_campos(tabla_base, attrs["campos"])
        if "filtros_habilitados" in attrs:
            attrs["filtros_habilitados"] = _validar_filtros_habilitados(
                tabla_base, attrs["filtros_habilitados"]
            )
        if "filtros_default" in attrs:
            attrs["filtros_default"] = _validar_filtros(
                tabla_base, attrs["filtros_default"]
            )
        if "layout_pdf" in attrs:
            campos_validos = keys_campos_validos(tabla_base)
            if "campos" in attrs:
                campos_validos = frozenset(item["key"] for item in attrs["campos"])
            attrs["layout_pdf"] = _validar_layout(attrs["layout_pdf"], campos_validos)
        return attrs


class EstructuraInformeOutputSerializer(serializers.ModelSerializer):
    tabla_base_label = serializers.SerializerMethodField()
    campos_count = serializers.SerializerMethodField()
    filtros_count = serializers.SerializerMethodField()

    class Meta:
        model = EstructuraInforme
        fields = (
            "id",
            "nombre",
            "tabla_base",
            "tabla_base_label",
            "campos",
            "filtros_habilitados",
            "filtros_default",
            "layout_pdf",
            "campos_count",
            "filtros_count",
            "created_at",
            "updated_at",
            "ultima_ejecucion_at",
        )

    def get_tabla_base_label(self, obj: EstructuraInforme) -> str:
        return tabla_label(obj.tabla_base)

    def get_campos_count(self, obj: EstructuraInforme) -> int:
        return len(obj.campos or [])

    def get_filtros_count(self, obj: EstructuraInforme) -> int:
        return len(filtros_habilitados_efectivos(obj))
