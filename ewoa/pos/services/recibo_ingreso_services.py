"""
Lógica de negocio: recibos de ingreso POS.
"""

from __future__ import annotations

from io import BytesIO
from typing import TYPE_CHECKING

from django.db import IntegrityError, transaction
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.pos.errors.errores_recibo_ingreso import (
    PosReciboIngresoAnuladoNoEditableError,
    PosReciboIngresoNotFoundError,
    PosReciboIngresoNumeroDuplicadoError,
    PosReciboIngresoPermissionError,
    PosReciboIngresoRequiredFieldError,
    PosReciboIngresoValorInvalidoError,
)
from ewoa.pos.models.recibos_ingreso_egreso import (
    PosConsecutivoReciboIngreso,
    PosReciboIngreso,
)
from ewoa.pos.serializers.recibo_ingreso import PosReciboIngresoReadSerializer
from ewoa.pos.services.recibo_base_service import ReciboBaseService
from ewoa.pos.services.validaciones_comunes import (
    exige_recibo_en_dia_aperturado_actual,
    get_bodega_existe_y_activa,
    get_forma_pago_activa,
    get_tercero_activo,
    get_vendedor_activo,
    obtener_fecha_control_diario_aperturado_o_error,
    periodo_de_fecha_esta_abierto,
)
from ewoa.pos.utils.coercion import is_blank
from ewoa.utils.formatters import formato_colombiano
from ewoa.utils.request_parsers import parse_int_param

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class PosReciboIngresoService(ReciboBaseService):
    PERMISSION_MAP = {
        "create": "pos.add_posreciboingreso",
        "read": "pos.view_posreciboingreso",
        "update": "pos.change_posreciboingreso",
        "delete": "pos.delete_posreciboingreso",
    }
    PERMISSION_ERROR = PosReciboIngresoPermissionError
    REQUIRED_FIELD_ERROR = PosReciboIngresoRequiredFieldError
    VALOR_INVALIDO_ERROR = PosReciboIngresoValorInvalidoError
    RECIBO_MODEL = PosReciboIngreso

    @staticmethod
    def _build_row(recibo: PosReciboIngreso) -> dict:
        return PosReciboIngresoReadSerializer(recibo).data

    @classmethod
    def _response_item(cls, message: str, recibo: PosReciboIngreso) -> dict:
        return {"message": message, "data": cls._build_row(recibo)}

    @staticmethod
    def obtener_numero_sugerido(user: AbstractUser, bodega_id: int) -> int:
        """Peek del siguiente número (no incrementa; informativo para el alta)."""
        PosReciboIngresoService.validate_permissions(user, "create")
        bodega = get_bodega_existe_y_activa(
            PosReciboIngresoService._parse_int_id(bodega_id, "bodega")
        )
        return PosConsecutivoReciboIngreso.peek_siguiente_consecutivo(bodega.id)

    @staticmethod
    @atomic_tenant
    def create_recibo(user: AbstractUser, data: dict) -> dict:
        PosReciboIngresoService.validate_permissions(user, "create")
        PosReciboIngresoService._validate_create_payload(data)

        bodega_id = PosReciboIngresoService._parse_int_id(data["bodega"], "bodega")
        tercero_id = PosReciboIngresoService._parse_int_id(data["tercero"], "tercero")
        vendedor_id = PosReciboIngresoService._parse_int_id(
            data["vendedor"], "vendedor"
        )
        forma_id = PosReciboIngresoService._parse_int_id(
            data["forma_de_pago"], "forma_de_pago"
        )

        bodega = get_bodega_existe_y_activa(bodega_id)
        fecha_op = obtener_fecha_control_diario_aperturado_o_error(bodega.id)
        periodo_de_fecha_esta_abierto(fecha_op)

        tercero = get_tercero_activo(tercero_id)
        vendedor = get_vendedor_activo(vendedor_id)
        forma = get_forma_pago_activa(forma_id)
        valor = PosReciboIngresoService._parse_valor_entero_positivo(data["valor"])
        observaciones = data.get("observaciones")
        if observaciones is None:
            observaciones = ""
        else:
            observaciones = str(observaciones)

        siguiente = PosConsecutivoReciboIngreso.tomar_siguiente_consecutivo(
            bodega.id,
            numero_solicitado=PosReciboIngresoService._numero_solicitado_opcional(data),
        )
        try:
            recibo = PosReciboIngreso.objects.create(
                bodega=bodega,
                numero=siguiente,
                fecha=fecha_op,
                tercero=tercero,
                vendedor=vendedor,
                forma_de_pago=forma,
                valor=valor,
                observaciones=observaciones,
                anulado=False,
                usuario=user,
            )
        except IntegrityError as exc:
            raise PosReciboIngresoNumeroDuplicadoError() from exc
        recibo.refresh_from_db()
        from ewoa.pos.services.pos_recibo_interfaz_contabilidad_service import (
            PosReciboInterfazContabilidadService,
        )

        contabilidad = PosReciboInterfazContabilidadService.encolar_si_aplica(
            user, recibo
        )
        out = PosReciboIngresoService._response_item(
            "Recibo creado exitosamente", recibo
        )
        out["contabilidad"] = contabilidad
        return out

    @staticmethod
    @atomic_tenant
    def update_recibo(user: AbstractUser, pk: int, data: dict) -> dict:
        PosReciboIngresoService.validate_permissions(user, "update")
        PosReciboIngresoService._validate_update_payload(data)

        try:
            recibo = PosReciboIngresoService._get_for_update(pk)
        except PosReciboIngreso.DoesNotExist:
            raise PosReciboIngresoNotFoundError()

        if recibo.anulado:
            raise PosReciboIngresoAnuladoNoEditableError()

        exige_recibo_en_dia_aperturado_actual(recibo.bodega_id, recibo.fecha)
        periodo_de_fecha_esta_abierto(recibo.fecha)

        tercero_id = PosReciboIngresoService._parse_int_id(data["tercero"], "tercero")
        vendedor_id = PosReciboIngresoService._parse_int_id(
            data["vendedor"], "vendedor"
        )
        forma_id = PosReciboIngresoService._parse_int_id(
            data["forma_de_pago"], "forma_de_pago"
        )

        recibo.tercero = get_tercero_activo(tercero_id)
        recibo.vendedor = get_vendedor_activo(vendedor_id)
        recibo.forma_de_pago = get_forma_pago_activa(forma_id)
        recibo.valor = PosReciboIngresoService._parse_valor_entero_positivo(
            data["valor"]
        )
        obs = data.get("observaciones")
        recibo.observaciones = "" if obs is None else str(obs)
        recibo.save(
            update_fields=[
                "tercero",
                "vendedor",
                "forma_de_pago",
                "valor",
                "observaciones",
                "updated_at",
            ]
        )
        recibo.refresh_from_db()
        return PosReciboIngresoService._response_item(
            "Recibo modificado exitosamente", recibo
        )

    @staticmethod
    @atomic_tenant
    def anular_recibo(user: AbstractUser, pk: int, data: dict) -> dict:
        PosReciboIngresoService.validate_permissions(user, "update")
        if is_blank(data.get("motivo")):
            raise PosReciboIngresoRequiredFieldError(campo="motivo")

        try:
            recibo = PosReciboIngresoService._get_for_update(pk)
        except PosReciboIngreso.DoesNotExist:
            raise PosReciboIngresoNotFoundError()

        if recibo.anulado:
            raise PosReciboIngresoAnuladoNoEditableError()

        exige_recibo_en_dia_aperturado_actual(recibo.bodega_id, recibo.fecha)
        periodo_de_fecha_esta_abierto(recibo.fecha)

        motivo = str(data["motivo"]).strip()
        sufijo = f"(Motivo anulación: {motivo})"
        base = (recibo.observaciones or "").strip()
        recibo.observaciones = f"{base} {sufijo}".strip() if base else sufijo
        recibo.anulado = True
        recibo.save(update_fields=["observaciones", "anulado", "updated_at"])
        recibo.refresh_from_db()
        from ewoa.contabilidad.constants.eventos_contabilidad import (
            ORIGEN_POS,
            TIPO_RECIBO_POS_INGRESO,
        )
        from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
            ReversionInterfazContabilidadService,
        )

        ReversionInterfazContabilidadService.encolar_si_aplica(
            user,
            origen=ORIGEN_POS,
            referencia_id=recibo.id,
            tipo_recibo_pos=TIPO_RECIBO_POS_INGRESO,
        )
        return PosReciboIngresoService._response_item(
            "Recibo anulado exitosamente", recibo
        )

    @staticmethod
    @atomic_tenant
    def delete_recibo(user: AbstractUser, pk: int) -> dict:
        PosReciboIngresoService.validate_permissions(user, "delete")
        try:
            recibo = PosReciboIngresoService._get_for_update(pk)
        except PosReciboIngreso.DoesNotExist:
            raise PosReciboIngresoNotFoundError()

        exige_recibo_en_dia_aperturado_actual(recibo.bodega_id, recibo.fecha)
        periodo_de_fecha_esta_abierto(recibo.fecha)
        payload = PosReciboIngresoService._build_row(recibo)
        PosConsecutivoReciboIngreso.decrementar_si_ultimo(
            bodega_id=recibo.bodega_id,
            numero_recibo_eliminado=recibo.numero,
        )
        recibo.delete()
        return {
            "message": "Recibo eliminado exitosamente",
            "data": payload,
        }

    @staticmethod
    def get_recibo(user: AbstractUser, pk: int) -> dict:
        PosReciboIngresoService.validate_permissions(user, "read")
        try:
            recibo = PosReciboIngresoService._base_qs().get(id=pk)
        except PosReciboIngreso.DoesNotExist:
            raise PosReciboIngresoNotFoundError()
        return {
            "message": "Información del Recibo de Ingreso",
            "data": PosReciboIngresoReadSerializer(recibo).data,
        }

    @staticmethod
    def _payload_tirilla_recibo_ingreso(recibo: PosReciboIngreso) -> dict:
        v = recibo.vendedor
        fp = recibo.forma_de_pago
        u = recibo.usuario
        creado = getattr(recibo, "created_at", None)
        if creado is not None:
            creado_local = timezone.localtime(creado)
            fecha_hora_registro_txt = f"{creado_local.strftime('%d/%m/%Y')} {creado_local.strftime('%H:%M:%S')}"
        else:
            fecha_hora_registro_txt = "—"
        usuario_txt = (
            getattr(u, "username_sin_prefijo", None) or getattr(u, "username", None)
            if u
            else "—"
        ) or "—"
        return {
            "bodega_id": recibo.bodega_id,
            "bodega_descripcion": getattr(recibo.bodega, "descripcion", None) or "—",
            "bodega_prefijo": getattr(recibo.bodega, "prefijo", None),
            "numero": recibo.numero,
            "fecha_recibo_txt": recibo.fecha.strftime("%d/%m/%Y"),
            "tercero_nombre": PosReciboIngresoService._nombre_tercero_recibo(recibo),
            "tercero_identificacion": (
                (recibo.tercero.identificacion or "—") if recibo.tercero else "—"
            ),
            "vendedor_nombre": (v.nombre if v else "—"),
            "forma_pago_descripcion": ((fp.descripcion or "—") if fp else "—"),
            "valor_fmt": formato_colombiano(recibo.valor, 4),
            "observaciones": (recibo.observaciones or "").strip(),
            "anulado": recibo.anulado,
            "usuario_registro_txt": usuario_txt,
            "fecha_hora_registro_txt": fecha_hora_registro_txt,
        }

    @classmethod
    def pdf_listado_carta_desde_peticion(cls, user, request):
        return super().pdf_listado_carta_desde_peticion(
            user,
            request,
            titulo_informe="Recibos de ingreso POS",
            filename_slug="informe_recibos_ingreso_pos",
        )

    @staticmethod
    def pdf_tirilla_desde_peticion(user: AbstractUser, request) -> FileResponse:
        """
        PDF en formato tirilla POS (misma estética que precuenta / cuadre de caja).
        Requiere ``numero`` y ``bodega`` o ``bodega_id`` en query params.
        """
        PosReciboIngresoService.validate_permissions(user, "read")
        qp = request.query_params
        numero = parse_int_param(qp, "numero")
        bodega_id = parse_int_param(qp, "bodega")
        if bodega_id is None:
            bodega_id = parse_int_param(qp, "bodega_id")
        if numero is None:
            raise PosReciboIngresoRequiredFieldError(campo="numero")
        if bodega_id is None:
            raise PosReciboIngresoRequiredFieldError(campo="bodega")

        recibo = (
            PosReciboIngreso.objects.select_related(
                "bodega",
                "tercero",
                "vendedor",
                "forma_de_pago",
                "usuario",
            )
            .filter(bodega_id=bodega_id, numero=numero)
            .first()
        )
        if recibo is None:
            raise PosReciboIngresoNotFoundError(
                detail={
                    "message": "No se halló recibo de ingreso",
                    "errors": [
                        {
                            "code": "RECING_003",
                            "message": (
                                "No existe recibo con ese número para la bodega indicada"
                            ),
                            "solution": "Verifique número y bodega",
                            "field": "numero",
                        }
                    ],
                }
            )

        payload = PosReciboIngresoService._payload_tirilla_recibo_ingreso(recibo)
        ancho_util = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        obs = payload.get("observaciones") or ""
        chars_por_linea = max(28, int(ancho_util * 0.55))
        extra_lineas = (len(obs) + chars_por_linea - 1) // chars_por_linea if obs else 0
        extra_lineas = min(extra_lineas, 30)
        lineas = 30 + extra_lineas
        if recibo.anulado:
            lineas += 3

        tirilla = DocumentoImpresionService.contexto_tirilla_pos_altura_lineas(
            lineas_estimadas=lineas,
            alto_min_mm=118,
        )
        dummy = type("R", (), {"user": user})()
        ahora = timezone.localtime()
        ctx = {
            **tirilla,
            "empresa": DocumentoImpresionService.get_datos_empresa(dummy),
            "logo_base64": DocumentoImpresionService.get_logo(dummy),
            "payload": payload,
            "fecha_impresion_txt": ahora.strftime("%d/%m/%Y"),
            "hora_impresion_txt": ahora.strftime("%H:%M:%S"),
        }
        html = render_to_string("pdf_templates/recibo_ingreso_pos_tirilla.html", ctx)
        pdf_bytes = HTML(string=html).write_pdf()
        fname = f"recibo_ingreso_b{bodega_id}_n{numero}.pdf"
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp
