"""
Construcción del JSON sistext para API Oceanic (ERP Pyme).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.utils.translation import gettext as _

from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.constants.erp_pyme_integracion import ERP_PYME_ORIGEN_UNNO
from ewoa.contabilidad.errors.errores_erp_pyme_integracion import (
    ErpPymePayloadInvalidoError,
)
from ewoa.contabilidad.models.erp_pyme_integracion_config import (
    ErpPymeIntegracionConfig,
)
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
)

_CLASES_COMPRA = frozenset(TipoDocumentoConstants.get_clases_compra())
# Postman v1.12: solo FV en v1.1 lleva codigo_documento + patron_contable.
_TIPOS_TRANSACCION_V11 = frozenset({"fv"})
_TIPOS_CON_CODIGO_DOCUMENTO_OCEANIC = frozenset({"fv", "inv"})
_TIPO_NC_VENTA_SISTEXT = "nc_fv"
_TIPO_NC_FC_SISTEXT = "nc_fc"
_SISTEXT_INV = "inv"
_TIPOS_COMPRA_SISTEXT = frozenset({"fc", "nc_fc"})
_TERCERO_TIPO_DOC_DIAN_CEDULA = "13"
_TERCERO_TIPO_DOC_DIAN_NIT = "31"
_TERCERO_RESPONSABILIDAD_DIAN_DEFAULT = "R-99-PN"
_TERCERO_TIPO_IMPUESTO_DIAN_DEFAULT = "ZZ"
# Campos de venta que no deben ir en NC FC (Postman 10).
_CAMPOS_EXCLUIDOS_NC_FC_SISTEXT = frozenset(
    {
        "vendedor_codigo",
        "codigo_documento",
        "patron_contable",
        "pagos",
        "nota_credito_info",
        "valor_flete",
    }
)


class ErpPymePayloadBuilder:
    """
    Arma payload sistext desde documentos ERP Web.
    """

    @classmethod
    def documento_inventario_sistext(
        cls,
        documento: Documento,
        *,
        config: ErpPymeIntegracionConfig | None = None,
    ) -> dict[str, Any]:
        clase = int(documento.tipo_de_documento.clase_documento)
        if clase == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            return cls.factura_venta_sistext(documento, config=config)
        if clase == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
            return cls.nota_credito_fv_sistext(documento, config=config)
        if clase == TipoDocumentoConstants.CLASE_FACTURA_COMPRA:
            return cls.factura_compra_sistext(documento, config=config)
        if clase == TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA:
            return cls.nota_credito_fc_sistext(documento, config=config)
        if clase == TipoDocumentoConstants.CLASE_MOVIMIENTO:
            return cls.movimiento_inventario_sistext(documento, config=config)
        raise ValueError(
            f"Tipo de documento clase {clase} no soportado para envío ERP Pyme v2."
        )

    @classmethod
    def factura_venta_sistext(
        cls,
        documento: Documento,
        *,
        config: ErpPymeIntegracionConfig | None = None,
    ) -> dict[str, Any]:
        tipo = documento.tipo_de_documento
        if int(tipo.clase_documento) != TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            raise ValueError(_("El documento no es factura de venta."))

        payload = cls._payload_base(documento, config=config, tipo_documento="fv")
        cls._agregar_vendedor_y_pagos(documento, payload)
        return payload

    @classmethod
    def nota_credito_fv_sistext(
        cls,
        documento: Documento,
        *,
        config: ErpPymeIntegracionConfig | None = None,
    ) -> dict[str, Any]:
        origen = documento.factura_origen
        if origen is None:
            raise ValueError(
                _("La nota crédito requiere factura origen para ERP Pyme.")
            )

        motivo_dian = cls._motivo_dian_codigo_nc(documento)
        payload = cls._payload_base(
            documento, config=config, tipo_documento=_TIPO_NC_VENTA_SISTEXT
        )
        payload["nota_credito_info"] = {
            "factura_origen_prefijo": origen.prefijo or ".",
            "factura_origen_numero": int(origen.numero_documento),
            "motivo_dian_codigo": motivo_dian,
        }
        cls._agregar_vendedor_y_pagos(documento, payload)
        return payload

    @classmethod
    def movimiento_inventario_sistext(
        cls,
        documento: Documento,
        *,
        config: ErpPymeIntegracionConfig | None = None,
    ) -> dict[str, Any]:
        """
        Movimientos de inventario / producción → tipo sistext inv.
        """
        tipo = documento.tipo_de_documento
        if int(tipo.clase_documento) != TipoDocumentoConstants.CLASE_MOVIMIENTO:
            raise ValueError(_("El documento no es movimiento de inventario."))

        payload = cls._payload_base(
            documento, config=config, tipo_documento=_SISTEXT_INV
        )
        cls._agregar_vendedor_y_pagos(documento, payload)
        return payload

    @classmethod
    def factura_compra_sistext(
        cls,
        documento: Documento,
        *,
        config: ErpPymeIntegracionConfig | None = None,
    ) -> dict[str, Any]:
        doc_proveedor = (documento.documento_externo or "").strip()
        if not doc_proveedor:
            raise ValueError(
                "La factura de compra requiere documento externo "
                "(doc proveedor) para ERP Pyme."
            )

        payload = cls._payload_base(documento, config=config, tipo_documento="fc")
        payload["doc_proveedor"] = doc_proveedor
        cls._agregar_forma_pago_fc(documento, payload)
        return payload

    @classmethod
    def nota_credito_fc_sistext(
        cls,
        documento: Documento,
        *,
        config: ErpPymeIntegracionConfig | None = None,
    ) -> dict[str, Any]:
        fact_proveedor = cls._fact_proveedor_nc_fc(documento)
        if not fact_proveedor:
            raise ValueError(
                "La nota crédito de compra requiere factura proveedor "
                "(documento externo) para ERP Pyme."
            )

        clase = int(documento.tipo_de_documento.clase_documento)
        if clase != TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA:
            raise ValueError(_("El documento no es nota crédito de factura de compra."))

        payload = cls._payload_base(documento, config=config, tipo_documento="nc_fc")
        payload["fact_proveedor"] = fact_proveedor
        doc_proveedor = (documento.documento_externo or "").strip()
        if doc_proveedor:
            payload["doc_proveedor"] = doc_proveedor
        cls._agregar_forma_pago_nc_fc(documento, payload)
        return cls._finalizar_payload_nc_fc(payload)

    @classmethod
    def _payload_base(
        cls,
        documento: Documento,
        *,
        config: ErpPymeIntegracionConfig | None,
        tipo_documento: str,
    ) -> dict[str, Any]:
        tipo = documento.tipo_de_documento
        payload: dict[str, Any] = {
            "tipo_documento": tipo_documento,
            "prefijo": documento.prefijo or ".",
            "numero": documento.numero_documento,
            "fecha": documento.fecha.isoformat() if documento.fecha else None,
            "tercero": cls._serializar_tercero(documento.tercero),
            "observaciones": (documento.observaciones or "").strip(),
            "documento_items": cls._documento_items_sistext(documento),
            "origen": ERP_PYME_ORIGEN_UNNO,
            "info_json": {
                "sistema_origen": "UNNO",
                "documento_unno_id": documento.id,
            },
        }

        if tipo_documento in _TIPOS_CON_CODIGO_DOCUMENTO_OCEANIC:
            cls._agregar_transaccion_oceanic(payload, config, tipo)

        if tipo_documento != _TIPO_NC_FC_SISTEXT:
            cargos_cabecera = cls._cargos_cabecera_venta_oceanic(documento)
            if cargos_cabecera:
                payload["valor_flete"] = cargos_cabecera

        cls._agregar_cufe_si_enviado_dian(payload, documento)

        return payload

    @classmethod
    def _ultimo_documento_electronico(
        cls, documento_id: int
    ) -> DocumentoElectronico | None:
        return (
            DocumentoElectronico.objects.filter(documento_id=documento_id)
            .order_by("-created_at", "-id")
            .first()
        )

    @classmethod
    def _aplicar_cufe_en_payload(
        cls, payload: dict[str, Any], cufe: str
    ) -> dict[str, Any]:
        cufe = (cufe or "").strip()
        if not cufe:
            return payload
        out = dict(payload)
        out["cufe"] = cufe
        info_json = out.get("info_json")
        if isinstance(info_json, dict):
            info = dict(info_json)
        else:
            info = {}
        info["cufe"] = cufe
        out["info_json"] = info
        return out

    @classmethod
    def inyectar_cufe_en_payload_desde_bd(
        cls, payload: dict[str, Any], documento_id: int
    ) -> dict[str, Any]:
        """
        Última lectura de CUFE antes del POST (tras el poll DIAN en pago).
        """
        if (payload.get("cufe") or "").strip():
            return payload
        doc_elec = cls._ultimo_documento_electronico(documento_id)
        if not doc_elec or doc_elec.estado_envio != EstadoEnvioChoices.ENVIADO:
            return payload
        return cls._aplicar_cufe_en_payload(payload, doc_elec.cufe or "")

    @classmethod
    def _agregar_cufe_si_enviado_dian(
        cls, payload: dict[str, Any], documento: Documento
    ) -> None:
        """
        Incluye CUFE si el electrónico ya fue enviado a DIAN.
        """
        doc_elec = cls._ultimo_documento_electronico(documento.pk)
        if not doc_elec or doc_elec.estado_envio != EstadoEnvioChoices.ENVIADO:
            return
        cufe = (doc_elec.cufe or "").strip()
        if not cufe:
            return
        aplicado = cls._aplicar_cufe_en_payload(payload, cufe)
        payload.clear()
        payload.update(aplicado)

    @classmethod
    def _finalizar_payload_nc_fc(cls, payload: dict[str, Any]) -> dict[str, Any]:
        for campo in _CAMPOS_EXCLUIDOS_NC_FC_SISTEXT:
            payload.pop(campo, None)
        return payload

    @classmethod
    def _agregar_transaccion_oceanic(
        cls,
        payload: dict[str, Any],
        config: ErpPymeIntegracionConfig | None,
        tipo,
    ) -> None:
        """
        codigo_documento + patron_contable (requeridos en pasarela Oceanic).
        """
        codigo_documento = cls._codigo_documento_oceanic(config, tipo)
        if codigo_documento:
            payload["codigo_documento"] = codigo_documento

        patron_contable = cls._patron_contable_oceanic(config)
        if patron_contable:
            payload["patron_contable"] = patron_contable

    @staticmethod
    def _motivo_dian_codigo_nc(documento: Documento) -> str:
        """
        Postman v1.12 ítem 02: nota_credito_info.motivo_dian_codigo.
        """
        doc_elec = (
            documento.documentos_electronicos.select_related(
                "motivo_nota_dian",
                "motivo_nota_cd_dian",
                "motivo_nota_ds_dian",
            )
            .order_by("-created_at")
            .first()
        )
        if doc_elec is not None:
            motivo = (
                doc_elec.motivo_nota_cd_dian
                or doc_elec.motivo_nota_dian
                or doc_elec.motivo_nota_ds_dian
            )
            codigo = (getattr(motivo, "codigo", None) or "").strip()
            if codigo:
                return codigo

        raise ValueError(
            "La nota crédito requiere motivo DIAN (motivo_nota_dian) para ERP Pyme."
        )

    @staticmethod
    def _fact_proveedor_nc_fc(documento: Documento) -> str:
        """
        Referencia la factura de compra origen (doc proveedor de la FC).
        """
        origen = documento.factura_origen
        if origen is not None:
            fact_proveedor = (origen.documento_externo or "").strip()
            if fact_proveedor:
                return fact_proveedor
        return (documento.documento_externo or "").strip()

    @staticmethod
    def _asignar_pagos_en_payload(
        payload: dict[str, Any], pagos: list[dict[str, Any]]
    ) -> None:
        """
        Raíz ``pagos[]`` (firma/validación Oceanic) + copia en ``info_json``.
        """
        if not pagos:
            return
        payload["pagos"] = pagos
        info_json = payload.get("info_json")
        if isinstance(info_json, dict):
            info = dict(info_json)
        else:
            info = {}
        info["pagos"] = pagos
        payload["info_json"] = info

    @classmethod
    def _agregar_vendedor_y_pagos(
        cls, documento: Documento, payload: dict[str, Any]
    ) -> None:
        vendedor = documento.vendedor
        if vendedor and getattr(vendedor, "codigo_externo", None):
            payload["vendedor_codigo"] = str(vendedor.codigo_externo).strip()

        cls._agregar_forma_de_pago_cabecera(documento, payload)
        pagos = cls._pagos_sistext(
            documento, payload["tipo_documento"], payload["documento_items"]
        )
        cls._asignar_pagos_en_payload(payload, pagos)

    @classmethod
    def _agregar_forma_pago_fc(
        cls, documento: Documento, payload: dict[str, Any]
    ) -> None:
        """
        FC: forma_de_pago entero + pagos[] (flujo que ya registraba en pasarela).
        """
        cls._agregar_forma_de_pago_cabecera(documento, payload)
        pagos = cls._pagos_sistext(
            documento, payload["tipo_documento"], payload["documento_items"]
        )
        cls._asignar_pagos_en_payload(payload, pagos)

    @classmethod
    def _agregar_forma_pago_nc_fc(
        cls, documento: Documento, payload: dict[str, Any]
    ) -> None:
        """
        NC FC (Postman 10): solo forma_de_pago texto en cabecera.
        """
        cls._agregar_forma_de_pago_cabecera(documento, payload)

    @classmethod
    def _agregar_forma_de_pago_cabecera(
        cls, documento: Documento, payload: dict[str, Any]
    ) -> None:
        """
        Cabecera: ``forma_de_pago`` entero Oceanic; detalle en ``pagos[]``.
        """
        raw = cls._codigo_externo_forma_pago_raw(documento)
        if raw is not None:
            payload["forma_de_pago"] = cls._forma_de_pago_cabecera_oceanic(raw)
            return
        forma = documento.forma_de_pago
        if forma:
            cls._rechazar_forma_pago_sin_codigo_externo(forma)

    @classmethod
    def _rechazar_forma_pago_sin_codigo_externo(cls, forma) -> None:
        nombre = (getattr(forma, "descripcion", None) or "").strip() or _(
            "(sin nombre)"
        )
        raise ErpPymePayloadInvalidoError(
            _(
                "La forma de pago «%(nombre)s» no está configurada para "
                "enviar a Oceanic ERP Pyme."
            )
            % {"nombre": nombre},
            solution=_(
                "En Tablas → Formas de pago, asigne el código en Oceanic ERP Pyme."
            ),
        )

    @classmethod
    def _codigo_externo_forma_pago_raw(cls, documento: Documento) -> str | None:
        forma = documento.forma_de_pago
        if forma and getattr(forma, "codigo_externo", None):
            raw = str(forma.codigo_externo).strip()
            if raw:
                return raw

        for pago in documento.documentos_pagos.select_related("forma_pago").all():
            forma_pago = pago.forma_pago
            if forma_pago and getattr(forma_pago, "codigo_externo", None):
                raw = str(forma_pago.codigo_externo).strip()
                if raw:
                    return raw
        return None

    @staticmethod
    def _forma_de_pago_cabecera_oceanic(codigo_externo: str) -> int:
        """Cabecera sistext (ej.

        ``0`` efectivo) distinto de ``forma_pago_externo``.
        """
        c = (codigo_externo or "").strip()
        if not c.isdigit():
            raise ValueError(
                _("El código Oceanic de la forma de pago debe ser numérico.")
            )
        return int(c, 10)

    @staticmethod
    def _codigo_forma_pago_externo_sistext(codigo: str) -> str:
        """
        ``pagos[].forma_pago_externo``: mismo valor que ``codigo_externo`` en UNNO.
        """
        return (codigo or "").strip()

    @staticmethod
    def nit_empresa() -> str:
        """
        NIT Oceanic (X-OC-Empresa) de la empresa tenant/sesión actual.
        """
        from ewoa.core.middleware import get_current_empresa, get_current_user

        empresa = get_current_empresa()
        if empresa is None:
            user = get_current_user()
            empresa_id = getattr(user, "empresa_id", None) if user else None
            if empresa_id:
                empresa = (
                    SuscriptorEmpresa.objects.using("default")
                    .filter(pk=empresa_id)
                    .only("nit")
                    .first()
                )
        if empresa is None:
            return ""
        return (getattr(empresa, "nit", None) or "").strip()

    @staticmethod
    def _codigo_documento_oceanic(
        config: ErpPymeIntegracionConfig | None,
        tipo,
    ) -> str:
        if config and (config.codigo_documento_oceanic or "").strip():
            return config.codigo_documento_oceanic.strip().upper()
        if config is not None:
            habilitacion = (
                config.tipos_documento_habilitados.filter(tipo_documento_id=tipo.id)
                .only("codigo_documento_oceanic")
                .first()
            )
            if habilitacion and (habilitacion.codigo_documento_oceanic or "").strip():
                return habilitacion.codigo_documento_oceanic.strip().upper()
        return (getattr(tipo, "codigo", None) or "").strip().upper()

    @staticmethod
    def _patron_contable_oceanic(config: ErpPymeIntegracionConfig | None) -> str:
        if config is None:
            return ""
        return (config.patron_contable_oceanic or "").strip().upper()

    @classmethod
    def _tercero_para_sistext(cls, tercero: Tercero) -> Tercero:
        if not tercero.pk:
            return tercero
        return (
            Tercero.objects.select_related("tipo_identificacion", "ciudad")
            .prefetch_related(
                "responsabilidades_dian__responsabilidad",
                "tipos_de_impuesto_dian__tipo_de_impuesto",
            )
            .get(pk=tercero.pk)
        )

    @staticmethod
    def _nit_identificacion_sistext(tercero: Tercero) -> int | str:
        nit_raw = (tercero.identificacion or "").strip()
        try:
            return int(nit_raw.replace(".", "").split("-")[0])
        except (TypeError, ValueError):
            return nit_raw

    @classmethod
    def _tipo_documento_dian_tercero(cls, tercero: Tercero) -> str:
        tipo = tercero.tipo_identificacion
        codigo = (getattr(tipo, "codigo_dian", None) or "").strip()
        if codigo:
            return codigo
        if tipo and not tipo.requiere_nombre_completo:
            return _TERCERO_TIPO_DOC_DIAN_NIT
        return _TERCERO_TIPO_DOC_DIAN_CEDULA

    @staticmethod
    def _tercero_es_persona_sistext(tercero: Tercero, tipo_dian: str) -> bool:
        if tipo_dian == _TERCERO_TIPO_DOC_DIAN_CEDULA:
            return True
        if tipo_dian == _TERCERO_TIPO_DOC_DIAN_NIT:
            return False
        tipo = tercero.tipo_identificacion
        return bool(tipo and tipo.requiere_nombre_completo)

    @staticmethod
    def _responsabilidades_dian_sistext(tercero: Tercero) -> list[dict[str, str]]:
        codigos: list[str] = []
        for row in tercero.responsabilidades_dian.all():
            resp = row.responsabilidad
            codigo = (getattr(resp, "codigo", None) or "").strip()
            if codigo and codigo not in codigos:
                codigos.append(codigo)
        if not codigos:
            codigos = [_TERCERO_RESPONSABILIDAD_DIAN_DEFAULT]
        return [{"codigo_dian": c} for c in codigos]

    @staticmethod
    def _tipos_impuesto_dian_sistext(tercero: Tercero) -> list[dict[str, str]]:
        codigos: list[str] = []
        for row in tercero.tipos_de_impuesto_dian.all():
            tipo = row.tipo_de_impuesto
            codigo = (getattr(tipo, "codigo", None) or "").strip()
            if codigo and codigo not in codigos:
                codigos.append(codigo)
        if not codigos:
            codigos = [_TERCERO_TIPO_IMPUESTO_DIAN_DEFAULT]
        return [{"codigo_dian": c} for c in codigos]

    @classmethod
    def _agregar_contacto_tercero_sistext(
        cls, data: dict[str, Any], tercero: Tercero
    ) -> None:
        if tercero.ciudad_id and getattr(tercero.ciudad, "codigo_dane", None):
            data["ciudad_codigo"] = str(tercero.ciudad.codigo_dane).strip()
        if tercero.direccion:
            data["direccion"] = str(tercero.direccion).strip()
        data["email"] = cls._email_tercero(tercero)
        telefono = cls._telefono_tercero(tercero)
        if telefono:
            data["telefono"] = telefono

    @classmethod
    def _serializar_tercero(cls, tercero: Tercero | None) -> dict[str, Any]:
        if tercero is None:
            raise ValueError(
                "El tercero es requerido para enviar documento a ERP Pyme."
            )

        tercero = cls._tercero_para_sistext(tercero)
        tipo_dian = cls._tipo_documento_dian_tercero(tercero)
        es_persona = cls._tercero_es_persona_sistext(tercero, tipo_dian)

        data: dict[str, Any] = {"nit": cls._nit_identificacion_sistext(tercero)}

        if es_persona:
            data["nombre1"] = (tercero.nombre_1 or "").strip()
            data["nombre2"] = (tercero.nombre_2 or "").strip()
            data["apellido1"] = (tercero.apellido_1 or "").strip()
            data["apellido2"] = (tercero.apellido_2 or "").strip()
        else:
            razon = tercero.nombre_persona_o_empresa.strip()
            if razon:
                data["razon_social"] = razon

        cls._agregar_contacto_tercero_sistext(data, tercero)
        data["tipo_documento_dian"] = tipo_dian
        data["responsabilidades_dian"] = cls._responsabilidades_dian_sistext(tercero)
        data["tipos_de_impuesto_dian"] = cls._tipos_impuesto_dian_sistext(tercero)
        return data

    @staticmethod
    def _email_tercero(tercero: Tercero) -> str:
        emails = getattr(tercero, "emails_tercero", None)
        if emails is not None:
            valor = emails.order_by("id").values_list("email", flat=True).first()
            if valor:
                return str(valor).strip()
        return ""

    @staticmethod
    def _codigo_externo_producto(producto) -> str:
        """Sistext `codigo_externo` del ítem = código de producto UNNO."""
        return (getattr(producto, "codigo", None) or "").strip()

    @staticmethod
    def _codigo_externo_bodega(bodega) -> str:
        if bodega is None:
            return ""
        ext = (getattr(bodega, "codigo_externo", None) or "").strip()
        if ext:
            return ext
        return (getattr(bodega, "prefijo", None) or "").strip()

    @staticmethod
    def _telefono_tercero(tercero: Tercero) -> str:
        telefonos = getattr(tercero, "telefonos_tercero", None)
        if telefonos is not None:
            valor = telefonos.order_by("id").values_list("telefono", flat=True).first()
            if valor:
                return str(valor).strip()
        return ""

    @classmethod
    def _documento_items_sistext(cls, documento: Documento) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        qs = documento.documentos_items.select_related(
            "producto", "centro_costo", "bodega"
        ).order_by("numero_item")
        clase_doc = int(documento.tipo_de_documento.clase_documento)
        for item in qs:
            producto = item.producto
            item_payload: dict[str, Any] = {
                "codigo_externo": cls._codigo_externo_producto(producto),
                "cantidad": cls._numero(item.cantidad),
                "precio_unitario": cls._precio_unitario_item_sistext(item, clase_doc),
                "porcentaje_iva": cls._numero(item.impuesto_iva_porcentaje or 0),
                "porcentaje_descuento": cls._numero(item.descuento_porcentaje or 0),
            }
            if item.observaciones:
                item_payload["observaciones"] = item.observaciones
            if item.centro_costo and getattr(item.centro_costo, "descripcion", None):
                item_payload["centro_costo_externo"] = str(
                    item.centro_costo.descripcion
                ).strip()
            bodega_ext = cls._codigo_externo_bodega(getattr(item, "bodega", None))
            if bodega_ext:
                item_payload["bodega_externa"] = bodega_ext
            items.append(item_payload)

        if not items:
            raise ValueError(_("El documento no tiene ítems para enviar a ERP Pyme."))
        return items

    @classmethod
    def _pagos_sistext(
        cls,
        documento: Documento,
        tipo_documento: str,
        documento_items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        del tipo_documento
        pagos: list[dict[str, Any]] = []
        for pago in documento.documentos_pagos.select_related("forma_pago").all():
            forma = pago.forma_pago
            raw = (getattr(forma, "codigo_externo", None) or "").strip()
            if not raw:
                if forma:
                    cls._rechazar_forma_pago_sin_codigo_externo(forma)
                continue
            pagos.append(
                {
                    "forma_pago_externo": cls._codigo_forma_pago_externo_sistext(raw),
                    "valor": cls._numero(pago.valor_pago),
                }
            )

        if not pagos:
            raw = cls._codigo_externo_forma_pago_raw(documento)
            total_oceanic = cls._total_items_pagos_sistext(documento_items)
            if raw and total_oceanic > 0:
                pagos.append(
                    {
                        "forma_pago_externo": cls._codigo_forma_pago_externo_sistext(
                            raw
                        ),
                        "valor": total_oceanic,
                    }
                )
            return pagos

        total_oceanic = cls._total_items_pagos_sistext(documento_items)
        if total_oceanic <= 0:
            return pagos

        total_registrado = sum(p["valor"] for p in pagos)
        if not total_registrado:
            return pagos

        if len(pagos) == 1:
            pagos[0]["valor"] = total_oceanic
            return pagos

        factor = total_oceanic / total_registrado
        for pago in pagos:
            pago["valor"] = cls._numero(pago["valor"] * factor)
        return pagos

    @classmethod
    def _total_items_pagos_sistext(
        cls,
        documento_items: list[dict[str, Any]],
    ) -> float:
        """Total que Oceanic valida contra pagos[].

        Pasarela compara contra subtotal de ítems (precio x cantidad - descuento),
        sin IVA ni cargos de cabecera (flete/domicilio/bolsas en valor_flete).
        """
        total = Decimal("0")

        for item in documento_items:
            cantidad = Decimal(str(item.get("cantidad") or 0))
            precio = Decimal(str(item.get("precio_unitario") or 0))
            pct_desc = Decimal(str(item.get("porcentaje_descuento") or 0))

            base = cantidad * precio
            total += base - (base * pct_desc / Decimal("100"))

        return cls._numero(total)

    @classmethod
    def _cargos_cabecera_venta_oceanic(cls, documento: Documento) -> float:
        """Cargos de cabecera que suman a tot_gran_total en ERP Web.

        Oceanic solo expone ``valor_flete`` en sistext; domicilio y bolsas se consolidan
        ahí (no van en pagos[]; la pasarela los contabiliza aparte). La propina
        (DocumentoPago.valor_propina) no es total de factura DIAN.
        """
        total = Decimal("0")
        for attr in ("valor_flete", "domicilio_monto", "valor_total_bolsas"):
            total += Decimal(str(getattr(documento, attr, 0) or 0))
        return cls._numero(total)

    @classmethod
    def _precio_unitario_item_sistext(cls, item, clase_documento: int) -> float:
        """
        En compras el valor suele estar en costo_unitario, no en precio_unitario.
        """
        precio = cls._numero(item.precio_unitario)
        costo = cls._numero(item.costo_unitario)
        if clase_documento in _CLASES_COMPRA:
            return costo if costo > 0 else precio
        return precio if precio > 0 else costo

    @staticmethod
    def _numero(valor) -> float:
        if valor is None:
            return 0.0
        if isinstance(valor, Decimal):
            return float(valor)
        return float(valor)
