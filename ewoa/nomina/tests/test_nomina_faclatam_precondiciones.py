"""
Tests precondiciones envío NEL.
"""

import pytest

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
    CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
)
from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.services.faclatam.precondiciones_envio import (
    NominaFaclatamPrecondicionesEnvio,
)


@pytest.mark.django_db
def test_nel_009_sin_token(company_id_nel):
    pre = NominaFaclatamPrecondicionesEnvio(
        company_id=company_id_nel,
        using_db="default",
    )
    ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
    ).delete()
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
        defaults={"valor_texto": "sw-only"},
    )
    with pytest.raises(NominaError) as exc:
        pre.asegurar_credenciales()
    assert exc.value.detail["errors"][0]["code"] == "NEL_009"


@pytest.mark.django_db
def test_nel_010_sin_folios(company_id_nel, monkeypatch):
    monkeypatch.setattr(
        "ewoa.nomina.services.faclatam.precondiciones_envio.obtener_totales_folios",
        lambda _db: type("T", (), {"folios_disponibles": 0})(),
    )
    pre = NominaFaclatamPrecondicionesEnvio(
        company_id=company_id_nel,
        using_db="default",
    )
    with pytest.raises(NominaError) as exc:
        pre.asegurar_folios(1)
    assert exc.value.detail["errors"][0]["code"] == "NEL_010"
