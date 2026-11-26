"""
Tests del servicio de parametrización inicial.
"""

from decimal import Decimal
from unittest.mock import patch

import pytest

from ewoa.core.errors.errores_parametrizacion_inicial import (
    ParametrizacionAdminNoDisponibleError,
    ParametrizacionRegimenNoEncontradoError,
    ParametrizacionSinEmpresaError,
    ParametrizacionTarifaIncNoEncontradaError,
    ParametrizacionTarifaIncRequeridaError,
    ParametrizacionTarifaIvaNoEncontradaError,
    ParametrizacionTarifaIvaRegimenError,
)
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.parametrizacion_inicial_service import (
    CONFIG_EMPRESA_IMPUESTO_INCLUIDO,
    CONFIG_EMPRESA_RESPONSABLE_INC,
    CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS,
    CONFIG_PRODUCTO_DEFAULT_TARIFA_INC,
    CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA,
    CONFIG_TERCERO_DEFAULT_RESPONSABLE_IVA,
    ParametrizacionInicialService,
    inferir_responsable_iva_desde_regimen,
    resolver_regimen_id,
    resolver_tarifa_iva_por_defecto,
)
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.tests.factories import (
    DianTarifaIncFactory,
    DianTarifaIvaFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

REGIMENES = [
    {"id": 1, "codigo": "48", "descripcion": "Responsable de IVA"},
    {"id": 2, "codigo": "49", "descripcion": "No responsable de IVA"},
]


@pytest.mark.django_db
class TestParametrizacionInicialHelpers:
    def test_resolver_regimen_id(self):
        assert resolver_regimen_id(REGIMENES, True) == 1
        assert resolver_regimen_id(REGIMENES, False) == 2

    def test_inferir_responsable_desde_regimen(self):
        assert inferir_responsable_iva_desde_regimen(1, REGIMENES) is True
        assert inferir_responsable_iva_desde_regimen(2, REGIMENES) is False
        assert inferir_responsable_iva_desde_regimen(99, REGIMENES) is None

    def test_resolver_tarifa_iva_por_defecto(self):
        tarifa_19 = DianTarifaIvaFactory(
            descripcion="IVA 19%",
            porcentaje=Decimal("19"),
            exento=False,
            excluido=False,
        )
        tarifa_iva0 = DianTarifaIvaFactory(
            descripcion="IVA 0%",
            porcentaje=Decimal("0"),
            exento=False,
            excluido=False,
        )
        tarifa_excl = DianTarifaIvaFactory(
            descripcion="Excluido",
            porcentaje=Decimal("0"),
            exento=False,
            excluido=True,
        )
        assert resolver_tarifa_iva_por_defecto(True).id == tarifa_19.id
        assert resolver_tarifa_iva_por_defecto(False).id == tarifa_iva0.id
        DianTarifaIva.objects.filter(pk=tarifa_iva0.pk).delete()
        assert resolver_tarifa_iva_por_defecto(False).id == tarifa_excl.id

    def test_resolver_regimen_id_falla_si_no_existe(self):
        with pytest.raises(ParametrizacionRegimenNoEncontradoError):
            resolver_regimen_id([{"id": 99, "descripcion": "Otro"}], True)

    def test_inferir_responsable_iva_regimen_null(self):
        assert inferir_responsable_iva_desde_regimen(None, REGIMENES) is None

    def test_resolver_tarifa_iva_sin_catalogo_falla(self):
        DianTarifaIva.objects.all().delete()
        with pytest.raises(ParametrizacionTarifaIvaNoEncontradaError):
            resolver_tarifa_iva_por_defecto(True)


@pytest.mark.django_db
class TestParametrizacionErroresComunes:
    def test_usuario_sin_empresa_falla(self, rf):
        user = UserFactory(empresa=None)
        request = rf.get("/")
        request.user = user
        with pytest.raises(ParametrizacionSinEmpresaError):
            ParametrizacionInicialService.obtener_datos_generales(user)

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value=None,
    )
    def test_sin_db_alias_falla(self, _mock_db, rf):
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        with pytest.raises(ParametrizacionSinEmpresaError):
            ParametrizacionInicialService.obtener_manejo_inventario(user, request)


@pytest.mark.django_db
class TestParametrizacionDatosGenerales:
    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    def test_obtener_datos_generales(self, mock_get):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        mock_get.return_value = {
            "empresa": {
                "razon_social": "Empresa Test",
                "nit": "800111222",
                "email": "test@empresa.com",
            }
        }
        data = ParametrizacionInicialService.obtener_datos_generales(user)
        assert data["razon_social"] == "Empresa Test"
        assert data["nit"] == "800111222"

    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    def test_obtener_datos_generales_admin_no_disponible(self, mock_get):
        mock_get.side_effect = ValueError("timeout")
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        with pytest.raises(ParametrizacionAdminNoDisponibleError):
            ParametrizacionInicialService.obtener_datos_generales(user)

    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    @patch("ewoa.core.services.parametrizacion_inicial_service.patch_empresa_comercial")
    def test_actualizar_solo_campos_enviados(self, mock_patch, mock_get):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        mock_get.return_value = {
            "empresa": {
                "razon_social": "Nueva SAS",
                "nit": "900111222",
                "email": "nueva@empresa.com",
            }
        }

        result = ParametrizacionInicialService.actualizar_datos_generales(
            user, {"razon_social": "Nueva SAS"}
        )

        mock_patch.assert_called_once_with(
            user.empresa_id, {"razon_social": "Nueva SAS"}
        )
        assert result["razon_social"] == "Nueva SAS"

    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    @patch("ewoa.core.services.parametrizacion_inicial_service.patch_empresa_comercial")
    def test_actualizar_payload_vacio_no_llama_patch(self, mock_patch, mock_get):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        mock_get.return_value = {
            "empresa": {"razon_social": "X", "nit": "1", "email": "a@b.com"}
        }
        ParametrizacionInicialService.actualizar_datos_generales(user, {})
        mock_patch.assert_not_called()

    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    @patch("ewoa.core.services.parametrizacion_inicial_service.patch_empresa_comercial")
    def test_actualizar_todos_los_campos(self, mock_patch, mock_get):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        mock_get.return_value = {
            "empresa": {
                "razon_social": "Completa SAS",
                "nit": "900999888",
                "email": "completa@test.com",
            }
        }
        payload = {
            "razon_social": "Completa SAS",
            "nit": "900999888",
            "email": "completa@test.com",
        }
        result = ParametrizacionInicialService.actualizar_datos_generales(user, payload)
        mock_patch.assert_called_once_with(user.empresa_id, payload)
        assert result["email"] == "completa@test.com"


@pytest.mark.django_db
class TestParametrizacionResponsableIva:
    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    def test_obtener_responsable_iva_estado_completo(self, mock_get, _mock_db, rf):
        tarifa = DianTarifaIvaFactory(
            porcentaje=Decimal("19"), exento=False, excluido=False
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_EMPRESA_IMPUESTO_INCLUIDO,
            defaults={"valor_booleano": True},
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_TERCERO_DEFAULT_RESPONSABLE_IVA,
            defaults={"valor_booleano": True},
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA,
            defaults={"valor_numero": tarifa.id},
        )
        mock_get.return_value = {
            "empresa": {"regimen": 1},
            "regimenes": REGIMENES,
        }
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        data = ParametrizacionInicialService.obtener_responsable_iva(user, request)
        assert data["responsable_iva"] is True
        assert data["tarifa_iva_default_id"] == tarifa.id
        assert data["impuesto_incluido_en_precio"] is True

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    @patch("ewoa.core.services.parametrizacion_inicial_service.patch_empresa_comercial")
    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    def test_actualizar_responsable_iva_con_tarifa_explicita(
        self, mock_get, mock_patch, _mock_db, rf
    ):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        tarifa_custom = DianTarifaIvaFactory(
            porcentaje=Decimal("5"), exento=False, excluido=False
        )
        DianTarifaIvaFactory(porcentaje=Decimal("19"), exento=False, excluido=False)
        mock_get.side_effect = [
            {"empresa": {"regimen": None}, "regimenes": REGIMENES},
            {"empresa": {"regimen": 1}, "regimenes": REGIMENES},
        ]
        request = rf.get("/")
        request.user = user
        data = ParametrizacionInicialService.actualizar_responsable_iva(
            user, request, responsable_iva=True, tarifa_iva_id=tarifa_custom.id
        )
        cfg = ConfiguracionGeneral.objects.get(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA
        )
        assert cfg.valor_numero == tarifa_custom.id
        assert data["responsable_iva"] is True

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    def test_actualizar_responsable_iva_tarifa_invalida(self, mock_get, _mock_db, rf):
        mock_get.return_value = {"empresa": {"regimen": None}, "regimenes": REGIMENES}
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        with pytest.raises(ParametrizacionTarifaIvaNoEncontradaError):
            ParametrizacionInicialService.actualizar_responsable_iva(
                user, request, responsable_iva=True, tarifa_iva_id=999999
            )

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    @patch("ewoa.core.services.parametrizacion_inicial_service.patch_empresa_comercial")
    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    def test_actualizar_responsable_iva_si(self, mock_get, mock_patch, _mock_db, rf):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        tarifa = DianTarifaIvaFactory(
            porcentaje=Decimal("19"), exento=False, excluido=False
        )
        mock_get.side_effect = [
            {"empresa": {"regimen": None}, "regimenes": REGIMENES},
            {"empresa": {"regimen": 1}, "regimenes": REGIMENES},
        ]
        request = rf.get("/")
        request.user = user

        data = ParametrizacionInicialService.actualizar_responsable_iva(
            user, request, responsable_iva=True
        )

        mock_patch.assert_called_once_with(user.empresa_id, {"regimen": 1})

        cfg_incluido = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_EMPRESA_IMPUESTO_INCLUIDO
        ).first()
        assert cfg_incluido is not None
        assert cfg_incluido.valor_booleano is True

        cfg_tercero = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_TERCERO_DEFAULT_RESPONSABLE_IVA
        ).first()
        assert cfg_tercero.valor_booleano is True

        cfg_tarifa = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA
        ).first()
        assert cfg_tarifa.valor_numero == tarifa.id
        assert data["responsable_iva"] is True

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    @patch("ewoa.core.services.parametrizacion_inicial_service.patch_empresa_comercial")
    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    def test_actualizar_responsable_iva_rechaza_iva_cero_si_responsable(
        self, mock_get, mock_patch, _mock_db, rf
    ):
        mock_get.return_value = {"empresa": {"regimen": None}, "regimenes": REGIMENES}
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        tarifa_iva0 = DianTarifaIvaFactory(
            porcentaje=Decimal("0"), exento=False, excluido=False
        )
        request = rf.get("/")
        request.user = user
        with pytest.raises(ParametrizacionTarifaIvaRegimenError):
            ParametrizacionInicialService.actualizar_responsable_iva(
                user,
                request,
                responsable_iva=True,
                tarifa_iva_id=tarifa_iva0.id,
            )

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    @patch("ewoa.core.services.parametrizacion_inicial_service.patch_empresa_comercial")
    @patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
    def test_actualizar_responsable_iva_no(self, mock_get, mock_patch, _mock_db, rf):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        tarifa_iva0 = DianTarifaIvaFactory(
            descripcion="IVA 0%",
            porcentaje=Decimal("0"),
            exento=False,
            excluido=False,
        )
        mock_get.return_value = {
            "empresa": {"regimen": None},
            "regimenes": REGIMENES,
        }
        request = rf.get("/")
        request.user = user

        ParametrizacionInicialService.actualizar_responsable_iva(
            user, request, responsable_iva=False
        )

        mock_patch.assert_called_once_with(user.empresa_id, {"regimen": 2})

        cfg_tarifa = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA
        ).first()
        assert cfg_tarifa.valor_numero == tarifa_iva0.id

        cfg_incluido = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_EMPRESA_IMPUESTO_INCLUIDO
        ).first()
        assert cfg_incluido is not None
        assert cfg_incluido.valor_booleano is False


@pytest.mark.django_db
class TestParametrizacionResponsableInc:
    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_obtener_responsable_inc_sin_configurar(self, _mock_db, rf):
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        data = ParametrizacionInicialService.obtener_responsable_inc(user, request)
        assert data["responsable_inc"] is None
        assert data["tarifa_inc_default_id"] is None

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_responsable_inc_tarifa_invalida(self, _mock_db, rf):
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        with pytest.raises(ParametrizacionTarifaIncNoEncontradaError):
            ParametrizacionInicialService.actualizar_responsable_inc(
                user, request, responsable_inc=True, tarifa_inc_id=999999
            )

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_responsable_inc_si(self, _mock_db, rf):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        tarifa = DianTarifaIncFactory(porcentaje=Decimal("8.00"))
        request = rf.get("/")
        request.user = user

        data = ParametrizacionInicialService.actualizar_responsable_inc(
            user, request, responsable_inc=True, tarifa_inc_id=tarifa.id
        )

        cfg_resp = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_EMPRESA_RESPONSABLE_INC
        ).first()
        assert cfg_resp is not None
        assert cfg_resp.valor_booleano is True

        cfg_tarifa = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_INC
        ).first()
        assert cfg_tarifa.valor_numero == tarifa.id
        assert data["responsable_inc"] is True
        assert data["tarifa_inc_default_id"] == tarifa.id

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_responsable_inc_no_limpia_tarifa(self, _mock_db, rf):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        tarifa = DianTarifaIncFactory(porcentaje=Decimal("4.00"))
        request = rf.get("/")
        request.user = user

        ParametrizacionInicialService.actualizar_responsable_inc(
            user, request, responsable_inc=True, tarifa_inc_id=tarifa.id
        )
        data = ParametrizacionInicialService.actualizar_responsable_inc(
            user, request, responsable_inc=False
        )

        assert (
            ConfiguracionGeneral.objects.filter(
                configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_INC
            ).exists()
            is False
        )
        assert data["responsable_inc"] is False
        assert data["tarifa_inc_default_id"] is None

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_responsable_inc_si_sin_tarifa_falla(self, _mock_db, rf):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        request = rf.get("/")
        request.user = user

        with pytest.raises(ParametrizacionTarifaIncRequeridaError):
            ParametrizacionInicialService.actualizar_responsable_inc(
                user, request, responsable_inc=True
            )

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_obtener_tarifas_producto_por_defecto(self, _mock_db, rf):
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        tarifa_iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
        tarifa_inc = DianTarifaIncFactory(porcentaje=Decimal("8.00"))
        request = rf.get("/")
        request.user = user

        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA,
            defaults={"valor_numero": tarifa_iva.id},
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_INC,
            defaults={"valor_numero": tarifa_inc.id},
        )

        data = ParametrizacionInicialService.obtener_tarifas_producto_por_defecto(
            user, request
        )

        assert data["tarifa_iva_default_id"] == tarifa_iva.id
        assert data["tarifa_inc_default_id"] == tarifa_inc.id
        assert data["tarifa_inc_default_porcentaje"] == "8.00"


@pytest.mark.django_db
class TestParametrizacionManejoInventario:
    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_obtener_manejo_inventario_sin_responder(self, _mock_db, rf):
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        data = ParametrizacionInicialService.obtener_manejo_inventario(user, request)
        assert data["maneja_existencias"] is None

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_tarifas_producto_sin_config_sugiere_iva_segun_regimen(self, _mock_db, rf):
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        tarifa_iva0 = DianTarifaIvaFactory(
            descripcion="IVA 0%",
            porcentaje=Decimal("0"),
            exento=False,
            excluido=False,
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_EMPRESA_IMPUESTO_INCLUIDO,
            defaults={"valor_booleano": False},
        )
        data = ParametrizacionInicialService.obtener_tarifas_producto_por_defecto(
            user, request
        )
        assert data["maneja_existencias_default"] is False
        assert data["tarifa_iva_default_id"] == tarifa_iva0.id
        assert data["tarifa_inc_default_id"] is None

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_manejo_inventario_si(self, _mock_db, rf):
        from ewoa.core.services.parametrizacion_inicial_service import (
            CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS,
        )

        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        request = rf.get("/")
        request.user = user

        data = ParametrizacionInicialService.actualizar_manejo_inventario(
            user, request, maneja_existencias=True
        )

        cfg = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS
        ).first()
        assert cfg is not None
        assert cfg.valor_booleano is True
        assert data["maneja_existencias"] is True

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_manejo_inventario_no(self, _mock_db, rf):
        from ewoa.core.services.parametrizacion_inicial_service import (
            CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS,
        )

        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        request = rf.get("/")
        request.user = user

        ParametrizacionInicialService.actualizar_manejo_inventario(
            user, request, maneja_existencias=True
        )
        data = ParametrizacionInicialService.actualizar_manejo_inventario(
            user, request, maneja_existencias=False
        )

        cfg = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS
        ).first()
        assert cfg.valor_booleano is False
        assert data["maneja_existencias"] is False

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_manejo_inventario_clasificacion_tipo(self, _mock_db, rf):
        from ewoa.core.services.parametrizacion_inicial_service import (
            CONFIG_PRODUCTO_DEFAULT_TIPO_INVENTARIO,
        )
        from ewoa.core.tests.factories import TipoDeInventarioFactory
        from ewoa.inventory.models.tipo_inventario import (
            TipoInventarioClasificacionChoices,
        )

        servicio = TipoDeInventarioFactory(
            descripcion="Servicio",
            tipo_inventario=TipoInventarioClasificacionChoices.SERVICIO,
        )
        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        request = rf.get("/")
        request.user = user

        data = ParametrizacionInicialService.actualizar_manejo_inventario(
            user,
            request,
            clasificacion_tipo_inventario=int(
                TipoInventarioClasificacionChoices.SERVICIO
            ),
        )

        cfg = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TIPO_INVENTARIO
        ).first()
        assert cfg is not None
        assert cfg.valor_numero == servicio.id
        assert data["tipo_inventario_default_id"] == servicio.id
        assert data["clasificacion_tipo_inventario_default"] == int(
            TipoInventarioClasificacionChoices.SERVICIO
        )


@pytest.mark.django_db
class TestParametrizacionManejoPropina:
    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_obtener_manejo_propina_sin_responder(self, _mock_db, rf):
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        data = ParametrizacionInicialService.obtener_manejo_propina(user, request)
        assert data["maneja_propina"] is None

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_manejo_propina_si_activa_tipos_fv(self, _mock_db, rf):
        from ewoa.core.services.parametrizacion_propina_helpers import (
            CONFIG_EMPRESA_MANEJA_PROPINA,
        )
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )
        from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
        from ewoa.inventory.tests.factories import TipoDocumentoFactory

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_propina=CabReqTipoDocumentoChoices.NO,
        )
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user

        data = ParametrizacionInicialService.actualizar_manejo_propina(
            user, request, maneja_propina=True
        )

        cfg = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_EMPRESA_MANEJA_PROPINA
        ).first()
        assert cfg is not None
        assert cfg.valor_booleano is True
        assert data["maneja_propina"] is True
        tipo.refresh_from_db()
        assert tipo.cab_req_propina == CabReqTipoDocumentoChoices.SI_OPCIONAL

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_manejo_propina_no_apaga_tipos_fv(self, _mock_db, rf):
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )
        from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
        from ewoa.inventory.tests.factories import TipoDocumentoFactory

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_propina=CabReqTipoDocumentoChoices.SI_OPCIONAL,
        )
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user

        ParametrizacionInicialService.actualizar_manejo_propina(
            user, request, maneja_propina=True
        )
        data = ParametrizacionInicialService.actualizar_manejo_propina(
            user, request, maneja_propina=False
        )

        assert data["maneja_propina"] is False
        tipo.refresh_from_db()
        assert tipo.cab_req_propina == CabReqTipoDocumentoChoices.NO

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_bolsa_no_toca_propina_ni_domicilio(self, _mock_db, rf):
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )
        from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
        from ewoa.inventory.tests.factories import TipoDocumentoFactory

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_propina=CabReqTipoDocumentoChoices.SI_OPCIONAL,
            cab_req_inc_bolsa=CabReqTipoDocumentoChoices.NO,
            cab_req_domicilio=CabReqTipoDocumentoChoices.NO,
        )
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user

        ParametrizacionInicialService.actualizar_manejo_bolsa(
            user, request, maneja_bolsa=True
        )

        tipo.refresh_from_db()
        assert tipo.cab_req_inc_bolsa == CabReqTipoDocumentoChoices.SI_OPCIONAL
        assert tipo.cab_req_propina == CabReqTipoDocumentoChoices.SI_OPCIONAL
        assert tipo.cab_req_domicilio == CabReqTipoDocumentoChoices.NO

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_tarifas_producto_incluye_maneja_existencias(self, _mock_db, rf):
        from ewoa.core.services.parametrizacion_inicial_service import (
            CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS,
        )

        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        request = rf.get("/")
        request.user = user

        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS,
            defaults={"valor_booleano": True},
        )

        data = ParametrizacionInicialService.obtener_tarifas_producto_por_defecto(
            user, request
        )
        assert data["maneja_existencias_default"] is True


@pytest.mark.django_db
class TestParametrizacionManejoBolsaDomicilio:
    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_obtener_manejo_bolsa_sin_responder(self, _mock_db, rf):
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        data = ParametrizacionInicialService.obtener_manejo_bolsa(user, request)
        assert data["maneja_bolsa"] is None

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_obtener_manejo_domicilio_sin_responder(self, _mock_db, rf):
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        data = ParametrizacionInicialService.obtener_manejo_domicilio(user, request)
        assert data["maneja_domicilio"] is None

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_manejo_bolsa_si_activa_tipos_fv(self, _mock_db, rf):
        from ewoa.core.services.parametrizacion_bolsa_helpers import (
            CONFIG_EMPRESA_MANEJA_BOLSA,
        )
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )
        from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
        from ewoa.inventory.tests.factories import TipoDocumentoFactory

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_inc_bolsa=CabReqTipoDocumentoChoices.NO,
        )
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user

        data = ParametrizacionInicialService.actualizar_manejo_bolsa(
            user, request, maneja_bolsa=True
        )

        cfg = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_EMPRESA_MANEJA_BOLSA
        ).first()
        assert cfg is not None
        assert cfg.valor_booleano is True
        assert data["maneja_bolsa"] is True
        tipo.refresh_from_db()
        assert tipo.cab_req_inc_bolsa == CabReqTipoDocumentoChoices.SI_OPCIONAL

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_manejo_bolsa_no_apaga_tipos_fv(self, _mock_db, rf):
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )
        from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
        from ewoa.inventory.tests.factories import TipoDocumentoFactory

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_inc_bolsa=CabReqTipoDocumentoChoices.SI_OPCIONAL,
        )
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user

        ParametrizacionInicialService.actualizar_manejo_bolsa(
            user, request, maneja_bolsa=True
        )
        data = ParametrizacionInicialService.actualizar_manejo_bolsa(
            user, request, maneja_bolsa=False
        )

        assert data["maneja_bolsa"] is False
        tipo.refresh_from_db()
        assert tipo.cab_req_inc_bolsa == CabReqTipoDocumentoChoices.NO

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_manejo_domicilio_si_activa_tipos_fv(self, _mock_db, rf):
        from ewoa.core.services.parametrizacion_domicilio_helpers import (
            CONFIG_EMPRESA_MANEJA_DOMICILIO,
        )
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )
        from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
        from ewoa.inventory.tests.factories import TipoDocumentoFactory

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_domicilio=CabReqTipoDocumentoChoices.NO,
        )
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user

        data = ParametrizacionInicialService.actualizar_manejo_domicilio(
            user, request, maneja_domicilio=True
        )

        cfg = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_EMPRESA_MANEJA_DOMICILIO
        ).first()
        assert cfg is not None
        assert cfg.valor_booleano is True
        assert data["maneja_domicilio"] is True
        tipo.refresh_from_db()
        assert tipo.cab_req_domicilio == CabReqTipoDocumentoChoices.SI_OPCIONAL

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_manejo_domicilio_no_apaga_tipos_fv(self, _mock_db, rf):
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )
        from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
        from ewoa.inventory.tests.factories import TipoDocumentoFactory

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_domicilio=CabReqTipoDocumentoChoices.SI_OPCIONAL,
        )
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user

        ParametrizacionInicialService.actualizar_manejo_domicilio(
            user, request, maneja_domicilio=True
        )
        data = ParametrizacionInicialService.actualizar_manejo_domicilio(
            user, request, maneja_domicilio=False
        )

        assert data["maneja_domicilio"] is False
        tipo.refresh_from_db()
        assert tipo.cab_req_domicilio == CabReqTipoDocumentoChoices.NO


@pytest.mark.django_db
class TestParametrizacionFacturacionElectronica:
    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_obtener_facturacion_electronica_sin_responder(self, _mock_db, rf):
        user = UserFactory(empresa=SuscriptorEmpresaFactory())
        request = rf.get("/")
        request.user = user
        data = ParametrizacionInicialService.obtener_facturacion_electronica(
            user, request
        )
        assert data["maneja_facturacion_electronica"] is None
        assert isinstance(data["tipos_documento"], list)

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_no_deshabilita_tipos_y_quita_electronico(self, _mock_db, rf):
        from ewoa.core.services.parametrizacion_facturacion_electronica_helpers import (
            CONFIG_EMPRESA_MANEJA_FACTURACION_ELECTRONICA,
        )
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )

        fv = TipoDocumentoFactory(
            codigo="FEP-TEST",
            descripcion="Factura de Venta Electrónica",
            naturaleza="S",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_documento_electronico=True,
        )
        nc = TipoDocumentoFactory(
            codigo="NCV-TEST",
            descripcion="Nota Crédito FV Electrónica",
            naturaleza="E",
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            es_documento_electronico=True,
        )

        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        request = rf.get("/")
        request.user = user

        data = ParametrizacionInicialService.actualizar_facturacion_electronica(
            user, request, maneja_facturacion_electronica=False
        )

        fv.refresh_from_db()
        nc.refresh_from_db()
        assert fv.es_documento_electronico is False
        assert fv.descripcion == "Factura de Venta"
        assert nc.es_documento_electronico is False
        assert nc.descripcion == "Nota Crédito FV"
        assert data["maneja_facturacion_electronica"] is False

        cfg = ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_EMPRESA_MANEJA_FACTURACION_ELECTRONICA
        ).first()
        assert cfg is not None
        assert cfg.valor_booleano is False

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_si_tras_no_restaura_tipos(self, _mock_db, rf):
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )
        from ewoa.inventory.models.tipo_documento import TipoDocumento

        TipoDocumentoFactory(
            codigo="FEP-R",
            descripcion="Factura de Venta Electrónica",
            naturaleza="S",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_documento_electronico=True,
        )

        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        request = rf.get("/")
        request.user = user

        ParametrizacionInicialService.actualizar_facturacion_electronica(
            user, request, maneja_facturacion_electronica=False
        )
        data = ParametrizacionInicialService.actualizar_facturacion_electronica(
            user, request, maneja_facturacion_electronica=True
        )

        tipo = TipoDocumento.objects.get(codigo="FEP-R")
        assert tipo.es_documento_electronico is True
        assert tipo.descripcion == "Factura de Venta Electrónica"
        assert data["maneja_facturacion_electronica"] is True

    @patch(
        "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
        return_value="default",
    )
    def test_actualizar_si_primera_vez_no_toca_tipos(self, _mock_db, rf):
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )
        from ewoa.inventory.models.tipo_documento import TipoDocumento

        TipoDocumentoFactory(
            codigo="FEP-D",
            descripcion="Factura de Venta Electrónica",
            naturaleza="S",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_documento_electronico=True,
        )

        empresa = SuscriptorEmpresaFactory()
        user = UserFactory(empresa=empresa)
        request = rf.get("/")
        request.user = user

        data = ParametrizacionInicialService.actualizar_facturacion_electronica(
            user, request, maneja_facturacion_electronica=True
        )

        tipo = TipoDocumento.objects.get(codigo="FEP-D")
        assert tipo.es_documento_electronico is True
        assert tipo.descripcion == "Factura de Venta Electrónica"
        assert data["tipos_documento_actualizados"] == []
