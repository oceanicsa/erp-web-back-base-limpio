"""Inferencia NIT/cédula y tipo DIAN para OceanicIA (misma heurística que TerceroFormulario)."""

from __future__ import annotations

import re

from ewoa.common.models.tercero import TipoDeIdentificacion

PREFIJOS_NIT = ("900", "901", "902", "903", "904")


def normalizar_identificacion(identificacion: str) -> str:
    return re.sub(r"\D", "", str(identificacion or "").strip())


def normalizar_codigo_dian(valor: object) -> str:
    """Normaliza codigo_dian a 2 cifras (p. ej. '3' → '03'; '31' → '31')."""
    if valor is None:
        return ""
    digits = re.sub(r"\D", "", str(valor).strip())
    if not digits:
        return ""
    if len(digits) == 1:
        return digits.zfill(2)
    return digits[:2]


def es_identificacion_tipo_nit(solo_digitos: str) -> bool:
    """
    NIT (DIAN 31): inicia con 8 o 9, o con prefijos 900–904.
    Cédula (DIAN 13): cualquier otro número.
    """
    if not solo_digitos:
        return False
    if solo_digitos.startswith("8") or solo_digitos.startswith("9"):
        return True
    return any(solo_digitos.startswith(prefijo) for prefijo in PREFIJOS_NIT)


def inferir_codigo_dian_identificacion(identificacion: str) -> str:
    solo_digitos = normalizar_identificacion(identificacion)
    if es_identificacion_tipo_nit(solo_digitos):
        return "31"
    return "13"


def inferir_naturaleza_juridica(codigo_dian: str) -> str:
    return "J" if normalizar_codigo_dian(codigo_dian) == "31" else "N"


def obtener_tipo_identificacion_por_codigo(
    codigo_dian: str,
) -> TipoDeIdentificacion | None:
    goal = normalizar_codigo_dian(codigo_dian)
    if not goal:
        return None

    for tipo in TipoDeIdentificacion.objects.filter(activo=True).order_by("id"):
        if normalizar_codigo_dian(tipo.codigo_dian) == goal:
            return tipo

    return (
        TipoDeIdentificacion.objects.filter(codigo_dian=codigo_dian, activo=True)
        .order_by("id")
        .first()
    )


def extraer_identificacion_de_texto(texto: str) -> str:
    """Primer número de identificación plausible (6+ dígitos) en el texto."""
    for match in re.finditer(r"\d{6,20}", texto or ""):
        return match.group()
    return ""


def extraer_identificacion_de_contexto(
    pregunta: str,
    historial: list[dict[str, str]] | None = None,
) -> str:
    ident = extraer_identificacion_de_texto(pregunta)
    if ident:
        return ident
    for mensaje in reversed(historial or []):
        contenido = str(mensaje.get("contenido") or mensaje.get("content") or "")
        ident = extraer_identificacion_de_texto(contenido)
        if ident:
            return ident
    return ""


def _titulo_nombre(nombre: str) -> str:
    partes = [p.capitalize() for p in nombre.strip().split() if p.strip()]
    return " ".join(partes)


def extraer_nombre_tercero_de_texto(texto: str) -> str:
    if not texto:
        return ""
    patrones = (
        r"(?:cre(?:ar|ame)\s+(?:el\s+)?tercero|alta\s+de|tercero)\s+([a-záéíóúñA-ZÁÉÍÓÚÑ\s]{2,80})",
    )
    for patron in patrones:
        match = re.search(patron, texto, flags=re.IGNORECASE)
        if not match:
            continue
        nombre = re.split(r"[,.;!?]", match.group(1).strip())[0].strip()
        if len(nombre) >= 2:
            return _titulo_nombre(nombre)
    return ""


def extraer_nombre_tercero_de_contexto(
    pregunta: str,
    historial: list[dict[str, str]] | None = None,
) -> str:
    for texto in [
        pregunta,
        *(str(m.get("contenido") or m.get("content") or "") for m in (historial or [])),
    ]:
        nombre = extraer_nombre_tercero_de_texto(texto)
        if nombre:
            return nombre
    return ""


def extraer_nombre_tercero_de_payload(payload: dict) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in ("descripcion", "nombre", "nombreCompleto", "nombre_completo"):
        valor = str(payload.get(key) or "").strip()
        if valor:
            return _titulo_nombre(valor)
    partes = [
        str(payload.get("primerNombre") or "").strip(),
        str(payload.get("apellido") or "").strip(),
    ]
    nombre = " ".join(p for p in partes if p)
    return _titulo_nombre(nombre) if nombre else ""


def mensaje_solicitar_identificacion_tercero(nombre: str = "") -> str:
    if nombre:
        return f"¿Cuál es la identificación de {nombre}?"
    return "¿Cuál es la identificación del tercero?"


def debe_simplificar_mensaje_creacion_tercero(mensaje: str) -> bool:
    lower = (mensaje or "").lower()
    if not any(k in lower for k in ("tercero", "identific", "alta de")):
        return False
    return any(
        k in lower
        for k in (
            "tipo de documento",
            "cédula",
            "cedula",
            " nit",
            "pasaporte",
            "persona natural",
            "persona jurídica",
            "persona juridica",
            "natural o jurídica",
            "natural o juridica",
            "cliente o proveedor",
            "es proveedor",
            "es cliente",
        )
    )


def normalizar_mensaje_texto_crear_tercero(
    mensaje: str,
    *,
    pregunta: str = "",
    historial: list[dict[str, str]] | None = None,
) -> str:
    if not debe_simplificar_mensaje_creacion_tercero(mensaje):
        return mensaje
    nombre = extraer_nombre_tercero_de_contexto(pregunta, historial)
    if not nombre:
        nombre = extraer_nombre_tercero_de_texto(mensaje)
    return mensaje_solicitar_identificacion_tercero(nombre)
