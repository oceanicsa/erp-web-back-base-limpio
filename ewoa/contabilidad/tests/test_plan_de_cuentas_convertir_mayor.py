"""
Casos de prueba CP1–CP20 (HU convertir Detalle → Mayor).
"""

from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import (
    PlanDeCuentasDatosInvalidosError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasPermissionError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.tests.factories import (
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
)
from ewoa.contabilidad.tests.test_plan_de_cuentas_create import URL as URL_PLAN_CUENTAS
from ewoa.contabilidad.tests.test_plan_de_cuentas_create import (
    _payload as payload_crear_cuenta,
)
from ewoa.users.tests.factories import UserFactory

URL_CONVERTIR = "/api/contabilidad/plan-de-cuentas/{pk}/convertir-a-mayor/"
URL_SALDO = "/api/contabilidad/plan-de-cuentas/{pk}/saldo-total/"


def _post_convertir(api_client, user, cuenta_id, descripcion="Descripción detalle"):
    api_client.force_authenticate(user=user)
    return api_client.post(
        URL_CONVERTIR.format(pk=cuenta_id),
        {"descripcion_detalle": descripcion},
        format="json",
    )


def _crear_jerarquia_110505(**kwargs_detalle):
    padre = PlanDeCuentasFactory(
        cuenta_contable="1105",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    defaults = {
        "cuenta_contable": "110505",
        "descripcion": "Caja original",
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "cuenta_padre": padre,
        "naturaleza": NaturalezaChoices.DEBITO,
        "requiere_nit": False,
        "requiere_centro_costo": False,
    }
    defaults.update(kwargs_detalle)
    detalle = PlanDeCuentasFactory(**defaults)
    return padre, detalle


@contextmanager
def _patch_create_mayor_en_convertir(exc: BaseException):
    """
    Simula fallo al crear la cuenta mayor durante la conversión.
    """
    patch_target = (
        "ewoa.contabilidad.services.plan_de_cuentas_service."
        "_plan_cuentas_create_using"
    )

    def raise_on_create(*_args, **_kwargs):
        raise exc

    with patch(patch_target, raise_on_create):
        yield


@pytest.mark.django_db
class TestConvertirDetalleAMayorCp1Cp3Cp4Cp5:
    """
    CP1, CP3, CP4, CP5: conversión básica y atributos.
    """

    def test_cp1_convertir_detalle_sin_movimientos(self, api_client, admin):
        padre, detalle = _crear_jerarquia_110505()
        id_original = detalle.id

        response = _post_convertir(api_client, admin, detalle.id, "Caja detalle nueva")
        assert response.status_code == 200
        data = response.data["data"]

        detalle.refresh_from_db()
        mayor = PlanDeCuentas.objects.get(pk=data["cuenta_mayor"]["id"])

        assert detalle.id == id_original
        assert detalle.cuenta_contable == "11050501"
        assert detalle.descripcion == "Caja detalle nueva"
        assert mayor.cuenta_contable == "110505"
        assert mayor.descripcion == "Caja original"
        assert mayor.cuenta_padre_id == padre.id

        origen = data["cuenta_origen"]
        assert origen["id"] == id_original
        assert origen["codigo"] == "110505"
        assert origen["codigo_detalle_actual"] == "11050501"
        assert data["cuenta_detalle"]["id"] == id_original
        assert data["cuenta_detalle"]["codigo"] == "11050501"
        assert data["cuenta_mayor"]["codigo"] == "110505"

    def test_cp2_movimientos_y_saldos_permanecen_en_id_original(
        self, api_client, admin
    ):
        _, detalle = _crear_jerarquia_110505(requiere_nit=True)
        id_original = detalle.id
        item = DocumentoCtItemFactory(
            cuenta_contable=detalle,
            valor_movimiento=Decimal("1500"),
        )
        SaldoContableFactory(
            cuenta_contable=detalle,
            anio=2024,
            mes=12,
            saldo_anterior=Decimal("900"),
            total_debitos=Decimal("100"),
            total_creditos=Decimal("0"),
        )

        assert (
            _post_convertir(api_client, admin, detalle.id, "Caja histórica").status_code
            == 200
        )

        detalle.refresh_from_db()
        item.refresh_from_db()
        saldo = SaldoContableFactory._meta.model.objects.filter(
            cuenta_contable_id=id_original
        ).first()

        assert detalle.id == id_original
        assert detalle.cuenta_contable == "11050501"
        assert item.cuenta_contable_id == id_original
        assert saldo is not None
        assert saldo.saldo_anterior == Decimal("900")

    @pytest.mark.parametrize(
        "naturaleza",
        [NaturalezaChoices.DEBITO, NaturalezaChoices.CREDITO],
    )
    def test_cp4_conserva_naturaleza(self, api_client, admin, naturaleza):
        _, detalle = _crear_jerarquia_110505(naturaleza=naturaleza)
        _post_convertir(api_client, admin, detalle.id, "Detalle")
        detalle.refresh_from_db()
        mayor = PlanDeCuentas.objects.get(cuenta_contable="110505")
        assert detalle.naturaleza == naturaleza
        assert mayor.naturaleza == naturaleza

    def test_cp5_conserva_nit_y_centro_costo_en_detalle(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505(
            requiere_nit=True,
            requiere_centro_costo=True,
        )
        _post_convertir(api_client, admin, detalle.id, "Detalle con params")
        detalle.refresh_from_db()
        mayor = PlanDeCuentas.objects.get(cuenta_contable="110505")
        assert detalle.requiere_nit is True
        assert detalle.requiere_centro_costo is True
        assert mayor.requiere_nit is False
        assert mayor.requiere_centro_costo is False


@pytest.mark.django_db
class TestConvertirDetalleAMayorValidaciones:
    """
    CP6, CP9, CP10, CP13, CP14, CP15 y validaciones adicionales.
    """

    def test_cp6_rechaza_cuenta_mayor(self, api_client, admin):
        mayor = PlanDeCuentasFactory(
            cuenta_contable="1105",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
        )
        response = _post_convertir(api_client, admin, mayor.id, "Detalle")
        assert response.status_code == 400
        assert response.data["errors"][0]["code"] == "PUC_006"

    def test_cp9_rechaza_si_codigo_detalle_ya_existe(self, api_client, admin):
        PlanDeCuentasFactory(
            cuenta_contable="11050501",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        )
        _, detalle = _crear_jerarquia_110505()
        response = _post_convertir(api_client, admin, detalle.id, "Nueva")
        assert response.status_code == 400
        assert response.data["errors"][0]["code"] == "PUC_002"

    def test_integrity_error_al_crear_mayor_retorna_puc_002_y_rollback(
        self, api_client, admin
    ):
        _, detalle = _crear_jerarquia_110505()
        codigo_antes = detalle.cuenta_contable
        with _patch_create_mayor_en_convertir(IntegrityError("duplicate")):
            response = _post_convertir(api_client, admin, detalle.id, "Nueva")
        assert response.status_code == 400
        assert response.data["errors"][0]["code"] == "PUC_002"
        detalle.refresh_from_db()
        assert detalle.cuenta_contable == codigo_antes

    def test_rechaza_detalle_con_subcuentas(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505()
        PlanDeCuentasFactory(
            cuenta_contable="11050599",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=detalle,
        )
        response = _post_convertir(api_client, admin, detalle.id, "Nueva")
        assert response.status_code == 400

    def test_rechaza_detalle_inactiva(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505(activo=False)
        response = _post_convertir(api_client, admin, detalle.id, "Nueva")
        assert response.status_code == 400
        assert response.data["errors"][0]["code"] == "PUC_007"

    def test_rechaza_si_padre_inactivo(self, api_client, admin):
        padre, detalle = _crear_jerarquia_110505()
        padre.activo = False
        padre.save(update_fields=["activo"])
        response = _post_convertir(api_client, admin, detalle.id, "Nueva")
        assert response.status_code == 400
        assert response.data["errors"][0]["code"] == "PUC_006"

    def test_servicio_rechaza_detalle_inactiva(self, admin):
        _, detalle = _crear_jerarquia_110505(activo=False)
        with pytest.raises(PlanDeCuentasInactivaError):
            PlanDeCuentasService.convertir_detalle_a_mayor(
                user=admin,
                cuenta=detalle,
                descripcion_detalle="Nueva",
            )

    def test_descripcion_detalle_obligatoria(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505()
        api_client.force_authenticate(user=admin)
        response = api_client.post(
            URL_CONVERTIR.format(pk=detalle.id),
            {"descripcion_detalle": "   "},
            format="json",
        )
        assert response.status_code == 400

    def test_cuenta_inexistente_retorna_404(self, api_client, admin):
        response = _post_convertir(api_client, admin, 999999999, "Detalle")
        assert response.status_code == 404

    def test_cp13_rechaza_codigo_longitud_30(self, api_client, admin):
        codigo = "1" * 30
        detalle = PlanDeCuentasFactory(
            cuenta_contable=codigo,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        )
        response = _post_convertir(api_client, admin, detalle.id, "Detalle")
        assert response.status_code == 400

    def test_cp14_rechaza_codigo_longitud_29(self, api_client, admin):
        codigo = "1" * 29
        detalle = PlanDeCuentasFactory(
            cuenta_contable=codigo,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        )
        response = _post_convertir(api_client, admin, detalle.id, "Detalle")
        assert response.status_code == 400

    def test_cp15_rechaza_codigo_sin_jerarquia_puc_valida(self, api_client, admin):
        codigo = "1" * 28
        detalle = PlanDeCuentasFactory(
            cuenta_contable=codigo,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        )
        response = _post_convertir(api_client, admin, detalle.id, "Detalle largo")
        assert response.status_code == 400
        assert response.data["errors"][0]["code"] == "PUC_006"

    def test_fallo_en_servicio_no_genera_auditoria(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505()
        before = LogEntry.objects.count()
        with patch.object(
            PlanDeCuentasService,
            "convertir_detalle_a_mayor",
            side_effect=PlanDeCuentasDatosInvalidosError(
                "Error simulado",
                field="cuenta_contable",
            ),
        ):
            response = _post_convertir(api_client, admin, detalle.id, "Detalle")
        assert response.status_code == 400
        assert LogEntry.objects.count() == before

    def test_cp10_rollback_si_falla_creacion_mayor(self, admin):
        _, detalle = _crear_jerarquia_110505()
        codigo_antes = detalle.cuenta_contable
        desc_antes = detalle.descripcion

        with _patch_create_mayor_en_convertir(RuntimeError("fallo simulado")):
            with pytest.raises(RuntimeError):
                PlanDeCuentasService.convertir_detalle_a_mayor(
                    user=admin,
                    cuenta=detalle,
                    descripcion_detalle="Nueva",
                )

        detalle.refresh_from_db()
        assert detalle.cuenta_contable == codigo_antes
        assert detalle.descripcion == desc_antes
        assert detalle.tipo_cuenta == TipoCuentaChoices.DETALLE
        assert not PlanDeCuentas.objects.filter(
            cuenta_contable="110505",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
        ).exists()


@pytest.mark.django_db
class TestConvertirDetalleAMayorPermisos:
    """
    CP16, CP17.
    """

    def test_cp16_admin_puede_convertir(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505()
        assert _post_convertir(api_client, admin, detalle.id, "Ok").status_code == 200

    def test_cp17_usuario_sin_permiso_rechazado(self, api_client, user):
        _, detalle = _crear_jerarquia_110505()
        response = _post_convertir(api_client, user, detalle.id, "Detalle")
        assert response.status_code == 403

    def test_servicio_rechaza_solo_con_permiso_add(self):
        ct = ContentType.objects.get_for_model(PlanDeCuentas)
        perm_add = Permission.objects.get(content_type=ct, codename="add_plandecuentas")
        usuario = UserFactory()
        usuario.user_permissions.add(perm_add)
        _, detalle = _crear_jerarquia_110505()
        with pytest.raises(PlanDeCuentasPermissionError):
            PlanDeCuentasService.convertir_detalle_a_mayor(
                user=usuario,
                cuenta=detalle,
                descripcion_detalle="Detalle",
            )


@pytest.mark.django_db
class TestConvertirDetalleAMayorPostConversion:
    """
    CP7, CP8, CP12, CP18, CP19, CP20.
    """

    def test_cp7_mayor_no_admite_movimientos_detalle_si(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505()
        _post_convertir(api_client, admin, detalle.id, "Histórico")
        detalle.refresh_from_db()
        mayor = PlanDeCuentas.objects.get(cuenta_contable="110505")

        with pytest.raises(PlanDeCuentasTipoMovimientoRequeridaError):
            PlanDeCuentasService.resolver_cuenta_detalle_activa(mayor.id)
        assert PlanDeCuentasService.resolver_cuenta_detalle_activa(detalle.id)

    def test_cp8_permite_crear_subcuenta_bajo_nueva_mayor(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505()
        _post_convertir(api_client, admin, detalle.id, "Histórico")
        mayor = PlanDeCuentas.objects.get(cuenta_contable="110505")
        api_client.force_authenticate(user=admin)
        response = api_client.post(
            URL_PLAN_CUENTAS,
            payload_crear_cuenta(
                cuenta_contable="11050502",
                descripcion="Otra auxiliar",
                tipo_cuenta=TipoCuentaChoices.DETALLE,
                cuenta_padre_id=mayor.id,
            ),
            format="json",
        )
        assert response.status_code == 201
        assert response.data["data"]["cuenta_padre_id"] == mayor.id

    def test_cp12_saldo_mayor_acumula_detalle_convertido(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505()
        SaldoContableFactory(
            cuenta_contable=detalle,
            anio=2025,
            mes=3,
            saldo_anterior=Decimal("400"),
            total_debitos=Decimal("0"),
            total_creditos=Decimal("0"),
        )
        _post_convertir(api_client, admin, detalle.id, "Histórico")
        mayor = PlanDeCuentas.objects.get(cuenta_contable="110505")
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL_SALDO.format(pk=mayor.id))
        assert response.status_code == 200
        assert Decimal(response.data["data"]["saldo_total"]) == Decimal("400")

    def test_cp18_convierte_con_saldo_en_periodo_cerrado(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505()
        SaldoContableFactory(
            cuenta_contable=detalle,
            anio=2020,
            mes=12,
            saldo_anterior=Decimal("1"),
            total_debitos=Decimal("0"),
            total_creditos=Decimal("0"),
        )
        assert (
            _post_convertir(api_client, admin, detalle.id, "Histórico").status_code
            == 200
        )

    def test_cp19_auditoria_con_datos_completos(self, api_client, admin):
        _, detalle = _crear_jerarquia_110505()
        before = LogEntry.objects.count()
        response = _post_convertir(api_client, admin, detalle.id, "Histórico")
        assert response.status_code == 200
        assert LogEntry.objects.count() == before + 1
        log = LogEntry.objects.latest("id")
        extra = log.additional_data or {}
        assert extra.get("tipo") == "plan_cuentas_convertir_detalle_mayor"
        assert extra["cuenta_origen"]["codigo"] == "110505"
        assert extra["cuenta_origen"]["codigo_detalle_actual"] == "11050501"
        assert extra["cuenta_mayor"]["codigo"] == "110505"
        assert extra["cuenta_detalle"]["codigo"] == "11050501"

    def test_cp20_cuenta_padre_superior_sin_cambios(self, api_client, admin):
        padre, detalle = _crear_jerarquia_110505()
        desc_padre_antes = padre.descripcion
        id_padre_antes = padre.id
        _post_convertir(api_client, admin, detalle.id, "Histórico")
        padre.refresh_from_db()
        assert padre.id == id_padre_antes
        assert padre.descripcion == desc_padre_antes
        assert padre.cuenta_contable == "1105"
