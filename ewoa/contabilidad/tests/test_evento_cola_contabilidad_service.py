"""
Pruebas HU-CTB-002 F7 — API eventos de cola contabilidad.
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory, force_authenticate

from ewoa.contabilidad.constants.eventos_contabilidad import ORIGEN_INVENTORY
from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import ContabilidadMetodoIa
from ewoa.contabilidad.services.evento_cola_contabilidad_service import (
    EventoColaContabilidadService,
)
from ewoa.contabilidad.services.evento_cola_referencia_service import (
    resolver_referencia_ids_por_valor,
)
from ewoa.contabilidad.views.evento_cola import EventoColaContabilidadViewSet
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.inventory.tests.factories import DocumentoFactory
from ewoa.users.tests.factories import UserFactory

PATCH_EMPRESA = (
    "ewoa.contabilidad.services.evento_cola_contabilidad_service."
    "_resolver_empresa_id"
)


def _grant(user, codename: str) -> None:
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="contabilidad",
        content_type__model="documentoct",
    )
    user.user_permissions.add(perm)


@pytest.fixture
def user_eventos():
    user = UserFactory()
    _grant(user, "view_documentoct")
    _grant(user, "change_documentoct")
    return user


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestEventoColaContabilidadService:
    def test_listar_filtra_por_tenant_y_origen(self, user_eventos):
        with patch(PATCH_EMPRESA, return_value=7):
            EventoCola.objects.create(
                dominio=DOMINIO_CONTABILIDAD,
                event_type="contabilizar.documento",
                tenant_id=7,
                correlation_id="corr-a",
                stream="erp_events:contabilidad",
                payload={"origen": ORIGEN_INVENTORY, "documento_id": 1},
                origen=ORIGEN_INVENTORY,
                referencia_id=1,
                estado=EstadoEventoColaChoices.ERROR,
            )
            EventoCola.objects.create(
                dominio=DOMINIO_CONTABILIDAD,
                event_type="contabilizar.documento",
                tenant_id=99,
                correlation_id="corr-b",
                stream="erp_events:contabilidad",
                payload={},
                origen=ORIGEN_INVENTORY,
                referencia_id=2,
                estado=EstadoEventoColaChoices.ERROR,
            )
            qs = list(
                EventoColaContabilidadService.listar(
                    user_eventos,
                    {"origen": ORIGEN_INVENTORY, "referencia_id": "1"},
                )
            )
        assert len(qs) == 1
        assert qs[0].tenant_id == 7

    def test_listar_filtra_por_numero_documento_visible(self, user_eventos):
        doc = DocumentoFactory(numero_documento=98765, prefijo="FV")
        with patch(PATCH_EMPRESA, return_value=7):
            EventoCola.objects.create(
                dominio=DOMINIO_CONTABILIDAD,
                event_type="contabilizar.documento",
                tenant_id=7,
                correlation_id="corr-num",
                stream="erp_events:contabilidad",
                payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
                origen=ORIGEN_INVENTORY,
                referencia_id=doc.id,
                estado=EstadoEventoColaChoices.ERROR,
            )
            qs = list(
                EventoColaContabilidadService.listar(
                    user_eventos,
                    {
                        "origen": ORIGEN_INVENTORY,
                        "referencia_id": str(doc.numero_documento),
                    },
                )
            )
        assert len(qs) == 1
        assert qs[0].referencia_id == doc.id

    def test_resolver_referencia_ids_por_numero_documento(self):
        doc = DocumentoFactory(numero_documento=55501, prefijo="FC")
        ids = resolver_referencia_ids_por_valor(
            doc.numero_documento,
            origen=ORIGEN_INVENTORY,
            prefijo=doc.prefijo,
        )
        assert doc.id in ids

    def test_listar_filtra_correlation_id_parcial(self, user_eventos):
        with patch(PATCH_EMPRESA, return_value=7):
            EventoCola.objects.create(
                dominio=DOMINIO_CONTABILIDAD,
                event_type="contabilizar.documento",
                tenant_id=7,
                correlation_id="inv-doc-42-cerrar",
                stream="erp_events:contabilidad",
                payload={},
                origen=ORIGEN_INVENTORY,
                referencia_id=42,
                estado=EstadoEventoColaChoices.ERROR,
            )
            qs = list(
                EventoColaContabilidadService.listar(
                    user_eventos,
                    {"correlation_id": "inv-doc-42"},
                )
            )
        assert len(qs) == 1

    def test_reintentar_publicacion_solo_fallo_redis(self, user_eventos):
        with patch(PATCH_EMPRESA, return_value=1):
            evento = EventoCola.objects.create(
                dominio=DOMINIO_CONTABILIDAD,
                event_type="contabilizar.documento",
                tenant_id=1,
                correlation_id="corr-pub",
                stream="erp_events:contabilidad",
                payload={"origen": ORIGEN_INVENTORY},
                origen=ORIGEN_INVENTORY,
                estado=EstadoEventoColaChoices.PUBLICACION_FALLIDA,
                ultimo_error="redis down",
            )
            with patch(
                "ewoa.contabilidad.services.evento_cola_contabilidad_service."
                "EventOutboxService.reintentar_publicacion",
                return_value={"reintentado": True},
            ):
                out = EventoColaContabilidadService.reintentar_publicacion(
                    user_eventos,
                    evento.pk,
                )
        assert out["data"]["reintentado"] is True

    def test_reintentar_procesamiento_invoca_consumidor(self, user_eventos):
        with patch(PATCH_EMPRESA, return_value=1):
            evento = EventoCola.objects.create(
                dominio=DOMINIO_CONTABILIDAD,
                event_type="contabilizar.documento",
                tenant_id=1,
                correlation_id="corr-proc",
                stream="erp_events:contabilidad",
                payload={"origen": ORIGEN_INVENTORY, "documento_id": 10},
                origen=ORIGEN_INVENTORY,
                referencia_id=10,
                estado=EstadoEventoColaChoices.ERROR,
                ultimo_error="CTBEVT_002",
            )
            with patch(
                "ewoa.contabilidad.services.evento_cola_contabilidad_service."
                "ContabilizarDocumentoService.procesar_envelope",
                return_value={"procesado": True},
            ) as mock_proc:
                out = EventoColaContabilidadService.reintentar_procesamiento(
                    user_eventos,
                    evento.pk,
                )
        mock_proc.assert_called_once()
        assert out["data"]["procesamiento"]["procesado"] is True


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestEventoColaContabilidadViewSet:
    def test_list_endpoint(self, user_eventos):
        with patch(PATCH_EMPRESA, return_value=5):
            EventoCola.objects.create(
                dominio=DOMINIO_CONTABILIDAD,
                event_type="contabilizar.documento",
                tenant_id=5,
                correlation_id="corr-api",
                stream="erp_events:contabilidad",
                payload={},
                origen=ORIGEN_INVENTORY,
                estado=EstadoEventoColaChoices.PUBLICADO,
            )
            factory = APIRequestFactory()
            request = factory.get("/api/contabilidad/eventos-cola/")
            force_authenticate(request, user=user_eventos)
            response = EventoColaContabilidadViewSet.as_view({"get": "list"})(request)

        assert response.status_code == 200
        assert len(response.data["data"]) == 1
        assert "ayuda_filtros" in response.data
        assert "correlation_id" in response.data["ayuda_filtros"]
        assert response.data["ayuda_filtros"]["correlation_id"]["etiqueta"]

    def test_list_incluye_contabilidad_ia_por_revisar(self, user_eventos):
        doc = DocumentoFactory(numero_documento=672, prefijo="SN")
        cfg = ContabilidadMetodoIa.obtener_o_crear()
        cfg.metodo = "ia"
        cfg.save(update_fields=["metodo"])
        ContabilidadIaPorRevisar.objects.create(
            origen="inventario",
            documento_id=doc.id,
            tipo="FEP",
            numero="SN672",
            pregunta_al_contador="No se pudo obtener propuesta del modelo.",
            estado="descuadrado",
        )
        with patch(PATCH_EMPRESA, return_value=7):
            EventoCola.objects.create(
                dominio=DOMINIO_CONTABILIDAD,
                event_type="contabilizar.documento",
                tenant_id=7,
                correlation_id="inv-doc-672-pagar",
                stream="erp_events:contabilidad",
                payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
                origen=ORIGEN_INVENTORY,
                referencia_id=doc.id,
                estado=EstadoEventoColaChoices.COMPLETADO,
            )
            factory = APIRequestFactory()
            request = factory.get("/api/contabilidad/eventos-cola/")
            force_authenticate(request, user=user_eventos)
            response = EventoColaContabilidadViewSet.as_view({"get": "list"})(request)

        assert response.status_code == 200
        fila = response.data["data"][0]
        ia = fila["contabilidad_ia"]
        assert ia["codigo"] == "sin_propuesta_ia"
        assert ia["etiqueta"] == "IA sin asiento automático"
        assert "propuesta" in ia["detalle"]["pregunta_al_contador"]
