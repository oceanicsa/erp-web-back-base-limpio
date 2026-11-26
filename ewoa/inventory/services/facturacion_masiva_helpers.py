"""
Helpers — facturación masiva.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Optional

from django.db.models import Q
from django.utils.translation import gettext as _
from rest_framework.exceptions import APIException

from ewoa.common.models.vendedor import Vendedores
from ewoa.inventory.errors.errores_facturacion_masiva import FacturacionMasivaError
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.services.documento_item_services import (
    CalculoImpuestoDescuentoTotalItem,
)
from ewoa.inventory.constants.documento_constants import (
    LIMITE_OBSERVACIONES_DOCUMENTO_ITEM,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
    TipoDocumento,
    TipoDocumentoValorPredeterminado,
)


def q_filtro_buscar_tercero(texto: str) -> Q:
    """
    Q para filtrar por nombre o identificación del tercero.
    """
    return Q(tercero__descripcion__icontains=texto) | Q(
        tercero__identificacion__icontains=texto
    )


def resolver_bodega_id_por_prefijo(prefijo_bodega: str) -> Optional[int]:
    texto = (prefijo_bodega or "").strip()
    if not texto:
        return None
    bodega = Bodega.objects.filter(prefijo__iexact=texto, activo=True).first()
    if bodega:
        return bodega.id
    return (
        Bodega.objects.filter(descripcion__iexact=texto, activo=True)
        .values_list("id", flat=True)
        .first()
    )


def resolver_precio_venta_producto(
    producto: Producto,
    precio_config: Optional[Decimal],
) -> Decimal:
    if precio_config is not None and precio_config > 0:
        return precio_config
    precio = producto.precio_venta_export
    return Decimal(str(precio or 0))


def resolver_cantidad_producto(cantidad_config: Optional[Decimal]) -> Decimal:
    if cantidad_config is None:
        return Decimal("1")
    return cantidad_config


def _permite_campo_detalle_tipo(tipo: TipoDocumento | None, llave: str) -> bool:
    if tipo is None:
        return False
    valor = int(getattr(tipo, llave, 0) or 0)
    return valor in (1, 2)


def _data_item_estimacion_venta(
    producto: Producto,
    precio_unitario: Decimal,
    *,
    descuento_porcentaje: Decimal | None = None,
    descuento_valor: Decimal | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {"precio_unitario": str(precio_unitario)}
    if producto.tarifa_iva_id:
        data["impuesto_iva"] = producto.tarifa_iva_id
    if producto.tarifa_inc_id:
        data["impuesto_inc"] = producto.tarifa_inc_id
    if descuento_porcentaje and descuento_porcentaje > 0:
        data["descuento_porcentaje"] = str(descuento_porcentaje)
    if descuento_valor and descuento_valor > 0:
        data["descuento_valor"] = str(descuento_valor)
    return data


def resumen_impuestos_producto(producto: Producto) -> str:
    partes: list[str] = []
    if producto.tarifa_iva_id:
        iva = getattr(producto, "tarifa_iva", None)
        if iva is not None:
            partes.append(
                _("IVA %(pct)s%% (%(desc)s)")
                % {"pct": iva.porcentaje, "desc": iva.descripcion}
            )
    if producto.tarifa_inc_id:
        inc = getattr(producto, "tarifa_inc", None)
        if inc is not None:
            partes.append(
                _("INC %(pct)s%% (%(desc)s)")
                % {"pct": inc.porcentaje, "desc": inc.descripcion}
            )
    if producto.tarifa_ibua_id:
        ibua = getattr(producto, "tarifa_ibua", None)
        if ibua is not None:
            partes.append(_("IBUA %(anio)s") % {"anio": ibua.anio})
    if producto.icui_aplica:
        partes.append(_("ICUI"))
    if producto.con_impuesto_licor:
        licor = getattr(producto, "tipo_impuesto_licor", None)
        if licor is not None:
            partes.append(_("Licor: %(desc)s") % {"desc": licor.descripcion})
        else:
            partes.append(_("Impuesto licor"))
    if producto.con_impuesto_cigarrillo:
        partes.append(_("Impuesto cigarrillo"))
    if not partes:
        return _("Sin impuestos configurados")
    return " · ".join(partes)


def _calcular_linea_venta_masiva(
    producto: Producto,
    cantidad: Decimal,
    precio_unitario: Decimal,
    tipo_documento: TipoDocumento | None,
    *,
    fecha_factura: date | None = None,
    descuento_porcentaje: Decimal | None = None,
    descuento_valor: Decimal | None = None,
) -> dict[str, Any] | None:
    if not tipo_documento or precio_unitario <= 0:
        return None
    data = _data_item_estimacion_venta(
        producto,
        precio_unitario,
        descuento_porcentaje=descuento_porcentaje,
        descuento_valor=descuento_valor,
    )
    documento = Documento(
        tipo_de_documento=tipo_documento,
        fecha=fecha_factura or date.today(),
    )
    try:
        return CalculoImpuestoDescuentoTotalItem.calcular_para_venta(
            data, cantidad, documento, producto
        )
    except Exception:
        return None


def _decimal_str(calculado: dict[str, Any], *claves: str) -> str:
    for clave in claves:
        valor = calculado.get(clave)
        if valor is not None and valor != "":
            return str(valor)
    return "0"


def datos_tooltip_linea_venta(
    producto: Producto,
    cantidad: Decimal,
    precio_unitario: Decimal,
    tipo_documento: TipoDocumento | None,
    *,
    fecha_factura: date | None = None,
    descuento_porcentaje: Decimal | None = None,
    descuento_valor: Decimal | None = None,
) -> dict[str, str] | None:
    """Totales de línea para tooltip (mismo motor que factura de venta)."""
    calculado = _calcular_linea_venta_masiva(
        producto,
        cantidad,
        precio_unitario,
        tipo_documento,
        fecha_factura=fecha_factura,
        descuento_porcentaje=descuento_porcentaje,
        descuento_valor=descuento_valor,
    )
    if calculado is None:
        return None
    return {
        "cantidad": str(cantidad),
        "descuento": _decimal_str(calculado, "tot_descuento"),
        "base_iva": _decimal_str(calculado, "tot_base"),
        "total_iva": _decimal_str(calculado, "tot_valor_iva"),
        "total_inc": _decimal_str(calculado, "tot_valor_inc"),
        "total_ibua": _decimal_str(calculado, "tot_valor_ibua", "ibua_valor"),
        "total_icui": _decimal_str(calculado, "tot_valor_icui", "icui_valor"),
        "total_licor": _decimal_str(calculado, "tot_valor_licor", "licor_valor"),
        "total_cigarrillo": _decimal_str(
            calculado, "tot_valor_cigarrillo", "cigarrillo_valor"
        ),
        "gran_total": _decimal_str(calculado, "tot_gran_total"),
    }


def estimar_total_linea_venta(
    producto: Producto,
    cantidad: Decimal,
    precio_unitario: Decimal,
    tipo_documento: TipoDocumento | None,
    *,
    fecha_factura: date | None = None,
    descuento_porcentaje: Decimal | None = None,
    descuento_valor: Decimal | None = None,
) -> Decimal:
    subtotal = cantidad * precio_unitario
    calculado = _calcular_linea_venta_masiva(
        producto,
        cantidad,
        precio_unitario,
        tipo_documento,
        fecha_factura=fecha_factura,
        descuento_porcentaje=descuento_porcentaje,
        descuento_valor=descuento_valor,
    )
    if calculado is None:
        return subtotal
    total = calculado.get("tot_gran_total")
    if total is not None:
        return Decimal(str(total))
    return subtotal


def _parse_decimal_detalle_config(campo: str, valor) -> Decimal | None:
    if valor is None or valor == "":
        return None
    try:
        numero = Decimal(str(valor))
    except Exception as exc:
        raise FacturacionMasivaError(
            message=_("Valor numérico no válido."),
            field=campo,
            code="FMAS_034",
        ) from exc
    if numero < 0:
        raise FacturacionMasivaError(
            message=_("El valor no puede ser negativo."),
            field=campo,
            code="FMAS_034",
        )
    if numero == 0:
        return None
    return numero


def normalizar_detalle_producto_config(
    row: dict, tipo: TipoDocumento | None
) -> tuple[Decimal | None, Decimal | None, str]:
    pct: Decimal | None = None
    val: Decimal | None = None
    obs = ""
    if _permite_campo_detalle_tipo(tipo, "det_req_descuento_porcentaje"):
        pct = _parse_decimal_detalle_config(
            "descuento_porcentaje", row.get("descuento_porcentaje")
        )
        if pct is not None and pct > Decimal("100"):
            raise FacturacionMasivaError(
                message=_("El descuento porcentual no puede superar 100."),
                field="descuento_porcentaje",
                code="FMAS_034",
            )
    if _permite_campo_detalle_tipo(tipo, "det_req_descuento_dinero"):
        val = _parse_decimal_detalle_config(
            "descuento_valor", row.get("descuento_valor")
        )
    if pct and val:
        val = None
    if _permite_campo_detalle_tipo(tipo, "det_req_observacion"):
        obs = str(row.get("observacion") or "").strip()
        if len(obs) > LIMITE_OBSERVACIONES_DOCUMENTO_ITEM:
            limite = LIMITE_OBSERVACIONES_DOCUMENTO_ITEM
            raise FacturacionMasivaError(
                message=_(
                    "La observación del ítem no puede superar %(n)s caracteres."
                )
                % {"n": limite},
                field="observacion",
                code="FMAS_034",
            )
    return pct, val, obs


def detalle_tipo_documento_dict(tipo: TipoDocumento | None) -> dict[str, int] | None:
    if tipo is None:
        return None
    return {
        "det_req_descuento_porcentaje": int(tipo.det_req_descuento_porcentaje or 0),
        "det_req_descuento_dinero": int(tipo.det_req_descuento_dinero or 0),
        "det_req_observacion": int(tipo.det_req_observacion or 0),
    }


def validar_cantidad_config(cantidad) -> None:
    if cantidad is None or cantidad == "":
        return
    try:
        valor = Decimal(str(cantidad))
    except Exception as exc:
        raise FacturacionMasivaError(
            message=_("Cantidad no válida."),
            field="cantidad",
            code="FMAS_034",
        ) from exc
    if valor <= 0:
        raise FacturacionMasivaError(
            message=_("La cantidad debe ser mayor que cero."),
            field="cantidad",
            code="FMAS_034",
        )


def debe_pagar_tras_crear(tipo_documento: TipoDocumento) -> bool:
    return tipo_documento.cab_req_forma_pago in (
        CabReqFormaPagoChoices.SI_UNICO,
        CabReqFormaPagoChoices.SI_MULTIPLE,
    )


def resolver_forma_pago_id(tipo_documento: TipoDocumento) -> Optional[int]:
    try:
        pred = TipoDocumentoValorPredeterminado.objects.select_related(
            "forma_de_pago"
        ).get(tipo_documento=tipo_documento)
    except TipoDocumentoValorPredeterminado.DoesNotExist:
        return None
    if not pred.forma_de_pago_id:
        return None
    if FormaDePago.objects.filter(id=pred.forma_de_pago_id, activo=True).exists():
        return pred.forma_de_pago_id
    return None


def resolver_vendedor_id(tipo_documento: TipoDocumento) -> Optional[int]:
    if tipo_documento.cab_req_vendedor != CabReqTipoDocumentoChoices.SI_REQUERIDO:
        return None
    try:
        pred = TipoDocumentoValorPredeterminado.objects.select_related("vendedor").get(
            tipo_documento=tipo_documento
        )
    except TipoDocumentoValorPredeterminado.DoesNotExist:
        return None
    if not pred.vendedor_id:
        return None
    if Vendedores.objects.filter(id=pred.vendedor_id, activo=True).exists():
        return int(pred.vendedor_id)
    return None


def validar_requisitos_tipo_masiva(tipo: TipoDocumento) -> None:
    if tipo.cab_req_vendedor == CabReqTipoDocumentoChoices.SI_REQUERIDO:
        if not resolver_vendedor_id(tipo):
            raise FacturacionMasivaError(
                message=_("Falta vendedor predeterminado del tipo documento."),
                field="tipo_documento_id",
                code="FMAS_036",
            )


def _texto_parece_tecnico(texto: str) -> bool:
    t = texto.lower()
    patrones = (
        "atomic",
        "can't execute queries",
        "transactionmanagementerror",
        "integrityerror",
        "traceback",
        "django.db",
    )
    return any(p in t for p in patrones)


def _mensaje_desde_dict_api(cuerpo: dict) -> str:
    errores = cuerpo.get("errors") or []
    if errores and isinstance(errores[0], dict):
        item = errores[0]
        mensaje = str(item.get("message") or "").strip()
        solucion = str(item.get("solution") or "").strip()
        if mensaje and not _texto_parece_tecnico(mensaje):
            return mensaje
        if solucion:
            return solucion
    texto = str(cuerpo.get("message") or "").strip()
    if texto and not _texto_parece_tecnico(texto):
        return texto
    solucion = str(cuerpo.get("solution") or "").strip()
    if solucion:
        return solucion
    return ""


def mensaje_excepcion_proceso_fm(exc: Exception) -> str:
    """
    Texto legible para el detalle de ejecución (sin traza técnica).
    """
    from django.db.transaction import TransactionManagementError

    if isinstance(exc, TransactionManagementError):
        return _(
            "No se pudo completar la factura por un conflicto al guardar. "
            "Reintente; si persiste, contacte a soporte."
        )
    if isinstance(exc, FacturacionMasivaError):
        return str(exc.detail.get("message") or exc)
    if isinstance(exc, APIException):
        cuerpo = exc.detail
        if isinstance(cuerpo, dict):
            amigable = _mensaje_desde_dict_api(cuerpo)
            if amigable:
                return amigable
        if cuerpo and not _texto_parece_tecnico(str(cuerpo)):
            return str(cuerpo)
    return _("Error al generar la factura. Consulte soporte si persiste.")
