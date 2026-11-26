"""Directrices estratégicas en payload de análisis de informes."""

from ewoa.ia.services.informe_ia_directrices import (
    DIRECTRICES_ACCIONES_ESTRATEGICAS,
    aplicar_directrices_a_datos,
    bloque_instrucciones_informe,
)


def test_bloque_contiene_instrucciones_y_prohibiciones():
    bloque = bloque_instrucciones_informe(
        informe_codigo="pos_cuadre_caja",
        informe_titulo="Cuadre de caja POS",
        modulo_activo="pos",
    )
    assert "=== INSTRUCCIONES PARA EL MODELO ===" in bloque
    assert "=== FIN INSTRUCCIONES ===" in bloque
    assert "Prohibido en acciones" in DIRECTRICES_ACCIONES_ESTRATEGICAS
    assert "consignar" in bloque.lower()
    assert "metas de ventas" in bloque.lower()


def test_aplicar_directrices_prefija_texto_resumen():
    datos, directrices = aplicar_directrices_a_datos(
        {"texto_resumen": "Ventas: 100", "filas": [[1]]},
        informe_codigo="resumen_ventas",
        informe_titulo="Resumen ventas",
        modulo_activo="pos",
    )
    assert datos["texto_resumen"].startswith("=== INSTRUCCIONES PARA EL MODELO ===")
    assert "=== DATOS DEL INFORME ===" in datos["texto_resumen"]
    assert "Ventas: 100" in datos["texto_resumen"]
    assert directrices.startswith("=== INSTRUCCIONES")


def test_aplicar_directrices_respeta_limite_8000():
    previo = "x" * 9000
    datos, _ = aplicar_directrices_a_datos(
        {"texto_resumen": previo},
        informe_codigo="c",
        informe_titulo="T",
        modulo_activo="reportes",
    )
    assert len(datos["texto_resumen"]) <= 8000
    assert "=== INSTRUCCIONES PARA EL MODELO ===" in datos["texto_resumen"]
