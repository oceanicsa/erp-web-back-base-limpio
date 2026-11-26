"""
Constantes para el modelo TipoDocumento.
"""

from typing import Dict, List, Optional


class TipoDocumentoConstants:
    """
    Constantes para TipoDocumento.
    """

    # Código maestro del tipo de documento de consumo de kits
    CODIGO_CONSUMO_KITS = "CONK"
    CODIGOS_PRESET_CONSUMO_KITS = ("FEP", "REM")

    # Constantes para clases de documento
    CLASE_FACTURA_VENTA = 1
    CLASE_NC_FACTURA_VENTA = 2
    CLASE_ND_FACTURA_VENTA = 3
    CLASE_FACTURA_COMPRA = 4
    CLASE_NC_FACTURA_COMPRA = 5
    CLASE_ND_FACTURA_COMPRA = 6
    CLASE_DOC_SOPORTE = 7
    CLASE_NOTA_AJUSTE_DOC_SOPORTE = 8
    CLASE_MOVIMIENTO = 10
    CLASE_COTIZACION_VENTA = 15
    CLASE_PEDIDO_VENTA = 16
    CLASE_REMISION_VENTA = 17
    CLASE_SEPARADO_VENTA = 22
    CLASE_ORDEN_COMPRA = 21
    CLASE_SALDO_INICIAL_CXC = 18
    CLASE_SALDO_INICIAL_CXP = 19

    # Constantes para naturaleza
    NATURALEZA_ENTRADA = "E"
    NATURALEZA_SALIDA = "S"
    NATURALEZA_TRASLADO = "T"

    # Constantes para cabecera requerida
    CAB_REQ_NO = 0
    CAB_REQ_SI_UNICO = 1
    CAB_REQ_SI_MULTIPLE = 2
    CAB_REQ_SI_REQUERIDO = 1
    CAB_REQ_SI_OPCIONAL = 2

    # Operador crediticio: solo No u opcional (no aplica requerido obligatorio)
    CAB_REQ_OPERADOR_CREDITICIO_NO = 0
    CAB_REQ_OPERADOR_CREDITICIO_OPCIONAL = 2

    # Constantes para detalle requerido
    DET_REQ_NO = 0
    DET_REQ_SI_REQUERIDO = 1
    DET_REQ_SI_OPCIONAL = 2

    # Diccionario para mostrar nombres de naturaleza
    NATURALEZA_DISPLAY = {
        NATURALEZA_ENTRADA: "Entrada",
        NATURALEZA_SALIDA: "Salida",
        NATURALEZA_TRASLADO: "Traslado",
    }

    # Diccionario para mostrar nombres de clase de documento
    CLASE_DOCUMENTO_DISPLAY = {
        CLASE_FACTURA_VENTA: "Factura Venta",
        CLASE_NC_FACTURA_VENTA: "NC Factura Venta",
        CLASE_ND_FACTURA_VENTA: "ND Factura Venta",
        CLASE_FACTURA_COMPRA: "Factura Compra",
        CLASE_NC_FACTURA_COMPRA: "NC Factura Compra",
        CLASE_ND_FACTURA_COMPRA: "ND Factura Compra",
        CLASE_DOC_SOPORTE: "Doc. Soporte",
        CLASE_NOTA_AJUSTE_DOC_SOPORTE: "Nota Ajuste Doc. Soporte",
        CLASE_MOVIMIENTO: "Movimiento (E/S/T)",
        CLASE_COTIZACION_VENTA: "Cotización Venta",
        CLASE_PEDIDO_VENTA: "Pedido Venta",
        CLASE_REMISION_VENTA: "Remisión Venta",
        CLASE_SEPARADO_VENTA: "Separado",
        CLASE_ORDEN_COMPRA: "Orden De Compra",
        CLASE_SALDO_INICIAL_CXC: "Saldo Inicial CxC",
        CLASE_SALDO_INICIAL_CXP: "Saldo Inicial CxP",
    }

    CODIGO_TIPO_SALDO_INICIAL_CXC = "SICXC"
    CODIGO_TIPO_SALDO_INICIAL_CXP = "SICXP"
    CODIGO_TIPO_SALDO_INICIAL_INVENTARIO = "SINV"

    # Constantes de configuraciones esperadas
    CONFIGURACIONES_ESPERADAS = [
        "det_sol_codigo_barras",
        "costo_unitario_a_partir_de_costo_total",
        "maximo_items_en_documento",
        "inhabilitar_edicion_despues_de_impreso",
    ]

    @classmethod
    def get_clases_venta(cls) -> List[int]:
        """
        Obtener lista de clases de documento de venta.
        """
        return [
            cls.CLASE_FACTURA_VENTA,
            cls.CLASE_NC_FACTURA_VENTA,
            cls.CLASE_ND_FACTURA_VENTA,
        ]

    @classmethod
    def get_clases_compra(cls) -> List[int]:
        """
        Obtener lista de clases de documento de compra.
        """
        return [
            cls.CLASE_FACTURA_COMPRA,
            cls.CLASE_NC_FACTURA_COMPRA,
            cls.CLASE_ND_FACTURA_COMPRA,
            cls.CLASE_DOC_SOPORTE,
            cls.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        ]

    @classmethod
    def get_clases_compra_doc_externo_requerido(cls) -> List[int]:
        """
        FC/NC/ND compra y documento soporte: documento externo requerido.
        """
        return [
            cls.CLASE_FACTURA_COMPRA,
            cls.CLASE_NC_FACTURA_COMPRA,
            cls.CLASE_ND_FACTURA_COMPRA,
            cls.CLASE_DOC_SOPORTE,
        ]

    @classmethod
    def get_clase_naturaleza_rules(cls) -> Dict[int, str]:
        """
        Obtener reglas de compatibilidad entre clase documento y naturaleza.
        """
        return {
            cls.CLASE_FACTURA_VENTA: cls.NATURALEZA_SALIDA,
            cls.CLASE_NC_FACTURA_VENTA: cls.NATURALEZA_ENTRADA,
            cls.CLASE_ND_FACTURA_VENTA: cls.NATURALEZA_SALIDA,
            cls.CLASE_FACTURA_COMPRA: cls.NATURALEZA_ENTRADA,
            cls.CLASE_NC_FACTURA_COMPRA: cls.NATURALEZA_SALIDA,
            cls.CLASE_ND_FACTURA_COMPRA: cls.NATURALEZA_ENTRADA,
            cls.CLASE_DOC_SOPORTE: cls.NATURALEZA_ENTRADA,
            cls.CLASE_NOTA_AJUSTE_DOC_SOPORTE: cls.NATURALEZA_SALIDA,
            cls.CLASE_COTIZACION_VENTA: cls.NATURALEZA_SALIDA,
            cls.CLASE_PEDIDO_VENTA: cls.NATURALEZA_SALIDA,
            cls.CLASE_REMISION_VENTA: cls.NATURALEZA_SALIDA,
            cls.CLASE_SEPARADO_VENTA: cls.NATURALEZA_SALIDA,
        }

    @classmethod
    def get_clases_flujo_ventas(cls) -> List[int]:
        return [
            cls.CLASE_FACTURA_VENTA,
            cls.CLASE_NC_FACTURA_VENTA,
            cls.CLASE_ND_FACTURA_VENTA,
            cls.CLASE_COTIZACION_VENTA,
            cls.CLASE_PEDIDO_VENTA,
            cls.CLASE_REMISION_VENTA,
            cls.CLASE_SEPARADO_VENTA,
        ]

    @classmethod
    def get_clases_flujo_compras(cls) -> List[int]:
        return [
            cls.CLASE_FACTURA_COMPRA,
            cls.CLASE_NC_FACTURA_COMPRA,
            cls.CLASE_ND_FACTURA_COMPRA,
            cls.CLASE_DOC_SOPORTE,
            cls.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
            cls.CLASE_ORDEN_COMPRA,
        ]

    @classmethod
    def get_clases_sin_documento_electronico(cls) -> List[int]:
        return [
            cls.CLASE_FACTURA_COMPRA,
            cls.CLASE_NC_FACTURA_COMPRA,
            cls.CLASE_ND_FACTURA_COMPRA,
            cls.CLASE_MOVIMIENTO,
            cls.CLASE_COTIZACION_VENTA,
            cls.CLASE_PEDIDO_VENTA,
            cls.CLASE_REMISION_VENTA,
            cls.CLASE_ORDEN_COMPRA,
            cls.CLASE_SEPARADO_VENTA,
        ]

    @classmethod
    def get_clases_con_observacion_simplificada(cls) -> List[int]:
        """
        Clases del flujo simplificado: observación requerida u opcional (no 0).
        """
        return (
            cls.get_clases_flujo_ventas()
            + cls.get_clases_flujo_compras()
            + [cls.CLASE_MOVIMIENTO]
        )

    @classmethod
    def get_clases_con_costo_y_precio_venta(cls) -> List[int]:
        return [
            cls.CLASE_FACTURA_VENTA,
            cls.CLASE_NC_FACTURA_VENTA,
            cls.CLASE_ND_FACTURA_VENTA,
            cls.CLASE_COTIZACION_VENTA,
            cls.CLASE_PEDIDO_VENTA,
            cls.CLASE_REMISION_VENTA,
        ]

    @classmethod
    def es_clase_separado(cls, clase_documento: int) -> bool:
        return int(clase_documento) == cls.CLASE_SEPARADO_VENTA

    @classmethod
    def get_naturaleza_display(cls, naturaleza: str) -> str:
        """
        Obtener nombre de display para una naturaleza.
        """
        return cls.NATURALEZA_DISPLAY.get(naturaleza, naturaleza)

    @classmethod
    def get_clase_documento_display(cls, clase_documento: int) -> str:
        """
        Obtener nombre de display para una clase de documento.
        """
        return cls.CLASE_DOCUMENTO_DISPLAY.get(
            clase_documento, f"Clase {clase_documento}"
        )

    @classmethod
    def obtener_clase_desde_tipo_excel(cls, tipo_documento_excel: str) -> Optional[int]:
        """Mapea el tipo de documento del Excel a la clase de documento interna.

        Args:
            tipo_documento_excel: Tipo desde Excel (ej: "FACTURA VENTA", "FC", "FV")

        Returns:
            Clase de documento (int) o None si no es válido
        """
        if not tipo_documento_excel:
            return None

        tipo_normalizado = str(tipo_documento_excel).strip().upper()

        # Mapeo de valores comunes del Excel a clases de documento
        mapeo = {
            # Facturas de Venta
            "FACTURA VENTA": cls.CLASE_FACTURA_VENTA,
            "FV": cls.CLASE_FACTURA_VENTA,
            "FE": cls.CLASE_FACTURA_VENTA,  # Factura Electrónica de Venta
            "FACTURA ELECTRONICA VENTA": cls.CLASE_FACTURA_VENTA,
            "FACTURA ELECTRÓNICA VENTA": cls.CLASE_FACTURA_VENTA,
            # Notas Crédito Venta
            "NOTA CREDITO VENTA": cls.CLASE_NC_FACTURA_VENTA,
            "NC VENTA": cls.CLASE_NC_FACTURA_VENTA,
            "NCV": cls.CLASE_NC_FACTURA_VENTA,
            # Por defecto asumimos venta si no se especifica
            "NC": cls.CLASE_NC_FACTURA_VENTA,
            # Notas Débito Venta
            "NOTA DEBITO VENTA": cls.CLASE_ND_FACTURA_VENTA,
            "ND VENTA": cls.CLASE_ND_FACTURA_VENTA,
            "NDV": cls.CLASE_ND_FACTURA_VENTA,
            "ND": cls.CLASE_ND_FACTURA_VENTA,
            # Facturas de Compra
            "FACTURA COMPRA": cls.CLASE_FACTURA_COMPRA,
            "FC": cls.CLASE_FACTURA_COMPRA,
            "FACTURA ELECTRONICA COMPRA": cls.CLASE_FACTURA_COMPRA,
            "FACTURA ELECTRÓNICA COMPRA": cls.CLASE_FACTURA_COMPRA,
            # Notas Crédito Compra
            "NOTA CREDITO COMPRA": cls.CLASE_NC_FACTURA_COMPRA,
            "NC COMPRA": cls.CLASE_NC_FACTURA_COMPRA,
            "NCC": cls.CLASE_NC_FACTURA_COMPRA,
            # Notas Débito Compra
            "NOTA DEBITO COMPRA": cls.CLASE_ND_FACTURA_COMPRA,
            "ND COMPRA": cls.CLASE_ND_FACTURA_COMPRA,
            "NDC": cls.CLASE_ND_FACTURA_COMPRA,
            # Documento Soporte
            "DOCUMENTO SOPORTE": cls.CLASE_DOC_SOPORTE,
            "DS": cls.CLASE_DOC_SOPORTE,
            "DOC SOPORTE": cls.CLASE_DOC_SOPORTE,
            # Nota Ajuste Documento Soporte
            "NOTA AJUSTE DOC SOPORTE": cls.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
            "NADS": cls.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        }

        # Buscar coincidencia exacta
        if tipo_normalizado in mapeo:
            return mapeo[tipo_normalizado]

        # Coincidencia parcial (espacios adicionales o variaciones)
        for clave, valor in mapeo.items():
            if clave in tipo_normalizado or tipo_normalizado in clave:
                return valor

        return None
