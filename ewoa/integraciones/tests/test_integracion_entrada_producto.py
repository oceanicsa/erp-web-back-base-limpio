"""
Entrada productos — mismo contrato que POST /api/inventario/productos/.
"""

# pylint: disable=protected-access

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.core.tests.factories import TipoDeInventarioFactory, UnidadDeMedidaFactory
from ewoa.inventory.models.tipo_inventario import TipoInventarioClasificacionChoices
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.services.integracion_entrada_producto_payload import (
    normalizar_payload_producto_entrada,
)
from ewoa.integraciones.services.integracion_entrada_producto_service import (
    IntegracionEntradaProductoService,
)
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.tests.factories import DianTarifaIvaFactory

User = get_user_model()
pytestmark = pytest.mark.django_db


def _usuario_crear():
    user = User.objects.create_user(
        username="int_prod_user",
        email="int_prod@test.com",
        password="testpass123",
    )
    perms = Permission.objects.filter(
        codename__in=["add_producto", "view_producto"],
        content_type__app_label="inventory",
    )
    user.user_permissions.set(perms)
    return user


def _payload_api_minimo(codigo: str, tarifa_iva_id: int) -> dict:
    return {
        "codigo": codigo,
        "descripcion": "Producto integración prueba",
        "activo": True,
        "maneja_existencias": True,
        "usar_en_facturacion": True,
        "tarifa_iva": tarifa_iva_id,
    }


def test_normalizar_tarifa_iva_19_como_porcentaje_si_no_hay_id_19():
    """Postman/QA suele enviar tarifa_iva: 19 (%) en lugar del id catálogo."""
    iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
    out = normalizar_payload_producto_entrada(
        {"codigo": "B", "tarifa_iva": 19},
        db_alias="default",
    )
    assert out["tarifa_iva"] == iva.id


def test_normalizar_tipo_inventario_texto_mercancia():
    tipo = TipoDeInventarioFactory(
        descripcion="Mercancía",
        tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA,
    )
    out = normalizar_payload_producto_entrada(
        {"codigo": "X", "tipo_inventario": "  MERCANCIA  "},
        db_alias="default",
    )
    assert out["tipo_inventario"] == tipo.id


def test_normalizar_grupo_por_texto_sin_importar_mayusculas():
    from ewoa.inventory.tests.factories import GrupoFactory

    grupo = GrupoFactory(descripcion="Ferretería")
    out = normalizar_payload_producto_entrada(
        {"codigo": "G1", "grupo": "ferretería"},
        db_alias="default",
    )
    assert out["grupo"] == grupo.id


def test_normalizar_tipo_inventario_enum_producto():
    tipo = TipoDeInventarioFactory(
        descripcion="Mercancía venta",
        tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA,
    )
    out = normalizar_payload_producto_entrada(
        {"codigo": "Y", "tipo_inventario": "producto"},
        db_alias="default",
    )
    assert out["tipo_inventario"] == tipo.id


def test_normalizar_porcentaje_iva_a_tarifa_id():
    UnidadDeMedidaFactory(codigo="UND", descripcion="Unidad")
    iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
    out = normalizar_payload_producto_entrada(
        {"codigo": "A", "porcentaje_iva": "19"},
        db_alias="default",
    )
    assert out["tarifa_iva"] == iva.id


def test_aplicar_uno_crea_con_mismo_payload_que_api():
    UnidadDeMedidaFactory(codigo="UND", descripcion="Unidad")
    iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
    user = _usuario_crear()
    pid = IntegracionEntradaProductoService._aplicar_uno(
        user=user,
        raw=_payload_api_minimo("INT-PROD-001", iva.id),
        db_alias="default",
    )
    producto = Producto.objects.get(pk=pid)
    assert producto.codigo == "INT-PROD-001"
    assert producto.tarifa_iva_id == iva.id


def test_aplicar_uno_rechaza_sin_tarifa_iva_ni_porcentaje():
    UnidadDeMedidaFactory(codigo="UND", descripcion="Unidad")
    user = _usuario_crear()
    with pytest.raises(IntegracionNegocioError) as exc:
        IntegracionEntradaProductoService._aplicar_uno(
            user=user,
            raw={
                "codigo": "SIN-IVA",
                "descripcion": "x",
                "activo": True,
                "maneja_existencias": True,
                "usar_en_facturacion": True,
            },
            db_alias="default",
        )
    assert "IVA" in exc.value.message or "Tarifa" in exc.value.message


def test_aplicar_uno_mensaje_legible_campo_requerido():
    UnidadDeMedidaFactory(codigo="UND", descripcion="Unidad")
    iva = DianTarifaIvaFactory()
    user = _usuario_crear()
    with pytest.raises(IntegracionNegocioError) as exc:
        IntegracionEntradaProductoService._aplicar_uno(
            user=user,
            raw={
                "codigo": "SIN-DESC",
                "activo": True,
                "maneja_existencias": True,
                "usar_en_facturacion": True,
                "tarifa_iva": iva.id,
            },
            db_alias="default",
        )
    assert exc.value.code == "INTEGRACION_PRODUCTO"
    assert (
        "descripcion" in exc.value.message.lower() or "Descripción" in exc.value.message
    )
