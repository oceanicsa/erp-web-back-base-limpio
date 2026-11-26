"""
Errores personalizados para eventos de documentos electrónicos.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class EventoDocumentoElectronicoError(APIException):
    """Error base para eventos de documento electrónico."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en evento documento electrónico"
    default_code = "evento_doc_elec_error"

    def __init__(self, message=None, code=None, status_code=None):
        detail = {
            "message": message or self.default_detail,
            "errors": [
                {
                    "code": code or self.default_code,
                    "message": message or self.default_detail,
                }
            ],
        }
        if status_code:
            self.status_code = status_code
        super().__init__(detail=detail)


class EventoDocumentoNoEncontradoError(EventoDocumentoElectronicoError):
    """Documento no existe."""

    status_code = status.HTTP_404_NOT_FOUND
    default_code = "EVENTO_DOC_001"

    def __init__(self, message="Documento no encontrado"):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_404_NOT_FOUND,
        )


class EventoDocumentoNoElectronicoError(EventoDocumentoElectronicoError):
    """Documento no es electrónico."""

    default_code = "EVENTO_DOC_002"

    def __init__(self, message="El documento no es electrónico"):
        super().__init__(message=message, code=self.default_code)


class EventoSinCufeNiXmlError(EventoDocumentoElectronicoError):
    """Documento no tiene CUFE ni XML."""

    default_code = "EVENTO_DOC_003"

    def __init__(
        self, message="El documento debe tener CUFE o XML para enviar eventos"
    ):
        super().__init__(message=message, code=self.default_code)


class EventoDocumentoNoCreditoError(EventoDocumentoElectronicoError):
    """Documento no es a crédito."""

    default_code = "EVENTO_DOC_004"

    def __init__(self, message="Solo se pueden enviar eventos en facturas a crédito"):
        super().__init__(message=message, code=self.default_code)


class EventoSecuenciaError(EventoDocumentoElectronicoError):
    """Evento fuera de secuencia."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "EVENTO_DOC_005"

    def __init__(self, message="Evento fuera de orden o secuencia inválida"):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_409_CONFLICT,
        )


class EventoYaEnviadoError(EventoDocumentoElectronicoError):
    """Evento ya fue enviado."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "EVENTO_DOC_006"

    def __init__(self, message="El evento ya fue enviado anteriormente"):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_409_CONFLICT,
        )


class EventoRechazoSinTipoError(EventoDocumentoElectronicoError):
    """Reclamo sin tipo_rechazo."""

    default_code = "EVENTO_DOC_007"

    def __init__(self, message="El evento RECLAMO requiere tipo_rechazo"):
        super().__init__(message=message, code=self.default_code)


class EventoAceptacionConRechazoError(EventoDocumentoElectronicoError):
    """Intentar aceptar documento rechazado."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "EVENTO_DOC_008"

    def __init__(self, message="No se puede enviar aceptación en documento rechazado"):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_409_CONFLICT,
        )


class EventoRechazoConAceptacionError(EventoDocumentoElectronicoError):
    """Intentar rechazar documento aceptado."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "EVENTO_DOC_009"

    def __init__(self, message="No se puede enviar rechazo en documento ya aceptado"):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_409_CONFLICT,
        )


class EventoXmlSinAttachedDocumentError(EventoDocumentoElectronicoError):
    """XML sin AttachedDocument."""

    default_code = "EVENTO_DOC_010"

    def __init__(self, message="El XML del documento no tiene AttachedDocument válido"):
        super().__init__(message=message, code=self.default_code)


class EventoAceptacionTacitaNoAplicaError(EventoDocumentoElectronicoError):
    """Aceptación Tácita solo aplica a factura de venta."""

    default_code = "EVENTO_DOC_012"

    def __init__(
        self,
        message="Aceptación Tácita solo aplica a factura de venta, no a factura de compra",
    ):
        super().__init__(message=message, code=self.default_code)


class EventoDocumentoEstadoInvalidoError(EventoDocumentoElectronicoError):
    """Documento no está en estado válido para enviar eventos."""

    default_code = "EVENTO_DOC_013"

    def __init__(
        self,
        message="El documento debe estar enviado a DIAN (estado ENVIADO) para recibir eventos",
    ):
        super().__init__(message=message, code=self.default_code)


class EventoDocumentoEnUsoError(EventoDocumentoElectronicoError):
    """Documento en uso por otra transacción."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "EVENTO_DOC_014"

    def __init__(
        self,
        message="El documento está siendo procesado por otro usuario. Intente nuevamente.",
    ):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_409_CONFLICT,
        )


class EventoPermisoDenegadoError(EventoDocumentoElectronicoError):
    """Sin permisos."""

    status_code = status.HTTP_403_FORBIDDEN
    default_code = "EVENTO_DOC_011"

    def __init__(
        self, message="No tiene permisos para enviar eventos en este documento"
    ):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_403_FORBIDDEN,
        )


class EventoAceptacionTacitaSinAcuseError(EventoDocumentoElectronicoError):
    """Aceptación Tácita requiere Acuse de Recibo previo."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "EVENTO_DOC_015"

    def __init__(
        self,
        message="Debe existir el evento Acuse de Recibo antes de enviar Aceptación Tácita",
    ):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_409_CONFLICT,
        )


class EventoAceptacionTacitaDiasHabilesError(EventoDocumentoElectronicoError):
    """Aceptación Tácita requiere 3 días hábiles después del Recibo del bien."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "EVENTO_DOC_016"

    def __init__(
        self,
        message=(
            "Aún no se cumplen los 3 días hábiles desde el Recibo del bien/servicio. "
            "Debe esperar a que transcurran esos 3 días hábiles para enviar la "
            "Aceptación tácita."
        ),
    ):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_409_CONFLICT,
        )


class EventoAceptacionTacitaConAceptacionExpresaError(EventoDocumentoElectronicoError):
    """Aceptación Tácita no puede enviarse si existe Aceptación Expresa."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "EVENTO_DOC_017"

    def __init__(
        self,
        message="No se puede enviar Aceptación Tácita si ya existe Aceptación Expresa",
    ):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_409_CONFLICT,
        )


class EventoNoPermitidoFacturaCompraError(EventoDocumentoElectronicoError):
    """Evento no permitido para factura de compra."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "EVENTO_DOC_018"

    def __init__(self, message="Este evento no está permitido para facturas de compra"):
        super().__init__(
            message=message,
            code=self.default_code,
            status_code=status.HTTP_409_CONFLICT,
        )


# Compatibilidad hacia atrás para tests/código legado.
class EventoAceptacionTacitaPlazoInsuficienteError(
    EventoAceptacionTacitaDiasHabilesError
):
    """Alias legado de EventoAceptacionTacitaDiasHabilesError."""


class EventoNoPermitidoParaTipoDocumentoError(EventoNoPermitidoFacturaCompraError):
    """Alias legado de EventoNoPermitidoFacturaCompraError."""
