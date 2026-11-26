"""Búsquedas de tipo de documento respetan el filtro por usuario."""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory, force_authenticate

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import TipoDocumentoFactory
from ewoa.inventory.views.tipo_documento import TipoDocumentoViewSet
from ewoa.users.tests.factories import UserFactory


def _usuario_solo_venta_compra():
    user = UserFactory(
        username="user_solo_fv_fc",
        solo_tipos_factura_venta_compra=True,
    )
    permiso = Permission.objects.get(
        codename="view_tipodocumento",
        content_type__app_label="inventory",
    )
    user.user_permissions.add(permiso)
    return user


def _llamar_busqueda(metodo, user, query_params=None):
    factory = APIRequestFactory()
    wsgi_request = factory.get("/", query_params or {})
    force_authenticate(wsgi_request, user=user)
    request = Request(wsgi_request)
    view = TipoDocumentoViewSet()
    view.action = metodo
    view.request = request
    view.format_kwarg = None
    with patch.object(view, "_tenant_tipo_documento_setup_pending", return_value=False):
        return getattr(view, metodo)(request)


@pytest.mark.django_db
@pytest.mark.unit
class TestTipoDocumentoSearchFiltroUsuario:
    def test_search_display_name_omite_clases_no_permitidas(self):
        venta = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        )
        movimiento = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        )
        user = _usuario_solo_venta_compra()

        response = _llamar_busqueda("search_display_name", user)
        ids = {item["value"] for item in response.data}

        assert venta.id in ids
        assert movimiento.id not in ids

    def test_search_display_name_especial_omite_movimiento_si_usuario_restringido(
        self,
    ):
        TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            activo=True,
            afecta_inventario=True,
            requiere_cantidad=True,
        )
        user = _usuario_solo_venta_compra()

        response = _llamar_busqueda("search_display_name_especial", user)
        assert response.data["data"] == []

    def test_retrieve_clase_no_permitida_devuelve_403_no_404(self):
        movimiento = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        )
        user = _usuario_solo_venta_compra()
        factory = APIRequestFactory()
        wsgi_request = factory.get("/")
        force_authenticate(wsgi_request, user=user)
        request = Request(wsgi_request)
        view = TipoDocumentoViewSet()
        view.kwargs = {"pk": movimiento.pk}
        view.action = "retrieve"
        view.request = request
        view.format_kwarg = None
        with patch.object(
            view, "_tenant_tipo_documento_setup_pending", return_value=False
        ):
            response = view.retrieve(request, pk=movimiento.pk)

        assert response.status_code == 403
        assert "permiso" in response.data["message"].lower()
