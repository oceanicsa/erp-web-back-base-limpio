"""
Errores personalizados para Documento
"""

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import APIException

FIELD_DOCUMENTO = "documento"


class DocumentoError(APIException):
    """Clase base para errores de Documento"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en operación de Documento"
    default_code = "documento_error"


class DocumentoPermissionError(DocumentoError):
    """Error cuando el usuario no tiene permisos"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para acceder a documentos"
    default_code = "documento_permission_error"

    def __init__(self, action="create", detail=None, code=None):
        if detail is None:
            action_map = {
                "create": "crear",
                "update": "modificar",
                "read": "consultar",
                "delete": "eliminar",
            }
            action_text = action_map.get(action, "crear")

            detail = {
                "message": f"No tiene permiso para {action_text} documentos",
                "errors": [
                    {
                        "code": "DOCINV_001",
                        "message": f"No tiene permiso para {action_text} documentos.",
                        "solution": "Comunicarse con el administrador y solicitar permiso para acceder crear documentos de inventarios.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoAlreadyExistsError(DocumentoError):
    """Error cuando el documento ya existe"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Documento ya existente"
    default_code = "documento_already_exists"

    def __init__(
        self,
        tipo_documento=None,
        prefijo=None,
        numero_documento=None,
        tercero=None,
        documento_externo=None,
        detail=None,
        code=None,
    ):
        if detail is None:
            # Si es por documento externo (tipo 4 o 7)
            if tercero and documento_externo:
                mensaje = f"El documento ya está registrado para el proveedor {tercero}"
            # Si es por unicidad general (tipo_documento + prefijo + numero_documento)
            elif prefijo and numero_documento:
                mensaje = f"Ya existe el documento {prefijo}-{numero_documento}"
            else:
                mensaje = "Ya existe el documento."

            detail = {
                "message": "Documento ya existente",
                "errors": [
                    {
                        "code": "DOCINV_002",
                        "message": mensaje,
                        "solution": "Verificar los datos.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoRequiredFieldError(DocumentoError):
    """Error cuando falta un campo requerido"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "documento_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            campo_nombre = campo if campo else "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "DOCINV_004",
                        "message": "Se debe proporcionar un valor y ser válido.",
                        "solution": f"Proporcione un valor válido para el campo {campo_nombre}.",
                        "field": campo_nombre,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoCreateError(DocumentoError):
    """Error al crear documento"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear documento"
    default_code = "documento_create_error"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear documento",
                "errors": [
                    {
                        "code": "DOCINV_006",
                        "message": mensaje or "Error al crear documento.",
                        "solution": solucion
                        or "Verificar documento no se haya eliminado. Recargar datos.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoPrefijoBodegaError(DocumentoError):
    """El prefijo del documento no corresponde a la bodega asignada al usuario."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Prefijo no permitido para la bodega del usuario"
    default_code = "documento_prefijo_bodega_error"

    def __init__(self, action: str = "read", detail=None, code=None):
        if detail is None:
            action_map = {
                "create": "crear",
                "update": "modificar",
                "read": "consultar",
                "delete": "eliminar",
            }
            action_text = action_map.get(action, "consultar")
            detail = {
                "message": "Prefijo no permitido para su bodega",
                "errors": [
                    {
                        "code": "DOCINV_052",
                        "message": (
                            f"No puede {action_text} documentos con un prefijo distinto "
                            "al de la bodega asignada a su usuario."
                        ),
                        "solution": (
                            "Use el prefijo de su bodega actual o solicite al "
                            "administrador un cambio de bodega."
                        ),
                        "field": "prefijo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoNotFoundError(DocumentoError):
    """Error cuando no se encuentra el documento"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló documento"
    default_code = "documento_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló documento",
                "errors": [
                    {
                        "code": "DOCINV_003",
                        "message": "No existe documento",
                        "solution": "Verificar documento no se haya eliminado. Recargar datos.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoUpdateError(DocumentoError):
    """Error al actualizar documento"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al actualizar documento"
    default_code = "documento_update_error"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al actualizar documento",
                "errors": [
                    {
                        "code": "DOCINV_007",
                        "message": mensaje or "Error al actualizar documento.",
                        "solution": solucion
                        or "Verificar documento no se haya eliminado. Recargar datos.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoCorreoClasificacionPendienteError(DocumentoError):
    """Factura por correo sin clasificación gasto/inventario confirmada."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Clasificación de compra pendiente"
    default_code = "documento_correo_clasificacion_pendiente"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Clasificación de compra pendiente",
                "errors": [
                    {
                        "code": "DOCINV_CORREO_001",
                        "message": mensaje
                        or (
                            "La factura llegó por correo y aún no tiene confirmada "
                            "la clasificación gasto o inventario."
                        ),
                        "solution": solucion
                        or (
                            "Abra el documento, elija «Tipo de compra» y pulse "
                            "«Confirmar clasificación» antes de cerrar edición o contabilizar."
                        ),
                        "field": "clasificacion_compra_estado",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoCorreoRevisionPendienteError(DocumentoError):
    """Factura por correo con lectura IA incompleta o pendiente de revisión."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Revisión de factura por correo pendiente"
    default_code = "documento_correo_revision_pendiente"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Revisión de factura por correo pendiente",
                "errors": [
                    {
                        "code": "DOCINV_CORREO_002",
                        "message": mensaje
                        or (
                            "La factura llegó por correo y aún requiere revisión "
                            "manual de la lectura con IA."
                        ),
                        "solution": solucion
                        or (
                            "Complete la homologación de proveedor, productos o gastos "
                            "y verifique los datos antes de cerrar edición o contabilizar."
                        ),
                        "field": "requiere_revision_correo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoDeleteError(DocumentoError):
    """Error al eliminar documento"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar documento"
    default_code = "documento_delete_error"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar documento",
                "errors": [
                    {
                        "code": "DOCINV_008",
                        "message": mensaje or "Error al eliminar documento.",
                        "solution": solucion
                        or "Verifique los datos e intente nuevamente",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInUseError(DocumentoError):
    """Error cuando el documento está siendo usado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Documento está siendo usado, no se permite eliminar"
    default_code = "documento_in_use"

    def __init__(
        self,
        tipo_documento=None,
        prefijo=None,
        numero_documento=None,
        detail=None,
        code=None,
    ):
        if detail is None:
            mensaje = (
                f"El documento está siendo usado {tipo_documento}: {prefijo}-{numero_documento}"
                if tipo_documento and prefijo and numero_documento
                else "El documento está siendo usado"
            )
            detail = {
                "message": "Documento está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "DOCINV_005",
                        "message": mensaje,
                        "solution": "Verificar los datos.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoNotEditableError(DocumentoError):
    """Error cuando el documento no es editable"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Estado no editable"
    default_code = "DOCINV_009"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Estado no editable",
                "errors": [
                    {
                        "code": "DOCINV_009",
                        "message": "El documento no se puede editar en su estado actual.",
                        "solution": "Verifique el estado del documento e intente nuevamente.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoNoAnulableError(DocumentoNotEditableError):
    """Error cuando se intenta anular un documento electrónico."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "No se permite anular"
    default_code = "DOCINV_051"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se permite anular",
                "errors": [
                    {
                        "code": "DOCINV_051",
                        "message": "No se puede anular un documento electrónico.",
                        "solution": "Use el flujo de anulación/nota definido para documentos electrónicos.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoAnuladoError(DocumentoError):
    """Error cuando el documento está anulado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Documento anulado"
    default_code = "DOCINV_010"

    def __init__(self, accion: str = "editar", detail=None, code=None):
        if detail is None:
            detail = {
                "message": f"No se permite {accion}",
                "errors": [
                    {
                        "code": "DOCINV_010",
                        "message": "El documento ha sido anulado.",
                        "solution": "No es posible editar documentos anulados.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoEstadoEdicionCerradaError(DocumentoError):
    """Error cuando el documento no está en estado de edición"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El documento ha sido cerrado"
    default_code = "DOCINV_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se permite editar",
                "errors": [
                    {
                        "code": "DOCINV_007",
                        "message": "El documento ha sido cerrado.",
                        "solution": "Para editar el documento se requiere cambiar a estado en edición.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoEnviadoDianError(DocumentoError):
    """Error cuando el documento fue enviado a la DIAN"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El documento ha sido enviado a la DIAN"
    default_code = "DOCINV_050"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se permite editar",
                "errors": [
                    {
                        "code": "DOCINV_050",
                        "message": "El documento ha sido enviado a la DIAN.",
                        "solution": "No es posible editar documentos ya enviados a la DIAN.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoPeriodoCerradoError(DocumentoError):
    """Error cuando el documento pertenece a un periodo cerrado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El periodo está cerrado"
    default_code = "PER_007"

    def __init__(self, anio: int, mes: int, accion: str, detail=None, code=None):
        if detail is None:
            accion_text = accion.lower()
            detail = {
                "message": f"No se permite {accion_text}",
                "errors": [
                    {
                        "code": "PER_007",
                        "message": f"El periodo {anio}-{mes:02d} está cerrado.",
                        "solution": f"Para {accion_text} el documento se requiere abrir el periodo.",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoTipoDocumentoInactivoError(DocumentoError):
    """Error cuando el tipo de documento está inactivo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El tipo de documento está inactivo"
    default_code = "TIPDINV_007"

    def __init__(self, descripcion: str, accion: str, detail=None, code=None):
        if detail is None:
            accion_text = accion.lower()
            detail = {
                "message": f"No se permite {accion_text}",
                "errors": [
                    {
                        "code": "TIPDINV_007",
                        "message": f"El tipo de documento {descripcion} está inactivo.",
                        "solution": f"Para {accion_text} el documento se requiere activar el tipo de documento.",
                        "field": "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoTipoDocumentoNoPermitidoUsuarioError(DocumentoError):
    """Error cuando el usuario no tiene permitido el tipo de documento."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Tipo de documento no permitido para este usuario"
    default_code = "DOCINV_TIPO_DOC_USUARIO"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para usar este tipo de documento",
                "errors": [
                    {
                        "code": "DOCINV_TIPO_DOC_USUARIO",
                        "message": (
                            "Su usuario solo puede usar tipos de documento de "
                            "clase factura de venta o factura de compra."
                        ),
                        "solution": (
                            "Seleccione un tipo de documento permitido o solicite "
                            "al administrador que desactive esta restricción."
                        ),
                        "field": "tipo_de_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInvalidDataError(DocumentoError):
    """Error cuando los datos son inválidos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos inválidos"
    default_code = "DOCINV_012"

    def __init__(
        self,
        mensaje=None,
        solucion=None,
        detail=None,
        code=None,
        error_code=None,
        campo=None,
    ):
        if detail is None:
            error_code_final = error_code or "DOCINV_012"
            detail = {
                "message": mensaje or "Datos inválidos",
                "errors": [
                    {
                        "code": error_code_final,
                        "message": mensaje or "Los datos proporcionados son inválidos",
                        "solution": solucion
                        or "Verificar formato y valores de los datos.",
                        "field": campo or "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoNoResolucionError(DocumentoError):
    """Error cuando no hay resolución para el tipo de documento en la fecha"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "No hay resolución para el tipo de documento en la fecha"
    default_code = "DOCINV_020"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No hay resolución para el tipo de documento en la fecha",
                "errors": [
                    {
                        "code": "DOCINV_020",
                        "message": "No existe resolución válida para la nueva fecha",
                        "solution": "Verificar que exista una resolución para el tipo de documento en la fecha indicada",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoPeriodoError(DocumentoError):
    """Error cuando la fecha debe ser del mismo periodo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La fecha debe ser del mismo periodo"
    default_code = "DOCINV_006"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La fecha debe ser del mismo periodo",
                "errors": [
                    {
                        "code": "DOCINV_006",
                        "message": "La fecha debe ser del mismo periodo (mes)",
                        "solution": "Verificar que la fecha sea del mismo mes",
                        "field": "fecha",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoDatosNoCuadranError(DocumentoError):
    """Error cuando los datos de pago no cuadran"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos no cuadran"
    default_code = "DOCINV_006"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": mensaje or "Datos no cuadran",
                "errors": [
                    {
                        "code": "DOCINV_006",
                        "message": mensaje or "Los valores no cuadran",
                        "solution": solucion
                        or "Volver a cargar ventana de pagar o el documento.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoTarifaBolsaError(DocumentoError):
    """Error cuando no hay tarifa de bolsa definida"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "No hay tarifa de bolsa definida"
    default_code = "CFG_011"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No hay tarifa de bolsa definida",
                "errors": [
                    {
                        "code": "CFG_011",
                        "message": "No hay tarifa de bolsa definida en la configuración",
                        "solution": "Configurar la tarifa de bolsa en el sistema",
                        "field": "configuracion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoGeneracionPdfError(DocumentoError):
    """Error al generar PDF del documento"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al generar PDF del documento"
    default_code = "DOCINV_PDF_001"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al generar PDF del documento",
                "errors": [
                    {
                        "code": "DOCINV_PDF_001",
                        "message": mensaje or "Error al generar PDF del documento",
                        "solution": solucion
                        or "Verifique el formato del documento e intente nuevamente",
                        "field": "formato",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoImpresionTirillaError(DocumentoError):
    """Error al imprimir tirilla en impresora térmica"""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Error al imprimir tirilla"
    default_code = "DOCINV_PDF_002"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al imprimir tirilla",
                "errors": [
                    {
                        "code": "DOCINV_PDF_002",
                        "message": mensaje
                        or "No se encontró ninguna impresora térmica ESC/POS conectada",
                        "solution": solucion
                        or "Verifique que la impresora esté conectada (USB/Serial)",
                        "field": "impresora",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoEnvioCorreoError(DocumentoError):
    """Error al enviar correo electrónico"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al enviar correo electrónico"
    default_code = "DOCINV_EMAIL_002"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": _("Error al enviar correo electrónico"),
                "errors": [
                    {
                        "code": "DOCINV_EMAIL_002",
                        "message": mensaje or _("Error al enviar correo electrónico"),
                        "solution": solucion
                        or _(
                            "Verifique la configuración de correo e intente nuevamente"
                        ),
                        "field": "correo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoWhatsappSinTelefonoError(DocumentoError):
    """El tercero no tiene teléfono marcado para WhatsApp."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "DOCINV_WA_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": _("No se puede enviar por WhatsApp"),
                "errors": [
                    {
                        "code": "DOCINV_WA_001",
                        "message": _(
                            "El tercero no tiene un número de WhatsApp registrado"
                        ),
                        "solution": _(
                            "Registre un teléfono con indicador WhatsApp en el "
                            "perfil del tercero"
                        ),
                        "field": "telefono",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoWhatsappNoEnviadoDianError(DocumentoError):
    """El documento electrónico aún no está aceptado por la DIAN."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "DOCINV_WA_002"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": _("No se puede enviar por WhatsApp"),
                "errors": [
                    {
                        "code": "DOCINV_WA_002",
                        "message": _(
                            "El documento debe estar enviado y aceptado por la DIAN "
                            "antes de enviarlo por WhatsApp"
                        ),
                        "solution": _(
                            "Envíe el documento a facturación electrónica y espere "
                            "la respuesta de la DIAN"
                        ),
                        "field": "estado_envio",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoWhatsappLimiteAgotadoError(DocumentoError):
    """Sin cupo de envíos WhatsApp en el periodo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "DOCINV_WA_003"

    def __init__(self, limite=None, consumo=None, detail=None, code=None):
        if detail is None:
            msg_detalle = _(
                "Se alcanzó el límite de envíos por WhatsApp "
                "(%(consumo)s/%(limite)s)."
            ) % {"consumo": consumo or 0, "limite": limite or 0}
            detail = {
                "message": _("Límite de envíos por WhatsApp alcanzado"),
                "errors": [
                    {
                        "code": "DOCINV_WA_003",
                        "message": msg_detalle,
                        "solution": _(
                            "Contacte al administrador para ampliar el cupo"
                        ),
                        "field": "whatsapp_limite",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoWhatsappYaEnviadoError(DocumentoError):
    """Ya hubo un envío exitoso para este documento."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "DOCINV_WA_004"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": _("Documento ya enviado por WhatsApp"),
                "errors": [
                    {
                        "code": "DOCINV_WA_004",
                        "message": _(
                            "Este documento ya fue enviado por WhatsApp con éxito"
                        ),
                        "solution": _("No es necesario volver a enviarlo"),
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoWhatsappMicroservicioError(DocumentoError):
    """Error al comunicarse con el microservicio de WhatsApp."""

    status_code = status.HTTP_502_BAD_GATEWAY
    default_code = "DOCINV_WA_005"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": _("Error al enviar por WhatsApp"),
                "errors": [
                    {
                        "code": "DOCINV_WA_005",
                        "message": mensaje
                        or _("No se pudo completar el envío por WhatsApp"),
                        "solution": solucion
                        or _(
                            "Intente nuevamente en unos minutos. Si el problema "
                            "persiste, contacte a soporte."
                        ),
                        "field": "whatsapp",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoNoPagadoError(DocumentoError):
    """Error cuando el documento no está pagado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Documento no está pagado"
    default_code = "DOCINV_011"

    def __init__(
        self,
        tipo_documento=None,
        prefijo=None,
        numero_documento=None,
        detail=None,
        code=None,
    ):
        if detail is None:
            if tipo_documento and prefijo and numero_documento:
                mensaje = f"El documento {tipo_documento}: {prefijo}-{numero_documento} no está pagado"
            else:
                mensaje = "El documento no está pagado"

            detail = {
                "message": "Documento no está pagado",
                "errors": [
                    {
                        "code": "DOCINV_011",
                        "message": mensaje,
                        "solution": "Verificar Documento.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoPagadoError(DocumentoError):
    """Error cuando el documento ya está pagado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Documento ya está pagado"
    default_code = "DOCINV_012"

    def __init__(
        self,
        tipo_documento=None,
        prefijo=None,
        numero_documento=None,
        detail=None,
        code=None,
    ):
        if detail is None:
            if tipo_documento and prefijo and numero_documento:
                mensaje = f"El documento {tipo_documento}: {prefijo}-{numero_documento} está pagado"
            else:
                mensaje = "El documento está pagado"

            detail = {
                "message": "Documento ya está pagado",
                "errors": [
                    {
                        "code": "DOCINV_012",
                        "message": mensaje,
                        "solution": "Verificar con usuario que pagó el Documento.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoPagarPermissionError(DocumentoError):
    """Error cuando el usuario no tiene permisos para pagar el documento"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para pagar el documento"
    default_code = "DOCINV_013"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para pagar el documento",
                "errors": [
                    {
                        "code": "DOCINV_013",
                        "message": "No tiene permiso para pagar el documento",
                        "solution": "Comunicarse con el administrador y solicitar permiso para pagar documentos de inventarios.",
                        "field": FIELD_DOCUMENTO,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionTotalesPeriodoNoExisteError(DocumentoError):
    """Error cuando el período no existe"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El período no existe"
    default_code = "VERIFTOT_001"

    def __init__(self, anio=None, mes=None, detail=None, code=None):
        if detail is None:
            mensaje = (
                f"El período {anio}-{mes:02d} no existe"
                if anio is not None and mes is not None
                else "El período no existe"
            )
            detail = {
                "message": "El período no existe",
                "errors": [
                    {
                        "code": "VERIFTOT_001",
                        "message": f"{mensaje}. Verifique que el período exista en el sistema antes de ejecutar la verificación.",
                        "solution": "Verificar que el período exista en el sistema.",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionTotalesPeriodoCerradoError(DocumentoError):
    """Error cuando el período está cerrado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El período está cerrado"
    default_code = "VERIFTOT_002"

    def __init__(self, anio=None, mes=None, detail=None, code=None):
        if detail is None:
            mensaje = (
                f"El período {anio}-{mes:02d} está cerrado"
                if anio is not None and mes is not None
                else "El período está cerrado"
            )
            detail = {
                "message": "El período está cerrado",
                "errors": [
                    {
                        "code": "VERIFTOT_002",
                        "message": f"{mensaje}. Debe estar abierto para verificar totales.",
                        "solution": "Abrir el período antes de ejecutar la verificación.",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionTotalesErrorInesperadoError(DocumentoError):
    """Error inesperado durante la verificación de totales"""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Error inesperado durante la verificación de totales"
    default_code = "VERIFTOT_003"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error inesperado durante la verificación de totales",
                "errors": [
                    {
                        "code": "VERIFTOT_003",
                        "message": mensaje
                        or "Ocurrió un error inesperado durante la verificación de totales.",
                        "solution": solucion
                        or "Contactar al administrador del sistema.",
                        "field": "sistema",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcBloqueaMutacionError(DocumentoError):
    """El documento está interfazado a CxC y no admite modificación, anulación ni eliminación."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El documento está interfazado a CxC"
    default_code = "DOCINV_CXC_001"

    def __init__(self, accion: str = "modificar", detail=None, code=None):
        if detail is None:
            detail = {
                "message": f"No se puede {accion} el documento porque está interfazado a CxC.",
                "errors": [
                    {
                        "code": "DOCINV_CXC_001",
                        "message": (
                            f"No se puede {accion} el documento porque está interfazado a CxC."
                        ),
                        "solution": (
                            "Revise la cartera CxC y, si aplica, revierta la interfaz "
                            "desde el módulo de cuentas por cobrar."
                        ),
                        "field": "estado_interfaz_cxc",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxpBloqueaMutacionError(DocumentoError):
    """El documento está interfazado a CxP y no admite modificación, anulación ni eliminación."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El documento está interfazado a CxP"
    default_code = "DOCINV_CXP_001"

    def __init__(self, accion: str = "modificar", detail=None, code=None):
        if detail is None:
            detail = {
                "message": f"No se puede {accion} el documento porque está interfazado a CxP.",
                "errors": [
                    {
                        "code": "DOCINV_CXP_001",
                        "message": (
                            f"No se puede {accion} el documento porque está interfazado a CxP."
                        ),
                        "solution": (
                            "Revise las obligaciones CxP y, si aplica, revierta la interfaz "
                            "desde el módulo de cuentas por pagar."
                        ),
                        "field": "estado_interfaz_cxp",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoEnviadoErpPymeError(DocumentoError):
    """Documento enviado correctamente a contabilidad ERP Pyme — bloquea edición."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "DOCINV_ERPPYME_001"

    def __init__(self, accion: str = "editar", detail=None, code=None):
        from ewoa.contabilidad.constants.erp_pyme_integracion import (
            MENSAJE_BLOQUEO_EDICION,
        )

        if detail is None:
            detail = {
                "message": MENSAJE_BLOQUEO_EDICION,
                "errors": [
                    {
                        "code": "DOCINV_ERPPYME_001",
                        "message": MENSAJE_BLOQUEO_EDICION,
                        "solution": (
                            "El documento ya fue trasladado a Contabilidad en ERP Pyme. "
                            "Realice ajustes contables en ERP Pyme si es necesario."
                        ),
                        "field": "erp_pyme",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
