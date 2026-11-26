"""Tests — detector de facturas en correo."""

from unittest.mock import patch

from ewoa.common.models.tercero import Tercero
from ewoa.inventory.services.correo_factura_compra.detector import CorreoFacturaDetector
from ewoa.inventory.services.correo_factura_compra.types import (
    CorreoAdjunto,
    CorreoEntrante,
)


def test_descarta_correo_sin_adjunto_valido():
    correo = CorreoEntrante(
        message_id="m1",
        remitente="a@b.com",
        asunto="Hola",
        fecha=None,
        adjuntos=[],
    )
    procesar, motivo, adj = CorreoFacturaDetector.evaluar_correo(correo)
    assert procesar is False
    assert motivo == "sin_adjunto_valido"
    assert adj is None


def test_acepta_pdf_con_nombre_factura():
    correo = CorreoEntrante(
        message_id="m2",
        remitente="prov@b.com",
        asunto="Factura 123",
        fecha=None,
        adjuntos=[
            CorreoAdjunto(
                nombre="factura.pdf",
                contenido=b"%PDF",
                content_type="application/pdf",
            )
        ],
    )
    procesar, motivo, adj = CorreoFacturaDetector.evaluar_correo(correo)
    assert procesar is True
    assert motivo == ""
    assert adj is not None
    assert adj.nombre == "factura.pdf"


@patch.object(
    CorreoFacturaDetector,
    "remitente_es_proveedor_conocido",
    return_value=False,
)
def test_descarta_adjunto_sin_senal_factura(_mock_proveedor):
    correo = CorreoEntrante(
        message_id="m3",
        remitente="news@marketing.com",
        asunto="Promoción semanal",
        fecha=None,
        adjuntos=[
            CorreoAdjunto(
                nombre="banner.png",
                contenido=b"x",
                content_type="image/png",
            )
        ],
    )
    procesar, motivo, adj = CorreoFacturaDetector.evaluar_correo(correo)
    assert procesar is False
    assert motivo == "no_parece_factura"
    assert adj is None


@patch.object(
    CorreoFacturaDetector,
    "remitente_es_proveedor_conocido",
    return_value=False,
)
def test_rechaza_pdf_generico_sin_senal_factura(_mock_proveedor):
    correo = CorreoEntrante(
        message_id="m4",
        remitente="prov@b.com",
        asunto="Adjunto",
        fecha=None,
        adjuntos=[
            CorreoAdjunto(
                nombre="archivo.pdf",
                contenido=b"%PDF",
                content_type="application/pdf",
            )
        ],
    )
    procesar, motivo, _ = CorreoFacturaDetector.evaluar_correo(correo)
    assert procesar is False
    assert motivo == "no_parece_factura"


@patch.object(
    CorreoFacturaDetector,
    "remitente_es_proveedor_conocido",
    return_value=False,
)
def test_rechaza_desprendible_pago(_mock_proveedor):
    correo = CorreoEntrante(
        message_id="m5",
        remitente="nomina@empresa.com",
        asunto="Desprendible de pago 15 de Mayo de 2025",
        fecha=None,
        adjuntos=[
            CorreoAdjunto(
                nombre="DesprendiblePago_20250515_9.pdf",
                contenido=b"%PDF",
                content_type="application/pdf",
            )
        ],
    )
    procesar, motivo, adj = CorreoFacturaDetector.evaluar_correo(correo)
    assert procesar is False
    assert motivo == "tipo_correo_excluido"
    assert adj is None


@patch.object(
    CorreoFacturaDetector,
    "remitente_es_proveedor_conocido",
    return_value=False,
)
def test_rechaza_suscripcion_apple(_mock_proveedor):
    correo = CorreoEntrante(
        message_id="m6b",
        remitente="no-reply@email.apple.com",
        asunto="Suscripción confirmada",
        fecha=None,
        adjuntos=[
            CorreoAdjunto(
                nombre="recibo.pdf",
                contenido=b"%PDF",
                content_type="application/pdf",
            )
        ],
    )
    procesar, motivo, adj = CorreoFacturaDetector.evaluar_correo(correo)
    assert procesar is False
    assert motivo == "tipo_correo_excluido"
    assert adj is None


@patch.object(
    CorreoFacturaDetector,
    "remitente_es_proveedor_conocido",
    return_value=False,
)
def test_rechaza_extracto_bancario(_mock_proveedor):
    correo = CorreoEntrante(
        message_id="m6",
        remitente="banco@banco.com",
        asunto="Extracto de Cesantias Protección.",
        fecha=None,
        adjuntos=[
            CorreoAdjunto(
                nombre="PensionesCesantias_202504.pdf",
                contenido=b"%PDF",
                content_type="application/pdf",
            )
        ],
    )
    procesar, motivo, adj = CorreoFacturaDetector.evaluar_correo(correo)
    assert procesar is False
    assert motivo == "tipo_correo_excluido"
    assert adj is None


@patch.object(
    CorreoFacturaDetector,
    "remitente_es_proveedor_conocido",
    return_value=False,
)
def test_acepta_asunto_factura_de_compra_con_pdf(_mock_proveedor):
    correo = CorreoEntrante(
        message_id="m7",
        remitente="externo@proveedor.com",
        asunto="factura de compra",
        fecha=None,
        adjuntos=[
            CorreoAdjunto(
                nombre="documento.pdf",
                contenido=b"%PDF",
                content_type="application/pdf",
            )
        ],
    )
    procesar, motivo, adj = CorreoFacturaDetector.evaluar_correo(correo)
    assert procesar is True
    assert motivo == ""
    assert adj is not None


def test_rechaza_adjunto_no_factura():
    adj = CorreoAdjunto(
        nombre="nota.txt",
        contenido=b"texto",
        content_type="text/plain",
    )
    assert CorreoFacturaDetector.es_adjunto_valido(adj) is False


def test_extrae_email_remitente():
    email = CorreoFacturaDetector.extraer_email_remitente(
        "Proveedor SAS <facturas@proveedor.com>"
    )
    assert email == "facturas@proveedor.com"


def test_descarte_sin_adjunto_si_requiere_auditoria():
    assert (
        CorreoFacturaDetector.descarte_requiere_auditoria("sin_adjunto_valido") is True
    )
    assert (
        CorreoFacturaDetector.descarte_requiere_auditoria("no_parece_factura") is True
    )


def test_descarte_tipo_correo_excluido_si_requiere_auditoria():
    assert (
        CorreoFacturaDetector.descarte_requiere_auditoria("tipo_correo_excluido")
        is True
    )


@patch("ewoa.inventory.services.correo_factura_compra.detector.Tercero.objects.filter")
def test_remitente_proveedor_usa_emails_tercero(mock_filter):
    mock_filter.return_value.exists.return_value = True
    assert (
        CorreoFacturaDetector.remitente_es_proveedor_conocido(
            "Proveedor SAS <facturas@proveedor.com>"
        )
        is True
    )
    mock_filter.assert_called_once_with(
        es_proveedor=True,
        activo=True,
        emails_tercero__email__iexact="facturas@proveedor.com",
    )


@patch.object(
    CorreoFacturaDetector,
    "remitente_es_proveedor_conocido",
    return_value=True,
)
def test_proveedor_conocido_acepta_pdf_generico(_mock_proveedor):
    correo = CorreoEntrante(
        message_id="m8",
        remitente="facturas@proveedor.com",
        asunto="Documento adjunto",
        fecha=None,
        adjuntos=[
            CorreoAdjunto(
                nombre="archivo.pdf",
                contenido=b"%PDF",
                content_type="application/pdf",
            )
        ],
    )
    procesar, motivo, adj = CorreoFacturaDetector.evaluar_correo(correo)
    assert procesar is True
    assert motivo == ""
    assert adj is not None
