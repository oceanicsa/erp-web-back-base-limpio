import pytest

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
)
from ewoa.users.tests.factories import UserFactory

URL_IMPRIMIR_DOC = "/api/contabilidad/documentos-ct/{id}/imprimir/"


@pytest.mark.django_db
def test_imprimir_documento_individual_retorna_pdf(api_client, admin):
    api_client.force_authenticate(user=admin)
    documento = DocumentoCtFactory(usuario=admin, prefijo="NC", numero_documento=100)
    cuenta = PlanDeCuentasFactory()
    DocumentoCtItemFactory(
        documento=documento,
        cuenta_contable=cuenta,
        numero_item=1,
        debito_credito=DebitoCreditoChoices.DEBITO,
        valor_movimiento="1000.00",
    )
    DocumentoCtItemFactory(
        documento=documento,
        cuenta_contable=cuenta,
        numero_item=2,
        debito_credito=DebitoCreditoChoices.CREDITO,
        valor_movimiento="1000.00",
    )

    response = api_client.get(URL_IMPRIMIR_DOC.format(id=documento.id))

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0


@pytest.mark.django_db
def test_imprimir_documento_individual_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    documento = DocumentoCtFactory()

    response = api_client.get(URL_IMPRIMIR_DOC.format(id=documento.id))

    assert response.status_code == 403
