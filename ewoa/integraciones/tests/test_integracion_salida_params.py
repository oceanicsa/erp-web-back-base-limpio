"""Query params de salida (page / pageSize)."""

from ewoa.integraciones.services.integracion_salida_service import IntegracionSalidaService


def test_parse_entero_acepta_valor_tipo_lista_como_querydict():
    assert (
        IntegracionSalidaService._parse_entero_positivo(
            ["2"],
            campo="page",
            default=1,
        )
        == 2
    )
