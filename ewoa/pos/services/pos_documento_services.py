"""
Servicio POS para actualizar cabecera de documento (tercero y/o vendedor).
"""

# pylint: disable=no-member,protected-access

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Exists, OuterRef

from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.errors.errores_documento import (
    DocumentoAnuladoError,
    DocumentoCreateError,
    DocumentoDatosNoCuadranError,
    DocumentoEnviadoDianError,
    DocumentoInvalidDataError,
    DocumentoNotFoundError,
    DocumentoPagadoError,
    DocumentoPagarPermissionError,
    DocumentoPermissionError,
    DocumentoRequiredFieldError,
    DocumentoUpdateError,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemSinItemsError
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoInactiveError,
    FormaPagoNotFoundError,
)
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoAuditoria,
    DocumentoElectronico,
    DocumentoItem,
    EstadoEdicionChoices,
    EstadoEnvioChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.serializers.documentos import (
    DocumentoItemReadSerializer,
    DocumentoReadSerializer,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_documento_pedido import (
    PosPedidoComandadoAdminRequiredError,
    PosPedidoElectronicoAdminRequiredError,
)
from ewoa.pos.errors.errores_seccion_mesa import (
    PosSeccionMesaEnUsoError,
    PosSeccionMesaError,
    PosSeccionMesaInactivaError,
    PosSeccionMesaNotFoundError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionMesa
from ewoa.pos.models.kds import PosKdsItemInfo
from ewoa.pos.services.comanda_impresion_incremental_service import (
    ComandaImpresionIncrementalService,
)
from ewoa.pos.utils.coercion import is_blank
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)

atomic_pos_user = atomic_tenant


class PosDocumentoService:
    """
    PUT /api/pos/documento/{id} — tercero y/o vendedor.
    """

    @staticmethod
    def _nombre_usuario_para_ws(user: Any) -> str:
        nombre = ""
        if callable(getattr(user, "get_full_name", None)):
            nombre = user.get_full_name() or ""
        if not str(nombre).strip():
            nombre = getattr(user, "username", "") or ""
        return nombre

    @staticmethod
    def _notificar_kds_refresco_documento(user: Any, documento: Documento) -> None:
        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id or documento is None:
            return
        from ewoa.core.services.notification_service import enviar_kds_comanda_empresa

        enviar_kds_comanda_empresa(
            empresa_id,
            documento_id=documento.id,
            prefijo=documento.prefijo or "",
            numero_documento=documento.numero_documento,
            items_nuevos_count=0,
            usuario_comando=PosDocumentoService._nombre_usuario_para_ws(user),
            documento_item_ids_nuevos=[],
        )

    @staticmethod
    def _notificar_kds_refresco_snapshot(
        user: Any,
        *,
        documento_id: int,
        prefijo: str,
        numero_documento: int,
    ) -> None:
        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id:
            return
        from ewoa.core.services.notification_service import enviar_kds_comanda_empresa

        enviar_kds_comanda_empresa(
            empresa_id,
            documento_id=documento_id,
            prefijo=prefijo or "",
            numero_documento=numero_documento,
            items_nuevos_count=0,
            usuario_comando=PosDocumentoService._nombre_usuario_para_ws(user),
            documento_item_ids_nuevos=[],
        )

    @staticmethod
    def _is_blank(value: Any) -> bool:
        return is_blank(value)

    @staticmethod
    def _parse_tercero_id(value: Any) -> int:
        if PosDocumentoService._is_blank(value):
            raise DocumentoRequiredFieldError(campo="tercero")
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise DocumentoInvalidDataError(
                mensaje="El tercero no es válido.",
                solucion="Indique un identificador numérico de tercero.",
                error_code="DOCINV_006",
            ) from exc
        if parsed <= 0:
            raise DocumentoInvalidDataError(
                mensaje="El tercero no es válido.",
                solucion="Indique un identificador de tercero mayor que cero.",
                error_code="DOCINV_006",
            )
        return parsed

    @staticmethod
    def _parse_vendedor_id(value: Any) -> int:
        if PosDocumentoService._is_blank(value):
            raise DocumentoRequiredFieldError(campo="vendedor")
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise DocumentoInvalidDataError(
                mensaje="El vendedor no es válido.",
                solucion="Indique un identificador numérico de vendedor.",
                error_code="DOCINV_006",
            ) from exc
        if parsed <= 0:
            raise DocumentoInvalidDataError(
                mensaje="El vendedor no es válido.",
                solucion="Indique un identificador de vendedor mayor que cero.",
                error_code="DOCINV_006",
            )
        return parsed

    @staticmethod
    def _parse_tipo_documento_id(value: Any) -> int:
        if PosDocumentoService._is_blank(value):
            raise DocumentoRequiredFieldError(campo="tipo_documento")
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise DocumentoInvalidDataError(
                mensaje="El tipo de documento no es válido.",
                solucion="Indique un identificador numérico de tipo de documento.",
                error_code="DOCINV_006",
            ) from exc
        if parsed <= 0:
            raise DocumentoInvalidDataError(
                mensaje="El tipo de documento no es válido.",
                solucion="Indique un identificador de tipo de documento mayor que cero.",
                error_code="DOCINV_006",
            )
        return parsed

    @staticmethod
    def _parse_bool_imprimir(value: Any) -> bool:
        """
        Convierte valores típicos (string/int/bool) a booleano.
        """
        if value is None:
            return False
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0

        value_str = str(value).strip().lower()
        return value_str in ("true", "t", "1", "si", "sí", "yes", "y", "on")

    @staticmethod
    def _parse_modo_imprimir_pago(value: Any) -> str:
        """Normaliza ``imprimir`` en pago POS.

        Valores permitidos:
        - ``factura``
        - ``comprobante-pago``
        - vacío/None (no imprimir)
        """
        if value is None:
            return ""

        raw = str(value).strip().lower()
        if not raw:
            return ""

        if raw in ("factura", "comprobante-pago"):
            return raw

        raise DocumentoInvalidDataError(
            mensaje="El campo imprimir no es válido.",
            solucion="Use imprimir=factura o imprimir=comprobante-pago.",
            error_code="DOCINV_006",
        )

    @staticmethod
    def _dv_desde_nit(nit: Any) -> tuple[str, str]:
        """Retorna (nit_base, dv).

        Soporta "123456789-0" y "1234567890".
        """
        if nit is None:
            return "", ""
        nit_str = str(nit).strip()
        if not nit_str:
            return "", ""

        if "-" in nit_str:
            base, dv = nit_str.split("-", 1)
            return base, dv

        # Asumimos que el último dígito es el DV si todo es numérico
        if nit_str.isdigit() and len(nit_str) >= 2:
            return nit_str[:-1], nit_str[-1]

        # Fallback: no se pudo inferir el DV
        return nit_str, ""

    @staticmethod
    def _porcentaje_promedio(items, campo_porcentaje: str, campo_valor: str) -> Decimal:
        """
        Porcentaje promedio ponderado por valor (similar a la lógica usada en
        DocumentoImpresionService para IVA/INC).
        """
        total_valor = Decimal("0")
        total_ponderado = Decimal("0")

        for item in items:
            valor = getattr(item, campo_valor, None) or 0
            porcentaje = getattr(item, campo_porcentaje, None) or 0
            valor_dec = Decimal(str(valor))
            porcentaje_dec = Decimal(str(porcentaje))

            if valor_dec > 0:
                total_valor += valor_dec
                total_ponderado += porcentaje_dec * valor_dec

        if total_valor <= 0:
            return Decimal("0.00")

        return (total_ponderado / total_valor).quantize(Decimal("0.01"))

    @staticmethod
    def _tarifa_promedio(items, campo_tarifa: str, campo_valor: str) -> Decimal:
        """Tarifa promedio ponderada por el valor total de la tarifa.

        Útil para IBUA/ICUI/LICOR/CIGARRILLO cuando se imprime la tarifa efectiva.
        """
        total_valor = Decimal("0")
        total_ponderado = Decimal("0")

        for item in items:
            valor = getattr(item, campo_valor, None) or 0
            tarifa = getattr(item, campo_tarifa, None) or 0
            valor_dec = Decimal(str(valor))
            tarifa_dec = Decimal(str(tarifa))

            if valor_dec > 0:
                total_valor += valor_dec
                total_ponderado += tarifa_dec * valor_dec

        if total_valor <= 0:
            return Decimal("0.00")

        return (total_ponderado / total_valor).quantize(Decimal("0.01"))

    @staticmethod
    def _build_precuenta_payload(documento: Documento, user: Any) -> dict:
        dummy_request = type("DummyRequest", (), {"user": user})()
        empresa_data = DocumentoImpresionService.get_datos_empresa(dummy_request)
        logo_base64, logo_mime_type = DocumentoImpresionService.get_logo_with_mime(
            dummy_request
        )

        empresa_nombre = empresa_data.get("razon_social") or "Oceanic"
        nit_empresa = empresa_data.get("nit") or ""
        nit_empresa_base, nit_empresa_dv = PosDocumentoService._dv_desde_nit(
            nit_empresa
        )
        nit_empresa_txt = (
            f"{nit_empresa_base}-{nit_empresa_dv}"
            if nit_empresa_base and nit_empresa_dv
            else str(nit_empresa).strip()
        )

        almacen_txt = "-"
        mesa_txt = "-"
        if documento.mesa_id and documento.mesa:
            mesa_txt = getattr(documento.mesa, "descripcion", None) or "-"
            seccion_bodega = getattr(documento.mesa, "seccion_bodega", None)
            bodega = getattr(seccion_bodega, "bodega", None) if seccion_bodega else None
            almacen_txt = getattr(bodega, "descripcion", None) or str(bodega) or "-"

        vendedor_txt = (
            getattr(getattr(documento, "vendedor", None), "nombre", None) or "-"
        )
        tipo_doc_txt = (
            getattr(getattr(documento, "tipo_de_documento", None), "codigo", None)
            or "-"
        )

        tercero = getattr(documento, "tercero", None)
        nit_cliente = getattr(tercero, "identificacion", None) or ""
        razon_social_cliente = getattr(tercero, "nombre_persona_o_empresa", None) or "-"
        nit_cliente_base, nit_cliente_dv = PosDocumentoService._dv_desde_nit(
            nit_cliente
        )

        fecha_txt = documento.fecha.strftime("%d/%m/%Y") if documento.fecha else "-"
        hora_txt = (
            documento.created_at.strftime("%H:%M:%S")
            if getattr(documento, "created_at", None)
            else "-"
        )

        items_qs = documento.documentos_items.select_related("producto").order_by(
            "numero_item"
        )
        items = list(items_qs)

        impuestos_incluidos_en_precio = (
            ConfiguracionGeneral.empresa_impuesto_incluido_en_precio()
        )

        from ewoa.pos.utils.propina_precuenta import (
            total_item_precuenta as _total_item_precuenta,
        )

        items_json: list[dict[str, Any]] = []
        total_unidades = Decimal("0")
        total_documento_precuenta = Decimal("0")
        for item in items:
            producto = getattr(item, "producto", None)
            cantidad_dec = getattr(item, "cantidad", Decimal("0")) or Decimal("0")
            precio_unit_dec = getattr(item, "precio_unitario", Decimal("0")) or Decimal(
                "0"
            )
            total_item_dec = _total_item_precuenta(
                item, impuestos_incluidos_en_precio=impuestos_incluidos_en_precio
            )
            descuento_porcentaje_dec = Decimal(
                str(getattr(item, "descuento_porcentaje", 0) or 0)
            )
            descuento_valor_dec = Decimal(str(getattr(item, "descuento_valor", 0) or 0))
            observaciones_item = getattr(item, "observaciones", None) or ""
            total_unidades += Decimal(str(cantidad_dec))
            total_documento_precuenta += total_item_dec
            items_json.append(
                {
                    "codigo": getattr(producto, "codigo", None) or "-",
                    "descripcion": getattr(producto, "descripcion", None) or "-",
                    "cantidad": float(cantidad_dec),
                    "precio_unitario": float(precio_unit_dec),
                    "total": float(total_item_dec),
                    "cantidad_fmt": formato_colombiano(cantidad_dec, decimales=0),
                    "precio_unitario_fmt": formato_colombiano(precio_unit_dec),
                    "total_fmt": formato_colombiano(total_item_dec),
                    "descuento_porcentaje": float(descuento_porcentaje_dec),
                    "descuento_valor": float(descuento_valor_dec),
                    "descuento_valor_fmt": formato_colombiano(descuento_valor_dec),
                    "observaciones": observaciones_item,
                }
            )

        total_valor_iva = getattr(documento, "tot_valor_iva", None) or Decimal("0")
        total_valor_inc = getattr(documento, "tot_valor_inc", None) or Decimal("0")
        total_valor_ibua = getattr(documento, "tot_valor_ibua", None) or Decimal("0")
        total_valor_icui = getattr(documento, "tot_valor_icui", None) or Decimal("0")
        total_valor_licor = getattr(documento, "tot_valor_licor", None) or Decimal("0")
        total_valor_cigarrillo = getattr(
            documento, "tot_valor_cigarrillo", None
        ) or Decimal("0")

        def _tarifas_impuesto_json(rows_raw):
            bloque = []
            for r in rows_raw:
                b, p, t = r["base"], r["porcentaje"], r["total"]
                p_dec = Decimal(str(p))
                bloque.append(
                    {
                        "base": float(b),
                        "porcentaje": float(p),
                        "valor": float(t),
                        "base_fmt": formato_colombiano(b),
                        "porcentaje_fmt": formato_colombiano(p_dec, decimales=2),
                        "valor_fmt": formato_colombiano(t),
                    }
                )
            return bloque

        iva_rows = DocumentoImpresionService._agrupar_impuesto_por_tarifa_desde_items(
            items,
            nombre="IVA",
            campo_porcentaje="impuesto_iva_porcentaje",
            campo_valor="tot_valor_iva",
        )
        inc_rows = DocumentoImpresionService._agrupar_impuesto_por_tarifa_desde_items(
            items,
            nombre="INC",
            campo_porcentaje="impuesto_inc_porcentaje",
            campo_valor="tot_valor_inc",
        )
        iva_por_tarifa = _tarifas_impuesto_json(iva_rows)
        inc_por_tarifa = _tarifas_impuesto_json(inc_rows)

        if iva_rows:
            base_iva = sum(Decimal(str(r["base"])) for r in iva_rows)
            porcentaje_iva = (
                Decimal(str(iva_rows[0]["porcentaje"])) if len(iva_rows) == 1 else None
            )
        else:
            base_iva = Decimal("0")
            porcentaje_iva = PosDocumentoService._porcentaje_promedio(
                items, "impuesto_iva_porcentaje", "tot_valor_iva"
            )
            if porcentaje_iva > 0:
                base_iva = total_valor_iva / (porcentaje_iva / Decimal("100"))

        if inc_rows:
            base_inc = sum(Decimal(str(r["base"])) for r in inc_rows)
            porcentaje_inc = (
                Decimal(str(inc_rows[0]["porcentaje"])) if len(inc_rows) == 1 else None
            )
        else:
            base_inc = Decimal("0")
            porcentaje_inc = PosDocumentoService._porcentaje_promedio(
                items, "impuesto_inc_porcentaje", "tot_valor_inc"
            )
            if porcentaje_inc > 0:
                base_inc = total_valor_inc / (porcentaje_inc / Decimal("100"))

        tarifa_ibua = PosDocumentoService._tarifa_promedio(
            items, "ibua_tarifa", "ibua_valor"
        )
        tarifa_icui = PosDocumentoService._tarifa_promedio(
            items, "icui_tarifa", "icui_valor"
        )
        tarifa_licor = PosDocumentoService._tarifa_promedio(
            items, "licor_tarifa", "licor_valor"
        )
        tarifa_cigarrillo = PosDocumentoService._tarifa_promedio(
            items, "cigarrillo_tarifa", "cigarrillo_valor"
        )

        total_documento = getattr(documento, "tot_gran_total", None) or Decimal("0")
        if impuestos_incluidos_en_precio and total_documento_precuenta > 0:
            total_documento = total_documento_precuenta
        total_descuentos = getattr(documento, "tot_descuento", None) or Decimal("0")
        try:
            subtotal_bruto = sum(
                (
                    Decimal(str(getattr(it, "cantidad", 0) or 0))
                    * Decimal(str(getattr(it, "precio_unitario", 0) or 0))
                )
                for it in items
            )
        except Exception:
            subtotal_bruto = total_documento + total_descuentos
        if subtotal_bruto <= 0:
            subtotal_bruto = total_documento + total_descuentos

        from ewoa.pos.utils.propina_precuenta import (
            resolver_propina_precuenta,
            texto_ley_propina_voluntaria,
            total_a_pagar_con_propina,
        )

        propina_info = resolver_propina_precuenta(
            documento, items=items, base=total_documento
        )
        propina_pct = propina_info["porcentaje"]
        propina_pct_dec = Decimal(str(propina_pct))
        propina_val = propina_info["valor"]
        propina_es_sugerida = bool(propina_info.get("es_sugerida", True))
        total_inc_propina = total_a_pagar_con_propina(
            documento, total_documento=total_documento, propina_val=propina_val
        )

        domicilio_val = Decimal("0")
        tipo_doc = getattr(documento, "tipo_de_documento", None)
        cab_req_domicilio = (
            int(getattr(tipo_doc, "cab_req_domicilio", 0) or 0) if tipo_doc else 0
        )
        cab_req_flete = (
            int(getattr(tipo_doc, "cab_req_flete", 0) or 0) if tipo_doc else 0
        )
        valor_flete_doc = Decimal(str(getattr(documento, "valor_flete", 0) or 0))
        if cab_req_domicilio in (
            CabReqTipoDocumentoChoices.SI_REQUERIDO,
            CabReqTipoDocumentoChoices.SI_OPCIONAL,
        ):
            domicilio_val = Decimal(
                str(ConfiguracionGeneral.get_int("pos_domicilio_valor", default=0) or 0)
            )

        tarifa_bolsa_val = ConfiguracionGeneral.get_int("tarifa_bolsa", default=0) or 0

        tercero = getattr(documento, "tercero", None)
        telefono_tercero = ""
        if tercero is not None:
            tel_obj = getattr(tercero, "telefonos_tercero", None)
            if tel_obj is not None:
                primero = tel_obj.first()
                if primero is not None:
                    telefono_tercero = (
                        getattr(primero, "telefono", None) or ""
                    ).strip()

        domicilio_nombre_def = (
            (getattr(documento, "domicilio_nombre", None) or "").strip()
            or (getattr(tercero, "nombre_persona_o_empresa", None) if tercero else None)
            or ""
        )
        domicilio_telefono_def = (
            (getattr(documento, "domicilio_telefono", None) or "").strip()
            or telefono_tercero
            or ""
        )
        domicilio_direccion_def = (
            (getattr(documento, "domicilio_direccion", None) or "").strip()
            or (getattr(tercero, "direccion", None) if tercero else None)
            or ""
        )

        return {
            "logo_base64": logo_base64,
            "logo_mime_type": logo_mime_type,
            "cabecera": {
                "empresa": empresa_nombre,
                "nit": nit_empresa_txt,
                "nit_etiqueta": empresa_data.get("nit_etiqueta") or "NIT",
                "almacen": almacen_txt,
                "vendedor": vendedor_txt,
                "mesa": mesa_txt,
                "tipo_documento": tipo_doc_txt,
                "prefijo": documento.prefijo,
                "numero": documento.numero_documento,
                "anulado": bool(documento.anulado),
                "fecha": fecha_txt,
                "hora": hora_txt,
            },
            "items": items_json,
            "resumen_items": {
                "cantidad_items": len(items_json),
                "total_unidades": float(total_unidades),
                "total_unidades_fmt": formato_colombiano(total_unidades, decimales=0),
            },
            "impuestos": {
                "iva_por_tarifa": iva_por_tarifa,
                "inc_por_tarifa": inc_por_tarifa,
                "iva": {
                    "base": float(base_iva),
                    "porcentaje": (
                        float(porcentaje_iva) if porcentaje_iva is not None else None
                    ),
                    "valor": float(total_valor_iva),
                    "base_fmt": formato_colombiano(base_iva),
                    "porcentaje_fmt": (
                        formato_colombiano(porcentaje_iva)
                        if porcentaje_iva is not None
                        else "—"
                    ),
                    "valor_fmt": formato_colombiano(total_valor_iva),
                },
                "inc": {
                    "base": float(base_inc),
                    "porcentaje": (
                        float(porcentaje_inc) if porcentaje_inc is not None else None
                    ),
                    "valor": float(total_valor_inc),
                    "base_fmt": formato_colombiano(base_inc),
                    "porcentaje_fmt": (
                        formato_colombiano(porcentaje_inc)
                        if porcentaje_inc is not None
                        else "—"
                    ),
                    "valor_fmt": formato_colombiano(total_valor_inc),
                },
                "ibua": {
                    "tarifa": float(tarifa_ibua),
                    "valor": float(total_valor_ibua),
                },
                "icui": {
                    "tarifa": float(tarifa_icui),
                    "valor": float(total_valor_icui),
                },
                "licor": {
                    "tarifa": float(tarifa_licor),
                    "valor": float(total_valor_licor),
                },
                "cigarrillo": {
                    "tarifa": float(tarifa_cigarrillo),
                    "valor": float(total_valor_cigarrillo),
                },
            },
            "totales": {
                "total_gravado": float(base_iva + base_inc),
                "subtotal_bruto": float(subtotal_bruto),
                "subtotal_bruto_fmt": formato_colombiano(subtotal_bruto),
                "total_documento": float(total_documento),
                "descuento": float(total_descuentos),
                "propina_porcentaje": float(propina_pct_dec),
                "propina_valor": float(propina_val),
                "propina_sugerida": propina_es_sugerida,
                "texto_ley_propina": (
                    texto_ley_propina_voluntaria(int(propina_pct))
                    if propina_es_sugerida and propina_val > 0
                    else ""
                ),
                "domicilio_valor": float(domicilio_val),
                "cab_req_domicilio": cab_req_domicilio,
                "domicilio_activo": bool(getattr(documento, "domicilio_activo", False)),
                "domicilio_monto_documento": float(
                    getattr(documento, "domicilio_monto", 0) or 0
                ),
                "domiciliario_id": getattr(documento, "domiciliario_id", None),
                "domicilio_nombre": domicilio_nombre_def,
                "domicilio_telefono": domicilio_telefono_def,
                "domicilio_direccion": domicilio_direccion_def,
                "domicilio_observacion": getattr(
                    documento, "domicilio_observacion", None
                )
                or "",
                "total_inc_propina": float(total_inc_propina),
                "total_documento_fmt": formato_colombiano(total_documento),
                "descuento_fmt": formato_colombiano(total_descuentos),
                "propina_valor_fmt": formato_colombiano(propina_val),
                "domicilio_valor_fmt": formato_colombiano(domicilio_val),
                "total_inc_propina_fmt": formato_colombiano(total_inc_propina),
                "tarifa_bolsa": tarifa_bolsa_val,
                "bolsas_cantidad": getattr(documento, "cantidad_de_bolsas", 0) or 0,
                "bolsas_valor": float(getattr(documento, "valor_total_bolsas", 0) or 0),
                "cab_req_flete": cab_req_flete,
                "valor_flete": float(valor_flete_doc),
                "valor_flete_fmt": formato_colombiano(valor_flete_doc),
            },
            "cliente": {
                "nombre": razon_social_cliente,
                "nit": (
                    f"{nit_cliente_base}-{nit_cliente_dv}"
                    if nit_cliente_base and nit_cliente_dv
                    else str(nit_cliente).strip() or "-"
                ),
            },
            "footer": (
                f"{nit_cliente_base}-{nit_cliente_dv} - {razon_social_cliente}"
                if nit_cliente_base and nit_cliente_base != "222222222"
                else ""
            ),
        }

    @staticmethod
    def retrieve_documento_pos(user: Any, documento_id: Any) -> dict:
        """
        GET /api/pos/documento/{id} — Retorna documento con sus ítems.
        """
        DocumentoService.validate_permissions(user, "read")
        doc_pk = PosDocumentoService._parse_documento_id_or_not_found(documento_id)
        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=doc_pk
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        items = (
            documento.documentos_items.select_related(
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
            .all()
            .order_by("numero_item")
        )
        doc_data = DocumentoReadSerializer(documento).data
        items_data = DocumentoItemReadSerializer(items, many=True).data
        impresos = ComandaImpresionIncrementalService.item_ids_con_cantidad_impresa(
            doc_pk
        )
        if impresos:
            for row in items_data:
                if row.get("id") in impresos:
                    row["comandado"] = True
        doc_data["items"] = items_data
        return {"message": "OK", "data": doc_data}

    @staticmethod
    @atomic_tenant
    def update_documento_cabecera_pos(user, documento_id: Any, data: dict) -> dict:
        DocumentoService.validate_permissions(user, "update")

        try:
            doc_pk = int(documento_id)
        except (TypeError, ValueError) as exc:
            raise DocumentoNotFoundError() from exc

        # Si el cliente envía la key con valor en blanco, se debe reportar el
        # error del campo requerido (no el error genérico de "debe enviar...").
        want_tercero = "tercero" in data
        want_vendedor = "vendedor" in data
        want_tipo = "tipo_documento" in data or "tipo_de_documento" in data

        if not want_tercero and not want_vendedor and not want_tipo:
            raise DocumentoInvalidDataError(
                mensaje="Debe enviar al menos tercero, vendedor o tipo de documento.",
                solucion=(
                    "Indique tercero, vendedor y/o tipo de documento "
                    "en el cuerpo de la petición."
                ),
                error_code="DOCINV_004",
            )

        nuevo_tercero: Tercero | None = None
        nuevo_vendedor: Vendedores | None = None
        nuevo_tipo = None

        tercero_id = (
            PosDocumentoService._parse_tercero_id(data.get("tercero"))
            if want_tercero
            else None
        )
        vendedor_id = (
            PosDocumentoService._parse_vendedor_id(data.get("vendedor"))
            if want_vendedor
            else None
        )
        tipo_documento_id = (
            PosDocumentoService._parse_tipo_documento_id(
                data.get("tipo_documento", data.get("tipo_de_documento"))
            )
            if want_tipo
            else None
        )

        try:
            # Evitar JOINs con relaciones nullable bajo FOR UPDATE (PostgreSQL lanza
            # NotSupportedError). Bloqueamos solo la fila principal del documento.
            documento = Documento.objects.select_for_update(of=("self",)).get(id=doc_pk)
        except Documento.DoesNotExist as exc:
            raise DocumentoNotFoundError() from exc

        if documento.es_pagado():
            raise DocumentoInvalidDataError(
                mensaje="Documento pagado.",
                solucion="No se puede modificar la cabecera de un documento pagado.",
                error_code="DOCINV_012",
            )

        # Reutilizar validaciones centrales de "editar" (periodo, tipo activo,
        # anulado, etc.) para mantener consistencia con otros flujos.
        DocumentoService._validar_documento_editable(documento)

        old_tipo_id = documento.tipo_de_documento_id
        tipo_documento = documento.tipo_de_documento
        cambia_tipo = False

        if want_tipo and tipo_documento_id != old_tipo_id:
            nuevo_tipo = DocumentoService.validate_tipo_documento(tipo_documento_id)
            if nuevo_tipo.clase_documento != tipo_documento.clase_documento:
                raise DocumentoInvalidDataError(
                    mensaje="El tipo de documento no es compatible.",
                    solucion=(
                        "Seleccione un tipo de documento de la misma clase "
                        "que el documento actual."
                    ),
                    error_code="DOCINV_006",
                )
            tipo_documento = nuevo_tipo
            cambia_tipo = True

        if want_tercero:
            try:
                tercero = Tercero.objects.select_related("tipo_identificacion").get(
                    id=tercero_id
                )
            except Tercero.DoesNotExist as exc:
                raise DocumentoCreateError(
                    mensaje="El tercero no existe.",
                    solucion="Verificar que el tercero esté registrado.",
                ) from exc

            if not tercero.activo:
                raise DocumentoCreateError(
                    mensaje="El tercero debe estar activo.",
                    solucion="Seleccionar un tercero activo.",
                )

            DocumentoService.validate_tercero(tercero_id, tipo_documento)
            DocumentoService.validate_documento_externo(
                documento.documento_externo,
                tercero_id,
                tipo_documento,
                exclude_id=documento.id,
                exigir_obligatorio=False,
            )
            nuevo_tercero = tercero

        if want_vendedor:
            try:
                vendedor = Vendedores.objects.only("id", "activo", "nombre").get(
                    id=vendedor_id
                )
            except Vendedores.DoesNotExist as exc:
                raise DocumentoCreateError(
                    mensaje="El vendedor no existe.",
                    solucion="Verificar que el vendedor esté registrado.",
                ) from exc

            if not vendedor.activo:
                raise DocumentoCreateError(
                    mensaje="El vendedor debe estar activo.",
                    solucion="Seleccionar un vendedor activo.",
                )

            DocumentoService.validate_vendedor(vendedor_id, tipo_documento)
            nuevo_vendedor = vendedor
        elif cambia_tipo and documento.vendedor_id:
            DocumentoService.validate_vendedor(documento.vendedor_id, tipo_documento)

        if cambia_tipo and documento.tercero_id and not want_tercero:
            DocumentoService.validate_tercero(documento.tercero_id, tipo_documento)
            DocumentoService.validate_documento_externo(
                documento.documento_externo,
                documento.tercero_id,
                tipo_documento,
                exclude_id=documento.id,
                exigir_obligatorio=False,
            )

        old_t_id = documento.tercero_id
        old_v_id = documento.vendedor_id
        new_t_id = tercero_id if want_tercero else old_t_id
        new_v_id = vendedor_id if want_vendedor else old_v_id

        old_tercero_fk = documento.tercero
        old_vendedor_fk = documento.vendedor
        old_tipo_fk = documento.tipo_de_documento

        update_fields: list[str] = []
        if cambia_tipo and tipo_documento_id is not None:
            documento.tipo_de_documento_id = tipo_documento_id
            update_fields.append("tipo_de_documento")
        if want_tercero and new_t_id != old_t_id:
            documento.tercero_id = new_t_id
            update_fields.append("tercero")
        if want_vendedor and new_v_id != old_v_id:
            documento.vendedor_id = new_v_id
            update_fields.append("vendedor")

        if not update_fields:
            return {
                "message": "Documento modificado exitosamente",
                "data": DocumentoReadSerializer(documento).data,
            }

        documento.save(update_fields=update_fields)
        if cambia_tipo:
            DocumentoService.asignar_resolucion_si_falta(documento)
        if cambia_tipo and nuevo_tipo is not None:
            documento.tipo_de_documento = nuevo_tipo
        if want_tercero and new_t_id != old_t_id and nuevo_tercero is not None:
            documento.tercero = nuevo_tercero
        if want_vendedor and new_v_id != old_v_id and nuevo_vendedor is not None:
            documento.vendedor = nuevo_vendedor

        datos_ant: dict[str, Any] = {}
        datos_nue: dict[str, Any] = {}
        if cambia_tipo and tipo_documento_id is not None:
            datos_ant["tipo_documento_id"] = old_tipo_id
            datos_ant["tipo_documento_desc"] = (
                old_tipo_fk.descripcion if old_tipo_fk else None
            )
            datos_nue["tipo_documento_id"] = tipo_documento_id
            datos_nue["tipo_documento_desc"] = (
                nuevo_tipo.descripcion if nuevo_tipo else None
            )
        if want_tercero and new_t_id != old_t_id:
            datos_ant["tercero_id"] = old_t_id
            datos_ant["tercero_desc"] = (
                old_tercero_fk.nombre_persona_o_empresa if old_tercero_fk else None
            )
            datos_ant["tercero_nit"] = (
                old_tercero_fk.identificacion if old_tercero_fk else None
            )
            datos_nue["tercero_id"] = documento.tercero_id
            datos_nue["tercero_desc"] = (
                nuevo_tercero.nombre_persona_o_empresa if nuevo_tercero else None
            )
            datos_nue["tercero_nit"] = (
                nuevo_tercero.identificacion if nuevo_tercero else None
            )

        if want_vendedor and new_v_id != old_v_id:
            datos_ant["vendedor_id"] = old_v_id
            datos_ant["vendedor_desc"] = (
                old_vendedor_fk.nombre if old_vendedor_fk else None
            )
            datos_nue["vendedor_id"] = documento.vendedor_id
            datos_nue["vendedor_desc"] = (
                nuevo_vendedor.nombre if nuevo_vendedor else None
            )

        DocumentoAuditoria.objects.create(
            documento=documento,
            documento_item=None,
            usuario=user if getattr(user, "is_authenticated", False) else None,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
            motivo="Cambio de cabecera POS (tercero/vendedor/tipo documento)",
            datos_anteriores=datos_ant,
            datos_nuevos=datos_nue,
        )

        return {
            "message": "Documento modificado exitosamente",
            "data": DocumentoReadSerializer(documento).data,
        }

    @staticmethod
    def update_documento_tercero(user, documento_id: Any, data: dict) -> dict:
        """
        Compatibilidad con llamadas que solo actualizan tercero.
        """
        return PosDocumentoService.update_documento_cabecera_pos(
            user, documento_id, data
        )

    @staticmethod
    def _documento_esta_comandado(doc_pk: int) -> bool:
        from ewoa.pos.models.kds import PosKdsItemEliminado, PosKdsItemInfo

        return (
            PosKdsItemInfo.objects.filter(
                documento_item__documento_id=doc_pk,
            ).exists()
            or PosKdsItemEliminado.objects.filter(documento_id=doc_pk).exists()
            or bool(
                ComandaImpresionIncrementalService.item_ids_con_cantidad_impresa(doc_pk)
            )
        )

    @staticmethod
    def _documento_enviado_dian(documento: Documento) -> bool:
        if not documento.es_documento_electronico():
            return False
        return DocumentoElectronico.objects.filter(
            documento=documento,
            estado_envio=EstadoEnvioChoices.ENVIADO,
        ).exists()

    @staticmethod
    def _esperar_dian_antes_imprimir_factura_si_aplica(
        user: Any, documento_id: int, modo_imprimir: str
    ) -> bool:
        """Espera CUFE/QR (máx.

        settings). True si listo para tirilla con datos DIAN.
        """
        from django.db import connection

        from ewoa.inventory.services.documento_services import DocumentoService

        tenant_alias = connection.alias
        using_db = None if tenant_alias == "default" else tenant_alias
        return DocumentoService._esperar_dian_antes_imprimir_factura_si_aplica(
            documento_id, modo_imprimir, using_db=using_db
        )

    @staticmethod
    def _notificar_kds_documento_anulado(
        user: Any,
        *,
        documento_id: int,
        prefijo: str,
        numero_documento: int,
    ) -> None:
        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id:
            return
        usuario_txt = PosDocumentoService._nombre_usuario_para_ws(user)
        from ewoa.core.services.notification_service import (
            enviar_kds_documento_anulado_empresa,
        )

        transaction.on_commit(
            lambda: enviar_kds_documento_anulado_empresa(
                empresa_id,
                documento_id=documento_id,
                prefijo=prefijo,
                numero_documento=numero_documento,
                usuario=usuario_txt,
            )
        )

    @staticmethod
    def _cerrar_o_eliminar_documento_pos(
        user,
        documento_id: Any,
        *,
        motivo: str,
        via_delete: bool,
    ) -> dict:
        """Cierra mesa / elimina pedido POS.

        - Pedido comandado o documento electrónico (no enviado a DIAN):
          eliminación física (consecutivo intermedio) solo para Administrador.
        - Sin ítems (cerrar mesa vacía): eliminación física.
        - Documento electrónico enviado a DIAN: bloqueado.
        - Resto: anulación estándar.
        """
        try:
            doc_pk = int(documento_id)
        except (TypeError, ValueError) as exc:
            raise DocumentoNotFoundError() from exc

        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=doc_pk
            )
        except Documento.DoesNotExist as exc:
            raise DocumentoNotFoundError() from exc

        esta_comandado = PosDocumentoService._documento_esta_comandado(doc_pk)
        tiene_items = DocumentoItem.objects.filter(documento_id=doc_pk).exists()
        es_electronico = documento.es_documento_electronico()
        enviado_dian = PosDocumentoService._documento_enviado_dian(documento)
        es_admin = DocumentoService._usuario_es_administrador(user)

        prefijo_kds = str(documento.prefijo or "")
        numero_kds = int(documento.numero_documento or 0)
        datos_ant = {"anulado": documento.anulado}

        if enviado_dian:
            raise DocumentoEnviadoDianError()

        # Pedidos comandados: solo administrador.
        if esta_comandado and not es_admin:
            raise PosPedidoComandadoAdminRequiredError()

        # Electrónicos no enviados a DIAN: no se pueden anular → DELETE físico (admin).
        # Pedidos comandados: DELETE físico para respetar consecutivo intermedio.
        # Sin ítems: DELETE físico (mesa vacía / documento fantasma).
        usar_eliminacion_fisica = es_electronico or esta_comandado or not tiene_items

        if usar_eliminacion_fisica:
            if es_electronico and not es_admin:
                raise PosPedidoElectronicoAdminRequiredError()

            result = DocumentoService.delete_documento(user, doc_pk)

            if esta_comandado:
                PosDocumentoService._notificar_kds_documento_anulado(
                    user,
                    documento_id=doc_pk,
                    prefijo=prefijo_kds,
                    numero_documento=numero_kds,
                )

            data = result.get("data")
            if isinstance(data, list) and data:
                payload = data[0]
            else:
                payload = {"id": doc_pk, "eliminado": True}

            return {
                "message": result.get("message", "Documento eliminado exitosamente"),
                "data": payload,
            }

        result = DocumentoService.anular_documento(user, doc_pk)

        documento = Documento.objects.get(id=doc_pk)
        DocumentoAuditoria.objects.create(
            documento=documento,
            documento_item=None,
            usuario=user if getattr(user, "is_authenticated", False) else None,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
            motivo=motivo,
            datos_anteriores=datos_ant,
            datos_nuevos={"anulado": True},
        )

        data = result.get("data")
        if isinstance(data, list) and data:
            payload = data[0]
        else:
            payload = DocumentoReadSerializer(documento).data

        mensaje = (
            "Documento eliminado exitosamente"
            if via_delete
            else result.get("message", "Documento anulado exitosamente")
        )
        return {"message": mensaje, "data": payload}

    @staticmethod
    @atomic_tenant
    def anular_documento_pos(user, documento_id: Any) -> dict:
        """
        POST /api/pos/documento/{id}/anular Cierra mesa / anula o elimina el pedido
        según reglas de comanda y DIAN.
        """
        return PosDocumentoService._cerrar_o_eliminar_documento_pos(
            user,
            documento_id,
            motivo="Anulación documento POS",
            via_delete=False,
        )

    @staticmethod
    @atomic_tenant
    def eliminar_documento_pos(user, documento_id: Any, motivo: Any = None) -> dict:
        """
        DELETE /api/pos/documento/{id}/ Misma operación funcional que anular/cerrar
        mesa.
        """
        motivo_txt = (
            str(motivo).strip() if motivo is not None else ""
        ) or "Eliminación documento POS (DELETE)"
        return PosDocumentoService._cerrar_o_eliminar_documento_pos(
            user,
            documento_id,
            motivo=motivo_txt,
            via_delete=True,
        )

    @staticmethod
    @atomic_tenant
    def _marcar_precuenta_impresa(documento: Documento, user: Any) -> None:
        datos_ant = {"precuenta_generada": documento.precuenta_generada}
        documento.precuenta_generada = True
        documento.save(update_fields=["precuenta_generada"])

        DocumentoAuditoria.objects.create(
            documento=documento,
            documento_item=None,
            usuario=user if getattr(user, "is_authenticated", False) else None,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
            motivo="Imprime precuenta",
            datos_anteriores=datos_ant,
            datos_nuevos={"precuenta_generada": True},
        )

    @staticmethod
    @atomic_tenant
    def generar_precuenta_pos(user: Any, documento_id: Any, imprimir: Any = None):
        """GET /api/pos/documento/{id}/precuenta.

        - Si `imprimir` es false: devuelve JSON estructurado para front.
        - Si `imprimir` es true: registra audit y devuelve PDF de precuenta.
        """
        DocumentoService.validate_permissions(user, "update")

        try:
            doc_pk = int(documento_id)
        except (TypeError, ValueError) as exc:
            raise DocumentoNotFoundError() from exc

        imprimir_bool = PosDocumentoService._parse_bool_imprimir(imprimir)

        try:
            qs = Documento.objects.select_related(
                "tipo_de_documento",
                "tercero",
                "domiciliario",
                "vendedor",
                "mesa",
                "mesa__seccion_bodega",
                "mesa__seccion_bodega__bodega",
            ).prefetch_related("tercero__telefonos_tercero")
            if imprimir_bool:
                qs = qs.select_for_update(of=("self",))
            documento = qs.get(id=doc_pk)
        except Documento.DoesNotExist as exc:
            raise DocumentoNotFoundError() from exc

        if imprimir_bool:
            PosDocumentoService._marcar_precuenta_impresa(documento, user)

        payload = PosDocumentoService._build_precuenta_payload(documento, user)

        if not imprimir_bool:
            return {
                "message": "Precuenta generada exitosamente",
                "data": payload,
            }

        request_pdf = type(
            "PrecuentaPdfRequest",
            (),
            {"user": user, "GET": {"formato": "precuenta_pdf"}},
        )()
        return DocumentoImpresionService.imprimir_documento(
            documento.id,
            request_pdf,
        )

    @staticmethod
    @atomic_tenant
    def _pagar_documento_pos_commit(
        user: Any,
        doc_pk: int,
        data: dict,
        data_pago: dict,
        request: Any,
    ) -> tuple[dict, bool, list]:
        """
        Pago + envío FE; debe hacer commit antes del poll DIAN y el callback.
        """
        cantidad_de_bolsas = data.get("cantidad_de_bolsas")
        if cantidad_de_bolsas is not None:
            try:
                bolsas_int = int(cantidad_de_bolsas)
            except (TypeError, ValueError):
                bolsas_int = 0
            DocumentoService.registrar_bolsas(user, doc_pk, bolsas_int)

        valor_flete = data.get("valor_flete")
        if valor_flete is not None:
            DocumentoService.registrar_flete(user, doc_pk, valor_flete)

        result = DocumentoService.pagar_documento(
            user,
            doc_pk,
            data_pago,
            request=request,
            postergar_erp_pyme_hasta_vista=True,
        )
        fecha_actualizada = bool(
            (result.get("data") or {}).get("fecha_actualizada_envio_electronico")
        )

        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=doc_pk
            )
            DocumentoAuditoria.objects.create(
                documento=documento,
                documento_item=None,
                usuario=user if getattr(user, "is_authenticated", False) else None,
                accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
                motivo="Paga documento POS",
                datos_anteriores={"estado_pago": "SIN_PAGAR"},
                datos_nuevos={"estado_pago": "PAGADO", "pagos": data.get("pagos", [])},
            )
        except Documento.DoesNotExist:
            pass

        pagos_out = []
        for pago in data.get("pagos", []):
            valor_pago = Decimal(str(pago.get("valor_pago", 0)))
            propina = Decimal(str(pago.get("propina", 0) or 0))
            valor_recibido = pago.get("valor_recibido")
            valor_recibido_dec = (
                Decimal(str(valor_recibido)) if valor_recibido is not None else None
            )
            valor_cambio = pago.get("valor_cambio")
            if valor_cambio is None and valor_recibido_dec is not None:
                cambio_calc = valor_recibido_dec - valor_pago - propina
                valor_cambio = float(cambio_calc if cambio_calc > 0 else Decimal("0"))

            pagos_out.append(
                {
                    "forma_pago": int(pago.get("forma_pago")),
                    "valor_pago": float(valor_pago),
                    "valor_recibido": (
                        float(valor_recibido_dec)
                        if valor_recibido_dec is not None
                        else None
                    ),
                    "valor_cambio": valor_cambio,
                    "propina": float(propina),
                }
            )
        return result, fecha_actualizada, pagos_out

    @staticmethod
    def pagar_documento_pos(user: Any, documento_id: Any, data: dict, request=None):
        """POST /api/pos/documento/{id}/pagar.

        - Registra bolsas si se incluyen en el payload (atómico con el pago).
        - Reutiliza validaciones existentes de DocumentoService.pagar_documento.
        - Registra auditoría POS.
        - ``imprimir`` opcional: ``factura`` | ``comprobante-pago``.
        - Respuesta ajustada al contrato POS.
        """
        try:
            doc_pk = int(documento_id)
        except (TypeError, ValueError) as exc:
            raise DocumentoNotFoundError() from exc

        # Aceptar "documento" opcional en body y validar consistencia
        body_doc = data.get("documento")
        if body_doc is not None:
            try:
                body_doc_int = int(body_doc)
            except (TypeError, ValueError) as exc:
                raise DocumentoInvalidDataError(
                    mensaje="El campo documento no es válido.",
                    solucion="Indique un identificador numérico de documento.",
                    error_code="DOCINV_006",
                ) from exc
            if body_doc_int != doc_pk:
                raise DocumentoInvalidDataError(
                    mensaje="El documento del body no coincide con la URL.",
                    solucion="Use el mismo id en la URL y en el campo documento.",
                    error_code="DOCINV_006",
                )

        # Normalizar modo de impresión POS y evitar que choque con el serializer base
        modo_imprimir = PosDocumentoService._parse_modo_imprimir_pago(
            data.get("imprimir")
        )
        data_pago = dict(data)
        data_pago.pop("imprimir", None)

        # Domicilio nuevo (datos en documento) puede venir top-level o en data["domicilio"]
        # Si viene top-level keys, normalizar a objeto domicilio para pagar_documento.
        data_pago = dict(data_pago)
        domicilio_payload = data_pago.get("domicilio")
        if domicilio_payload is None and any(
            k in data
            for k in (
                "domicilio_activo",
                "domicilio_monto",
                "domiciliario_id",
                "domicilio_nombre",
            )
        ):
            domicilio_payload = {
                "activo": bool(data.get("domicilio_activo", False)),
                "nombre": data.get("domicilio_nombre") or "",
                "telefono": data.get("domicilio_telefono") or "",
                "direccion": data.get("domicilio_direccion") or "",
                "observacion": data.get("domicilio_observacion") or "",
                "domiciliario_id": data.get("domiciliario_id"),
                "monto": data.get("domicilio_monto") or 0,
            }
            data_pago["domicilio"] = domicilio_payload

        result, fecha_actualizada, pagos_out = (
            PosDocumentoService._pagar_documento_pos_commit(
                user, doc_pk, data, data_pago, request
            )
        )

        dian_listo_para_imprimir = (
            DocumentoService.esperar_dian_tras_pago_si_factura_electronica(doc_pk)
        )
        if modo_imprimir:
            DocumentoService._persistir_preferencia_imprimir_modo_pago_pos(
                user, modo_imprimir
            )
            try:
                if modo_imprimir == "factura":
                    from ewoa.pos.services.documento_factura_impresion_printnode_service import (
                        DocumentoFacturaImpresionPrintnodeService,
                    )

                    DocumentoFacturaImpresionPrintnodeService.ejecutar_si_impresora(
                        user, doc_pk
                    )
                elif modo_imprimir == "comprobante-pago":
                    from ewoa.pos.services.documento_comprobante_pago_impresion_printnode_service import (
                        DocumentoComprobantePagoImpresionPrintnodeService,
                    )

                    DocumentoComprobantePagoImpresionPrintnodeService.ejecutar_si_impresora(
                        user, doc_pk
                    )
            except Exception as exc:
                logger.warning(
                    "Pago POS con imprimir=%s: no se pudo enviar tirilla ESC/POS "
                    "a PrintNode (documento_id=%s): %s",
                    modo_imprimir,
                    doc_pk,
                    exc,
                )

            formato_pdf = (
                "tirilla_pdf" if modo_imprimir == "factura" else "comprobante_pago_pdf"
            )
            request_pdf = type(
                "PagarPdfRequest",
                (),
                {"user": user, "GET": {"formato": formato_pdf}},
            )()
            response = DocumentoImpresionService.imprimir_documento(doc_pk, request_pdf)
            if modo_imprimir == "factura" and not dian_listo_para_imprimir:
                from ewoa.inventory.constants.documento_constants import (
                    HEADER_POS_IMPRIMIR_DIAN_DESDE_HISTORIAL,
                )

                response[HEADER_POS_IMPRIMIR_DIAN_DESDE_HISTORIAL] = "1"
            if fecha_actualizada:
                from ewoa.inventory.constants.documento_constants import (
                    HEADER_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO,
                )

                response[HEADER_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO] = "1"
            milestone = (result.get("data") or {}).get("milestone") or {}
            if milestone.get("first_sale"):
                from ewoa.inventory.constants.documento_constants import (
                    HEADER_MILESTONE_PRIMERA_VENTA,
                )

                response[HEADER_MILESTONE_PRIMERA_VENTA] = "1"
            racha = (result.get("data") or {}).get("racha_ventas") or {}
            if racha.get("completada_reciente"):
                from ewoa.inventory.constants.documento_constants import (
                    HEADER_RACHA_VENTAS_COMPLETADA,
                )

                response[HEADER_RACHA_VENTAS_COMPLETADA] = "1"
            erp_pyme = DocumentoService.enviar_erp_pyme_inventario_tras_pago_por_id(
                user, doc_pk
            )
            result.setdefault("data", {})["erp_pyme"] = erp_pyme
            if erp_pyme is not None:
                import json

                from ewoa.inventory.constants.documento_constants import HEADER_ERP_PYME

                response[HEADER_ERP_PYME] = json.dumps(erp_pyme)
            return response

        data_out = {
            "documento": doc_pk,
            "pagos": pagos_out,
            "fecha_actualizada_envio_electronico": fecha_actualizada,
        }
        erp_pyme = DocumentoService.enviar_erp_pyme_inventario_tras_pago_por_id(
            user, doc_pk
        )
        result.setdefault("data", {})["erp_pyme"] = erp_pyme
        if erp_pyme is not None:
            data_out["erp_pyme"] = erp_pyme
        milestone = (result.get("data") or {}).get("milestone")
        if milestone:
            data_out["milestone"] = milestone
        racha = (result.get("data") or {}).get("racha_ventas")
        if racha:
            data_out["racha_ventas"] = racha
        if fecha_actualizada:
            from ewoa.inventory.constants.documento_constants import (
                MENSAJE_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO,
            )

            data_out["aviso_fecha_envio_electronico"] = (
                MENSAJE_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO
            )
        return {
            "message": result.get("message", "Documento pagado exitosamente"),
            "data": data_out,
        }

    @staticmethod
    def imprimir_documento_pos(user: Any, documento_id: Any, formato: Any = None):
        """
        GET /api/pos/documento/{id}/imprimir Genera PDF de impresión POS (tirilla)
        reutilizando el flujo de impresión actual.
        """
        DocumentoService.validate_permissions(user, "read")

        try:
            doc_pk = int(documento_id)
        except (TypeError, ValueError) as exc:
            raise DocumentoNotFoundError() from exc

        formato_normalizado = (
            str(formato).strip().lower() if formato is not None else ""
        )
        if not formato_normalizado:
            formato_normalizado = ConfiguracionGeneral.pos_formato_impresion_documento()

        if formato_normalizado not in (
            "carta",
            "tirilla_pdf",
            "tirilla_impresora",
        ):
            raise DocumentoInvalidDataError(
                mensaje="Formato de impresión POS no válido.",
                solucion=(
                    "Use formato=carta, formato=tirilla_pdf o "
                    "formato=tirilla_impresora."
                ),
                error_code="DOCINV_006",
            )

        request_pdf = type(
            "PosImprimirRequest",
            (),
            {"user": user, "GET": {"formato": formato_normalizado}},
        )()
        return DocumentoImpresionService.imprimir_documento(doc_pk, request_pdf)

    @staticmethod
    def imprimir_comprobante_pago_pos(user: Any, documento_id: Any) -> Any:
        """
        GET /api/pos/documento/{id}/imprimir-comprobante-pago/ Mismo PDF que al pagar
        con ``imprimir=comprobante-pago`` (reimpresión o flujo por URL).
        """
        DocumentoService.validate_permissions(user, "read")

        try:
            doc_pk = int(documento_id)
        except (TypeError, ValueError) as exc:
            raise DocumentoNotFoundError() from exc

        request_pdf = type(
            "PosComprobantePagoPdfRequest",
            (),
            {"user": user, "GET": {"formato": "comprobante_pago_pdf"}},
        )()
        return DocumentoImpresionService.imprimir_documento(doc_pk, request_pdf)

    @staticmethod
    def _renumerar_items_documento(documento_id: int) -> None:
        items = list(
            DocumentoItem.objects.filter(documento_id=documento_id).order_by(
                "numero_item", "id"
            )
        )
        for idx, item in enumerate(items, start=1):
            item.numero_item = idx
        if items:
            DocumentoItem.objects.bulk_update(items, ["numero_item"])

    @staticmethod
    def _registrar_documento_electronico_division_desde_origen(
        documento_nuevo: Documento,
        documento_origen: Documento,
    ) -> None:
        """Al dividir mesa, el documento hijo se crea con ORM directo y no pasa por
        DocumentoService.crear_documento (que registra info_electronica).

        Replica el DocumentoElectronico del origen cuando el tipo es electrónico.
        """
        if not documento_nuevo.tipo_de_documento_id:
            documento_nuevo = Documento.objects.select_related("tipo_de_documento").get(
                pk=documento_nuevo.pk
            )
        tipo = documento_nuevo.tipo_de_documento
        if not tipo or not tipo.es_documento_electronico:
            return

        if DocumentoElectronico.objects.filter(documento=documento_nuevo).exists():
            return

        doc_elec_origen = (
            DocumentoElectronico.objects.filter(documento=documento_origen)
            .order_by("-id")
            .first()
        )
        if doc_elec_origen is None:
            logger.warning(
                "División POS: documento origen %s sin DocumentoElectronico; "
                "no se creó registro electrónico para documento %s",
                documento_origen.id,
                documento_nuevo.id,
            )
            return

        info_electronica: dict[str, Any] = {}
        if doc_elec_origen.tipo_de_operacion_dian_id:
            info_electronica["tipo_operacion_dian"] = (
                doc_elec_origen.tipo_de_operacion_dian_id
            )
        if doc_elec_origen.motivo_nota_dian_id:
            info_electronica["motivo_nota_dian"] = doc_elec_origen.motivo_nota_dian_id

        if info_electronica:
            DocumentoService._registrar_documento_electronico(
                documento_nuevo, info_electronica
            )
        else:
            DocumentoElectronico.objects.create(documento=documento_nuevo)

    @staticmethod
    def _crear_documento_dividido_desde_origen(
        documento_origen: Documento, user: Any
    ) -> Documento:
        nuevo_numero = DocumentoService.get_next_numero_documento(
            documento_origen.tipo_de_documento,
            documento_origen.prefijo,
        )
        # fecha_cierre debe alinearse con el turno POS; sin ella no aparece en
        # GET mesas-bodega/estado/ (filtro por fecha_cierre del día operativo).
        fecha_cierre = documento_origen.fecha_cierre or documento_origen.fecha

        documento_nuevo = Documento.objects.create(
            tipo_de_documento=documento_origen.tipo_de_documento,
            prefijo=documento_origen.prefijo,
            numero_documento=nuevo_numero,
            fecha=documento_origen.fecha,  # Regla: siempre fecha del documento
            fecha_cierre=fecha_cierre,
            documento_externo=documento_origen.documento_externo,
            tercero=documento_origen.tercero,
            direccion_despacho=documento_origen.direccion_despacho,
            despacho_direccion=documento_origen.despacho_direccion,
            despacho_ciudad=documento_origen.despacho_ciudad,
            forma_de_pago=documento_origen.forma_de_pago,
            vendedor=documento_origen.vendedor,
            mesa=documento_origen.mesa,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            origen=documento_origen.origen,
            orden_de_compra=documento_origen.orden_de_compra,
            observaciones=documento_origen.observaciones,
            cantidad_de_bolsas=documento_origen.cantidad_de_bolsas,
            valor_unitario_bolsa=documento_origen.valor_unitario_bolsa,
            valor_total_bolsas=documento_origen.valor_total_bolsas,
            usuario=(
                user
                if getattr(user, "is_authenticated", False)
                else documento_origen.usuario
            ),
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            contrato=documento_origen.contrato,
            factura_origen=documento_origen.factura_origen,
            documento_consumo_kit=documento_origen.documento_consumo_kit,
            documento_origen=documento_origen,
        )

        PosDocumentoService._registrar_documento_electronico_division_desde_origen(
            documento_nuevo, documento_origen
        )
        DocumentoService.asignar_resolucion_si_falta(documento_nuevo)
        return documento_nuevo

    @staticmethod
    def _parse_documento_id_or_not_found(documento_id: Any) -> int:
        try:
            return int(documento_id)
        except (TypeError, ValueError) as exc:
            raise DocumentoNotFoundError() from exc

    @staticmethod
    def _get_documento_lock_or_not_found(documento_id: int) -> Documento:
        try:
            return Documento.objects.select_for_update(of=("self",)).get(
                id=documento_id, anulado=False
            )
        except Documento.DoesNotExist as exc:
            raise DocumentoNotFoundError() from exc

    @staticmethod
    def _get_documentos_bloqueados_en_orden(
        doc_destino_id: int, doc_a_unir_id: int
    ) -> tuple[Documento, Documento]:
        # Evita interbloqueos al adquirir locks de documentos en orden fijo.
        first_id, second_id = sorted([doc_destino_id, doc_a_unir_id])
        first_doc = PosDocumentoService._get_documento_lock_or_not_found(first_id)
        second_doc = PosDocumentoService._get_documento_lock_or_not_found(second_id)

        if first_doc.id == doc_destino_id:
            return first_doc, second_doc
        return second_doc, first_doc

    @staticmethod
    def _validar_documento_no_pagado_o_docinv_012(
        documento: Documento, solucion: str
    ) -> None:
        if documento.es_pagado():
            raise DocumentoInvalidDataError(
                mensaje="Documento pagado.",
                solucion=solucion,
                error_code="DOCINV_012",
            )

    @staticmethod
    def _get_items_documento_lock(documento_id: int) -> list[DocumentoItem]:
        return list(
            DocumentoItem.objects.select_for_update()
            .filter(documento_id=documento_id)
            .order_by("numero_item", "id")
        )

    @staticmethod
    def _normalizar_divisiones_para_dividir(
        divisiones: Any, items_origen_map: dict[int, DocumentoItem]
    ) -> tuple[list[list[int]], list[int]]:
        if not isinstance(divisiones, list) or len(divisiones) == 0:
            raise DocumentoInvalidDataError(
                mensaje="No hay productos para dividir.",
                solucion="Debe enviar al menos una división en nuevas_mesas.",
                error_code="DOCINV_006",
            )

        mover_ids: list[int] = []
        divisiones_norm: list[list[int]] = []
        for division in divisiones:
            ids = (division or {}).get("items") or []
            if not isinstance(ids, list) or len(ids) == 0:
                raise DocumentoInvalidDataError(
                    mensaje="No hay productos para dividir.",
                    solucion="Cada división debe incluir al menos un producto.",
                    error_code="DOCINV_006",
                )
            ids_int: list[int] = []
            for raw in ids:
                try:
                    iid = int(raw)
                except (TypeError, ValueError) as exc:
                    raise DocumentoInvalidDataError(
                        mensaje="Producto inválido para dividir.",
                        solucion="Verifique que todos los productos sean ids numéricos.",
                        error_code="DOCINV_006",
                    ) from exc
                if iid not in items_origen_map:
                    raise DocumentoInvalidDataError(
                        mensaje="Producto inválido para dividir.",
                        solucion="Todos los productos deben pertenecer al documento origen.",
                        error_code="DOCINV_006",
                    )
                ids_int.append(iid)
            if len(set(ids_int)) != len(ids_int):
                raise DocumentoInvalidDataError(
                    mensaje="Productos repetidos en una división.",
                    solucion="No repita productos dentro de la misma división.",
                    error_code="DOCINV_006",
                )
            divisiones_norm.append(ids_int)
            mover_ids.extend(ids_int)

        if len(set(mover_ids)) != len(mover_ids):
            raise DocumentoInvalidDataError(
                mensaje="Un producto no puede dividirse dos veces.",
                solucion="No repita productos entre divisiones.",
                error_code="DOCINV_006",
            )

        return divisiones_norm, mover_ids

    @staticmethod
    def _mover_items_a_documentos_divididos(
        documento_origen: Documento,
        user: Any,
        divisiones_norm: list[list[int]],
        items_origen_map: dict[int, DocumentoItem],
    ) -> list[Documento]:
        nuevos_documentos: list[Documento] = []
        for ids_div in divisiones_norm:
            nuevo = PosDocumentoService._crear_documento_dividido_desde_origen(
                documento_origen, user
            )
            nuevos_documentos.append(nuevo)
            items_div = [items_origen_map[iid] for iid in ids_div]
            for idx, item in enumerate(items_div, start=1):
                item.documento_id = nuevo.id
                item.numero_item = idx
            DocumentoItem.objects.bulk_update(items_div, ["documento", "numero_item"])
            DocumentoItemService._actualizar_totales_documento(nuevo.id)
            nuevo.refresh_from_db()

            DocumentoAuditoria.objects.create(
                documento=nuevo,
                documento_item=None,
                usuario=user if getattr(user, "is_authenticated", False) else None,
                accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
                motivo=f"División de mesa desde documento origen {documento_origen.id}",
                datos_anteriores={"documento_origen_id": documento_origen.id},
                datos_nuevos={
                    "documento_origen_id": documento_origen.id,
                    "items_movidos": ids_div,
                },
            )
        return nuevos_documentos

    @staticmethod
    def _parse_documento_a_unir_id(data: dict) -> int:
        documento_a_unir_raw = (data or {}).get("documento_a_unir")
        try:
            return int(documento_a_unir_raw)
        except (TypeError, ValueError) as exc:
            raise DocumentoInvalidDataError(
                mensaje="Documento a unir inválido.",
                solucion="Debe enviar un id numérico en documento_a_unir.",
                error_code="DOCINV_006",
            ) from exc

    @staticmethod
    def _mover_items_para_union(
        documento_destino: Documento,
        items_destino: list[DocumentoItem],
        items_a_unir: list[DocumentoItem],
    ) -> None:
        ultimo_numero = items_destino[-1].numero_item if items_destino else 0
        for idx, item in enumerate(items_a_unir, start=1):
            item.documento_id = documento_destino.id
            item.numero_item = ultimo_numero + idx
        if items_a_unir:
            DocumentoItem.objects.bulk_update(
                items_a_unir, ["documento", "numero_item"]
            )

    @staticmethod
    def _parse_mesa_destino_id(data: dict) -> int:
        mesa_destino_raw = (data or {}).get("mesa_destino")
        try:
            return int(mesa_destino_raw)
        except (TypeError, ValueError) as exc:
            raise DocumentoInvalidDataError(
                mensaje="Mesa destino inválida.",
                solucion="Debe enviar un id numérico en mesa_destino.",
                error_code="DOCINV_006",
            ) from exc

    @staticmethod
    def _get_mesa_destino_o_error(mesa_destino_id: int) -> PosSeccionMesa:
        try:
            return PosSeccionMesa.objects.select_related(
                "seccion_bodega", "seccion_bodega__bodega"
            ).get(id=mesa_destino_id)
        except PosSeccionMesa.DoesNotExist as exc:
            raise PosSeccionMesaNotFoundError() from exc

    @staticmethod
    def _validar_mesa_destino_para_mover(
        documento: Documento, mesa_destino: PosSeccionMesa
    ) -> None:
        if not mesa_destino.activo:
            raise PosSeccionMesaInactivaError(
                detail={
                    "message": "Mesa destino no está activa",
                    "errors": [
                        {
                            "code": "MESSEC_007",
                            "message": "La mesa destino no se encuentra activa.",
                            "solution": "Active la mesa destino o seleccione otra mesa activa.",
                            "field": "mesa_destino",
                        }
                    ],
                }
            )

        mesa_origen = documento.mesa
        bodega_origen_id = getattr(
            getattr(getattr(mesa_origen, "seccion_bodega", None), "bodega", None),
            "id",
            None,
        )
        bodega_destino_id = getattr(
            getattr(getattr(mesa_destino, "seccion_bodega", None), "bodega", None),
            "id",
            None,
        )
        if (
            not bodega_origen_id
            or not bodega_destino_id
            or bodega_origen_id != bodega_destino_id
        ):
            raise PosSeccionMesaError(
                detail={
                    "message": "Mesa destino inválida",
                    "errors": [
                        {
                            "code": "MESSEC_006",
                            "message": "La mesa destino debe ser de la misma bodega.",
                            "solution": "Seleccione una mesa destino de la misma bodega de la mesa origen.",
                            "field": "mesa_destino",
                        }
                    ],
                }
            )

    @staticmethod
    def _validar_mesa_destino_disponible(
        documento: Documento, mesa_destino_id: int
    ) -> None:
        existe_doc_en_destino = (
            Documento.objects.filter(
                anulado=False,
                estado_pago=EstadoPagoChoices.SIN_PAGAR,
                mesa_id=mesa_destino_id,
                fecha=documento.fecha,
            )
            .exclude(id=documento.id)
            .exists()
        )
        if existe_doc_en_destino:
            raise PosSeccionMesaEnUsoError(
                detail={
                    "message": "La mesa destino está en uso",
                    "errors": [
                        {
                            "code": "MESSEC_005",
                            "message": "No se puede mover porque la mesa destino ya tiene un documento sin pagar.",
                            "solution": "Seleccione una mesa disponible o cierre/pague el documento existente.",
                            "field": "mesa_destino",
                        }
                    ],
                }
            )

    @staticmethod
    @atomic_tenant
    def dividir_documento_pos(user: Any, documento_id: Any, data: dict) -> dict:
        """
        POST /api/pos/documento/{id}/dividir Crea uno o más documentos desde una
        mesa/documento origen, moviendo ítems.
        """
        DocumentoService.validate_permissions(user, "update")
        doc_pk = PosDocumentoService._parse_documento_id_or_not_found(documento_id)
        documento = PosDocumentoService._get_documento_lock_or_not_found(doc_pk)
        PosDocumentoService._validar_documento_no_pagado_o_docinv_012(
            documento, "Un documento pagado no puede dividirse."
        )

        DocumentoService._validar_documento_editable(documento)

        divisiones = (data or {}).get("nuevas_mesas") or []
        items_origen = PosDocumentoService._get_items_documento_lock(documento.id)
        if len(items_origen) <= 1:
            raise DocumentoInvalidDataError(
                mensaje="No hay productos para dividir.",
                solucion="La mesa origen debe tener más de un producto.",
                error_code="DOCINV_006",
            )

        items_origen_map = {it.id: it for it in items_origen}
        divisiones_norm, mover_ids = (
            PosDocumentoService._normalizar_divisiones_para_dividir(
                divisiones, items_origen_map
            )
        )

        restantes = len(items_origen) - len(mover_ids)
        if restantes <= 0:
            raise DocumentoInvalidDataError(
                mensaje="El documento origen debe conservar al menos un producto.",
                solucion="Mueva menos productos para dejar al menos uno en el documento origen.",
                error_code="DOCINV_006",
            )

        nuevos_documentos = PosDocumentoService._mover_items_a_documentos_divididos(
            documento, user, divisiones_norm, items_origen_map
        )

        PosDocumentoService._renumerar_items_documento(documento.id)
        DocumentoItemService._actualizar_totales_documento(documento.id)
        documento.refresh_from_db()

        DocumentoAuditoria.objects.create(
            documento=documento,
            documento_item=None,
            usuario=user if getattr(user, "is_authenticated", False) else None,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
            motivo="División de mesa en documento origen",
            datos_anteriores={"items_totales": len(items_origen)},
            datos_nuevos={
                "items_restantes": DocumentoItem.objects.filter(
                    documento_id=documento.id
                ).count(),
                "documentos_creados": [d.id for d in nuevos_documentos],
            },
        )

        PosDocumentoService._notificar_kds_refresco_documento(user, documento)
        for doc_nuevo in nuevos_documentos:
            PosDocumentoService._notificar_kds_refresco_documento(user, doc_nuevo)

        return {
            "message": "Cuenta dividida exitosamente",
            "data": DocumentoReadSerializer(nuevos_documentos, many=True).data,
        }

    @staticmethod
    @atomic_tenant
    def unir_documentos_pos(user: Any, documento_id: Any, data: dict) -> dict:
        """
        POST /api/pos/documento/{id}/unir Une otro documento/mesa al documento destino.
        """
        DocumentoService.validate_permissions(user, "update")
        doc_destino_id = PosDocumentoService._parse_documento_id_or_not_found(
            documento_id
        )
        doc_a_unir_id = PosDocumentoService._parse_documento_a_unir_id(data)

        if doc_destino_id == doc_a_unir_id:
            raise DocumentoInvalidDataError(
                mensaje="No se puede unir con el mismo documento.",
                solucion="Indique un documento_a_unir diferente al documento destino.",
                error_code="DOCINV_006",
            )

        documento_destino, documento_a_unir = (
            PosDocumentoService._get_documentos_bloqueados_en_orden(
                doc_destino_id, doc_a_unir_id
            )
        )
        PosDocumentoService._validar_documento_no_pagado_o_docinv_012(
            documento_destino, "No se puede unir con documento ya pagado."
        )
        PosDocumentoService._validar_documento_no_pagado_o_docinv_012(
            documento_a_unir, "No se puede unir con documento ya pagado."
        )

        DocumentoService._validar_documento_editable(documento_destino)
        DocumentoService._validar_documento_editable(documento_a_unir)

        items_destino = PosDocumentoService._get_items_documento_lock(
            documento_destino.id
        )
        items_a_unir = PosDocumentoService._get_items_documento_lock(
            documento_a_unir.id
        )
        PosDocumentoService._mover_items_para_union(
            documento_destino, items_destino, items_a_unir
        )

        info_unido = {
            "documento_unido_id": documento_a_unir.id,
            "prefijo": documento_a_unir.prefijo,
            "numero_documento": documento_a_unir.numero_documento,
            "items_movidos": [it.id for it in items_a_unir],
        }

        doc_unido_snapshot = {
            "id": documento_a_unir.id,
            "prefijo": documento_a_unir.prefijo or "",
            "numero_documento": documento_a_unir.numero_documento,
        }

        # Eliminar documento a unir (junto con sus items originales).
        documento_a_unir.delete()

        PosDocumentoService._renumerar_items_documento(documento_destino.id)
        DocumentoItemService._actualizar_totales_documento(documento_destino.id)
        documento_destino.refresh_from_db()

        DocumentoAuditoria.objects.create(
            documento=documento_destino,
            documento_item=None,
            usuario=user if getattr(user, "is_authenticated", False) else None,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
            motivo="Unión de mesas/documentos POS",
            datos_anteriores={"documento_destino_id": doc_destino_id},
            datos_nuevos=info_unido,
        )

        PosDocumentoService._notificar_kds_refresco_documento(user, documento_destino)
        PosDocumentoService._notificar_kds_refresco_snapshot(
            user,
            documento_id=doc_unido_snapshot["id"],
            prefijo=doc_unido_snapshot["prefijo"],
            numero_documento=doc_unido_snapshot["numero_documento"],
        )

        return {
            "message": "Documentos unidos exitosamente",
            "data": DocumentoReadSerializer(documento_destino).data,
        }

    @staticmethod
    @atomic_tenant
    def mover_documento_pos(user: Any, documento_id: Any, data: dict) -> dict:
        """
        POST /api/pos/documento/{id}/mover Mueve el documento de una mesa a otra.
        """
        DocumentoService.validate_permissions(user, "update")
        doc_id = PosDocumentoService._parse_documento_id_or_not_found(documento_id)
        mesa_destino_id = PosDocumentoService._parse_mesa_destino_id(data)
        documento = PosDocumentoService._get_documento_lock_or_not_found(doc_id)
        PosDocumentoService._validar_documento_no_pagado_o_docinv_012(
            documento, "No se puede mover un documento ya pagado."
        )

        DocumentoService._validar_documento_editable(documento)
        mesa_destino = PosDocumentoService._get_mesa_destino_o_error(mesa_destino_id)
        PosDocumentoService._validar_mesa_destino_para_mover(documento, mesa_destino)
        mesa_origen = documento.mesa
        if mesa_origen and mesa_origen.id == mesa_destino.id:
            return {
                "message": "Documento movido exitosamente",
                "data": DocumentoReadSerializer(documento).data,
            }

        PosDocumentoService._validar_mesa_destino_disponible(documento, mesa_destino.id)

        datos_anteriores = {
            "mesa_origen_id": getattr(mesa_origen, "id", None),
            "mesa_origen_desc": getattr(mesa_origen, "descripcion", None),
            "seccion_origen_desc": getattr(
                getattr(mesa_origen, "seccion_bodega", None), "descripcion", None
            ),
        }

        from ewoa.pos.services.item_documento_services import PosItemDocumentoService

        documento.mesa = mesa_destino
        documento.observaciones = (
            PosItemDocumentoService.sync_mesa_marker_in_observaciones(
                documento.observaciones, mesa_destino.id
            )
        )
        documento.save(update_fields=["mesa", "observaciones", "updated_at"])
        documento.refresh_from_db()

        DocumentoAuditoria.objects.create(
            documento=documento,
            documento_item=None,
            usuario=user if getattr(user, "is_authenticated", False) else None,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
            motivo="Cambio de mesa POS",
            datos_anteriores=datos_anteriores,
            datos_nuevos={
                "mesa_destino_id": mesa_destino.id,
                "mesa_destino_desc": mesa_destino.descripcion,
                "seccion_destino_desc": getattr(
                    mesa_destino.seccion_bodega, "descripcion", None
                ),
            },
        )

        PosDocumentoService._notificar_kds_refresco_documento(user, documento)

        return {
            "message": "Documento movido exitosamente",
            "data": DocumentoReadSerializer(documento).data,
        }
