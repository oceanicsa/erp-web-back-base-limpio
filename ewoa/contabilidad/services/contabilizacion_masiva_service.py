"""
Contabilización masiva de documentos pendientes (Utilidades > Eventos de cola).
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import Exists, OuterRef

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    ESTADOS_REENCOLABLES_CONTABILIDAD,
    PENDIENTE_CONTABILIDAD,
    SIN_INTERFAZAR,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_INVENTORY,
    ORIGEN_POS,
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.errors.errores_evento_cola_contabilidad import (
    ContabilizacionMasivaConfirmarExclusionError,
    ContabilizacionMasivaPreguntaPreModuloError,
    EventoColaContabilidadPermissionError,
    EventoColaContabilidadSinEmpresaError,
)
from ewoa.contabilidad.services.contabilizacion_masiva_filtros import (
    FiltrosContabilizacionMasiva,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.utils.plan_modulo import (
    _resolver_empresa_id,
    empresa_tiene_modulo_contabilidad_para_usuario,
)
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxc.services.recibo_interfaz_contabilidad_service import (
    ReciboInterfazContabilidadService,
)
from ewoa.cxc.utils.interfaz_contabilidad import tipo_recibo_cxc_contabiliza
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.cxp.services.egreso_interfaz_contabilidad_service import (
    EgresoInterfazContabilidadService,
)
from ewoa.cxp.utils.interfaz_contabilidad import tipo_egreso_cxp_contabiliza
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.services.documento_interfaz_contabilidad_service import (
    DocumentoInterfazContabilidadService,
)
from ewoa.inventory.utils.interfaz_contabilidad import (
    documento_requiere_interfaz_contabilidad,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso
from ewoa.pos.services.pos_recibo_interfaz_contabilidad_service import (
    PosReciboInterfazContabilidadService,
)
from ewoa.pos.utils.interfaz_contabilidad import pos_recibo_contabiliza

_ESTADOS_EVENTO_COLA_ACTIVO = (
    EstadoEventoColaChoices.PENDIENTE_PUBLICAR,
    EstadoEventoColaChoices.PUBLICADO,
    EstadoEventoColaChoices.PROCESANDO,
)
_PERM_VIEW = "contabilidad.view_documentoct"
_PERM_CHANGE = "contabilidad.change_documentoct"


class ContabilizacionMasivaService:
    @classmethod
    def resumen(
        cls,
        user: AbstractUser,
        *,
        filtros: FiltrosContabilizacionMasiva | None = None,
    ) -> dict[str, Any]:
        cls._validar_acceso(user, requiere_change=False)
        filtros = filtros or FiltrosContabilizacionMasiva.vacio()
        pendientes = cls._conteos_pendientes(user, filtros=filtros)
        requiere_pregunta = pendientes["pre_modulo"] > 0
        return {
            "pendientes_estandar": pendientes["estandar"],
            "pendientes_pre_modulo": pendientes["pre_modulo"],
            "pendientes_total": pendientes["total"],
            "requiere_pregunta_pre_modulo": requiere_pregunta,
            "preferencia_pre_modulo": None,
        }

    @classmethod
    def ejecutar(
        cls,
        user: AbstractUser,
        *,
        incluir_pre_modulo: bool | None,
        confirmar_exclusion_pre_modulo: bool,
        filtros: FiltrosContabilizacionMasiva | None = None,
    ) -> dict[str, Any]:
        cls._validar_acceso(user, requiere_change=True)
        filtros = filtros or FiltrosContabilizacionMasiva.vacio()
        conteos = cls._conteos_pendientes(user, filtros=filtros)
        incluir = cls._resolver_incluir_pre_modulo(
            incluir_pre_modulo=incluir_pre_modulo,
            confirmar_exclusion=confirmar_exclusion_pre_modulo,
            cantidad_pre_modulo=conteos["pre_modulo"],
        )

        resultado = cls._procesar_documentos(
            user,
            incluir_pre_modulo=incluir,
            filtros=filtros,
        )
        resultado["incluyo_pre_modulo"] = incluir
        resultado["preferencia_pre_modulo"] = None
        return resultado

    @classmethod
    def _validar_acceso(cls, user: AbstractUser, *, requiere_change: bool) -> None:
        if not user or not user.is_authenticated:
            raise EventoColaContabilidadPermissionError(action="contabilizar")
        permiso = _PERM_CHANGE if requiere_change else _PERM_VIEW
        if not user.has_perm(permiso):
            raise EventoColaContabilidadPermissionError(action="contabilizar")
        if _resolver_empresa_id(user) is None:
            raise EventoColaContabilidadSinEmpresaError()
        if not empresa_tiene_modulo_contabilidad_para_usuario(user):
            raise EventoColaContabilidadPermissionError(
                action="contabilizar (módulo contabilidad inactivo)"
            )

    @classmethod
    def _resolver_incluir_pre_modulo(
        cls,
        *,
        incluir_pre_modulo: bool | None,
        confirmar_exclusion: bool,
        cantidad_pre_modulo: int,
    ) -> bool:
        if incluir_pre_modulo is not None:
            if incluir_pre_modulo:
                return True
            if cantidad_pre_modulo <= 0:
                return False
            if not confirmar_exclusion:
                raise ContabilizacionMasivaConfirmarExclusionError()
            return False
        if cantidad_pre_modulo <= 0:
            return False
        raise ContabilizacionMasivaPreguntaPreModuloError(cantidad_pre_modulo)

    @classmethod
    def _registro_aplica_contabilizacion_masiva(cls, registro, origen: str) -> bool:
        if origen == ORIGEN_CXC:
            return tipo_recibo_cxc_contabiliza(registro.tipo_documento_recibo)
        if origen == ORIGEN_CXP:
            return tipo_egreso_cxp_contabiliza(registro.tipo_documento_egreso)
        if origen == ORIGEN_POS:
            return pos_recibo_contabiliza(registro)
        return True

    @classmethod
    def _ids_con_evento_cola_activo(
        cls, origen: str, *, tipo_recibo_pos: str | None = None
    ) -> set[int]:
        qs = EventoCola.objects.filter(
            dominio=DOMINIO_CONTABILIDAD,
            origen=origen,
            estado__in=_ESTADOS_EVENTO_COLA_ACTIVO,
            referencia_id__isnull=False,
        )
        if origen == ORIGEN_POS and tipo_recibo_pos:
            qs = qs.filter(payload__tipo_recibo_pos=tipo_recibo_pos)
        return set(qs.values_list("referencia_id", flat=True))

    @classmethod
    def _documento_inv_es_pre_modulo(cls, documento: Documento) -> bool:
        return (
            documento.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )

    @classmethod
    def _documento_inv_candidato(
        cls,
        documento: Documento,
        bloqueados_inv: set[int] | None = None,
    ) -> bool:
        if documento.anulado or documento.en_estado_edicion():
            return False
        if not documento_requiere_interfaz_contabilidad(documento):
            return False
        if not cls._documento_tiene_detalle_masiva(documento):
            return False
        bloqueados = (
            bloqueados_inv
            if bloqueados_inv is not None
            else cls._ids_con_evento_cola_activo(ORIGEN_INVENTORY)
        )
        if documento.pk in bloqueados:
            return False
        return True

    @classmethod
    def consecutivos_pendientes(
        cls,
        user: AbstractUser,
        *,
        filtros: FiltrosContabilizacionMasiva,
    ) -> dict[str, Any]:
        cls._validar_acceso(user, requiere_change=False)
        if not filtros.tipo_documento_id:
            return {"consecutivos": [], "total": 0}
        sin_rango = FiltrosContabilizacionMasiva(
            fecha_desde=filtros.fecha_desde,
            fecha_hasta=filtros.fecha_hasta,
            bodega_id=filtros.bodega_id,
            tipo_documento_id=filtros.tipo_documento_id,
        )
        bloqueados_inv = cls._ids_con_evento_cola_activo(ORIGEN_INVENTORY)
        numeros: set[int] = set()
        for doc in cls._iter_candidatos_inventario(sin_rango):
            if not cls._documento_inv_candidato(doc, bloqueados_inv):
                continue
            numeros.add(doc.numero_documento)
        ordenados = sorted(numeros)[:2000]
        return {"consecutivos": ordenados, "total": len(ordenados)}

    @classmethod
    def _conteos_pendientes(
        cls,
        user: AbstractUser,
        *,
        filtros: FiltrosContabilizacionMasiva,
    ) -> dict[str, int]:
        estandar = 0
        pre_modulo = 0
        bloqueados_inv = cls._ids_con_evento_cola_activo(ORIGEN_INVENTORY)
        for doc in cls._iter_candidatos_inventario(filtros):
            if not cls._documento_inv_candidato(doc, bloqueados_inv):
                continue
            if cls._documento_inv_es_pre_modulo(doc):
                pre_modulo += 1
            elif doc.estado_interfaz_contabilidad == PENDIENTE_CONTABILIDAD:
                estandar += 1
        estandar += cls._conteo_cxc_cxp_pos(
            solo_pre_modulo=False,
            filtros=filtros,
        )
        pre_modulo += cls._conteo_cxc_cxp_pos(
            solo_pre_modulo=True,
            filtros=filtros,
        )
        return {
            "estandar": estandar,
            "pre_modulo": pre_modulo,
            "total": estandar + pre_modulo,
        }

    @classmethod
    def _documento_tiene_detalle_masiva(cls, documento: Documento) -> bool:
        if documento.documentos_items.all():
            return True
        if documento.activos_fijos_documento.all():
            return True
        return bool(getattr(documento, "_masiva_tiene_gasto", False))

    @classmethod
    def _iter_candidatos_inventario(
        cls,
        filtros: FiltrosContabilizacionMasiva | None = None,
    ):
        filtros = filtros or FiltrosContabilizacionMasiva.vacio()
        tiene_gasto = GastoDocumento.objects.filter(documento_id=OuterRef("pk"))
        qs = (
            Documento.objects.filter(
                anulado=False,
                estado_interfaz_contabilidad__in=(
                    SIN_INTERFAZAR,
                    PENDIENTE_CONTABILIDAD,
                ),
            )
            .select_related(
                "tipo_de_documento",
                "factura_origen",
                "factura_origen__tipo_de_documento",
            )
            .prefetch_related("documentos_items", "activos_fijos_documento")
            .annotate(_masiva_tiene_gasto=Exists(tiene_gasto))
        )
        return filtros.aplica_filtros_inventario(qs)

    @classmethod
    def _conteo_cxc_cxp_pos(
        cls,
        *,
        solo_pre_modulo: bool,
        filtros: FiltrosContabilizacionMasiva,
    ) -> int:
        total = 0
        filas_cxc_cxp_pos = (
            (ReciboCaja, ORIGEN_CXC, None),
            (EgresoPago, ORIGEN_CXP, None),
            (PosReciboIngreso, ORIGEN_POS, TIPO_RECIBO_POS_INGRESO),
            (PosReciboEgreso, ORIGEN_POS, TIPO_RECIBO_POS_EGRESO),
        )
        for modelo, origen, tipo_pos in filas_cxc_cxp_pos:
            bloqueados = cls._ids_con_evento_cola_activo(
                origen,
                tipo_recibo_pos=tipo_pos,
            )
            qs = modelo.objects.filter(
                estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
            )
            qs = filtros.aplica_filtros_registro_simple(qs)
            if solo_pre_modulo:
                qs = qs.filter(
                    estado_interfaz_contabilidad=SIN_INTERFAZAR,
                ).exclude(pk__in=bloqueados)
            else:
                qs = qs.filter(
                    estado_interfaz_contabilidad=PENDIENTE_CONTABILIDAD,
                ).exclude(pk__in=bloqueados)
            for registro in qs.iterator():
                if cls._registro_aplica_contabilizacion_masiva(registro, origen):
                    total += 1
        return total

    @classmethod
    def _registrar_item(  # pylint: disable=too-many-arguments
        cls,
        destino: dict[str, list],
        *,
        origen: str,
        referencia_id: int,
        encolado: bool,
        motivo: str | None,
    ) -> None:
        if encolado:
            destino["encolados"].append(
                {"origen": origen, "referencia_id": referencia_id}
            )
            return
        destino["omitidos"].append(
            {
                "origen": origen,
                "referencia_id": referencia_id,
                "motivo": motivo or "no_aplica",
            }
        )

    @classmethod
    def _encolar_documento_inv(cls, user, documento: Documento) -> dict[str, Any]:
        for momento in ("pagar", "cerrar"):
            resultado = DocumentoInterfazContabilidadService.encolar_si_aplica(
                user,
                documento,
                momento=momento,
            )
            if resultado.get("encolado"):
                return resultado
        return resultado

    @classmethod
    def _procesar_documentos(
        cls,
        user: AbstractUser,
        *,
        incluir_pre_modulo: bool,
        filtros: FiltrosContabilizacionMasiva,
    ) -> dict[str, Any]:
        encolados: list[dict[str, Any]] = []
        omitidos: list[dict[str, Any]] = []
        destino = {"encolados": encolados, "omitidos": omitidos}
        bloqueados_inv = cls._ids_con_evento_cola_activo(ORIGEN_INVENTORY)

        for documento in cls._iter_candidatos_inventario(filtros):
            if not cls._documento_inv_candidato(documento, bloqueados_inv):
                continue
            es_pre = cls._documento_inv_es_pre_modulo(documento)
            if es_pre and not incluir_pre_modulo:
                continue
            if not es_pre and documento.estado_interfaz_contabilidad != (
                PENDIENTE_CONTABILIDAD
            ):
                continue
            with transaction.atomic():
                resultado = cls._encolar_documento_inv(user, documento)
                cls._registrar_item(
                    destino,
                    origen=ORIGEN_INVENTORY,
                    referencia_id=documento.pk,
                    encolado=bool(resultado.get("encolado")),
                    motivo=resultado.get("motivo"),
                )

        cls._procesar_modelo_simple(
            user,
            destino,
            modelo=ReciboCaja,
            origen=ORIGEN_CXC,
            servicio=ReciboInterfazContabilidadService,
            incluir_pre_modulo=incluir_pre_modulo,
            filtros=filtros,
        )
        cls._procesar_modelo_simple(
            user,
            destino,
            modelo=EgresoPago,
            origen=ORIGEN_CXP,
            servicio=EgresoInterfazContabilidadService,
            incluir_pre_modulo=incluir_pre_modulo,
            filtros=filtros,
        )
        for modelo, tipo_pos in (
            (PosReciboIngreso, TIPO_RECIBO_POS_INGRESO),
            (PosReciboEgreso, TIPO_RECIBO_POS_EGRESO),
        ):
            cls._procesar_modelo_simple(
                user,
                destino,
                modelo=modelo,
                origen=ORIGEN_POS,
                servicio=PosReciboInterfazContabilidadService,
                incluir_pre_modulo=incluir_pre_modulo,
                tipo_recibo_pos=tipo_pos,
                filtros=filtros,
            )

        return {
            "message": "Contabilización masiva finalizada.",
            "data": {
                "encolados": encolados,
                "omitidos": omitidos,
                "total_encolados": len(encolados),
                "total_omitidos": len(omitidos),
            },
        }

    @classmethod
    def _procesar_modelo_simple(  # pylint: disable=too-many-arguments
        cls,
        user,
        destino: dict[str, list],
        *,
        modelo,
        origen: str,
        servicio,
        incluir_pre_modulo: bool,
        tipo_recibo_pos: str | None = None,
        filtros: FiltrosContabilizacionMasiva | None = None,
    ) -> None:
        filtros = filtros or FiltrosContabilizacionMasiva.vacio()
        bloqueados = cls._ids_con_evento_cola_activo(
            origen,
            tipo_recibo_pos=tipo_recibo_pos,
        )
        estados = [PENDIENTE_CONTABILIDAD]
        if incluir_pre_modulo:
            estados.append(SIN_INTERFAZAR)
        qs = modelo.objects.filter(
            estado_interfaz_contabilidad__in=estados,
        ).exclude(pk__in=bloqueados)
        qs = filtros.aplica_filtros_registro_simple(qs)
        for registro in qs.iterator():
            estado = registro.estado_interfaz_contabilidad
            if estado == SIN_INTERFAZAR and not incluir_pre_modulo:
                continue
            if estado not in (PENDIENTE_CONTABILIDAD, SIN_INTERFAZAR):
                continue
            if not cls._registro_aplica_contabilizacion_masiva(registro, origen):
                continue
            with transaction.atomic():
                resultado = servicio.encolar_si_aplica(user, registro)
                cls._registrar_item(
                    destino,
                    origen=origen,
                    referencia_id=registro.pk,
                    encolado=bool(resultado.get("encolado")),
                    motivo=resultado.get("motivo"),
                )
