"""
Registro y anulación de abonos en documentos Separado.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any, Dict, List, Optional

from django.contrib.auth.models import AbstractUser
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _
from weasyprint import HTML

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.errors.errores_documento import (
    DocumentoAnuladoError,
    DocumentoNotFoundError,
)
from ewoa.inventory.errors.errores_forma_pago import FormaPagoInactiveError
from ewoa.inventory.errors.errores_separado_abono import (
    SeparadoAbonoNotFoundError,
    SeparadoAbonoPermissionError,
    SeparadoAbonoReglaNegocioError,
)
from ewoa.inventory.models.documentos import Documento, EstadoSeparadoChoices
from ewoa.inventory.models.separado import DocumentoSeparadoAbono
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.separado_documento_service import SeparadoDocumentoService
from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboIngreso
from ewoa.pos.services.validaciones_comunes import (
    exige_recibo_en_dia_aperturado_actual,
    get_bodega_existe_y_activa,
    get_forma_pago_activa,
    obtener_fecha_control_diario_aperturado_o_error,
)
from ewoa.utils.formatters import formato_colombiano
from ewoa.utils.request_parsers import parse_int_param


class SeparadoAbonoService:
    @staticmethod
    def validate_permissions(user: AbstractUser, action: str = "create") -> None:
        if not user or not user.is_authenticated:
            raise SeparadoAbonoPermissionError(action)
        if user.is_superuser:
            return
        perms = {
            "create": "inventory.add_documentopago",
            "read": "inventory.view_documentopago",
            "anular": "inventory.change_documentopago",
        }
        codename = perms.get(action, perms["create"])
        if not user.has_perm(codename):
            raise SeparadoAbonoPermissionError(action)

    @staticmethod
    def _parse_valor(raw) -> Decimal:
        try:
            valor = Decimal(str(raw))
        except (InvalidOperation, TypeError):
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_010",
                "El valor del abono no es válido.",
                "Envíe un monto numérico mayor a cero.",
                "valor",
            )
        if valor <= 0:
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_010",
                "El valor del abono debe ser mayor a cero.",
                "Corrija el monto.",
                "valor",
            )
        return valor

    @staticmethod
    def _resolver_bodega(documento: Documento, bodega_id: Optional[int]):
        bodega_ids = list(
            documento.documentos_items.filter(bodega_id__isnull=False)
            .values_list("bodega_id", flat=True)
            .distinct()
        )
        if bodega_id not in (None, ""):
            return get_bodega_existe_y_activa(int(bodega_id))
        if len(bodega_ids) > 1:
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_011",
                "El separado tiene líneas en varias bodegas.",
                "Indique bodega_id en el abono.",
                "bodega_id",
            )
        if len(bodega_ids) == 1:
            return get_bodega_existe_y_activa(bodega_ids[0])
        item = (
            documento.documentos_items.filter(bodega_id__isnull=False)
            .select_related("bodega")
            .order_by("id")
            .first()
        )
        if item and item.bodega_id:
            return item.bodega
        raise SeparadoAbonoReglaNegocioError(
            "SEPAB_011",
            "No se pudo determinar la bodega del separado.",
            "Indique bodega_id o agregue líneas con bodega.",
            "bodega_id",
        )

    @staticmethod
    def _generar_numero_recibo(bodega_id: int) -> str:
        numero = PosConsecutivoReciboIngreso.tomar_siguiente_consecutivo(bodega_id)
        return f"RC-{numero:04d}"

    @classmethod
    def _validar_documento_para_abono(cls, documento: Documento) -> None:
        if not SeparadoDocumentoService.es_documento_separado(documento):
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_020",
                "El documento no es un separado.",
                "Use un documento de clase Separado.",
                "documento_id",
            )
        if documento.anulado:
            raise DocumentoAnuladoError(accion="registrar abono")
        if documento.estado_separado not in (
            EstadoSeparadoChoices.ACTIVO,
            None,
        ):
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_021",
                "Solo un separado activo puede recibir abonos.",
                "Verifique el estado del separado.",
                "estado_separado",
            )

    @classmethod
    def _validar_documento_para_anular_abono(cls, documento: Documento) -> None:
        if not SeparadoDocumentoService.es_documento_separado(documento):
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_020",
                "El documento no es un separado.",
                "Use un documento de clase Separado.",
                "documento_id",
            )
        if documento.anulado:
            raise DocumentoAnuladoError(accion="anular abono")
        if documento.estado_separado in (
            EstadoSeparadoChoices.FACTURADO,
            EstadoSeparadoChoices.CANCELADO,
        ):
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_022",
                "No se puede anular abonos en este estado del separado.",
                "El separado ya está facturado o cancelado.",
                "estado_separado",
            )

    @classmethod
    @atomic_tenant
    def registrar_abono(
        cls,
        user: AbstractUser,
        documento_id: int,
        data: Dict[str, Any],
    ) -> Dict[str, Any]:
        cls.validate_permissions(user, "create")
        try:
            documento = (
                Documento.objects.select_for_update()
                .select_related("tipo_de_documento")
                .get(id=documento_id)
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        from ewoa.pos.services.proceso_diario_operacion_service import (
            ProcesoDiarioOperacionService,
        )

        ProcesoDiarioOperacionService.validar_dia_abierto_si_proceso_diario(
            user, documento.tipo_de_documento
        )

        cls._validar_documento_para_abono(documento)
        valor = cls._parse_valor(data.get("valor"))
        saldo = SeparadoDocumentoService.saldo_pendiente(documento)
        if valor > saldo:
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_030",
                "El abono no puede superar el saldo pendiente.",
                _("Saldo pendiente: %(saldo)s.") % {"saldo": saldo},
                "valor",
            )

        forma_id = data.get("forma_pago_id") or data.get("forma_pago")
        if not forma_id:
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_012",
                "La forma de pago es obligatoria.",
                "Seleccione una forma de pago activa.",
                "forma_pago_id",
            )
        try:
            forma = get_forma_pago_activa(int(forma_id))
        except FormaPagoInactiveError:
            raise
        if not forma.para_ventas:
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_013",
                "La forma de pago no está habilitada para ventas.",
                "Elija una forma de pago para ventas.",
                "forma_pago_id",
            )

        bodega = cls._resolver_bodega(documento, data.get("bodega_id"))
        fecha_op = obtener_fecha_control_diario_aperturado_o_error(bodega.id)
        numero_recibo = cls._generar_numero_recibo(bodega.id)
        observacion = str(data.get("observacion") or "")[:500]

        abono = DocumentoSeparadoAbono.objects.create(
            documento=documento,
            bodega=bodega,
            fecha=fecha_op,
            forma_pago=forma,
            valor=valor,
            numero_recibo=numero_recibo,
            usuario=user,
            observacion=observacion,
        )
        SeparadoDocumentoService.recalcular_estado_por_abonos(documento)
        documento.refresh_from_db(fields=["estado_separado"])
        return {
            "message": "Abono registrado",
            "data": cls._serializar_abono(abono, documento),
        }

    @classmethod
    @atomic_tenant
    def anular_abono(
        cls,
        user: AbstractUser,
        documento_id: int,
        abono_id: int,
        observacion: str = "",
    ) -> Dict[str, Any]:
        cls.validate_permissions(user, "anular")
        try:
            documento = (
                Documento.objects.select_for_update()
                .select_related("tipo_de_documento")
                .get(id=documento_id)
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        cls._validar_documento_para_anular_abono(documento)

        abono = (
            DocumentoSeparadoAbono.objects.select_for_update()
            .filter(id=abono_id, documento_id=documento.id)
            .first()
        )
        if not abono:
            raise SeparadoAbonoNotFoundError()
        if abono.anulado:
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_040",
                "El abono ya está anulado.",
                "Seleccione otro abono.",
                "abono_id",
            )
        if abono.bodega_id and abono.fecha:
            exige_recibo_en_dia_aperturado_actual(abono.bodega_id, abono.fecha)

        abono.anulado = True
        abono.observacion = (observacion or abono.observacion or "")[:500]
        abono.save(update_fields=["anulado", "observacion", "updated_at"])
        SeparadoDocumentoService.recalcular_estado_por_abonos(documento)
        documento.refresh_from_db(fields=["estado_separado"])
        return {
            "message": "Abono anulado",
            "data": cls._serializar_abono(abono, documento),
        }

    @classmethod
    def listar_abonos(cls, user: AbstractUser, documento_id: int) -> Dict[str, Any]:
        cls.validate_permissions(user, "read")
        if not Documento.objects.filter(id=documento_id).exists():
            raise DocumentoNotFoundError()
        abonos = (
            DocumentoSeparadoAbono.objects.filter(documento_id=documento_id)
            .select_related("forma_pago", "usuario", "bodega")
            .order_by("-created_at")
        )
        doc = Documento.objects.filter(id=documento_id).first()
        filas = [cls._serializar_abono(a, doc) for a in abonos]
        saldo = SeparadoDocumentoService.saldo_pendiente(doc) if doc else Decimal("0")
        abonado = SeparadoDocumentoService.total_abonado_vigente(documento_id)
        return {
            "message": "Abonos del separado",
            "data": {
                "abonos": filas,
                "total_abonado": str(abonado),
                "saldo_pendiente": str(saldo),
                "estado_separado": (doc.estado_separado if doc is not None else None),
            },
        }

    @staticmethod
    def _serializar_abono(
        abono: DocumentoSeparadoAbono,
        documento: Optional[Documento],
    ) -> Dict[str, Any]:
        fecha_registro = abono.created_at.date() if abono.created_at else abono.fecha
        return {
            "id": abono.id,
            "documento_id": abono.documento_id,
            "forma_pago_id": abono.forma_pago_id,
            "forma_pago_descripcion": abono.forma_pago.descripcion,
            "valor": str(abono.valor),
            "numero_recibo": abono.numero_recibo,
            "anulado": abono.anulado,
            "observacion": abono.observacion,
            "bodega_id": abono.bodega_id,
            "usuario_id": abono.usuario_id,
            "fecha": fecha_registro.isoformat() if fecha_registro else None,
            "fecha_operacion_caja": (abono.fecha.isoformat() if abono.fecha else None),
            "created_at": abono.created_at.isoformat() if abono.created_at else None,
            "estado_separado": (documento.estado_separado if documento else None),
        }

    @classmethod
    def abonos_cuadre_por_bodega_fecha(
        cls, bodega_id: int, fecha
    ) -> List[DocumentoSeparadoAbono]:
        return list(
            DocumentoSeparadoAbono.objects.filter(
                bodega_id=bodega_id,
                anulado=False,
                fecha=fecha,
            ).select_related("forma_pago")
        )

    @staticmethod
    def _nombre_tercero_documento(documento: Documento) -> str:
        t = documento.tercero
        if not t:
            return "—"
        partes = [
            p
            for p in (
                getattr(t, "nombre_1", None) or "",
                getattr(t, "nombre_2", None) or "",
                getattr(t, "apellido_1", None) or "",
                getattr(t, "apellido_2", None) or "",
            )
            if p
        ]
        return " ".join(partes).strip() or "—"

    @staticmethod
    def _payload_tirilla_abono(
        abono: DocumentoSeparadoAbono,
        documento: Documento,
    ) -> Dict[str, Any]:
        fp = abono.forma_pago
        u = abono.usuario
        v = documento.vendedor
        bodega = abono.bodega
        creado = getattr(abono, "created_at", None)
        if creado is not None:
            creado_local = timezone.localtime(creado)
            fecha_hora_registro_txt = (
                f"{creado_local.strftime('%d/%m/%Y')} "
                f"{creado_local.strftime('%H:%M:%S')}"
            )
        else:
            fecha_hora_registro_txt = "—"
        usuario_txt = (
            getattr(u, "username_sin_prefijo", None) or getattr(u, "username", None)
            if u
            else "—"
        ) or "—"
        fecha_abono = abono.fecha or documento.fecha
        saldo = SeparadoDocumentoService.saldo_pendiente(documento)
        total_sep = documento.tot_gran_total or Decimal("0")
        return {
            "numero_recibo": abono.numero_recibo,
            "separado_numero_txt": (
                f"{documento.prefijo} - {documento.numero_documento}"
            ),
            "bodega_descripcion": (
                getattr(bodega, "descripcion", None) or "—" if bodega else "—"
            ),
            "fecha_abono_txt": fecha_abono.strftime("%d/%m/%Y"),
            "tercero_nombre": SeparadoAbonoService._nombre_tercero_documento(documento),
            "tercero_identificacion": (
                (documento.tercero.identificacion or "—") if documento.tercero else "—"
            ),
            "vendedor_nombre": (v.nombre if v else "—"),
            "forma_pago_descripcion": ((fp.descripcion or "—") if fp else "—"),
            "valor_fmt": formato_colombiano(abono.valor, 2),
            "separado_total_fmt": formato_colombiano(total_sep, 2),
            "saldo_pendiente_fmt": formato_colombiano(saldo, 2),
            "observaciones": (abono.observacion or "").strip(),
            "anulado": abono.anulado,
            "usuario_registro_txt": usuario_txt,
            "fecha_hora_registro_txt": fecha_hora_registro_txt,
        }

    @classmethod
    def pdf_tirilla_abono(
        cls,
        user: AbstractUser,
        documento_id: int,
        request,
    ) -> FileResponse:
        """PDF tirilla del abono.

        Query: ``abono_id`` (obligatorio).
        """
        cls.validate_permissions(user, "read")
        abono_id = parse_int_param(request.query_params, "abono_id")
        if abono_id is None:
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_050",
                "El identificador del abono es obligatorio.",
                "Envíe abono_id en la consulta.",
                "abono_id",
            )
        abono = (
            DocumentoSeparadoAbono.objects.select_related(
                "bodega",
                "forma_pago",
                "usuario",
                "documento",
                "documento__tercero",
                "documento__vendedor",
            )
            .filter(id=abono_id, documento_id=documento_id)
            .first()
        )
        if abono is None:
            raise SeparadoAbonoNotFoundError()
        documento = abono.documento
        payload = cls._payload_tirilla_abono(abono, documento)
        ancho_util = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        obs = payload.get("observaciones") or ""
        chars_por_linea = max(28, int(ancho_util * 0.55))
        extra_lineas = (len(obs) + chars_por_linea - 1) // chars_por_linea if obs else 0
        extra_lineas = min(extra_lineas, 30)
        lineas = 34 + extra_lineas
        if abono.anulado:
            lineas += 3
        tirilla = DocumentoImpresionService.contexto_tirilla_pos_altura_lineas(
            lineas_estimadas=lineas,
            alto_min_mm=128,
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
        html = render_to_string("pdf_templates/separado_abono_pos_tirilla.html", ctx)
        pdf_bytes = HTML(string=html).write_pdf()
        fname = f"separado_abono_d{documento_id}_a{abono_id}.pdf"
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp
