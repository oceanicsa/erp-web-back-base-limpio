"""
Import/export calendario tributario (tenant).
"""

import pytest

from ewoa.calendario_tributario.models import CtuCalendarioAnio
from ewoa.calendario_tributario.services.calendario_json_io import (
    export_calendario_json,
    importar_calendario_json,
    obtener_calendario_publicado,
)


def _payload_completo(anio: int) -> dict:
    return {
        "schema_version": 1,
        "anio": anio,
        "pais": "CO",
        "fuente": "test",
        "actualizado_en": "2026-01-15T12:00:00Z",
        "renta": {
            "grandes_contribuyentes": {
                "criterio_tipo": "ultimo_digito",
                "cuotas": [],
            },
            "personas_juridicas": {
                "criterio_tipo": "ultimo_digito",
                "cuotas": [],
            },
            "personas_naturales": {
                "criterio_tipo": "rango_ultimos_dos_digitos",
                "vencimientos": [
                    {"desde": 1, "hasta": "09", "fecha": f"{anio}-03-15"},
                ],
            },
        },
        "iva": {
            "bimestral": {"criterio_tipo": "ultimo_digito", "periodos": []},
            "cuatrimestral": {"criterio_tipo": "ultimo_digito", "periodos": []},
        },
        "retefuente": {
            "declaracion": {
                "criterio_tipo": "ultimo_digito",
                "periodos": [],
            },
            "bases_y_tarifas": [],
        },
        "exogena": {
            "anio_gravable": anio - 1,
            "grandes_contribuyentes": {
                "criterio_tipo": "ultimo_digito",
                "vencimientos": [],
            },
            "personas_juridicas_y_naturales": {
                "criterio_tipo": "rango_ultimos_dos_digitos",
                "vencimientos": [],
            },
        },
        "nomina_electronica": {"regla": "test", "plazos": []},
        "cifras": [
            {
                "anio": anio,
                "indicadores": {"uvt": "52374.0000"},
                "recargos_laborales": [],
            }
        ],
    }


@pytest.mark.django_db
def test_import_marca_publicado_y_actualizado_en():
    cal = CtuCalendarioAnio.objects.create(anio=2099, publicado=False)
    importar_calendario_json(cal, _payload_completo(2099))
    cal.refresh_from_db()
    assert cal.publicado is True
    assert cal.actualizado_en.year == 2026


@pytest.mark.django_db
def test_import_parcial_con_reemplazar_falla():
    cal = CtuCalendarioAnio.objects.create(anio=2098, publicado=True)
    with pytest.raises(ValueError, match="obligatoria"):
        importar_calendario_json(
            cal,
            {"anio": 2098, "schema_version": 1, "renta": {}},
            reemplazar=True,
        )


@pytest.mark.django_db
def test_import_rechaza_secciones_top_level_vacias():
    cal = CtuCalendarioAnio.objects.create(anio=2093, publicado=True)
    payload = _payload_completo(2093)
    payload["iva"] = {}
    with pytest.raises(ValueError, match="no puede estar vacía"):
        importar_calendario_json(cal, payload, reemplazar=True)


@pytest.mark.django_db
def test_import_hora_invalida_falla():
    from ewoa.calendario_tributario.services.calendario_json_io import _parse_time_opt

    with pytest.raises(ValueError, match="Hora inválida"):
        _parse_time_opt("25:99:00")


@pytest.mark.django_db
def test_export_iva_multiples_periodos_sin_error():
    """Evita mezclar dicts en el bucle de _periodos_iva_payload."""
    from ewoa.calendario_tributario.models import (
        CriterioDigito,
        CtuObligacionGrupo,
        CtuObligacionPeriodo,
        CtuVencimiento,
        TipoObligacion,
    )

    cal = CtuCalendarioAnio.objects.create(anio=2094, publicado=True)
    importar_calendario_json(cal, _payload_completo(2094))
    grupo = CtuObligacionGrupo.objects.get(
        calendario_anio=cal,
        tipo=TipoObligacion.IVA_BIMESTRAL,
    )
    for orden in (1, 2):
        periodo = CtuObligacionPeriodo.objects.create(
            obligacion_grupo=grupo,
            codigo=f"b{orden}",
            etiqueta=f"Bimestre {orden}",
            mes_presentacion=orden + 1,
            orden=orden,
        )
        CtuVencimiento.objects.create(
            obligacion_grupo=grupo,
            obligacion_periodo=periodo,
            digito=1,
            fecha=f"2094-0{orden + 1}-10",
        )
    out = export_calendario_json(cal)
    assert len(out["iva"]["bimestral"]["periodos"]) >= 2


@pytest.mark.django_db
def test_rango_dos_digitos_con_cero():
    cal = CtuCalendarioAnio.objects.create(anio=2097, publicado=True)
    payload = _payload_completo(2097)
    payload["renta"]["personas_naturales"]["vencimientos"] = [
        {"desde": 0, "hasta": 0, "fecha": "2097-04-10"},
    ]
    importar_calendario_json(cal, payload)
    out = export_calendario_json(cal)
    v = out["renta"]["personas_naturales"]["vencimientos"][0]
    assert v["desde"] == "00"
    assert v["hasta"] == "00"


@pytest.mark.django_db
def test_consulta_solo_publicado():
    CtuCalendarioAnio.objects.create(anio=2096, publicado=False)
    assert obtener_calendario_publicado(2096) is None
    CtuCalendarioAnio.objects.create(anio=2095, publicado=True)
    assert obtener_calendario_publicado(2095) is not None
