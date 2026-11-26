import pytest

from ewoa.ia.errors.errores_ia import IaSqlNoSeguraError
from ewoa.ia.services.sql_safety_service import IaSqlSafetyService


def test_validate_acepta_tablas_reporte():
    sql = (
        "SELECT id, descripcion FROM inp_producto_grupo "
        "WHERE descripcion ILIKE '%ferreter%' LIMIT 5"
    )
    result = IaSqlSafetyService.validate(sql)
    assert "inp_producto_grupo" in result.lower()


def test_validate_acepta_inm_documento_item():
    sql = (
        "SELECT d.fecha, SUM(i.tot_gran_total) "
        "FROM inm_documento_item i "
        "JOIN inm_documento d ON d.id = i.documento_id "
        "WHERE d.anulado = false "
        "GROUP BY d.fecha LIMIT 10"
    )
    assert IaSqlSafetyService.validate(sql)


def test_validate_rechaza_tabla_antigua_inp_grupo():
    sql = "SELECT id FROM inp_grupo WHERE descripcion = 'X'"
    with pytest.raises(IaSqlNoSeguraError) as exc:
        IaSqlSafetyService.validate(sql)
    assert "inp_grupo" in str(exc.value.detail)


def test_validate_rechaza_tabla_antigua_inp_documento():
    sql = "SELECT id FROM inp_documento LIMIT 1"
    with pytest.raises(IaSqlNoSeguraError):
        IaSqlSafetyService.validate(sql)


def test_validate_anade_limit_si_falta():
    sql = "SELECT id FROM ttp_vendedor"
    result = IaSqlSafetyService.validate(sql)
    assert "LIMIT" in result.upper()


def test_validate_rechaza_tabla_periodo_obsoleta():
    sql = "SELECT id FROM periodo LIMIT 1"
    with pytest.raises(IaSqlNoSeguraError):
        IaSqlSafetyService.validate(sql)


def test_validate_acepta_ttp_periodo():
    sql = "SELECT id, anio, mes FROM ttp_periodo WHERE anio = 2026 LIMIT 12"
    assert IaSqlSafetyService.validate(sql)


def test_validate_acepta_with_cte_simple():
    sql = """
        WITH ventas_mes AS (
            SELECT d.fecha, SUM(i.tot_gran_total) AS total
            FROM inm_documento_item i
            JOIN inm_documento d ON d.id = i.documento_id
            WHERE d.anulado = false
            GROUP BY d.fecha
        )
        SELECT fecha, total FROM ventas_mes ORDER BY total DESC LIMIT 10
    """
    result = IaSqlSafetyService.validate(sql)
    assert "LIMIT" in result.upper()


def test_validate_acepta_with_recursive_y_varias_ctes():
    sql = """
        WITH RECURSIVE
        base AS (
            SELECT id, descripcion FROM inp_producto_grupo LIMIT 5
        ),
        resumen AS (
            SELECT b.descripcion, COUNT(p.id) AS cantidad
            FROM base b
            LEFT JOIN inp_producto p ON p.grupo_id = b.id
            GROUP BY b.descripcion
        )
        SELECT * FROM resumen LIMIT 20
    """
    assert IaSqlSafetyService.validate(sql)


def test_validate_rechaza_cte_con_tabla_no_permitida():
    sql = """
        WITH x AS (SELECT id FROM inp_grupo)
        SELECT * FROM x LIMIT 5
    """
    with pytest.raises(IaSqlNoSeguraError) as exc:
        IaSqlSafetyService.validate(sql)
    assert "inp_grupo" in str(exc.value.detail)


def test_validate_rechaza_limit_antes_de_union():
    sql = (
        "SELECT id FROM ttp_dian_tipo_identificacion WHERE activo = true LIMIT 20 "
        "UNION ALL SELECT id FROM ttp_ciudad WHERE activo = true"
    )
    with pytest.raises(IaSqlNoSeguraError) as exc:
        IaSqlSafetyService.validate(sql)
    assert "UNION" in str(exc.value.detail)


def test_validate_union_anade_limit_al_final():
    sql = (
        "SELECT id FROM ttp_dian_tipo_identificacion WHERE activo = true "
        "UNION ALL SELECT id FROM ttp_ciudad WHERE activo = true"
    )
    result = IaSqlSafetyService.validate(sql)
    assert result.upper().endswith("LIMIT 500")


def test_validate_acepta_extract_from_columna_en_cte():
    """EXTRACT(ISODOW FROM fecha) no debe interpretar 'fecha' como tabla."""
    sql = """
        WITH ventas_producto AS (
            SELECT d.fecha, SUM(i.tot_gran_total) AS total_ventas
            FROM inm_documento d
            JOIN inm_documento_item i ON i.documento_id = d.id
            JOIN inp_producto p ON p.id = i.producto_id
            WHERE d.anulado = false
            GROUP BY d.fecha
        )
        SELECT
            EXTRACT(ISODOW FROM fecha)::int AS dia_semana,
            SUM(total_ventas) AS ventas_totales
        FROM ventas_producto
        GROUP BY 1
        ORDER BY 1
        LIMIT 20
    """
    assert IaSqlSafetyService.validate(sql)
