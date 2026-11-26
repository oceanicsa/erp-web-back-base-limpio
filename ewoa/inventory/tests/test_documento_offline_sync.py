"""
Tests de sincronización offline de facturación (FV/FC).

La outbox del front reutiliza los mismos endpoints REST de inventario
(``POST /documentos-inv/``, ``POST /items-documento-inv/``). Estos tests
certifican que el back se comporta con normalidad e idempotencia ante
reintentos de sync (``offline_order_key``), igual que el POS.
"""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import BodegaFactory, TipoDocumentoFactory
from ewoa.users.tests.factories import UserFactory

from ..models.tipo_documento import CabReqTipoDocumentoChoices, TipoDocumentoConsecutivo


class _MockSerializer:
    def __init__(self, data):
        self.initial_data = data


def _user_super():
    user = UserFactory()
    user.is_superuser = True
    user.save()
    return user


def _setup_periodo_bodega_tipo_tercero(*, prefijo: str = "FV"):
    tipo_doc = TipoDocumentoFactory(
        cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
        es_documento_electronico=False,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    bodega = BodegaFactory(prefijo=prefijo)
    PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
    tercero = TerceroFactory()
    consecutivo, _ = TipoDocumentoConsecutivo.objects.get_or_create(
        tipo_documento=tipo_doc, bodega=bodega, defaults={"consecutivo": 0}
    )
    consecutivo.consecutivo = 0
    consecutivo.save()
    return tipo_doc, bodega, tercero, prefijo


@pytest.mark.django_db
@pytest.mark.business
class TestDocumentoOfflineOrderKey:
    """Idempotencia de create documento vía offline_order_key (sync FV/FC)."""

    def test_parse_offline_order_key_invalida_lanza_error(self):
        with pytest.raises(DocumentoInvalidDataError) as exc:
            DocumentoService._parse_offline_order_key("bad key with spaces!")
        detail = exc.value.detail
        assert detail["errors"][0]["code"] == "INV_OFFLINE_ORDER_INVALID"

    def test_parse_offline_order_key_vacia_es_none(self):
        assert DocumentoService._parse_offline_order_key(None) is None
        assert DocumentoService._parse_offline_order_key("") is None
        assert DocumentoService._parse_offline_order_key("   ") is None

    def test_parse_offline_order_key_valida(self):
        key = "fact-abc_123:xyz"
        assert DocumentoService._parse_offline_order_key(key) == key

    def test_crear_documento_offline_queda_con_marker_en_observaciones(self):
        user = _user_super()
        tipo_doc, _bodega, tercero, prefijo = _setup_periodo_bodega_tipo_tercero()
        offline_key = f"offline-{uuid.uuid4().hex[:10]}"

        data = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": prefijo,
            "fecha": date(2024, 1, 15),
            "tercero": tercero.id,
            "observaciones": "Nota usuario",
            "offline_order_key": offline_key,
        }
        result = DocumentoService.crear_documento(user, _MockSerializer(data))
        doc = Documento.objects.get(id=result["data"]["id"])

        marker = DocumentoService._build_offline_order_marker(offline_key)
        assert marker in (doc.observaciones or "")
        assert "Nota usuario" in (doc.observaciones or "")
        assert result["message"] == "Documento creado exitosamente"

    def test_reintento_mismo_offline_order_key_devuelve_mismo_documento(self):
        """Simula re-sync: el front reenvía el mismo POST con la misma clave."""
        user = _user_super()
        tipo_doc, _bodega, tercero, prefijo = _setup_periodo_bodega_tipo_tercero()
        offline_key = f"offline-{uuid.uuid4().hex[:10]}"

        payload = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": prefijo,
            "fecha": date(2024, 1, 15),
            "tercero": tercero.id,
            "offline_order_key": offline_key,
        }

        first = DocumentoService.crear_documento(user, _MockSerializer(dict(payload)))
        first_id = first["data"]["id"]

        second = DocumentoService.crear_documento(user, _MockSerializer(dict(payload)))
        second_id = second["data"]["id"]

        assert second_id == first_id
        assert (
            Documento.objects.filter(
                observaciones__contains=f"[INV_OFFLINE_ORDER:{offline_key}]"
            ).count()
            == 1
        )

    def test_offline_order_key_distinta_crea_otro_documento(self):
        user = _user_super()
        tipo_doc, _bodega, tercero, prefijo = _setup_periodo_bodega_tipo_tercero()

        base = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": prefijo,
            "fecha": date(2024, 1, 15),
            "tercero": tercero.id,
        }
        a = DocumentoService.crear_documento(
            user,
            _MockSerializer(
                {**base, "offline_order_key": f"offline-a-{uuid.uuid4().hex[:8]}"}
            ),
        )
        b = DocumentoService.crear_documento(
            user,
            _MockSerializer(
                {**base, "offline_order_key": f"offline-b-{uuid.uuid4().hex[:8]}"}
            ),
        )
        assert a["data"]["id"] != b["data"]["id"]
        assert Documento.objects.count() >= 2

    def test_crear_sin_offline_order_key_sigue_flujo_normal(self):
        """Sin clave offline el create es idéntico al flujo online habitual."""
        user = _user_super()
        tipo_doc, _bodega, tercero, prefijo = _setup_periodo_bodega_tipo_tercero()

        result = DocumentoService.crear_documento(
            user,
            _MockSerializer(
                {
                    "tipo_de_documento": tipo_doc.id,
                    "prefijo": prefijo,
                    "fecha": date(2024, 1, 15),
                    "tercero": tercero.id,
                }
            ),
        )
        doc = Documento.objects.get(id=result["data"]["id"])
        assert doc.numero_documento is not None
        assert "[INV_OFFLINE_ORDER:" not in (doc.observaciones or "")

    def test_crear_offline_asigna_consecutivo_como_online(self):
        """Al sync, el número real lo asigna el servidor (misma lógica que online)."""
        user = _user_super()
        tipo_doc, _bodega, tercero, prefijo = _setup_periodo_bodega_tipo_tercero()
        offline_key = f"offline-{uuid.uuid4().hex[:10]}"

        # Online
        online = DocumentoService.crear_documento(
            user,
            _MockSerializer(
                {
                    "tipo_de_documento": tipo_doc.id,
                    "prefijo": prefijo,
                    "fecha": date(2024, 1, 15),
                    "tercero": tercero.id,
                }
            ),
        )
        # Offline sync (sin numero_documento en payload, como la outbox)
        offline = DocumentoService.crear_documento(
            user,
            _MockSerializer(
                {
                    "tipo_de_documento": tipo_doc.id,
                    "prefijo": prefijo,
                    "fecha": date(2024, 1, 15),
                    "tercero": tercero.id,
                    "offline_order_key": offline_key,
                }
            ),
        )
        doc_online = Documento.objects.get(id=online["data"]["id"])
        doc_offline = Documento.objects.get(id=offline["data"]["id"])
        assert doc_online.numero_documento >= 1
        assert doc_offline.numero_documento >= 1
        assert doc_offline.numero_documento != doc_online.numero_documento

    def test_offline_y_online_usan_mismo_servicio_crear_documento(self):
        """
        Paridad caja/turno: la outbox llama el mismo ``DocumentoService.crear_documento``.
        No hay endpoint batch distinto; al sincronizar aplican las mismas reglas
        (consecutivo, periodo, ``asignar_fecha_cierre_pos_si_falta``, etc.).
        """
        user = _user_super()
        tipo_doc, _bodega, tercero, prefijo = _setup_periodo_bodega_tipo_tercero()
        offline_key = f"offline-{uuid.uuid4().hex[:10]}"

        online = DocumentoService.crear_documento(
            user,
            _MockSerializer(
                {
                    "tipo_de_documento": tipo_doc.id,
                    "prefijo": prefijo,
                    "fecha": date(2024, 1, 15),
                    "tercero": tercero.id,
                }
            ),
        )
        offline = DocumentoService.crear_documento(
            user,
            _MockSerializer(
                {
                    "tipo_de_documento": tipo_doc.id,
                    "prefijo": prefijo,
                    "fecha": date(2024, 1, 15),
                    "tercero": tercero.id,
                    "offline_order_key": offline_key,
                }
            ),
        )
        doc_o = Documento.objects.get(id=online["data"]["id"])
        doc_f = Documento.objects.get(id=offline["data"]["id"])

        # Mismos campos de negocio críticos que alimentan listados/cuadre.
        assert doc_o.tipo_de_documento_id == doc_f.tipo_de_documento_id
        assert doc_o.prefijo == doc_f.prefijo
        assert doc_o.tercero_id == doc_f.tercero_id
        assert doc_o.fecha == doc_f.fecha
        assert doc_o.anulado is False and doc_f.anulado is False
        # Solo el offline lleva el marcador de idempotencia.
        assert "[INV_OFFLINE_ORDER:" not in (doc_o.observaciones or "")
        assert f"[INV_OFFLINE_ORDER:{offline_key}]" in (doc_f.observaciones or "")


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoItemOfflineOrderKey:
    """Idempotencia de create ítem vía offline_order_key (sync FV/FC)."""

    def test_preparar_datos_item_elimina_offline_order_key(self):
        serializer = MagicMock()
        serializer.initial_data = {
            "documento": 1,
            "bodega": 2,
            "producto": 3,
            "cantidad": "1.00",
            "precio_unitario": "1000.00",
            "offline_order_key": "item-key-xyz",
        }
        data = DocumentoItemService._preparar_datos_item(serializer)
        assert "offline_order_key" not in data
        assert data["documento"] == 1
        assert data["producto"] == 3

    def test_marker_offline_item_en_observaciones(self):
        key = "item-key-abc"
        marker = DocumentoItemService._build_offline_item_marker(key)
        assert marker == f"[INV_OFFLINE_ITEM:{key}]"
        obs = DocumentoItemService._append_offline_item_marker("Nota", key)
        assert marker in obs
        assert obs.startswith(marker)

    def test_reintento_mismo_offline_order_key_item_devuelve_mismo_item(self):
        """Simula re-sync: crear_item detecta ítem existente y no inserta otro."""
        from decimal import Decimal

        from ewoa.inventory.models.documentos import DocumentoItem
        from ewoa.inventory.tests.factories import DocumentoFactory, ProductoFactory

        user = _user_super()
        tipo_doc, bodega, tercero, prefijo = _setup_periodo_bodega_tipo_tercero()
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            tercero=tercero,
            prefijo=prefijo,
            fecha=date(2024, 1, 15),
        )
        producto = ProductoFactory(activo=True)
        offline_key = f"item-{uuid.uuid4().hex[:10]}"

        existente = MagicMock(spec=DocumentoItem)
        existente.id = 9001
        existente.producto_id = producto.id
        existente.cantidad = Decimal("2.00")

        payload = {
            "documento": documento.id,
            "bodega": bodega.id,
            "producto": producto.id,
            "cantidad": "2.00",
            "precio_unitario": "1500.00",
            "offline_order_key": offline_key,
        }

        with patch.object(
            DocumentoItemService,
            "_find_item_by_offline_order_key",
            return_value=existente,
        ) as find_mock, patch.object(
            DocumentoItemService, "_crear_instancia_item"
        ) as create_mock, patch.object(
            DocumentoItemService,
            "_serialize_item_with_totales",
            return_value={"data": {"id": existente.id}, "message": "ok"},
        ):
            result = DocumentoItemService.crear_item(
                user, _MockSerializer(dict(payload))
            )

        find_mock.assert_called_once_with(documento.id, offline_key)
        create_mock.assert_not_called()
        assert result["data"]["id"] == existente.id

    def test_crear_documento_fc_offline_order_key(self):
        """FC (clase compra) también soporta idempotencia por offline_order_key."""
        user = _user_super()
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=False,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        bodega = BodegaFactory(prefijo="FC")
        PeriodoFactory(anio=2024, mes=2, estado=EstadoPeriodoChoices.ABIERTO)
        tercero = TerceroFactory(es_proveedor=True)
        TipoDocumentoConsecutivo.objects.get_or_create(
            tipo_documento=tipo_doc, bodega=bodega, defaults={"consecutivo": 0}
        )
        offline_key = f"offline-fc-{uuid.uuid4().hex[:8]}"

        payload = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": bodega.prefijo,
            "fecha": date(2024, 2, 10),
            "tercero": tercero.id,
            "offline_order_key": offline_key,
        }
        first = DocumentoService.crear_documento(user, _MockSerializer(dict(payload)))
        second = DocumentoService.crear_documento(user, _MockSerializer(dict(payload)))
        assert second["data"]["id"] == first["data"]["id"]


DOC_INV_URL = "/api/inventario/documentos-inv/"


@pytest.mark.django_db
@pytest.mark.business
class TestDocumentoOfflineApiPost:
    """POST REST documentos-inv con offline_order_key (outbox front)."""

    @patch(
        "ewoa.inventory.views.documentos.DocumentoViewSet.get_permissions",
        return_value=[],
    )
    def test_api_post_reintento_mismo_offline_order_key(self, _mock_perms, api_client):
        user = _user_super()
        tipo_doc, _bodega, tercero, prefijo = _setup_periodo_bodega_tipo_tercero()
        offline_key = f"api-offline-{uuid.uuid4().hex[:8]}"
        payload = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": prefijo,
            "fecha": "2024-01-15",
            "tercero": tercero.id,
            "offline_order_key": offline_key,
        }
        api_client.force_authenticate(user)
        first = api_client.post(DOC_INV_URL, payload, format="json")
        second = api_client.post(DOC_INV_URL, payload, format="json")
        assert first.status_code == 201, first.data
        assert second.status_code == 201, second.data
        assert second.data["data"]["id"] == first.data["data"]["id"]
