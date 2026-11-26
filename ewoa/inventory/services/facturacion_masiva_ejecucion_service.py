"""
Ejecución en lote — facturación masiva.
"""

from __future__ import annotations

import logging
import threading
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractUser
from django.db import close_old_connections, connections, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.core.middleware import (
    clear_current_db_name,
    get_current_db_name,
    set_current_db_name,
)
from ewoa.core.services.notification_service import enviar_notificacion_usuario
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.constants.facturacion_masiva_keys import (
    CLASES_TIPO_DOCUMENTO_FACTURACION_MASIVA,
    EVENTO_WS_FACTURACION_MASIVA,
    PERMISO_GENERAR,
)
from ewoa.inventory.errors.errores_facturacion_masiva import (
    FacturacionMasivaEnCursoError,
    FacturacionMasivaError,
    FacturacionMasivaModuloInactivoError,
    FacturacionMasivaNotFoundError,
    FacturacionMasivaPermissionError,
)
from ewoa.inventory.models.facturacion_masiva import (
    EstadoFacturacionMasivaDetalle,
    EstadoFacturacionMasivaEjecucion,
    FacturacionMasivaEjecucion,
    FacturacionMasivaEjecucionDetalle,
    FacturacionMasivaParametro,
    FacturacionMasivaPeriodoFacturado,
    FacturacionMasivaTerceroConfig,
)
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.facturacion_masiva_config_service import (
    FacturacionMasivaConfigService,
)
from ewoa.inventory.services.facturacion_masiva_helpers import (
    estimar_total_linea_venta,
    q_filtro_buscar_tercero,
    resolver_cantidad_producto,
    resolver_precio_venta_producto,
    validar_requisitos_tipo_masiva,
)
from ewoa.inventory.services.facturacion_masiva_proceso_tercero_service import (
    FacturacionMasivaProcesoTerceroService,
)
from ewoa.users.services.usuario_tipo_documento_service import (
    validar_tipo_documento_permitido_para_usuario,
)

logger = logging.getLogger(__name__)


def _tenant_db(user: AbstractUser | None = None) -> str:
    """
    Alias tenant alineado con DynamicDatabaseRouter (empresa del request).
    """
    from ewoa.core.middleware import get_current_empresa, get_current_user
    from ewoa.core.models.suscriptor import SuscriptorEmpresa
    from ewoa.core.services.company_db_resolver import get_company_db_name

    empresa = get_current_empresa()
    auth = user or get_current_user()
    if not empresa and auth and getattr(auth, "is_authenticated", False):
        eid = getattr(auth, "empresa_id", None)
        if eid:
            empresa = SuscriptorEmpresa.objects.using("default").filter(pk=eid).first()
    if empresa:
        alias = get_company_db_name(empresa.id)
        if alias and alias in connections:
            cached = get_current_db_name()
            if cached and cached != alias:
                logger.warning(
                    "FM tenant: current_db_name=%s distinto de %s (empresa %s)",
                    cached,
                    alias,
                    empresa.id,
                )
            return alias

    actual = get_current_db_name()
    if actual and actual in connections:
        return actual
    return resolve_tenant_db_alias(user)


def _validar_generar(user: AbstractUser) -> None:
    if not user.has_perm(PERMISO_GENERAR):
        raise FacturacionMasivaPermissionError(action=_("generar"))
    if not FacturacionMasivaConfigService.modulo_activo():
        raise FacturacionMasivaModuloInactivoError()


def _validar_tipo_documento(user: AbstractUser, tipo: TipoDocumento) -> None:
    if not tipo.activo:
        raise FacturacionMasivaError(
            message=_("El tipo de documento está inactivo."),
            field="tipo_documento_id",
            code="FMAS_020",
        )
    if tipo.clase_documento not in CLASES_TIPO_DOCUMENTO_FACTURACION_MASIVA:
        raise FacturacionMasivaError(
            message=_("Solo se permiten facturas de venta o remisiones."),
            field="tipo_documento_id",
            code="FMAS_021",
        )
    validar_tipo_documento_permitido_para_usuario(user, tipo.id)
    validar_requisitos_tipo_masiva(tipo)


def _parse_flag_permitir_repetir_periodo(payload: dict[str, Any]) -> bool:
    raw = payload.get("permitir_repetir_periodo")
    if raw is None:
        return False
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() in ("1", "true", "yes", "si", "sí")
    return bool(raw)


def _parse_fecha_factura(valor) -> date:
    if valor is None or valor == "":
        raise FacturacionMasivaError(
            message=_("La fecha de las facturas es obligatoria."),
            field="fecha_factura",
            code="FMAS_023",
        )
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        try:
            return date.fromisoformat(valor.strip()[:10])
        except ValueError as exc:
            raise FacturacionMasivaError(
                message=_("Fecha de factura inválida."),
                field="fecha_factura",
                code="FMAS_026",
            ) from exc
    raise FacturacionMasivaError(
        message=_("Fecha de factura inválida."),
        field="fecha_factura",
        code="FMAS_026",
    )


def _validar_periodo_abierto(fecha: date, db: str) -> tuple[int, int]:
    periodo = Periodo.objects.using(db).filter(anio=fecha.year, mes=fecha.month).first()
    if periodo is None or periodo.estado != EstadoPeriodoChoices.ABIERTO:
        raise FacturacionMasivaError(
            message=_("El periodo de la fecha indicada no existe o está cerrado."),
            field="fecha_factura",
            code="FMAS_022",
        )
    return fecha.year, fecha.month


def _terceros_ya_facturados_en_periodo(anio: int, mes: int, db: str) -> set[int]:
    return set(
        FacturacionMasivaPeriodoFacturado.objects.using(db)
        .filter(
            anio=anio,
            mes=mes,
        )
        .values_list("tercero_id", flat=True)
    )


def _tipo_documento_parametros(db: str) -> TipoDocumento | None:
    param = (
        FacturacionMasivaParametro.objects.using(db)
        .select_related("tipo_documento")
        .filter(pk=1)
        .first()
    )
    if param is None or not param.tipo_documento_id:
        return None
    return param.tipo_documento


def _estimar_config(
    cfg: FacturacionMasivaTerceroConfig,
    tipo_documento: TipoDocumento | None = None,
    fecha_factura: date | None = None,
) -> tuple[int, Decimal]:
    items = 0
    total = Decimal("0")
    rels = (
        "producto",
        "producto__tarifa_iva",
        "producto__tarifa_inc",
        "producto__tarifa_ibua",
    )
    for lp in cfg.productos.select_related(*rels):
        if not lp.producto.activo:
            continue
        items += 1
        cant = resolver_cantidad_producto(lp.cantidad)
        precio = resolver_precio_venta_producto(lp.producto, lp.precio_unitario)
        total += estimar_total_linea_venta(
            lp.producto,
            cant,
            precio,
            tipo_documento,
            fecha_factura=fecha_factura,
        )
    return items, total


def serializar_progreso(ejecucion: FacturacionMasivaEjecucion) -> dict[str, Any]:
    return {
        "hecho": ejecucion.procesados,
        "total": ejecucion.total_terceros,
        "exitos": ejecucion.exitos,
        "incidencias": ejecucion.incidencias,
        "omitidos": ejecucion.omitidos,
        "valor_facturado": str(ejecucion.valor_facturado),
        "estado": ejecucion.estado,
        "tercero_actual": "",
    }


def serializar_ejecucion(ejecucion: FacturacionMasivaEjecucion) -> dict[str, Any]:
    data = {
        "id": ejecucion.id,
        "fecha_factura": ejecucion.fecha_factura.isoformat(),
        "anio": ejecucion.anio,
        "mes": ejecucion.mes,
        "permitir_repetir_periodo": bool(ejecucion.permitir_repetir_periodo),
        "tipo_documento_id": ejecucion.tipo_documento_id,
        "prefijo": ejecucion.prefijo,
        "estado": ejecucion.estado,
        "usuario_id": ejecucion.usuario_id,
        "creado_en": ejecucion.creado_en.isoformat() if ejecucion.creado_en else None,
        "finalizado_en": (
            ejecucion.finalizado_en.isoformat() if ejecucion.finalizado_en else None
        ),
        "progreso": serializar_progreso(ejecucion),
    }
    return data


class FacturacionMasivaEjecucionService:
    @classmethod
    def preview(  # pylint: disable=too-many-locals
        cls, user: AbstractUser, payload: dict[str, Any]
    ) -> dict[str, Any]:
        _validar_generar(user)
        db = _tenant_db(user)
        fecha = _parse_fecha_factura(payload.get("fecha_factura"))
        anio, mes = _validar_periodo_abierto(fecha, db)
        permitir_repetir = _parse_flag_permitir_repetir_periodo(payload)
        tercero_ids = payload.get("tercero_ids") or []
        tipo_doc = _tipo_documento_parametros(db)
        qs = (
            FacturacionMasivaTerceroConfig.objects.using(db)
            .filter(
                activo=True,
                tercero__activo=True,
            )
            .prefetch_related(
                "productos__producto",
                "productos__producto__tarifa_iva",
                "productos__producto__tarifa_inc",
                "productos__producto__tarifa_ibua",
            )
        )
        if tercero_ids:
            qs = qs.filter(tercero_id__in=tercero_ids)
        ya_facturados = _terceros_ya_facturados_en_periodo(anio, mes, db)
        total_terceros = 0
        total_items = 0
        valor_estimado = Decimal("0")
        omitidos = 0
        for cfg in qs:
            if not permitir_repetir and cfg.tercero_id in ya_facturados:
                omitidos += 1
                continue
            items, valor = _estimar_config(cfg, tipo_doc, fecha)
            if items == 0:
                continue
            total_terceros += 1
            total_items += items
            valor_estimado += valor
        return {
            "terceros": total_terceros,
            "items": total_items,
            "valor_estimado": str(valor_estimado.quantize(Decimal("0.01"))),
            "omitidos_periodo": omitidos,
            "permitir_repetir_periodo": permitir_repetir,
            "anio": anio,
            "mes": mes,
        }

    @classmethod
    def encolar_generacion(  # pylint: disable=too-many-locals,broad-exception-caught
        cls, user: AbstractUser, payload: dict[str, Any]
    ) -> FacturacionMasivaEjecucion:
        _validar_generar(user)
        db = _tenant_db(user)
        with transaction.atomic(using=db):
            ejecucion = cls._encolar_generacion_en_db(user, payload, db)
        if (
            not FacturacionMasivaEjecucion.objects.using(db)
            .filter(pk=ejecucion.pk)
            .exists()
        ):
            logger.error(
                "FM ejecución id=%s no persistió en alias=%s (user=%s)",
                ejecucion.pk,
                db,
                getattr(user, "id", None),
            )
            raise FacturacionMasivaError(
                message=_(
                    "No se pudo registrar la ejecución en la base de datos "
                    "de la empresa."
                ),
                code="FMAS_035",
                status_code=500,
            )
        logger.info(
            "FM ejecución id=%s encolada en alias=%s (terceros=%s)",
            ejecucion.pk,
            db,
            ejecucion.total_terceros,
        )
        _programar_ejecucion(
            ejecucion.id,
            db,
            user.id,
            db_alias=db,
        )
        return ejecucion

    @classmethod
    def _encolar_generacion_en_db(  # pylint: disable=too-many-locals
        cls, user: AbstractUser, payload: dict[str, Any], db: str
    ) -> FacturacionMasivaEjecucion:
        FacturacionMasivaParametro.objects.using(db).select_for_update().get_or_create(
            pk=1
        )
        if (
            FacturacionMasivaEjecucion.objects.using(db)
            .filter(
                estado__in=(
                    EstadoFacturacionMasivaEjecucion.PENDIENTE,
                    EstadoFacturacionMasivaEjecucion.EN_PROCESO,
                )
            )
            .exists()
        ):
            raise FacturacionMasivaEnCursoError()

        fecha = _parse_fecha_factura(payload.get("fecha_factura"))
        tipo_id = payload.get("tipo_documento_id")
        prefijo = (payload.get("prefijo") or "").strip()
        if not tipo_id or not prefijo:
            raise FacturacionMasivaError(
                message=_("Fecha, tipo de documento y prefijo son obligatorios."),
                code="FMAS_024",
            )
        anio, mes = _validar_periodo_abierto(fecha, db)
        permitir_repetir = _parse_flag_permitir_repetir_periodo(payload)
        try:
            tipo = TipoDocumento.objects.using(db).get(pk=int(tipo_id))
        except TipoDocumento.DoesNotExist as exc:
            raise FacturacionMasivaNotFoundError(field="tipo_documento_id") from exc
        _validar_tipo_documento(user, tipo)

        tercero_ids = payload.get("tercero_ids") or []
        configs = FacturacionMasivaTerceroConfig.objects.using(db).filter(
            activo=True,
            tercero__activo=True,
        )
        if tercero_ids:
            configs = configs.filter(tercero_id__in=tercero_ids)
        if not configs.exists():
            raise FacturacionMasivaError(
                message=_("No hay terceros activos para facturar."),
                code="FMAS_025",
            )

        ejecucion = FacturacionMasivaEjecucion.objects.using(db).create(
            usuario_id=user.id,
            fecha_factura=fecha,
            anio=anio,
            mes=mes,
            tipo_documento=tipo,
            prefijo=prefijo,
            observacion=(payload.get("observacion") or "").strip(),
            permitir_repetir_periodo=permitir_repetir,
            estado=EstadoFacturacionMasivaEjecucion.PENDIENTE,
        )

        pendientes = 0
        omitidos = 0
        ya_facturados = _terceros_ya_facturados_en_periodo(anio, mes, db)
        for cfg in configs.select_related("tercero"):
            if not permitir_repetir and cfg.tercero_id in ya_facturados:
                FacturacionMasivaEjecucionDetalle.objects.using(db).create(
                    ejecucion=ejecucion,
                    tercero_id=cfg.tercero_id,
                    config=cfg,
                    estado=EstadoFacturacionMasivaDetalle.OMITIDO,
                    detalle=_("Ya facturado en este periodo."),
                    procesado_en=timezone.now(),
                )
                omitidos += 1
                continue
            FacturacionMasivaEjecucionDetalle.objects.using(db).create(
                ejecucion=ejecucion,
                tercero_id=cfg.tercero_id,
                config=cfg,
                estado=EstadoFacturacionMasivaDetalle.PENDIENTE,
            )
            pendientes += 1

        ejecucion.total_terceros = pendientes + omitidos
        ejecucion.omitidos = omitidos
        ejecucion.procesados = omitidos
        ejecucion.save(
            update_fields=["total_terceros", "omitidos", "procesados"],
            using=db,
        )

        param, _created_param = FacturacionMasivaParametro.objects.using(
            db
        ).get_or_create(pk=1)
        param.tipo_documento = tipo
        param.prefijo = prefijo
        param.save(
            update_fields=[
                "tipo_documento",
                "prefijo",
            ],
            using=db,
        )

        return ejecucion

    @classmethod
    def obtener_ejecucion(cls, user: AbstractUser, ejecucion_id: int) -> dict:
        _validar_generar(user)
        db = _tenant_db(user)
        try:
            ej = FacturacionMasivaEjecucion.objects.using(db).get(pk=ejecucion_id)
        except FacturacionMasivaEjecucion.DoesNotExist as exc:
            raise FacturacionMasivaNotFoundError() from exc
        data = serializar_ejecucion(ej)
        ultimo = (
            FacturacionMasivaEjecucionDetalle.objects.using(db)
            .filter(ejecucion_id=ej.id)
            .exclude(estado=EstadoFacturacionMasivaDetalle.PENDIENTE)
            .select_related("tercero")
            .order_by("-procesado_en", "-id")
            .first()
        )
        if ultimo and ultimo.tercero:
            data["progreso"]["tercero_actual"] = ultimo.tercero.descripcion
        return {"message": _("Estado ejecución facturación masiva"), "data": data}

    @classmethod
    def listar_historial(
        cls,
        user: AbstractUser,
        *,
        anio: Optional[int] = None,
        estado: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        _validar_generar(user)
        db = _tenant_db(user)
        qs = FacturacionMasivaEjecucion.objects.using(db).all()
        if anio:
            qs = qs.filter(anio=int(anio))
        if estado:
            qs = qs.filter(estado=estado)
        return [serializar_ejecucion(e) for e in qs[:200]]

    @classmethod
    def listar_detalles(
        cls,
        user: AbstractUser,
        ejecucion_id: int,
        *,
        estado: Optional[str] = None,
        buscar: str = "",
    ) -> list[dict[str, Any]]:
        _validar_generar(user)
        db = _tenant_db(user)
        qs = (
            FacturacionMasivaEjecucionDetalle.objects.using(db)
            .filter(
                ejecucion_id=ejecucion_id,
            )
            .select_related("tercero", "documento")
        )
        if estado:
            qs = qs.filter(estado=estado)
        texto = (buscar or "").strip()
        if texto:
            qs = qs.filter(q_filtro_buscar_tercero(texto))
        filas = []
        for d in qs.order_by("id"):
            doc_ref = ""
            if d.documento_id and d.documento:
                doc_ref = f"{d.documento.prefijo}-{d.documento.numero_documento}"
            filas.append(
                {
                    "id": d.id,
                    "tercero_id": d.tercero_id,
                    "tercero_nombre": d.tercero.descripcion,
                    "identificacion": d.tercero.identificacion,
                    "estado": d.estado,
                    "valor_factura": (
                        str(d.valor_factura) if d.valor_factura is not None else None
                    ),
                    "documento_referencia": doc_ref,
                    "detalle": d.detalle,
                }
            )
        return filas

    @classmethod
    def procesar_siguiente_pendiente(
        cls, user: AbstractUser, ejecucion_id: int
    ) -> bool:
        """Procesa un tercero pendiente.

        Devuelve False si no quedan pendientes.
        """
        ejecucion = FacturacionMasivaEjecucion.objects.get(pk=ejecucion_id)
        if ejecucion.estado not in (
            EstadoFacturacionMasivaEjecucion.PENDIENTE,
            EstadoFacturacionMasivaEjecucion.EN_PROCESO,
        ):
            return False
        if ejecucion.estado == EstadoFacturacionMasivaEjecucion.PENDIENTE:
            ejecucion.estado = EstadoFacturacionMasivaEjecucion.EN_PROCESO
            ejecucion.save(update_fields=["estado", "actualizado_en"])

        detalle = (
            FacturacionMasivaEjecucionDetalle.objects.filter(
                ejecucion_id=ejecucion_id,
                estado=EstadoFacturacionMasivaDetalle.PENDIENTE,
            )
            .order_by("id")
            .first()
        )
        if detalle is None:
            cls._cerrar_ejecucion(ejecucion)
            return False

        detalle = FacturacionMasivaProcesoTerceroService.procesar_detalle(user, detalle)
        cls._actualizar_contadores_ejecucion(ejecucion, detalle)
        pendientes = FacturacionMasivaEjecucionDetalle.objects.filter(
            ejecucion_id=ejecucion_id,
            estado=EstadoFacturacionMasivaDetalle.PENDIENTE,
        ).exists()
        if not pendientes:
            cls._cerrar_ejecucion(ejecucion)
        return True

    @classmethod
    def _actualizar_contadores_ejecucion(
        cls,
        ejecucion: FacturacionMasivaEjecucion,
        detalle: FacturacionMasivaEjecucionDetalle,
    ) -> None:
        ejecucion.refresh_from_db()
        ejecucion.procesados += 1
        if detalle.estado == EstadoFacturacionMasivaDetalle.CORRECTO:
            ejecucion.exitos += 1
            if detalle.valor_factura:
                ejecucion.valor_facturado += detalle.valor_factura
        elif detalle.estado == EstadoFacturacionMasivaDetalle.ERROR:
            ejecucion.incidencias += 1
        elif detalle.estado == EstadoFacturacionMasivaDetalle.OMITIDO:
            ejecucion.omitidos += 1
        ejecucion.save(
            update_fields=[
                "procesados",
                "exitos",
                "incidencias",
                "omitidos",
                "valor_facturado",
                "actualizado_en",
            ]
        )

    @classmethod
    def _cerrar_ejecucion(cls, ejecucion: FacturacionMasivaEjecucion) -> None:
        ejecucion.refresh_from_db()
        if ejecucion.incidencias > 0:
            estado = EstadoFacturacionMasivaEjecucion.COMPLETADA_CON_ERRORES
        else:
            estado = EstadoFacturacionMasivaEjecucion.COMPLETADA
        ejecucion.estado = estado
        ejecucion.finalizado_en = timezone.now()
        ejecucion.save(update_fields=["estado", "finalizado_en", "actualizado_en"])


def ejecutar_ejecucion_en_background(  # pylint: disable=broad-exception-caught
    ejecucion_id: int, db_name: str, user_id: int
) -> None:
    User = get_user_model()
    try:
        set_current_db_name(db_name)
        user = User.objects.using(db_name).get(pk=user_id)
        while FacturacionMasivaEjecucionService.procesar_siguiente_pendiente(
            user, ejecucion_id
        ):
            pass
        ej = FacturacionMasivaEjecucion.objects.using(db_name).get(pk=ejecucion_id)
        enviar_notificacion_usuario(
            user_id,
            _("Facturación masiva finalizada"),
            _("Ejecución #%(id)s: %(exitos)s correctas, %(errores)s incidencias.")
            % {
                "id": ej.id,
                "exitos": ej.exitos,
                "errores": ej.incidencias,
            },
            nivel="warning" if ej.incidencias else "success",
            evento=EVENTO_WS_FACTURACION_MASIVA,
            ejecucion_id=ej.id,
        )
    except Exception:
        logger.exception("Fallo ejecución facturación masiva %s", ejecucion_id)
        try:
            ej = FacturacionMasivaEjecucion.objects.using(db_name).get(pk=ejecucion_id)
            ej.estado = EstadoFacturacionMasivaEjecucion.ERROR
            ej.finalizado_en = timezone.now()
            ej.mensaje_error = _("Error interno en el proceso.")
            ej.save(update_fields=["estado", "finalizado_en", "mensaje_error"])
        except Exception:
            logger.exception("No se pudo marcar error ejecución %s", ejecucion_id)
    finally:
        clear_current_db_name()
        close_old_connections()


def _programar_ejecucion(
    ejecucion_id: int,
    db_name: str,
    user_id: int,
    *,
    db_alias: str,
) -> None:
    """
    Arranca el lote tras commit; nunca dentro de atomic de encolar.
    """

    def _lanzar() -> None:
        if getattr(settings, "TESTING", False):
            ejecutar_ejecucion_en_background(ejecucion_id, db_name, user_id)
            return
        threading.Thread(
            target=ejecutar_ejecucion_en_background,
            kwargs={
                "ejecucion_id": ejecucion_id,
                "db_name": db_name,
                "user_id": user_id,
            },
            daemon=True,
            name=f"fact-masiva-{ejecucion_id}",
        ).start()

    conn = transaction.get_connection(db_alias)
    if conn.in_atomic_block:
        transaction.on_commit(_lanzar, using=db_alias)
        return
    _lanzar()
