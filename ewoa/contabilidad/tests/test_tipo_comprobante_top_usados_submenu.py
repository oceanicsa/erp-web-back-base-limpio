from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from ewoa.contabilidad.models.documento_ct import EstadoEdicionDocumentoCtChoices
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, TipoComprobanteFactory

URL = "/api/contabilidad/tipos-comprobantes/top-usados-submenu/"


def _doc_cerrado(*, usuario, tipo_comprobante, dias_atras=1):
    fecha = timezone.localdate() - timedelta(days=dias_atras)
    return DocumentoCtFactory(
        usuario=usuario,
        tipo_comprobante=tipo_comprobante,
        anulado=False,
        estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
        anio=fecha.year,
        mes=fecha.month,
        dia=fecha.day,
        fecha_texto=fecha.isoformat(),
        total_debitos=Decimal("100"),
        total_creditos=Decimal("100"),
    )


@pytest.mark.django_db
def test_top_usados_submenu_vacio_retorna_defaults(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(
        codigo="NB",
        descripcion="Notas Bancarias",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
    )
    TipoComprobanteFactory(
        codigo="RC",
        descripcion="Reembolsos Caja Menor",
        clase_documento=ClaseDocumentoComprobanteChoices.REEMBOLSOS_CAJA_MENOR,
    )

    response = api_client.get(URL)

    assert response.status_code == 200
    data = response.data["data"]
    assert len(data) == 2
    assert [item["codigo"] for item in data] == ["NB", "RC"]
    assert all(item["veces_usado"] == 0 for item in data)


@pytest.mark.django_db
def test_top_usados_submenu_ordena_por_frecuencia_usuario(api_client, admin):
    api_client.force_authenticate(user=admin)

    tipo_nb = TipoComprobanteFactory(
        codigo="NB",
        descripcion="Notas Bancarias",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
    )
    tipo_rc = TipoComprobanteFactory(
        codigo="RC",
        descripcion="Reembolsos Caja Menor",
        clase_documento=ClaseDocumentoComprobanteChoices.REEMBOLSOS_CAJA_MENOR,
    )
    tipo_nc = TipoComprobanteFactory(
        codigo="NC",
        descripcion="Nota Contable",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
    )

    for _ in range(3):
        _doc_cerrado(usuario=admin, tipo_comprobante=tipo_nb, dias_atras=2)
    _doc_cerrado(usuario=admin, tipo_comprobante=tipo_rc, dias_atras=1)
    _doc_cerrado(usuario=admin, tipo_comprobante=tipo_nc, dias_atras=1)

    response = api_client.get(URL)

    assert response.status_code == 200, response.data
    data = response.data["data"]
    assert len(data) == 3
    assert data[0]["codigo"] == "NB"
    assert data[0]["veces_usado"] == 3
    assert data[0]["orden"] == 1
    codigos_resto = {item["codigo"] for item in data[1:]}
    assert codigos_resto == {"RC", "NC"}


@pytest.mark.django_db
def test_top_usados_submenu_solo_cuenta_documentos_del_usuario(api_client, admin):
    from ewoa.users.tests.factories import UserFactory

    otro_usuario = UserFactory()
    api_client.force_authenticate(user=admin)

    tipo_nb = TipoComprobanteFactory(
        codigo="NB",
        descripcion="Notas Bancarias",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
    )
    TipoComprobanteFactory(
        codigo="RC",
        descripcion="Reembolsos Caja Menor",
        clase_documento=ClaseDocumentoComprobanteChoices.REEMBOLSOS_CAJA_MENOR,
    )

    for _ in range(5):
        _doc_cerrado(usuario=otro_usuario, tipo_comprobante=tipo_nb, dias_atras=1)

    response = api_client.get(URL)

    assert response.status_code == 200
    data = response.data["data"]
    assert len(data) == 2
    assert all(item["veces_usado"] == 0 for item in data)
