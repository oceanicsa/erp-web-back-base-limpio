"""Tests de lectura/escritura local de empresa comercial."""

import pytest

from ewoa.core.errors.errores_empresa_comercial import EmpresaComercialValidationError
from ewoa.core.errors.errores_parametrizacion_inicial import (
    ParametrizacionDatosGeneralesInvalidosError,
)
from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.empresa_comercial_service import (
    get_empresa_comercial,
    get_empresa_comercial_local,
    patch_empresa_comercial_local,
)
from ewoa.core.services.parametrizacion_inicial_service import (
    ParametrizacionInicialService,
)
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.core.utils.suscriptor_utils import sincronizar_suscriptor_desde_empresa
from ewoa.users.tests.factories import UserFactory


def _mensaje_indica_duplicado(mensaje: str) -> bool:
    texto = (mensaje or "").lower()
    return "nit" in texto or "mismos datos" in texto or "ya existe" in texto


@pytest.mark.django_db
class TestEmpresaComercialLocal:
    def test_get_empresa_comercial_local(self):
        empresa = SuscriptorEmpresaFactory(
            razon_social="Oceanic SAS",
            nit="900123456",
            email="oceanic@test.com",
        )

        data = get_empresa_comercial_local(empresa.id)

        assert data["empresa"]["razon_social"] == "Oceanic SAS"
        assert data["empresa"]["nit"] == "900123456"
        assert data["empresa"]["email"] == "oceanic@test.com"
        assert isinstance(data["regimenes"], list)

    def test_patch_empresa_comercial_local(self):
        empresa = SuscriptorEmpresaFactory(
            razon_social="Antes SAS",
            nit="800111222",
            email="antes@test.com",
        )

        patch_empresa_comercial_local(
            empresa.id,
            {"razon_social": "Después SAS", "email": "despues@test.com"},
        )

        data = get_empresa_comercial(empresa.id)
        assert data["empresa"]["razon_social"] == "Después SAS"
        assert data["empresa"]["email"] == "despues@test.com"
        assert data["empresa"]["nit"] == "800111222"


@pytest.mark.django_db
class TestEmpresaComercialDatosConexionBd:
    """La BD de la empresa se define al crearla y editar la empresa no la mueve."""

    def test_patch_conserva_la_base_de_datos_asignada(self):
        empresa = SuscriptorEmpresaFactory(nit="900555111")
        SuscriptorEmpresa.objects.filter(id=empresa.id).update(
            bd_schema="s900555111_20200101"
        )

        patch_empresa_comercial_local(empresa.id, {"razon_social": "Nueva SAS"})

        empresa.refresh_from_db()
        assert empresa.bd_schema == "s900555111_20200101"

    def test_patch_no_requiere_configuracion_de_host_ni_puerto(self):
        empresa = SuscriptorEmpresaFactory(nit="900555222")
        ConfiguracionGeneral.objects.filter(
            configuracion__in=[
                ConfiguracionGeneralOpciones.DBHost.value,
                ConfiguracionGeneralOpciones.DBPort.value,
            ]
        ).delete()

        patch_empresa_comercial_local(empresa.id, {"razon_social": "Sin Config SAS"})

        data = get_empresa_comercial_local(empresa.id)
        assert data["empresa"]["razon_social"] == "Sin Config SAS"

    def test_patch_rechaza_nit_duplicado(self):
        SuscriptorEmpresaFactory(nit="900777888", email="otra@empresa.com")
        empresa = SuscriptorEmpresaFactory(nit="900111222", email="mía@empresa.com")

        with pytest.raises(EmpresaComercialValidationError) as exc_info:
            patch_empresa_comercial_local(empresa.id, {"nit": "900777888"})

        field_errors = exc_info.value.field_errors
        assert "nit" in field_errors or "__all__" in field_errors
        assert _mensaje_indica_duplicado(exc_info.value.message)

    def test_patch_rechaza_email_duplicado_en_suscriptor(self):
        otra = SuscriptorEmpresaFactory(
            nit="900777888",
            email="duplicado@empresa.com",
            es_empresa_principal=True,
        )
        empresa = SuscriptorEmpresaFactory(
            nit="900111222",
            email="mía@empresa.com",
            es_empresa_principal=True,
        )
        assert otra.suscriptor_id != empresa.suscriptor_id
        sincronizar_suscriptor_desde_empresa(otra)

        with pytest.raises(EmpresaComercialValidationError) as exc_info:
            patch_empresa_comercial_local(
                empresa.id, {"email": "duplicado@empresa.com"}
            )

        field_errors = exc_info.value.field_errors
        assert "email" in field_errors or "__all__" in field_errors


@pytest.mark.django_db
class TestParametrizacionDatosGeneralesDuplicados:
    def test_actualizar_datos_generales_propaga_error_de_validacion(self):
        SuscriptorEmpresaFactory(nit="900777888", email="otra@empresa.com")
        empresa = SuscriptorEmpresaFactory(nit="900111222", email="mía@empresa.com")
        user = UserFactory(empresa=empresa)

        with pytest.raises(ParametrizacionDatosGeneralesInvalidosError) as exc_info:
            ParametrizacionInicialService.actualizar_datos_generales(
                user, {"nit": "900777888"}
            )

        detail = exc_info.value.detail
        field_errors = detail.get("field_errors") or {}
        assert field_errors.get("nit") or field_errors.get("__all__")
        assert _mensaje_indica_duplicado(str(detail["message"]))
