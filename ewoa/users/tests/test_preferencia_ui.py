import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.users.models import UsuarioPreferenciaUi
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

CLAVE = "historial_documentos"


@pytest.fixture
def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class TestPreferenciaUiAPI:
    def test_get_sin_preferencia_devuelve_null(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": CLAVE})
        response = auth_client.get(url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"] is None

    def test_put_y_get_historial_documentos(self, auth_client, user):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": CLAVE})
        payload = {
            "valor": {
                "estado": "sin_pago",
                "forma_pago_id": 12,
                "orden": "antiguo",
            }
        }
        put_response = auth_client.put(url, payload, format="json")
        assert put_response.status_code == status.HTTP_200_OK
        assert put_response.data["data"]["estado"] == "sin_pago"
        assert put_response.data["data"]["forma_pago_id"] == 12
        assert put_response.data["data"]["orden"] == "antiguo"

        get_response = auth_client.get(url)
        assert get_response.status_code == status.HTTP_200_OK
        assert get_response.data["data"]["estado"] == "sin_pago"
        assert UsuarioPreferenciaUi.objects.filter(usuario=user, clave=CLAVE).exists()

    def test_put_estado_invalido(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": CLAVE})
        response = auth_client.put(
            url, {"valor": {"estado": "pagado", "orden": "reciente"}}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_put_pago_en_linea(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": CLAVE})
        response = auth_client.put(
            url,
            {
                "valor": {
                    "estado": "pago_en_linea",
                    "forma_pago_id": None,
                    "orden": "reciente",
                }
            },
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["estado"] == "pago_en_linea"

    def test_preferencias_aisladas_por_usuario(self, auth_client, user):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": CLAVE})
        auth_client.put(
            url,
            {
                "valor": {
                    "estado": "sin_pago",
                    "forma_pago_id": None,
                    "orden": "reciente",
                }
            },
            format="json",
        )
        otro = UserFactory(username="otro_pref_ui")
        otro_client = APIClient()
        otro_client.force_authenticate(user=otro)
        response = otro_client.get(url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"] is None

    def test_clave_desconocida(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "no_existe"})
        response = auth_client.get(url)
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_put_y_get_pago_domicilio(self, auth_client, user):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "pago_domicilio"})
        payload = {"valor": {"activo": True}}
        put_response = auth_client.put(url, payload, format="json")
        assert put_response.status_code == status.HTTP_200_OK
        assert put_response.data["data"]["activo"] is True

        get_response = auth_client.get(url)
        assert get_response.status_code == status.HTTP_200_OK
        assert get_response.data["data"]["activo"] is True
        assert UsuarioPreferenciaUi.objects.filter(
            usuario=user, clave="pago_domicilio"
        ).exists()

    def test_put_pago_domicilio_activo_invalido(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "pago_domicilio"})
        response = auth_client.put(url, {"valor": {"activo": "si"}}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_get_sin_preferencia_soporte_ia_fab(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "soporte_ia_fab"})
        response = auth_client.get(url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"] is None

    def test_put_y_get_soporte_ia_fab(self, auth_client, user):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "soporte_ia_fab"})
        payload = {"valor": {"anclado": True}}
        put_response = auth_client.put(url, payload, format="json")
        assert put_response.status_code == status.HTTP_200_OK
        assert put_response.data["data"]["anclado"] is True

        get_response = auth_client.get(url)
        assert get_response.status_code == status.HTTP_200_OK
        assert get_response.data["data"]["anclado"] is True
        assert UsuarioPreferenciaUi.objects.filter(
            usuario=user, clave="soporte_ia_fab"
        ).exists()

    def test_put_soporte_ia_fab_anclado_invalido(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "soporte_ia_fab"})
        response = auth_client.put(
            url, {"valor": {"anclado": "si"}}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_put_y_get_columnas_tabla(self, auth_client, user):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "columnas_tabla"})
        payload = {
            "valor": {
                "productos": ["descripcion", "tarifa_iva", "grupo"],
                "formas-pago": ["descripcion"],
            }
        }
        put_response = auth_client.put(url, payload, format="json")
        assert put_response.status_code == status.HTTP_200_OK
        assert put_response.data["data"]["productos"] == [
            "descripcion",
            "tarifa_iva",
            "grupo",
        ]
        assert put_response.data["data"]["formas-pago"] == ["descripcion"]

        get_response = auth_client.get(url)
        assert get_response.status_code == status.HTTP_200_OK
        assert get_response.data["data"]["productos"] == [
            "descripcion",
            "tarifa_iva",
            "grupo",
        ]
        assert UsuarioPreferenciaUi.objects.filter(
            usuario=user, clave="columnas_tabla"
        ).exists()

    def test_put_columnas_tabla_forma_invalida(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "columnas_tabla"})
        response = auth_client.put(
            url, {"valor": {"productos": "descripcion"}}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_put_columnas_tabla_clave_columna_invalida(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "columnas_tabla"})
        response = auth_client.put(url, {"valor": {"productos": [123]}}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_put_y_get_dashboard_vista(self, auth_client, user):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "dashboard_vista"})
        put_response = auth_client.put(
            url, {"valor": {"vista": "3d"}}, format="json"
        )
        assert put_response.status_code == status.HTTP_200_OK
        assert put_response.data["data"]["vista"] == "3d"
        get_response = auth_client.get(url)
        assert get_response.status_code == status.HTTP_200_OK
        assert get_response.data["data"]["vista"] == "3d"
        assert UsuarioPreferenciaUi.objects.filter(
            usuario=user, clave="dashboard_vista"
        ).exists()

    def test_put_dashboard_vista_invalida(self, auth_client):
        url = reverse("api:preferencias_ui-clave", kwargs={"clave": "dashboard_vista"})
        response = auth_client.put(
            url, {"valor": {"vista": "mapa"}}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_put_y_get_factura_compra_detalle_tab(self, auth_client, user):
        url = reverse(
            "api:preferencias_ui-clave",
            kwargs={"clave": "factura_compra_detalle_tab"},
        )
        put_response = auth_client.put(
            url, {"valor": {"tab": "gastos"}}, format="json"
        )
        assert put_response.status_code == status.HTTP_200_OK
        assert put_response.data["data"]["tab"] == "gastos"
        get_response = auth_client.get(url)
        assert get_response.status_code == status.HTTP_200_OK
        assert get_response.data["data"]["tab"] == "gastos"
        assert UsuarioPreferenciaUi.objects.filter(
            usuario=user, clave="factura_compra_detalle_tab"
        ).exists()

    def test_put_factura_compra_detalle_tab_invalida(self, auth_client):
        url = reverse(
            "api:preferencias_ui-clave",
            kwargs={"clave": "factura_compra_detalle_tab"},
        )
        response = auth_client.put(
            url, {"valor": {"tab": "servicios"}}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
