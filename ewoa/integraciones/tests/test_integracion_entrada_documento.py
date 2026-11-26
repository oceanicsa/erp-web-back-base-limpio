"""
Entrada documentos — payload API y legacy.
"""

import pytest

from ewoa.common.tests.factories import TerceroFactory, VendedoresFactory
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.services.integracion_entrada_documento_payload import (
    es_payload_api_documento,
    normalizar_payload_documento_entrada,
    preparar_cabecera_documento,
    preparar_item_documento,
    resolver_tipo_documento_id,
)
from ewoa.inventory.tests.factories import ProductoFactory, TipoDocumentoFactory

pytestmark = pytest.mark.django_db


def test_es_payload_api_documento():
    assert es_payload_api_documento({"tipo_de_documento": 4})
    assert not es_payload_api_documento({"tipo_documento": "fep"})


def test_resolver_tipo_de_documento_como_codigo_fep():
    tipo = TipoDocumentoFactory(codigo="FEP", activo=True)
    tid = resolver_tipo_documento_id(
        {"tipo_de_documento": "FEP"},
        db_alias="default",
    )
    assert tid == tipo.id


def test_normaliza_postman_tipo_documento_y_numero():
    out = normalizar_payload_documento_entrada(
        {
            "tipo_documento": "FEP",
            "numero": 99001,
            "fecha": "2026-04-16",
            "items": [],
        }
    )
    assert out["tipo_de_documento"] == "FEP"
    assert out["numero_documento"] == 99001


def test_es_payload_api_con_tipo_documento_e_items():
    assert es_payload_api_documento({"tipo_documento": "FEP", "numero": 1, "items": []})


def test_resolver_tipo_fep_legacy():
    tipo = TipoDocumentoFactory(codigo="FEP", activo=True)
    tid = resolver_tipo_documento_id(
        {"tipo_documento": "fep"},
        db_alias="default",
    )
    assert tid == tipo.id


def test_preparar_cabecera_legacy():
    tipo = TipoDocumentoFactory(
        codigo="FVLEGACY01",
        activo=True,
        es_documento_electronico=False,
        cab_req_vendedor=0,
    )
    cab = preparar_cabecera_documento(
        {
            "tipo_documento": "FVLEGACY01",
            "numero": 100,
            "fecha": "2026-04-10",
            "prefijo": "FV",
        },
        db_alias="default",
        client_id="cid",
        llave_idempotencia="k1",
        indice=0,
        prefijo_bodega="01",
    )
    assert cab["tipo_de_documento"] == tipo.id
    assert cab["numero_documento"] == 100
    assert cab["documento_externo"].startswith("SISTEXT-cid-k1")


def test_tercero_id_inexistente_rechaza_integracion():
    tipo = TipoDocumentoFactory(
        codigo="FV", activo=True, es_documento_electronico=False
    )
    with pytest.raises(IntegracionNegocioError) as exc:
        preparar_cabecera_documento(
            {
                "tipo_de_documento": tipo.id,
                "numero_documento": 51,
                "fecha": "2026-04-10",
                "tercero": 999999991,
            },
            db_alias="default",
            client_id="c",
            llave_idempotencia="k",
            indice=0,
            prefijo_bodega="01",
        )
    assert exc.value.code == "INTEGRACION_TERCERO"
    assert "999999991" in exc.value.message


def test_cabecera_vendedor_por_identificacion():
    tipo = TipoDocumentoFactory(
        codigo="FV", activo=True, es_documento_electronico=False, cab_req_vendedor=1
    )
    vendedor = VendedoresFactory(identificacion="VEN-317-01", nombre="Vendedor 317")
    cab = preparar_cabecera_documento(
        {
            "tipo_de_documento": tipo.id,
            "numero_documento": 52,
            "fecha": "2026-04-10",
            "vendedor_identificacion": "VEN-317-01",
        },
        db_alias="default",
        client_id="c",
        llave_idempotencia="k",
        indice=0,
        prefijo_bodega="01",
    )
    assert cab["vendedor"] == vendedor.id


def test_cabecera_vendedor_por_nombre_sin_mayusculas():
    tipo = TipoDocumentoFactory(
        codigo="FV", activo=True, es_documento_electronico=False, cab_req_vendedor=1
    )
    vendedor = VendedoresFactory(nombre="María López")
    cab = preparar_cabecera_documento(
        {
            "tipo_de_documento": tipo.id,
            "numero_documento": 53,
            "fecha": "2026-04-10",
            "vendedor_nombre": "maria lopez",
        },
        db_alias="default",
        client_id="c",
        llave_idempotencia="k",
        indice=0,
        prefijo_bodega="01",
    )
    assert cab["vendedor"] == vendedor.id


def test_api_tercero_nit_en_cabecera():
    tipo = TipoDocumentoFactory(
        codigo="FV",
        activo=True,
        es_documento_electronico=False,
        cab_req_vendedor=0,
    )
    tercero = TerceroFactory(identificacion="900317002")
    cab = preparar_cabecera_documento(
        {
            "tipo_de_documento": tipo.id,
            "numero_documento": 50,
            "fecha": "2026-04-10",
            "tercero_nit": "900317002",
        },
        db_alias="default",
        client_id="c",
        llave_idempotencia="k",
        indice=0,
        prefijo_bodega="01",
    )
    assert cab["tercero"] == tercero.id


def test_preparar_item_producto_como_codigo_en_campo_producto():
    producto = ProductoFactory(codigo="PGpruebaSE")
    payload = preparar_item_documento(
        {
            "producto": "PGpruebaSE",
            "cantidad": "1",
            "Costo_unitario": "10000",
            "precio_unitario": "10000",
        },
        documento_id=10,
        bodega_id=1,
        db_alias="default",
    )
    assert payload["producto"] == producto.id
    assert payload["costo_unitario"] == "10000"


def test_preparar_item_con_producto_codigo():
    producto = ProductoFactory(codigo="SKU-INT")
    payload = preparar_item_documento(
        {
            "producto_codigo": "SKU-INT",
            "cantidad": 2,
            "precio_unitario": 1500,
            "costo_unitario": 900,
        },
        documento_id=10,
        bodega_id=1,
        db_alias="default",
    )
    assert payload["documento"] == 10
    assert payload["producto"] == producto.id
    assert payload["costo_unitario"] == "900"


def test_fc_mapea_precio_a_costo_unitario():
    producto = ProductoFactory(codigo="FC-1")
    payload = preparar_item_documento(
        {
            "producto_codigo": "FC-1",
            "cantidad": 1,
            "precio_unitario": 10000,
        },
        documento_id=11,
        bodega_id=1,
        db_alias="default",
        codigo_tipo_documento="FCP",
    )
    assert payload["producto"] == producto.id
    assert payload["costo_unitario"] == "10000"
