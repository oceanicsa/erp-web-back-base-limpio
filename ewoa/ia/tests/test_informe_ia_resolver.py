"""Tests resolver datos IA desde filtros."""

from ewoa.ia.services.informe_ia_resolver.catalog import INFORME_IA_CODIGOS
from ewoa.ia.services.informe_ia_resolver.handlers import INFORME_IA_HANDLERS
from ewoa.ia.services.informe_ia_resolver.resolver import datos_requieren_resolucion


def test_datos_requieren_resolucion_placeholder():
    assert datos_requieren_resolucion(
        "resumen_ventas",
        {
            "texto_resumen": (
                "Informe con filtros. Analice según estos criterios y "
                "totales visibles en exportación."
            )
        },
    )


def test_datos_requieren_resolucion_con_filas_no():
    assert not datos_requieren_resolucion(
        "resumen_ventas",
        {"filas": [["A", 1]], "columnas": ["x", "y"]},
    )


def test_datos_vacios_si():
    assert datos_requieren_resolucion("resumen_ventas", {})


def test_catalogo_front_tiene_handler_en_back():
    faltan = set(INFORME_IA_CODIGOS) - set(INFORME_IA_HANDLERS)
    assert not faltan, f"Sin handler: {sorted(faltan)}"
