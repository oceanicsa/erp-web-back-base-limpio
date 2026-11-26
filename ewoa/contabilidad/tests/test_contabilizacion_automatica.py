"""Tests — parametrización Contabilización automática (Utilidades)."""

from __future__ import annotations

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.common.tests.factories import TerceroFactory
from ewoa.contabilidad.errors.errores_contabilizacion_automatica import (
    ContabilizacionAutomaticaDatoRequeridoError,
    ContabilizacionAutomaticaDatosInvalidosError,
    ContabilizacionAutomaticaExistenteError,
    ContabilizacionAutomaticaNoEncontradaError,
    ContabilizacionAutomaticaPermissionError,
)
from ewoa.contabilidad.models.contabilizacion_automatica import (
    ContabilizacionAutomatica,
)
from ewoa.contabilidad.services.contabilizacion_automatica_service import (
    ContabilizacionAutomaticaService,
    buscar_por_concepto,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import AdminFactory, UserFactory

pytestmark = pytest.mark.django_db


def _deps():
    return {
        "tipo": TipoComprobanteFactory(activo=True),
        "bodega": BodegaFactory(activo=True),
        "tercero": TerceroFactory(activo=True),
    }


def _payload(deps, **overrides):
    data = {
        "concepto": "Cobro IVA pagos automáticos",
        "tipo_comprobante": deps["tipo"].id,
        "bodega": deps["bodega"].id,
        "tercero": deps["tercero"].id,
        "observaciones": "Nota de prueba",
    }
    data.update(overrides)
    return data


class TestBuscarPorConcepto:
    def test_vacio(self):
        assert buscar_por_concepto("") is None
        assert buscar_por_concepto("   ") is None

    def test_case_insensitive_y_solo_activa(self):
        deps = _deps()
        ContabilizacionAutomatica.objects.create(
            concepto="Comisión Bancaria",
            tipo_comprobante=deps["tipo"],
            bodega=deps["bodega"],
            tercero=deps["tercero"],
            activo=True,
        )
        assert buscar_por_concepto("comisión bancaria") is not None
        inactiva = ContabilizacionAutomatica.objects.create(
            concepto="Otro concepto inactivo",
            tipo_comprobante=deps["tipo"],
            bodega=deps["bodega"],
            tercero=deps["tercero"],
            activo=False,
        )
        assert buscar_por_concepto(inactiva.concepto) is None


class TestServicePermisos:
    def test_listar_sin_permiso(self):
        with pytest.raises(ContabilizacionAutomaticaPermissionError):
            ContabilizacionAutomaticaService.listar(UserFactory())

    def test_adicionar_sin_permiso(self):
        with pytest.raises(ContabilizacionAutomaticaPermissionError):
            ContabilizacionAutomaticaService.adicionar(UserFactory(), _payload(_deps()))


class TestServiceCrud:
    def test_adicionar_y_listar(self):
        admin = AdminFactory()
        deps = _deps()
        registro = ContabilizacionAutomaticaService.adicionar(admin, _payload(deps))
        assert registro.concepto == "Cobro IVA pagos automáticos"
        lista = ContabilizacionAutomaticaService.listar(admin)
        assert any(item["id"] == registro.id for item in lista)

    def test_adicionar_acepta_fk_como_objeto(self):
        admin = AdminFactory()
        deps = _deps()
        registro = ContabilizacionAutomaticaService.adicionar(
            admin,
            _payload(
                deps,
                tipo_comprobante={"id": deps["tipo"].id},
                bodega={"id": deps["bodega"].id},
                tercero={"id": deps["tercero"].id},
            ),
        )
        assert registro.tipo_comprobante_id == deps["tipo"].id

    def test_campos_requeridos(self):
        admin = AdminFactory()
        with pytest.raises(ContabilizacionAutomaticaDatoRequeridoError):
            ContabilizacionAutomaticaService.adicionar(admin, {})

    def test_concepto_vacio(self):
        admin = AdminFactory()
        with pytest.raises(ContabilizacionAutomaticaDatoRequeridoError):
            ContabilizacionAutomaticaService.adicionar(
                admin, _payload(_deps(), concepto="   ")
            )

    def test_concepto_muy_largo(self):
        admin = AdminFactory()
        with pytest.raises(ContabilizacionAutomaticaDatosInvalidosError):
            ContabilizacionAutomaticaService.adicionar(
                admin, _payload(_deps(), concepto="x" * 251)
            )

    def test_tipo_inactivo(self):
        admin = AdminFactory()
        deps = _deps()
        deps["tipo"].activo = False
        deps["tipo"].save(update_fields=["activo"])
        with pytest.raises(ContabilizacionAutomaticaDatosInvalidosError) as exc:
            ContabilizacionAutomaticaService.adicionar(admin, _payload(deps))
        assert exc.value.detail["errors"][0]["field"] == "tipo_comprobante"

    def test_bodega_inactiva(self):
        admin = AdminFactory()
        deps = _deps()
        deps["bodega"].activo = False
        deps["bodega"].save(update_fields=["activo"])
        with pytest.raises(ContabilizacionAutomaticaDatosInvalidosError) as exc:
            ContabilizacionAutomaticaService.adicionar(admin, _payload(deps))
        assert exc.value.detail["errors"][0]["field"] == "bodega"

    def test_tercero_inactivo(self):
        admin = AdminFactory()
        deps = _deps()
        deps["tercero"].activo = False
        deps["tercero"].save(update_fields=["activo"])
        with pytest.raises(ContabilizacionAutomaticaDatosInvalidosError) as exc:
            ContabilizacionAutomaticaService.adicionar(admin, _payload(deps))
        assert exc.value.detail["errors"][0]["field"] == "tercero"

    def test_ids_invalidos(self):
        admin = AdminFactory()
        with pytest.raises(ContabilizacionAutomaticaDatosInvalidosError):
            ContabilizacionAutomaticaService.adicionar(
                admin, _payload(_deps(), tipo_comprobante="abc")
            )

    def test_concepto_duplicado(self):
        admin = AdminFactory()
        deps = _deps()
        ContabilizacionAutomaticaService.adicionar(admin, _payload(deps))
        with pytest.raises(ContabilizacionAutomaticaExistenteError):
            ContabilizacionAutomaticaService.adicionar(
                admin, _payload(deps, concepto="cobro iva pagos automáticos")
            )

    def test_obtener_y_modificar(self):
        admin = AdminFactory()
        deps = _deps()
        registro = ContabilizacionAutomaticaService.adicionar(admin, _payload(deps))
        data = ContabilizacionAutomaticaService.obtener(admin, registro.id)
        assert data["concepto"] == registro.concepto
        actualizado = ContabilizacionAutomaticaService.modificar(
            admin,
            registro.id,
            {"observaciones": "Actualizado", "concepto": "Nuevo concepto"},
        )
        assert actualizado.observaciones == "Actualizado"
        assert actualizado.concepto == "Nuevo concepto"

    def test_obtener_inexistente(self):
        with pytest.raises(ContabilizacionAutomaticaNoEncontradaError):
            ContabilizacionAutomaticaService.obtener(AdminFactory(), 999999)

    def test_modificar_inexistente(self):
        with pytest.raises(ContabilizacionAutomaticaNoEncontradaError):
            ContabilizacionAutomaticaService.modificar(
                AdminFactory(), 999999, {"observaciones": "x"}
            )

    def test_modificar_concepto_duplicado(self):
        admin = AdminFactory()
        deps = _deps()
        ContabilizacionAutomaticaService.adicionar(
            admin, _payload(deps, concepto="Uno")
        )
        segundo = ContabilizacionAutomaticaService.adicionar(
            admin, _payload(deps, concepto="Dos")
        )
        with pytest.raises(ContabilizacionAutomaticaExistenteError):
            ContabilizacionAutomaticaService.modificar(
                admin, segundo.id, {"concepto": "uno"}
            )

    def test_eliminar(self):
        admin = AdminFactory()
        deps = _deps()
        registro = ContabilizacionAutomaticaService.adicionar(admin, _payload(deps))
        ContabilizacionAutomaticaService.eliminar(admin, registro.id)
        assert ContabilizacionAutomatica.objects.filter(pk=registro.id).count() == 0

    def test_eliminar_inexistente(self):
        with pytest.raises(ContabilizacionAutomaticaNoEncontradaError):
            ContabilizacionAutomaticaService.eliminar(AdminFactory(), 999999)

    def test_desactivar_deja_de_buscarse(self):
        admin = AdminFactory()
        deps = _deps()
        registro = ContabilizacionAutomaticaService.adicionar(
            admin, _payload(deps, concepto="Temporal")
        )
        ContabilizacionAutomaticaService.modificar(
            admin, registro.id, {"activo": False}
        )
        assert buscar_por_concepto("Temporal") is None


class TestApiContabilizacionAutomatica:
    def _client_admin(self):
        admin = AdminFactory()
        client = APIClient()
        client.force_authenticate(user=admin)
        return client, admin

    def test_crud_http(self):
        client, _admin = self._client_admin()
        deps = _deps()
        crear = client.post(
            "/api/contabilidad/contabilizacion-automatica/",
            _payload(deps, concepto="API Concepto"),
            format="json",
        )
        assert crear.status_code == status.HTTP_201_CREATED
        pk = crear.data["data"]["id"]

        lista = client.get("/api/contabilidad/contabilizacion-automatica/")
        assert lista.status_code == status.HTTP_200_OK
        assert any(item["id"] == pk for item in lista.data["data"])

        detalle = client.get(f"/api/contabilidad/contabilizacion-automatica/{pk}/")
        assert detalle.status_code == status.HTTP_200_OK
        assert detalle.data["data"]["concepto"] == "API Concepto"

        editar = client.put(
            f"/api/contabilidad/contabilizacion-automatica/{pk}/",
            {"observaciones": "Desde API"},
            format="json",
        )
        assert editar.status_code == status.HTTP_200_OK
        assert editar.data["data"]["observaciones"] == "Desde API"

        borrar = client.delete(f"/api/contabilidad/contabilizacion-automatica/{pk}/")
        assert borrar.status_code == status.HTTP_200_OK

    def test_sin_auth_401_o_403(self):
        client = APIClient()
        resp = client.get("/api/contabilidad/contabilizacion-automatica/")
        assert resp.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )

    def test_usuario_sin_permiso_403(self):
        client = APIClient()
        client.force_authenticate(user=UserFactory())
        resp = client.get("/api/contabilidad/contabilizacion-automatica/")
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    def test_crear_invalido_400(self):
        client, _admin = self._client_admin()
        resp = client.post(
            "/api/contabilidad/contabilizacion-automatica/",
            {"concepto": "Solo concepto"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_detalle_inexistente_404(self):
        client, _admin = self._client_admin()
        resp = client.get("/api/contabilidad/contabilizacion-automatica/999999/")
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    def test_pk_no_numerico_400(self):
        client, _admin = self._client_admin()
        resp = client.get("/api/contabilidad/contabilizacion-automatica/abc/")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_serializer_concepto_case_insensitive_duplicado(self):
        from ewoa.contabilidad.serializers.contabilizacion_automatica import (
            ContabilizacionAutomaticaSerializer,
        )

        deps = _deps()
        ContabilizacionAutomatica.objects.create(
            concepto="Comisión Bancaria",
            tipo_comprobante=deps["tipo"],
            bodega=deps["bodega"],
            tercero=deps["tercero"],
            activo=True,
        )
        serializer = ContabilizacionAutomaticaSerializer(
            data=_payload(deps, concepto="comisión bancaria")
        )
        assert not serializer.is_valid()
        assert "concepto" in serializer.errors
