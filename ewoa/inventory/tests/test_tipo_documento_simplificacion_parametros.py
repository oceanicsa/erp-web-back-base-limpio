"""Validaciones de simplificación de parámetros por clase de documento."""

from unittest.mock import MagicMock

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_tipo_documento import TipoDocumentoValidationError
from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService
from ewoa.inventory.tests.factories import TipoDocumentoFactory


def test_factura_venta_rechaza_forma_pago_no():
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "toma_costo_promedio": True,
        "control_precio_venta": True,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "cab_req_forma_pago": TipoDocumentoConstants.CAB_REQ_NO,
        "cab_req_observacion": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "es_documento_electronico": False,
    }

    with pytest.raises(TipoDocumentoValidationError):
        TipoDocumentoService._validar_simplificacion_parametros(data)


def test_cotizacion_rechaza_documento_electronico():
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_COTIZACION_VENTA,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "toma_costo_promedio": True,
        "control_precio_venta": True,
        "afecta_inventario": False,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_NO,
        "cab_req_observacion": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "es_documento_electronico": True,
    }

    with pytest.raises(TipoDocumentoValidationError):
        TipoDocumentoService._validar_simplificacion_parametros(data)


def test_normalizar_factura_venta_fuerza_costo_y_control_precio():
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_ENTRADA,
        "toma_costo_promedio": False,
        "control_precio_venta": False,
        "cab_req_tercero": 0,
        "cab_req_forma_pago": TipoDocumentoConstants.CAB_REQ_NO,
        "cab_req_observacion": 0,
    }

    TipoDocumentoService._normalizar_parametros_por_clase(data)

    assert data["naturaleza"] == TipoDocumentoConstants.NATURALEZA_SALIDA
    assert data["toma_costo_promedio"] is True
    assert data["control_precio_venta"] is True
    assert data["cab_req_tercero"] == TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
    assert data["cab_req_forma_pago"] == TipoDocumentoConstants.CAB_REQ_SI_UNICO
    assert data["cab_req_observacion"] == TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO


def test_movimiento_rechaza_orden_compra_en_cabecera():
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_MOVIMIENTO,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "toma_costo_promedio": True,
        "control_precio_venta": False,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_NO,
        "cab_req_orden_de_compra": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "cab_req_observacion": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "es_documento_electronico": False,
    }

    with pytest.raises(TipoDocumentoValidationError):
        TipoDocumentoService._validar_simplificacion_parametros(data)


def test_nc_compra_rechaza_documento_electronico():
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "toma_costo_promedio": False,
        "control_precio_venta": False,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "cab_req_documento_externo": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "cab_req_observacion": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "es_documento_electronico": True,
    }

    with pytest.raises(TipoDocumentoValidationError):
        TipoDocumentoService._validar_simplificacion_parametros(data)


@pytest.mark.django_db
def test_update_persiste_data_normalizado():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        toma_costo_promedio=True,
        control_precio_venta=True,
        cab_req_tercero=TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        cab_req_forma_pago=TipoDocumentoConstants.CAB_REQ_SI_UNICO,
        cab_req_observacion=TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
    )
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_ENTRADA,
        "toma_costo_promedio": False,
        "control_precio_venta": False,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_NO,
        "cab_req_forma_pago": TipoDocumentoConstants.CAB_REQ_NO,
        "cab_req_observacion": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "es_documento_electronico": False,
    }
    TipoDocumentoService.validate_business_rules(data)

    serializer = MagicMock(
        validated_data={
            "toma_costo_promedio": False,
            "control_precio_venta": False,
            "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_NO,
            "cab_req_forma_pago": TipoDocumentoConstants.CAB_REQ_NO,
        }
    )
    TipoDocumentoService._actualizar_tipo_documento_principal(data, serializer, tipo)
    tipo.refresh_from_db()

    assert tipo.toma_costo_promedio is True
    assert tipo.control_precio_venta is True
    assert tipo.cab_req_tercero == TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
    assert tipo.cab_req_forma_pago == TipoDocumentoConstants.CAB_REQ_SI_UNICO


def test_nc_compra_requiere_documento_externo():
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "toma_costo_promedio": False,
        "control_precio_venta": False,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "cab_req_documento_externo": TipoDocumentoConstants.CAB_REQ_NO,
        "cab_req_observacion": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "es_documento_electronico": True,
    }

    with pytest.raises(TipoDocumentoValidationError):
        TipoDocumentoService._validar_simplificacion_parametros(data)


def test_normalizar_factura_compra_fuerza_documento_externo():
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        "cab_req_documento_externo": 0,
        "cab_req_observacion": 0,
    }

    TipoDocumentoService._normalizar_parametros_por_clase(data)

    assert (
        data["cab_req_documento_externo"] == TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
    )


def test_normalizar_nc_compra_fuerza_documento_externo():
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        "cab_req_documento_externo": 0,
        "cab_req_observacion": 0,
    }

    TipoDocumentoService._normalizar_parametros_por_clase(data)

    assert (
        data["cab_req_documento_externo"] == TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
    )


@pytest.mark.django_db
def test_update_persiste_tipo_operacion_dian_id():
    from ewoa.inventory.models.tasa_impuestos import DianTiposOperaciones

    tipo_op, _ = DianTiposOperaciones.objects.get_or_create(
        codigo="10",
        defaults={"descripcion": "Estándar", "faclatam_id": 10},
    )
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        cab_req_observacion=TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
    )
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "descripcion": tipo.descripcion,
        "toma_costo_promedio": True,
        "control_precio_venta": True,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "cab_req_forma_pago": TipoDocumentoConstants.CAB_REQ_SI_UNICO,
        "cab_req_observacion": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "es_documento_electronico": True,
        "tipo_operacion_dian": tipo_op.id,
    }
    TipoDocumentoService.validate_business_rules(data)

    serializer = MagicMock(validated_data={})
    TipoDocumentoService._actualizar_tipo_documento_principal(data, serializer, tipo)
    tipo.refresh_from_db()

    assert tipo.tipo_operacion_dian_id == tipo_op.id


@pytest.mark.django_db
def test_update_persiste_tipo_operacion_dian_id_como_string():
    from ewoa.inventory.models.tasa_impuestos import DianTiposOperaciones

    tipo_op, _ = DianTiposOperaciones.objects.get_or_create(
        codigo="10",
        defaults={"descripcion": "Estándar", "faclatam_id": 10},
    )
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        cab_req_observacion=TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
    )
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "descripcion": tipo.descripcion,
        "toma_costo_promedio": True,
        "control_precio_venta": True,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "cab_req_forma_pago": TipoDocumentoConstants.CAB_REQ_SI_UNICO,
        "cab_req_observacion": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "es_documento_electronico": True,
        "tipo_operacion_dian": str(tipo_op.id),
    }
    TipoDocumentoService.validate_business_rules(data)

    serializer = MagicMock(validated_data={})
    TipoDocumentoService._actualizar_tipo_documento_principal(data, serializer, tipo)
    tipo.refresh_from_db()

    assert tipo.tipo_operacion_dian_id == tipo_op.id
