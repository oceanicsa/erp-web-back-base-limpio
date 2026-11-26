"""Pruebas para alertas de stock crítico (HU-INV-001)."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.inventory.models.alerta_inventario import AlertaInventarioEstado
from ewoa.inventory.services.alerta_inventario_service import AlertaInventarioService
from ewoa.inventory.tests.factories import BodegaFactory, ProductoFactory
from ewoa.users.tests.factories import UserFactory


@pytest.fixture
def alerta_inventario_activa(db):
    ConfiguracionGeneralFactory(
        configuracion="alerta_inventario_activa",
        valor_booleano=True,
    )
    ConfiguracionGeneralFactory(
        configuracion="alerta_inventario_umbral",
        valor_numero=10,
    )
    ConfiguracionGeneralFactory(
        configuracion="alerta_inventario_limite_avisos",
        valor_numero=1,
    )


@pytest.mark.django_db
class TestAlertaInventarioService:
    def test_feature_off_no_marca_bajo_umbral(self):
        producto = ProductoFactory(activo=True, maneja_existencias=True)
        user = UserFactory()
        fila = {
            "id": producto.id,
            "activo": True,
            "maneja_existencias": True,
            "saldo_bodega_usuario": 5,
        }

        AlertaInventarioService.enriquecer_listado(user, [fila])

        assert fila["bajo_umbral"] is False

    def test_enriquecer_listado_marca_bajo_umbral(self, alerta_inventario_activa):
        bodega = BodegaFactory(activo=True)
        user = UserFactory(bodega=bodega)
        producto = ProductoFactory(activo=True, maneja_existencias=True)
        fila = {
            "id": producto.id,
            "activo": True,
            "maneja_existencias": True,
            "saldo_bodega_usuario": 8,
        }

        AlertaInventarioService.enriquecer_listado(user, [fila])

        assert fila["bajo_umbral"] is True

    @patch(
        "ewoa.inventory.services.producto_saldo_listado_service.ProductoSaldoListadoService._calcular_saldo",
        return_value=8.0,
    )
    def test_evaluar_dashboard_notifica_solo_en_transicion(
        self,
        _mock_saldo,
        alerta_inventario_activa,
    ):
        bodega = BodegaFactory(activo=True)
        user = UserFactory(bodega=bodega)
        producto = ProductoFactory(
            activo=True,
            maneja_existencias=True,
            codigo="P001",
            descripcion="Producto prueba",
        )

        primera = AlertaInventarioService.evaluar_dashboard(user)
        assert len(primera["alertas_nuevas"]) == 1
        assert primera["alertas_nuevas"][0]["id"] == producto.id
        assert primera["hay_alertas"] is True

        segunda = AlertaInventarioService.evaluar_dashboard(user)
        assert segunda["alertas_nuevas"] == []
        assert len(segunda["productos_bajo_umbral"]) == 1

    @patch(
        "ewoa.inventory.services.producto_saldo_listado_service.ProductoSaldoListadoService._calcular_saldo",
    )
    def test_evaluar_dashboard_mantiene_contador_al_recuperar_saldo(
        self,
        mock_saldo,
        alerta_inventario_activa,
    ):
        bodega = BodegaFactory(activo=True)
        user = UserFactory(bodega=bodega)
        producto = ProductoFactory(activo=True, maneja_existencias=True)
        secuencia = iter([8.0, 8.0, 15.0, 8.0])

        def _saldo(producto_id, bodega_id):
            if producto_id == producto.id:
                return next(secuencia)
            return 100.0

        mock_saldo.side_effect = _saldo
        AlertaInventarioService.evaluar_dashboard(user)
        AlertaInventarioService.evaluar_dashboard(user)

        estado = AlertaInventarioEstado.objects.get(producto=producto)
        assert estado.contador_avisos == 1
        assert estado.estaba_bajo_umbral is True

        AlertaInventarioService.evaluar_dashboard(user)

        estado.refresh_from_db()
        assert estado.contador_avisos == 1
        assert estado.estaba_bajo_umbral is False

        cuarta = AlertaInventarioService.evaluar_dashboard(user)
        assert cuarta["alertas_nuevas"] == []
