"""Extrae datos de un PDF de resolución DIAN.

Misma estrategia que ``resolucionPdfParser.js`` del RPA: texto plano,
dígitos partidos colapsados y regex sobre la fila de numeración.
"""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import date, timedelta
from typing import Any

_MODALIDADES = (
    r"FACTURA ELECTR[OÓ]NICA DE VENTA",
    r"FACTURA DE TALONARIO O DE PAPEL",
    r"DOCUMENTO SOPORTE EN ADQUISICIONES",
    r"DOCUMENTO SOPORTE",
    r"NOTA CR[EÉ]DITO ELECTR[OÓ]NICA",
    r"NOTA D[EÉ]BITO ELECTR[OÓ]NICA",
    r"NOTA CR[EÉ]DITO",
    r"NOTA D[EÉ]BITO",
    r"CONTINGENCIA",
)
_RE_MODALIDAD = re.compile(
    "(" + "|".join(item.replace(" ", r"\s+") for item in _MODALIDADES) + ")",
    re.IGNORECASE,
)
_RE_TIPO_SOL = re.compile(
    r"(HABILITACI[OÓ]N|AUTORIZACI[OÓ]N|INHABILITACI[OÓ]N)",
    re.IGNORECASE,
)
_RE_FORMULARIO = re.compile(
    r"4\.\s*N[uú]mero\s+de\s+formulario\s+(\d{10,20})",
    re.IGNORECASE,
)
_PREFIJO_BLACKLIST = {
    "COD",
    "CÓD",
    "DESDE",
    "HASTA",
    "VIGENCIA",
    "TIPO",
    "SOLICITUD",
    "MODALIDAD",
    "PREFIJO",
    "NUMERO",
    "NÚMERO",
    "EL",
    "DE",
    "LA",
    "LOS",
    "LAS",
    "NO",
    "CR",
    "DV",
    "NIT",
}
_RE_DIGITOS_PARTIDOS = re.compile(
    r"(?<!\S)([\d/:.-]) ([\d/:.-]) ([\d/:.-]) ([\d/:.-])"
    r"(?: ([\d/:.-]))+(?!\S)"
)
_TIPO_SOL_GRUPO = r"(HABILITACI[OÓ]N|AUTORIZACI[OÓ]N|INHABILITACI[OÓ]N)"


def _modalidad_grupo() -> str:
    partes = "|".join(item.replace(" ", r"\s+") for item in _MODALIDADES)
    return f"({partes})"


def _vacio() -> dict[str, Any]:
    return {
        "numero_formulario": None,
        "modalidad": None,
        "prefijo": None,
        "desde_numero": None,
        "hasta_numero": None,
        "tipo_solicitud": None,
        "vigencia": None,
        "fecha_expedicion": None,
        "fecha_hasta": None,
    }


def _a_entero(valor: str | None) -> int | None:
    if not valor:
        return None
    limpio = re.sub(r"[.,\s]", "", valor)
    if not limpio.isdigit():
        return None
    return int(limpio)


def colapsar_digitos_fragmentados(plano: str) -> str:
    """Une dígitos que el extractor de PDF separó con espacios."""
    return _RE_DIGITOS_PARTIDOS.sub(
        lambda match: match.group(0).replace(" ", ""),
        plano,
    )


def _prefijo_valido(prefijo: str) -> bool:
    return prefijo.upper() not in _PREFIJO_BLACKLIST


def _fila_completa(plano: str, grupo: str) -> dict[str, Any] | None:
    patron = re.compile(
        grupo
        + r"\s+(\d{1,3})"
        + r"\s+([A-Z][A-Z0-9]{1,9})"
        + r"\s+([\d.,]+)"
        + r"\s+([\d.,]+)"
        + r"\s+"
        + _TIPO_SOL_GRUPO
        + r"\s+(\d{1,3})"
        + r"\s+(\d{1,4})",
        re.IGNORECASE,
    )
    match = patron.search(plano)
    if not match or not _prefijo_valido(match.group(3)):
        return None
    return {
        "modalidad": re.sub(r"\s+", " ", match.group(1)).strip(),
        "prefijo": match.group(3).upper(),
        "desde": _a_entero(match.group(4)),
        "hasta": _a_entero(match.group(5)),
        "tipo_solicitud": match.group(6).strip(),
        "vigencia": match.group(8),
    }


def _fila_sin_vigencia(plano: str, grupo: str) -> dict[str, Any] | None:
    patron = re.compile(
        grupo
        + r"\s+(\d{1,3})"
        + r"\s+([A-Z][A-Z0-9]{1,9})"
        + r"\s+([\d.,]+)"
        + r"\s+([\d.,]+)"
        + r"\s+"
        + _TIPO_SOL_GRUPO
        + r"\s+(\d{1,3})",
        re.IGNORECASE,
    )
    match = patron.search(plano)
    if not match or not _prefijo_valido(match.group(3)):
        return None
    resto = plano[match.end() :]
    vigencia = re.match(r"^\s+(\d{1,4})(?:\s|$)", resto)
    return {
        "modalidad": re.sub(r"\s+", " ", match.group(1)).strip(),
        "prefijo": match.group(3).upper(),
        "desde": _a_entero(match.group(4)),
        "hasta": _a_entero(match.group(5)),
        "tipo_solicitud": match.group(6).strip(),
        "vigencia": vigencia.group(1) if vigencia else None,
    }


def _fila_parcial(plano: str, grupo: str) -> dict[str, Any] | None:
    patron = re.compile(
        grupo
        + r"\s+(\d{1,3})"
        + r"\s+([A-Z][A-Z0-9]{1,9})"
        + r"\s+([\d.,]+)"
        + r"\s+([\d.,]+)",
        re.IGNORECASE,
    )
    match = patron.search(plano)
    if not match or not _prefijo_valido(match.group(3)):
        return None
    despues = plano[match.end() : match.end() + 100]
    tipo = re.search(
        r"\s*(HABILITACI[OÓ]N|AUTORIZACI[OÓ]N|INHABILITACI[OÓ]N)"
        r"\s+(\d{1,3})(?:\s+(\d{1,4}))?",
        despues,
        re.IGNORECASE,
    )
    return {
        "modalidad": re.sub(r"\s+", " ", match.group(1)).strip(),
        "prefijo": match.group(3).upper(),
        "desde": _a_entero(match.group(4)),
        "hasta": _a_entero(match.group(5)),
        "tipo_solicitud": tipo.group(1).strip() if tipo else None,
        "vigencia": tipo.group(3) if tipo and tipo.group(3) else None,
    }


def _extraer_fila_datos(plano: str) -> dict[str, Any] | None:
    grupo = _modalidad_grupo()
    return (
        _fila_completa(plano, grupo)
        or _fila_sin_vigencia(plano, grupo)
        or _fila_parcial(plano, grupo)
    )


def _aplicar_fila(resultado: dict[str, Any], fila: dict[str, Any]) -> None:
    resultado["modalidad"] = fila["modalidad"]
    resultado["prefijo"] = fila["prefijo"]
    resultado["desde_numero"] = fila["desde"]
    resultado["hasta_numero"] = fila["hasta"]
    resultado["tipo_solicitud"] = fila["tipo_solicitud"]
    resultado["vigencia"] = fila["vigencia"]


def _patron_texto(texto: str) -> str:
    return re.escape(texto).replace(" ", r"\s+")


def _buscar_prefijo(plano: str, modalidad: str, codigo: str | None) -> str | None:
    if codigo and modalidad:
        patron = re.compile(
            _patron_texto(modalidad)
            + r"\s+\d{1,3}\s+([A-Z][A-Z0-9]{1,9})(?:\s|$)",
            re.IGNORECASE,
        )
        match = patron.search(plano)
        if match and _prefijo_valido(match.group(1)):
            return match.group(1).upper()
    match = re.search(
        r"31\.\s*Prefijo[\s\S]{0,60}?(?:^|\s)([A-Z][A-Z0-9]{1,9})(?:\s|$)",
        plano,
        re.IGNORECASE | re.MULTILINE,
    )
    if match and _prefijo_valido(match.group(1)):
        return match.group(1).upper()
    return None


def _buscar_rango(
    plano: str, prefijo: str | None
) -> tuple[int | None, int | None]:
    if prefijo:
        match = re.search(
            re.escape(prefijo) + r"\s+(\d[\d.,]*)\s+(\d[\d.,]*)",
            plano,
            re.IGNORECASE,
        )
        if match:
            return _a_entero(match.group(1)), _a_entero(match.group(2))
    desde = re.search(
        r"(?:32\.\s*)?Desde\s+(?:el\s+)?n[uú]mero[\s\S]{0,40}?(\d[\d.,]+)",
        plano,
        re.IGNORECASE,
    )
    hasta = re.search(
        r"(?:33\.\s*)?Hasta\s+(?:el\s+)?n[uú]mero[\s\S]{0,40}?(\d[\d.,]+)",
        plano,
        re.IGNORECASE,
    )
    return (
        _a_entero(desde.group(1) if desde else None),
        _a_entero(hasta.group(1) if hasta else None),
    )


def _extraer_vigencia(
    plano: str,
    resultado: dict[str, Any],
    codigo_tipo: str | None,
) -> str | None:
    tipo = resultado.get("tipo_solicitud")
    if codigo_tipo and tipo:
        match = re.search(
            re.escape(str(tipo))
            + r"\s+"
            + re.escape(codigo_tipo)
            + r"\s+(\d{1,4})",
            plano,
            re.IGNORECASE,
        )
        if match:
            return match.group(1)
    modalidad = resultado.get("modalidad")
    prefijo = resultado.get("prefijo")
    if modalidad and prefijo:
        match = re.search(
            _patron_texto(str(modalidad))
            + r"\s+\d{1,3}\s+"
            + re.escape(str(prefijo))
            + r"\s+[\d.,]+\s+[\d.,]+\s+\S+\s+\d{1,3}\s+(\d{1,4})",
            plano,
            re.IGNORECASE,
        )
        if match:
            return match.group(1)
    match = re.search(
        r"(?:38\.\s*)?Vigencia[^0-9]{0,20}?(\d{2,4})",
        plano,
        re.IGNORECASE,
    )
    if match and match.group(1) not in {"38", "34"}:
        return match.group(1)
    return None


def _campos_llenos(resultado: dict[str, Any]) -> bool:
    return all(
        resultado.get(clave) is not None
        for clave in (
            "modalidad",
            "prefijo",
            "desde_numero",
            "hasta_numero",
            "tipo_solicitud",
            "vigencia",
        )
    )


def _extraer_campos_individuales(plano: str, resultado: dict[str, Any]) -> None:
    modalidad_match = _RE_MODALIDAD.search(plano)
    codigo_modalidad = None
    if modalidad_match:
        resultado["modalidad"] = re.sub(
            r"\s+", " ", modalidad_match.group(1)
        ).strip()
        codigo = re.search(
            _patron_texto(resultado["modalidad"]) + r"\s+(\d{1,3})(?:\s|$)",
            plano,
            re.IGNORECASE,
        )
        if codigo:
            codigo_modalidad = codigo.group(1)
    prefijo = _buscar_prefijo(plano, resultado.get("modalidad"), codigo_modalidad)
    if prefijo:
        resultado["prefijo"] = prefijo
    desde, hasta = _buscar_rango(plano, resultado.get("prefijo"))
    if resultado["desde_numero"] is None:
        resultado["desde_numero"] = desde
    if resultado["hasta_numero"] is None:
        resultado["hasta_numero"] = hasta
    tipo = _RE_TIPO_SOL.search(plano)
    codigo_tipo = None
    if tipo:
        resultado["tipo_solicitud"] = tipo.group(1).strip()
        codigo = re.search(
            re.escape(resultado["tipo_solicitud"]) + r"\s+(\d{1,3})(?:\s|$)",
            plano,
            re.IGNORECASE,
        )
        if codigo:
            codigo_tipo = codigo.group(1)
    if _campos_llenos(resultado):
        return
    resultado["vigencia"] = _extraer_vigencia(plano, resultado, codigo_tipo)


def _extraer_fecha_expedicion(plano: str) -> str | None:
    patrones = (
        r"997\.\s*Fecha\s+formalizaci[oó]n\s+(\d{4}[-/]\d{2}[-/]\d{2})",
        r"Fecha\s+(?:de\s+)?formalizaci[oó]n\s+(\d{4}[-/]\d{2}[-/]\d{2})",
        r"Fecha\s+(?:de\s+)?expedici[oó]n\s+(\d{4}[-/]\d{2}[-/]\d{2})",
        r"997\.[^0-9]{0,80}?(\d{4}[-/]\d{2}[-/]\d{2})",
        r"(?:formalizaci[oó]n|expedici[oó]n)[^0-9]{0,40}?"
        r"(\d{4}[-/]\d{2}[-/]\d{2})",
    )
    for patron in patrones:
        match = re.search(patron, plano, re.IGNORECASE)
        if match:
            return match.group(1).replace("/", "-")
    con_hora = re.search(r"(\d{4}-\d{2}-\d{2})\s*/\s*\d{2}:\d{2}:\d{2}", plano)
    if con_hora:
        return con_hora.group(1)
    suelta = re.search(
        r"(?:^|[^0-9])(\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01]))"
        r"(?:[^0-9]|$)",
        plano,
    )
    if suelta:
        anio = int(suelta.group(1)[:4])
        if 2015 <= anio <= 2040:
            return suelta.group(1)
    return None


def _sumar_meses(origen: date, meses: int) -> date:
    indice = origen.month - 1 + meses
    anio = origen.year + indice // 12
    mes = indice % 12 + 1
    ultimo = monthrange(anio, mes)[1]
    if origen.day <= ultimo:
        return date(anio, mes, origen.day)
    return date(anio, mes, ultimo) + timedelta(days=origen.day - ultimo)


def _calcular_fecha_hasta(
    fecha_expedicion: str | None, vigencia: str | None
) -> str | None:
    if not fecha_expedicion or not vigencia:
        return None
    digitos = re.sub(r"[^\d]", "", str(vigencia))
    if not digitos:
        return None
    meses = int(digitos)
    if meses <= 0:
        return None
    partes = fecha_expedicion.split("-")
    if len(partes) != 3:
        return None
    try:
        origen = date(int(partes[0]), int(partes[1]), int(partes[2]))
    except ValueError:
        return None
    return _sumar_meses(origen, meses).isoformat()


def _numero_formulario(plano: str, lineas: list[str]) -> str | None:
    match = _RE_FORMULARIO.search(plano)
    if match:
        return match.group(1)
    for linea in lineas:
        if re.fullmatch(r"\d{10,20}", linea):
            return linea
    return None


def extraer_datos_desde_texto(texto: str) -> dict[str, Any]:
    """Aplica las regex del RPA sobre el texto ya extraído del PDF."""
    if not texto or not texto.strip():
        return _vacio()
    lineas = [linea.strip() for linea in texto.splitlines() if linea.strip()]
    plano = colapsar_digitos_fragmentados(
        re.sub(r"\s+", " ", texto.replace("\n", " ")).strip()
    )
    resultado = _vacio()
    resultado["numero_formulario"] = _numero_formulario(plano, lineas)
    fila = _extraer_fila_datos(plano)
    if fila:
        _aplicar_fila(resultado, fila)
    else:
        _extraer_campos_individuales(plano, resultado)
    resultado["fecha_expedicion"] = _extraer_fecha_expedicion(plano)
    resultado["fecha_hasta"] = _calcular_fecha_hasta(
        resultado["fecha_expedicion"], resultado["vigencia"]
    )
    return resultado


def _texto_pdf(contenido: bytes) -> str:
    import pymupdf

    documento = pymupdf.open(stream=contenido, filetype="pdf")
    try:
        return "\n".join(pagina.get_text() for pagina in documento)
    finally:
        documento.close()


def extraer_datos_resolucion(contenido: bytes) -> dict[str, Any]:
    """Lee un PDF y devuelve los campos de la resolución DIAN."""
    if not contenido.startswith(b"%PDF"):
        raise ValueError("No es un PDF válido.")
    try:
        texto = _texto_pdf(contenido)
    except Exception as exc:
        raise ValueError("No se pudo leer el PDF de la resolución.") from exc
    return extraer_datos_desde_texto(texto)
