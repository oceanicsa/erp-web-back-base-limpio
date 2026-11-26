"""
Checkout cliente — FacturacionQrTerceroService.
"""

# pylint: disable=redefined-outer-name

from unittest.mock import patch

import pytest

from ewoa.common.tests.factories import (
    CiudadFactory,
    TerceroFactory,
    TipoDeIdentificacionFactory,
)
from ewoa.facturacion_qr.errors.errores_facturacion_qr import (
    FacturacionQrValidationError,
)
from ewoa.facturacion_qr.services.facturacion_qr_tercero_service import (
    FacturacionQrTerceroService,
)
from ewoa.inventory.models.documentos import Documento, OrigenChoices
from ewoa.inventory.tests.factories import DocumentoFactory

RUTA_GET_QR_USER = (
    "ewoa.facturacion_qr.services.facturacion_qr_tercero_service.get_qr_service_user"
)


def test_nombres_tercero_payload_cuatro_partes():
    # pylint: disable=protected-access
    data = FacturacionQrTerceroService._nombres_tercero_payload(
        {"nombre": "David Alejandro Osorio Martinez"}
    )
    assert data == {
        "primerNombre": "David",
        "segundoNombre": "Alejandro",
        "apellido": "Osorio",
        "segundoApellido": "Martinez",
    }


@pytest.mark.django_db
def test_resolve_or_create_parte_nombre_completo_largo(fqr_tienda, user):
    from ewoa.common.models.tercero import Tercero

    user.empresa_id = fqr_tienda.empresa.id
    user.is_superuser = True
    user.save(update_fields=["empresa_id", "is_superuser"])
    tipo_id = TipoDeIdentificacionFactory()
    CiudadFactory()
    with patch(RUTA_GET_QR_USER, return_value=user):
        tercero = FacturacionQrTerceroService.resolve_or_create(
            user,
            {
                "numero_documento": "1088247459",
                "tipo_identificacion_id": tipo_id.id,
                "nombre": "David Alejandro Osorio Martinez",
                "correo": "dosorio@oceanicsa.com",
                "celular": "3136243054",
            },
        )
    tercero.refresh_from_db()
    assert tercero.nombre_1 == "David"
    assert tercero.nombre_2 == "Alejandro"
    assert tercero.apellido_1 == "Osorio"
    assert tercero.apellido_2 == "Martinez"
    assert Tercero.objects.filter(identificacion="1088247459").exists()


@pytest.mark.django_db
def test_resolve_or_create_tercero_email_con_envio_fe(fqr_tienda, user):
    from ewoa.common.models.tercero import TerceroEmail

    user.empresa_id = fqr_tienda.empresa.id
    user.is_superuser = True
    user.save(update_fields=["empresa_id", "is_superuser"])
    tipo_id = TipoDeIdentificacionFactory()
    ciudad = CiudadFactory()
    with patch(RUTA_GET_QR_USER, return_value=user):
        tercero = FacturacionQrTerceroService.resolve_or_create(
            user,
            {
                "numero_documento": "800999888",
                "tipo_identificacion_id": tipo_id.id,
                "nombre": "Comprador",
                "apellido": "Web",
                "correo": "comprador.tv@example.com",
                "celular": "3001234567",
                "ciudad_id": ciudad.id,
            },
        )
    row = TerceroEmail.objects.get(tercero=tercero, email="comprador.tv@example.com")
    assert row.envio_factura_electronica is True


@pytest.mark.django_db
def test_resolve_or_create_reusa_tercero_descripcion_duplicada(fqr_tienda, user):
    user.empresa_id = fqr_tienda.empresa.id
    user.is_superuser = True
    user.save(update_fields=["empresa_id", "is_superuser"])
    tipo_id = TipoDeIdentificacionFactory()
    existente = TerceroFactory(
        identificacion="900111000",
        tipo_identificacion=tipo_id,
        nombre_1="PRUEBAS",
        nombre_2="PG",
        apellido_1="PRUEBAS",
        apellido_2="PG",
    )
    existente.refresh_from_db()
    with patch(RUTA_GET_QR_USER, return_value=user):
        tercero = FacturacionQrTerceroService.resolve_or_create(
            user,
            {
                "numero_documento": "900222000",
                "tipo_identificacion_id": tipo_id.id,
                "nombre": "PRUEBAS PG PRUEBAS PG",
                "correo": "reuse@example.com",
                "celular": "3001112233",
            },
        )
    assert tercero.id == existente.id


@pytest.mark.django_db
def test_aplicar_datos_documento_asigna_tercero(fqr_tienda, fqr_pedido):
    doc_id = fqr_pedido["data"]["documento_id"]
    tipo_id = TipoDeIdentificacionFactory()
    TerceroFactory(identificacion="900123456", tipo_identificacion=tipo_id)
    result = FacturacionQrTerceroService.aplicar_datos_documento(
        fqr_tienda.token,
        doc_id,
        {
            "numero_documento": "900123456",
            "tipo_identificacion_id": tipo_id.id,
            "nombre": "Cliente TV",
            "apellido": "Prueba",
        },
    )
    documento = Documento.objects.get(pk=doc_id)
    assert result["data"]["tercero_id"] == documento.tercero_id
    assert documento.tercero_id is not None


@pytest.mark.django_db
def test_aplicar_datos_rechaza_documento_sin_marker(fqr_tienda):
    documento = DocumentoFactory(
        mesa=None,
        observaciones="sin marker",
        tipo_de_documento=fqr_tienda.tipo_doc,
    )
    tipo_id = TipoDeIdentificacionFactory()
    with pytest.raises(FacturacionQrValidationError):
        FacturacionQrTerceroService.aplicar_datos_documento(
            fqr_tienda.token,
            documento.id,
            {
                "numero_documento": "800111222",
                "tipo_identificacion_id": tipo_id.id,
                "nombre": "X",
            },
        )


@pytest.mark.django_db
def test_aplicar_datos_rechaza_token_sesion_distinto(fqr_tienda):
    documento = DocumentoFactory(
        mesa=None,
        facturacion_qr_public_token="otro-token",
        origen=OrigenChoices.TIENDA_VIRTUAL,
        tipo_de_documento=fqr_tienda.tipo_doc,
    )
    tipo_id = TipoDeIdentificacionFactory()
    with pytest.raises(FacturacionQrValidationError) as exc:
        FacturacionQrTerceroService.aplicar_datos_documento(
            fqr_tienda.token,
            documento.id,
            {
                "numero_documento": "800111222",
                "tipo_identificacion_id": tipo_id.id,
                "nombre": "X",
            },
        )
    assert exc.value.detail["errors"][0]["field"] == "documento_id"
