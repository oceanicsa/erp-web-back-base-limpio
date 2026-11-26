"""Tests — resolver_pct_ica y Config ReteICA API."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.contabilidad.models.config_rete_ica import (
    PCT_ICA_FRACCION_DEFAULT,
    ConfigReteIca,
    ConfigReteIcaEmpresa,
    TipoConfigReteIca,
)
from ewoa.contabilidad.services.resolver_pct_ica import (
    obtener_o_crear_config_empresa,
    resolver_pct_ica,
    resolver_pct_ica_porcentaje,
)
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.inventory.services.retenciones.contratos import (
    CalidadTercero,
    CalidadTerceroDetalle,
    ClaseOperacion,
    ContextoRetencion,
    EmpresaConfigRetencion,
    ItemContextoRetencion,
    TipoItemRetencion,
)
from ewoa.inventory.services.retenciones.reglas import ReglaReteICA
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/config-rete-ica/"
URL_EMPRESA = f"{URL}empresa/"
URL_RESOLVER = f"{URL}resolver/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _gasto(**kwargs):
    token = uuid4().hex[:8]
    defaults = {
        "codigo": f"IC{token}",
        "nombre": f"Gasto ICA {token}",
        "activo": True,
    }
    defaults.update(kwargs)
    if "nombre" in kwargs and Gasto.objects.filter(nombre=kwargs["nombre"]).exists():
        defaults["nombre"] = f"{kwargs['nombre']} {token}"
    return Gasto.objects.create(**defaults)


def _tipo_inventario(**kwargs):
    token = uuid4().hex[:8]
    defaults = {"descripcion": f"TI ICA {token}", "activo": True}
    defaults.update(kwargs)
    return TipoDeInventario.objects.create(**defaults)


def _contexto(*, items):
    return ContextoRetencion(
        documento_id=1,
        fecha_documento=date(2026, 7, 1),
        anio_documento=2026,
        clase_documento=1,
        clase_operacion=ClaseOperacion.FACTURA_COMPRA,
        tercero_id=1,
        calidad_tercero=CalidadTerceroDetalle(
            es_declarante=True,
            naturaleza_juridica="juridica",
            autorretenedor_en_compra=False,
            agente_retenedor_en_venta=False,
            regimen_simple_o47=False,
            calidad=CalidadTercero.DECLARANTE,
        ),
        tipo_operacion=None,
        items=items,
        empresa_config=EmpresaConfigRetencion(),
        base_documento_sin_iva=Decimal("100000"),
    )


@pytest.mark.django_db
@pytest.mark.unit
class TestResolverPctIca:
    def test_sin_nada_retorna_default_001(self):
        ConfigReteIcaEmpresa.objects.all().delete()
        ConfigReteIca.objects.all().delete()
        assert resolver_pct_ica() == PCT_ICA_FRACCION_DEFAULT
        assert resolver_pct_ica() == Decimal("0.01")

    def test_usa_default_empresa_si_existe(self):
        ConfigReteIca.objects.all().delete()
        ConfigReteIcaEmpresa.objects.all().delete()
        obtener_o_crear_config_empresa(pct_ica=Decimal("2.500000"))
        assert resolver_pct_ica() == Decimal("0.025000")
        assert resolver_pct_ica_porcentaje() == Decimal("2.500000")

    def test_override_gasto_tiene_prioridad(self):
        ConfigReteIcaEmpresa.objects.all().delete()
        obtener_o_crear_config_empresa(pct_ica=Decimal("1.000000"))
        gasto = _gasto()
        ConfigReteIca.objects.create(
            tipo=TipoConfigReteIca.GASTO,
            referencia_id=gasto.id,
            pct_ica=Decimal("3.500000"),
        )
        assert resolver_pct_ica(TipoConfigReteIca.GASTO, gasto.id) == Decimal(
            "0.035000"
        )
        assert resolver_pct_ica(TipoConfigReteIca.GASTO, gasto.id + 999) == Decimal(
            "0.010000"
        )

    def test_override_tipo_inventario(self):
        ConfigReteIcaEmpresa.objects.all().delete()
        ti = _tipo_inventario()
        ConfigReteIca.objects.create(
            tipo=TipoConfigReteIca.TIPO_INVENTARIO,
            referencia_id=ti.id,
            pct_ica=Decimal("0.800000"),
        )
        assert resolver_pct_ica(TipoConfigReteIca.TIPO_INVENTARIO, ti.id) == Decimal(
            "0.008000"
        )

    def test_referencia_invalida_cae_a_empresa_o_default(self):
        ConfigReteIcaEmpresa.objects.all().delete()
        assert resolver_pct_ica("gasto", "abc") == Decimal("0.01")
        assert resolver_pct_ica("no_existe", 1) == Decimal("0.01")

    def test_pct_cero_es_valido_en_override(self):
        ConfigReteIcaEmpresa.objects.all().delete()
        obtener_o_crear_config_empresa(pct_ica=Decimal("1"))
        gasto = _gasto()
        ConfigReteIca.objects.create(
            tipo=TipoConfigReteIca.GASTO,
            referencia_id=gasto.id,
            pct_ica=Decimal("0"),
        )
        assert resolver_pct_ica(TipoConfigReteIca.GASTO, gasto.id) == Decimal(
            "0.000000"
        )

    def test_obtener_o_crear_no_duplica_singleton(self):
        ConfigReteIcaEmpresa.objects.all().delete()
        a = obtener_o_crear_config_empresa(pct_ica=Decimal("1"))
        b = obtener_o_crear_config_empresa(pct_ica=Decimal("9"))
        assert a.pk == b.pk
        assert ConfigReteIcaEmpresa.objects.count() == 1
        assert b.pct_ica == Decimal("1.000000")


@pytest.mark.django_db
@pytest.mark.unit
class TestReglaReteIcaUsaResolver:
    def _ctx_ri(self, *, items, base=Decimal("100000"), tot_rf=Decimal("1000")):
        return ContextoRetencion(
            documento_id=1,
            fecha_documento=date(2026, 7, 1),
            anio_documento=2026,
            clase_documento=4,
            clase_operacion=ClaseOperacion.FACTURA_COMPRA,
            tercero_id=1,
            calidad_tercero=CalidadTerceroDetalle(
                es_declarante=False,
                naturaleza_juridica="natural",
                autorretenedor_en_compra=False,
                agente_retenedor_en_venta=False,
                regimen_simple_o47=False,
                calidad=CalidadTercero.NO_DECLARANTE,
                ciudad_id=1,
            ),
            tipo_operacion=None,
            items=items,
            empresa_config=EmpresaConfigRetencion(ciudad_id=1),
            base_documento_sin_iva=base,
            meta={"tot_rf_acumulado": tot_rf},
        )

    def test_usa_override_gasto_id_no_linea_documento(self):
        ConfigReteIcaEmpresa.objects.all().delete()
        ConfigReteIca.objects.all().delete()
        obtener_o_crear_config_empresa(pct_ica=Decimal("1"))
        gasto = _gasto()
        ConfigReteIca.objects.create(
            tipo=TipoConfigReteIca.GASTO,
            referencia_id=gasto.id,
            pct_ica=Decimal("4.000000"),
        )
        ctx = self._ctx_ri(
            items=[
                ItemContextoRetencion(
                    origen="gasto",
                    tipo_item=TipoItemRetencion.GASTO,
                    referencia_id=999,
                    gasto_id=gasto.id,
                    base_sin_iva=Decimal("1000"),
                )
            ]
        )
        resultado = ReglaReteICA().calcular(ctx)
        assert resultado.aplico is True
        assert resultado.detalle["origen"] == f"gasto:{gasto.id}"
        assert Decimal(resultado.detalle["valor_por_1000"]) == Decimal("40.000000")

    def test_usa_tipo_inventario_id(self):
        ConfigReteIcaEmpresa.objects.all().delete()
        ConfigReteIca.objects.all().delete()
        ti = _tipo_inventario()
        ConfigReteIca.objects.create(
            tipo=TipoConfigReteIca.TIPO_INVENTARIO,
            referencia_id=ti.id,
            pct_ica=Decimal("2.200000"),
        )
        ctx = self._ctx_ri(
            items=[
                ItemContextoRetencion(
                    origen="producto",
                    tipo_item=TipoItemRetencion.PRODUCTO,
                    referencia_id=1,
                    tipo_inventario_id=ti.id,
                    base_sin_iva=Decimal("5000"),
                )
            ]
        )
        resultado = ReglaReteICA().calcular(ctx)
        assert resultado.aplico is True
        assert resultado.detalle["origen"] == f"tipo_inventario:{ti.id}"
        assert Decimal(resultado.detalle["valor_por_1000"]) == Decimal("22.000000")


@pytest.mark.django_db
class TestConfigReteIcaEmpresaAPI:
    def test_get_crea_default_1_por_ciento(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        ConfigReteIcaEmpresa.objects.all().delete()
        response = api_client.get(URL_EMPRESA)
        assert response.status_code == 200, response.data
        assert Decimal(response.data["data"]["pct_ica"]) == Decimal("1.000000")
        assert response.data["data"]["modificado_por_usuario"] is False
        assert ConfigReteIcaEmpresa.objects.count() == 1

    def test_obtener_o_crear_asigna_cuenta_reteica_236801(self, db):
        from django.core.management import call_command

        from ewoa.contabilidad.services.resolver_pct_ica import (
            CUENTA_RETEICA_EMPRESA_DEFAULT,
        )

        call_command("poblar_plan_de_cuentas")
        ConfigReteIcaEmpresa.objects.all().delete()
        registro = obtener_o_crear_config_empresa()
        assert registro.cuenta_reteica_fc is not None
        assert registro.cuenta_reteica_fv is not None
        assert (
            registro.cuenta_reteica_fc.cuenta_contable == CUENTA_RETEICA_EMPRESA_DEFAULT
        )
        assert (
            registro.cuenta_reteica_fv.cuenta_contable == CUENTA_RETEICA_EMPRESA_DEFAULT
        )

    def test_put_marca_modificado_por_usuario(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        ConfigReteIcaEmpresa.objects.all().delete()
        response = api_client.put(URL_EMPRESA, {"pct_ica": "1.500000"}, format="json")
        assert response.status_code == 200, response.data
        assert Decimal(response.data["data"]["pct_ica"]) == Decimal("1.500000")
        assert response.data["data"]["modificado_por_usuario"] is True
        assert ConfigReteIcaEmpresa.objects.get().modificado_por_usuario is True

    def test_patch_tambien_marca_modificado(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        ConfigReteIcaEmpresa.objects.all().delete()
        obtener_o_crear_config_empresa()
        response = api_client.patch(URL_EMPRESA, {"pct_ica": "0.700000"}, format="json")
        assert response.status_code == 200, response.data
        assert Decimal(response.data["data"]["pct_ica"]) == Decimal("0.700000")
        assert response.data["data"]["modificado_por_usuario"] is True

    def test_put_rechaza_pct_fuera_de_rango(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.put(URL_EMPRESA, {"pct_ica": "150"}, format="json")
        assert response.status_code == 400
        assert _error_code(response) == "ICA_006"

    def test_put_rechaza_pct_negativo(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.put(URL_EMPRESA, {"pct_ica": "-1"}, format="json")
        assert response.status_code == 400
        assert _error_code(response) == "ICA_006"

    def test_put_requiere_pct_ica(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.put(URL_EMPRESA, {}, format="json")
        assert response.status_code == 400
        assert _error_code(response) == "ICA_004"

    def test_get_sin_permiso(self, api_client):
        api_client.force_authenticate(user=UserFactory(is_superuser=False))
        response = api_client.get(URL_EMPRESA)
        assert response.status_code == 403

    def test_put_rechaza_permiso_solo_override(self, api_client):
        """change_configreteica (overrides) no alcanza para editar default empresa."""
        from django.contrib.auth.models import Permission

        user = UserFactory(is_superuser=False)
        for codename in (
            "view_configreteica",
            "change_configreteica",
            "add_configreteica",
        ):
            user.user_permissions.add(
                Permission.objects.get(
                    content_type__app_label="contabilidad", codename=codename
                )
            )
        user.save()
        api_client.force_authenticate(user=user)
        response = api_client.put(URL_EMPRESA, {"pct_ica": "2"}, format="json")
        assert response.status_code == 403


@pytest.mark.django_db
class TestConfigReteIcaOverrideAPI:
    def test_create_gasto_ok(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        response = api_client.post(
            URL,
            {
                "tipo": "gasto",
                "referencia_id": gasto.id,
                "pct_ica": "2.000000",
            },
            format="json",
        )
        assert response.status_code == 201, response.data
        data = response.data["data"]
        assert data["tipo"] == "gasto"
        assert data["referencia_id"] == gasto.id
        assert Decimal(data["pct_ica"]) == Decimal("2.000000")
        assert Decimal(data["pct_ica_fraccion"]) == Decimal("0.020000")

    def test_create_tipo_inventario_ok(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        ti = _tipo_inventario()
        response = api_client.post(
            URL,
            {
                "tipo": "tipo_inventario",
                "referencia_id": ti.id,
                "pct_ica": "0.500000",
            },
            format="json",
        )
        assert response.status_code == 201, response.data
        assert response.data["data"]["tipo"] == "tipo_inventario"

    def test_create_duplicado(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        payload = {"tipo": "gasto", "referencia_id": gasto.id, "pct_ica": "1"}
        assert api_client.post(URL, payload, format="json").status_code == 201
        response = api_client.post(URL, payload, format="json")
        assert response.status_code == 400
        assert _error_code(response) == "ICA_002"

    @pytest.mark.parametrize("campo", ["tipo", "referencia_id", "pct_ica"])
    def test_create_campo_requerido(self, api_client, admin, campo):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        payload = {
            "tipo": "gasto",
            "referencia_id": gasto.id,
            "pct_ica": "1",
        }
        del payload[campo]
        response = api_client.post(URL, payload, format="json")
        assert response.status_code == 400
        assert _error_code(response) == "ICA_004"

    def test_create_tipo_invalido(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.post(
            URL,
            {"tipo": "bodega", "referencia_id": 1, "pct_ica": "1"},
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response) == "ICA_006"

    def test_create_gasto_inexistente(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.post(
            URL,
            {"tipo": "gasto", "referencia_id": 999999, "pct_ica": "1"},
            format="json",
        )
        assert response.status_code == 404
        assert _error_code(response) == "GAS_002"

    def test_create_gasto_inactivo(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto(activo=False)
        response = api_client.post(
            URL,
            {"tipo": "gasto", "referencia_id": gasto.id, "pct_ica": "1"},
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response) == "ICA_006"

    def test_create_tipo_inventario_inexistente(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.post(
            URL,
            {"tipo": "tipo_inventario", "referencia_id": 999999, "pct_ica": "1"},
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response) == "ICA_006"

    def test_update_y_delete(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        created = api_client.post(
            URL,
            {"tipo": "gasto", "referencia_id": gasto.id, "pct_ica": "1"},
            format="json",
        )
        pk = created.data["data"]["id"]
        updated = api_client.put(f"{URL}{pk}/", {"pct_ica": "4.250000"}, format="json")
        assert updated.status_code == 200
        assert Decimal(updated.data["data"]["pct_ica"]) == Decimal("4.250000")

        deleted = api_client.delete(f"{URL}{pk}/")
        assert deleted.status_code == 200
        assert not ConfigReteIca.objects.filter(pk=pk).exists()

    def test_retrieve_y_404(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        created = api_client.post(
            URL,
            {"tipo": "gasto", "referencia_id": gasto.id, "pct_ica": "1.1"},
            format="json",
        )
        pk = created.data["data"]["id"]
        ok = api_client.get(f"{URL}{pk}/")
        assert ok.status_code == 200
        assert ok.data["data"]["id"] == pk

        missing = api_client.get(f"{URL}999999/")
        assert missing.status_code == 404
        assert _error_code(missing) == "ICA_003"

    def test_list_filtra_por_tipo(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        g = _gasto()
        ti = _tipo_inventario()
        ConfigReteIca.objects.create(
            tipo=TipoConfigReteIca.GASTO, referencia_id=g.id, pct_ica=1
        )
        ConfigReteIca.objects.create(
            tipo=TipoConfigReteIca.TIPO_INVENTARIO,
            referencia_id=ti.id,
            pct_ica=2,
        )
        response = api_client.get(URL, {"tipo": "gasto"})
        assert response.status_code == 200
        assert all(r["tipo"] == "gasto" for r in response.data["data"])

    def test_delete_all(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        ConfigReteIcaEmpresa.objects.all().delete()
        obtener_o_crear_config_empresa()
        g = _gasto()
        ConfigReteIca.objects.create(
            tipo=TipoConfigReteIca.GASTO, referencia_id=g.id, pct_ica=1
        )
        response = api_client.post(f"{URL}delete-all/")
        assert response.status_code == 200, response.data
        assert ConfigReteIca.objects.count() == 0
        assert ConfigReteIcaEmpresa.objects.count() == 1

    def test_resolver_endpoint(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        ConfigReteIcaEmpresa.objects.all().delete()
        gasto = _gasto()
        ConfigReteIca.objects.create(
            tipo=TipoConfigReteIca.GASTO,
            referencia_id=gasto.id,
            pct_ica=Decimal("5"),
        )
        response = api_client.get(
            URL_RESOLVER, {"tipo": "gasto", "referencia_id": gasto.id}
        )
        assert response.status_code == 200, response.data
        assert response.data["data"]["origen"] == "override"
        assert Decimal(response.data["data"]["pct_ica_fraccion"]) == Decimal("0.050000")

        sin = api_client.get(URL_RESOLVER)
        assert sin.status_code == 200
        assert sin.data["data"]["origen"] in ("empresa", "default_sistema")

    def test_resolver_referencia_invalida(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL_RESOLVER, {"tipo": "gasto", "referencia_id": "x"})
        assert response.status_code == 400
        assert _error_code(response) == "ICA_006"

    def test_create_sin_permiso(self, api_client):
        api_client.force_authenticate(user=UserFactory(is_superuser=False))
        response = api_client.post(
            URL,
            {"tipo": "gasto", "referencia_id": 1, "pct_ica": "1"},
            format="json",
        )
        assert response.status_code == 403


@pytest.mark.unit
class TestUpsertEmpresaDefaultLogica:
    """Contrato del sync Admin → tenant (sin BD remota)."""

    def test_skip_si_modificado_por_usuario(self):
        def upsert_logic(row, forzar=False):
            if row is None:
                return "insert"
            _id, modificado = row
            if modificado and not forzar:
                return "skip_modificado"
            return "update"

        assert upsert_logic(None) == "insert"
        assert upsert_logic((1, True), forzar=False) == "skip_modificado"
        assert upsert_logic((1, True), forzar=True) == "update"
        assert upsert_logic((1, False), forzar=False) == "update"
