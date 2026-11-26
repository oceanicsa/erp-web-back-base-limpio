"""
Cliente (tercero) checkout tienda virtual.
"""

from __future__ import annotations

import re
from typing import Any

from ewoa.common.errors.errores_tercero import TerceroAlreadyExistsError
from ewoa.common.models.tercero import Tercero, TerceroEmail, TerceroTelefono
from ewoa.common.serializers.tercero import TerceroError as SerializerTerceroError
from ewoa.common.serializers.tercero import TerceroCreateSerializer
from ewoa.common.services.tercero_services import TerceroService
from ewoa.facturacion_qr.errors.errores_facturacion_qr import (
    FacturacionQrValidationError,
)
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
    FacturacionQrTokenResolver,
)
from ewoa.inventory.models.documentos import Documento
from ewoa.pos.services.item_documento_services import PosItemDocumentoService
from ewoa.pos_qr.services.qr_actor import get_qr_service_user

_DUP_KEY_RE = re.compile(
    r"Key \((?P<field>[^)]+)\)=\((?P<value>[^)]+)\) already exists",
    re.IGNORECASE,
)


class FacturacionQrTerceroService:
    _NOMBRE_MAX = 30

    @classmethod
    def _trunc_nombre(cls, value: str | None) -> str:
        return (value or "").strip()[: cls._NOMBRE_MAX]

    @classmethod
    def _nombres_tercero_payload(  # pylint: disable=too-many-return-statements
        cls, data: dict[str, Any]
    ) -> dict[str, str]:
        """Parte nombre completo en campos ERP (máx.

        30 c/u, TER_009).
        """
        if data.get("primer_nombre") or data.get("primerNombre"):
            out = {
                "primerNombre": cls._trunc_nombre(
                    data.get("primer_nombre") or data.get("primerNombre")
                ),
            }
            for src, key in (
                ("segundo_nombre", "segundoNombre"),
                ("segundoNombre", "segundoNombre"),
                ("apellido", "apellido"),
                ("apellido_1", "apellido"),
                ("segundo_apellido", "segundoApellido"),
                ("segundoApellido", "segundoApellido"),
            ):
                if data.get(src):
                    out[key] = cls._trunc_nombre(str(data.get(src)))
            return out

        nombre = str(data.get("nombre") or "").strip()
        apellido = str(data.get("apellido") or "").strip()
        if nombre and apellido:
            return {
                "primerNombre": cls._trunc_nombre(nombre),
                "apellido": cls._trunc_nombre(apellido),
            }

        partes = [p for p in nombre.split() if p]
        if not partes:
            return {"primerNombre": ""}
        if len(partes) == 1:
            return {"primerNombre": cls._trunc_nombre(partes[0])}
        if len(partes) == 2:
            return {
                "primerNombre": cls._trunc_nombre(partes[0]),
                "apellido": cls._trunc_nombre(partes[1]),
            }
        if len(partes) == 3:
            return {
                "primerNombre": cls._trunc_nombre(partes[0]),
                "apellido": cls._trunc_nombre(partes[1]),
                "segundoApellido": cls._trunc_nombre(partes[2]),
            }
        return {
            "primerNombre": cls._trunc_nombre(partes[0]),
            "segundoNombre": cls._trunc_nombre(partes[1]),
            "apellido": cls._trunc_nombre(partes[2]),
            "segundoApellido": cls._trunc_nombre(" ".join(partes[3:])),
        }

    @classmethod
    def _validar_campos_opcionales(cls, data: dict[str, Any]) -> None:
        config = FacturacionQrConfigService.get_or_create_config()
        permitidos = set(config.campos_opcionales_formulario or [])
        cab_req = 0
        if config.tipo_documento_id and config.tipo_documento:
            cab_req = int(getattr(config.tipo_documento, "cab_req_domicilio", 0) or 0)
        if cab_req:
            permitidos.add("direccion")
        for key in (
            "direccion",
            "telefono_fijo",
            "fecha_nacimiento",
            "observacion_pedido",
        ):
            if key in data and data.get(key) and key not in permitidos:
                raise FacturacionQrValidationError(
                    detail={
                        "message": "Campo no habilitado en configuración",
                        "errors": [
                            {
                                "code": "FQR_002",
                                "field": key,
                            }
                        ],
                    }
                )

    @classmethod
    def _parse_dup_integrity(cls, raw_error: str | None) -> tuple[str, str] | None:
        if not raw_error:
            return None
        match = _DUP_KEY_RE.search(raw_error)
        if not match:
            return None
        return match.group("field").strip(), match.group("value").strip()

    @classmethod
    def _buscar_tercero_existente(
        cls,
        identificacion: str,
        correo: str,
        raw_error: str | None = None,
    ) -> Tercero | None:
        ident = identificacion.strip()
        if ident:
            tercero = Tercero.objects.filter(identificacion=ident).first()
            if tercero:
                return tercero
            tercero = Tercero.objects.filter(identificacion__iexact=ident).first()
            if tercero:
                return tercero
        if correo:
            row = (
                TerceroEmail.objects.filter(email__iexact=correo.strip())
                .select_related("tercero")
                .first()
            )
            if row:
                return row.tercero
        parsed = cls._parse_dup_integrity(raw_error)
        if not parsed:
            return None
        field, value = parsed
        if field == "descripcion":
            return Tercero.objects.filter(descripcion=value).first()
        if field == "identificacion":
            return Tercero.objects.filter(identificacion=value).first()
        if field == "telefono":
            row = (
                TerceroTelefono.objects.filter(telefono=value)
                .select_related("tercero")
                .first()
            )
            if row:
                return row.tercero
        return None

    @classmethod
    def _sync_contacto_qr(
        cls, tercero: Tercero, correo: str, telefono: str | None
    ) -> None:
        if correo:
            email_row, created = TerceroEmail.objects.get_or_create(
                tercero=tercero,
                email=correo,
                defaults={
                    "envio_informes": True,
                    "envio_factura_electronica": True,
                },
            )
            if not created and not email_row.envio_factura_electronica:
                email_row.envio_factura_electronica = True
                email_row.save(update_fields=["envio_factura_electronica"])
        if (
            telefono
            and not TerceroTelefono.objects.filter(
                tercero=tercero, telefono=telefono
            ).exists()
        ):
            TerceroTelefono.objects.create(
                tercero=tercero,
                telefono=telefono,
                etiqueta="Principal",
                es_whatsapp=False,
            )

    @classmethod
    def _descripcion_prevista(cls, payload: dict[str, Any]) -> str:
        partes = []
        for key in ("primerNombre", "segundoNombre", "apellido", "segundoApellido"):
            val = str(payload.get(key) or "").strip()
            if val:
                partes.append(val)
        if partes:
            return " ".join(partes)
        return str(payload.get("descripcion") or payload.get("nit") or "").strip()

    @classmethod
    def _payload_crear_tercero_qr(
        cls, data: dict[str, Any], identificacion: str, tipo_id: Any, correo: str
    ) -> dict[str, Any]:
        nombres = cls._nombres_tercero_payload(data)
        nombre_completo = (
            nombre if (nombre := str(data.get("nombre") or "").strip()) else ""
        )
        return {
            "nit": identificacion,
            "docType": int(tipo_id),
            "tipo_identificacion": int(tipo_id),
            **nombres,
            "descripcion": data.get("razon_social")
            or data.get("nombre_completo")
            or nombre_completo
            or identificacion,
            "ciudad": data.get("ciudad_id") or data.get("ciudad"),
            "email": correo,
            "emailFe": correo,
            "telefono": data.get("celular") or data.get("telefono"),
            "es_cliente": True,
        }

    @classmethod
    def resolve_or_create(
        cls,
        user,
        data: dict[str, Any],
        *,
        solo_documento: bool = False,
    ) -> Tercero:
        identificacion = str(
            data.get("numero_documento") or data.get("identificacion") or ""
        ).strip()
        tipo_id = data.get("tipo_identificacion_id") or data.get("tipo_identificacion")
        if not identificacion or not tipo_id:
            raise FacturacionQrValidationError(
                detail={
                    "message": "Tipo y número de documento son obligatorios",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "field": "identificacion",
                        }
                    ],
                }
            )

        correo = str(data.get("correo") or data.get("email") or "").strip()
        telefono = (
            str(data.get("celular") or data.get("telefono") or "").strip() or None
        )

        correo_busqueda = "" if solo_documento else correo
        existente = cls._buscar_tercero_existente(identificacion, correo_busqueda)
        if existente:
            cls._sync_contacto_qr(existente, correo, telefono)
            return existente

        payload = cls._payload_crear_tercero_qr(data, identificacion, tipo_id, correo)
        if not solo_documento:
            descripcion = cls._descripcion_prevista(payload)
            if descripcion:
                por_descripcion = Tercero.objects.filter(
                    descripcion=descripcion
                ).first()
                if por_descripcion:
                    cls._sync_contacto_qr(por_descripcion, correo, telefono)
                    return por_descripcion

        serializer = TerceroCreateSerializer(data=payload)
        try:
            result = TerceroService.create_tercero(user, serializer)
        except (TerceroAlreadyExistsError, SerializerTerceroError) as exc:
            raw = getattr(exc, "raw_error", None)
            if solo_documento:
                tercero = cls._buscar_tercero_existente(identificacion, "", None)
                if tercero:
                    cls._sync_contacto_qr(tercero, correo, telefono)
                    return tercero
                parsed = cls._parse_dup_integrity(raw)
                if parsed and parsed[0] == "descripcion":
                    desc_base = str(payload.get("descripcion") or identificacion)
                    payload_dup = dict(payload)
                    payload_dup["descripcion"] = f"{desc_base} ({identificacion})"
                    serializer_dup = TerceroCreateSerializer(data=payload_dup)
                    try:
                        result = TerceroService.create_tercero(user, serializer_dup)
                    except (
                        TerceroAlreadyExistsError,
                        SerializerTerceroError,
                    ) as retry_exc:
                        raise FacturacionQrValidationError(
                            detail={
                                "message": "No se pudo registrar el cliente",
                                "errors": [{"code": "FQR_002", "field": "tercero"}],
                            }
                        ) from retry_exc
                else:
                    raise FacturacionQrValidationError(
                        detail={
                            "message": "No se pudo registrar el cliente",
                            "errors": [{"code": "FQR_002", "field": "tercero"}],
                        }
                    ) from exc
            else:
                tercero = cls._buscar_tercero_existente(
                    identificacion, correo_busqueda, raw
                )
                if tercero:
                    cls._sync_contacto_qr(tercero, correo, telefono)
                    return tercero
                raise FacturacionQrValidationError(
                    detail={
                        "message": "No se pudo registrar el cliente",
                        "errors": [{"code": "FQR_002", "field": "tercero"}],
                    }
                ) from exc

        tercero_id = (result.get("data") or {}).get("id")
        if not tercero_id:
            raise FacturacionQrValidationError(
                detail={
                    "message": "No se pudo crear el cliente",
                    "errors": [{"code": "FQR_002", "field": "tercero"}],
                }
            )
        return Tercero.objects.get(pk=tercero_id)

    @classmethod
    def aplicar_datos_documento(
        cls, token: str, documento_id: int, data: dict[str, Any]
    ) -> dict[str, Any]:
        ctx = FacturacionQrTokenResolver.resolve(token, bind_tenant=True, public=True)
        documento = Documento.objects.filter(pk=documento_id).first()
        if not documento or not PosItemDocumentoService.documento_es_tienda_virtual(
            documento
        ):
            raise FacturacionQrValidationError(
                detail={
                    "message": "Documento no encontrado",
                    "errors": [{"code": "FQR_002", "field": "documento_id"}],
                }
            )
        # pylint: disable=protected-access
        if not PosItemDocumentoService.documento_pertenece_token_tienda(
            documento, token
        ):
            raise FacturacionQrValidationError(
                detail={
                    "message": "Documento no pertenece a la sesión",
                    "errors": [{"code": "FQR_002", "field": "documento_id"}],
                }
            )
        if documento.qr_pagado:
            raise FacturacionQrValidationError(
                detail={
                    "message": "El pedido ya fue pagado",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "message": "No puede modificar los datos del cliente",
                            "field": "documento_id",
                        }
                    ],
                }
            )

        cls._validar_campos_opcionales(data)
        cab_req = int(getattr(documento.tipo_de_documento, "cab_req_domicilio", 0) or 0)
        if cab_req and not str(data.get("direccion") or "").strip():
            raise FacturacionQrValidationError(
                detail={
                    "message": "La dirección de entrega es obligatoria",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "field": "direccion",
                        }
                    ],
                }
            )

        actor = get_qr_service_user(empresa_id=ctx.empresa_id)
        tercero = cls.resolve_or_create(actor, data)
        documento.tercero_id = tercero.id
        update_fields = ["tercero_id"]
        if data.get("direccion"):
            documento.despacho_direccion = str(data.get("direccion"))[:500]
            update_fields.append("despacho_direccion")
        if ctx.domiciliario_id and getattr(
            documento.tipo_de_documento, "cab_req_domicilio", 0
        ):
            documento.domiciliario_id = ctx.domiciliario_id
            update_fields.append("domiciliario_id")
        obs_extra = data.get("observacion_pedido")
        if obs_extra:
            base = documento.observaciones or ""
            documento.observaciones = f"{base} | Obs: {obs_extra}".strip()
            update_fields.append("observaciones")
        documento.save(update_fields=update_fields)
        return {
            "message": "Datos del cliente registrados",
            "data": {
                "documento_id": documento.id,
                "tercero_id": tercero.id,
            },
        }
