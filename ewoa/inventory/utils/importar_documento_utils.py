"""
Utilidades para importar documentos desde Excel
"""

from datetime import date
from decimal import Decimal
from typing import List, Optional, Tuple

from django.contrib.auth import get_user_model

from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento

User = get_user_model()


def extraer_prefijo_folio(
    prefijo_folio: str, prefijos_bodega: List[str]
) -> Tuple[str, int]:
    """
    Extrae prefijo y folio desde un string combinado (ej: "FE135").
    Busca el prefijo en la lista de prefijos de bodega.

    Args:
        prefijo_folio: String que puede contener prefijo y folio juntos
        prefijos_bodega: Lista de prefijos válidos de bodega

    Returns:
        Tupla (prefijo, folio)

    Ejemplo:
        extraer_prefijo_folio("FE135", ["FE", "FV"]) -> ("FE", 135)
        extraer_prefijo_folio("FV-123", ["FE", "FV"]) -> ("FV", 123)
    """
    if not prefijo_folio or not prefijo_folio.strip():
        return "", 0

    prefijo_folio = prefijo_folio.strip()

    # Si tiene guión, separar por guión
    if "-" in prefijo_folio:
        partes = prefijo_folio.split("-", 1)
        prefijo = partes[0].strip()
        try:
            folio = int(partes[1].strip())
        except (ValueError, IndexError):
            return prefijo, 0
        return prefijo, folio

    # Buscar prefijo en la lista de prefijos de bodega
    encontrado_prefijo = False
    prefijo_encontrado = ""
    folio_str = ""

    for prefijo_bodega in prefijos_bodega:
        if not prefijo_bodega:
            continue
        len_prefijo = len(prefijo_bodega)
        if len(prefijo_folio) >= len_prefijo:
            if prefijo_folio[:len_prefijo] == prefijo_bodega:
                prefijo_encontrado = prefijo_bodega
                resto = prefijo_folio[len_prefijo:]
                # Verificar que el resto sea numérico
                if resto.isdigit():
                    encontrado_prefijo = True
                    folio_str = resto
                    break

    if encontrado_prefijo and folio_str:
        return prefijo_encontrado, int(folio_str)

    # Si no se encontró prefijo, intentar extraer números del final
    prefijo = ""
    folio_str = ""
    for c in prefijo_folio:
        if c.isdigit():
            folio_str += c
        else:
            prefijo += c

    if folio_str:
        prefijo_final = prefijo.strip() if prefijo.strip() else "FE"
        # Validar que el prefijo extraído esté en la lista de prefijos válidos
        if prefijo_final in prefijos_bodega:
            return prefijo_final, int(folio_str)
        # Si no está en la lista, usar el primer prefijo válido disponible o "FE" por defecto
        if prefijos_bodega:
            return prefijos_bodega[0], int(folio_str)
        return "FE", int(folio_str)

    # Si no se pudo extraer nada, retornar vacío
    return "", 0


def obtener_nit_empresa(user) -> Optional[str]:
    """
    Obtiene el NIT de la empresa del usuario actual.

    Args:
        user: Usuario de Django

    Returns:
        NIT de la empresa o None si no se encuentra
    """
    if not user:
        return None

    if hasattr(user, "empresa") and user.empresa:
        return user.empresa.nit

    return None


def buscar_factura_relacionada(
    prefijo: str,
    folio: int,
    nit_receptor: str,
    fecha: date,
    valor: Decimal,
    tipo_documento_clase: int,
) -> Optional[Documento]:
    """
    Busca una factura relacionada por prefijo, folio, tercero, fecha y valor aproximado.

    Args:
        prefijo: Prefijo del documento
        folio: Número de folio
        nit_receptor: NIT del receptor (tercero)
        fecha: Fecha del documento
        valor: Valor total del documento
        tipo_documento_clase: Clase de documento (1=Factura Venta, etc.)

    Returns:
        Documento encontrado o None
    """
    from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

    if not prefijo or not folio:
        return None

    try:
        # Buscar por prefijo y número exacto
        documentos = Documento.objects.filter(
            prefijo=prefijo,
            numero_documento=folio,
            fecha=fecha,
        )

        # Filtrar por tipo de documento si es factura venta
        if tipo_documento_clase == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            documentos = documentos.filter(
                tipo_de_documento__clase_documento=tipo_documento_clase
            )

        # Filtrar por tercero si se proporciona NIT
        if nit_receptor:
            documentos = documentos.filter(tercero__identificacion=nit_receptor)

        documento = documentos.first()

        # Validar que el valor sea similar (con margen del 1%)
        if documento:
            valor_doc = getattr(documento, "gran_total", None)
            if valor_doc:
                diferencia = abs(float(valor_doc) - float(valor))
                margen = float(valor) * 0.01  # 1% de margen
                if diferencia <= margen:
                    return documento

        return documento if documento else None

    except Exception:
        return None


def calcular_valor_sin_iva(
    valor_total: Decimal, valor_iva: Decimal, restar_iva: bool
) -> Decimal:
    """
    Calcula el valor sin IVA según la configuración.

    Args:
        valor_total: Valor total del documento
        valor_iva: Valor del IVA
        restar_iva: Si True, resta el IVA del total; si False, retorna el total

    Returns:
        Valor calculado sin IVA o con IVA según configuración
    """
    if not restar_iva:
        return Decimal(str(valor_total))

    valor_iva_decimal = Decimal(str(valor_iva)) if valor_iva else Decimal("0")
    valor_total_decimal = Decimal(str(valor_total))

    return valor_total_decimal - valor_iva_decimal


def obtener_configuracion_iva_incluido(user) -> bool:
    """
    Obtiene la configuración de si el IVA está incluido en el precio.

    Args:
        user: Usuario de Django

    Returns:
        True si el IVA está incluido, False si no
    """
    from ewoa.core.models.configuracion_general import ConfiguracionGeneral

    try:
        config = ConfiguracionGeneral.obtener("ivaIncluidoEnElPrecio")
        if config.valor_texto:
            return config.valor_texto.upper() == "S"
        return False
    except Exception:
        return False


def obtener_prefijos_bodega() -> List[str]:
    """
    Obtiene la lista de prefijos de bodegas activas.

    Returns:
        Lista de prefijos de bodegas activas
    """
    prefijos = Bodega.objects.filter(activo=True).values_list("prefijo", flat=True)
    return [p for p in prefijos if p]  # Filtrar valores None o vacíos
