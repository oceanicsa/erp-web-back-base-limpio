# pylint: disable=redefined-outer-name

from ewoa.ia.services.informe_ia_resolver.contexto_datos import contexto_a_datos_ia


def test_cuadre_expone_formas_pago_en_filas():
    ctx = {
        "fecha": "2026-10-26",
        "bodega_descripcion": "Sucursal Norte",
        "jornada_fiscal_txt": "26/10/2026",
        "formas_cuadre": [
            {
                "forma_pago_descripcion": "Efectivo",
                "cantidad_movimientos": 39,
                "total_movimiento": 1020000.0,
            }
        ],
        "totales_cuadre": {"total_cierre_neto": 1200300.0},
    }
    pack = contexto_a_datos_ia(ctx)
    assert pack["total_filas"] == 1
    assert "Efectivo" in str(pack["filas"][0])
    assert pack["totales"]["total_cierre_neto"] == 1200300.0
