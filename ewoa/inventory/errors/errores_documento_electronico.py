"""
Errores personalizados para documentos electrónicos
"""

from rest_framework import status
from rest_framework.exceptions import APIException

from ewoa.inventory.models.documentos import EstadoEnvioChoices


class DocumentoElectronicoError(APIException):
    """Error base para documentos electrónicos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en documento electrónico"
    default_code = "documento_electronico_error"


class DocumentoElectronicoFieldRequiredError(DocumentoElectronicoError):
    """Error cuando falta un campo requerido en info_electronica"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta información electrónica requerida"
    default_code = "documento_electronico_field_required"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            campo_nombre = campo if campo else "campo"
            detail = {
                "message": "Falta información electrónica requerida",
                "errors": [
                    {
                        "code": "DOCELEC_001",
                        "message": f"El campo '{campo_nombre}' es requerido para documentos electrónicos.",
                        "solution": f"Proporcionar el campo '{campo_nombre}' en info_electronica.",
                        "field": "info_electronica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoOperacionDianRequiredError(DocumentoElectronicoError):
    """Error cuando falta tipo_operacion_dian en facturas"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tipo de operación DIAN requerido"
    default_code = "tipo_operacion_dian_required"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tipo de operación DIAN requerido",
                "errors": [
                    {
                        "code": "DOCELEC_002",
                        "message": "El campo 'tipo_operacion_dian' es requerido para facturas electrónicas.",
                        "solution": "Proporcionar el ID de tipo de operación DIAN en info_electronica.",
                        "field": "info_electronica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class MotivoNotaDianRequiredError(DocumentoElectronicoError):
    """Error cuando falta motivo_nota_dian en notas"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Motivo de nota DIAN requerido"
    default_code = "motivo_nota_dian_required"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Motivo de nota DIAN requerido",
                "errors": [
                    {
                        "code": "DOCELEC_003",
                        "message": "El campo 'motivo_nota_dian' es requerido para notas electrónicas.",
                        "solution": "Proporcionar el ID de motivo de nota DIAN en info_electronica.",
                        "field": "info_electronica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoOperacionDianNotFoundError(DocumentoElectronicoError):
    """Error cuando el tipo de operación DIAN no existe o está inactivo"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Tipo de operación DIAN no encontrado"
    default_code = "tipo_operacion_dian_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tipo de operación DIAN no encontrado o inactivo",
                "errors": [
                    {
                        "code": "DOCELEC_004",
                        "message": "El tipo de operación DIAN no existe o está inactivo.",
                        "solution": "Verificar que el tipo de operación DIAN esté registrado y activo.",
                        "field": "info_electronica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class MotivoNotaDianNotFoundError(DocumentoElectronicoError):
    """Error cuando el motivo de nota DIAN no existe o está inactivo"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Motivo de nota DIAN no encontrado"
    default_code = "motivo_nota_dian_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Motivo de nota DIAN no encontrado o inactivo",
                "errors": [
                    {
                        "code": "DOCELEC_005",
                        "message": "El motivo de nota DIAN no existe o está inactivo.",
                        "solution": "Verificar que el motivo de nota DIAN esté registrado y activo.",
                        "field": "info_electronica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoNoElectronicoError(DocumentoElectronicoError):
    """Error cuando se intenta enviar un documento que no es electrónico"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El documento no es electrónico"
    default_code = "documento_electronico_no_electronico"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El documento no es electrónico",
                "errors": [
                    {
                        "code": "DOCELEC_006",
                        "message": "El documento no es de tipo electrónico.",
                        "solution": "Verificar que el tipo de documento tenga habilitada la opción de documento electrónico.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoAnuladoError(DocumentoElectronicoError):
    """Error cuando se intenta enviar un documento anulado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El documento está anulado"
    default_code = "documento_electronico_anulado"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El documento está anulado",
                "errors": [
                    {
                        "code": "DOCELEC_007",
                        "message": "No se puede enviar un documento anulado.",
                        "solution": "Solo se pueden enviar documentos que no estén anulados.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoNoPagadoError(DocumentoElectronicoError):
    """Error cuando se intenta enviar un documento con forma de pago múltiple que no está pagado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El documento con forma de pago múltiple no está pagado"
    default_code = "documento_electronico_no_pagado"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El documento con forma de pago múltiple no está pagado",
                "errors": [
                    {
                        "code": "DOCELEC_008",
                        "message": "Los documentos con forma de pago múltiple deben estar pagados antes de enviarse.",
                        "solution": "Pagar el documento antes de intentar enviarlo.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoSinItemsError(DocumentoElectronicoError):
    """Error cuando se intenta enviar un documento sin items"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El documento no tiene items"
    default_code = "documento_electronico_sin_items"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El documento no tiene items",
                "errors": [
                    {
                        "code": "DOCELEC_009",
                        "message": "El documento debe tener al menos un item para poder enviarse.",
                        "solution": "Agregar items al documento antes de intentar enviarlo.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoNoExisteError(DocumentoElectronicoError):
    """Error cuando no existe registro de DocumentoElectronico"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No existe registro de documento electrónico"
    default_code = "documento_electronico_no_existe"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No existe registro de documento electrónico",
                "errors": [
                    {
                        "code": "DOCELEC_010",
                        "message": "El documento no tiene un registro de documento electrónico asociado.",
                        "solution": "Crear el registro de documento electrónico antes de intentar enviarlo.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoEstadoInvalidoError(DocumentoElectronicoError):
    """Error cuando el documento electrónico no está en estado Sin enviar / pendiente"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El documento electrónico no está en estado válido para envío"
    default_code = "documento_electronico_estado_invalido"

    def __init__(self, estado_actual=None, detail=None, code=None):
        if detail is None:
            estado_desc = (
                EstadoEnvioChoices(estado_actual).label
                if estado_actual is not None
                else "desconocido"
            )
            detail = {
                "message": "El documento electrónico no está en estado válido para envío",
                "errors": [
                    {
                        "code": "DOCELEC_011",
                        "message": f"El documento electrónico debe estar en estado 'Sin enviar' o 'Pendiente'. Estado actual: {estado_desc}.",
                        "solution": "Solo se pueden enviar documentos electrónicos que estén en estado 'Sin enviar' o 'Pendiente'.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoFacturaOrigenNoExisteError(DocumentoElectronicoError):
    """Error cuando una NC/ND no tiene factura origen asociada"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La nota crédito/débito no tiene factura origen asociada"
    default_code = "documento_electronico_factura_origen_no_existe"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La nota crédito/débito no tiene factura origen asociada",
                "errors": [
                    {
                        "code": "DOCELEC_012",
                        "message": "Las notas crédito/débito con documento referenciado deben tener una factura origen asociada.",
                        "solution": "Asociar una factura origen válida a la nota crédito/débito.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoFacturaOrigenAnuladaError(DocumentoElectronicoError):
    """Error cuando la factura origen está anulada"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La factura origen está anulada"
    default_code = "documento_electronico_factura_origen_anulada"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La factura origen está anulada",
                "errors": [
                    {
                        "code": "DOCELEC_013",
                        "message": "La factura origen no puede estar anulada.",
                        "solution": "Asociar una factura origen que no esté anulada.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoFacturaOrigenNoEnviadaError(DocumentoElectronicoError):
    """Error cuando la factura origen no está en estado enviada"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La factura origen no está en estado enviada"
    default_code = "documento_electronico_factura_origen_no_enviada"

    def __init__(self, estado_actual=None, detail=None, code=None):
        if detail is None:
            estado_desc = (
                EstadoEnvioChoices(estado_actual).label
                if estado_actual is not None
                else "desconocido"
            )
            detail = {
                "message": "La factura origen no está en estado enviada",
                "errors": [
                    {
                        "code": "DOCELEC_014",
                        "message": f"La factura origen debe estar en estado 'Enviada'. Estado actual: {estado_desc}.",
                        "solution": "La factura origen debe estar enviada antes de poder enviar la nota crédito/débito.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoResolucionNoEncontradaError(DocumentoElectronicoError):
    """Error cuando no se encuentra resolución para el documento"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "No se encontró resolución para el documento"
    default_code = "documento_electronico_resolucion_no_encontrada"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se encontró resolución para el documento",
                "errors": [
                    {
                        "code": "DOCELEC_015",
                        "message": "El documento no tiene una resolución asociada válida.",
                        "solution": "Verificar que exista una resolución vigente para el tipo de documento y bodega del documento.",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoClaseNoSoportadaError(DocumentoElectronicoError):
    """Error cuando la clase de documento no es soportada para envío electrónico"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Clase de documento no soportada para envío"
    default_code = "documento_electronico_clase_no_soportada"

    def __init__(self, clase_documento=None, detail=None, code=None):
        if detail is None:
            clase_desc = (
                f" (clase {clase_documento})" if clase_documento is not None else ""
            )
            detail = {
                "message": "Clase de documento no soportada para envío electrónico",
                "errors": [
                    {
                        "code": "DOCELEC_016",
                        "message": f"Solo se puede enviar Factura Venta (1), NC Factura Venta (2) o ND Factura Venta (3). Documento con clase no soportada{clase_desc}.",
                        "solution": "Verificar que el tipo de documento sea Factura Venta, Nota Crédito o Nota Débito de venta.",
                        "field": "tipo_de_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoSinFoliosDisponiblesError(DocumentoElectronicoError):
    """Error cuando no hay folios disponibles para enviar (se bloquea el envío)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "documento_electronico_sin_folios_disponibles"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No hay folios disponibles para enviar este documento. Adquiera un paquete de folios.",
                "errors": [
                    {
                        "code": "DOCELEC_017",
                        "message": "No hay folios disponibles para enviar este documento. Adquiera un paquete de folios.",
                        "field": "inc_folio",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoFoliosInsuficientesError(DocumentoElectronicoError):
    """Error cuando se intenta enviar más documentos que folios disponibles."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "documento_electronico_folios_insuficientes"

    def __init__(self, disponibles: int, solicitados: int, detail=None, code=None):
        if detail is None:
            detail = {
                "message": f"Solo tiene {disponibles} folio(s) disponible(s) y está intentando enviar {solicitados} documento(s)",
                "errors": [
                    {
                        "code": "DOCELEC_018",
                        "message": f"Solo tiene {disponibles} folio(s) disponible(s) y está intentando enviar {solicitados} documento(s). Por favor adquiera más folios o reduzca la cantidad a enviar.",
                        "field": "documento_ids",
                        "disponibles": disponibles,
                        "solicitados": solicitados,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoElectronicoXmlNoDisponibleError(DocumentoElectronicoError):
    """Error cuando el documento no tiene XML electrónico almacenado."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "XML del documento electrónico no disponible"
    default_code = "documento_electronico_xml_no_disponible"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "XML del documento electrónico no disponible",
                "errors": [
                    {
                        "code": "DOCELEC_XML_001",
                        "message": (
                            "Este documento no tiene un XML DIAN almacenado. "
                            "Solo está disponible después de una respuesta exitosa de Factlatam."
                        ),
                        "solution": (
                            "Verifique que el documento fue enviado y autorizado ante la DIAN."
                        ),
                        "field": "documento_xml",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
