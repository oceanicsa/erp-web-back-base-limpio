"""Tests — mensajes de auditoría de correos factura compra."""

from types import SimpleNamespace

from django.db import IntegrityError

from ewoa.inventory.errors.errores_documento import DocumentoCreateError
from ewoa.inventory.models.correo_factura_compra import EstadoCorreoFacturaLogChoices
from ewoa.inventory.services.correo_factura_compra.audit_mensajes import (
    es_detalle_tecnico,
    mensaje_descarte,
    mensaje_desde_texto_tecnico,
    mensaje_error_procesamiento,
    resolver_detalle_log,
)
from ewoa.inventory.services.factura_lectura_ia_service import (
    FacturaCupoAgotadoError,
    FacturaLecturaError,
    FacturaLecturaInactivaError,
)


def _log(**kwargs):
    defaults = {
        "estado": "",
        "motivo_descarte": "",
        "error_detalle": "",
        "adjunto_nombre": "",
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_mensaje_descarte_sin_adjunto_valido():
    msg = mensaje_descarte("sin_adjunto_valido")
    assert "PDF" in msg or "pdf" in msg.lower()
    assert "JPG" in msg or "PNG" in msg


def test_mensaje_descarte_con_adjunto():
    msg = mensaje_descarte("sin_adjunto_valido", adjunto_nombre="factura.pdf")
    assert "factura.pdf" in msg


def test_mensaje_error_factura_lectura_pdf_danado():
    exc = FacturaLecturaError("El archivo no es un PDF válido o está dañado.")
    msg = mensaje_error_procesamiento(exc, adjunto_nombre="doc.pdf")
    assert "PDF válido" in msg or "dañado" in msg
    assert "doc.pdf" in msg


def test_mensaje_error_cupo_agotado():
    exc = FacturaCupoAgotadoError(consumo=10, limite=10)
    msg = mensaje_error_procesamiento(exc)
    assert "límite mensual" in msg.lower()


def test_mensaje_error_lectura_inactiva():
    msg = mensaje_error_procesamiento(FacturaLecturaInactivaError())
    assert "habilitada" in msg.lower()


def test_mensaje_error_adjunto_grande():
    exc = ValueError("El adjunto supera el tamaño máximo permitido (15 MB).")
    msg = mensaje_error_procesamiento(exc, adjunto_nombre="grande.pdf")
    assert "15 MB" in msg


def test_mensaje_error_sin_tipo_documento():
    exc = ValueError("No hay tipo de documento factura compra activo.")
    msg = mensaje_error_procesamiento(exc)
    assert "tipo de documento" in msg.lower()


def test_mensaje_error_openai_runtime():
    exc = RuntimeError("OPENAI_API_KEY no está configurado en settings.")
    msg = mensaje_error_procesamiento(exc)
    assert "administrador" in msg.lower()


def test_mensaje_error_integrity():
    msg = mensaje_error_procesamiento(IntegrityError("duplicate key"))
    assert "Ya existe" in msg


def test_mensaje_error_documento_create():
    exc = DocumentoCreateError(
        mensaje="No se pudo asignar consecutivo.",
        solucion="Revise consecutivos.",
    )
    msg = mensaje_error_procesamiento(exc)
    assert "consecutivo" in msg.lower() or "crear" in msg.lower()


def test_legacy_tecnico_integrityerror_str():
    raw = "IntegrityError: duplicate key value violates unique constraint"
    assert es_detalle_tecnico(raw) is True
    msg = mensaje_desde_texto_tecnico(raw)
    assert "Ya existe" in msg


def test_legacy_amigable_se_conserva():
    raw = "El PDF está protegido con contraseña."
    assert es_detalle_tecnico(raw) is False
    msg = mensaje_desde_texto_tecnico(raw, adjunto_nombre="f.pdf")
    assert "contraseña" in msg.lower()


def test_resolver_detalle_procesado():
    log = _log(estado=EstadoCorreoFacturaLogChoices.PROCESADO)
    assert "registrada correctamente" in resolver_detalle_log(log).lower()


def test_resolver_detalle_revision_manual():
    log = _log(estado=EstadoCorreoFacturaLogChoices.REVISION_MANUAL)
    msg = resolver_detalle_log(log)
    assert "revisar" in msg.lower()


def test_resolver_detalle_descartado():
    log = _log(
        estado=EstadoCorreoFacturaLogChoices.DESCARTADO,
        motivo_descarte="no_parece_factura",
    )
    assert "no parece" in resolver_detalle_log(log).lower()


def test_resolver_detalle_error_legacy():
    log = _log(
        estado=EstadoCorreoFacturaLogChoices.ERROR,
        error_detalle="RuntimeError: OPENAI_API_KEY no está configurado",
        adjunto_nombre="factura.pdf",
    )
    msg = resolver_detalle_log(log)
    assert "administrador" in msg.lower()


def test_resolver_bodega_desde_item():
    from types import SimpleNamespace

    from ewoa.inventory.serializers.correo_factura_compra import (
        resolver_bodega_documento_referencia,
    )

    bodega = SimpleNamespace(descripcion="Bodega Principal")
    item = SimpleNamespace(bodega=bodega, numero_item=1)
    doc = SimpleNamespace(
        prefijo="SN",
        _prefetched_objects_cache={"documentos_items": [item]},
    )
    assert resolver_bodega_documento_referencia(doc) == "Bodega Principal"


def test_legacy_nameerror_configuracion_general():
    raw = "«factura.pdf»: name 'ConfiguracionGeneral' is not defined"
    assert es_detalle_tecnico(raw) is True
    msg = mensaje_desde_texto_tecnico(raw, adjunto_nombre="factura.pdf")
    assert "ConfiguracionGeneral" not in msg
    assert "configuración" in msg.lower() or "interno" in msg.lower()


def test_resolver_detalle_error_amigable_guardado():
    log = _log(
        estado=EstadoCorreoFacturaLogChoices.ERROR,
        error_detalle="El archivo no es un PDF válido o está dañado.",
        adjunto_nombre="factura.pdf",
    )
    msg = resolver_detalle_log(log)
    assert "PDF válido" in msg or "dañado" in msg
