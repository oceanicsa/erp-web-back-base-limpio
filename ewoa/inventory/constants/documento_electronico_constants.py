"""
Constantes para documentos electrónicos y facturación electrónica.
"""

from typing import Dict, List, Optional

from django.db import models

# Registro de resoluciones en Faclatam: endpoints y método
ENDPOINT_REGISTRAR_RESOLUCION = "config/resolution"
ENDPOINT_NUMBERING_RANGE = "numbering-range"
METHOD_PUT = "PUT"
# Para type_document_id 1, 2, 3: Django envía a la cola endpoint=numbering-range;
# el Lambda solo llama a esa API y espera la respuesta. El callback extrae technical_key.
# Documento soporte (11) va directo a config/resolution (la DIAN suele devolver TechnicalKey nil).

# Nombres de campos que recibe Faclatam en config/resolution (evitar conflictos con Python/ERP)
# Factura venta / Doc soporte: prefix, resolution, resolution_date, from, to, date_from, date_to, technical_key
# NC/ND / Nota ajuste: prefix, from, to (technical_key lo obtiene el worker vía DIAN/numbering-range)
PAYLOAD_FACLATAM_PREFIX = "prefix"
PAYLOAD_FACLATAM_RESOLUTION = "resolution"
PAYLOAD_FACLATAM_RESOLUTION_DATE = "resolution_date"
PAYLOAD_FACLATAM_FROM = "from"  # #Desde (rango numérico)
PAYLOAD_FACLATAM_TO = "to"  # #Hasta (rango numérico)
PAYLOAD_FACLATAM_DATE_FROM = "date_from"  # Vigencia desde
PAYLOAD_FACLATAM_DATE_TO = "date_to"  # Vigencia hasta
PAYLOAD_FACLATAM_TYPE_DOCUMENT_ID = (
    "type_document_id"  # Un valor por resolución (según tipo)
)
# NC/ND automáticas al crear resolución FV en Faclatam (sin resolución DIAN propia)
FACLATAM_RESOLUCION_NOTA_AUTO_FROM = 1
FACLATAM_RESOLUCION_NOTA_AUTO_TO = 9_999_999_999
PAYLOAD_FACLATAM_TECHNICAL_KEY = "technical_key"

# Mensaje de validación cuando falta technical_key (callbacks resoluciones)
MSG_TECHNICAL_KEY_OBLIGATORIO = (
    "No se encontro la resolucion en la DIAN."
    "Verifique que la resolución se haya emitido en la DIAN."
)

# Clave en contexto_callback para identificar peticiones desde "consultar y crear resoluciones DIAN"
ORIGEN_CONSULTA_CREAR_RESOLUCIONES = "origen_consulta_crear_resoluciones"

# Configuración general: clave para guardar token de empresa creada/actualizada en Faclatam (sufijo: _<company_id>)
CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX = "faclatam_token_empresa"
# Claves para las 3 configuraciones que se crean vacías al crear empresa (sufijo: _<company_id>)
CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX = "habilitacion_id_software"
CONFIG_FACLATAM_SOFTWARE_PIN_EMPRESA_PREFIX = "habilitacion_pin"
CONFIG_KEYSETPRUEBAS_PREFIX = "habilitacion_set_pruebas"

# Pruebas de habilitación: claves ConfiguracionGeneral y endpoint (una sola fuente de verdad)
CONFIG_HABILITACION_FACTURA_INICIAL = "habilitacion_factura_inicial"
CONFIG_HABILITACION_NOTA_CREDITO_INICIAL = "habilitacion_nota_credito_inicial"
CONFIG_HABILITACION_NOTA_DEBITO_INICIAL = "habilitacion_nota_debito_inicial"
CONFIG_KEYS_HABILITACION = (
    CONFIG_HABILITACION_FACTURA_INICIAL,
    CONFIG_HABILITACION_NOTA_CREDITO_INICIAL,
    CONFIG_HABILITACION_NOTA_DEBITO_INICIAL,
)
ORIGEN_PRUEBAS_HABILITACION = "origen_pruebas_habilitacion"
GENERAR_NC_ND_DESDE_ESTA_SI_EXITO = "generar_nc_nd_desde_esta_si_exito"
# Contador interno de reintentos por run: 0 al iniciar las 8 facturas, +1 por cada reenvío; máx 5 (luego se notifica por WebSocket).
CONFIG_HABILITACION_REINTENTOS = "habilitacion_reintentos"
CONFIG_HABILITACION_REINTENTOS_MAX = 5
ENDPOINT_INVOICE = "invoice"
ENDPOINT_CREDIT_NOTE = "credit-note"
ENDPOINT_DEBIT_NOTE = "debit-note"
ENDPOINT_SEND_EMAIL = "send-email"
# Callbacks sin ResponseDian: no deben actualizar estado_envio del documento electrónico.
ENDPOINTS_CALLBACK_SIN_RESPUESTA_DIAN = frozenset({ENDPOINT_SEND_EMAIL})

DIAN_QR_SEARCH_URL_TEMPLATE = (
    "https://catalogo-vpfe.dian.gov.co/document/searchqr?documentkey={cufe}"
)

# Configurar Software en Faclatam (Factura venta, Doc. Equivalente POS, Doc. Soporte)
ENDPOINT_CONFIG_ENVIRONMENT = "config/environment"
ENDPOINT_CONFIG_SOFTWARE = "config/software"
ENDPOINT_CONFIG_SOFTWARE_EQDOCS = "config/softwareeqdocs"
ENDPOINT_CONFIG_SOFTWARE_SUPPORT = "config/softwaresupportdocument"
# Valores quemados mientras se implementa (id software, pin)
SOFTWARE_ID_DEFAULT = "be0b3670-18fd-4edb-9b75-6afd54ca5e70"
SOFTWARE_PIN_DEFAULT = 21823


class TipoRespuestaDianChoices(models.IntegerChoices):
    """
    Choices para tipos de respuesta de la DIAN.
    """

    FACTURA = 1, "Factura (SendBillSyncResponse)"
    # TODO: Agregar más tipos según se necesiten:
    NOTA_CREDITO = 2, "Nota Crédito"
    NOTA_DEBITO = 3, "Nota Débito"
    DOCUMENTO_SOPORTE = 4, "Documento Soporte"


class RutasRespuestaDian:
    """
    Rutas para acceder a los campos de las respuestas de la DIAN según el tipo de
    operación.
    """

    # Rutas para Factura (SendBillSyncResponse)
    RUTAS_FACTURA = {
        "is_valid": "ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult.IsValid",
        "status_code": "ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult.StatusCode",
        "status_description": "ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult.StatusDescription",
        "status_message": "ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult.StatusMessage",
        "xml": "ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult.XmlBase64Bytes",
        "error_message": "ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult.ErrorMessage.string",
        "xml_document_key": "ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult.XmlDocumentKey",
        "xml_file_name": "ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult.XmlFileName",
        "qr_str": "ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult.QRStr",
        "zipkey": None,
    }

    # Mapeo de tipo de operación a rutas
    RUTAS_POR_TIPO = {
        TipoRespuestaDianChoices.FACTURA: RUTAS_FACTURA,
    }

    @classmethod
    def obtener_rutas(cls, tipo_respuesta: int) -> Dict[str, Optional[str]]:
        """Obtiene las rutas para un tipo de respuesta específico.

        Args:
            tipo_respuesta: Tipo de respuesta según TipoRespuestaDianChoices

        Returns:
            Dict con las rutas para el tipo especificado

        Raises:
            ValueError: Si el tipo de respuesta no está soportado
        """
        if tipo_respuesta not in cls.RUTAS_POR_TIPO:
            raise ValueError(
                f"Tipo de respuesta DIAN no soportado: {tipo_respuesta}. "
                f"Tipos disponibles: {list(cls.RUTAS_POR_TIPO.keys())}"
            )
        return cls.RUTAS_POR_TIPO[tipo_respuesta]


class DocumentoInfo:
    """
    Constantes y configuración para documentos electrónicos.
    """

    # Códigos que se deben reportar a la DIAN
    TIPO_DOC_FACTURA_VENTA_NAL = "01"
    TIPO_DOC_FACTURA_EXPORTACION = "02"
    TIPO_DOC_FACTURA_CONTINGENCIA = "03"
    TIPO_DOC_NOTA_CREDITO = "91"
    TIPO_DOC_NOTA_DEBITO = "92"
    TIPO_DOC_FACTURA_COMPRA = "05"
    TIPO_DOC_NOTA_AJUSTE = "95"
    TIPO_DOC_EQUIVALENTE_POS = "20"
    TIPO_DOC_EQUIVALENTE_POS_NOTA_DEB = "93"
    TIPO_DOC_EQUIVALENTE_POS_NOTA_CRE = "94"

    TIPO_NOTA_CREDITO_SIN_DOC_REFERENCIADO = "22"  # TFHKA: Tabla 2 - Tipos de Operación
    TIPO_NOTA_DEBITO_SIN_DOC_REFERENCIADO = "32"  # TFHKA: Tabla 2 - Tipos de Operación

    # API faclatam espera el id de una tabla ya definida
    ID_TIPO_DOC_FACTURA_VENTA_NAL = 1
    ID_TIPO_DOC_FACTURA_EXPORTACION = 2
    ID_TIPO_DOC_FACTURA_CONTINGENCIA = 3
    ID_TIPO_DOC_NOTA_CREDITO = 4
    ID_TIPO_DOC_NOTA_DEBITO = 5
    ID_TIPO_DOC_ZIP = 6
    ID_TIPO_DOC_ATTACHED_DOCUMENT = 7
    ID_TIPO_DOC_APLICATION_RESPONSE = 8
    ID_TIPO_DOC_SOPORTE = 11
    ID_TIPO_DOC_NOTA_AJUSTE_DOC_SOPORTE = 13
    ID_TIPO_DOC_EQUIVALENTE_POS = 15
    ID_TIPO_DOC_EQUIVALENTE_POS_NOTA_DEB = 25
    ID_TIPO_DOC_EQUIVALENTE_POS_NOTA_CRE = 26

    PERSONA_JURIDICA = 1
    PERSONA_NATURAL = 2

    IVA_CODIGO = "01"
    ICO_CODIGO = "04"  # Impuesto Nacional al Consumo
    RETEIVA_CODIGO = "05"
    RETEFUENTE_CODIGO = "06"
    RETEICA_CODIGO = "07"
    BOLSAS = "22"
    IBUA_CODIGO = "34"
    ICUI_CODIGO = "35"
    BOLSAS_ID_FACLATAM = 10  # Faclatam espera el ID de una tabla
    IMPUESTO_NO_APLICA = "ZZ"
    IMPUESTO_NO_APLICA_ID_FACLATAM = 15  # Faclatam espera el ID de una tabla
    IBUA_ID_FACLATAM = 21  # Faclatam espera el ID de una tabla
    ICUI_ID_FACLATAM = 22  # Faclatam espera el ID de una tabla

    # IMPUESTO_CONSUMO_DEPARTAMENTAL_COD = '02'
    # IMPUESTO_CONSUMO_DEPARTAMENTAL_ID_FACLATAM = 2

    ICL_IMPUESTO_AL_CONSUMO_DE_LICORES_CODIGO = "32"
    ICL_IMPUESTO_AL_CONSUMO_DE_LICORES_ID_FACLATAM = 19

    CANAL_ENTREGA_EMAIL = "0"

    TIPO_IDENT_FISCAL_CED_EXTRANJERIA = "22"
    TIPO_IDENT_FISCAL_NIT = "31"
    TIPO_IDENT_FISCAL_PASAPORTE = "41"
    TIPO_IDENT_FISCAL_DOC_EXTRANJERO = "42"
    TIPO_IDENT_FISCAL_EXTERIOR = "50"

    DESCUENTO_TIPO = "11"
    DESCUENTO_ID_FACLATAM = 12  # API Faclatam
    DESCUENTO_DESC = "(sin registrar)"
    DESCUENTO_INDICADOR = "0"
    INDICADOR_DESCUENTO_FACLATAM = False  # API Faclatam
    CARGO_INDICADOR = "1"
    INDICADOR_CARGO_FACLATAM = True  # API Faclatam

    PROPINA_ID_FACLATAM = 4

    LIBRE_CARGOS_FACLATAM = False  # API Faclatam

    ESTANDAR_DE_ADOPCION_DEL_CONTRIBUYENTE = "999"
    ID_ESTANDAR_DE_ADOPCION_DEL_CONTRIBUYENTE = 4  # API Faclatam

    # REGIMEN_SIMPLE = '04'
    # REGIMEN_ORDINARIO = '05'

    RESPONSABLE_IVA_COD = "48"
    NO_RESPONSABLE_IVA_COD = "49"

    RESPONSABLE_IVA_ID_FACLATAM = "1"  # 48 # API Faclatam
    NO_RESPONSABLE_IVA_ID_FACLATAM = "2"  # 49 # API Faclatam

    REGIMEN_SIMPLE_ID_FACLATAM = 1
    REGIMEN_ORDINARIO_ID_FACLATAM = 2

    RESPONSABILIDAD_R99PN_NO_APLICA_CODIGO = "R-99-PN"
    RESPONSABILIDAD_R99PN_NO_APLICA_ID_FACLATAM = 117

    UDAD_MEDIDA_MUTUAMENTE_DEFINIDA = "ZZ"

    FORMA_PAGO_CONTADO = "1"
    FORMA_PAGO_CREDITO = "2"

    MEDIO_DE_PAGO_INSTRUMENTO_NO_DEFINIDO = "1"
    MEDIO_DE_PAGO_ACUERDO_MUTUO = "ZZZ"
    MEDIO_DE_PAGO_ACUERDO_MUTUO_ID_FACLATAM = 75
    MEDIO_DE_PAGO_INSTRUMENTO_NO_DEFINIDO_ID_FACLATAM = 1

    PESO_COLOMBIANO = "COP"

    UNIDAD = "94"
    UNIDAD_MEDIDA_ID_FACLATAM = 70  # API Faclatam (para bolsas)

    MOTIVO_NC_OTROS = "6"
    MOTIVO_ND_OTROS = "4"

    DOC_REFERENCIADO_COD_INTERNO_DISCREPANCY_RESPONSE = "4"
    DOC_REFERENCIADO_COD_INTERNO_BILLING_REFERENCE = "5"

    PRECIO_REF_VALOR_COMERCIAL_ID_FACLATAM = 1  # API Faclatam

    MOTIVO_ANULACION_FACTURA_CODIGO = "2"  # API Faclatam
    TIPO_OPERACION_NOTA_CRED_QUE_REFERENCIA_FACT_ID_FACLATAM = 12

    # API faclatam sector transporte
    IDENTIFICADOR_KILOGRAMOS = 1
    IDENTIFICADOR_GALONES = 2
    ID_FACLATM_KILOGRAMOS = 767
    ID_FACLATAM_GALONES = 686

    TIPO_OPERACION_TRANSPORTE = "12"
    TIPO_OPERACION_MANDATO = "11"
    TIPO_OPERACION_EXPORTACION = "04"
    ID_TIPO_OPERACION_NO_RESIDENTE = None  # TODO: Pendiente por definir

    @classmethod
    def es_factura_de_venta_o_nota_credito_o_nota_debito(
        cls, tipo_documento: str
    ) -> bool:
        """
        Verifica si el tipo de documento es factura de venta, nota crédito o nota
        débito.
        """
        return tipo_documento in (
            cls.TIPO_DOC_FACTURA_VENTA_NAL,
            cls.TIPO_DOC_NOTA_CREDITO,
            cls.TIPO_DOC_NOTA_DEBITO,
        )

    @classmethod
    def es_nota_credito_factura_de_venta(cls, tipo_documento: str) -> bool:
        """
        Verifica si el tipo de documento es nota crédito de factura de venta.
        """
        return tipo_documento == cls.TIPO_DOC_NOTA_CREDITO

    @classmethod
    def es_nota_debito_factura_de_venta(cls, tipo_documento: str) -> bool:
        """
        Verifica si el tipo de documento es nota débito de factura de venta.
        """
        return tipo_documento == cls.TIPO_DOC_NOTA_DEBITO

    @classmethod
    def es_nota_credito_factura_de_compra(cls, tipo_documento: str) -> bool:
        """
        Verifica si el tipo de documento es nota crédito de factura de compra.
        """
        return tipo_documento == cls.TIPO_DOC_NOTA_AJUSTE


# type_document_id que requieren technical_key (Lambda obtiene de numbering-range)
TYPE_DOCUMENT_IDS_REQUIEREN_TECHNICAL_KEY = (
    DocumentoInfo.ID_TIPO_DOC_FACTURA_VENTA_NAL,
    DocumentoInfo.ID_TIPO_DOC_FACTURA_EXPORTACION,
    DocumentoInfo.ID_TIPO_DOC_FACTURA_CONTINGENCIA,
)


class ResolucionRegistroFaclatam:
    """
    Una resolución en el ERP = una petición a Faclatam (un type_document_id según el tipo).
    Usa DocumentoInfo para los IDs de Faclatam.
    """

    # clase_documento (ERP) -> type_document_id (Faclatam) para la resolución que se crea.
    # Todos los type_document_id de tu lista están mapeados; el payload (prefix, from, to o full) ya se arma en _construir_json_faclatam_para_cola.
    CLASE_A_TYPE_DOCUMENT_ID: Dict[int, int] = {
        # Emitidas por la DIAN (requieren technical_key vía numbering-range salvo 15)
        1: DocumentoInfo.ID_TIPO_DOC_FACTURA_VENTA_NAL,
        2: DocumentoInfo.ID_TIPO_DOC_FACTURA_EXPORTACION,
        3: DocumentoInfo.ID_TIPO_DOC_FACTURA_CONTINGENCIA,
        7: DocumentoInfo.ID_TIPO_DOC_SOPORTE,
        15: DocumentoInfo.ID_TIPO_DOC_EQUIVALENTE_POS,  # 15 sin technical_key; si usas 20, también mapea a 15
        20: DocumentoInfo.ID_TIPO_DOC_EQUIVALENTE_POS,
        # La DIAN no las emite; Faclatam solo pide prefix, from, to
        4: DocumentoInfo.ID_TIPO_DOC_NOTA_CREDITO,
        5: DocumentoInfo.ID_TIPO_DOC_NOTA_DEBITO,
        13: DocumentoInfo.ID_TIPO_DOC_NOTA_AJUSTE_DOC_SOPORTE,
        25: DocumentoInfo.ID_TIPO_DOC_EQUIVALENTE_POS_NOTA_DEB,
        26: DocumentoInfo.ID_TIPO_DOC_EQUIVALENTE_POS_NOTA_CRE,
    }

    @classmethod
    def get_type_document_id(cls, clase_documento: int) -> Optional[int]:
        """
        Devuelve el type_document_id (DocumentoInfo) para Faclatam; None si no
        soportado.
        """
        return cls.CLASE_A_TYPE_DOCUMENT_ID.get(clase_documento)

    @classmethod
    def soporta_registro(cls, clase_documento: int) -> bool:
        """
        Indica si la clase de documento admite registro de resolución en Faclatam.
        """
        return clase_documento in cls.CLASE_A_TYPE_DOCUMENT_ID
