"""
Servicios para el modelo DocumentoItem.
"""

# pylint: disable=too-many-lines,too-many-locals,too-many-arguments
# pylint: disable=too-many-return-statements,protected-access,raise-missing-from
# pylint: disable=broad-exception-caught,no-else-return,consider-using-in
# pylint: disable=use-maxsplit-arg,logging-fstring-interpolation,chained-comparison
# pylint: disable=fixme,unused-variable

import logging
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any, Dict, Optional

from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Sum
from django.utils.translation import gettext as _

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.tercero import Tercero
from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tenant_transaction import atomic_tenant, atomic_tenant_from_context
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoNotFoundError
from ewoa.inventory.errors.errores_documento_generacion import DocumentoGeneracionError
from ewoa.inventory.errors.errores_documento_item import (
    DocumentoItemCreateError,
    DocumentoItemDescuentoRequeridoError,
    DocumentoItemDescuentoRestringidoError,
    DocumentoItemEliminacionRestringidaError,
    DocumentoItemInUseError,
    DocumentoItemItemNotFoundError,
    DocumentoItemNotFoundError,
    DocumentoItemPermissionError,
    DocumentoItemRequiredFieldError,
    DocumentoItemValidationError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    OrigenChoices,
    SaldoProducto,
    SaldoProductoLog,
)
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tasa_impuestos import (
    DianIcuiTarifa,
    DianImpuestoCigarrilloTarifa,
    DianImpuestoLicorTarifa,
    DianTarifaInc,
    DianTarifaIva,
)
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.serializers.documentos import (
    DocumentoItemReadSerializer,
    DocumentoItemSerializer,
)
from ewoa.inventory.services.documento_kit_services import DocumentoKitService
from ewoa.inventory.utils.documento_observacion_limits import (
    validar_longitud_observaciones_item_documento,
)
from ewoa.inventory.utils.producto_usar_en_facturacion import (
    validar_producto_usar_en_facturacion_en_documento,
)
from ewoa.users.services.usuario_borrar_productos_service import (
    cantidad_reducida,
    usuario_debe_bloquear_eliminar_o_reducir_item,
)
from ewoa.users.services.usuario_descuentos_movimientos_service import (
    usuario_prohibe_descuentos_movimientos,
)


# Constantes para evitar valores hardcodeados
class DocumentoItemConstants:
    """
    Constantes para DocumentoItem.
    """

    _OFFLINE_ITEM_MARKER_PREFIX = "[INV_OFFLINE_ITEM:"
    ESTADO_EDICION_EN_EDICION = 0

    # Tipos de documento (códigos)
    TIPO_COMPRA = "compra"
    TIPO_VENTA = "venta"
    TIPO_TRASLADO = "traslado"

    # Modos de cálculo de impuestos para ventas
    # Según documento funcional: FUN APP DctoIN-Item-105-Calculo Impuestos/Totales
    MODO_IMPUESTOS_NO_INCLUIDOS = 1  # Modo 1: Impuestos NO están incluidos en el precio
    MODO_IMPUESTOS_INCLUIDOS_DESCUENTO_DINERO = "2a"  # Modo 2a: Descuento en dinero
    MODO_IMPUESTOS_INCLUIDOS_MODO_1 = "2b"  # Modo 2b: Modo 1
    MODO_IMPUESTOS_INCLUIDOS_MODO_2 = "2c"  # Modo 2c: Modo 2 (con ajuste DIAN)
    MODO_IMPUESTOS_INCLUIDOS_MODO_3 = "2d"  # Modo 2d: Modo 3

    # Ajuste DIAN: tolerancia de $+-2 pesos
    AJUSTE_DIAN_TOLERANCIA = Decimal("2.00")

    # Mensajes de error comunes
    MSG_DOCUMENTO_NO_EDITABLE = "El documento no está en estado editable"
    MSG_PERIODO_NO_ABIERTO = "El período del documento no está abierto"
    MSG_PERIODO_NO_EXISTE = "El período del documento no existe"


if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()

logger = logging.getLogger(__name__)

_LOG_PREFIX = "[items-documento-inv]"


class CalculoImpuestoDescuentoTotalItem:
    """Clase auxiliar para cálculos de impuestos, descuentos y totales de items.

    Encapsula toda la lógica de cálculo según el documento funcional: FUN APP DctoIN-
    Item-105-Calculo Impuestos/Totales
    """

    @staticmethod
    def _redondear_totales(value: Decimal) -> Decimal:
        """Redondear totales según estándar del sistema.

        Usa redondeo a 2 decimales para totales monetarios.
        """
        return value.quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")

    @staticmethod
    def _limitar_decimal(
        value: Decimal, max_digits: int, decimal_places: int
    ) -> Decimal:
        """
        Limitar un Decimal a los dígitos máximos permitidos por el modelo.
        """
        # "f" evita 0E-12 (str() científico no recorta decimales).
        str_value = format(value, "f")

        if "." in str_value:
            integer_part, decimal_part = str_value.split(".")
        else:
            integer_part = str_value
            decimal_part = "0"

        max_integer_digits = max_digits - decimal_places
        if len(integer_part) > max_integer_digits:
            integer_part = integer_part[:max_integer_digits]

        if len(decimal_part) > decimal_places:
            decimal_part = decimal_part[:decimal_places]

        if decimal_part == "0" or decimal_part == "":
            return Decimal(integer_part)
        else:
            return Decimal(f"{integer_part}.{decimal_part}")

    @staticmethod
    def _normalizar_id_impuesto(impuesto_data: Any) -> Optional[int]:
        """
        Normalizar ID de impuesto que puede venir como:
        - int: ID directo
        - dict: {"value": id, "display_name": "..."}
        - None: No hay impuesto

        Args:
            impuesto_data: Datos del impuesto (puede ser int, dict o None)

        Returns:
            ID del impuesto como int, o None si no hay impuesto
        """
        if impuesto_data is None:
            return None

        if isinstance(impuesto_data, int):
            return impuesto_data

        if isinstance(impuesto_data, str):
            s = impuesto_data.strip()
            if not s:
                return None
            try:
                return int(s)
            except ValueError:
                return None

        if isinstance(impuesto_data, dict):
            raw = impuesto_data.get("value")
            if raw is None:
                raw = impuesto_data.get("id")
            return CalculoImpuestoDescuentoTotalItem._normalizar_id_impuesto(raw)

        pk = getattr(impuesto_data, "pk", None)
        if pk is not None:
            try:
                return int(pk)
            except (TypeError, ValueError):
                return None

        return None

    @staticmethod
    def _determinar_modo_calculo_venta(data: Dict[str, Any]) -> int:
        """Determinar el modo de cálculo de impuestos para ventas.

        Según documento funcional:
        - Modo 1: Impuestos NO incluidos
        - Modo 2: Impuestos incluidos - descuento en dinero, no en %
        - Modo 3: Impuestos incluidos

        Prioridad de determinación:
        1. Si impuestos NO están incluidos => Modo 1
        2. Si impuestos incluidos y descuento_dinero>0 y %Dscto==0 => Modo 2a
        3. Si impuestos SÍ están incluidos => Modo 3 (siempre 2c - fórmula Modo 2)

        Args:
            data: Datos del item

        Returns:
            Modo de cálculo (1, "2a", "2c")
        """
        # Impuestos incluidos: ConfiguracionGeneral retorna booleano.
        impuestos_incluidos = ConfiguracionGeneral.empresa_impuesto_incluido_en_precio()

        # Si los impuestos NO están incluidos => Modo 1
        if not impuestos_incluidos:
            return DocumentoItemConstants.MODO_IMPUESTOS_NO_INCLUIDOS

        # Modo 2: solo si impuestos están incluidos Y hay descuento en dinero sin %Dscto
        descuento_porcentaje = Decimal(str(data.get("descuento_porcentaje", 0)))
        descuento_adicional = Decimal(str(data.get("descuento_valor", 0)))
        if (
            impuestos_incluidos
            and descuento_adicional > 0
            and descuento_porcentaje == 0
        ):
            return DocumentoItemConstants.MODO_IMPUESTOS_INCLUIDOS_DESCUENTO_DINERO

        # Modo 3: impuestos incluidos (siempre usa la fórmula del Modo 2 - 2c)
        return DocumentoItemConstants.MODO_IMPUESTOS_INCLUIDOS_MODO_2

    @staticmethod
    def _default_tarifas_impuesto_desde_producto(
        data: Dict[str, Any], producto: Producto
    ) -> None:
        if not CalculoImpuestoDescuentoTotalItem._normalizar_id_impuesto(
            data.get("impuesto_iva")
        ):
            tarifa_iva_pk = getattr(producto, "tarifa_iva_id", None)
            if tarifa_iva_pk:
                data["impuesto_iva"] = tarifa_iva_pk
        if not CalculoImpuestoDescuentoTotalItem._normalizar_id_impuesto(
            data.get("impuesto_inc")
        ):
            tarifa_inc_pk = getattr(producto, "tarifa_inc_id", None)
            if tarifa_inc_pk:
                data["impuesto_inc"] = tarifa_inc_pk

    @staticmethod
    def _porcentaje_iva_en_data(data: Dict[str, Any]) -> Decimal:
        impuesto_iva_id = CalculoImpuestoDescuentoTotalItem._normalizar_id_impuesto(
            data.get("impuesto_iva")
        )
        if not impuesto_iva_id:
            return Decimal("0")
        try:
            impuesto_iva = DianTarifaIva.objects.get(id=impuesto_iva_id)
        except DianTarifaIva.DoesNotExist:
            return Decimal("0")
        data["impuesto_iva_porcentaje"] = impuesto_iva.porcentaje
        data["impuesto_iva"] = impuesto_iva_id
        return impuesto_iva.porcentaje

    @staticmethod
    def _porcentaje_inc_en_data(data: Dict[str, Any]) -> Decimal:
        impuesto_inc_id = CalculoImpuestoDescuentoTotalItem._normalizar_id_impuesto(
            data.get("impuesto_inc")
        )
        if not impuesto_inc_id:
            return Decimal("0")
        try:
            impuesto_inc = DianTarifaInc.objects.get(id=impuesto_inc_id)
        except DianTarifaInc.DoesNotExist:
            return Decimal("0")
        data["impuesto_inc_porcentaje"] = impuesto_inc.porcentaje
        data["impuesto_inc"] = impuesto_inc_id
        return impuesto_inc.porcentaje

    @staticmethod
    def _porcentaje_icui_producto(
        data: Dict[str, Any], documento: Documento, producto: Producto
    ) -> Decimal:
        if not producto.icui_aplica:
            return Decimal("0")
        try:
            tarifa_icui = DianIcuiTarifa.objects.filter(
                anio=documento.fecha.year
            ).first()
        except (AttributeError, TypeError):
            return Decimal("0")
        if not tarifa_icui:
            return Decimal("0")
        porcentaje_icui = tarifa_icui.tarifa
        data["icui_tarifa"] = CalculoImpuestoDescuentoTotalItem._limitar_decimal(
            porcentaje_icui, max_digits=8, decimal_places=2
        )
        return porcentaje_icui

    @staticmethod
    def _obtener_porcentajes_impuestos(
        data: Dict[str, Any], documento: Documento, producto: Producto
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Obtener porcentajes de impuestos (IVA, INC, ICUI) y normalizar IDs.

        Returns:
            Tupla (porcentaje_iva, porcentaje_inc, porcentaje_icui)
        """
        CalculoImpuestoDescuentoTotalItem._default_tarifas_impuesto_desde_producto(
            data, producto
        )
        porcentaje_iva = CalculoImpuestoDescuentoTotalItem._porcentaje_iva_en_data(data)
        porcentaje_inc = CalculoImpuestoDescuentoTotalItem._porcentaje_inc_en_data(data)
        porcentaje_icui = CalculoImpuestoDescuentoTotalItem._porcentaje_icui_producto(
            data, documento, producto
        )
        return porcentaje_iva, porcentaje_inc, porcentaje_icui

    @staticmethod
    def _calcular_impuesto_ibua(
        producto: Producto, cantidad: Decimal
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Calcular IBUA si el producto tiene tarifa IBUA.

        Returns:
            Tupla (valor_ibua, ibua_contenido, ibua_tarifa)
        """
        valor_ibua = Decimal("0")
        ibua_contenido = Decimal("0")
        ibua_tarifa = Decimal("0")

        if producto.tarifa_ibua and producto.contenido_mililitros:
            try:
                tarifa_ibua = producto.tarifa_ibua
                ibua_tarifa = tarifa_ibua.tarifa
                ibua_contenido = producto.contenido_mililitros

                valor_ibua = CalculoImpuestoDescuentoTotalItem._redondear_totales(
                    ((ibua_contenido / Decimal("100")) * ibua_tarifa) * cantidad
                )
            except (AttributeError, TypeError):
                pass

        return valor_ibua, ibua_contenido, ibua_tarifa

    @staticmethod
    def _calcular_impuesto_icui(
        producto: Producto,
        documento: Documento,
        base_iva: Decimal,
    ) -> Decimal:
        """Calcular ICUI si el producto aplica ICUI.

        Returns:
            Valor ICUI calculado
        """
        valor_icui = Decimal("0")

        if producto.icui_aplica:
            try:
                anio_documento = documento.fecha.year
                tarifa_icui = DianIcuiTarifa.objects.filter(anio=anio_documento).first()
                if tarifa_icui:
                    porcentaje_icui = tarifa_icui.tarifa
                    valor_icui = CalculoImpuestoDescuentoTotalItem._redondear_totales(
                        base_iva * (porcentaje_icui / Decimal("100"))
                    )
            except (AttributeError, TypeError):
                pass

        return valor_icui

    @staticmethod
    def _calcular_impuesto_licor(
        producto: Producto,
        documento: Documento,
        cantidad: Decimal,
    ) -> tuple[Decimal, Decimal]:
        """Calcular impuesto de licor si el producto aplica.

        Fórmula: Grados de alcohol * Tarifa vigente por grado * proporción al contenido
        Proporción: contenido / 750

        Args:
            producto: Producto con información de licor
            documento: Documento para obtener el año
            cantidad: Cantidad del item

        Returns:
            Tupla (valor_licor, licor_tarifa)
        """
        valor_licor = Decimal("0")
        licor_tarifa = Decimal("0")

        if not producto.con_impuesto_licor:
            return valor_licor, licor_tarifa

        if not producto.tipo_impuesto_licor or not producto.grado_alcohol:
            return valor_licor, licor_tarifa

        if not producto.contenido_mililitros or producto.contenido_mililitros <= 0:
            return valor_licor, licor_tarifa

        try:
            # Obtener tarifa vigente para el año del documento
            anio_documento = documento.fecha.year
            tarifa_licor = DianImpuestoLicorTarifa.objects.filter(
                anio=anio_documento,
                impuesto_licor_tipo=producto.tipo_impuesto_licor,
            ).first()

            if not tarifa_licor:
                return valor_licor, licor_tarifa

            licor_tarifa = tarifa_licor.tarifa
            grado_alcohol = producto.grado_alcohol
            contenido_ml = producto.contenido_mililitros

            # Fórmula: grados_alcohol * tarifa * (contenido / 750) * cantidad
            proporcion = contenido_ml / Decimal("750")
            valor_licor = CalculoImpuestoDescuentoTotalItem._redondear_totales(
                grado_alcohol * licor_tarifa * proporcion * cantidad
            )
        except (AttributeError, TypeError, Exception):
            # Si ocurre cualquier error al calcular el impuesto de licor,
            # se mantienen los valores por defecto (0) para no bloquear
            # el procesamiento del documento.
            pass

        return valor_licor, licor_tarifa

    @staticmethod
    def _calcular_impuesto_cigarrillo(
        producto: Producto,
        documento: Documento,
        cantidad: Decimal,
    ) -> tuple[Decimal, Decimal]:
        """Calcular impuesto de cigarrillo si el producto aplica.

        Fórmula: Tarifa vigente * cantidad_de_unidades * cantidad

        Args:
            producto: Producto con información de cigarrillo
            documento: Documento para obtener el año
            cantidad: Cantidad del item

        Returns:
            Tupla (valor_cigarrillo, cigarrillo_tarifa)
        """
        valor_cigarrillo = Decimal("0")
        cigarrillo_tarifa = Decimal("0")

        if not producto.con_impuesto_cigarrillo:
            return valor_cigarrillo, cigarrillo_tarifa

        # Parsear cantidad_de_unidades a Decimal antes de comparar
        cantidad_unidades_decimal = (
            Decimal(str(producto.cantidad_de_unidades))
            if producto.cantidad_de_unidades is not None
            else Decimal("0")
        )

        if cantidad_unidades_decimal <= 0:
            return valor_cigarrillo, cigarrillo_tarifa

        try:
            # Obtener tarifa vigente para el año del documento
            anio_documento = documento.fecha.year
            tarifa_cigarrillo = DianImpuestoCigarrilloTarifa.objects.filter(
                anio=anio_documento
            ).first()

            if not tarifa_cigarrillo:
                return valor_cigarrillo, cigarrillo_tarifa

            cigarrillo_tarifa = tarifa_cigarrillo.tarifa

            # Fórmula: tarifa * cantidad_de_unidades * cantidad
            valor_cigarrillo = CalculoImpuestoDescuentoTotalItem._redondear_totales(
                cigarrillo_tarifa * cantidad_unidades_decimal * cantidad
            )
        except (AttributeError, TypeError, Exception):
            # Si ocurre cualquier error al calcular el impuesto de cigarrillo,
            # se mantienen los valores por defecto (0) para no bloquear
            # el procesamiento del documento.
            pass

        return valor_cigarrillo, cigarrillo_tarifa

    @staticmethod
    def _calcular_impuesto_icl(
        producto: Producto,
        documento: Documento,
        total: Decimal,
    ) -> tuple[Decimal, Decimal]:
        """Calcular ICL (Impuesto al Consumo de Licores) si aplica.

        Returns:
            Tupla (valor_icl, tarifa_icl)
        """
        valor_icl = Decimal("0")
        tarifa_icl = Decimal("0")

        try:
            config_tarifa = ConfiguracionGeneral.objects.filter(
                configuracion="tarifa_icl_porcentaje"
            ).first()

            if config_tarifa and config_tarifa.valor_numero:
                tarifa_icl = Decimal(str(config_tarifa.valor_numero))

                if tarifa_icl > 0:
                    valor_icl = CalculoImpuestoDescuentoTotalItem._redondear_totales(
                        total * (tarifa_icl / Decimal("100"))
                    )
        except Exception:
            pass

        return valor_icl, tarifa_icl

    @staticmethod
    def _calcular_y_asignar_ibua_en_data(
        data: Dict[str, Any], producto: Producto, cantidad: Decimal
    ) -> Decimal:
        valor_ibua, ibua_contenido, ibua_tarifa = (
            CalculoImpuestoDescuentoTotalItem._calcular_impuesto_ibua(
                producto, cantidad
            )
        )
        lim = CalculoImpuestoDescuentoTotalItem._limitar_decimal
        if valor_ibua > 0:
            data["ibua_contenido"] = lim(ibua_contenido, max_digits=8, decimal_places=2)
            data["ibua_tarifa"] = lim(ibua_tarifa, max_digits=8, decimal_places=2)
            data["ibua_valor"] = lim(valor_ibua, max_digits=11, decimal_places=2)
        else:
            data["ibua_contenido"] = Decimal("0")
            data["ibua_tarifa"] = Decimal("0")
            data["ibua_valor"] = Decimal("0")
        return valor_ibua

    @staticmethod
    def _calcular_y_asignar_licor_en_data(
        data: Dict[str, Any],
        producto: Producto,
        documento: Documento,
        cantidad: Decimal,
    ) -> Decimal:
        valor_licor, licor_tarifa = (
            CalculoImpuestoDescuentoTotalItem._calcular_impuesto_licor(
                producto, documento, cantidad
            )
        )
        lim = CalculoImpuestoDescuentoTotalItem._limitar_decimal
        if valor_licor > 0:
            data["licor_tarifa"] = lim(licor_tarifa, max_digits=8, decimal_places=2)
            data["licor_valor"] = lim(valor_licor, max_digits=11, decimal_places=2)
        else:
            data["licor_tarifa"] = Decimal("0")
            data["licor_valor"] = Decimal("0")
        return valor_licor

    @staticmethod
    def _calcular_y_asignar_cigarrillo_en_data(
        data: Dict[str, Any],
        producto: Producto,
        documento: Documento,
        cantidad: Decimal,
    ) -> Decimal:
        valor_cigarrillo, cigarrillo_tarifa = (
            CalculoImpuestoDescuentoTotalItem._calcular_impuesto_cigarrillo(
                producto, documento, cantidad
            )
        )
        lim = CalculoImpuestoDescuentoTotalItem._limitar_decimal
        if valor_cigarrillo > 0:
            data["cigarrillo_tarifa"] = lim(
                cigarrillo_tarifa, max_digits=8, decimal_places=2
            )
            data["cigarrillo_valor"] = lim(
                valor_cigarrillo, max_digits=11, decimal_places=2
            )
        else:
            data["cigarrillo_tarifa"] = Decimal("0")
            data["cigarrillo_valor"] = Decimal("0")
        return valor_cigarrillo

    @staticmethod
    def _calcular_y_asignar_icui_en_data(
        data: Dict[str, Any],
        producto: Producto,
        documento: Documento,
        base_iva: Decimal,
    ) -> Decimal:
        valor_icui = CalculoImpuestoDescuentoTotalItem._calcular_impuesto_icui(
            producto, documento, base_iva
        )
        if valor_icui > 0:
            data["icui_valor"] = CalculoImpuestoDescuentoTotalItem._limitar_decimal(
                valor_icui, max_digits=11, decimal_places=2
            )
        else:
            data["icui_valor"] = Decimal("0")
        return valor_icui

    @staticmethod
    def _calcular_y_asignar_icl_en_data(
        data: Dict[str, Any],
        producto: Producto,
        documento: Documento,
        base_calculo: Decimal,
    ) -> Decimal:
        valor_icl, _tarifa_icl = (
            CalculoImpuestoDescuentoTotalItem._calcular_impuesto_icl(
                producto, documento, base_calculo
            )
        )
        if valor_icl > 0:
            data["impuesto_icl_valor"] = (
                CalculoImpuestoDescuentoTotalItem._limitar_decimal(
                    valor_icl, max_digits=11, decimal_places=2
                )
            )
            data["impuesto_icl_total"] = data["impuesto_icl_valor"]
        else:
            data["impuesto_icl_valor"] = Decimal("0")
            data["impuesto_icl_total"] = Decimal("0")
        return valor_icl

    @staticmethod
    def _asignar_totales_linea_venta_en_data(
        data: Dict[str, Any],
        *,
        total: Decimal,
        base_iva: Decimal,
        base_ico: Decimal,
        valor_iva: Decimal,
        valor_ico: Decimal,
        descuento: Decimal,
        gran_total: Decimal,
    ) -> None:
        lim = CalculoImpuestoDescuentoTotalItem._limitar_decimal
        data["tot_valor_total"] = lim(total, max_digits=20, decimal_places=6)
        data["tot_base"] = lim(base_iva, max_digits=20, decimal_places=6)
        data["tot_valor_iva"] = lim(valor_iva, max_digits=20, decimal_places=6)
        data["tot_base_inc"] = lim(base_ico, max_digits=20, decimal_places=6)
        data["tot_valor_inc"] = lim(valor_ico, max_digits=20, decimal_places=6)
        data["tot_descuento"] = lim(descuento, max_digits=20, decimal_places=6)
        data["tot_gran_total"] = lim(gran_total, max_digits=20, decimal_places=6)

    @staticmethod
    def _gran_total_modo2c_desde_componentes(
        base_iva: Decimal,
        valor_iva: Decimal,
        valor_ico: Decimal,
        valor_ibua: Decimal,
        valor_icui: Decimal,
        valor_licor: Decimal,
        valor_cigarrillo: Decimal,
    ) -> Decimal:
        C = CalculoImpuestoDescuentoTotalItem
        return C._redondear_totales(
            base_iva
            + valor_iva
            + valor_ico
            + valor_ibua
            + valor_icui
            + valor_licor
            + valor_cigarrillo
        )

    @staticmethod
    def _ajustar_impuesto_mayor_modo2c_centavos(
        nombre_mayor: str,
        data: Dict[str, Any],
        valor_iva: Decimal,
        valor_ico: Decimal,
        valor_icui: Decimal,
        delta: Decimal,
        restar: bool,
    ) -> tuple[Decimal, Decimal, Decimal]:
        C = CalculoImpuestoDescuentoTotalItem
        ajuste = -delta if restar else delta
        if nombre_mayor == "iva":
            valor_iva = C._redondear_totales(valor_iva + ajuste)
        elif nombre_mayor == "ico":
            valor_ico = C._redondear_totales(valor_ico + ajuste)
        else:
            valor_icui = C._redondear_totales(valor_icui + ajuste)
            data["icui_valor"] = C._limitar_decimal(
                valor_icui, max_digits=11, decimal_places=2
            )
        return valor_iva, valor_ico, valor_icui

    @staticmethod
    def _ajustar_centavos_modo2c_si_aplica(
        data: Dict[str, Any],
        gran_total: Decimal,
        precio_total: Decimal,
        base_iva: Decimal,
        valor_iva: Decimal,
        valor_ico: Decimal,
        valor_icui: Decimal,
        valor_ibua: Decimal,
        valor_licor: Decimal,
        valor_cigarrillo: Decimal,
    ) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        C = CalculoImpuestoDescuentoTotalItem
        diferencia = gran_total - precio_total
        if diferencia == 0 or abs(diferencia) >= Decimal("1"):
            return valor_iva, valor_ico, valor_icui, gran_total

        impuestos_ajuste = (
            ("iva", valor_iva),
            ("ico", valor_ico),
            ("icui", valor_icui),
        )
        nombre_mayor, ref_mayor = max(impuestos_ajuste, key=lambda x: x[1])
        delta = abs(diferencia)
        ajuste_en_impuesto = False

        if ref_mayor > 0:
            if diferencia > 0 and ref_mayor >= delta:
                ajuste_en_impuesto = True
                valor_iva, valor_ico, valor_icui = (
                    C._ajustar_impuesto_mayor_modo2c_centavos(
                        nombre_mayor,
                        data,
                        valor_iva,
                        valor_ico,
                        valor_icui,
                        delta,
                        restar=True,
                    )
                )
            elif diferencia < 0:
                ajuste_en_impuesto = True
                valor_iva, valor_ico, valor_icui = (
                    C._ajustar_impuesto_mayor_modo2c_centavos(
                        nombre_mayor,
                        data,
                        valor_iva,
                        valor_ico,
                        valor_icui,
                        delta,
                        restar=False,
                    )
                )

        if ajuste_en_impuesto:
            gran_total = C._gran_total_modo2c_desde_componentes(
                base_iva,
                valor_iva,
                valor_ico,
                valor_ibua,
                valor_icui,
                valor_licor,
                valor_cigarrillo,
            )
        elif diferencia > 0:
            gran_total = C._redondear_totales(gran_total - diferencia)
        else:
            gran_total = C._redondear_totales(gran_total + delta)

        return valor_iva, valor_ico, valor_icui, gran_total

    @staticmethod
    def _ajustar_tolerancia_dian_modo2c_sin_descuento(
        descuento_porcentaje: Decimal,
        descuento_adicional: Decimal,
        gran_total: Decimal,
        base: Decimal,
        base_iva: Decimal,
        valor_iva: Decimal,
        valor_ico: Decimal,
        valor_ibua: Decimal,
        valor_icui: Decimal,
        valor_licor: Decimal,
        valor_cigarrillo: Decimal,
    ) -> tuple[Decimal, Decimal, Decimal]:
        C = CalculoImpuestoDescuentoTotalItem
        if descuento_porcentaje != 0 or descuento_adicional != 0:
            return valor_iva, valor_ico, gran_total

        diferencia = gran_total - base
        if abs(diferencia) <= DocumentoItemConstants.AJUSTE_DIAN_TOLERANCIA:
            return valor_iva, valor_ico, gran_total

        if gran_total > base:
            if valor_iva > 0:
                valor_iva = C._redondear_totales(valor_iva - diferencia)
            elif valor_ico > 0:
                valor_ico = C._redondear_totales(valor_ico - diferencia)
        else:
            if valor_iva > 0:
                valor_iva = C._redondear_totales(valor_iva + abs(diferencia))
            elif valor_ico > 0:
                valor_ico = C._redondear_totales(valor_ico + abs(diferencia))

        gran_total = C._gran_total_modo2c_desde_componentes(
            base_iva,
            valor_iva,
            valor_ico,
            valor_ibua,
            valor_icui,
            valor_licor,
            valor_cigarrillo,
        )
        return valor_iva, valor_ico, gran_total

    @staticmethod
    def _asignar_totales_finales_modo2c_en_data(
        data: Dict[str, Any],
        *,
        base_impuestos: Decimal,
        base_iva: Decimal,
        base_ico: Decimal,
        valor_iva: Decimal,
        valor_ico: Decimal,
        descuento: Decimal,
        gran_total: Decimal,
    ) -> None:
        lim = CalculoImpuestoDescuentoTotalItem._limitar_decimal
        data["tot_valor_total"] = lim(base_impuestos, max_digits=20, decimal_places=6)
        data["tot_base"] = lim(base_iva, max_digits=20, decimal_places=6)
        data["tot_valor_iva"] = lim(valor_iva, max_digits=20, decimal_places=6)
        data["tot_base_inc"] = lim(base_ico, max_digits=20, decimal_places=6)
        data["tot_valor_inc"] = lim(valor_ico, max_digits=20, decimal_places=6)
        data["tot_descuento"] = lim(descuento, max_digits=20, decimal_places=6)
        data["tot_gran_total"] = lim(gran_total, max_digits=20, decimal_places=6)

    @staticmethod
    def _validar_lvr_aux_modo2c(lvr_aux: Decimal) -> None:
        if lvr_aux > 0:
            return
        raise DocumentoItemValidationError(
            mensaje=(
                "El precio debe ser mayor al valor de los impuestos "
                "(IBUA, Licor, Cigarrillo)"
            ),
            solucion=(
                "Verifique que el precio unitario sea suficiente para cubrir "
                "los impuestos"
            ),
        )

    @staticmethod
    def _calcular_bases_impuestos_modo2c(
        data: Dict[str, Any],
        lvr_aux: Decimal,
        descuento_porcentaje: Decimal,
        descuento_adicional: Decimal,
        porcentaje_iva: Decimal,
        porcentaje_inc: Decimal,
        porcentaje_icui: Decimal,
    ) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal]:
        C = CalculoImpuestoDescuentoTotalItem
        suma_porcentajes = porcentaje_iva + porcentaje_inc + porcentaje_icui
        base_impuestos = C._redondear_totales(
            lvr_aux / (Decimal("1") + (suma_porcentajes / Decimal("100")))
        )
        descuento = C._redondear_totales(
            base_impuestos * (descuento_porcentaje / Decimal("100"))
        )
        descuento = C._redondear_totales(descuento + descuento_adicional)
        data["descuento_valor"] = C._limitar_decimal(
            descuento, max_digits=12, decimal_places=2
        )
        base_iva = C._redondear_totales(base_impuestos - descuento)
        valor_iva = Decimal("0")
        if porcentaje_iva > 0:
            valor_iva = C._redondear_totales(
                base_iva * (porcentaje_iva / Decimal("100"))
            )
        base_ico = base_iva
        valor_ico = Decimal("0")
        if porcentaje_inc > 0:
            valor_ico = C._redondear_totales(
                base_ico * (porcentaje_inc / Decimal("100"))
            )
        return descuento, base_impuestos, base_iva, valor_iva, base_ico, valor_ico

    @staticmethod
    def _calcular_modo_impuestos_no_incluidos(
        data: Dict[str, Any],
        cantidad: Decimal,
        documento: Documento,
        producto: Producto,
    ) -> Dict[str, Any]:
        """
        Calcular totales para documentos de venta - Modo 1.

        Modo 1: Impuestos NO están incluidos en el precio.
        """
        precio_unitario = Decimal(str(data.get("precio_unitario", 0)))
        descuento_porcentaje = Decimal(str(data.get("descuento_porcentaje", 0)))
        descuento_adicional = Decimal(str(data.get("descuento_valor", 0)))

        precio_total = CalculoImpuestoDescuentoTotalItem._limitar_decimal(
            precio_unitario * cantidad, max_digits=20, decimal_places=6
        )
        data["precio_total"] = precio_total

        base = precio_total

        descuento = Decimal("0")
        if descuento_porcentaje > 0:
            descuento = CalculoImpuestoDescuentoTotalItem._redondear_totales(
                base * (descuento_porcentaje / Decimal("100"))
            )
        descuento = CalculoImpuestoDescuentoTotalItem._redondear_totales(
            descuento + descuento_adicional
        )

        data["descuento_valor"] = CalculoImpuestoDescuentoTotalItem._limitar_decimal(
            descuento, max_digits=12, decimal_places=2
        )

        total = CalculoImpuestoDescuentoTotalItem._redondear_totales(base - descuento)

        porcentaje_iva, porcentaje_inc, porcentaje_icui = (
            CalculoImpuestoDescuentoTotalItem._obtener_porcentajes_impuestos(
                data, documento, producto
            )
        )

        base_iva = total
        valor_iva = Decimal("0")
        if porcentaje_iva > 0:
            valor_iva = CalculoImpuestoDescuentoTotalItem._redondear_totales(
                base_iva * (porcentaje_iva / Decimal("100"))
            )

        base_ico = total
        valor_ico = Decimal("0")
        if porcentaje_inc > 0:
            valor_ico = CalculoImpuestoDescuentoTotalItem._redondear_totales(
                base_ico * (porcentaje_inc / Decimal("100"))
            )

        C = CalculoImpuestoDescuentoTotalItem
        valor_ibua = C._calcular_y_asignar_ibua_en_data(data, producto, cantidad)
        valor_icui = C._calcular_y_asignar_icui_en_data(
            data, producto, documento, base_iva
        )
        valor_licor = C._calcular_y_asignar_licor_en_data(
            data, producto, documento, cantidad
        )
        valor_cigarrillo = C._calcular_y_asignar_cigarrillo_en_data(
            data, producto, documento, cantidad
        )
        valor_icl = C._calcular_y_asignar_icl_en_data(data, producto, documento, total)

        gran_total = C._redondear_totales(
            total
            + valor_iva
            + valor_ico
            + valor_ibua
            + valor_icui
            + valor_licor
            + valor_cigarrillo
            + valor_icl
        )
        C._asignar_totales_linea_venta_en_data(
            data,
            total=total,
            base_iva=base_iva,
            base_ico=base_ico,
            valor_iva=valor_iva,
            valor_ico=valor_ico,
            descuento=descuento,
            gran_total=gran_total,
        )

        return data

    @staticmethod
    def _calcular_modo_impuestos_incluidos_y_descuento_dinero(
        data: Dict[str, Any],
        cantidad: Decimal,
        documento: Documento,
        producto: Producto,
    ) -> Dict[str, Any]:
        """
        Calcular totales para documentos de venta - Modo 2a.

        Modo 2a: Impuestos incluidos - Descuento adicional en dinero.
        """
        precio_unitario = Decimal(str(data.get("precio_unitario", 0)))
        descuento_adicional = Decimal(str(data.get("descuento_valor", 0)))

        precio_total = CalculoImpuestoDescuentoTotalItem._limitar_decimal(
            precio_unitario * cantidad, max_digits=20, decimal_places=6
        )
        data["precio_total"] = precio_total

        base = precio_total

        C = CalculoImpuestoDescuentoTotalItem
        valor_ibua = C._calcular_y_asignar_ibua_en_data(data, producto, cantidad)
        valor_licor = C._calcular_y_asignar_licor_en_data(
            data, producto, documento, cantidad
        )
        valor_cigarrillo = C._calcular_y_asignar_cigarrillo_en_data(
            data, producto, documento, cantidad
        )

        total = C._redondear_totales(
            base - descuento_adicional - valor_ibua - valor_licor - valor_cigarrillo
        )

        # Si impuesto está incluido en precio, total debe ser > 0
        if total <= 0:
            raise DocumentoItemValidationError(
                mensaje=(
                    "El precio debe ser mayor al valor de los impuestos "
                    "(IBUA, Licor, Cigarrillo)"
                ),
                solucion=("Verifique que el precio unitario cubra los impuestos"),
            )

        data["descuento_valor"] = C._limitar_decimal(
            descuento_adicional, max_digits=12, decimal_places=2
        )

        porcentaje_iva, porcentaje_inc, porcentaje_icui = (
            C._obtener_porcentajes_impuestos(data, documento, producto)
        )

        suma_porcentajes = porcentaje_iva + porcentaje_inc + porcentaje_icui
        base_iva = C._redondear_totales(
            total / (Decimal("1") + (suma_porcentajes / Decimal("100")))
        )

        valor_iva = Decimal("0")
        if porcentaje_iva > 0:
            valor_iva = C._redondear_totales(
                base_iva * (porcentaje_iva / Decimal("100"))
            )

        base_ico = base_iva
        valor_ico = Decimal("0")
        if porcentaje_inc > 0:
            valor_ico = C._redondear_totales(
                base_ico * (porcentaje_inc / Decimal("100"))
            )

        # Residual: base+IVA (+INC) debe cerrar con total o el motor contable cuadra
        # con tolerancia 0,01 pero el CT exige débitos=creditos al cerrar (DOCCT_009).
        sin_inc_ni_icui = porcentaje_inc <= 0 and porcentaje_icui <= 0
        if porcentaje_iva > 0 and sin_inc_ni_icui:
            valor_iva = C._redondear_totales(total - base_iva)
        elif porcentaje_iva > 0 and valor_ico > 0:
            valor_iva = C._redondear_totales(total - base_iva - valor_ico)

        C._calcular_y_asignar_icui_en_data(data, producto, documento, base_iva)
        C._calcular_y_asignar_icl_en_data(data, producto, documento, total)

        gran_total = total + valor_ibua + valor_licor + valor_cigarrillo
        C._asignar_totales_linea_venta_en_data(
            data,
            total=total,
            base_iva=base_iva,
            base_ico=base_ico,
            valor_iva=valor_iva,
            valor_ico=valor_ico,
            descuento=descuento_adicional,
            gran_total=gran_total,
        )

        return data

    @staticmethod
    def _calcular_modo_impuestos_incluidos(
        data: Dict[str, Any],
        cantidad: Decimal,
        documento: Documento,
        producto: Producto,
    ) -> Dict[str, Any]:
        """
        Calcular totales para documentos de venta - Modo 2c.

        Modo 2c: Impuestos incluidos - Modo 2 (con ajuste DIAN).
        """
        precio_unitario = Decimal(str(data.get("precio_unitario", 0)))
        descuento_porcentaje = Decimal(str(data.get("descuento_porcentaje", 0)))
        descuento_adicional = Decimal(str(data.get("descuento_valor", 0)))

        precio_total = CalculoImpuestoDescuentoTotalItem._limitar_decimal(
            precio_unitario * cantidad, max_digits=20, decimal_places=6
        )
        data["precio_total"] = precio_total

        base = precio_total

        C = CalculoImpuestoDescuentoTotalItem
        valor_ibua = C._calcular_y_asignar_ibua_en_data(data, producto, cantidad)
        valor_licor = C._calcular_y_asignar_licor_en_data(
            data, producto, documento, cantidad
        )
        valor_cigarrillo = C._calcular_y_asignar_cigarrillo_en_data(
            data, producto, documento, cantidad
        )

        lvr_aux = base - valor_ibua - valor_licor - valor_cigarrillo
        C._validar_lvr_aux_modo2c(lvr_aux)

        porcentaje_iva, porcentaje_inc, porcentaje_icui = (
            C._obtener_porcentajes_impuestos(data, documento, producto)
        )
        descuento, base_impuestos, base_iva, valor_iva, base_ico, valor_ico = (
            C._calcular_bases_impuestos_modo2c(
                data,
                lvr_aux,
                descuento_porcentaje,
                descuento_adicional,
                porcentaje_iva,
                porcentaje_inc,
                porcentaje_icui,
            )
        )

        valor_icui = C._calcular_y_asignar_icui_en_data(
            data, producto, documento, base_iva
        )
        C._calcular_y_asignar_icl_en_data(data, producto, documento, base_impuestos)

        gran_total = C._gran_total_modo2c_desde_componentes(
            base_iva,
            valor_iva,
            valor_ico,
            valor_ibua,
            valor_icui,
            valor_licor,
            valor_cigarrillo,
        )

        valor_iva, valor_ico, valor_icui, gran_total = (
            C._ajustar_centavos_modo2c_si_aplica(
                data,
                gran_total,
                precio_total,
                base_iva,
                valor_iva,
                valor_ico,
                valor_icui,
                valor_ibua,
                valor_licor,
                valor_cigarrillo,
            )
        )

        valor_iva, valor_ico, gran_total = (
            C._ajustar_tolerancia_dian_modo2c_sin_descuento(
                descuento_porcentaje,
                descuento_adicional,
                gran_total,
                base,
                base_iva,
                valor_iva,
                valor_ico,
                valor_ibua,
                valor_icui,
                valor_licor,
                valor_cigarrillo,
            )
        )

        C._asignar_totales_finales_modo2c_en_data(
            data,
            base_impuestos=base_impuestos,
            base_iva=base_iva,
            base_ico=base_ico,
            valor_iva=valor_iva,
            valor_ico=valor_ico,
            descuento=descuento,
            gran_total=gran_total,
        )

        return data

    @staticmethod
    def calcular_para_venta(
        data: Dict[str, Any],
        cantidad: Decimal,
        documento: Documento,
        producto: Producto,
    ) -> Dict[str, Any]:
        """Calcular totales para documentos de venta.

        Router que determina el modo de cálculo y delega al método correspondiente.
        Implementa los 3 modos lógicos:
        - Modo 1: Impuestos NO incluidos en el precio
        - Modo 2a: Impuestos incluidos - Descuento adicional en dinero
        - Modo 2c: Impuestos incluidos (siempre usa la fórmula del Modo 2)
        """
        modo = CalculoImpuestoDescuentoTotalItem._determinar_modo_calculo_venta(data)

        if modo == DocumentoItemConstants.MODO_IMPUESTOS_NO_INCLUIDOS:
            return (
                CalculoImpuestoDescuentoTotalItem._calcular_modo_impuestos_no_incluidos(
                    data, cantidad, documento, producto
                )
            )
        elif modo == DocumentoItemConstants.MODO_IMPUESTOS_INCLUIDOS_DESCUENTO_DINERO:
            CIT = CalculoImpuestoDescuentoTotalItem
            calc_fn = CIT._calcular_modo_impuestos_incluidos_y_descuento_dinero
            return calc_fn(data, cantidad, documento, producto)
        elif modo == DocumentoItemConstants.MODO_IMPUESTOS_INCLUIDOS_MODO_2:
            return CalculoImpuestoDescuentoTotalItem._calcular_modo_impuestos_incluidos(
                data, cantidad, documento, producto
            )
        else:
            # Fallback a modo 1
            return (
                CalculoImpuestoDescuentoTotalItem._calcular_modo_impuestos_no_incluidos(
                    data, cantidad, documento, producto
                )
            )


class DocumentoItemService:
    """
    Servicio para manejar la lógica de negocio de DocumentoItem.
    """

    @staticmethod
    def _build_totales_documento(documento: Documento) -> Dict[str, Any]:
        """Construir dict de totales del documento, asegurando datos actualizados.

        Nota: refresca solo campos de totales para evitar queries grandes.
        """
        documento.refresh_from_db(
            fields=[
                "tot_descuento",
                "tot_valor_iva",
                "tot_valor_inc",
                "tot_valor_ibua",
                "tot_valor_icui",
                "tot_valor_licor",
                "tot_valor_cigarrillo",
                "tot_gran_total",
                "cantidad_de_bolsas",
                "valor_unitario_bolsa",
                "valor_total_bolsas",
                "factura_origen_id",
            ]
        )
        propina_origen_nc = DocumentoItemService.propina_factura_origen_para_nc_total(
            documento
        )
        from ewoa.pos.services.facturas_detalladas_pos_service import (
            FacturasDetalladasPosService,
        )

        total_cobrado = FacturasDetalladasPosService._total_documento_cobrado(documento)
        return {
            "tot_descuento": documento.tot_descuento,
            "tot_valor_iva": documento.tot_valor_iva,
            "tot_valor_inc": documento.tot_valor_inc,
            "tot_valor_ibua": documento.tot_valor_ibua,
            "tot_valor_icui": documento.tot_valor_icui,
            "tot_valor_licor": documento.tot_valor_licor,
            "tot_valor_cigarrillo": documento.tot_valor_cigarrillo,
            "tot_gran_total": documento.tot_gran_total,
            "cantidad_de_bolsas": documento.cantidad_de_bolsas,
            "valor_unitario_bolsa": documento.valor_unitario_bolsa,
            "valor_total_bolsas": documento.valor_total_bolsas,
            "propina_factura_origen_nc": propina_origen_nc,
            "total_documento_cobrado": total_cobrado,
        }

    @staticmethod
    def _serialize_item_with_totales(
        item: DocumentoItem, documento: Documento, message: str
    ) -> Dict[str, Any]:
        """
        Serializar item retornando totales actualizados del documento (sin N+1).
        """
        totales_documento = DocumentoItemService._build_totales_documento(documento)
        response_serializer = DocumentoItemReadSerializer(
            item, context={"totales_documento": totales_documento}
        )
        return {"message": message, "data": response_serializer.data}

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """
        Validar permisos del usuario para la acción especificada.
        """
        if not user.is_authenticated:
            raise DocumentoItemPermissionError()

        permission_map = {
            "create": "inventory.add_documentoitem",
            "read": "inventory.view_documento",
            "update": "inventory.change_documentoitem",
            "delete": "inventory.delete_documentoitem",
        }

        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise DocumentoItemPermissionError(action=action)

    @staticmethod
    def _totales_documento_para_listado_items(documento: Documento) -> Dict[str, Any]:
        return {
            "tot_descuento": documento.tot_descuento,
            "tot_valor_iva": documento.tot_valor_iva,
            "tot_valor_inc": documento.tot_valor_inc,
            "tot_valor_ibua": documento.tot_valor_ibua,
            "tot_valor_icui": documento.tot_valor_icui,
            "tot_valor_licor": documento.tot_valor_licor,
            "tot_valor_cigarrillo": documento.tot_valor_cigarrillo,
            "tot_gran_total": documento.tot_gran_total,
        }

    @staticmethod
    def _queryset_items_documento_con_kds(documento: Documento):
        from ewoa.pos.models.kds import PosKdsItemInfo

        return (
            DocumentoItem.objects.filter(documento=documento)
            .select_related(
                "documento",
                "bodega",
                "producto",
                "centro_costo",
                "tercero",
                "impuesto_iva",
                "impuesto_inc",
                "bodega_destino",
            )
            .annotate(
                _comandado=Exists(
                    PosKdsItemInfo.objects.filter(documento_item_id=OuterRef("pk"))
                )
            )
            .order_by("numero_item")
        )

    @staticmethod
    def get_items_by_documento(
        user: "AbstractUser", documento_id: int
    ) -> Dict[str, Any]:
        try:
            DocumentoItemService.validate_permissions(user, "read")

            try:
                documento = Documento.objects.only(
                    "id",
                    "estado_edicion",
                    "fecha",
                    "tipo_de_documento_id",
                    "tot_descuento",
                    "tot_valor_iva",
                    "tot_valor_inc",
                    "tot_valor_ibua",
                    "tot_valor_icui",
                    "tot_valor_licor",
                    "tot_valor_cigarrillo",
                    "tot_gran_total",
                ).get(id=documento_id)
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            from ewoa.inventory.services.documento_generacion_service import (
                DocumentoGeneracionService,
            )

            DGS = DocumentoGeneracionService
            reconciliar = DGS.reconciliar_relaciones_huerfanas_documento_origen
            reconciliar(documento_id)

            totales_documento = (
                DocumentoItemService._totales_documento_para_listado_items(documento)
            )
            items = DocumentoItemService._queryset_items_documento_con_kds(documento)

            serializer = DocumentoItemReadSerializer(
                items, many=True, context={"totales_documento": totales_documento}
            )

            return {
                "message": "Productos del documento",
                "data": serializer.data,
            }

        except (DocumentoItemPermissionError, DocumentoNotFoundError):
            raise
        except Exception as exc:
            raise DocumentoItemNotFoundError() from exc

    @staticmethod
    def get_item_by_id(user: "AbstractUser", item_id: int) -> Dict[str, Any]:
        try:
            DocumentoItemService.validate_permissions(user, "read")

            try:
                item = DocumentoItem.objects.select_related(
                    "documento",
                    "bodega",
                    "producto",
                    "centro_costo",
                    "tercero",
                    "impuesto_iva",
                    "impuesto_inc",
                    "bodega_destino",
                ).get(id=item_id)
            except DocumentoItem.DoesNotExist:
                raise DocumentoItemNotFoundError()

            serializer = DocumentoItemReadSerializer(item)

            return {
                "message": "Producto del documento",
                "data": serializer.data,
            }

        except (DocumentoItemPermissionError, DocumentoItemNotFoundError):
            raise
        except Exception as exc:
            raise DocumentoItemNotFoundError() from exc

    @staticmethod
    @atomic_tenant
    def crear_item(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """
        Crear un nuevo item de documento.
        """
        try:
            # Validar permisos
            DocumentoItemService.validate_permissions(user, "create")

            from ewoa.inventory.services.documento_services import DocumentoService

            offline_order_key = DocumentoService._parse_offline_order_key(
                serializer.initial_data.get("offline_order_key")
            )

            # Preparar datos
            data = DocumentoItemService._preparar_datos_item(serializer)

            # Validar datos
            documento = DocumentoItemService._validar_datos_item(data)
            DocumentoItemService._validar_descuentos_usuario_y_tipo(
                user, documento, data
            )

            if offline_order_key:
                existente = DocumentoItemService._find_item_by_offline_order_key(
                    documento.id, offline_order_key
                )
                if existente is not None:
                    return DocumentoItemService._serialize_item_with_totales(
                        item=existente,
                        documento=documento,
                        message="Producto creado exitosamente",
                    )
                data["observaciones"] = (
                    DocumentoItemService._append_offline_item_marker(
                        data.get("observaciones"), offline_order_key
                    )
                )

            # Crear item
            item = DocumentoItemService._crear_instancia_item(data, documento)

            DocumentoItemService._log_cantidad_item(
                "create_item.guardado",
                item_id=item.id,
                documento_id=documento.id,
                producto_id=item.producto_id,
                cantidad=item.cantidad,
                es_kit=item.producto.es_kit,
            )

            # Procesar consumo de kits si aplica
            DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

            from ewoa.inventory.services.documento_generacion_service import (
                DocumentoGeneracionService,
            )

            DocumentoGeneracionService.registrar_item_destino_desde_origen_modal(
                documento, item
            )

            # Actualizar totales del documento
            DocumentoItemService._actualizar_totales_documento(documento.id)

            return DocumentoItemService._serialize_item_with_totales(
                item=item, documento=documento, message="Producto creado exitosamente"
            )

        except (
            DocumentoItemPermissionError,
            DocumentoItemRequiredFieldError,
            DocumentoItemCreateError,
            DocumentoGeneracionError,
            DocumentoItemDescuentoRequeridoError,
            DocumentoItemDescuentoRestringidoError,
        ):
            raise
        except Exception as exc:
            raise DocumentoItemCreateError(
                mensaje=DocumentoItemService._limpiar_mensaje_error_crear_item(exc)
            ) from exc

    @staticmethod
    def _limpiar_mensaje_error_crear_item(exc: Exception) -> str:
        error_msg = str(exc)
        if "CONTEXT:" in error_msg:
            error_msg = error_msg.split("CONTEXT:")[0].strip()
        if "|" in error_msg and not error_msg.startswith("SALPRO_"):
            parts = error_msg.split("|")
            if len(parts) > 1 and all(part.strip().isdigit() for part in parts[1:]):
                error_msg = parts[0].strip()
        return error_msg

    @staticmethod
    def _build_offline_item_marker(offline_order_key: str) -> str:
        return (
            f"{DocumentoItemConstants._OFFLINE_ITEM_MARKER_PREFIX}{offline_order_key}]"
        )

    @staticmethod
    def _append_offline_item_marker(observaciones: Any, offline_order_key: str) -> str:
        marker = DocumentoItemService._build_offline_item_marker(offline_order_key)
        obs = (str(observaciones).strip() if observaciones else "") or ""
        if marker in obs:
            return obs
        return f"{marker} {obs}".strip() if obs else marker

    @staticmethod
    def _find_item_by_offline_order_key(
        documento_id: int, offline_order_key: str
    ) -> Optional[DocumentoItem]:
        marker = DocumentoItemService._build_offline_item_marker(offline_order_key)
        return (
            DocumentoItem.objects.filter(
                documento_id=documento_id,
                observaciones__contains=marker,
            )
            .order_by("-id")
            .first()
        )

    @staticmethod
    def _preparar_datos_item(serializer) -> Dict[str, Any]:
        """
        Preparar datos del item para creación.
        """
        data = serializer.initial_data.copy()
        # Clave de idempotencia offline (front); no es campo del modelo.
        data.pop("offline_order_key", None)
        return data

    @staticmethod
    def _validar_datos_item(data: Dict[str, Any]) -> Documento:
        """
        Validar datos del item.
        """
        DocumentoItemService._validar_campos_requeridos(data)
        validar_longitud_observaciones_item_documento(data)

        documento = DocumentoItemService._validar_documento(data.get("documento"))
        DocumentoItemService._validar_no_mezcla_con_gastos(documento)
        DocumentoItemService._validar_reglas_negocio(data, documento)
        DocumentoItemService._validar_existencias_venta(data, documento)
        DocumentoItemService._validar_disponible_separado(data, documento)

        return documento

    @staticmethod
    def _validar_no_mezcla_con_gastos(documento: Documento) -> None:
        """
        RN-05: una FC no mezcla productos y gastos.
        """
        from ewoa.inventory.models.documentos import ModoDetalleDocumentoChoices
        from ewoa.inventory.models.gasto_documento import GastoDocumento

        if documento.modo_detalle == ModoDetalleDocumentoChoices.GASTO:
            raise DocumentoItemCreateError(
                mensaje=(
                    "Este documento está en modo Gastos. "
                    "No se pueden agregar productos (RN-05)."
                )
            )
        if GastoDocumento.objects.filter(documento_id=documento.id).exists():
            raise DocumentoItemCreateError(
                mensaje=(
                    "Este documento ya tiene líneas de gasto. "
                    "No se pueden mezclar productos y gastos (RN-05)."
                )
            )

    @staticmethod
    def _documento_requiere_validar_existencias_venta(documento: Documento) -> bool:
        if not ConfiguracionGeneral.no_permitir_ventas_sin_existencias():
            return False
        tipo_documento = documento.tipo_de_documento
        if (
            tipo_documento.clase_documento
            not in TipoDocumentoConstants.get_clases_venta()
        ):
            return False
        if tipo_documento.naturaleza != TipoDocumentoConstants.NATURALEZA_SALIDA:
            return False
        return bool(tipo_documento.afecta_inventario)

    @staticmethod
    def _existencia_saldo_en_bodega(
        anio: int,
        mes: int,
        bodega_id: int,
        producto_id: int,
    ) -> Decimal:
        saldo = (
            SaldoProducto.objects.filter(
                anio=anio,
                mes=mes,
                bodega_id=bodega_id,
                producto_id=producto_id,
            )
            .only("saldo_total")
            .first()
        )
        if saldo and saldo.saldo_total is not None:
            return saldo.saldo_total
        return Decimal("0")

    @staticmethod
    def _validar_disponible_separado(
        data: Dict[str, Any],
        documento: Documento,
        *,
        excluir_item_id: Optional[int] = None,
    ) -> None:
        from ewoa.inventory.services.separado_inventario_service import (
            SeparadoInventarioService,
        )

        if not SeparadoInventarioService.documento_compromete_inventario(documento):
            return
        producto_id = int(data["producto"])
        bodega_id = int(data["bodega"])
        cantidad = Decimal(str(data["cantidad"]))
        SeparadoInventarioService.validar_disponible_para_linea(
            documento,
            producto_id,
            bodega_id,
            cantidad,
            excluir_item_id=excluir_item_id,
        )

    @staticmethod
    def _validar_existencias_venta(data: Dict[str, Any], documento: Documento) -> None:
        """
        Si ``no_permitir_ventas_sin_existencias`` está activo y el documento es de clase
        venta con naturaleza salida, rechaza adicionar el producto cuando no hay
        existencias suficientes en la bodega.
        """
        if not DocumentoItemService._documento_requiere_validar_existencias_venta(
            documento
        ):
            return

        producto_id = int(data["producto"])
        bodega_id = int(data["bodega"])
        cantidad = Decimal(str(data["cantidad"]))

        producto = (
            Producto.objects.filter(id=producto_id)
            .only("id", "maneja_existencias")
            .first()
        )
        if not producto or not producto.maneja_existencias:
            return

        bodega = (
            Bodega.objects.filter(id=bodega_id).only("id", "maneja_existencias").first()
        )
        if not bodega or not bodega.maneja_existencias:
            return

        excluir_sep_id = data.get("_excluir_compromiso_documento_origen_id")
        from ewoa.inventory.services.separado_inventario_service import (
            SeparadoInventarioService,
        )

        disponible = (
            SeparadoInventarioService.cantidad_disponible_para_venta_con_compromisos(
                anio=documento.fecha.year,
                mes=documento.fecha.month,
                bodega_id=bodega_id,
                producto_id=producto_id,
                excluir_compromiso_documento_id=(
                    int(excluir_sep_id) if excluir_sep_id not in (None, "") else None
                ),
            )
        )

        if disponible < cantidad:
            raise DocumentoItemCreateError(
                mensaje=(
                    "No es posible adicionar el producto porque no tiene existencias"
                ),
                solucion=(
                    "Verifique el saldo del producto en la bodega o desactive "
                    "la configuración 'No permitir ventas sin existencias'."
                ),
            )

    @staticmethod
    def _crear_instancia_item(
        data: Dict[str, Any], documento: Documento
    ) -> DocumentoItem:
        """
        Crear instancia del item en la base de datos.
        """
        # Obtener producto para cálculos
        try:
            producto = Producto.objects.select_related(
                "tarifa_ibua", "tarifa_iva", "tarifa_inc"
            ).get(id=data["producto"])
        except Producto.DoesNotExist:
            raise DocumentoItemCreateError(mensaje="El producto no existe")

        # Calcular campos adicionales
        data["numero_item"] = DocumentoItemService._obtener_siguiente_numero_item(
            documento.id
        )
        data = DocumentoItemService._calcular_totales(data, documento, producto)
        data["documento"] = documento.id  # Usar el ID del documento, no el objeto

        data.pop("_excluir_compromiso_documento_origen_id", None)

        # Validar y crear item
        # Usar partial=True para permitir campos calculados que no vienen en el request
        serializer = DocumentoItemSerializer(data=data, partial=True)
        if not serializer.is_valid():
            raise DocumentoItemCreateError(serializer.errors)

        # Guardar el item con todos los datos calculados
        item = serializer.save()

        # Asegurar que todos los campos calculados se guarden explícitamente
        # (el serializer puede no guardar campos que no vienen en el request)
        campos_calculados = [
            "costo_unitario",
            "costo_total",
            "impuesto_iva_porcentaje",
            "impuesto_inc_porcentaje",
            "descuento_valor",
            "tot_valor_iva",
            "tot_base_inc",
            "tot_valor_inc",
            "tot_descuento",
            "tot_gran_total",
            "ibua_valor",
            "icui_valor",
            "licor_tarifa",
            "licor_valor",
            "cigarrillo_tarifa",
            "cigarrillo_valor",
        ]

        update_fields = []
        for campo in campos_calculados:
            if campo in data:
                setattr(item, campo, data[campo])
                update_fields.append(campo)

        # FK IVA/INC: el cálculo puede haber heredado tarifa del producto.
        if "impuesto_iva" in data and data["impuesto_iva"] is not None:
            iva_id = DocumentoItemService._normalizar_id_impuesto(data["impuesto_iva"])
            if iva_id:
                item.impuesto_iva_id = iva_id
                update_fields.append("impuesto_iva_id")
        if "impuesto_inc" in data and data["impuesto_inc"] is not None:
            inc_id = DocumentoItemService._normalizar_id_impuesto(data["impuesto_inc"])
            if inc_id:
                item.impuesto_inc_id = inc_id
                update_fields.append("impuesto_inc_id")

        if update_fields:
            # Evitar duplicados (p. ej. impuesto_iva_id repetido).
            update_fields = list(dict.fromkeys(update_fields))
            item.save(update_fields=update_fields)
            item.refresh_from_db()

        return item

    @staticmethod
    def _serializar_respuesta_item(item: DocumentoItem, message: str) -> Dict[str, Any]:
        """
        Serializar respuesta del item.
        """
        response_serializer = DocumentoItemReadSerializer(item)
        return {
            "message": message,
            "data": response_serializer.data,
        }

    @staticmethod
    def _validar_campos_requeridos(data: Dict[str, Any]) -> None:
        """
        Validar campos requeridos básicos.
        """
        required_fields = ["documento", "bodega", "producto", "cantidad"]

        for field in required_fields:
            if field not in data or data[field] is None or data[field] == "":
                raise DocumentoItemRequiredFieldError(campo=field)

    @staticmethod
    def _validar_documento(documento_id: int) -> Documento:
        """
        Validar que el documento existe y está en estado editable.
        """
        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except Documento.DoesNotExist:
            raise DocumentoItemCreateError(mensaje="El documento no existe")

        # Validar que el documento esté en estado editable
        if documento.estado_edicion != DocumentoItemConstants.ESTADO_EDICION_EN_EDICION:
            raise DocumentoItemCreateError(
                mensaje=DocumentoItemConstants.MSG_DOCUMENTO_NO_EDITABLE
            )

        if documento.anulado:
            raise DocumentoItemCreateError(mensaje="El documento está anulado")

        # Validar que el tipo de documento esté activo
        if not documento.tipo_de_documento.activo:
            raise DocumentoItemCreateError(
                mensaje="El tipo de documento no está activo"
            )

        # Validar que el período esté abierto usando utilidad optimizada
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise DocumentoItemCreateError(
                mensaje=(
                    "El período está cerrado o no existe para la fecha del " "documento"
                ),
            )

        return documento

    @staticmethod
    def _validar_entidad_activa_en_mapa(
        entidad_id: int,
        entidades: dict,
        mensaje_no_existe: str,
        mensaje_inactivo: str,
    ) -> None:
        if entidad_id not in entidades:
            raise DocumentoItemCreateError(mensaje=mensaje_no_existe)
        if not entidades[entidad_id].activo:
            raise DocumentoItemCreateError(mensaje=mensaje_inactivo)

    @staticmethod
    def _obtener_mapas_entidades_item(
        data: Dict[str, Any],
    ) -> tuple[int, int, Optional[int], Optional[int], dict, dict, dict, dict]:
        bodega_id = int(data["bodega"])
        producto_id = int(data["producto"])
        centro_costo_id = (
            int(data["centro_costo"]) if data.get("centro_costo") else None
        )
        tercero_id = int(data["tercero"]) if data.get("tercero") else None

        bodegas = {
            b.id: b for b in Bodega.objects.filter(id=bodega_id).only("id", "activo")
        }
        productos = {
            p.id: p
            for p in Producto.objects.filter(id=producto_id).only(
                "id", "activo", "usar_en_facturacion"
            )
        }
        centros_costo = {}
        if centro_costo_id:
            centros_costo = {
                c.id: c
                for c in CentroDeCosto.objects.filter(id=centro_costo_id).only(
                    "id", "activo"
                )
            }
        terceros = {}
        if tercero_id:
            terceros = {
                t.id: t
                for t in Tercero.objects.filter(id=tercero_id).only("id", "activo")
            }
        return (
            bodega_id,
            producto_id,
            centro_costo_id,
            tercero_id,
            bodegas,
            productos,
            centros_costo,
            terceros,
        )

    @staticmethod
    def _validar_objetos_relacionados_optimizado(
        data: Dict[str, Any], documento: Documento
    ) -> None:
        """
        Validar objetos relacionados con una consulta optimizada.
        """
        (
            bodega_id,
            producto_id,
            centro_costo_id,
            tercero_id,
            bodegas,
            productos,
            centros_costo,
            terceros,
        ) = DocumentoItemService._obtener_mapas_entidades_item(data)

        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise DocumentoItemCreateError(
                mensaje=(
                    "El período está cerrado o no existe para la fecha del " "documento"
                ),
            )

        validar = DocumentoItemService._validar_entidad_activa_en_mapa
        validar(bodega_id, bodegas, "La bodega no existe", "La bodega no está activa")
        validar(
            producto_id,
            productos,
            "El producto no existe",
            "El producto no está activo",
        )

        cantidad = Decimal(str(data["cantidad"]))
        if cantidad <= 0:
            raise DocumentoItemCreateError(mensaje="La cantidad debe ser mayor a cero")

        if centro_costo_id:
            validar(
                centro_costo_id,
                centros_costo,
                "El centro de costo no existe",
                "El centro de costo no está activo",
            )
        if tercero_id:
            validar(
                tercero_id,
                terceros,
                "El tercero no existe",
                "El tercero no está activo",
            )

    @staticmethod
    def _validar_reglas_negocio(data: Dict[str, Any], documento: Documento) -> None:
        """Validar reglas de negocio según clase/naturaleza del tipo de documento.

        No usar el texto de ``codigo`` (p. ej. FEP / FVPO): fallaba en POS porque el
        código no contiene la palabra "venta" aunque la clase sea Factura Venta.
        """
        DocumentoItemService._validar_objetos_relacionados_optimizado(data, documento)

        tipo = documento.tipo_de_documento
        clase = tipo.clase_documento
        naturaleza = tipo.naturaleza

        if clase in TipoDocumentoConstants.get_clases_compra():
            DocumentoItemService._validar_reglas_compra(data)
        elif clase in TipoDocumentoConstants.get_clases_venta():
            DocumentoItemService._validar_reglas_venta(data, documento)
        elif naturaleza == TipoDocumentoConstants.NATURALEZA_TRASLADO:
            DocumentoItemService._validar_reglas_traslado(data)

    @staticmethod
    def _validar_tarifas_iva_inc_item(data: Dict[str, Any]) -> None:
        impuesto_iva_id = data.get("impuesto_iva")
        impuesto_inc_id = data.get("impuesto_inc")
        if not impuesto_iva_id and not impuesto_inc_id:
            return
        iva_ids = [impuesto_iva_id] if impuesto_iva_id else []
        inc_ids = [impuesto_inc_id] if impuesto_inc_id else []
        iva_existentes = set(
            DianTarifaIva.objects.filter(id__in=iva_ids)
            .only("id")
            .values_list("id", flat=True)
        )
        inc_existentes = set(
            DianTarifaInc.objects.filter(id__in=inc_ids)
            .only("id")
            .values_list("id", flat=True)
        )
        if impuesto_iva_id and impuesto_iva_id not in iva_existentes:
            raise DocumentoItemCreateError(mensaje="El impuesto IVA no existe")
        if impuesto_inc_id and impuesto_inc_id not in inc_existentes:
            raise DocumentoItemCreateError(mensaje="El impuesto INC no existe")

    @staticmethod
    def _validar_descuentos_item(data: Dict[str, Any]) -> None:
        if data.get("descuento_porcentaje"):
            descuento_porcentaje = Decimal(str(data["descuento_porcentaje"]))
            if descuento_porcentaje < 0:
                raise DocumentoItemCreateError(
                    mensaje="El descuento porcentaje debe ser mayor o igual a cero"
                )
        if data.get("descuento_valor"):
            descuento_valor = Decimal(str(data["descuento_valor"]))
            if descuento_valor < 0:
                raise DocumentoItemCreateError(
                    mensaje="El descuento valor debe ser mayor o igual a cero"
                )

    @staticmethod
    def _item_tiene_descuento_aplicado(data: Dict[str, Any]) -> bool:
        pct = Decimal(str(data.get("descuento_porcentaje") or 0))
        val = Decimal(str(data.get("descuento_valor") or 0))
        return pct > 0 or val > 0

    @staticmethod
    def _validar_descuentos_tipo_documento(tipo, data: Dict[str, Any]) -> None:
        pct = Decimal(str(data.get("descuento_porcentaje") or 0))
        val = Decimal(str(data.get("descuento_valor") or 0))
        req_pct = tipo.det_req_descuento_porcentaje
        req_val = tipo.det_req_descuento_dinero

        if pct > 0 and req_pct == CabReqTipoDocumentoChoices.NO:
            raise DocumentoItemDescuentoRestringidoError()
        # Tras calcular totales, descuento_valor incluye el monto del %; solo
        # bloquear descuento adicional en dinero si no hay % en la línea.
        if val > 0 and req_val == CabReqTipoDocumentoChoices.NO and pct <= 0:
            raise DocumentoItemDescuentoRestringidoError()

        if req_pct == CabReqTipoDocumentoChoices.SI_REQUERIDO and pct <= 0:
            raise DocumentoItemDescuentoRequeridoError(campo="descuento_porcentaje")
        if req_val == CabReqTipoDocumentoChoices.SI_REQUERIDO and val <= 0:
            raise DocumentoItemDescuentoRequeridoError(campo="descuento_valor")

    @staticmethod
    def _validar_descuentos_usuario_y_tipo(
        user: "AbstractUser",
        documento: Documento,
        data: Dict[str, Any],
    ) -> None:
        if usuario_prohibe_descuentos_movimientos(user):
            if DocumentoItemService._item_tiene_descuento_aplicado(data):
                raise DocumentoItemDescuentoRestringidoError()
        tipo = documento.tipo_de_documento
        DocumentoItemService._validar_descuentos_tipo_documento(tipo, data)

    @staticmethod
    def _validar_reglas_comunes(data: Dict[str, Any]) -> None:
        """
        Validar reglas comunes para compras y ventas.
        """
        DocumentoItemService._validar_tarifas_iva_inc_item(data)
        DocumentoItemService._validar_descuentos_item(data)

    @staticmethod
    def _validar_reglas_compra(data: Dict[str, Any]) -> None:
        """
        Validar reglas para compras.
        """
        if data.get("costo_unitario") is None:
            raise DocumentoItemRequiredFieldError(campo="costo_unitario")

        costo_unitario = Decimal(str(data["costo_unitario"]))
        if costo_unitario <= 0:
            raise DocumentoItemCreateError(
                mensaje="El costo unitario debe ser mayor a cero"
            )

        # Validar reglas comunes
        DocumentoItemService._validar_reglas_comunes(data)

    @staticmethod
    def _validar_precio_unitario_venta_item(data: Dict[str, Any]) -> None:
        if data.get("precio_unitario") is None:
            raise DocumentoItemRequiredFieldError(campo="precio_unitario")
        precio_unitario = Decimal(str(data["precio_unitario"]))
        if precio_unitario <= 0:
            raise DocumentoItemCreateError(
                mensaje="El precio unitario debe ser mayor a cero"
            )

    @staticmethod
    def _validar_producto_facturacion_venta_item(
        data: Dict[str, Any], documento: Documento
    ) -> None:
        producto_id = int(data["producto"])
        producto = (
            Producto.objects.filter(id=producto_id)
            .select_related("grupo")
            .only(
                "id",
                "usar_en_facturacion",
                "grupo_id",
                "grupo__id",
                "grupo__usar_en_facturacion",
            )
            .first()
        )
        if not producto:
            return
        validar_producto_usar_en_facturacion_en_documento(
            producto,
            documento.tipo_de_documento.clase_documento,
        )

    @staticmethod
    def _validar_reglas_venta(data: Dict[str, Any], documento: Documento) -> None:
        """
        Validar reglas para ventas.
        """
        DocumentoItemService._validar_precio_unitario_venta_item(data)
        DocumentoItemService._validar_producto_facturacion_venta_item(data, documento)
        DocumentoItemService._validar_reglas_comunes(data)

    @staticmethod
    def _validar_reglas_traslado(data: Dict[str, Any]) -> None:
        """
        Validar reglas para traslados.
        """
        if not data.get("bodega_destino"):
            raise DocumentoItemRequiredFieldError(campo="bodega_destino")

        # Validar bodega destino (optimizado)
        bodega_destino_id = int(data["bodega_destino"])
        bodegas_destino = {
            b.id: b
            for b in Bodega.objects.filter(id=bodega_destino_id).only("id", "activo")
        }

        if bodega_destino_id not in bodegas_destino:
            raise DocumentoItemCreateError(mensaje="La bodega destino no existe")

        bodega_destino = bodegas_destino[bodega_destino_id]
        if not bodega_destino.activo:
            raise DocumentoItemCreateError(mensaje="La bodega destino no está activa")

        # Validar que bodega destino sea diferente a bodega origen
        if data["bodega_destino"] == data["bodega"]:
            raise DocumentoItemCreateError(
                mensaje="La bodega destino debe ser diferente a la bodega origen"
            )

    @staticmethod
    def _obtener_siguiente_numero_item(documento_id: int) -> int:
        """Siguiente ``numero_item`` consecutivo, serializado por documento.

        ``select_for_update`` solo sobre ``DocumentoItem`` no bloquea nada si aún no hay
        filas (dos requests concurrentes ambos toman 1). Se bloquea la cabecera del
        documento dentro de la misma transacción ``@atomic_tenant``.
        """
        Documento.objects.select_for_update().filter(pk=documento_id).get()
        last_item = (
            DocumentoItem.objects.filter(documento_id=documento_id)
            .order_by("-numero_item")
            .first()
        )
        return (last_item.numero_item + 1) if last_item else 1

    @staticmethod
    def _tiene_costo_o_precio_en_data(data: Dict[str, Any]) -> tuple[bool, bool]:
        tiene_costo = (
            data.get("costo_unitario") is not None
            and Decimal(str(data.get("costo_unitario", 0))) > 0
        )
        tiene_precio = (
            data.get("precio_unitario") is not None
            and Decimal(str(data.get("precio_unitario", 0))) > 0
        )
        return tiene_costo, tiene_precio

    @staticmethod
    def _resolver_es_compra_es_venta_item(
        documento: Documento,
        data: Dict[str, Any],
        tiene_costo: bool,
        tiene_precio: bool,
    ) -> tuple[bool, bool, Any]:
        clase_doc = getattr(documento.tipo_de_documento, "clase_documento", None)
        clases_compra = set(TipoDocumentoConstants.get_clases_compra())
        clases_venta = set(TipoDocumentoConstants.get_clases_venta())
        clases_compra.add(TipoDocumentoConstants.CLASE_ORDEN_COMPRA)

        if clase_doc in clases_compra:
            return True, False, clase_doc
        if clase_doc in clases_venta:
            return False, True, clase_doc
        if (
            clase_doc == TipoDocumentoConstants.CLASE_MOVIMIENTO
            and getattr(documento.tipo_de_documento, "naturaleza", None)
            == TipoDocumentoConstants.NATURALEZA_ENTRADA
        ):
            return True, False, clase_doc

        tipo_doc_codigo = (documento.tipo_de_documento.codigo or "").lower()
        es_compra = "compra" in tipo_doc_codigo or (tiene_costo and not tiene_precio)
        es_venta = (
            "venta" in tipo_doc_codigo
            or any(palabra in tipo_doc_codigo for palabra in ["factura", "nc", "nd"])
            or (tiene_precio and not tiene_costo)
        )
        return es_compra, es_venta, clase_doc

    @staticmethod
    def _inicializar_defaults_totales_item(data: Dict[str, Any]) -> None:
        data.setdefault("descuento_valor", Decimal("0"))
        data.setdefault("tot_valor_iva", Decimal("0"))
        data.setdefault("tot_base_inc", Decimal("0"))
        data.setdefault("tot_valor_inc", Decimal("0"))
        data.setdefault("ibua_valor", Decimal("0"))
        data.setdefault("icui_valor", Decimal("0"))
        data.setdefault("licor_tarifa", Decimal("0"))
        data.setdefault("licor_valor", Decimal("0"))
        data.setdefault("cigarrillo_tarifa", Decimal("0"))
        data.setdefault("cigarrillo_valor", Decimal("0"))
        data.setdefault("impuesto_icl_valor", Decimal("0"))
        data.setdefault("impuesto_icl_total", Decimal("0"))

    @staticmethod
    def _asignar_costo_automatico_venta_si_falta(
        data: Dict[str, Any],
        cantidad: Decimal,
        documento: Documento,
        tiene_costo: bool,
    ) -> None:
        if tiene_costo:
            return
        costo_auto = DocumentoItemService._obtener_costo_producto_para_venta(
            producto_id=int(data["producto"]),
            bodega_id=int(data["bodega"]),
            fecha=documento.fecha,
        )
        if costo_auto <= 0:
            return
        data["costo_unitario"] = DocumentoItemService._limitar_decimal(
            costo_auto, max_digits=18, decimal_places=6
        )
        data["costo_total"] = DocumentoItemService._limitar_decimal(
            costo_auto * cantidad, max_digits=20, decimal_places=6
        )
        logger.info(
            f"Costo asignado automáticamente para venta: "
            f"producto_id={data['producto']}, bodega_id={data['bodega']}, "
            f"costo_unitario={costo_auto}, costo_total={data['costo_total']}"
        )

    @staticmethod
    def _asignar_costo_movimiento_salida_si_aplica(
        data: Dict[str, Any],
        cantidad: Decimal,
        documento: Documento,
        producto: Producto,
        clase_doc: Any,
        tiene_costo: bool,
    ) -> None:
        if (
            clase_doc != TipoDocumentoConstants.CLASE_MOVIMIENTO
            or not documento.tipo_de_documento.es_salida()
            or tiene_costo
        ):
            return
        if data.get("origen_movimiento") == OrigenChoices.EXPLOSION_KIT:
            costo_auto = Decimal(str(producto.costo_ultimo or 0))
        else:
            costo_auto = DocumentoItemService._obtener_costo_producto_para_venta(
                producto_id=int(data["producto"]),
                bodega_id=int(data["bodega"]),
                fecha=documento.fecha,
            )
        if costo_auto <= 0:
            return
        data["costo_unitario"] = DocumentoItemService._limitar_decimal(
            costo_auto, max_digits=18, decimal_places=6
        )
        data["costo_total"] = DocumentoItemService._limitar_decimal(
            costo_auto * cantidad, max_digits=20, decimal_places=6
        )

    @staticmethod
    def _calcular_totales(
        data: Dict[str, Any], documento: Documento, producto: Producto
    ) -> Dict[str, Any]:
        """Calcular impuestos, descuentos y totales del item según el documento
        funcional.

        Implementa los cálculos según:
        - EWO: FUN APP DctoIN-Item-105-Calculo Impuestos/Totales

        Args:
            data: Diccionario con los datos del item
            documento: Instancia del documento
            producto: Instancia del producto

        Returns:
            Dict con todos los campos calculados
        """
        cantidad = Decimal(str(data["cantidad"]))
        logger.info(
            "%s _calcular_totales | documento_id=%s producto_id=%s cantidad=%s "
            "tipo_doc=%s",
            _LOG_PREFIX,
            documento.id,
            producto.id,
            cantidad,
            documento.tipo_de_documento.codigo,
        )

        tiene_costo, tiene_precio = DocumentoItemService._tiene_costo_o_precio_en_data(
            data
        )
        es_compra, es_venta, clase_doc = (
            DocumentoItemService._resolver_es_compra_es_venta_item(
                documento, data, tiene_costo, tiene_precio
            )
        )
        DocumentoItemService._inicializar_defaults_totales_item(data)

        if es_compra:
            return DocumentoItemService._calcular_totales_compra(
                data, cantidad, producto
            )
        elif es_venta:
            DocumentoItemService._asignar_costo_automatico_venta_si_falta(
                data, cantidad, documento, tiene_costo
            )
            return DocumentoItemService._calcular_totales_venta(
                data, cantidad, documento, producto
            )
        DocumentoItemService._asignar_costo_movimiento_salida_si_aplica(
            data, cantidad, documento, producto, clase_doc, tiene_costo
        )
        return DocumentoItemService._calcular_totales_traslado(data, cantidad)

    @staticmethod
    def _calcular_descuento_compra_item(
        costo_total: Decimal,
        descuento_porcentaje: Decimal,
        descuento_adicional: Decimal,
    ) -> Decimal:
        if descuento_porcentaje > 0:
            descuento_porcentaje_valor = DocumentoItemService._redondear_totales(
                costo_total * (descuento_porcentaje / Decimal("100"))
            )
            return DocumentoItemService._redondear_totales(
                descuento_adicional + descuento_porcentaje_valor
            )
        return descuento_adicional

    @staticmethod
    def _resolver_porcentaje_iva_compra_en_data(
        data: Dict[str, Any], producto: Producto
    ) -> Decimal:
        porcentaje_iva = Decimal("0")
        impuesto_iva_id = DocumentoItemService._normalizar_id_impuesto(
            data.get("impuesto_iva")
        )
        if not impuesto_iva_id:
            tarifa_iva_pk = getattr(producto, "tarifa_iva_id", None)
            if tarifa_iva_pk:
                impuesto_iva_id = int(tarifa_iva_pk)
                data["impuesto_iva"] = impuesto_iva_id
        if not impuesto_iva_id:
            return porcentaje_iva
        try:
            impuesto_iva = DianTarifaIva.objects.get(id=impuesto_iva_id)
            porcentaje_iva = impuesto_iva.porcentaje
            data["impuesto_iva_porcentaje"] = porcentaje_iva
            data["impuesto_iva"] = impuesto_iva_id
        except DianTarifaIva.DoesNotExist:
            pass
        return porcentaje_iva

    @staticmethod
    def _normalizar_inc_compra_en_data(data: Dict[str, Any]) -> None:
        impuesto_inc_id = DocumentoItemService._normalizar_id_impuesto(
            data.get("impuesto_inc")
        )
        if not impuesto_inc_id:
            return
        try:
            impuesto_inc = DianTarifaInc.objects.get(id=impuesto_inc_id)
            data["impuesto_inc_porcentaje"] = impuesto_inc.porcentaje
            data["impuesto_inc"] = impuesto_inc_id
        except DianTarifaInc.DoesNotExist:
            pass

    @staticmethod
    def _calcular_totales_compra(
        data: Dict[str, Any], cantidad: Decimal, producto: Producto
    ) -> Dict[str, Any]:
        """
        Calcular totales para documentos de compra.

        Según documento funcional:
        - No se calcula Impuesto al Consumo (INC)
        - CostoInventarioTotal = (costo * cantidad) - %dscto - dscto adicional
        - BaseIVA = CostoInventarioTotal
        - ValorIva = RedondearTotales((BaseIVA * PorcentajeIVA) / 100)
        - Total = CostoInventarioTotal
        - GranTotal = BaseIVA + ValorIva
        """
        costo_unitario = Decimal(str(data.get("costo_unitario", 0)))
        descuento_porcentaje = Decimal(str(data.get("descuento_porcentaje", 0)))
        descuento_adicional = Decimal(str(data.get("descuento_valor", 0)))

        # Calcular costos
        costo_total = DocumentoItemService._limitar_decimal(
            costo_unitario * cantidad, max_digits=20, decimal_places=6
        )
        data["costo_total"] = costo_total
        data["traslado_costo_unitario"] = DocumentoItemService._limitar_decimal(
            costo_unitario, max_digits=18, decimal_places=6
        )
        data["traslado_costo_total"] = costo_total

        descuento_calculado = DocumentoItemService._calcular_descuento_compra_item(
            costo_total, descuento_porcentaje, descuento_adicional
        )

        data["descuento_valor"] = DocumentoItemService._limitar_decimal(
            descuento_calculado, max_digits=12, decimal_places=2
        )

        costo_inventario_total = DocumentoItemService._redondear_totales(
            costo_total - descuento_calculado
        )

        base_iva = costo_inventario_total

        porcentaje_iva = DocumentoItemService._resolver_porcentaje_iva_compra_en_data(
            data, producto
        )

        # ValorIva = (BaseIVA * PorcentajeIVA) / 100
        valor_iva = Decimal("0")
        if porcentaje_iva > 0:
            valor_iva = DocumentoItemService._redondear_totales(
                (base_iva * porcentaje_iva) / Decimal("100")
            )

        data["tot_valor_iva"] = DocumentoItemService._limitar_decimal(
            valor_iva, max_digits=20, decimal_places=6
        )
        data["tot_base"] = DocumentoItemService._limitar_decimal(
            base_iva, max_digits=20, decimal_places=6
        )
        data["tot_valor_total"] = DocumentoItemService._limitar_decimal(
            costo_inventario_total, max_digits=20, decimal_places=6
        )
        data["tot_descuento"] = DocumentoItemService._limitar_decimal(
            descuento_calculado, max_digits=20, decimal_places=6
        )

        # GranTotal = BaseIVA + ValorIva
        data["tot_gran_total"] = DocumentoItemService._limitar_decimal(
            base_iva + valor_iva, max_digits=20, decimal_places=6
        )

        DocumentoItemService._normalizar_inc_compra_en_data(data)

        data["tot_base_inc"] = Decimal("0")
        data["tot_valor_inc"] = Decimal("0")

        return data

    @staticmethod
    def _calcular_totales_venta(
        data: Dict[str, Any],
        cantidad: Decimal,
        documento: Documento,
        producto: Producto,
    ) -> Dict[str, Any]:
        """Calcular totales para documentos de venta.

        Delega a CalculoImpuestoDescuentoTotalItem que encapsula toda la lógica de
        cálculo.
        """
        return CalculoImpuestoDescuentoTotalItem.calcular_para_venta(
            data=data, cantidad=cantidad, documento=documento, producto=producto
        )

    @staticmethod
    def _obtener_porcentajes_impuestos(
        data: Dict[str, Any], documento: Documento, producto: Producto
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Obtener porcentajes de impuestos (IVA, INC, ICUI) y normalizar IDs.

        Returns:
            Tupla (porcentaje_iva, porcentaje_inc, porcentaje_icui)
        """
        porcentaje_iva = Decimal("0")
        porcentaje_inc = Decimal("0")
        porcentaje_icui = Decimal("0")

        # Obtener IVA
        impuesto_iva_id = DocumentoItemService._normalizar_id_impuesto(
            data.get("impuesto_iva")
        )
        if impuesto_iva_id:
            try:
                impuesto_iva = DianTarifaIva.objects.get(id=impuesto_iva_id)
                porcentaje_iva = impuesto_iva.porcentaje
                data["impuesto_iva_porcentaje"] = porcentaje_iva
                data["impuesto_iva"] = impuesto_iva_id
            except DianTarifaIva.DoesNotExist:
                pass

        # Obtener INC
        impuesto_inc_id = DocumentoItemService._normalizar_id_impuesto(
            data.get("impuesto_inc")
        )
        if impuesto_inc_id:
            try:
                impuesto_inc = DianTarifaInc.objects.get(id=impuesto_inc_id)
                porcentaje_inc = impuesto_inc.porcentaje
                data["impuesto_inc_porcentaje"] = porcentaje_inc
                data["impuesto_inc"] = impuesto_inc_id
            except DianTarifaInc.DoesNotExist:
                pass

        # Obtener ICUI
        if producto.icui_aplica:
            try:
                anio_documento = documento.fecha.year
                tarifa_icui = DianIcuiTarifa.objects.filter(anio=anio_documento).first()
                if tarifa_icui:
                    porcentaje_icui = tarifa_icui.tarifa
                    data["icui_tarifa"] = DocumentoItemService._limitar_decimal(
                        porcentaje_icui, max_digits=8, decimal_places=2
                    )
            except (AttributeError, TypeError):
                pass

        return porcentaje_iva, porcentaje_inc, porcentaje_icui

    @staticmethod
    def _calcular_ibua(
        producto: Producto, cantidad: Decimal
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Calcular IBUA si el producto tiene tarifa IBUA.

        Returns:
            Tupla (valor_ibua, ibua_contenido, ibua_tarifa)
        """
        valor_ibua = Decimal("0")
        ibua_contenido = Decimal("0")
        ibua_tarifa = Decimal("0")

        if producto.tarifa_ibua and producto.contenido_mililitros:
            try:
                tarifa_ibua = producto.tarifa_ibua
                ibua_tarifa = tarifa_ibua.tarifa
                ibua_contenido = producto.contenido_mililitros

                # ValorIBUA = ((contenido_mililitros / 100) * IBUA-Tarifa) * cantidad
                valor_ibua = DocumentoItemService._redondear_totales(
                    ((ibua_contenido / Decimal("100")) * ibua_tarifa) * cantidad
                )
            except (AttributeError, TypeError):
                pass

        return valor_ibua, ibua_contenido, ibua_tarifa

    @staticmethod
    def _calcular_icl(
        producto: Producto,
        documento: Documento,
        total: Decimal,
        base_iva: Decimal,
    ) -> tuple[Decimal, Decimal]:
        """Calcular ICL (Impuesto al Consumo de Licores) si aplica.

        ICL se calcula sobre productos que son licores.
        La tarifa puede venir desde configuración o desde el producto.

        Según la normativa colombiana, ICL se calcula sobre el valor del producto.

        Args:
            producto: Producto
            documento: Documento
            total: Total del item (para cálculo sobre total)
            base_iva: Base IVA (para cálculo sobre base)

        Returns:
            Tupla (valor_icl, tarifa_icl)
        """
        valor_icl = Decimal("0")
        tarifa_icl = Decimal("0")

        # Verificar si el producto aplica ICL
        # Por ahora, verificamos si tiene alguna propiedad que indique que es licor
        # TODO: Agregar campo icl_aplica en Producto similar a icui_aplica
        # Por ahora, intentar obtener desde configuración

        try:
            # Obtener tarifa ICL desde configuración general
            config_tarifa = ConfiguracionGeneral.objects.filter(
                configuracion="tarifa_icl_porcentaje"
            ).first()

            if config_tarifa and config_tarifa.valor_numero:
                tarifa_icl = Decimal(str(config_tarifa.valor_numero))

                # Verificar si el producto aplica ICL
                # Por ahora, si tiene tarifa configurada, calcular sobre el total
                # Similar a ICUI pero sobre total en lugar de base_iva
                if tarifa_icl > 0:
                    # ICL se calcula sobre el total del item
                    valor_icl = DocumentoItemService._redondear_totales(
                        total * (tarifa_icl / Decimal("100"))
                    )
        except Exception:
            # Si no hay configuración o falla, dejar en 0
            pass

        return valor_icl, tarifa_icl

    @staticmethod
    def _calcular_totales_traslado(
        data: Dict[str, Any], cantidad: Decimal
    ) -> Dict[str, Any]:
        """
        Calcular totales básicos para traslados (solo costos)
        """
        if data.get("costo_unitario"):
            costo_unitario = Decimal(str(data["costo_unitario"]))
            data["costo_total"] = DocumentoItemService._limitar_decimal(
                costo_unitario * cantidad, max_digits=20, decimal_places=6
            )
            data["traslado_costo_unitario"] = DocumentoItemService._limitar_decimal(
                costo_unitario, max_digits=18, decimal_places=6
            )
            data["traslado_costo_total"] = data["costo_total"]

        base = Decimal(str(data.get("costo_total", 0)))
        data["tot_valor_total"] = DocumentoItemService._limitar_decimal(
            base, max_digits=20, decimal_places=6
        )
        data["tot_base"] = DocumentoItemService._limitar_decimal(
            base, max_digits=20, decimal_places=6
        )
        data["tot_gran_total"] = data["tot_base"]

        return data

    @staticmethod
    def _costo_desde_saldo_actual(
        saldo: SaldoProducto,
        producto_id: int,
        bodega_id: int,
        anio: int,
        mes: int,
    ) -> Optional[Decimal]:
        if (
            saldo.saldo_total
            and saldo.saldo_total > 0
            and saldo.costo_total
            and saldo.costo_total > 0
        ):
            costo_promedio = (saldo.costo_total / saldo.saldo_total).quantize(
                Decimal("0.000001")
            )
            if costo_promedio > 0:
                logger.debug(
                    "Costo promedio del saldo: %s (producto=%s, bodega=%s, %s/%s)",
                    costo_promedio,
                    producto_id,
                    bodega_id,
                    anio,
                    mes,
                )
                return costo_promedio
        if saldo.ultimo_costo and saldo.ultimo_costo > 0:
            logger.debug(
                "Último costo del saldo: %s (producto=%s, bodega=%s, %s/%s)",
                saldo.ultimo_costo,
                producto_id,
                bodega_id,
                anio,
                mes,
            )
            return saldo.ultimo_costo
        return None

    @staticmethod
    def _costo_desde_saldo_anterior(
        producto_id: int, bodega_id: int
    ) -> Optional[Decimal]:
        saldo_anterior = (
            SaldoProducto.objects.filter(
                bodega_id=bodega_id,
                producto_id=producto_id,
                saldo_total__gt=0,
                costo_total__gt=0,
            )
            .order_by("-anio", "-mes")
            .only("saldo_total", "costo_total", "ultimo_costo")
            .first()
        )
        if not saldo_anterior:
            return None
        costo_promedio = (
            saldo_anterior.costo_total / saldo_anterior.saldo_total
        ).quantize(Decimal("0.000001"))
        if costo_promedio <= 0:
            return None
        logger.debug(
            "Costo promedio de período anterior: %s (producto=%s, bodega=%s)",
            costo_promedio,
            producto_id,
            bodega_id,
        )
        return costo_promedio

    @staticmethod
    def _costo_ultimo_en_producto(producto_id: int) -> Optional[Decimal]:
        try:
            producto = Producto.objects.only("costo_ultimo").get(id=producto_id)
        except Producto.DoesNotExist:
            return None
        if producto.costo_ultimo and producto.costo_ultimo > 0:
            logger.debug(
                "Costo último del producto: %s (producto=%s)",
                producto.costo_ultimo,
                producto_id,
            )
            return producto.costo_ultimo
        return None

    @staticmethod
    def _obtener_costo_producto_para_venta(
        producto_id: int,
        bodega_id: int,
        fecha,
    ) -> Decimal:
        """Obtiene el costo unitario de un producto para asignarlo en una venta.

        Cascada de búsqueda (misma lógica que el trigger de saldos):
        1. Costo promedio del saldo actual (costo_total / saldo_total) del período.
        2. Último costo registrado en el saldo (ine_saldo_producto.ultimo_costo).
        3. Costo último del producto (inp_producto.costo_ultimo).
        4. 0 si no hay ningún costo registrado (producto nuevo sin historial).

        Args:
            producto_id: ID del producto.
            bodega_id: ID de la bodega.
            fecha: Fecha del documento (para determinar año/mes).

        Returns:
            Decimal con el costo unitario a asignar.
        """
        anio = fecha.year
        mes = fecha.month
        try:
            saldo = (
                SaldoProducto.objects.filter(
                    anio=anio,
                    mes=mes,
                    bodega_id=bodega_id,
                    producto_id=producto_id,
                )
                .only("saldo_total", "costo_total", "ultimo_costo")
                .first()
            )
            if saldo:
                costo = DocumentoItemService._costo_desde_saldo_actual(
                    saldo, producto_id, bodega_id, anio, mes
                )
                if costo is not None:
                    return costo
            costo = DocumentoItemService._costo_desde_saldo_anterior(
                producto_id, bodega_id
            )
            if costo is not None:
                return costo
            costo = DocumentoItemService._costo_ultimo_en_producto(producto_id)
            if costo is not None:
                return costo
        except Exception as exc:
            logger.warning(
                "Error al obtener costo para venta: %s (producto=%s, bodega=%s)",
                exc,
                producto_id,
                bodega_id,
            )
        return Decimal("0")

    @staticmethod
    def _redondear_totales(value: Decimal) -> Decimal:
        """Redondear totales según estándar del sistema.

        Usa redondeo a 2 decimales para totales monetarios.
        """
        return value.quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")

    @staticmethod
    def _normalizar_id_impuesto(impuesto_data: Any) -> Optional[int]:
        """
        Normalizar ID de impuesto que puede venir como:
        - int: ID directo
        - dict: {"value": id, "display_name": "..."}
        - None: No hay impuesto

        Args:
            impuesto_data: Datos del impuesto (puede ser int, dict o None)

        Returns:
            ID del impuesto como int, o None si no hay impuesto
        """
        if impuesto_data is None:
            return None

        if isinstance(impuesto_data, int):
            return impuesto_data

        if isinstance(impuesto_data, str):
            s = impuesto_data.strip()
            if not s:
                return None
            try:
                return int(s)
            except ValueError:
                return None

        if isinstance(impuesto_data, dict):
            raw = impuesto_data.get("value")
            if raw is None:
                raw = impuesto_data.get("id")
            return DocumentoItemService._normalizar_id_impuesto(raw)

        pk = getattr(impuesto_data, "pk", None)
        if pk is not None:
            try:
                return int(pk)
            except (TypeError, ValueError):
                return None

        return None

    @staticmethod
    def _limitar_decimal(
        value: Decimal, max_digits: int, decimal_places: int
    ) -> Decimal:
        """
        Limitar un Decimal a los dígitos máximos permitidos por el modelo.
        """
        # "f" evita 0E-12 (str() científico no recorta decimales).
        str_value = format(value, "f")

        # Si tiene punto decimal, separar parte entera y decimal
        if "." in str_value:
            integer_part, decimal_part = str_value.split(".")
        else:
            integer_part = str_value
            decimal_part = "0"

        # Limitar parte entera
        max_integer_digits = max_digits - decimal_places
        if len(integer_part) > max_integer_digits:
            # Truncar a los dígitos máximos permitidos
            integer_part = integer_part[:max_integer_digits]

        # Limitar parte decimal
        if len(decimal_part) > decimal_places:
            decimal_part = decimal_part[:decimal_places]

        # Reconstruir el Decimal
        if decimal_part == "0" or decimal_part == "":
            return Decimal(integer_part)
        else:
            return Decimal(f"{integer_part}.{decimal_part}")

    @staticmethod
    def _log_cantidad_item(etapa: str, **campos: Any) -> None:
        detalle = " ".join(f"{k}={v}" for k, v in campos.items())
        logger.info("%s %s | %s", _LOG_PREFIX, etapa, detalle)

    @staticmethod
    def _decimal_cantidad_desde_data(data: Dict[str, Any]) -> Optional[Decimal]:
        if "cantidad" not in data or data["cantidad"] is None:
            return None
        try:
            return Decimal(str(data["cantidad"]))
        except (InvalidOperation, TypeError, ValueError):
            return None

    @staticmethod
    def _item_producto_cambio_en_update(
        data: Dict[str, Any], producto_anterior: Producto
    ) -> bool:
        if "producto" not in data:
            return False
        return int(data["producto"]) != producto_anterior.id

    @staticmethod
    def _producto_anterior_para_kit_update(
        producto_cambio: bool,
        updated_item: DocumentoItem,
        producto_anterior_original: Producto,
    ) -> Optional[Producto]:
        if producto_cambio:
            return producto_anterior_original
        if updated_item.producto.es_kit or producto_anterior_original.es_kit:
            return producto_anterior_original
        return None

    @staticmethod
    def _sincronizar_cantidad_destino_generado_en_update(
        item: DocumentoItem, data: Dict[str, Any]
    ) -> None:
        from ewoa.inventory.services.documento_generacion_service import (
            DocumentoGeneracionService,
        )

        cantidad_nueva = DocumentoItemService._decimal_cantidad_desde_data(data)
        if cantidad_nueva is None:
            return
        if cantidad_nueva == Decimal(str(item.cantidad or 0)):
            return
        DocumentoGeneracionService.sincronizar_cantidad_item_destino_generado(
            item, cantidad_nueva
        )

    @staticmethod
    def _validar_cantidad_origen_generacion_en_update(
        item_id: int, data: Dict[str, Any], cantidad_antes: Decimal
    ) -> None:
        from ewoa.inventory.services.documento_generacion_service import (
            DocumentoGeneracionService,
        )

        cantidad_nueva = DocumentoItemService._decimal_cantidad_desde_data(data)
        if cantidad_nueva is None or cantidad_nueva == cantidad_antes:
            return
        DocumentoGeneracionService.validar_cantidad_no_menor_a_procesada(
            item_id, cantidad_nueva
        )

    @staticmethod
    @atomic_tenant
    def update_item(user: "AbstractUser", item_id: int, serializer) -> Dict[str, Any]:
        """
        Actualizar un item de documento existente.
        """
        try:
            # Validar permisos
            DocumentoItemService.validate_permissions(user, "update")

            # Obtener item existente
            item = DocumentoItemService._obtener_item_para_actualizar(item_id)

            cantidad_bd_antes = item.cantidad

            DocumentoItemService._log_cantidad_item(
                "update_item.inicio",
                item_id=item_id,
                user_id=getattr(user, "id", None),
                documento_id=item.documento_id,
                producto_id=item.producto_id,
                cantidad_bd_antes=cantidad_bd_antes,
                bodega_id=item.bodega_id,
                cantidad_request=serializer.initial_data.get("cantidad"),
                producto_request=serializer.initial_data.get("producto"),
            )

            # Guardar producto anterior para procesar kits
            producto_anterior_original = item.producto

            serializer.is_valid(raise_exception=True)
            documento = item.documento
            DocumentoItemService._validar_descuentos_usuario_y_tipo(
                user,
                documento,
                DocumentoItemService._descuentos_entrada_usuario_para_validacion(
                    serializer, item
                ),
            )

            # Validar y preparar datos
            data = DocumentoItemService._validar_y_preparar_datos_actualizacion(
                serializer, item
            )
            nueva_cant = Decimal(str(data.get("cantidad", cantidad_bd_antes)))
            if usuario_debe_bloquear_eliminar_o_reducir_item(user, documento) and (
                cantidad_reducida(Decimal(str(cantidad_bd_antes)), nueva_cant)
            ):
                raise DocumentoItemEliminacionRestringidaError()

            # RN-013: ítems generados desde otro documento no cambian producto/cantidad
            from ewoa.inventory.services.documento_generacion_service import (
                DocumentoGeneracionService,
            )

            DGS = DocumentoGeneracionService
            validar_destino = DGS.validar_item_destino_no_modificar_producto_cantidad
            validar_destino(item, data)

            DocumentoItemService._sincronizar_cantidad_destino_generado_en_update(
                item, data
            )

            cantidad_antes = item.cantidad
            DocumentoItemService._log_cantidad_item(
                "update_item.datos_preparados",
                item_id=item_id,
                cantidad_bd_antes=cantidad_bd_antes,
                cantidad_calculada=data.get("cantidad"),
                producto_id=data.get("producto", item.producto_id),
                bodega_id=data.get("bodega", item.bodega_id),
                costo_total=data.get("costo_total"),
                tot_gran_total=data.get("tot_gran_total"),
            )

            producto_cambio = DocumentoItemService._item_producto_cambio_en_update(
                data, producto_anterior_original
            )

            DocumentoItemService._validar_cantidad_origen_generacion_en_update(
                item.id, data, cantidad_antes
            )

            # Actualizar item
            updated_item = DocumentoItemService._actualizar_instancia_item(item, data)

            # Ítem origen: si cambió cantidad, sincronizar pendiente/procesada
            if "cantidad" in data and updated_item.cantidad != cantidad_antes:
                DocumentoGeneracionService.sincronizar_cantidad_item_origen(
                    updated_item
                )
                updated_item.refresh_from_db()

            DocumentoItemService._log_cantidad_item(
                "update_item.guardado",
                item_id=updated_item.id,
                cantidad_bd_antes=cantidad_bd_antes,
                cantidad_bd_despues=updated_item.cantidad,
                delta_cantidad=updated_item.cantidad - cantidad_bd_antes,
                producto_cambio=producto_cambio,
                es_kit=updated_item.producto.es_kit,
            )

            producto_anterior_para_kit = (
                DocumentoItemService._producto_anterior_para_kit_update(
                    producto_cambio, updated_item, producto_anterior_original
                )
            )

            # Procesar consumo de kits si aplica
            DocumentoKitService.procesar_consumo_kit_al_modificar_item(
                updated_item, producto_anterior_para_kit, user
            )
            updated_item.refresh_from_db()
            DocumentoItemService._log_cantidad_item(
                "update_item.post_kit",
                item_id=updated_item.id,
                cantidad_final=updated_item.cantidad,
                producto_es_kit=updated_item.producto.es_kit,
                documento_consumo_kit_id=(
                    updated_item.documento.documento_consumo_kit_id
                ),
            )

            # Actualizar totales del documento
            DocumentoItemService._actualizar_totales_documento(item.documento_id)

            return DocumentoItemService._serialize_item_with_totales(
                item=updated_item,
                documento=updated_item.documento,
                message="Producto modificado exitosamente",
            )

        except (
            DocumentoItemPermissionError,
            DocumentoItemItemNotFoundError,
            DocumentoItemRequiredFieldError,
            DocumentoItemCreateError,
            DocumentoGeneracionError,
        ):
            raise
        except Exception as exc:
            raise DocumentoItemCreateError(mensaje=str(exc)) from exc

    @staticmethod
    def _obtener_item_para_actualizar(item_id: int) -> DocumentoItem:
        """
        Obtener item existente para actualización con bloqueo.
        """
        try:
            return (
                DocumentoItem.objects.select_for_update()
                .select_related("documento__tipo_de_documento")
                .get(id=item_id)
            )
        except DocumentoItem.DoesNotExist:
            raise DocumentoItemItemNotFoundError(item_id=item_id)

    @staticmethod
    def _normalizar_foreign_keys_item(data: Dict[str, Any]) -> None:
        campos_fk = [
            "documento",
            "bodega",
            "producto",
            "centro_costo",
            "tercero",
            "impuesto_iva",
            "impuesto_inc",
            "bodega_destino",
        ]
        for campo in campos_fk:
            if campo not in data or data[campo] is None:
                continue
            if hasattr(data[campo], "id"):
                data[campo] = data[campo].id
            elif not isinstance(data[campo], int):
                try:
                    data[campo] = int(data[campo])
                except (ValueError, TypeError):
                    pass

    @staticmethod
    def _heredar_impuestos_item_en_patch(
        data: Dict[str, Any], item: DocumentoItem
    ) -> None:
        if "impuesto_iva" not in data and getattr(item, "impuesto_iva_id", None):
            data["impuesto_iva"] = item.impuesto_iva_id
        if "impuesto_inc" not in data and getattr(item, "impuesto_inc_id", None):
            data["impuesto_inc"] = item.impuesto_inc_id

    @staticmethod
    def _descuentos_entrada_usuario_para_validacion(
        serializer, item: DocumentoItem
    ) -> Dict[str, Any]:
        """Descuentos del request antes de ``_calcular_totales``.

        En BD, ``descuento_valor`` es el total en pesos (incluye el del %).
        """
        initial = getattr(serializer, "initial_data", None) or {}
        validated = getattr(serializer, "validated_data", None) or {}

        if "descuento_porcentaje" in initial:
            pct = initial.get("descuento_porcentaje")
        elif "descuento_porcentaje" in validated:
            pct = validated.get("descuento_porcentaje")
        else:
            pct = item.descuento_porcentaje

        if "descuento_valor" in initial:
            val = initial.get("descuento_valor")
        elif "descuento_valor" in validated:
            val = validated.get("descuento_valor")
        else:
            val = Decimal("0")

        return {
            "descuento_porcentaje": pct,
            "descuento_valor": val,
        }

    @staticmethod
    def _validar_y_preparar_datos_actualizacion(
        serializer, item: DocumentoItem
    ) -> Dict[str, Any]:
        """
        Validar y preparar datos para actualización.
        """
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data.copy()

        if "cantidad" not in data:
            data["cantidad"] = item.cantidad
            DocumentoItemService._log_cantidad_item(
                "update_item.cantidad_no_enviada",
                item_id=item.id,
                cantidad_heredada_bd=item.cantidad,
            )

        if "documento" not in data:
            data["documento"] = item.documento_id
        if "bodega" not in data:
            data["bodega"] = item.bodega_id
        if "producto" not in data:
            data["producto"] = item.producto_id

        DocumentoItemService._normalizar_foreign_keys_item(data)
        DocumentoItemService._validar_campos_requeridos(data)
        validar_longitud_observaciones_item_documento(data)
        documento = DocumentoItemService._validar_documento(item.documento_id)
        DocumentoItemService._validar_reglas_negocio(data, documento)

        producto_id = data.get("producto", item.producto_id)
        check_stock = {
            "producto": producto_id,
            "bodega": data.get("bodega", item.bodega_id),
            "cantidad": data.get("cantidad"),
        }
        DocumentoItemService._validar_existencias_venta(check_stock, documento)
        DocumentoItemService._validar_disponible_separado(
            check_stock,
            documento,
            excluir_item_id=item.id,
        )

        try:
            producto = Producto.objects.select_related(
                "tarifa_ibua", "tarifa_iva", "tarifa_inc"
            ).get(id=producto_id)
        except Producto.DoesNotExist:
            raise DocumentoItemCreateError(mensaje="El producto no existe")

        DocumentoItemService._heredar_impuestos_item_en_patch(data, item)
        if "precio_unitario" not in data:
            data["precio_unitario"] = item.precio_unitario
        elif TipoDocumentoConstants.es_clase_separado(
            documento.tipo_de_documento.clase_documento
        ):
            nuevo = Decimal(str(data["precio_unitario"]))
            actual = Decimal(str(item.precio_unitario or 0))
            if nuevo != actual:
                raise DocumentoItemCreateError(
                    mensaje=_("No se puede modificar el precio de un ítem de separado.")
                )
        data = DocumentoItemService._calcular_totales(data, documento, producto)
        data["documento"] = documento.id
        return data

    @staticmethod
    def _persistir_campos_calculados_item(
        updated_item: DocumentoItem, data: Dict[str, Any]
    ) -> DocumentoItem:
        campos_calculados = (
            "costo_unitario",
            "costo_total",
            "impuesto_iva_porcentaje",
            "impuesto_inc_porcentaje",
            "descuento_valor",
            "tot_valor_iva",
            "tot_base_inc",
            "tot_valor_inc",
            "tot_descuento",
            "tot_gran_total",
            "ibua_valor",
            "icui_valor",
            "licor_tarifa",
            "licor_valor",
            "cigarrillo_tarifa",
            "cigarrillo_valor",
        )

        update_fields = []
        for campo in campos_calculados:
            if campo in data:
                setattr(updated_item, campo, data[campo])
                update_fields.append(campo)

        if "impuesto_iva" in data and data["impuesto_iva"] is not None:
            iva_id = DocumentoItemService._normalizar_id_impuesto(data["impuesto_iva"])
            if iva_id:
                updated_item.impuesto_iva_id = iva_id
                update_fields.append("impuesto_iva_id")
        if "impuesto_inc" in data and data["impuesto_inc"] is not None:
            inc_id = DocumentoItemService._normalizar_id_impuesto(data["impuesto_inc"])
            if inc_id:
                updated_item.impuesto_inc_id = inc_id
                update_fields.append("impuesto_inc_id")

        if update_fields:
            update_fields = list(dict.fromkeys(update_fields))
            updated_item.save(update_fields=update_fields)
            updated_item.refresh_from_db()

        return updated_item

    @staticmethod
    def _actualizar_instancia_item(
        item: DocumentoItem, data: Dict[str, Any]
    ) -> DocumentoItem:
        """
        Actualizar instancia del item en la base de datos.
        """
        # Usar partial=True para permitir campos calculados que no vienen en el request
        update_serializer = DocumentoItemSerializer(
            instance=item, data=data, partial=True
        )
        update_serializer.is_valid(raise_exception=True)
        updated_item = update_serializer.save()

        return DocumentoItemService._persistir_campos_calculados_item(
            updated_item, data
        )

    @staticmethod
    @atomic_tenant
    def delete_item(
        user: "AbstractUser",
        item_id: int,
        *,
        kds_eliminacion_observaciones: str | None = None,
    ) -> Dict[str, Any]:
        """Eliminar un item de documento.

        Args:
            user: Usuario autenticado
            item_id: ID del item a eliminar
            kds_eliminacion_observaciones: Texto para PosKdsItemEliminado si la línea
                estaba comandada. Si es None, texto por defecto (inventario).

        Returns:
            Dict con el item eliminado

        Raises:
            DocumentoItemPermissionError: Si no tiene permisos
            DocumentoItemItemNotFoundError: Si el item no existe
            DocumentoItemInUseError: Si el item está siendo usado
        """
        try:
            # Validar permisos
            DocumentoItemService.validate_permissions(user, "delete")

            # Validar que el item existe
            try:
                item = (
                    DocumentoItem.objects.select_for_update()
                    .select_related("documento__tipo_de_documento", "producto")
                    .get(id=item_id)
                )
            except DocumentoItem.DoesNotExist:
                raise DocumentoItemItemNotFoundError(item_id=item_id)

            if usuario_debe_bloquear_eliminar_o_reducir_item(user, item.documento):
                raise DocumentoItemEliminacionRestringidaError()

            # Validar reglas de negocio del documento
            DocumentoItemService._validar_documento_para_eliminar(item.documento)

            # TODO: Validar si el item está siendo usado
            # DocumentoItemService._validate_item_not_in_use(item)

            # Obtener información para reajuste de consecutivo
            documento_id = item.documento_id
            numero_item_eliminado = item.numero_item

            # Serializar respuesta antes de eliminar (para tener los datos del item)
            response_serializer = DocumentoItemReadSerializer(item)
            item_data = response_serializer.data

            if kds_eliminacion_observaciones is not None:
                obs_kds_registro = kds_eliminacion_observaciones
            else:
                obs_item = (item.observaciones or "").strip()
                obs_kds_registro = (
                    f"{obs_item} | Origen: inventario"
                    if obs_item
                    else "Origen: eliminación producto inventario"
                )

            from ewoa.pos.services.kds_item_eliminado_services import (
                registrar_item_eliminado_kds_si_comandado,
            )
            from ewoa.pos.services.kds_preparar_item_services import (
                _sincronizar_kds_estado_documento,
            )

            registrar_item_eliminado_kds_si_comandado(
                user,
                item,
                observaciones=obs_kds_registro,
            )

            # Procesar consumo de kits antes de eliminar el item
            DocumentoKitService.procesar_consumo_kit_al_eliminar_item(item)

            # Desvincular logs de saldo (equivalente a ON DELETE SET NULL del modelo;
            # evita IntegrityError si la FK en BD no fue migrada).
            SaldoProductoLog.objects.filter(documento_item_id=item.id).update(
                documento_item=None
            )

            # Liberar cantidades del documento origen si este ítem fue generado (RN-014)
            from ewoa.inventory.services.documento_generacion_service import (
                DocumentoGeneracionService,
            )

            # Bloquear borrado de ítem origen con relaciones activas
            DocumentoGeneracionService.validar_origen_sin_relaciones_activas(
                item_id=item.id
            )
            DocumentoGeneracionService.liberar_relaciones_de_item_destino(item.id)

            # Eliminar el item PRIMERO
            item.delete()

            # Reajustar consecutivos tras eliminar (evita conflictos de clave única)
            DocumentoItemService._reajustar_consecutivos(
                documento_id, numero_item_eliminado
            )

            # Actualizar totales del documento (sin el item eliminado)
            DocumentoItemService._actualizar_totales_documento(documento_id, item_id)

            # Obtener totales actualizados y agregarlos al item_data
            documento_refrescado = Documento.objects.get(id=documento_id)
            totales_actualizados = DocumentoItemService._build_totales_documento(
                documento_refrescado
            )
            item_data["totales_documento"] = totales_actualizados

            _sincronizar_kds_estado_documento(documento_id)

            return {
                "message": "Producto eliminado exitosamente",
                "data": [item_data],
            }

        except (
            DocumentoItemPermissionError,
            DocumentoItemItemNotFoundError,
            DocumentoItemInUseError,
            DocumentoGeneracionError,
        ):
            raise
        except Exception as exc:
            raise DocumentoItemCreateError(mensaje=str(exc)) from exc

    @staticmethod
    def _validar_documento_para_eliminar(documento: Documento) -> None:
        """
        Validar que el documento permite eliminación de items.
        """
        # Validar que el documento esté en estado editable
        if documento.estado_edicion != DocumentoItemConstants.ESTADO_EDICION_EN_EDICION:
            raise DocumentoItemCreateError(
                mensaje=DocumentoItemConstants.MSG_DOCUMENTO_NO_EDITABLE
            )

        if documento.anulado:
            raise DocumentoItemCreateError(mensaje="El documento está anulado")

        # Validar que el tipo de documento esté activo
        if not documento.tipo_de_documento.activo:
            raise DocumentoItemCreateError(
                mensaje="El tipo de documento no está activo"
            )

        # Validar que el período esté abierto
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise DocumentoItemCreateError(
                mensaje=(
                    "El período está cerrado o no existe para la fecha del " "documento"
                ),
            )

    @staticmethod
    @atomic_tenant_from_context
    def _reajustar_consecutivos(documento_id: int, numero_item_eliminado: int) -> None:
        """Reajustar consecutivos después de eliminar un item.

        Si el item eliminado no era el último, reenumerar los items siguientes
        para mantener la secuencia consecutiva sin huecos.

        Ejemplo: Items 1,2,3,4,5 → Eliminar item 3 → Resultado: 1,2,3,4

        Usa dos fases para no violar el unique (documento_id, numero_item)
        durante el UPDATE (PostgreSQL valida fila a fila).
        """
        # Obtener el último item del documento
        ultimo_item = (
            DocumentoItem.objects.filter(documento_id=documento_id)
            .order_by("-numero_item")
            .first()
        )

        # Si no hay items o el eliminado era el último, no hay nada que reajustar
        if not ultimo_item or ultimo_item.numero_item <= numero_item_eliminado:
            return

        # Obtener items que necesitan reajuste (los que están después del eliminado)
        items_a_reajustar = list(
            DocumentoItem.objects.filter(
                documento_id=documento_id, numero_item__gt=numero_item_eliminado
            ).order_by("numero_item")
        )
        if not items_a_reajustar:
            return

        # Fase 1: mover a números temporales fuera del rango usado.
        temp_offset = max(ultimo_item.numero_item, numero_item_eliminado) + 1000
        for item in items_a_reajustar:
            item.numero_item = temp_offset + item.numero_item
        DocumentoItem.objects.bulk_update(items_a_reajustar, ["numero_item"])

        # Fase 2: asignar consecutivos definitivos (sin huecos).
        for i, item in enumerate(items_a_reajustar):
            item.numero_item = numero_item_eliminado + i
        DocumentoItem.objects.bulk_update(items_a_reajustar, ["numero_item"])

    @staticmethod
    def _nc_venta_origen_sin_pendiente_inventario(documento: Documento) -> bool:
        if not documento.factura_origen_id:
            return False
        tipo = documento.tipo_de_documento
        if tipo.clase_documento != TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
            return False
        origen_id = documento.factura_origen_id
        if not DocumentoItem.objects.filter(documento_id=origen_id).exists():
            return False
        return not DocumentoItem.objects.filter(
            documento_id=origen_id,
            cantidad_pendiente__gt=0,
        ).exists()

    @staticmethod
    def _nc_venta_tiene_lineas_propias(documento: Documento) -> bool:
        return DocumentoItem.objects.filter(documento_id=documento.id).exists()

    @staticmethod
    def _zerar_cargos_cabecera_documento(documento: Documento) -> bool:
        """Quita bolsas, flete y domicilio de cabecera (p.

        ej. NC sin líneas).
        """
        cambio = False
        if (documento.cantidad_de_bolsas or 0) != 0:
            documento.cantidad_de_bolsas = 0
            cambio = True
        if Decimal(str(documento.valor_unitario_bolsa or 0)) != 0:
            documento.valor_unitario_bolsa = Decimal("0")
            cambio = True
        if Decimal(str(documento.valor_total_bolsas or 0)) != 0:
            documento.valor_total_bolsas = Decimal("0")
            cambio = True
        if Decimal(str(documento.valor_flete or 0)) != 0:
            documento.valor_flete = Decimal("0")
            cambio = True
        if (
            getattr(documento, "domicilio_activo", False)
            or Decimal(str(getattr(documento, "domicilio_monto", 0) or 0)) != 0
        ):
            documento.domicilio_activo = False
            documento.domicilio_monto = Decimal("0")
            documento.domicilio_nombre = None
            documento.domicilio_telefono = None
            documento.domicilio_direccion = None
            documento.domicilio_observacion = None
            cambio = True
        return cambio

    @staticmethod
    def _sincronizar_bolsas_nc_desde_factura_origen_si_aplica(
        documento: Documento,
    ) -> bool:
        """NC venta con todos los ítems del origen procesados: copiar cargo de bolsas.

        Al generar la NC desde la FV solo se copian líneas de producto; sin esto
        ``tot_gran_total`` queda sin ``valor_total_bolsas`` de la factura origen.
        """
        if not DocumentoItemService._nc_venta_tiene_lineas_propias(documento):
            return False
        if not DocumentoItemService._nc_venta_origen_sin_pendiente_inventario(
            documento
        ):
            return False
        if Decimal(str(documento.valor_total_bolsas or 0)) > 0:
            return False
        origen = (
            Documento.objects.filter(pk=documento.factura_origen_id)
            .only(
                "cantidad_de_bolsas",
                "valor_unitario_bolsa",
                "valor_total_bolsas",
            )
            .first()
        )
        if not origen or Decimal(str(origen.valor_total_bolsas or 0)) <= 0:
            return False
        documento.cantidad_de_bolsas = origen.cantidad_de_bolsas
        documento.valor_unitario_bolsa = origen.valor_unitario_bolsa
        documento.valor_total_bolsas = origen.valor_total_bolsas
        return True

    @staticmethod
    def _sincronizar_flete_domicilio_nc_desde_factura_origen_si_aplica(
        documento: Documento,
    ) -> bool:
        """
        NC total: copiar flete y domicilio de cabecera de la FV origen.
        """
        if not DocumentoItemService._nc_venta_tiene_lineas_propias(documento):
            return False
        if not DocumentoItemService._nc_venta_origen_sin_pendiente_inventario(
            documento
        ):
            return False
        origen = (
            Documento.objects.filter(pk=documento.factura_origen_id)
            .only(
                "valor_flete",
                "domicilio_activo",
                "domicilio_monto",
                "domicilio_nombre",
                "domicilio_telefono",
                "domicilio_direccion",
                "domicilio_observacion",
            )
            .first()
        )
        if not origen:
            return False
        cambio = False
        flete_origen = Decimal(str(origen.valor_flete or 0))
        if flete_origen > 0 and Decimal(str(documento.valor_flete or 0)) <= 0:
            documento.valor_flete = origen.valor_flete
            cambio = True
        if (
            not getattr(documento, "domicilio_activo", False)
            and getattr(origen, "domicilio_activo", False)
            and Decimal(str(getattr(origen, "domicilio_monto", 0) or 0)) > 0
        ):
            documento.domicilio_activo = True
            documento.domicilio_monto = origen.domicilio_monto
            documento.domicilio_nombre = origen.domicilio_nombre
            documento.domicilio_telefono = origen.domicilio_telefono
            documento.domicilio_direccion = origen.domicilio_direccion
            documento.domicilio_observacion = origen.domicilio_observacion
            cambio = True
        return cambio

    @staticmethod
    def propina_factura_origen_para_nc_total(documento: Documento) -> Decimal:
        """Propina de la FV origen (pagos POS), para NC total al pagar/contabilizar.

        No se suma a ``tot_gran_total`` (mismo criterio que FV y motor CTBEVT_007).
        """
        if not DocumentoItemService._nc_venta_origen_sin_pendiente_inventario(
            documento
        ):
            return Decimal("0")
        from ewoa.inventory.models.documentos import DocumentoPago

        total = (
            DocumentoPago.objects.filter(
                documento_id=documento.factura_origen_id,
                es_domicilio=False,
            ).aggregate(suma=Sum("valor_propina"))["suma"]
            or 0
        )
        return Decimal(str(total))

    @staticmethod
    def _aplicar_agregado_items_a_documento(
        documento: Documento, totales: Dict[str, Any]
    ) -> None:
        documento.tot_descuento = DocumentoItemService._limitar_decimal(
            Decimal(str(totales["tot_descuento"] or 0)), max_digits=20, decimal_places=6
        )
        documento.tot_valor_iva = DocumentoItemService._limitar_decimal(
            Decimal(str(totales["tot_valor_iva"] or 0)), max_digits=20, decimal_places=6
        )
        documento.tot_valor_inc = DocumentoItemService._limitar_decimal(
            Decimal(str(totales["tot_valor_inc"] or 0)), max_digits=20, decimal_places=6
        )
        documento.tot_valor_ibua = DocumentoItemService._limitar_decimal(
            Decimal(str(totales["tot_valor_ibua"] or 0)),
            max_digits=20,
            decimal_places=6,
        )
        documento.tot_valor_icui = DocumentoItemService._limitar_decimal(
            Decimal(str(totales["tot_valor_icui"] or 0)),
            max_digits=20,
            decimal_places=6,
        )
        documento.tot_valor_licor = DocumentoItemService._limitar_decimal(
            Decimal(str(totales["tot_valor_licor"] or 0)),
            max_digits=20,
            decimal_places=6,
        )
        documento.tot_valor_cigarrillo = DocumentoItemService._limitar_decimal(
            Decimal(str(totales["tot_valor_cigarrillo"] or 0)),
            max_digits=20,
            decimal_places=6,
        )
        if hasattr(documento, "tot_valor_icl"):
            documento.tot_valor_icl = DocumentoItemService._limitar_decimal(
                Decimal(str(totales["tot_valor_icl"] or 0)),
                max_digits=20,
                decimal_places=6,
            )
        documento.tot_gran_total = DocumentoItemService._limitar_decimal(
            Decimal(str(totales["tot_gran_total"] or 0)),
            max_digits=20,
            decimal_places=6,
        )

    @staticmethod
    def _sumar_totales_af_al_documento(documento: Documento, documento_id: int) -> None:
        try:
            from ewoa.contabilidad.services.activo_fijo_documento_service import (
                ActivoFijoDocumentoService,
            )

            af = ActivoFijoDocumentoService.sumar_totales_af_documento(documento_id)
            documento.tot_descuento = DocumentoItemService._limitar_decimal(
                documento.tot_descuento + af["tot_descuento"],
                max_digits=20,
                decimal_places=6,
            )
            documento.tot_valor_iva = DocumentoItemService._limitar_decimal(
                documento.tot_valor_iva + af["tot_valor_iva"],
                max_digits=20,
                decimal_places=6,
            )
            documento.tot_gran_total = DocumentoItemService._limitar_decimal(
                documento.tot_gran_total + af["tot_gran_total"],
                max_digits=20,
                decimal_places=6,
            )
        except Exception:
            logger.debug(
                "No se sumaron totales AF al documento %s",
                documento_id,
                exc_info=True,
            )

    @staticmethod
    def _sumar_totales_gasto_al_documento(
        documento: Documento, documento_id: int
    ) -> None:
        try:
            from ewoa.inventory.services.gasto_documento_services import (
                GastoDocumentoService,
            )

            gasto_tot = GastoDocumentoService.sumar_totales_gasto_documento(
                documento_id
            )
            documento.tot_valor_iva = DocumentoItemService._limitar_decimal(
                documento.tot_valor_iva + gasto_tot["tot_valor_iva"],
                max_digits=20,
                decimal_places=6,
            )
            documento.tot_valor_inc = DocumentoItemService._limitar_decimal(
                documento.tot_valor_inc + gasto_tot["tot_valor_consumo"],
                max_digits=20,
                decimal_places=6,
            )
            documento.tot_valor_icui = DocumentoItemService._limitar_decimal(
                documento.tot_valor_icui + gasto_tot["tot_valor_icui"],
                max_digits=20,
                decimal_places=6,
            )
            documento.tot_valor_ibua = DocumentoItemService._limitar_decimal(
                documento.tot_valor_ibua + gasto_tot["tot_valor_ibua"],
                max_digits=20,
                decimal_places=6,
            )
            documento.tot_gran_total = DocumentoItemService._limitar_decimal(
                documento.tot_gran_total + gasto_tot["tot_gran_total"],
                max_digits=20,
                decimal_places=6,
            )
        except Exception:
            logger.debug(
                "No se sumaron totales de gasto al documento %s",
                documento_id,
                exc_info=True,
            )

    @staticmethod
    def _aggregate_totales_items_documento(
        documento_id: int, item_id: int | None
    ) -> Dict[str, Any]:
        return (
            DocumentoItem.objects.filter(documento_id=documento_id)
            .exclude(id=item_id)
            .aggregate(
                tot_descuento=Sum("tot_descuento"),
                tot_valor_iva=Sum("tot_valor_iva"),
                tot_valor_inc=Sum("tot_valor_inc"),
                tot_valor_ibua=Sum("ibua_valor"),
                tot_valor_icui=Sum("icui_valor"),
                tot_valor_licor=Sum("licor_valor"),
                tot_valor_cigarrillo=Sum("cigarrillo_valor"),
                tot_valor_icl=Sum("impuesto_icl_valor"),
                tot_gran_total=Sum("tot_gran_total"),
            )
        )

    @staticmethod
    def _sincronizar_cargos_nc_documento(
        documento: Documento,
    ) -> tuple[bool, bool, bool]:
        cargos_zerados = False
        tipo_doc = documento.tipo_de_documento
        if (
            tipo_doc.clase_documento == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
            and not DocumentoItemService._nc_venta_tiene_lineas_propias(documento)
        ):
            cargos_zerados = DocumentoItemService._zerar_cargos_cabecera_documento(
                documento
            )
        bolsas_desde_origen = (
            DocumentoItemService._sincronizar_bolsas_nc_desde_factura_origen_si_aplica(
                documento
            )
        )
        DIS = DocumentoItemService
        sync_flete = DIS._sincronizar_flete_domicilio_nc_desde_factura_origen_si_aplica
        flete_domicilio_desde_origen = sync_flete(documento)
        return cargos_zerados, bolsas_desde_origen, flete_domicilio_desde_origen

    @staticmethod
    def _update_fields_totales_documento(
        documento: Documento,
        cargos_zerados: bool,
        bolsas_desde_origen: bool,
        flete_domicilio_desde_origen: bool,
    ) -> list[str]:
        update_fields = [
            "tot_descuento",
            "tot_valor_iva",
            "tot_valor_inc",
            "tot_valor_ibua",
            "tot_valor_icui",
            "tot_valor_licor",
            "tot_valor_cigarrillo",
            "tot_gran_total",
        ]
        if hasattr(documento, "tot_valor_icl"):
            update_fields.append("tot_valor_icl")
        if bolsas_desde_origen or cargos_zerados:
            update_fields.extend(
                [
                    "cantidad_de_bolsas",
                    "valor_unitario_bolsa",
                    "valor_total_bolsas",
                ]
            )
        if flete_domicilio_desde_origen or cargos_zerados:
            update_fields.extend(
                [
                    "valor_flete",
                    "domicilio_activo",
                    "domicilio_monto",
                    "domicilio_nombre",
                    "domicilio_telefono",
                    "domicilio_direccion",
                    "domicilio_observacion",
                ]
            )
        return update_fields

    @staticmethod
    def _ejecutar_retenciones_tras_recalculo_totales(
        documento: Documento, documento_id: int
    ) -> None:
        try:
            from ewoa.inventory.services.retenciones import (
                RetencionesAutomaticasService,
            )

            RetencionesAutomaticasService.ejecutar_si_aplica(documento)
        except Exception:
            logger.exception(
                "Orquestador de retenciones falló en recálculo de totales "
                "documento %s (se conserva tot_valor_rete* actual)",
                documento_id,
            )

    @staticmethod
    def _sumar_cargos_cabecera_a_gran_total(documento: Documento) -> None:
        for valor in (
            Decimal(str(documento.valor_total_bolsas or 0)),
            Decimal(str(getattr(documento, "domicilio_monto", 0) or 0)),
            Decimal(str(documento.valor_flete or 0)),
        ):
            if valor <= 0:
                continue
            documento.tot_gran_total = DocumentoItemService._limitar_decimal(
                documento.tot_gran_total + valor,
                max_digits=20,
                decimal_places=6,
            )

    @staticmethod
    def _actualizar_totales_documento(documento_id: int, item_id: int = None) -> None:
        """Actualizar totales del documento sumando todos los items.

        Según documento funcional: "Actualización de totales de documento"
        Sumar totales de detalles y actualizar cabecera:
        - tot_descuento
        - tot_valor_iva
        - tot_valor_inc
        - tot_valor_ibua
        - tot_valor_icui
        - tot_gran_total

        Nota: Este método se llama desde dentro de transacciones atómicas,
        por lo que no necesita su propio decorador @transaction.atomic.

        Args:
            documento_id: ID del documento a actualizar
            item_id: ID del item a excluir del cálculo de totales
        """
        try:
            # Usar select_for_update para evitar condiciones de carrera
            # cuando múltiples transacciones actualizan los totales del mismo documento
            documento = Documento.objects.select_for_update().get(id=documento_id)
        except Documento.DoesNotExist:
            return

        totales = DocumentoItemService._aggregate_totales_items_documento(
            documento_id, item_id
        )

        DocumentoItemService._aplicar_agregado_items_a_documento(documento, totales)
        DocumentoItemService._sumar_totales_af_al_documento(documento, documento_id)
        DocumentoItemService._sumar_totales_gasto_al_documento(documento, documento_id)

        cargos_zerados, bolsas_desde_origen, flete_domicilio_desde_origen = (
            DocumentoItemService._sincronizar_cargos_nc_documento(documento)
        )

        DocumentoItemService._sumar_cargos_cabecera_a_gran_total(documento)

        update_fields = DocumentoItemService._update_fields_totales_documento(
            documento,
            cargos_zerados,
            bolsas_desde_origen,
            flete_domicilio_desde_origen,
        )
        documento.save(update_fields=update_fields)

        DocumentoItemService._ejecutar_retenciones_tras_recalculo_totales(
            documento, documento_id
        )

    @staticmethod
    @atomic_tenant_from_context
    def copy_document_items(
        documento_origen: Documento, nuevo_documento: Documento
    ) -> None:
        """
        Copiar items del documento origen al nuevo documento.
        """
        items_to_create = []

        for item in documento_origen.documentos_items.all():
            item_data = {
                "documento": nuevo_documento,
                "numero_item": item.numero_item,
                "bodega": item.bodega,
                "producto": item.producto,
                "centro_costo": item.centro_costo,
                "tercero": item.tercero,
                "cantidad": item.cantidad,
                "costo_unitario": item.costo_unitario,
                "costo_total": item.costo_total,
                "precio_unitario": item.precio_unitario,
                "precio_total": item.precio_total,
                "impuesto_iva": item.impuesto_iva,
                "impuesto_inc": item.impuesto_inc,
                "ibua_contenido": item.ibua_contenido,
                "ibua_tarifa": item.ibua_tarifa,
                "ibua_valor": item.ibua_valor,
                "icui_tarifa": item.icui_tarifa,
                "icui_valor": item.icui_valor,
                "impuesto_icl_valor": item.impuesto_icl_valor,
                "impuesto_icl_total": item.impuesto_icl_total,
                "descuento_porcentaje": item.descuento_porcentaje,
                "descuento_valor": item.descuento_valor,
                "bodega_destino": item.bodega_destino,
                "traslado_costo_unitario": item.traslado_costo_unitario,
                "traslado_costo_total": item.traslado_costo_total,
                "tot_valor_total": item.tot_valor_total,
                "tot_base": item.tot_base,
                "tot_valor_iva": item.tot_valor_iva,
                "tot_base_inc": item.tot_base_inc,
                "tot_valor_inc": item.tot_valor_inc,
                "tot_descuento": item.tot_descuento,
                "tot_gran_total": item.tot_gran_total,
                "observaciones": item.observaciones,
            }
            items_to_create.append(DocumentoItem(**item_data))

        # Crear todos los items de una vez
        DocumentoItem.objects.bulk_create(items_to_create)

        # Actualizar totales del nuevo documento
        DocumentoItemService._actualizar_totales_documento(nuevo_documento.id)
