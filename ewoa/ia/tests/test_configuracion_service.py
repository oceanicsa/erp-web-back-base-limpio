from uuid import uuid4

import pytest

from ewoa.core.tests.factories import SuscriptorEmpresaFactory, SuscriptorFactory
from ewoa.ia.errors.errores_ia import IaConfiguracionInvalidaError
from ewoa.ia.models import IaConfiguracionEmpresa
from ewoa.ia.services.configuracion_service import IaConfiguracionService
from ewoa.users.tests.factories import UserFactory


def _user_con_empresa_propia():
    uid = uuid4().hex[:10]
    empresa = SuscriptorEmpresaFactory(
        suscriptor=SuscriptorFactory(
            identificacion=f"CFG{uid}",
            email=f"cfg_{uid}@test.com",
        ),
        nit=uid.upper()[:12],
    )
    return UserFactory(empresa=empresa)


@pytest.mark.django_db
def test_obtener_para_admin_incluye_flags_usuarios():
    user_habilitado = UserFactory()
    user_otro = UserFactory(empresa=user_habilitado.empresa)
    config, _ = IaConfiguracionEmpresa.objects.get_or_create(pk=1)
    config.contexto_negocio = "Tienda de repuestos"
    config.habilitado_empresa = True
    config.usuarios_habilitados_ids = [user_habilitado.id]
    config.save(
        update_fields=[
            "contexto_negocio",
            "habilitado_empresa",
            "usuarios_habilitados_ids",
        ]
    )

    payload = IaConfiguracionService.obtener_para_admin(
        empresa_id=user_habilitado.empresa_id,
    )

    assert payload["contexto_negocio"] == "Tienda de repuestos"
    assert payload["habilitado_empresa"] is True
    by_id = {u["id"]: u for u in payload["usuarios"]}
    assert by_id[user_habilitado.id]["habilitado_ia"] is True
    assert by_id[user_otro.id]["habilitado_ia"] is False


@pytest.mark.django_db
def test_actualizar_rechaza_usuarios_de_otra_empresa():
    empresa_a = _user_con_empresa_propia().empresa
    user_b = _user_con_empresa_propia()
    empresa_b = user_b.empresa
    IaConfiguracionEmpresa.objects.get_or_create(pk=1)

    with pytest.raises(IaConfiguracionInvalidaError):
        IaConfiguracionService.actualizar_para_admin(
            empresa_id=empresa_a.id,
            data={"usuarios_habilitados_ids": [user_b.id]},
        )


@pytest.mark.django_db
def test_actualizar_contexto_negocio():
    IaConfiguracionEmpresa.objects.get_or_create(pk=1)
    user = UserFactory()

    payload = IaConfiguracionService.actualizar_para_admin(
        empresa_id=user.empresa_id,
        data={"contexto_negocio": "  Ferretería central  "},
    )

    assert payload["contexto_negocio"] == "Ferretería central"
    config = IaConfiguracionEmpresa.objects.get(pk=1)
    assert config.contexto_negocio == "Ferretería central"
