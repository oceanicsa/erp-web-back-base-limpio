"""
Orquestación de carga y consulta de extractos bancarios CxC.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from django.db import transaction

from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.errors.errores_extracto_bancario import (
    ExtractoBancarioArchivoError,
    ExtractoBancarioLimiteEjecucionesError,
)
from ewoa.cxc.models.extracto_bancario_cxc import (
    CxcExtractoBancarioEjecucion,
    CxcExtractoBancarioMovimiento,
)
from ewoa.cxc.services.extracto_bancario_matching_service import (
    ExtractoBancarioMatchingService,
)
from ewoa.cxc.services.extracto_bancario_parser_service import (
    ExtractoBancarioParserService,
    MovimientoExtractoRaw,
)
from ewoa.cxc.utils.tercero_documento_cxc import tercero_cxc_desde_documento
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.services.factura_ocr_cupo_service import FacturaOcrCupoService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

_TAMANO_MAXIMO_BYTES = 10 * 1024 * 1024


class ExtractoBancarioCxcService:
    """
    Subida, listado y detalle de extractos bancarios.
    """

    @staticmethod
    def _resolver_db_alias(user) -> str:
        empresa = getattr(user, "empresa", None)
        if not empresa:
            raise CxcCatalogoError(
                code="CXC_EXT_008",
                message="No se pudo resolver la empresa del usuario.",
                solution="Verifique la sesión e intente de nuevo.",
                field="empresa",
            )
        db_alias = get_company_db_name(empresa.id)
        if not db_alias:
            raise CxcCatalogoError(
                code="CXC_EXT_008",
                message="No se pudo resolver la base de datos de la empresa.",
                solution="Verifique la configuración multiempresa.",
                field="empresa",
            )
        return db_alias

    @staticmethod
    def _normalizar_descripcion(descripcion: str) -> str:
        return re.sub(r"\s+", " ", (descripcion or "").strip().upper())[:200]

    @staticmethod
    def _normalizar_valor(valor: Decimal) -> Decimal:
        return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @classmethod
    def _filtrar_movimientos_ya_procesados(
        cls,
        movimientos: List[MovimientoExtractoRaw],
        *,
        db_alias: str,
        forma_pago_id: int,
    ) -> Tuple[List[MovimientoExtractoRaw], int]:
        if not movimientos:
            return [], 0

        fechas = {m.fecha for m in movimientos}
        aprobados = (
            CxcExtractoBancarioMovimiento.objects.using(db_alias)
            .filter(
                estado=CxcExtractoBancarioMovimiento.ESTADO_APROBADA,
                ejecucion__forma_pago_id=forma_pago_id,
                fecha__in=fechas,
            )
            .values("fecha", "valor", "descripcion")
        )
        huellas = {
            (
                item["fecha"],
                cls._normalizar_valor(item["valor"]),
                cls._normalizar_descripcion(item["descripcion"]),
            )
            for item in aprobados
        }

        filtrados: List[MovimientoExtractoRaw] = []
        omitidos = 0
        for mov in movimientos:
            huella = (
                mov.fecha,
                cls._normalizar_valor(mov.valor),
                cls._normalizar_descripcion(mov.descripcion),
            )
            if huella in huellas:
                omitidos += 1
                continue
            filtrados.append(mov)
        return filtrados, omitidos

    @staticmethod
    def _validate_permiso(user, codename: str) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm(f"cxc.{codename}")
        ):
            raise CxcCatalogoError(
                code="CXC_EXT_001",
                message="No tiene permiso para esta operación.",
                solution="Solicite permisos al administrador del sistema.",
                field="permiso",
                status_code=403,
            )

    @classmethod
    def obtener_limite(cls, user) -> Dict[str, Any]:
        cls._validate_permiso(user, "view_recibocaja")
        db_alias = cls._resolver_db_alias(user)
        estado = FacturaOcrCupoService.estado_cupo(user, db_alias=db_alias)
        return {
            "message": "Cupo mensual OCR (facturas compra + extractos bancarios)",
            "data": {
                "limite": estado["limite"],
                "consumo": estado["consumo"],
                "disponible": estado["disponible"],
                "fuente_limite": "factura_ocr_limite_mensual",
            },
        }

    @classmethod
    def _verificar_limite(cls, user, db_alias: str) -> None:
        try:
            FacturaOcrCupoService.verificar_disponible(user, db_alias=db_alias)
        except ExtractoBancarioLimiteEjecucionesError:
            raise

    @classmethod
    def _parse_int_requerido(cls, raw, *, field: str) -> int:
        if raw in (None, ""):
            raise CxcCatalogoError(
                code="CXC_EXT_010",
                message=f"El campo {field} es requerido.",
                solution=f"Envíe un valor válido para {field}.",
                field=field,
            )
        try:
            return int(raw)
        except (TypeError, ValueError) as exc:
            raise CxcCatalogoError(
                code="CXC_EXT_011",
                message=f"El campo {field} debe ser un número entero.",
                solution=f"Revise el valor de {field}.",
                field=field,
            ) from exc

    @classmethod
    def _resolver_forma_pago_default(cls, db_alias: str) -> int:
        qs = FormaDePago.objects.using(db_alias).filter(activo=True)
        qs_ventas = qs.filter(para_ventas=True)
        forma = qs_ventas.filter(descripcion__iexact="Transferencia").first()
        if not forma:
            forma = qs_ventas.filter(descripcion__icontains="transfer").first()
        if not forma:
            forma = qs_ventas.order_by("id").first()
        if not forma:
            forma = qs.order_by("id").first()
        if not forma:
            raise CxcCatalogoError(
                code="CXC_EXT_037",
                message="No hay forma de pago activa para ventas.",
                solution="Configure al menos una forma de pago activa para ventas.",
                field="forma_pago",
            )
        return forma.id

    @classmethod
    def subir_extracto(cls, user, *, archivo, data: Dict[str, Any]) -> Dict[str, Any]:
        cls._validate_permiso(user, "add_recibocaja")
        db_alias = cls._resolver_db_alias(user)
        cls._verificar_limite(user, db_alias)

        bodega_id = cls._parse_int_requerido(data.get("bodega"), field="bodega")
        forma_pago_id = cls._parse_int_requerido(
            data.get("forma_pago"),
            field="forma_pago",
        )

        forma = (
            FormaDePago.objects.using(db_alias)
            .filter(pk=forma_pago_id, activo=True, para_ventas=True)
            .first()
        )
        if not forma:
            raise CxcCatalogoError(
                code="CXC_EXT_012",
                message="Forma de pago no encontrada, inactiva o no válida.",
                solution="Seleccione una forma de pago activa para ventas.",
                field="forma_pago",
            )

        if not archivo:
            raise CxcCatalogoError(
                code="CXC_EXT_013",
                message="Debe adjuntar un archivo de extracto.",
                solution="Suba un archivo PDF o Excel.",
                field="archivo",
            )

        tamano = getattr(archivo, "size", None)
        if tamano is not None and tamano > _TAMANO_MAXIMO_BYTES:
            raise ExtractoBancarioArchivoError(
                message="El archivo supera el tamaño máximo de 10 MB.",
                solution="Reduzca el tamaño del archivo o suba un extracto más corto.",
            )

        bodega = (
            Bodega.objects.using(db_alias).filter(pk=bodega_id, activo=True).first()
        )
        if not bodega:
            raise CxcCatalogoError(
                code="CXC_EXT_036",
                message="Bodega no encontrada o inactiva.",
                solution="Seleccione una bodega activa.",
                field="bodega",
            )

        ejecucion = CxcExtractoBancarioEjecucion.objects.using(db_alias).create(
            usuario=user,
            nombre_archivo=getattr(archivo, "name", "extracto"),
            tipo_archivo="",
            estado=CxcExtractoBancarioEjecucion.ESTADO_PROCESANDO,
            bodega_id=bodega_id,
            forma_pago_id=forma_pago_id,
        )

        try:
            with transaction.atomic(using=db_alias):
                tipo_archivo, movimientos_raw, uso_vision, advertencia = (
                    ExtractoBancarioParserService.parse(archivo)
                )
                movimientos_raw, omitidos_ya_procesados = (
                    cls._filtrar_movimientos_ya_procesados(
                        movimientos_raw,
                        db_alias=db_alias,
                        forma_pago_id=forma_pago_id,
                    )
                )
                if omitidos_ya_procesados and not movimientos_raw:
                    raise ExtractoBancarioArchivoError(
                        message=(
                            "Todas las transacciones del extracto ya fueron procesadas "
                            f"anteriormente ({omitidos_ya_procesados})."
                        ),
                        solution="No hay movimientos nuevos por conciliar en este archivo.",
                    )
                if omitidos_ya_procesados:
                    extra = (
                        f"Se omitieron {omitidos_ya_procesados} transacción(es) ya "
                        "procesadas en cargas anteriores."
                    )
                    advertencia = (
                        f"{advertencia} {extra}".strip() if advertencia else extra
                    )
                matches = ExtractoBancarioMatchingService.matchear_movimientos(
                    movimientos_raw,
                    db_alias=db_alias,
                )

                total_propuestas = 0
                total_sin = 0
                total_amb = 0
                mov_objs: List[CxcExtractoBancarioMovimiento] = []

                for raw, match in zip(movimientos_raw, matches):
                    if match.estado == CxcExtractoBancarioMovimiento.ESTADO_PROPUESTA:
                        total_propuestas += 1
                    elif match.estado == CxcExtractoBancarioMovimiento.ESTADO_AMBIGUA:
                        total_amb += 1
                    else:
                        total_sin += 1

                    mov_objs.append(
                        CxcExtractoBancarioMovimiento(
                            ejecucion=ejecucion,
                            linea_numero=raw.linea_numero,
                            fecha=raw.fecha,
                            valor=raw.valor,
                            descripcion=raw.descripcion,
                            estado=match.estado,
                            documento_cxc_id=match.documento_cxc_id,
                            candidatos=match.candidatos,
                        )
                    )

                CxcExtractoBancarioMovimiento.objects.using(db_alias).bulk_create(
                    mov_objs
                )

                ejecucion.tipo_archivo = tipo_archivo
                ejecucion.estado = CxcExtractoBancarioEjecucion.ESTADO_LISTO
                ejecucion.total_movimientos = len(movimientos_raw)
                ejecucion.total_creditos = len(movimientos_raw)
                ejecucion.total_propuestas = total_propuestas
                ejecucion.total_sin_coincidencia = total_sin
                ejecucion.total_ambiguas = total_amb
                ejecucion.save(
                    using=db_alias,
                    update_fields=[
                        "tipo_archivo",
                        "estado",
                        "total_movimientos",
                        "total_creditos",
                        "total_propuestas",
                        "total_sin_coincidencia",
                        "total_ambiguas",
                    ],
                )

                FacturaOcrCupoService.registrar_extracto_bancario(
                    user,
                    db_alias,
                    nombre_archivo=ejecucion.nombre_archivo,
                    tipo_archivo=tipo_archivo,
                    total_creditos=len(movimientos_raw),
                    uso_vision=uso_vision,
                )
        except ExtractoBancarioArchivoError as exc:
            ejecucion.estado = CxcExtractoBancarioEjecucion.ESTADO_ERROR
            msg = (
                exc.detail.get("message", str(exc))
                if hasattr(exc, "detail")
                else str(exc)
            )
            ejecucion.error_mensaje = str(msg)[:500]
            ejecucion.save(using=db_alias, update_fields=["estado", "error_mensaje"])
            raise
        except Exception as exc:
            ejecucion.estado = CxcExtractoBancarioEjecucion.ESTADO_ERROR
            ejecucion.error_mensaje = str(exc)[:500]
            ejecucion.save(using=db_alias, update_fields=["estado", "error_mensaje"])
            raise ExtractoBancarioArchivoError(
                message="Error al procesar el extracto bancario.",
                solution="Verifique el archivo e intente de nuevo.",
            ) from exc

        return {
            "message": "Extracto bancario procesado",
            "data": cls._serializar_ejecucion(
                ejecucion,
                db_alias=db_alias,
                con_movimientos=True,
                advertencia=advertencia,
            ),
        }

    @classmethod
    def listar_ejecuciones(
        cls, user, *, page: int = 1, limite: int = 50
    ) -> Dict[str, Any]:
        cls._validate_permiso(user, "view_recibocaja")
        db_alias = cls._resolver_db_alias(user)
        page = max(1, int(page))
        limite = max(1, min(int(limite), 200))
        qs = (
            CxcExtractoBancarioEjecucion.objects.using(db_alias)
            .select_related("forma_pago")
            .order_by("-id")
        )
        offset = max(0, (page - 1) * limite)
        items = list(qs[offset : offset + limite])
        return {
            "message": "Ejecuciones extracto bancario CxC",
            "data": [cls._serializar_ejecucion(e, db_alias=db_alias) for e in items],
            "count": qs.count(),
        }

    @classmethod
    def detalle_ejecucion(cls, user, *, ejecucion_id: int) -> Dict[str, Any]:
        cls._validate_permiso(user, "view_recibocaja")
        db_alias = cls._resolver_db_alias(user)
        ejecucion = (
            CxcExtractoBancarioEjecucion.objects.using(db_alias)
            .select_related("forma_pago")
            .filter(pk=ejecucion_id)
            .first()
        )
        if not ejecucion:
            raise CxcCatalogoError(
                code="CXC_EXT_404",
                message="Ejecución no encontrada.",
                solution="Verifique el identificador.",
                field="id",
                status_code=404,
            )
        return {
            "message": "Detalle extracto bancario",
            "data": cls._serializar_ejecucion(
                ejecucion,
                db_alias=db_alias,
                con_movimientos=True,
            ),
        }

    @classmethod
    def _serializar_ejecucion(
        cls,
        ejecucion: CxcExtractoBancarioEjecucion,
        *,
        db_alias: str,
        con_movimientos: bool = False,
        advertencia: Optional[str] = None,
    ) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "id": ejecucion.id,
            "created_at": ejecucion.created_at,
            "usuario": ejecucion.usuario_id,
            "nombre_archivo": ejecucion.nombre_archivo,
            "tipo_archivo": ejecucion.tipo_archivo,
            "estado": ejecucion.estado,
            "error_mensaje": ejecucion.error_mensaje,
            "bodega_id": ejecucion.bodega_id,
            "forma_pago_id": ejecucion.forma_pago_id,
            "forma_pago_desc": (
                ejecucion.forma_pago.descripcion if ejecucion.forma_pago_id else ""
            ),
            "cuenta_bancaria_caja_id": ejecucion.cuenta_bancaria_caja_id,
            "total_movimientos": ejecucion.total_movimientos,
            "total_creditos": ejecucion.total_creditos,
            "total_propuestas": ejecucion.total_propuestas,
            "total_sin_coincidencia": ejecucion.total_sin_coincidencia,
            "total_ambiguas": ejecucion.total_ambiguas,
            "total_aprobadas": ejecucion.total_aprobadas,
            "total_rechazadas": ejecucion.total_rechazadas,
            "total_pendientes": max(
                ejecucion.total_movimientos
                - ejecucion.total_aprobadas
                - ejecucion.total_rechazadas,
                0,
            ),
        }
        if advertencia:
            data["advertencia"] = advertencia
        if con_movimientos:
            movs = (
                CxcExtractoBancarioMovimiento.objects.using(db_alias)
                .filter(ejecucion_id=ejecucion.id)
                .select_related(
                    "documento_cxc__documento__tercero",
                    "documento_cxc__documento__operador_crediticio",
                    "recibo_caja__bodega",
                )
                .order_by("linea_numero")
            )
            data["movimientos"] = [cls._serializar_movimiento(m) for m in movs]
        return data

    @staticmethod
    def _serializar_movimiento(mov: CxcExtractoBancarioMovimiento) -> Dict[str, Any]:
        factura = None
        if mov.documento_cxc_id and mov.documento_cxc:
            doc = mov.documento_cxc.documento
            tercero = tercero_cxc_desde_documento(doc) if doc else None
            saldo = mov.documento_cxc.saldo
            factura = {
                "documento_cxc_id": mov.documento_cxc_id,
                "documento_id": doc.id,
                "prefijo": doc.prefijo,
                "numero_documento": doc.numero_documento,
                "fecha": doc.fecha,
                "tercero_id": tercero.id if tercero else None,
                "tercero_desc": tercero.descripcion if tercero else "",
                "saldo": saldo,
            }

        numero_recibo = None
        recibo_display = None
        if mov.recibo_caja_id and mov.recibo_caja:
            numero_recibo = mov.recibo_caja.numero_recibo
            prefijo = (
                mov.recibo_caja.bodega.prefijo
                if getattr(mov.recibo_caja, "bodega", None)
                else ""
            )
            recibo_display = (
                f"{prefijo}-{numero_recibo}" if prefijo else str(numero_recibo)
            )

        return {
            "id": mov.id,
            "linea_numero": mov.linea_numero,
            "fecha": mov.fecha,
            "valor": mov.valor,
            "descripcion": mov.descripcion,
            "estado": mov.estado,
            "factura": factura,
            "candidatos": mov.candidatos or [],
            "recibo_caja_id": mov.recibo_caja_id,
            "numero_recibo": numero_recibo,
            "recibo_display": recibo_display,
        }
