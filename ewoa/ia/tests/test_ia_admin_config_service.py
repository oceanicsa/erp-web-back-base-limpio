from datetime import date, timedelta
from uuid import uuid4

import pytest

from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.tests.factories import (
    ConfiguracionGeneralFactory,
    SuscriptorEmpresaFactory,
    SuscriptorFactory,
)
from ewoa.ia.services.ia_admin_config_service import IaAdminConfigService
from ewoa.users.tests.factories import UserFactory


def _empresa_ia(**kwargs):
    uid = uuid4().hex[:10]
    defaults = {
        "suscriptor": SuscriptorFactory(
            identificacion=f"IA{uid}",
            email=f"ia_{uid}@test.com",
        ),
        "nit": uid.upper()[:12],
    }
    defaults.update(kwargs)
    return SuscriptorEmpresaFactory(**defaults)


@pytest.mark.django_db
def test_obtener_config_usa_erp_default_si_no_hay_admin(monkeypatch):
    monkeypatch.setattr(
        IaAdminConfigService,
        "_leer_desde_admin_api",
        classmethod(lambda _cls, _eid: None),
    )
    monkeypatch.setattr(
        IaAdminConfigService,
        "_leer_desde_admin_db",
        classmethod(lambda _cls, _eid: None),
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBHost.value,
        defaults={"valor_texto": "localhost"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBPort.value,
        defaults={"valor_texto": "5432"},
    )
    empresa = _empresa_ia(
        ia_consultas_activo=True,
        ia_limite_consultas_mensual=77,
        ia_consultas_vigencia_hasta=date.today() + timedelta(days=10),
    )
    user = UserFactory(empresa=empresa)

    config = IaAdminConfigService.obtener_config(user)

    assert config.fuente == "erp_default"
    assert config.activo is True
    assert config.limite_mensual == 77
    assert config.vigencia_vencida is False


@pytest.mark.django_db
def test_leer_desde_admin_api_usa_admin_api_client(monkeypatch):
    empresa = _empresa_ia()
    payload = {
        "ia_consultas_activo": True,
        "ia_limite_consultas_mensual": 50,
        "ia_consultas_vigencia_hasta": "2026-12-31",
    }
    calls = []

    def fake_get_config(empresa_id, timeout=15):
        calls.append((empresa_id, timeout))
        return payload

    monkeypatch.setattr(
        "ewoa.ia.services.ia_admin_config_service.get_empresa_consultas_ia_config",
        fake_get_config,
    )

    config = IaAdminConfigService._leer_desde_admin_api(empresa.id)

    assert calls == [(empresa.id, 15)]
    assert config is not None
    assert config.fuente == "admin_api"
    assert config.limite_mensual == 50


@pytest.mark.django_db
def test_obtener_config_vigencia_vencida_desde_admin_api(monkeypatch):
    empresa = _empresa_ia(
        ia_consultas_activo=True,
        ia_limite_consultas_mensual=100,
        ia_consultas_vigencia_hasta=None,
    )
    user = UserFactory(empresa=empresa)

    def fake_admin_api(_cls, empresa_id):
        assert empresa_id == empresa.id
        from ewoa.ia.services.ia_admin_config_service import IaAdminConfig

        return IaAdminConfig(
            activo=True,
            limite_mensual=100,
            vigencia_hasta=date(2026, 5, 27),
            vigencia_vencida=True,
            fuente="admin_api",
        )

    monkeypatch.setattr(
        IaAdminConfigService,
        "_leer_desde_admin_api",
        classmethod(fake_admin_api),
    )
    monkeypatch.setattr(
        IaAdminConfigService,
        "_leer_desde_admin_db",
        classmethod(lambda _cls, _eid: None),
    )

    config = IaAdminConfigService.obtener_config(user)

    assert config.fuente == "admin_api"
    assert config.vigencia_vencida is True
