"""
Servicio de previsualización — borrador de impuestos (Fase 2).

Orquesta creación del borrador por período, cálculo, edición manual de valores
y serialización para JSON/export.
"""

from __future__ import annotations
from django.utils.translation import gettext as _

from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from ewoa.common.utils.periodo_utils import obtener_periodo
from ewoa.contabilidad.errors.errores_borrador_impuesto import (
    BorradorImpuestoCasillaNoEncontradaError,
    BorradorImpuestoDatoRequeridoError,
    BorradorImpuestoDatosInvalidosError,
    BorradorImpuestoDeclaracionNoEncontradaError,
    BorradorImpuestoIcaActividadNoEncontradaError,
    BorradorImpuestoPeriodoInvalidoError,
)
from ewoa.contabilidad.models.borrador_impuesto import (
    BorradorImpuestoCasilla,
    BorradorImpuestoDeclaracion,
    BorradorImpuestoDeclaracionValor,
    BorradorImpuestoIcaActividad,
)
from ewoa.contabilidad.services.borrador_impuesto_calculo_service import (
    BorradorImpuestoCalculoService,
)
from ewoa.contabilidad.services.borrador_impuesto_constants import (
    FORMULARIO_DIAN_POR_TIPO,
    ICA_NUMEROS_CASILLA,
    MES_MAXIMO_BORRADOR_IMPUESTO,
    EstadoBorradorImpuestoDeclaracionChoices,
    TipoImpuestoBorradorChoices,
)
from ewoa.contabilidad.services.borrador_impuesto_permissions import (
    validar_permiso_preview,
)


def _parse_tipo_impuesto(valor: Any) -> int:
    try:
        tipo = int(valor)
    except (TypeError, ValueError) as exc:
        raise BorradorImpuestoDatosInvalidosError(
            "El tipo de impuesto no es válido.",
            field="tipo_impuesto",
        ) from exc
    if tipo not in TipoImpuestoBorradorChoices.values:
        raise BorradorImpuestoDatosInvalidosError(
            "El tipo de impuesto no es válido.",
            field="tipo_impuesto",
        )
    return tipo


def _validar_periodo(anio: Any, mes: Any) -> tuple[int, int]:
    try:
        anio_i = int(anio)
        mes_i = int(mes)
    except (TypeError, ValueError) as exc:
        raise BorradorImpuestoPeriodoInvalidoError() from exc
    if mes_i < 1 or mes_i > MES_MAXIMO_BORRADOR_IMPUESTO:
        raise BorradorImpuestoPeriodoInvalidoError(_("El mes debe estar entre 1 y 12."))
    if obtener_periodo(anio_i, mes_i) is None:
        raise BorradorImpuestoPeriodoInvalidoError(_("El período indicado no existe."))
    return anio_i, mes_i


def _reabrir_si_definitivo(declaracion: BorradorImpuestoDeclaracion) -> None:
    """Legacy: declaraciones marcadas definitivo vuelven a borrador al recalcular."""
    if declaracion.estado == EstadoBorradorImpuestoDeclaracionChoices.DEFINITIVO:
        declaracion.estado = EstadoBorradorImpuestoDeclaracionChoices.BORRADOR
        declaracion.marcado_definitivo_en = None
        declaracion.marcado_definitivo_por = None
        declaracion.save(
            update_fields=[
                "estado",
                "marcado_definitivo_en",
                "marcado_definitivo_por",
                "updated_at",
            ]
        )


class BorradorImpuestoPreviewService:
    """Casos de uso de previsualización y estado del borrador por período."""

    @staticmethod
    def _obtener_declaracion(
        *,
        tipo_impuesto: int,
        anio: int,
        mes: int,
    ) -> BorradorImpuestoDeclaracion:
        try:
            return BorradorImpuestoDeclaracion.objects.get(
                tipo_impuesto=tipo_impuesto,
                anio=anio,
                mes=mes,
            )
        except BorradorImpuestoDeclaracion.DoesNotExist as exc:
            raise BorradorImpuestoDeclaracionNoEncontradaError() from exc

    @classmethod
    def _serializar_casilla_valor(
        cls,
        casilla: BorradorImpuestoCasilla,
        valor: BorradorImpuestoDeclaracionValor | None,
        *,
        editable: bool,
    ) -> dict[str, Any]:
        efectivo = valor.valor_efectivo if valor else None
        return {
            "casilla_id": casilla.id,
            "numero_casilla": casilla.numero_casilla,
            "concepto": casilla.concepto,
            "seccion": casilla.seccion,
            "orden": casilla.orden,
            "es_parametrizable": casilla.es_parametrizable,
            "grupo_concepto": casilla.grupo_concepto or None,
            "tipo_par": casilla.tipo_par or None,
            "valor_calculado": (
                float(valor.valor_calculado)
                if valor and valor.valor_calculado is not None
                else None
            ),
            "valor_manual": (
                float(valor.valor_manual)
                if valor and valor.valor_manual is not None
                else None
            ),
            "valor_efectivo": float(efectivo) if efectivo is not None else None,
            "es_manual": bool(valor.es_manual) if valor else False,
            "editable": editable and casilla.es_parametrizable,
            "origen": (
                "manual"
                if valor and valor.es_manual
                else (
                    "calculado" if valor and valor.valor_calculado is not None else None
                )
            ),
        }

    @classmethod
    def _serializar_actividad_ica(
        cls,
        actividad: BorradorImpuestoIcaActividad,
        *,
        editable: bool,
        casillas_ica: list[BorradorImpuestoCasilla] | None = None,
    ) -> dict[str, Any]:
        valores = {
            v.casilla.numero_casilla: v
            for v in actividad.valores.select_related("casilla").all()
        }
        if casillas_ica is None:
            casillas_ica = list(
                BorradorImpuestoCasilla.objects.filter(
                    tipo_impuesto=TipoImpuestoBorradorChoices.ICA,
                    numero_casilla__in=ICA_NUMEROS_CASILLA,
                ).order_by("orden", "numero_casilla")
            )
        filas = [
            cls._serializar_casilla_valor(
                casilla,
                valores.get(casilla.numero_casilla),
                editable=editable and casilla.es_parametrizable,
            )
            for casilla in casillas_ica
        ]
        return {
            "id": actividad.id,
            "orden": actividad.orden,
            "municipio": actividad.municipio,
            "codigo_actividad": actividad.codigo_actividad or None,
            "descripcion": actividad.descripcion or None,
            "casillas": filas,
        }

    @classmethod
    def _payload_preview(
        cls,
        declaracion: BorradorImpuestoDeclaracion,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "declaracion_id": declaracion.id,
            "tipo_impuesto": declaracion.tipo_impuesto,
            "formulario_dian": FORMULARIO_DIAN_POR_TIPO.get(
                declaracion.tipo_impuesto, ""
            ),
            "anio": declaracion.anio,
            "mes": declaracion.mes,
            "estado": declaracion.estado,
            "estado_descripcion": declaracion.get_estado_display(),
            "es_editable": True,
            "calculado_en": (
                declaracion.calculado_en.isoformat()
                if declaracion.calculado_en
                else None
            ),
            "marcado_definitivo_en": (
                declaracion.marcado_definitivo_en.isoformat()
                if declaracion.marcado_definitivo_en
                else None
            ),
        }

        if declaracion.tipo_impuesto == TipoImpuestoBorradorChoices.ICA:
            casillas_ica = list(
                BorradorImpuestoCasilla.objects.filter(
                    tipo_impuesto=TipoImpuestoBorradorChoices.ICA,
                    numero_casilla__in=ICA_NUMEROS_CASILLA,
                ).order_by("orden", "numero_casilla")
            )
            actividades = declaracion.ica_actividades.order_by("orden", "id")
            filas_act = [
                cls._serializar_actividad_ica(
                    act,
                    editable=True,
                    casillas_ica=casillas_ica,
                )
                for act in actividades
            ]
            payload["actividades"] = filas_act
            payload["casillas"] = []
            payload["total"] = len(filas_act)
            return payload

        valores = {
            v.casilla_id: v
            for v in declaracion.valores.filter(
                ica_actividad__isnull=True
            ).select_related("casilla")
        }
        casillas = BorradorImpuestoCasilla.objects.filter(
            tipo_impuesto=declaracion.tipo_impuesto,
        ).order_by("orden", "numero_casilla")
        filas = [
            cls._serializar_casilla_valor(
                casilla,
                valores.get(casilla.id),
                editable=True,
            )
            for casilla in casillas
        ]
        payload["actividades"] = []
        payload["casillas"] = filas
        payload["total"] = len(filas)
        return payload

    @classmethod
    @transaction.atomic
    def calcular(
        cls,
        user: AbstractUser,
        *,
        tipo_impuesto: int,
        anio: int,
        mes: int,
    ) -> dict[str, Any]:
        """
        Crea o actualiza el borrador del período y ejecuta el motor de cálculo.

        Si existía en estado definitivo legacy, se reabre automáticamente.
        """
        validar_permiso_preview(user)
        tipo = _parse_tipo_impuesto(tipo_impuesto)
        anio_i, mes_i = _validar_periodo(anio, mes)

        declaracion, created = BorradorImpuestoDeclaracion.objects.get_or_create(
            tipo_impuesto=tipo,
            anio=anio_i,
            mes=mes_i,
            defaults={
                "estado": EstadoBorradorImpuestoDeclaracionChoices.BORRADOR,
                "created_by": user,
            },
        )
        if not created:
            _reabrir_si_definitivo(declaracion)

        calculadas = BorradorImpuestoCalculoService.calcular_declaracion(declaracion)
        payload = cls._payload_preview(declaracion)
        payload["casillas_calculadas"] = calculadas
        payload["message"] = "Previsualización calculada exitosamente"
        return payload

    @classmethod
    def obtener_preview(
        cls,
        user: AbstractUser,
        *,
        tipo_impuesto: int,
        anio: int,
        mes: int,
    ) -> dict[str, Any]:
        """Devuelve el borrador persistido del período (sin recalcular)."""
        validar_permiso_preview(user)
        tipo = _parse_tipo_impuesto(tipo_impuesto)
        anio_i, mes_i = _validar_periodo(anio, mes)
        declaracion = cls._obtener_declaracion(
            tipo_impuesto=tipo,
            anio=anio_i,
            mes=mes_i,
        )
        return cls._payload_preview(declaracion)

    @classmethod
    @transaction.atomic
    def guardar_valores_manuales(
        cls,
        user: AbstractUser,
        *,
        tipo_impuesto: int,
        anio: int,
        mes: int,
        valores: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Persiste ajustes manuales. ``valor`` vacío o ``null`` limpia el override manual.

        Tras guardar ICA, recalcula B5/C3 si aplica.
        """
        validar_permiso_preview(user)
        tipo = _parse_tipo_impuesto(tipo_impuesto)
        anio_i, mes_i = _validar_periodo(anio, mes)
        if not valores:
            raise BorradorImpuestoDatoRequeridoError(field="valores")

        declaracion = cls._obtener_declaracion(
            tipo_impuesto=tipo,
            anio=anio_i,
            mes=mes_i,
        )
        guardados = 0
        for item in valores:
            casilla_id = item.get("casilla_id")
            if not casilla_id:
                raise BorradorImpuestoDatoRequeridoError(field="casilla_id")
            try:
                casilla = BorradorImpuestoCasilla.objects.get(
                    pk=int(casilla_id),
                    tipo_impuesto=tipo,
                )
            except (BorradorImpuestoCasilla.DoesNotExist, TypeError, ValueError) as exc:
                raise BorradorImpuestoCasillaNoEncontradaError() from exc

            if not casilla.es_parametrizable:
                raise BorradorImpuestoDatosInvalidosError(
                    f"La casilla {casilla.numero_casilla} no admite edición manual.",
                    field="casilla_id",
                )

            ica_actividad_id = item.get("ica_actividad_id")
            actividad = None
            if tipo == TipoImpuestoBorradorChoices.ICA:
                if not ica_actividad_id:
                    raise BorradorImpuestoDatoRequeridoError(field="ica_actividad_id")
                try:
                    actividad = BorradorImpuestoIcaActividad.objects.get(
                        pk=int(ica_actividad_id),
                        declaracion=declaracion,
                    )
                except (
                    BorradorImpuestoIcaActividad.DoesNotExist,
                    TypeError,
                    ValueError,
                ) as exc:
                    raise BorradorImpuestoIcaActividadNoEncontradaError() from exc

            valor_obj, _ = BorradorImpuestoDeclaracionValor.objects.get_or_create(
                declaracion=declaracion,
                casilla=casilla,
                ica_actividad=actividad,
            )
            raw = item.get("valor")
            if raw in (None, ""):
                valor_obj.valor_manual = None
                valor_obj.es_manual = False
            else:
                try:
                    valor_obj.valor_manual = Decimal(str(raw)).quantize(Decimal("0.01"))
                    valor_obj.es_manual = True
                except (InvalidOperation, ValueError) as exc:
                    raise BorradorImpuestoDatosInvalidosError(
                        "El valor ingresado no es válido.",
                        field="valor",
                    ) from exc
            valor_obj.save(update_fields=["valor_manual", "es_manual", "updated_at"])
            guardados += 1

        if tipo == TipoImpuestoBorradorChoices.ICA:
            BorradorImpuestoCalculoService.recalcular_derivados_ica_declaracion(
                declaracion
            )

        payload = cls._payload_preview(declaracion)
        payload["guardados"] = guardados
        payload["message"] = "Valores guardados exitosamente"
        return payload

    @classmethod
    def listar_declaraciones(
        cls,
        user: AbstractUser,
        *,
        tipo_impuesto: int | None = None,
        anio: int | None = None,
    ) -> list[dict[str, Any]]:
        """Historial de borradores por tipo y/o año."""
        validar_permiso_preview(user)
        qs = BorradorImpuestoDeclaracion.objects.all().order_by(
            "-anio", "-mes", "tipo_impuesto"
        )
        if tipo_impuesto is not None:
            qs = qs.filter(tipo_impuesto=_parse_tipo_impuesto(tipo_impuesto))
        if anio is not None:
            try:
                qs = qs.filter(anio=int(anio))
            except (TypeError, ValueError) as exc:
                raise BorradorImpuestoDatosInvalidosError(
                    "El año no es válido.",
                    field="anio",
                ) from exc

        return [
            {
                "id": d.id,
                "tipo_impuesto": d.tipo_impuesto,
                "formulario_dian": FORMULARIO_DIAN_POR_TIPO.get(d.tipo_impuesto, ""),
                "anio": d.anio,
                "mes": d.mes,
                "estado": d.estado,
                "estado_descripcion": d.get_estado_display(),
                "calculado_en": d.calculado_en.isoformat() if d.calculado_en else None,
                "marcado_definitivo_en": (
                    d.marcado_definitivo_en.isoformat()
                    if d.marcado_definitivo_en
                    else None
                ),
            }
            for d in qs
        ]
