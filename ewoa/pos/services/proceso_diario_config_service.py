"""
Validación de cambios de configuración proceso diario (PATCH config general).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from django.db.models import Exists, OuterRef
from django.utils.translation import gettext as _

from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoEdicionChoices,
)
from ewoa.pos.constants import (
    CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
    CONFIG_USA_PROCESO_DIARIO,
    TIPO_OPERACION_RESTAURANTE,
    TIPO_OPERACION_RETAIL,
)
from ewoa.pos.errors.errores_proceso_diario_config import (
    ProcesoDiarioConfigConflictError,
    ProcesoDiarioConfigPermissionError,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.kds import EstadoPreparacionChoices, PosKdsItemInfo
from ewoa.pos.services.proceso_diario_operacion_service import (
    ProcesoDiarioOperacionService,
)
from ewoa.pos.utils.fecha_operativa import q_fecha_operativa_documento


def leer_tipo_operacion_config(db_alias: str) -> str:
    row = (
        ConfiguracionGeneral.objects.using(db_alias)
        .filter(configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION)
        .first()
    )
    raw = (row.valor_texto if row else None) or TIPO_OPERACION_RETAIL
    raw = str(raw).strip().lower()
    if raw == TIPO_OPERACION_RESTAURANTE:
        return TIPO_OPERACION_RESTAURANTE
    return TIPO_OPERACION_RETAIL


def _leer_bool_config(db_alias: str, clave: str, default: bool) -> bool:
    row = (
        ConfiguracionGeneral.objects.using(db_alias)
        .filter(configuracion=clave)
        .first()
    )
    if row is None or row.valor_booleano is None:
        return default
    return bool(row.valor_booleano)


def _valor_propuesto_en_lote(
    configuraciones: list[dict[str, Any]],
    clave: str,
    *,
    tipo_esperado: int,
) -> Any | None:
    for item in configuraciones:
        if item.get("configuracion") != clave:
            continue
        if item.get("tipo") != tipo_esperado:
            continue
        if tipo_esperado == 2:
            return item.get("valor_booleano")
        if tipo_esperado == 1:
            return item.get("valor_texto")
    return None


def usuario_es_administrador_proceso_diario(user: Any) -> bool:
    """Staff, superuser o grupo tenant Administrador."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        return True
    groups = getattr(user, "groups", None)
    if groups is None:
        return False
    return groups.filter(name__iexact="Administrador").exists()


def _controles_dia_abierto(db_alias: str):
    return (
        PosControlDiario.objects.using(db_alias)
        .filter(esta_aperturado=True)
        .select_related("bodega")
        .order_by("bodega__descripcion", "-fecha")
    )


def _hay_dia_abierto(db_alias: str) -> bool:
    return _controles_dia_abierto(db_alias).exists()


def _etiqueta_bodega_control(row: PosControlDiario) -> str:
    bodega = row.bodega
    desc = (getattr(bodega, "descripcion", None) or "Caja").strip()
    pref = (getattr(bodega, "prefijo", None) or "").strip()
    if pref:
        return f"{desc} ({pref})"
    return desc


def _textos_aviso_dia_abierto_config(
    db_alias: str,
) -> tuple[str, str, list[dict[str, Any]]]:
    """
    Mensaje de aviso cuando alguna caja del tenant tiene turno abierto.

    No usa solo la caja del usuario: el bloqueo de configuración es global.
    """
    filas = list(_controles_dia_abierto(db_alias))
    if not filas:
        return "", "", []

    detalle: list[dict[str, Any]] = []
    partes: list[str] = []
    for row in filas:
        fecha_fmt = row.fecha.strftime("%d/%m/%Y")
        etiqueta = _etiqueta_bodega_control(row)
        partes.append(
            _("%(bodega)s, fecha %(fecha)s")
            % {"bodega": etiqueta, "fecha": fecha_fmt}
        )
        detalle.append(
            {
                "bodega_id": row.bodega_id,
                "bodega_descripcion": etiqueta,
                "fecha": row.fecha.isoformat(),
            }
        )

    if len(partes) == 1:
        message = _("Hay un día de caja abierto: %(detalle)s.") % {
            "detalle": partes[0]
        }
    else:
        message = _("Hay días de caja abiertos: %(detalle)s.") % {
            "detalle": "; ".join(partes)
        }

    solution = _(
        "Vaya a Facturación → Proceso diario → Cerrar día en cada caja "
        "indicada (usuario con esa caja asignada o un administrador). "
        "Después podrá cambiar el proceso diario o el modo tienda/restaurante."
    )
    return message, solution, detalle


def _textos_aviso_dia_abierto_proceso_inactivo(
    db_alias: str,
) -> tuple[str, str]:
    filas = list(_controles_dia_abierto(db_alias))
    if not filas:
        return "", ""

    partes = [
        _("%(bodega)s, fecha %(fecha)s")
        % {
            "bodega": _etiqueta_bodega_control(row),
            "fecha": row.fecha.strftime("%d/%m/%Y"),
        }
        for row in filas
    ]
    cuerpo = partes[0] if len(partes) == 1 else "; ".join(partes)
    if len(partes) == 1:
        message = _(
            "Hay un día de caja abierto y el proceso diario está "
            "desactivado: %(detalle)s."
        ) % {"detalle": cuerpo}
    else:
        message = _(
            "Hay días de caja abiertos y el proceso diario está "
            "desactivado: %(detalle)s."
        ) % {"detalle": cuerpo}
    solution = _(
        "Active el proceso diario para ver Facturación → Proceso diario → "
        "Cerrar día en cada caja indicada."
    )
    return message, solution


def _documentos_mesa_con_pedido_qs(doc_qs):
    """Mesa ocupada solo si el documento tiene al menos una línea."""
    items_en_doc = DocumentoItem.objects.filter(documento_id=OuterRef("pk"))
    return doc_qs.filter(
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        mesa_id__isnull=False,
    ).filter(Exists(items_en_doc))


def _impedimentos_modo_restaurante(
    db_alias: str,
    *,
    bodega_id: int | None = None,
    fecha_d: date | None = None,
    prefijo_caja: str | None = None,
) -> dict[str, int]:
    doc_qs = Documento.objects.using(db_alias).filter(anulado=False)
    if bodega_id is not None:
        doc_qs = doc_qs.filter(documentos_items__bodega_id=bodega_id).distinct()
    if fecha_d is not None:
        pref = (prefijo_caja or "").strip() or None
        doc_qs = doc_qs.filter(q_fecha_operativa_documento(fecha_d, prefijo=pref))

    mesas_abiertas = (
        _documentos_mesa_con_pedido_qs(doc_qs)
        .values("mesa_id")
        .distinct()
        .count()
    )
    precuentas_abiertas = doc_qs.filter(
        precuenta_generada=True,
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
    ).count()

    kds_qs = PosKdsItemInfo.objects.using(db_alias).filter(
        estado_preparacion=EstadoPreparacionChoices.PENDIENTE,
        documento_item__documento__anulado=False,
        documento_item__documento__estado_edicion=EstadoEdicionChoices.EN_EDICION,
    )
    if bodega_id is not None:
        kds_qs = kds_qs.filter(
            documento_item__bodega_id=bodega_id,
        )
    if fecha_d is not None:
        pref = (prefijo_caja or "").strip() or None
        kds_qs = kds_qs.filter(
            q_fecha_operativa_documento(
                fecha_d,
                prefijo=pref,
                field_prefix="documento_item__documento__",
            )
        )
    comandas_pendientes = kds_qs.count()

    return {
        "mesas_abiertas": mesas_abiertas,
        "comandas_pendientes": comandas_pendientes,
        "precuentas_abiertas": precuentas_abiertas,
    }


def _mensaje_y_solucion_cambio_a_retail(imp: dict[str, int]) -> tuple[str, str]:
    mensajes: list[str] = []
    soluciones: list[str] = []
    if imp["mesas_abiertas"]:
        n = imp["mesas_abiertas"]
        mensajes.append(
            _("%(n)s mesa(s) con pedido abierto") % {"n": n}
        )
        soluciones.append(
            _("En POS Restaurante, cobre o anule cada pedido de mesa abierto")
        )
    if imp["precuentas_abiertas"]:
        n = imp["precuentas_abiertas"]
        mensajes.append(
            _("%(n)s precuenta(s) sin cerrar el pedido") % {"n": n}
        )
        soluciones.append(_("Cobre o anule los pedidos con precuenta impresa"))
    if imp["comandas_pendientes"]:
        n = imp["comandas_pendientes"]
        mensajes.append(
            _("%(n)s línea(s) en cocina (KDS) sin marcar como preparadas")
            % {"n": n}
        )
        soluciones.append(
            _(
                "En Cocina (KDS), marque como preparadas las comandas de los "
                "pedidos que siguen abiertos; el cobro no actualiza el KDS"
            )
        )
    if mensajes:
        message = _("No puede pasar a modo tienda: %(razones)s.") % {
            "razones": "; ".join(mensajes)
        }
    else:
        message = _(
            "No puede pasar a modo retail con mesas, precuentas "
            "o comandas de cocina pendientes."
        )
    if soluciones:
        solution = ". ".join(soluciones) + "."
    else:
        solution = _(
            "Cierre o pague los pedidos abiertos y complete las "
            "comandas en cocina antes de cambiar a retail."
        )
    return message, solution


class ProcesoDiarioConfigService:
    @staticmethod
    def obtener_avisos_cambio_config(db_alias: str) -> list[dict[str, Any]]:
        """
        Avisos informativos para la UI de configuración (sin lanzar excepción).
        """
        avisos: list[dict[str, Any]] = []
        usa = _leer_bool_config(db_alias, CONFIG_USA_PROCESO_DIARIO, False)
        tipo = leer_tipo_operacion_config(db_alias)
        hay_dia_abierto = _hay_dia_abierto(db_alias)

        if hay_dia_abierto and not usa:
            msg_inact, sol_inact = _textos_aviso_dia_abierto_proceso_inactivo(
                db_alias
            )
            _, _, detalle = _textos_aviso_dia_abierto_config(db_alias)
            avisos.append(
                {
                    "code": "CONFIG_PROCESO_DIARIO_DIA_ABIERTO_INACTIVO",
                    "message": msg_inact,
                    "solution": sol_inact,
                    "field": CONFIG_USA_PROCESO_DIARIO,
                    "detalle": detalle,
                }
            )
        elif hay_dia_abierto:
            msg_abierto, sol_abierto, detalle = _textos_aviso_dia_abierto_config(
                db_alias
            )
            avisos.append(
                {
                    "code": "CONFIG_PROCESO_DIARIO_DIA_ABIERTO",
                    "message": msg_abierto,
                    "solution": sol_abierto,
                    "field": CONFIG_USA_PROCESO_DIARIO,
                    "bloquea": "cualquier_cambio",
                    "detalle": detalle,
                }
            )

        if usa and tipo == TIPO_OPERACION_RESTAURANTE:
            imp = _impedimentos_modo_restaurante(db_alias)
            if any(imp.values()):
                message, solution = _mensaje_y_solucion_cambio_a_retail(imp)
                avisos.append(
                    {
                        "code": "CONFIG_PROCESO_DIARIO_MESAS_ABIERTAS",
                        "message": message,
                        "solution": solution,
                        "field": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                        "bloquea": "cambio_a_retail",
                        "detalle": imp,
                    }
                )
        return avisos

    @staticmethod
    def validar_actualizacion_lote(
        configuraciones: list[dict[str, Any]],
        *,
        db_alias: str,
        user: Any = None,
    ) -> None:
        """Lanza ``ProcesoDiarioConfigConflictError`` si el cambio no está permitido."""
        prop_usa = _valor_propuesto_en_lote(
            configuraciones, CONFIG_USA_PROCESO_DIARIO, tipo_esperado=2
        )
        prop_tipo = _valor_propuesto_en_lote(
            configuraciones,
            CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            tipo_esperado=1,
        )
        if prop_usa is None and prop_tipo is None:
            return

        if prop_tipo is not None and not usuario_es_administrador_proceso_diario(
            user
        ):
            raise ProcesoDiarioConfigPermissionError()

        usa_actual = _leer_bool_config(db_alias, CONFIG_USA_PROCESO_DIARIO, False)
        tipo_actual = leer_tipo_operacion_config(db_alias)

        usa_nuevo = usa_actual if prop_usa is None else bool(prop_usa)
        if prop_tipo is None:
            tipo_nuevo = tipo_actual
        else:
            raw = str(prop_tipo or TIPO_OPERACION_RETAIL).strip().lower()
            tipo_nuevo = (
                TIPO_OPERACION_RESTAURANTE
                if raw == TIPO_OPERACION_RESTAURANTE
                else TIPO_OPERACION_RETAIL
            )

        if usa_nuevo == usa_actual and tipo_nuevo == tipo_actual:
            return

        activando = not usa_actual and usa_nuevo
        if not activando and _hay_dia_abierto(db_alias):
            msg_abierto, sol_abierto, _ = _textos_aviso_dia_abierto_config(db_alias)
            raise ProcesoDiarioConfigConflictError(
                code="CONFIG_PROCESO_DIARIO_DIA_ABIERTO",
                message=msg_abierto or _("Hay un día de caja abierto."),
                solution=sol_abierto,
                field=CONFIG_USA_PROCESO_DIARIO,
            )

        if (
            usa_actual
            and tipo_actual == TIPO_OPERACION_RESTAURANTE
            and tipo_nuevo == TIPO_OPERACION_RETAIL
        ):
            imp = _impedimentos_modo_restaurante(db_alias)
            if any(imp.values()):
                message, solution = _mensaje_y_solucion_cambio_a_retail(imp)
                raise ProcesoDiarioConfigConflictError(
                    code="CONFIG_PROCESO_DIARIO_MESAS_ABIERTAS",
                    message=message,
                    solution=solution,
                    field=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                )

    @staticmethod
    def impedimentos_cierre_restaurante(
        db_alias: str | None,
        *,
        bodega_id: int,
        fecha_d: date,
        prefijo_caja: str,
    ) -> list[dict[str, Any]]:
        """Bloqueos extra al cerrar día en modo restaurante (solo esta caja/turno)."""
        alias = db_alias or "default"
        if not ProcesoDiarioOperacionService.es_modo_restaurante(using_db=alias):
            return []
        imp = _impedimentos_modo_restaurante(
            alias,
            bodega_id=bodega_id,
            fecha_d=fecha_d,
            prefijo_caja=prefijo_caja,
        )
        bloqueos: list[dict[str, Any]] = []
        if imp["mesas_abiertas"]:
            bloqueos.append(
                {
                    "code": "POS_REST_001",
                    "message": (
                        f"Hay {imp['mesas_abiertas']} mesa(s) con pedido abierto."
                    ),
                    "solution": "Pague o anule los documentos de mesa antes de cerrar.",
                    "cantidad": imp["mesas_abiertas"],
                    "field": "mesa",
                }
            )
        if imp["comandas_pendientes"]:
            bloqueos.append(
                {
                    "code": "POS_REST_002",
                    "message": (
                        f"Hay {imp['comandas_pendientes']} línea(s) pendientes "
                        "en comandas de cocina."
                    ),
                    "solution": (
                        "En Cocina (KDS), marque como preparadas las líneas "
                        "de pedidos que siguen abiertos; el cobro no actualiza "
                        "el estado en cocina."
                    ),
                    "cantidad": imp["comandas_pendientes"],
                    "field": "comanda_cocina",
                }
            )
        if imp["precuentas_abiertas"]:
            bloqueos.append(
                {
                    "code": "POS_REST_003",
                    "message": (
                        f"Hay {imp['precuentas_abiertas']} precuenta(s) "
                        "sin cerrar el pedido."
                    ),
                    "solution": "Cobre o anule los pedidos con precuenta impresa.",
                    "cantidad": imp["precuentas_abiertas"],
                    "field": "precuenta",
                }
            )
        return bloqueos
