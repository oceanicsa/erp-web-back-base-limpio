import pytest

from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.tests.factories import (
    TipoInventarioRetencionCuentaContableFactory,
)

URL = "/api/contabilidad/tipo-inventario-retencion-cuenta-contable/"
MENSAJE_OK = "Tipo Inventario - Retenciones - Cuentas contables"


@pytest.mark.django_db
def test_delete_ok_elimina_grupo(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoInventarioRetencionCuentaContableFactory()
    clase = registro.clase_documento
    response = api_client.delete(f"{URL}{clase}/")
    assert response.status_code == 200
    assert response.data["message"] == MENSAJE_OK
    assert response.data["data"]["id"] == clase
    assert not TipoInventarioRetencionCuentaContable.objects.filter(
        clase_documento=clase
    ).exists()


@pytest.mark.django_db
def test_delete_no_encontrado(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.delete(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TINVRETE_003"
