"""
Aprobación, rechazo y asignación manual de movimientos del extracto.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from django.utils.translation import gettext as _

from ewoa.cxc.serializers.extracto_bancario_input import DetallePagoExtracto

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models.documento_saldo import DocumentoCxc
from ewoa.cxc.models.extracto_bancario_cxc import (
    CxcExtractoBancarioEjecucion,
    CxcExtractoBancarioMovimiento,
)
from ewoa.cxc.services.extracto_bancario_service import ExtractoBancarioCxcService
from ewoa.cxc.services.recibo_cxc_service import ReciboCxcService
from ewoa.cxc.utils.tercero_documento_cxc import tercero_cxc_desde_documento
from ewoa.utils.formatters import formato_colombiano
if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

_ESTADOS_APROBABLES = (
    CxcExtractoBancarioMovimiento.ESTADO_PROPUESTA,
    CxcExtractoBancarioMovimiento.ESTADO_AMBIGUA,
    CxcExtractoBancarioMovimiento.ESTADO_SIN_COINCIDENCIA,
    CxcExtractoBancarioMovimiento.ESTADO_ASIGNADA_MANUAL,
    CxcExtractoBancarioMovimiento.ESTADO_RECHAZADA,
)


class ExtractoBancarioAprobacionService:
    """
    Genera recibos de caja a partir de movimientos aprobados.
    """

    @staticmethod
    def _label_movimiento(mov: CxcExtractoBancarioMovimiento) -> str:
        desc = (mov.descripcion or "").strip()
        if len(desc) > 40:
            desc = f"{desc[:37]}..."
        valor_fmt = formato_colombiano(mov.valor, 0)
        base = f"{mov.fecha} · ${valor_fmt}"
        return f"{base} ({desc})" if desc else base

    @staticmethod
    def _label_factura(doc_cxc: DocumentoCxc) -> str:
        doc = doc_cxc.documento
        tercero = getattr(doc, "tercero", None)
        label = f"{doc.prefijo}-{doc.numero_documento}"
        if tercero:
            label = f"{label} · {tercero.descripcion}"
        return label

    @staticmethod
    def _registrar_error_movimiento(
        errores: List[Dict[str, Any]],
        *,
        movimiento_id: int,
        message: str,
        solution: str = "",
        code: str = "CXC_EXT_040",
    ) -> None:
        errores.append(
            {
                "movimiento_id": movimiento_id,
                "code": code,
                "message": message,
                "solution": solution,
                "error": message,
            }
        )

    @classmethod
    def _notificacion_aprobacion(
        cls,
        *,
        creados: int,
        fallidos: int,
        pendientes: int,
        total_aprobados: int,
    ) -> Dict[str, str]:
        if creados == 0 and fallidos > 0:
            return {
                "tipo": "error",
                "titulo": _("No se crearon recibos"),
                "mensaje": _(
                    "Ningún recibo se guardó en este intento (%(n)s línea(s) con "
                    "error). Revise los avisos en pantalla."
                )
                % {"n": fallidos},
            }
        if creados > 0 and fallidos > 0:
            return {
                "tipo": "warning",
                "titulo": _("Aprobación incompleta"),
                "mensaje": _(
                    "Se crearon %(creados)s recibo(s). %(fallidos)s línea(s) no se "
                    "pudieron convertir en recibo. Quedan %(pendientes)s "
                    "pendiente(s)."
                )
                % {
                    "creados": creados,
                    "fallidos": fallidos,
                    "pendientes": pendientes,
                },
            }
        if pendientes > 0:
            return {
                "tipo": "success",
                "titulo": _("Recibos guardados"),
                "mensaje": _(
                    "Se crearon %(creados)s recibo(s) de caja. Aún quedan "
                    "%(pendientes)s línea(s) del extracto por revisar o aprobar."
                )
                % {"creados": creados, "pendientes": pendientes},
            }
        return {
            "tipo": "success",
            "titulo": _("Extracto conciliado"),
            "mensaje": _(
                "Listo: %(n)s recibo(s) de caja en total en este extracto."
            )
            % {"n": total_aprobados},
        }

    @classmethod
    def _get_ejecucion(cls, user, ejecucion_id: int) -> tuple:
        db_alias = ExtractoBancarioCxcService._resolver_db_alias(user)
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
        if ejecucion.estado != CxcExtractoBancarioEjecucion.ESTADO_LISTO:
            raise CxcCatalogoError(
                code="CXC_EXT_020",
                message="La ejecución no está lista para aprobar movimientos.",
                solution="Espere a que termine el procesamiento o suba un nuevo extracto.",
                field="estado",
            )
        return db_alias, ejecucion

    @staticmethod
    def _detalle_pago_mov(
        mov_id: int,
        detalles_pago: Dict[str, DetallePagoExtracto],
        mov_valor: Decimal,
    ) -> DetallePagoExtracto:
        raw = detalles_pago.get(str(mov_id)) or detalles_pago.get(mov_id)
        if raw:
            return raw
        return {
            "valor_pagado": mov_valor,
            "valor_retefuente": Decimal("0"),
            "valor_reteica": Decimal("0"),
        }

    @classmethod
    @atomic_tenant
    def aprobar(
        cls,
        user,
        *,
        ejecucion_id: int,
        movimiento_ids: List[int],
        selecciones: Optional[Dict[str, int]] = None,
        detalles_pago: Optional[Dict[str, DetallePagoExtracto]] = None,
    ) -> Dict[str, Any]:
        ExtractoBancarioCxcService._validate_permiso(user, "add_recibocaja")
        db_alias, ejecucion = cls._get_ejecucion(user, ejecucion_id)

        if not movimiento_ids:
            raise CxcCatalogoError(
                code="CXC_EXT_021",
                message="Debe indicar al menos un movimiento a aprobar.",
                solution="Envíe movimiento_ids con los identificadores.",
                field="movimiento_ids",
            )

        selecciones = selecciones or {}
        detalles_pago = detalles_pago or {}
        forma_pago_id = ejecucion.forma_pago_id
        if not forma_pago_id:
            raise CxcCatalogoError(
                code="CXC_EXT_037",
                message="La ejecución no tiene forma de pago asociada.",
                solution="Suba el extracto nuevamente seleccionando forma de pago.",
                field="forma_pago",
            )
        recibo_service = ReciboCxcService()
        aprobados: List[Dict[str, Any]] = []
        errores: List[Dict[str, Any]] = []
        facturas_usadas_lote: set[int] = set()

        movs = list(
            CxcExtractoBancarioMovimiento.objects.using(db_alias)
            .select_for_update()
            .filter(ejecucion_id=ejecucion_id, id__in=movimiento_ids)
        )
        mov_map = {m.id: m for m in movs}

        for mov_id in movimiento_ids:
            mov = mov_map.get(mov_id)
            if not mov:
                errores.append({"movimiento_id": mov_id, "error": "No encontrado"})
                continue
            if mov.estado == CxcExtractoBancarioMovimiento.ESTADO_APROBADA:
                aprobados.append(
                    {
                        "movimiento_id": mov.id,
                        "recibo_caja_id": mov.recibo_caja_id,
                        "ya_aprobado": True,
                    }
                )
                continue
            if mov.estado not in _ESTADOS_APROBABLES:
                errores.append(
                    {
                        "movimiento_id": mov.id,
                        "error": f"Estado '{mov.estado}' no permite aprobación.",
                    }
                )
                continue

            doc_cxc_id = mov.documento_cxc_id
            if mov.estado == CxcExtractoBancarioMovimiento.ESTADO_AMBIGUA:
                sel = selecciones.get(str(mov.id)) or selecciones.get(mov.id)
                if sel is None:
                    errores.append(
                        {
                            "movimiento_id": mov.id,
                            "error": "Debe seleccionar la factura para la coincidencia ambigua.",
                        }
                    )
                    continue
                try:
                    doc_cxc_id = int(sel)
                except (TypeError, ValueError):
                    errores.append(
                        {
                            "movimiento_id": mov.id,
                            "error": "Selección de factura inválida.",
                        }
                    )
                    continue
                candidato_ids = {
                    c.get("documento_cxc_id")
                    for c in (mov.candidatos or [])
                    if c.get("documento_cxc_id") is not None
                }
                if candidato_ids and doc_cxc_id not in candidato_ids:
                    errores.append(
                        {
                            "movimiento_id": mov.id,
                            "error": "La factura seleccionada no está entre los candidatos.",
                        }
                    )
                    continue
                mov.documento_cxc_id = doc_cxc_id
            elif not doc_cxc_id:
                if mov.estado == CxcExtractoBancarioMovimiento.ESTADO_SIN_COINCIDENCIA:
                    msg = (
                        f"{cls._label_movimiento(mov)}: la factura no quedó guardada. "
                        "Selecciónela en el listado y espere la confirmación antes de aprobar."
                    )
                else:
                    msg = (
                        f"{cls._label_movimiento(mov)}: sin factura asignada. "
                        "Asigne manualmente antes de aprobar."
                    )
                errores.append({"movimiento_id": mov.id, "error": msg})
                continue

            if doc_cxc_id in facturas_usadas_lote:
                doc_tmp = (
                    DocumentoCxc.objects.using(db_alias)
                    .select_related("documento__tercero")
                    .filter(pk=doc_cxc_id)
                    .first()
                )
                label = cls._label_factura(doc_tmp) if doc_tmp else str(doc_cxc_id)
                errores.append(
                    {
                        "movimiento_id": mov.id,
                        "error": (
                            f"{cls._label_movimiento(mov)}: la factura {label} ya fue "
                            "usada en otro movimiento de esta aprobación."
                        ),
                    }
                )
                continue

            doc_cxc = (
                DocumentoCxc.objects.using(db_alias)
                .select_related("documento__tercero")
                .filter(pk=doc_cxc_id)
                .first()
            )
            if not doc_cxc:
                errores.append(
                    {"movimiento_id": mov.id, "error": "Factura CxC no encontrada."}
                )
                continue

            tercero = tercero_cxc_desde_documento(doc_cxc.documento)
            detalle = cls._detalle_pago_mov(mov.id, detalles_pago, mov.valor)
            valor_recibido = mov.valor
            neto = (
                detalle["valor_pagado"]
                - detalle["valor_retefuente"]
                - detalle["valor_reteica"]
            )
            if neto != valor_recibido:
                cls._registrar_error_movimiento(
                    errores,
                    movimiento_id=mov.id,
                    code="CXC_EXT_041",
                    message=_(
                        "%(mov)s: el abono del extracto no coincide con lo aplicado "
                        "a la factura menos las retenciones."
                    )
                    % {"mov": cls._label_movimiento(mov)},
                    solution=_(
                        "El valor del extracto debe ser igual a (valor aplicado a la "
                        "factura − retefuente − reteICA). Si el dinero en banco "
                        "supera el saldo de la factura, cree el recibo manual en "
                        "cartera."
                    ),
                )
                continue
            payload = {
                "tipo_documento": "recibo",
                "bodega": ejecucion.bodega_id,
                "fecha": mov.fecha.isoformat(),
                "tercero": tercero.id,
                "descripcion": (
                    f"Pago extracto bancario — {mov.descripcion[:180]}"
                    if mov.descripcion
                    else "Pago extracto bancario"
                ),
                "valor_cuenta_bancaria": [
                    {
                        "forma_pago": forma_pago_id,
                        "valor_recibido": str(valor_recibido),
                    }
                ],
                "facturas_pagadas": [
                    {
                        "factura": doc_cxc.id,
                        "valor_pagado": str(detalle["valor_pagado"]),
                        "valor_descuento": "0",
                        "valor_retefuente": str(detalle["valor_retefuente"]),
                        "valor_reteica": str(detalle["valor_reteica"]),
                        "ajuste_al_peso": "0",
                    }
                ],
            }

            try:
                out = recibo_service.create_recibo(user, payload)
                recibo_id = out["data"]["id"]
                mov.estado = CxcExtractoBancarioMovimiento.ESTADO_APROBADA
                mov.recibo_caja_id = recibo_id
                mov.documento_cxc_id = doc_cxc.id
                mov.save(
                    using=db_alias,
                    update_fields=["estado", "recibo_caja_id", "documento_cxc_id"],
                )
                facturas_usadas_lote.add(doc_cxc.id)
                aprobados.append(
                    {
                        "movimiento_id": mov.id,
                        "recibo_caja_id": recibo_id,
                        "numero_recibo": out["data"].get("numero_recibo"),
                    }
                )
            except CxcCatalogoError as exc:
                err0 = (exc.detail.get("errors") or [{}])[0]
                msg = err0.get("message") or exc.detail.get("message", str(exc))
                solution = err0.get("solution", "")
                code = err0.get("code", exc.default_code)
                factura_msg = (
                    _("Factura %(factura)s: %(msg)s")
                    % {
                        "factura": cls._label_factura(doc_cxc),
                        "msg": msg,
                    }
                    if "saldo pendiente" in str(msg).lower()
                    else _("%(mov)s: %(msg)s")
                    % {"mov": cls._label_movimiento(mov), "msg": msg}
                )
                cls._registrar_error_movimiento(
                    errores,
                    movimiento_id=mov.id,
                    message=factura_msg,
                    solution=solution,
                    code=code,
                )

        cls._actualizar_totales_ejecucion(db_alias, ejecucion)

        pendientes = (
            CxcExtractoBancarioMovimiento.objects.using(db_alias)
            .filter(ejecucion_id=ejecucion_id)
            .exclude(
                estado__in=(
                    CxcExtractoBancarioMovimiento.ESTADO_APROBADA,
                    CxcExtractoBancarioMovimiento.ESTADO_RECHAZADA,
                )
            )
            .count()
        )
        creados_nuevos = sum(1 for a in aprobados if not a.get("ya_aprobado"))
        total_aprobados = (
            CxcExtractoBancarioMovimiento.objects.using(db_alias)
            .filter(
                ejecucion_id=ejecucion_id,
                estado=CxcExtractoBancarioMovimiento.ESTADO_APROBADA,
            )
            .count()
        )
        notificacion = cls._notificacion_aprobacion(
            creados=creados_nuevos,
            fallidos=len(errores),
            pendientes=pendientes,
            total_aprobados=total_aprobados,
        )

        return {
            "message": notificacion["mensaje"],
            "data": {
                "aprobados": aprobados,
                "errores": errores,
                "notificacion": notificacion,
                "ejecucion": ExtractoBancarioCxcService._serializar_ejecucion(
                    ejecucion,
                    db_alias=db_alias,
                    con_movimientos=True,
                ),
            },
        }

    @classmethod
    @atomic_tenant
    def rechazar(
        cls,
        user,
        *,
        ejecucion_id: int,
        movimiento_ids: List[int],
    ) -> Dict[str, Any]:
        ExtractoBancarioCxcService._validate_permiso(user, "add_recibocaja")
        db_alias, ejecucion = cls._get_ejecucion(user, ejecucion_id)

        if not movimiento_ids:
            raise CxcCatalogoError(
                code="CXC_EXT_022",
                message="Debe indicar al menos un movimiento a rechazar.",
                solution="Envíe movimiento_ids.",
                field="movimiento_ids",
            )

        rechazados = 0
        movs = (
            CxcExtractoBancarioMovimiento.objects.using(db_alias)
            .select_for_update()
            .filter(
                ejecucion_id=ejecucion_id,
                id__in=movimiento_ids,
            )
        )
        for mov in movs:
            if mov.estado == CxcExtractoBancarioMovimiento.ESTADO_APROBADA:
                continue
            mov.estado = CxcExtractoBancarioMovimiento.ESTADO_RECHAZADA
            mov.documento_cxc_id = None
            mov.save(using=db_alias, update_fields=["estado", "documento_cxc_id"])
            rechazados += 1

        cls._actualizar_totales_ejecucion(db_alias, ejecucion)

        return {
            "message": f"{rechazados} movimiento(s) rechazado(s)",
            "data": ExtractoBancarioCxcService._serializar_ejecucion(
                ejecucion,
                db_alias=db_alias,
                con_movimientos=True,
            ),
        }

    @classmethod
    @atomic_tenant
    def asignar_manual(
        cls,
        user,
        *,
        movimiento_id: int,
        documento_cxc_id: int,
    ) -> Dict[str, Any]:
        ExtractoBancarioCxcService._validate_permiso(user, "add_recibocaja")
        db_alias = ExtractoBancarioCxcService._resolver_db_alias(user)

        mov = (
            CxcExtractoBancarioMovimiento.objects.using(db_alias)
            .select_related("ejecucion")
            .filter(pk=movimiento_id)
            .first()
        )
        if not mov:
            raise CxcCatalogoError(
                code="CXC_EXT_404",
                message="Movimiento no encontrado.",
                solution="Verifique el identificador.",
                field="id",
                status_code=404,
            )
        if mov.estado == CxcExtractoBancarioMovimiento.ESTADO_APROBADA:
            raise CxcCatalogoError(
                code="CXC_EXT_030",
                message="El movimiento ya fue aprobado y tiene recibo generado.",
                solution="No puede reasignar un movimiento aprobado.",
                field="estado",
            )
        if mov.ejecucion.estado != CxcExtractoBancarioEjecucion.ESTADO_LISTO:
            raise CxcCatalogoError(
                code="CXC_EXT_033",
                message="La ejecución no está lista para asignar movimientos.",
                solution="Espere a que termine el procesamiento del extracto.",
                field="estado",
            )

        doc_cxc = (
            DocumentoCxc.objects.using(db_alias)
            .select_related("documento")
            .filter(pk=documento_cxc_id)
            .first()
        )
        if not doc_cxc:
            raise CxcCatalogoError(
                code="CXC_EXT_031",
                message="Factura CxC no encontrada.",
                solution="Seleccione una factura válida con saldo.",
                field="documento_cxc_id",
            )
        if doc_cxc.documento.anulado:
            raise CxcCatalogoError(
                code="CXC_EXT_034",
                message="La factura seleccionada está anulada.",
                solution="Seleccione otra factura con saldo pendiente.",
                field="documento_cxc_id",
            )
        if doc_cxc.saldo is None or doc_cxc.saldo <= 0:
            raise CxcCatalogoError(
                code="CXC_EXT_035",
                message=(
                    f"La factura {cls._label_factura(doc_cxc)} no tiene saldo pendiente."
                ),
                solution="Seleccione una factura con saldo mayor a cero.",
                field="documento_cxc_id",
            )

        duplicada = (
            CxcExtractoBancarioMovimiento.objects.using(db_alias)
            .filter(
                ejecucion_id=mov.ejecucion_id,
                documento_cxc_id=doc_cxc.id,
                estado__in=(
                    CxcExtractoBancarioMovimiento.ESTADO_PROPUESTA,
                    CxcExtractoBancarioMovimiento.ESTADO_ASIGNADA_MANUAL,
                ),
            )
            .exclude(pk=movimiento_id)
            .exists()
        )
        if duplicada:
            raise CxcCatalogoError(
                code="CXC_EXT_038",
                message=(
                    f"La factura {cls._label_factura(doc_cxc)} ya está asignada a "
                    "otro movimiento de este extracto."
                ),
                solution="Seleccione otra factura con saldo pendiente.",
                field="documento_cxc_id",
            )

        mov.documento_cxc_id = doc_cxc.id
        mov.estado = CxcExtractoBancarioMovimiento.ESTADO_ASIGNADA_MANUAL
        mov.save(using=db_alias, update_fields=["documento_cxc_id", "estado"])

        cls._actualizar_totales_ejecucion(db_alias, mov.ejecucion)

        return {
            "message": "Factura asignada manualmente",
            "data": ExtractoBancarioCxcService._serializar_movimiento(mov),
        }

    @classmethod
    def _actualizar_totales_ejecucion(cls, db_alias: str, ejecucion) -> None:
        movs = CxcExtractoBancarioMovimiento.objects.using(db_alias).filter(
            ejecucion_id=ejecucion.id
        )
        ejecucion.total_propuestas = movs.filter(
            estado=CxcExtractoBancarioMovimiento.ESTADO_PROPUESTA
        ).count()
        ejecucion.total_sin_coincidencia = movs.filter(
            estado=CxcExtractoBancarioMovimiento.ESTADO_SIN_COINCIDENCIA
        ).count()
        ejecucion.total_ambiguas = movs.filter(
            estado=CxcExtractoBancarioMovimiento.ESTADO_AMBIGUA
        ).count()
        ejecucion.total_aprobadas = movs.filter(
            estado=CxcExtractoBancarioMovimiento.ESTADO_APROBADA
        ).count()
        ejecucion.total_rechazadas = movs.filter(
            estado=CxcExtractoBancarioMovimiento.ESTADO_RECHAZADA
        ).count()
        ejecucion.save(
            using=db_alias,
            update_fields=[
                "total_propuestas",
                "total_sin_coincidencia",
                "total_ambiguas",
                "total_aprobadas",
                "total_rechazadas",
            ],
        )
