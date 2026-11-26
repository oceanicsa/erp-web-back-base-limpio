"""Parser del PDF de resolución DIAN (mismas reglas que el RPA)."""

import pymupdf
import pytest

from ewoa.core.services.resolucion_pdf_parser import (
    colapsar_digitos_fragmentados,
    extraer_datos_desde_texto,
    extraer_datos_resolucion,
)

_TEXTO_FILA = (
    "4. Número de formulario 18764020012345 "
    "FACTURA ELECTRÓNICA DE VENTA 1 SETP 1 5000000 AUTORIZACIÓN 1 18 "
    "997. Fecha formalización 2026-10-22/10:00:00"
)


def test_fila_completa_y_fecha_hasta():
    datos = extraer_datos_desde_texto(_TEXTO_FILA)
    assert datos["numero_formulario"] == "18764020012345"
    assert datos["prefijo"] == "SETP"
    assert datos["desde_numero"] == 1
    assert datos["hasta_numero"] == 5000000
    assert datos["vigencia"] == "18"
    assert datos["fecha_expedicion"] == "2026-10-22"
    assert datos["fecha_hasta"] == "2028-04-22"
    assert datos["tipo_solicitud"].upper().startswith("AUTORIZA")


def test_colapsa_digitos_fragmentados():
    plano = "fecha 2 0 2 6 - 1 0 - 2 2 fin"
    assert "2026-10-22" in colapsar_digitos_fragmentados(plano)


def test_fecha_en_texto_con_digitos_partidos():
    texto = (
        "4. Número de formulario 18764020012345\n"
        "FACTURA ELECTRONICA DE VENTA 1 SETP 1 5000000 AUTORIZACION 1 18\n"
        "997. Fecha formalización 2 0 2 6 - 1 0 - 2 2 / 10:00:00"
    )
    datos = extraer_datos_desde_texto(texto)
    assert datos["fecha_expedicion"] == "2026-10-22"
    assert datos["prefijo"] == "SETP"


def test_pdf_invalido():
    with pytest.raises(ValueError, match="No es un PDF válido"):
        extraer_datos_resolucion(b"no-es-pdf")


_TEXTO_DOC_SOPORTE = (
    "4. Número de formulario 18764116507613 "
    "DOCUMENTO SOPORTE 6 DS 1 500 AUTORIZACIÓN 1 24 "
    "997. Fecha formalización 2026-10-01/10:00:00"
)


def test_fila_documento_soporte():
    datos = extraer_datos_desde_texto(_TEXTO_DOC_SOPORTE)
    assert datos["numero_formulario"] == "18764116507613"
    assert datos["modalidad"] == "DOCUMENTO SOPORTE"
    assert datos["prefijo"] == "DS"
    assert datos["desde_numero"] == 1
    assert datos["hasta_numero"] == 500
    assert datos["vigencia"] == "24"
    assert datos["fecha_expedicion"] == "2026-10-01"
    assert datos["fecha_hasta"] == "2028-10-01"


def test_pdf_minimo_generado():
    documento = pymupdf.open()
    pagina = documento.new_page()
    pagina.insert_text(
        (72, 72),
        "4. Número de formulario 18764020012345\n"
        "FACTURA ELECTRONICA DE VENTA 1 SETP 1 5000000 AUTORIZACION 1 18\n"
        "997. Fecha formalización 2026-10-22/10:00:00\n",
    )
    contenido = documento.tobytes()
    documento.close()
    datos = extraer_datos_resolucion(contenido)
    assert datos["numero_formulario"] == "18764020012345"
    assert datos["prefijo"] == "SETP"
    assert datos["desde_numero"] == 1
    assert datos["hasta_numero"] == 5000000
    assert datos["fecha_expedicion"] == "2026-10-22"
    assert datos["fecha_hasta"] == "2028-04-22"
