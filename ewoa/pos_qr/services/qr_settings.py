"""
Configuración de pedidos QR por empresa (tabla configuracion en BD tenant).
"""

from __future__ import annotations

from typing import Any

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.pos_qr.constants import (
    CONFIG_POS_QR_PAGO_OBLIGATORIO,
    CONFIG_POS_QR_PEDIDOS_HABILITADOS,
)
from ewoa.pos_qr.errors.errores_pasarela_wompi import (
    PasarelaWompiFormaPagoQrFaltanteError,
    PasarelaWompiNoListaError,
    PasarelaWompiPedidosQrDeshabilitadosError,
)
from ewoa.pos_qr.errors.errores_qr_order import (
    QrOrdersDisabledError,
    QrPedidosTipoDocumentoFaltanteError,
)

CONFIG_POS_TIPO_DOCUMENTO = "pos_tipo_documento"


def is_qr_orders_enabled() -> bool:
    """
    Indica si la empresa acepta pedidos desde el menú QR público.
    Por defecto True si no existe el registro (compatibilidad).
    """
    return ConfiguracionGeneral.get_bool(
        CONFIG_POS_QR_PEDIDOS_HABILITADOS,
        default=True,
    )


def is_qr_pago_obligatorio() -> bool:
    """
    HU-01: si True, los pedidos QR no llegan al Touch hasta pago confirmado.
    Por defecto False (flujo actual: pedir → touch → pagar después).
    """
    return ConfiguracionGeneral.get_bool(
        CONFIG_POS_QR_PAGO_OBLIGATORIO,
        default=False,
    )


def is_pasarela_wompi_lista() -> bool:
    """True si hay credenciales Wompi validadas en Portal Pagos."""
    from ewoa.pos_qr.services.pasarela_wompi_config_service import (
        PasarelaWompiConfigService,
    )

    return PasarelaWompiConfigService.is_lista_para_pago_qr()


def get_forma_pago_qr():
    """Forma de pago activa «QR» (preferir para_ventas=True)."""
    from ewoa.inventory.models.forma_pago import FormaDePago

    qs = FormaDePago.objects.filter(descripcion__iexact="QR", activo=True)
    forma = qs.filter(para_ventas=True).order_by("id").first()
    if forma is None:
        forma = qs.order_by("id").first()
    return forma


def existe_forma_pago_qr() -> bool:
    return get_forma_pago_qr() is not None


def puede_activar_pago_obligatorio_qr(
    *,
    pedidos_habilitados: bool | None = None,
) -> bool:
    pedidos = (
        pedidos_habilitados
        if pedidos_habilitados is not None
        else is_qr_orders_enabled()
    )
    return bool(pedidos and is_pasarela_wompi_lista() and existe_forma_pago_qr())


def valor_numerico_config_en_lote(
    configuraciones: list[dict[str, Any]], clave: str
) -> int | None:
    """Lee un entero del lote POST de configuración general, si viene en el payload."""
    for item in configuraciones:
        if item.get("configuracion") == clave and "valor_numero" in item:
            raw = item["valor_numero"]
            if raw is None:
                return None
            try:
                return int(raw)
            except (TypeError, ValueError):
                return None
    return None


def tiene_tipo_documento_para_pedidos_qr(
    *,
    tipo_documento_general: int | None = None,
) -> bool:
    """
    True si hay tipo de documento en config general POS o en alguna bodega activa.
    """
    if tipo_documento_general is None:
        tipo_documento_general = ConfiguracionGeneral.get_int(
            CONFIG_POS_TIPO_DOCUMENTO,
            default=None,
        )
    if tipo_documento_general and int(tipo_documento_general) > 0:
        return True

    from ewoa.pos.models.bodega_secciones import PosBodegaConfiguracion

    return PosBodegaConfiguracion.objects.filter(
        tipo_de_documento_id__isnull=False,
        bodega__activo=True,
    ).exists()


def validar_activacion_pedidos_qr(
    *,
    tipo_documento_general: int | None = None,
) -> None:
    """Requisito para activar pos_qr_pedidos_habilitados: tipo de documento POS."""
    if not tiene_tipo_documento_para_pedidos_qr(
        tipo_documento_general=tipo_documento_general
    ):
        raise QrPedidosTipoDocumentoFaltanteError()


def validar_activacion_pago_obligatorio_qr(
    *,
    pedidos_habilitados: bool | None = None,
    tipo_documento_general: int | None = None,
) -> None:
    """
    Requisitos para activar pos_qr_pago_obligatorio (medida de seguridad).
    Orden: pedidos QR → tipo documento → Wompi validado → forma de pago «QR».
    """
    pedidos = (
        pedidos_habilitados
        if pedidos_habilitados is not None
        else is_qr_orders_enabled()
    )
    if not pedidos:
        raise PasarelaWompiPedidosQrDeshabilitadosError()
    validar_activacion_pedidos_qr(tipo_documento_general=tipo_documento_general)
    if not is_pasarela_wompi_lista():
        raise PasarelaWompiNoListaError()
    if not existe_forma_pago_qr():
        raise PasarelaWompiFormaPagoQrFaltanteError()


def assert_pasarela_lista_si_pago_obligatorio() -> None:
    """HU-02: pago obligatorio requiere Wompi, pedidos QR y forma de pago «QR»."""
    if not is_qr_pago_obligatorio():
        return
    validar_activacion_pago_obligatorio_qr()


def assert_qr_orders_enabled(*, public: bool = False) -> None:
    """Lanza QrOrdersDisabledError si la recepción QR está desactivada."""
    if is_qr_orders_enabled():
        return
    raise QrOrdersDisabledError(public=public)


def valor_booleano_config_en_lote(
    configuraciones: list[dict[str, Any]], clave: str
) -> bool | None:
    """Lee un booleano del lote POST de configuración general, si viene en el payload."""
    for item in configuraciones:
        if item.get("configuracion") == clave and "valor_booleano" in item:
            return bool(item["valor_booleano"])
    return None


def esta_activando_config_booleana(
    clave: str,
    nuevo_valor: bool,
    *,
    default_si_ausente: bool = False,
    db_alias: str | None = None,
) -> bool:
    """
    True solo si el booleano pasa de inactivo a activo.

    Evita bloquear guardados masivos de configuración general cuando el valor
    ya estaba activo (p. ej. pedidos QR con default True sin fila en BD).
    """
    if not nuevo_valor:
        return False
    qs = ConfiguracionGeneral.objects
    if db_alias:
        qs = qs.using(db_alias)
    row = qs.filter(configuracion=clave).first()
    if row is None:
        return nuevo_valor and not default_si_ausente
    prev = row.valor_booleano
    if prev is None:
        return nuevo_valor and not default_si_ausente
    return nuevo_valor and not prev
