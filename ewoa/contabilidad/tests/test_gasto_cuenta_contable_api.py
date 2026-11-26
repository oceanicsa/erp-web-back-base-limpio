"""
API — CRUD parametrización gasto / cuentas contables (HU-04).
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from ewoa.contabilidad.models.gasto_cuenta_contable import (
    GastoCuentaContable,
    GastoImpuestoConsumoCuentaContable,
    GastoImpuestoIbuaCuentaContable,
    GastoImpuestoIcuiCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/gasto-cuenta-contable/"
URL_CATALOGO = f"{URL}catalogo/"
URL_INC = f"{URL}impuesto-consumo/"
URL_ICUI = f"{URL}impuesto-icui/"
URL_IBUA = f"{URL}impuesto-ibua/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _cuenta_detalle(**kwargs):
    defaults = {
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "activo": True,
        "cuenta_contable": f"51{uuid4().hex[:6]}",
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


def _gasto(**kwargs):
    token = uuid4().hex[:8]
    defaults = {
        "codigo": f"GX{token}",
        "nombre": f"Gasto API {token}",
        "activo": True,
    }
    defaults.update(kwargs)
    return Gasto.objects.create(**defaults)


@pytest.mark.django_db
class TestGastoCuentaContableCRUD:
    def test_create_ok(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        cuenta_g = _cuenta_detalle(descripcion="Arrendamientos")
        cuenta_iva = _cuenta_detalle(descripcion="IVA descontable")
        cuenta_ctp = _cuenta_detalle(descripcion="CxP gastos")

        response = api_client.post(
            URL,
            {
                "gasto": gasto.id,
                "cuenta_contable_gasto": cuenta_g.id,
                "cuenta_contable_iva": cuenta_iva.id,
                "cuenta_contable_contrapartida": cuenta_ctp.id,
            },
            format="json",
        )

        assert response.status_code == 201, response.data
        data = response.data["data"]
        assert data["gasto"] == gasto.id
        assert data["gasto_codigo"] == gasto.codigo
        assert data["cuenta_contable_gasto"] == cuenta_g.id
        assert data["cuenta_contable_iva"] == cuenta_iva.id
        assert data["cuenta_contable_contrapartida"] == cuenta_ctp.id
        assert data["tiene_regla"] is True
        assert data["estado_configuracion"] == "CONFIGURADO"
        assert GastoCuentaContable.objects.filter(gasto=gasto).count() == 1

    def test_create_sin_iva_ok(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        cuenta_g = _cuenta_detalle()

        response = api_client.post(
            URL,
            {"gasto": gasto.id, "cuenta_contable_gasto": cuenta_g.id},
            format="json",
        )
        assert response.status_code == 201, response.data
        assert response.data["data"]["cuenta_contable_iva"] is None

    @pytest.mark.parametrize("campo", ["gasto", "cuenta_contable_gasto"])
    def test_create_rechaza_campo_requerido(self, api_client, admin, campo):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        cuenta_g = _cuenta_detalle()
        payload = {"gasto": gasto.id, "cuenta_contable_gasto": cuenta_g.id}
        del payload[campo]
        response = api_client.post(URL, payload, format="json")
        assert response.status_code == 400
        assert _error_code(response) == "GASPUC_004"
        assert response.data["errors"][0]["field"] == campo

    def test_create_rechaza_duplicado(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        cuenta_g = _cuenta_detalle()
        GastoCuentaContable.objects.create(gasto=gasto, cuenta_contable_gasto=cuenta_g)
        response = api_client.post(
            URL,
            {"gasto": gasto.id, "cuenta_contable_gasto": cuenta_g.id},
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response) == "GASPUC_002"

    def test_create_rechaza_gasto_inexistente(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.post(
            URL,
            {"gasto": 999999, "cuenta_contable_gasto": _cuenta_detalle().id},
            format="json",
        )
        assert response.status_code == 404
        assert _error_code(response) == "GAS_002"

    def test_create_rechaza_gasto_inactivo(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto(activo=False)
        response = api_client.post(
            URL,
            {"gasto": gasto.id, "cuenta_contable_gasto": _cuenta_detalle().id},
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response) == "GASPUC_006"

    def test_create_rechaza_cuenta_mayor(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        cuenta_mayor = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            activo=True,
        )
        response = api_client.post(
            URL,
            {"gasto": gasto.id, "cuenta_contable_gasto": cuenta_mayor.id},
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response).startswith("PUC_")

    def test_update_cambia_cuentas(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        reg = GastoCuentaContable.objects.create(
            gasto=gasto,
            cuenta_contable_gasto=_cuenta_detalle(),
            cuenta_contable_iva=_cuenta_detalle(),
        )
        nueva_g = _cuenta_detalle()
        nueva_iva = _cuenta_detalle()
        response = api_client.put(
            f"{URL}{reg.id}/",
            {
                "cuenta_contable_gasto": nueva_g.id,
                "cuenta_contable_iva": nueva_iva.id,
            },
            format="json",
        )
        assert response.status_code == 200, response.data
        reg.refresh_from_db()
        assert reg.cuenta_contable_gasto_id == nueva_g.id
        assert reg.cuenta_contable_iva_id == nueva_iva.id

    def test_update_limpia_iva(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        reg = GastoCuentaContable.objects.create(
            gasto=gasto,
            cuenta_contable_gasto=_cuenta_detalle(),
            cuenta_contable_iva=_cuenta_detalle(),
        )
        response = api_client.patch(
            f"{URL}{reg.id}/",
            {"cuenta_contable_iva": None},
            format="json",
        )
        assert response.status_code == 200, response.data
        reg.refresh_from_db()
        assert reg.cuenta_contable_iva_id is None

    def test_retrieve_y_list(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        reg = GastoCuentaContable.objects.create(
            gasto=gasto, cuenta_contable_gasto=_cuenta_detalle()
        )
        detail = api_client.get(f"{URL}{reg.id}/")
        assert detail.status_code == 200
        assert detail.data["data"]["id"] == reg.id

        listing = api_client.get(URL)
        assert listing.status_code == 200
        assert any(row["id"] == reg.id for row in listing.data["data"])

    def test_delete_ok(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        reg = GastoCuentaContable.objects.create(
            gasto=gasto, cuenta_contable_gasto=_cuenta_detalle()
        )
        response = api_client.delete(f"{URL}{reg.id}/")
        assert response.status_code == 200
        assert not GastoCuentaContable.objects.filter(pk=reg.id).exists()

    def test_delete_all(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoCuentaContable.objects.create(
            gasto=_gasto(), cuenta_contable_gasto=_cuenta_detalle()
        )
        GastoCuentaContable.objects.create(
            gasto=_gasto(), cuenta_contable_gasto=_cuenta_detalle()
        )
        response = api_client.post(f"{URL}delete-all/")
        assert response.status_code == 200, response.data
        assert GastoCuentaContable.objects.count() == 0

    def test_sin_permiso_consulta(self, api_client):
        user = UserFactory(is_superuser=False)
        api_client.force_authenticate(user=user)
        response = api_client.get(URL)
        assert response.status_code == 403
        assert _error_code(response) == "GASPUC_001"


@pytest.mark.django_db
class TestGastoCatalogoSemaforo:
    def test_catalogo_muestra_pendiente_y_configurado(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        cat = CategoriaGasto.objects.create(
            codigo=f"C{uuid4().hex[:4]}",
            nombre=f"Cat {uuid4().hex[:4]}",
            activo=True,
        )
        con_regla = _gasto(nombre=f"Con regla {uuid4().hex[:4]}", categoria=cat)
        sin_regla = _gasto(nombre=f"Sin regla {uuid4().hex[:4]}", categoria=cat)
        GastoCuentaContable.objects.create(
            gasto=con_regla,
            cuenta_contable_gasto=_cuenta_detalle(),
            cuenta_contable_contrapartida=_cuenta_detalle(),
        )

        response = api_client.get(URL_CATALOGO)
        assert response.status_code == 200, response.data
        filas = {f["gasto_id"]: f for f in response.data["data"]}
        assert filas[con_regla.id]["tiene_regla"] is True
        assert filas[con_regla.id]["estado_configuracion"] == "CONFIGURADO"
        assert filas[sin_regla.id]["tiene_regla"] is False
        assert filas[sin_regla.id]["estado_configuracion"] == "PENDIENTE"
        assert filas[sin_regla.id]["categoria_nombre"] == cat.nombre

    def test_catalogo_filtra_pendientes(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        con_regla = _gasto()
        sin_regla = _gasto()
        GastoCuentaContable.objects.create(
            gasto=con_regla,
            cuenta_contable_gasto=_cuenta_detalle(),
            cuenta_contable_contrapartida=_cuenta_detalle(),
        )
        response = api_client.get(URL_CATALOGO, {"estado_configuracion": "PENDIENTE"})
        assert response.status_code == 200
        ids = {f["gasto_id"] for f in response.data["data"]}
        assert sin_regla.id in ids
        assert con_regla.id not in ids

    def test_catalogo_filtra_tiene_regla(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        con_regla = _gasto()
        _gasto()
        GastoCuentaContable.objects.create(
            gasto=con_regla,
            cuenta_contable_gasto=_cuenta_detalle(),
            cuenta_contable_contrapartida=_cuenta_detalle(),
        )
        response = api_client.get(URL_CATALOGO, {"tiene_regla": "true"})
        assert response.status_code == 200
        assert all(f["tiene_regla"] for f in response.data["data"])
        assert any(f["gasto_id"] == con_regla.id for f in response.data["data"])

    def test_catalogo_search(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        token = uuid4().hex[:6]
        gasto = _gasto(codigo=f"SRCH{token}", nombre=f"Buscable {token}")
        response = api_client.get(URL_CATALOGO, {"search": token})
        assert response.status_code == 200
        ids = {f["gasto_id"] for f in response.data["data"]}
        assert gasto.id in ids


@pytest.mark.django_db
class TestGastoImpuestoConsumoGlobal:
    def test_get_sin_configurar_404(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoImpuestoConsumoCuentaContable.objects.all().delete()
        response = api_client.get(URL_INC)
        assert response.status_code == 404
        assert _error_code(response) == "GASPUC_007"

    def test_put_crea_y_actualiza_singleton(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoImpuestoConsumoCuentaContable.objects.all().delete()
        cuenta_a = _cuenta_detalle(descripcion="INC A")
        cuenta_b = _cuenta_detalle(descripcion="INC B")

        create = api_client.put(
            URL_INC, {"cuenta_contable": cuenta_a.id}, format="json"
        )
        assert create.status_code == 200, create.data
        assert create.data["data"]["cuenta_contable"] == cuenta_a.id
        assert GastoImpuestoConsumoCuentaContable.objects.count() == 1

        update = api_client.put(
            URL_INC, {"cuenta_contable": cuenta_b.id}, format="json"
        )
        assert update.status_code == 200, update.data
        assert update.data["data"]["cuenta_contable"] == cuenta_b.id
        assert GastoImpuestoConsumoCuentaContable.objects.count() == 1

    def test_delete_limpia_global(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoImpuestoConsumoCuentaContable.objects.create(
            cuenta_contable=_cuenta_detalle()
        )
        response = api_client.delete(URL_INC)
        assert response.status_code == 200
        assert GastoImpuestoConsumoCuentaContable.objects.count() == 0

    def test_put_requiere_cuenta(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.put(URL_INC, {}, format="json")
        assert response.status_code == 400
        assert _error_code(response) == "GASPUC_004"


@pytest.mark.django_db
class TestGastoImpuestoIcuiGlobal:
    def test_get_sin_configurar_404(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoImpuestoIcuiCuentaContable.objects.all().delete()
        response = api_client.get(URL_ICUI)
        assert response.status_code == 404
        assert _error_code(response) == "GASPUC_008"

    def test_put_crea_y_actualiza_singleton(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoImpuestoIcuiCuentaContable.objects.all().delete()
        cuenta_a = _cuenta_detalle(descripcion="ICUI A")
        cuenta_b = _cuenta_detalle(descripcion="ICUI B")

        create = api_client.put(
            URL_ICUI, {"cuenta_contable": cuenta_a.id}, format="json"
        )
        assert create.status_code == 200, create.data
        assert create.data["data"]["cuenta_contable"] == cuenta_a.id
        assert GastoImpuestoIcuiCuentaContable.objects.count() == 1

        update = api_client.put(
            URL_ICUI, {"cuenta_contable": cuenta_b.id}, format="json"
        )
        assert update.status_code == 200, update.data
        assert update.data["data"]["cuenta_contable"] == cuenta_b.id
        assert GastoImpuestoIcuiCuentaContable.objects.count() == 1

    def test_delete_limpia_global(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoImpuestoIcuiCuentaContable.objects.create(
            cuenta_contable=_cuenta_detalle()
        )
        response = api_client.delete(URL_ICUI)
        assert response.status_code == 200
        assert GastoImpuestoIcuiCuentaContable.objects.count() == 0


@pytest.mark.django_db
class TestGastoImpuestoIbuaGlobal:
    def test_get_sin_configurar_404(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoImpuestoIbuaCuentaContable.objects.all().delete()
        response = api_client.get(URL_IBUA)
        assert response.status_code == 404
        assert _error_code(response) == "GASPUC_009"

    def test_put_crea_y_actualiza_singleton(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoImpuestoIbuaCuentaContable.objects.all().delete()
        cuenta_a = _cuenta_detalle(descripcion="IBUA A")
        cuenta_b = _cuenta_detalle(descripcion="IBUA B")

        create = api_client.put(
            URL_IBUA, {"cuenta_contable": cuenta_a.id}, format="json"
        )
        assert create.status_code == 200, create.data
        assert create.data["data"]["cuenta_contable"] == cuenta_a.id
        assert GastoImpuestoIbuaCuentaContable.objects.count() == 1

        update = api_client.put(
            URL_IBUA, {"cuenta_contable": cuenta_b.id}, format="json"
        )
        assert update.status_code == 200, update.data
        assert update.data["data"]["cuenta_contable"] == cuenta_b.id
        assert GastoImpuestoIbuaCuentaContable.objects.count() == 1

    def test_delete_limpia_global(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoImpuestoIbuaCuentaContable.objects.create(
            cuenta_contable=_cuenta_detalle()
        )
        response = api_client.delete(URL_IBUA)
        assert response.status_code == 200
        assert GastoImpuestoIbuaCuentaContable.objects.count() == 0
