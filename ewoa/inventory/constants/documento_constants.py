"""
Constantes para Documento y Consecutivos.
"""

from enum import IntEnum


class DianTiposOperacionConstants:
    """
    Constantes para tipos de operación DIAN.
    """

    # Códigos de tipos de operación DIAN
    CODIGO_EXPORTACION = "04"
    CODIGO_ESTANDAR = "10"


# Estados de edición
class EstadoEdicion(IntEnum):
    EN_EDICION = 0
    EDICION_CERRADA = 1


# Orígenes de documento
class Origen:
    NA = 0
    DIGITADO = 1
    DUPLICADO = 2
    IMPORTADO = 3


# Tipos de documento especiales
class TipoDocumentoEspecial:
    FACTURA_COMPRA = 4
    DOC_SOPORTE = 7


# Tipos de consecutivo disponibles
class TipoConsecutivo:
    """
    Define los tipos de consecutivo disponibles.
    """

    GLOBAL = "GLOBAL"  # Consecutivo global para el tipo de documento
    POR_BODEGA = "POR_BODEGA"  # Consecutivo por bodega
    POR_PREFIJO = "POR_PREFIJO"  # Consecutivo por prefijo


# Configuraciones especiales para consecutivos
class ConfiguracionConsecutivo:
    """
    Configuraciones especiales para consecutivos.
    """

    # Clave de configuración para nota de crédito con consecutivo por bodega
    NOTA_CREDITO_POR_BODEGA = "NotaCredito_ConsecutivoPorBodega"


# Clases de documento usadas en resoluciones / facturación electrónica (referencia)
class ClasesDocumentoConResolucion:
    """Referencia de clases típicas en facturación electrónica.

    La resolución DIAN aplica solo a documentos que **emite** la empresa (Factura Venta,
    Documento Soporte), no a facturas de compra recibidas del proveedor aunque el tipo
    esté marcado como electrónico.
    """

    FACTURA_VENTA = 1
    NC_FACTURA_VENTA = 2
    ND_FACTURA_VENTA = 3
    FACTURA_COMPRA = 4
    NC_FACTURA_COMPRA = 5
    ND_FACTURA_COMPRA = 6
    DOC_SOPORTE = 7

    # Clases que sí exigen resolución DIAN cuando son documento electrónico.
    CLASES_CON_RESOLUCION = (
        FACTURA_VENTA,
        DOC_SOPORTE,
    )

    # Clases que nunca exigen resolución de facturación aunque sean
    # documento electrónico (NC/ND venta y toda la familia compra/recepción).
    CLASES_SIN_RESOLUCION = (
        NC_FACTURA_VENTA,
        ND_FACTURA_VENTA,
        FACTURA_COMPRA,
        NC_FACTURA_COMPRA,
        ND_FACTURA_COMPRA,
    )

    @classmethod
    def get_clases(cls):
        """
        Clases que pueden asociarse a resolución de facturación.
        """
        return list(cls.CLASES_CON_RESOLUCION)

    @classmethod
    def requiere_resolucion(cls, tipo_documento) -> bool:
        """Exige resolución solo si el tipo es electrónico **y** es una clase que la
        empresa emite ante la DIAN (FV / Doc Soporte).

        Factura de compra y notas asociadas no requieren resolución: el consecutivo es
        interno del ERP; el número DIAN del proveedor va en documento externo / CUFE.
        """
        if not bool(getattr(tipo_documento, "es_documento_electronico", False)):
            return False

        clase_documento = getattr(tipo_documento, "clase_documento", None)
        if clase_documento in cls.CLASES_SIN_RESOLUCION:
            return False

        return clase_documento in cls.CLASES_CON_RESOLUCION


# Campos requeridos por tipo de documento
class CamposRequeridos:
    TERCERO = "tercero"
    DIRECCION_DESPACHO = "direccion_despacho"
    FORMA_DE_PAGO = "forma_de_pago"
    VENDEDOR = "vendedor"
    DOCUMENTO_EXTERNO = "documento_externo"


# Mensajes de error
class MensajesError:
    TIPO_DOCUMENTO_NO_EXISTE = "El tipo de documento no existe"
    TIPO_DOCUMENTO_INACTIVO = "El tipo de documento debe estar activo"
    PREFIJO_NO_CORRESPONDE = "El prefijo no corresponde a una bodega registrada"
    PERIODO_NO_EXISTE = "El período no existe"
    PERIODO_CERRADO = "El período no está aperturado"
    TERCERO_NO_EXISTE = "El tercero no existe"
    TERCERO_INACTIVO = "El tercero debe estar activo"
    DIRECCION_DESPACHO_NO_EXISTE = "La dirección de despacho no existe"
    FORMA_PAGO_NO_EXISTE = "La forma de pago no existe"
    FORMA_PAGO_INACTIVA = "La forma de pago debe estar activa"
    VENDEDOR_NO_EXISTE = "El vendedor no existe"
    VENDEDOR_INACTIVO = "El vendedor debe estar activo"
    DOCUMENTO_EXTERNO_OBLIGATORIO = (
        "El documento externo es obligatorio para este tipo de documento"
    )
    DOCUMENTO_EXTERNO_DUPLICADO = (
        "El documento externo ya está registrado para este proveedor"
    )
    DOCUMENTO_YA_EXISTE = "Ya existe un documento con estos datos"
    DOCUMENTO_NO_EDITABLE = "El documento no es editable"
    DOCUMENTO_ANULADO = "El documento está anulado"
    DOCUMENTO_EN_USO = "El documento está siendo usado"


MENSAJE_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO = (
    "La fecha del documento fue actualizada para el envio electrónico"
)

# Header HTTP cuando el pago responde PDF (impresión) y hubo actualización de fecha.
HEADER_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO = "X-Oceanic-Fecha-Actualizada-Envio"

MENSAJE_POS_IMPRIMIR_DIAN_DESDE_HISTORIAL = (
    "La DIAN aún no respondió: esta tirilla no incluye CUFE ni QR. "
    "Cuando esté autorizada, imprima de nuevo desde Historial de facturas."
)
HEADER_POS_IMPRIMIR_DIAN_DESDE_HISTORIAL = "X-Oceanic-Dian-Imprimir-Historial"

# Header HTTP cuando el pago responde PDF y se registró la primera venta.
HEADER_MILESTONE_PRIMERA_VENTA = "X-Oceanic-Milestone-Primera-Venta"

# Header HTTP cuando el pago responde PDF y se completó racha de 10 ventas.
HEADER_RACHA_VENTAS_COMPLETADA = "X-Oceanic-Racha-Ventas-Completada"

# Pie de página — factura de venta electrónica (representación impresa DIAN)
PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA = (
    "Representación Gráfica de Factura Electrónica de Venta"
)
PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA = (
    "Documento generado por Software Empresarial Oceanic S.A.S. "
    "www.oceanicsa.com Nit. 901.057.473"
)
# Header HTTP con resultado ERP Pyme (JSON) cuando el pago responde PDF.
HEADER_ERP_PYME = "X-Oceanic-Erp-Pyme"

# Observaciones en cabecera / ítem de documento
LIMITE_OBSERVACIONES_DOCUMENTO_ITEM = 100
LIMITE_OBSERVACIONES_DOCUMENTO_CABECERA = 200

# PDF carta vs tirilla/precuenta (sin observación de ítem en descripción)
FORMATOS_IMPRESION_SIN_OBS_ITEM_EN_DESCRIPCION = frozenset(
    {
        "tirilla_impresora",
        "tirilla_pdf",
        "precuenta_pdf",
        "comprobante_pago_pdf",
    }
)


# Soluciones de error
class SolucionesError:
    VERIFICAR_TIPO_DOCUMENTO = (
        "Verificar que el tipo de documento esté registrado y activo"
    )
    VERIFICAR_PREFIJO = "Verificar que el prefijo corresponda a una bodega válida"
    PREFIJO_BODEGA_USUARIO = (
        "Use el prefijo de la bodega asignada a su usuario o solicite "
        "al administrador un cambio de bodega"
    )
    VERIFICAR_PERIODO = "Verificar que el período exista y esté aperturado"
    VERIFICAR_TERCERO = "Verificar que el tercero exista y esté activo"
    VERIFICAR_DIRECCION_DESPACHO = "Verificar que la dirección de despacho exista"
    VERIFICAR_FORMA_PAGO = "Verificar que la forma de pago exista y esté activa"
    VERIFICAR_VENDEDOR = "Verificar que el vendedor exista y esté activo"
    VERIFICAR_DOCUMENTO_EXTERNO = (
        "Verificar que el documento externo sea único para el proveedor"
    )
    VERIFICAR_DATOS = "Verificar los datos proporcionados"
    RECARGAR_DATOS = "Recargar datos e intentar nuevamente"
    CONTACTAR_ADMINISTRADOR = "Comunicarse con el administrador"
