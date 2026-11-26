"""API — CRUD parametrización gasto / retención / cuentas."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    ConceptoRetencionFactory,
    GastoRetencionCuentaContableFactory,
    PlanDeCuentasFactory,
)
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.tests.factories import DocumentoFactory, GastoFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/gasto-retencion-cuenta-contable/"
URL_CATALOGO = f"{URL}catalogo/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _cuenta_detalle(**kwargs):
    defaults = {
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "activo": True,
        "cuenta_contable": f"23{uuid4().hex[:6]}",
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


def _gasto(**kwargs):
    token = uuid4().hex[:8]
    defaults = {
        "codigo": f"GR{token}",
        "nombre": f"Gasto ret {token}",
        "activo": True,
    }
    defaults.update(kwargs)
    # Evitar colisión con unique de nombre si el test fuerza un nombre fijo.
    if "nombre" in kwargs and Gasto.objects.filter(nombre=kwargs["nombre"]).exists():
        defaults["nombre"] = f"{kwargs['nombre']} {token}"
    return GastoFactory(**defaults)


def _cuentas_payload(c=None) -> dict:
    if c is None:
        c = _cuenta_detalle()
    return {
        "cuenta_retefuente_declarante": c.id if hasattr(c, "id") else c,
        "cuenta_retefuente_no_declarante": c.id if hasattr(c, "id") else c,
        "cuenta_reteica_declarante": c.id if hasattr(c, "id") else c,
        "cuenta_reteica_no_declarante": c.id if hasattr(c, "id") else c,
    }


def _payload(gasto_id: int, concepto_id: int, cuentas: dict | None = None) -> dict:
    return {
        "gasto": gasto_id,
        "concepto_retencion": concepto_id,
        **(cuentas or _cuentas_payload()),
    }


@pytest.mark.django_db
class TestGastoRetencionCuentaContableCRUD:
    def test_create_ok(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        concepto = ConceptoRetencionFactory()
        c1 = _cuenta_detalle(descripcion="RF decl")
        c2 = _cuenta_detalle(descripcion="RF no decl")
        c3 = _cuenta_detalle(descripcion="RI decl")
        c4 = _cuenta_detalle(descripcion="RI no decl")
        cuentas = {
            "cuenta_retefuente_declarante": c1.id,
            "cuenta_retefuente_no_declarante": c2.id,
            "cuenta_reteica_declarante": c3.id,
            "cuenta_reteica_no_declarante": c4.id,
        }

        response = api_client.post(
            URL, _payload(gasto.id, concepto.id, cuentas), format="json"
        )

        assert response.status_code == 201, response.data
        data = response.data["data"]
        assert data["gasto"] == gasto.id
        assert data["concepto_retencion"] == concepto.id
        assert data["pct_declarante"] == str(concepto.pct_declarante)
        assert data["pct_no_declarante"] == str(concepto.pct_no_declarante)
        assert Decimal(data["valor_base_uvt"]) == concepto.valor_base_uvt
        assert data["cuenta_retefuente_declarante"] == c1.id
        assert data["cuenta_retefuente_declarante_cod"]
        assert data["tiene_regla"] is True
        assert data["estado_configuracion"] == "CONFIGURADO"
        assert GastoRetencionCuentaContable.objects.filter(gasto=gasto).count() == 1

    def test_create_solo_retefuente_asigna_reteica_236801(self, api_client, admin):
        from django.core.management import call_command

        from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas

        call_command("poblar_plan_de_cuentas")
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        concepto = ConceptoRetencionFactory()
        c_rf_decl = _cuenta_detalle(descripcion="RF decl")
        c_rf_no_decl = _cuenta_detalle(descripcion="RF no decl")
        cuenta_reteica = PlanDeCuentas.objects.get(cuenta_contable="236801")

        response = api_client.post(
            URL,
            {
                "gasto": gasto.id,
                "concepto_retencion": concepto.id,
                "cuenta_retefuente_declarante": c_rf_decl.id,
                "cuenta_retefuente_no_declarante": c_rf_no_decl.id,
            },
            format="json",
        )

        assert response.status_code == 201, response.data
        data = response.data["data"]
        assert data["cuenta_reteica_declarante"] == cuenta_reteica.id
        assert data["cuenta_reteica_no_declarante"] == cuenta_reteica.id

    @pytest.mark.parametrize(
        "campo",
        [
            "gasto",
            "concepto_retencion",
            "cuenta_retefuente_declarante",
            "cuenta_retefuente_no_declarante",
        ],
    )
    def test_create_rechaza_campo_requerido(self, api_client, admin, campo):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        concepto = ConceptoRetencionFactory()
        payload = _payload(gasto.id, concepto.id)
        del payload[campo]
        response = api_client.post(URL, payload, format="json")
        assert response.status_code == 400
        assert _error_code(response) == "GASRETE_004"
        assert response.data["errors"][0]["field"] == campo

    def test_create_sin_concepto_rechaza(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        c = _cuenta_detalle()
        response = api_client.post(
            URL,
            {
                "gasto": gasto.id,
                **_cuentas_payload(c),
            },
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response) == "GASRETE_004"
        assert response.data["errors"][0]["field"] == "concepto_retencion"

    def test_create_rechaza_concepto_inexistente(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.post(URL, _payload(_gasto().id, 999999), format="json")
        assert response.status_code == 400
        assert _error_code(response) == "GASRETE_006"
        assert response.data["errors"][0]["field"] == "concepto_retencion"

    def test_create_rechaza_duplicado(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        concepto = ConceptoRetencionFactory()
        payload = _payload(gasto.id, concepto.id)
        assert api_client.post(URL, payload, format="json").status_code == 201
        response = api_client.post(URL, payload, format="json")
        assert response.status_code == 400
        assert _error_code(response) == "GASRETE_002"

    def test_create_rechaza_gasto_inexistente(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.post(
            URL, _payload(999999, ConceptoRetencionFactory().id), format="json"
        )
        assert response.status_code == 404
        assert _error_code(response) == "GAS_002"

    def test_create_rechaza_gasto_inactivo(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto(activo=False)
        response = api_client.post(
            URL,
            _payload(gasto.id, ConceptoRetencionFactory().id),
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response) == "GASRETE_006"

    def test_create_rechaza_cuenta_mayor(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        concepto = ConceptoRetencionFactory()
        mayor = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            activo=True,
        )
        detalle = _cuenta_detalle()
        response = api_client.post(
            URL,
            {
                "gasto": gasto.id,
                "concepto_retencion": concepto.id,
                "cuenta_retefuente_declarante": mayor.id,
                "cuenta_retefuente_no_declarante": detalle.id,
                "cuenta_reteica_declarante": detalle.id,
                "cuenta_reteica_no_declarante": detalle.id,
            },
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response).startswith("PUC_")

    def test_create_rechaza_cuenta_inactiva(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        inactiva = _cuenta_detalle(activo=False)
        detalle = _cuenta_detalle()
        response = api_client.post(
            URL,
            {
                "gasto": _gasto().id,
                "concepto_retencion": ConceptoRetencionFactory().id,
                "cuenta_retefuente_declarante": inactiva.id,
                "cuenta_retefuente_no_declarante": detalle.id,
                "cuenta_reteica_declarante": detalle.id,
                "cuenta_reteica_no_declarante": detalle.id,
            },
            format="json",
        )
        assert response.status_code == 400
        assert _error_code(response).startswith("PUC_")

    def test_update_cambia_concepto_y_tarifas(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        gasto = _gasto()
        concepto_a = ConceptoRetencionFactory(pct_declarante=Decimal("1.0000"))
        concepto_b = ConceptoRetencionFactory(pct_declarante=Decimal("4.5000"))
        created = api_client.post(URL, _payload(gasto.id, concepto_a.id), format="json")
        assert created.status_code == 201, created.data
        registro_id = created.data["data"]["id"]

        response = api_client.put(
            f"{URL}{registro_id}/",
            {"concepto_retencion": concepto_b.id},
            format="json",
        )
        assert response.status_code == 200, response.data
        assert response.data["data"]["concepto_retencion"] == concepto_b.id
        assert response.data["data"]["pct_declarante"] == str(concepto_b.pct_declarante)

    def test_update_cambia_cuentas(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        reg = GastoRetencionCuentaContableFactory()
        nueva = _cuenta_detalle()
        response = api_client.put(
            f"{URL}{reg.id}/",
            {
                "cuenta_retefuente_declarante": nueva.id,
                "cuenta_retefuente_no_declarante": nueva.id,
                "cuenta_reteica_declarante": nueva.id,
                "cuenta_reteica_no_declarante": nueva.id,
            },
            format="json",
        )
        assert response.status_code == 200, response.data
        reg.refresh_from_db()
        assert reg.cuenta_retefuente_declarante_id == nueva.id

    def test_retrieve_y_list(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        reg = GastoRetencionCuentaContableFactory()
        detail = api_client.get(f"{URL}{reg.id}/")
        assert detail.status_code == 200
        assert detail.data["data"]["id"] == reg.id
        assert detail.data["data"]["concepto_retencion"] == reg.concepto_retencion_id

        listing = api_client.get(URL)
        assert listing.status_code == 200
        assert any(row["id"] == reg.id for row in listing.data["data"])

    def test_retrieve_no_encontrado(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(f"{URL}999999/")
        assert response.status_code == 404
        assert _error_code(response) == "GASRETE_003"

    def test_delete_ok(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        reg = GastoRetencionCuentaContableFactory()
        response = api_client.delete(f"{URL}{reg.id}/")
        assert response.status_code == 200
        assert not GastoRetencionCuentaContable.objects.filter(pk=reg.id).exists()

    def test_delete_en_uso_con_documento_gasto(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        reg = GastoRetencionCuentaContableFactory()
        GastoDocumento.objects.create(
            documento=DocumentoFactory(),
            gasto=reg.gasto,
            valor_base=Decimal("100000"),
        )
        response = api_client.delete(f"{URL}{reg.id}/")
        assert response.status_code == 400
        assert _error_code(response) == "GASRETE_005"
        assert GastoRetencionCuentaContable.objects.filter(pk=reg.id).exists()

    def test_delete_all(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        GastoRetencionCuentaContableFactory()
        GastoRetencionCuentaContableFactory()
        response = api_client.post(f"{URL}delete-all/")
        assert response.status_code == 200, response.data
        assert response.data["data"]["eliminados"] == 2
        assert GastoRetencionCuentaContable.objects.count() == 0

    def test_sin_permiso_consulta(self, api_client):
        user = UserFactory(is_superuser=False)
        api_client.force_authenticate(user=user)
        response = api_client.get(URL)
        assert response.status_code == 403
        assert _error_code(response) == "GASRETE_001"

    def test_sin_permiso_eliminar(self, api_client):
        from django.contrib.auth.models import Permission

        reg = GastoRetencionCuentaContableFactory()
        user = UserFactory(is_superuser=False)
        user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="contabilidad",
                codename="view_gastoretencioncuentacontable",
            )
        )
        user.save()
        api_client.force_authenticate(user=user)
        response = api_client.delete(f"{URL}{reg.id}/")
        assert response.status_code == 403
        assert _error_code(response) == "GASRETE_001"
        assert GastoRetencionCuentaContable.objects.filter(pk=reg.id).exists()


@pytest.mark.django_db
class TestGastoRetencionCatalogo:
    def test_catalogo_incluye_pendientes_sin_romper(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        g1 = _gasto(nombre="Honorarios")
        g2 = _gasto(nombre="Arrendamiento")
        concepto = ConceptoRetencionFactory()
        assert (
            api_client.post(
                URL, _payload(g1.id, concepto.id), format="json"
            ).status_code
            == 201
        )

        response = api_client.get(URL_CATALOGO)
        assert response.status_code == 200, response.data
        filas = {f["gasto_id"]: f for f in response.data["data"]}
        assert filas[g1.id]["tiene_regla"] is True
        assert filas[g1.id]["concepto_retencion"] == concepto.id
        assert filas[g1.id]["pct_declarante"] == str(concepto.pct_declarante)
        assert filas[g2.id]["tiene_regla"] is False
        assert filas[g2.id]["concepto_retencion"] is None
        assert filas[g2.id]["estado_configuracion"] == "PENDIENTE"

    def test_catalogo_filtra_pendientes(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        con = GastoRetencionCuentaContableFactory()
        sin = _gasto()
        response = api_client.get(URL_CATALOGO, {"estado_configuracion": "PENDIENTE"})
        assert response.status_code == 200
        ids = {f["gasto_id"] for f in response.data["data"]}
        assert sin.id in ids
        assert con.gasto_id not in ids

    def test_catalogo_filtra_tiene_regla(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        con = GastoRetencionCuentaContableFactory()
        _gasto()
        response = api_client.get(URL_CATALOGO, {"tiene_regla": "true"})
        assert response.status_code == 200
        assert all(f["tiene_regla"] for f in response.data["data"])
        assert any(f["gasto_id"] == con.gasto_id for f in response.data["data"])

    def test_catalogo_search(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        token = uuid4().hex[:6]
        gasto = _gasto(codigo=f"SRCH{token}", nombre=f"Buscable {token}")
        response = api_client.get(URL_CATALOGO, {"search": token})
        assert response.status_code == 200
        ids = {f["gasto_id"] for f in response.data["data"]}
        assert gasto.id in ids
