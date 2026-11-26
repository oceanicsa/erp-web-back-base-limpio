"""
Errores de interfaz de documentos de inventario hacia CxC.

Mismo formato que ``errores_grupo`` (message / errors[] con code, message, solution, field).
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class DocumentoInterfazCxcError(APIException):
    """Clase base para errores de interfaz CxC."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en interfaz CxC"
    default_code = "documento_interfaz_cxc_error"


class DocumentoInterfazCxcPermissionError(DocumentoInterfazCxcError):
    """Sin permiso para interfazar o revertir."""

    status_code = status.HTTP_403_FORBIDDEN
    default_code = "documento_interfaz_cxc_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a la interfaz CxC",
                "errors": [
                    {
                        "code": "CXC_001",
                        "message": "No tiene permiso para esta operación en CxC.",
                        "solution": (
                            "Comuníquese con el administrador y solicite los permisos "
                            "de documento CxC (agregar / eliminar según la acción)."
                        ),
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcDocumentoNotFoundError(DocumentoInterfazCxcError):
    """Documento de inventario no existe."""

    status_code = status.HTTP_404_NOT_FOUND
    default_code = "documento_interfaz_cxc_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló documento",
                "errors": [
                    {
                        "code": "CXC_002",
                        "message": "No existe el documento de inventario indicado.",
                        "solution": (
                            "Verifique el identificador. El documento no existe o fue eliminado."
                        ),
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcTipoDocumentoClaseError(DocumentoInterfazCxcError):
    """TIPDINV_006 — Clase de documento no permitida para interfaz CxC."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Clase de documento no permitida para interfaz con CxC",
                "errors": [
                    {
                        "code": "TIPDINV_006",
                        "message": "La clase de documento no está permitida para interfaz con CxC.",
                        "solution": (
                            "Use un tipo de documento de factura de venta, nota crédito o "
                            "nota débito de venta."
                        ),
                        "field": "tipo_de_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcModoSinInterfazError(DocumentoInterfazCxcError):
    """TIPDINV_020 — El tipo no requiere interfaz CxC."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El tipo de documento no requiere interfaz con CxC",
                "errors": [
                    {
                        "code": "TIPDINV_020",
                        "message": "El tipo de documento no requiere interfaz con CxC.",
                        "solution": (
                            "Configure el modo de interfaz CxC en el tipo de documento o use otro tipo."
                        ),
                        "field": "modo_interfaz_cxc",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcDocumentoAnuladoError(DocumentoInterfazCxcError):
    """CXCINT_001"""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Documento anulado",
                "errors": [
                    {
                        "code": "CXCINT_001",
                        "message": "El documento anulado no puede interfazarse a CxC.",
                        "solution": "Solo documentos no anulados pueden enviarse a cartera.",
                        "field": "anulado",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcPagoPendienteError(DocumentoInterfazCxcError):
    """CXCINT_002 — Pago múltiple sin pagar."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Documento no pagado",
                "errors": [
                    {
                        "code": "CXCINT_002",
                        "message": (
                            "El documento con pago múltiple debe estar pagado para interfazarlo a CxC."
                        ),
                        "solution": "Complete los pagos del documento e intente nuevamente.",
                        "field": "estado_pago",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcYaInterfazadoError(DocumentoInterfazCxcError):
    """CXCINT_003"""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Documento ya interfazado",
                "errors": [
                    {
                        "code": "CXCINT_003",
                        "message": "El documento ya está interfazado a CxC.",
                        "solution": (
                            "Revise el estado de interfaz o revierta la interfaz antes de volver a enviar."
                        ),
                        "field": "estado_interfaz_cxc",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcEdicionAbiertaError(DocumentoInterfazCxcError):
    """CXCINT_011"""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Edición no cerrada",
                "errors": [
                    {
                        "code": "CXCINT_011",
                        "message": "El documento debe tener la edición cerrada para interfaz a CxC.",
                        "solution": "Cierre la edición del documento antes de enviarlo a cartera.",
                        "field": "estado_edicion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcSinItemsError(DocumentoInterfazCxcError):
    """CXCINT_004"""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Sin productos",
                "errors": [
                    {
                        "code": "CXCINT_004",
                        "message": "El documento no tiene productos registrados.",
                        "solution": "Agregue al menos un producto al documento.",
                        "field": "documentos_items",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcPeriodoCerradoError(DocumentoInterfazCxcError):
    """CXCINT_005 — Interfaz o revertir con período cerrado."""

    def __init__(self, *, revertir: bool = False, detail=None, code=None):
        if detail is None:
            solucion = (
                "El período debe estar abierto para revertir la interfaz."
                if revertir
                else "Abra el período contable o use una fecha cuyo período esté abierto."
            )
            detail = {
                "message": "Período no abierto",
                "errors": [
                    {
                        "code": "CXCINT_005",
                        "message": "El período de la fecha del documento no está abierto.",
                        "solution": solucion,
                        "field": "fecha",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcTerceroInvalidoError(DocumentoInterfazCxcError):
    """CXCINT_010"""

    def __init__(self, *, mensaje: str, solucion: str, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tercero no válido",
                "errors": [
                    {
                        "code": "CXCINT_010",
                        "message": mensaje,
                        "solution": solucion,
                        "field": "tercero",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcFormaPagoInvalidaError(DocumentoInterfazCxcError):
    """CXCINT_012"""

    def __init__(self, *, mensaje: str, solucion: str, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Forma de pago no válida",
                "errors": [
                    {
                        "code": "CXCINT_012",
                        "message": mensaje,
                        "solution": solucion,
                        "field": "forma_de_pago",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcRegistroCarteraDuplicadoError(DocumentoInterfazCxcError):
    """CXCINT_003 variante — ya existe fila en inm_documento_cxc."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Cartera ya existente",
                "errors": [
                    {
                        "code": "CXCINT_003",
                        "message": "Ya existe registro de cartera CxC para este documento.",
                        "solution": "Revise datos en CxC o revierta la interfaz si corresponde.",
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcNoInterfazadoError(DocumentoInterfazCxcError):
    """CXCINT_020 — Revertir sin estar interfazado."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No está interfazado",
                "errors": [
                    {
                        "code": "CXCINT_020",
                        "message": "El documento no está interfazado a CxC.",
                        "solution": "Solo se puede revertir un documento que ya fue enviado a cartera.",
                        "field": "estado_interfaz_cxc",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcSinCarteraError(DocumentoInterfazCxcError):
    """CXCINT_021"""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Sin registro de cartera",
                "errors": [
                    {
                        "code": "CXCINT_021",
                        "message": "No hay registro de cartera CxC asociado al documento.",
                        "solution": "Verifique el documento o contacte soporte.",
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcFacturaOrigenRequeridaError(DocumentoInterfazCxcError):
    """CXCINT_030 — NC/ND de venta sin factura origen."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Falta la factura original",
                "errors": [
                    {
                        "code": "CXCINT_030",
                        "message": (
                            "Esta nota crédito no tiene una factura original asociada."
                        ),
                        "solution": (
                            "Abra la nota crédito, indique a qué factura aplica y "
                            "vuelva a cobrar."
                        ),
                        "field": "factura_origen",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcFacturaOrigenSinCarteraError(DocumentoInterfazCxcError):
    """CXCINT_031 — La factura origen aún no está en CxC."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Primero debe cobrar la factura original",
                "errors": [
                    {
                        "code": "CXCINT_031",
                        "message": (
                            "La factura original todavía no está registrada como "
                            "crédito del cliente, por eso no se puede cobrar esta "
                            "nota crédito a crédito."
                        ),
                        "solution": (
                            "Cobre primero la factura original con la forma de pago "
                            "Crédito. Luego vuelva a cobrar la nota crédito. Si la nota "
                            "se paga de contado, use Efectivo u otra forma distinta de "
                            "Crédito."
                        ),
                        "field": "factura_origen",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcOrigenConNotasError(DocumentoInterfazCxcError):
    """CXCINT_032 — No revertir la factura si aún hay notas interfazadas."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Factura con notas aplicadas",
                "errors": [
                    {
                        "code": "CXCINT_032",
                        "message": (
                            "No se puede revertir la factura porque tiene notas crédito o "
                            "débito interfazadas."
                        ),
                        "solution": "Revierta primero las notas asociadas a esta factura.",
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcConMovimientosError(DocumentoInterfazCxcError):
    """CXCINT_022 — No se puede revertir si tiene movimientos CxC aplicados."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Documento con movimientos CxC",
                "errors": [
                    {
                        "code": "CXCINT_022",
                        "message": (
                            "El documento tiene recibos o notas crédito aplicados en CxC."
                        ),
                        "solution": (
                            "Anule o elimine primero los movimientos CxC asociados antes de revertir."
                        ),
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcOperacionInterfazError(DocumentoInterfazCxcError):
    """Error inesperado al interfazar (similar a GrupoCreateError)."""

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al registrar documento en CxC",
                "errors": [
                    {
                        "code": "CXCINT_050",
                        "message": mensaje
                        or "Ocurrió un error al interfazar el documento.",
                        "solution": solucion
                        or "Verifique el documento y los datos. Recargue e intente nuevamente.",
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcOperacionRevertirError(DocumentoInterfazCxcError):
    """Error inesperado al revertir."""

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al revertir documento de CxC",
                "errors": [
                    {
                        "code": "CXCINT_051",
                        "message": mensaje
                        or "Ocurrió un error al revertir la interfaz.",
                        "solution": solucion
                        or "Verifique el documento y los datos. Recargue e intente nuevamente.",
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoInterfazCxcSaldoInicialNoRevertibleError(DocumentoInterfazCxcError):
    """CXCINT_052 — Saldo inicial importado no admite reversión."""

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se puede revertir saldo inicial",
                "errors": [
                    {
                        "code": "CXCINT_052",
                        "message": (
                            "Los documentos de saldo inicial importados no permiten "
                            "revertir la interfaz CxC."
                        ),
                        "solution": "Anule o ajuste la cartera mediante notas o recibos.",
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
