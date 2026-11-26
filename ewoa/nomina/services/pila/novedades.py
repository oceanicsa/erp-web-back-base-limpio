"""Novedades PILA editables mientras el mes no tenga planilla liquidada."""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from typing import TYPE_CHECKING

from django.utils.translation import gettext as _

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.nomina.errors.errores_nomina import NominaNotFoundError, NominaValidationError
from ewoa.nomina.models import (
    Empleado,
    EstadoPilaChoices,
    NominaNovedadPila,
    PilaPlanilla,
    TipoNovedadPila,
)
from ewoa.nomina.services.liquidacion_service import LiquidacionService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

TIPOS_QUE_CRUZAN = {"INC", "IRL", "VAC", "LR", "SLN", "LMA"}
TIPOS_DEL_CONTRATO = {"ING", "RET"}
DIAS_TOPE = 30


def _rechazar_si_vac(codigo: str) -> None:
    if codigo != "VAC":
        return
    raise NominaValidationError(
        _("Las vacaciones se registran en el proceso de vacaciones."),
        field="tipo",
    )


def _dias_inclusive(inicio: date, fin: date) -> int:
    return min((fin - inicio).days + 1, DIAS_TOPE)


def _rebanar(inicio: date, fin: date, cruza: bool) -> list[tuple[date, date]]:
    if not cruza:
        if (inicio.year, inicio.month) != (fin.year, fin.month):
            raise NominaValidationError(
                "Ingreso y retiro son de un solo mes",
                field="fecha_fin",
            )
        return [(inicio, fin)]
    cortes: list[tuple[date, date]] = []
    cursor = inicio
    while cursor <= fin:
        ultimo = monthrange(cursor.year, cursor.month)[1]
        cierre = min(fin, date(cursor.year, cursor.month, ultimo))
        cortes.append((cursor, cierre))
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    return cortes


class NovedadPilaService:
    @staticmethod
    def validar_permiso(user: "AbstractUser") -> None:
        LiquidacionService.validar_permiso(user)

    @classmethod
    def _bloquear_mes_liquidado(cls, anio: int, mes: int, accion: str) -> None:
        periodo = PilaPlanilla.objects.filter(anio=anio, mes=mes)
        if periodo.filter(estado=EstadoPilaChoices.BORRADOR).exists():
            return
        if not periodo.filter(estado=EstadoPilaChoices.LIQUIDADA).exists():
            return
        textos = {
            "guardar": (
                "La planilla PILA del mes está liquidada; "
                "no se puede guardar la novedad"
            ),
            "editar": (
                "La planilla PILA del mes está liquidada; "
                "no se puede editar la novedad"
            ),
            "eliminar": (
                "La planilla PILA del mes está liquidada; "
                "no se puede eliminar la novedad"
            ),
        }
        raise NominaValidationError(
            textos[accion],
            field="mes",
            solution=("Devuelva la planilla a borrador para modificar las novedades"),
        )

    @classmethod
    @atomic_tenant
    def crear(
        cls,
        user: "AbstractUser",
        *,
        tipo_id: int,
        empleado_id: int,
        fecha_inicio: date,
        fecha_fin: date,
        prorroga_de_id: int | None = None,
    ) -> list[NominaNovedadPila]:
        cls.validar_permiso(user)
        if fecha_fin < fecha_inicio:
            raise NominaValidationError(
                "La fecha fin es anterior a la fecha inicio",
                field="fecha_fin",
            )
        tipo = cls._tipo(tipo_id)
        _rechazar_si_vac(tipo.codigo)
        raiz_id = cls._raiz_prorroga(tipo.codigo, empleado_id, prorroga_de_id)
        if tipo.codigo in TIPOS_DEL_CONTRATO:
            raise NominaValidationError(
                "El ingreso y el retiro salen de las fechas del contrato",
                field="tipo",
            )
        cls._empleado(empleado_id)
        cruza = tipo.codigo in TIPOS_QUE_CRUZAN
        filas = []
        primera = None
        for inicio, fin in _rebanar(fecha_inicio, fecha_fin, cruza):
            cls._bloquear_mes_liquidado(inicio.year, inicio.month, "guardar")
            fila = NominaNovedadPila.objects.create(
                tipo=tipo,
                empleado_id=empleado_id,
                anio=inicio.year,
                mes=inicio.month,
                fecha_inicio=inicio,
                fecha_fin=fin,
                dias=_dias_inclusive(inicio, fin),
                prorroga_de_id=raiz_id,
            )
            if raiz_id is None and tipo.codigo == "INC":
                if primera is None:
                    primera = fila
                else:
                    fila.prorroga_de = primera
                    fila.save(update_fields=["prorroga_de", "updated_at"])
            filas.append(fila)
        return filas

    @staticmethod
    def _raiz_prorroga(
        codigo: str, empleado_id: int, prorroga_de_id: int | None
    ) -> int | None:
        if prorroga_de_id is None:
            return None
        if codigo != "INC":
            raise NominaValidationError(
                _("La prórroga solo aplica a una incapacidad común"),
                field="prorroga_de",
            )
        previa = NovedadPilaService._obtener(prorroga_de_id)
        if previa.tipo.codigo != "INC":
            raise NominaValidationError(
                _("La prórroga solo aplica a una incapacidad común"),
                field="prorroga_de",
            )
        if previa.empleado_id != empleado_id:
            raise NominaValidationError(
                _("La prórroga debe ser del mismo empleado"),
                field="prorroga_de",
            )
        return previa.prorroga_de_id or previa.pk

    @classmethod
    @atomic_tenant
    def actualizar(
        cls,
        user: "AbstractUser",
        novedad_id: int,
        *,
        fecha_inicio: date,
        fecha_fin: date,
    ) -> NominaNovedadPila:
        cls.validar_permiso(user)
        novedad = cls._obtener(novedad_id)
        _rechazar_si_vac(novedad.tipo.codigo)
        cls._bloquear_mes_liquidado(novedad.anio, novedad.mes, "editar")
        if fecha_fin < fecha_inicio:
            raise NominaValidationError(
                "La fecha fin es anterior a la fecha inicio",
                field="fecha_fin",
            )
        if (fecha_inicio.year, fecha_inicio.month) != (novedad.anio, novedad.mes):
            raise NominaValidationError(
                "La novedad debe permanecer en su mes. "
                "Créela de nuevo si cambia de período",
                field="fecha_inicio",
            )
        if (fecha_fin.year, fecha_fin.month) != (novedad.anio, novedad.mes):
            raise NominaValidationError(
                "La novedad debe permanecer en su mes",
                field="fecha_fin",
            )
        novedad.fecha_inicio = fecha_inicio
        novedad.fecha_fin = fecha_fin
        novedad.dias = _dias_inclusive(fecha_inicio, fecha_fin)
        novedad.save(update_fields=["fecha_inicio", "fecha_fin", "dias", "updated_at"])
        return novedad

    @classmethod
    @atomic_tenant
    def eliminar(cls, user: "AbstractUser", novedad_id: int) -> None:
        cls.validar_permiso(user)
        novedad = cls._obtener(novedad_id)
        _rechazar_si_vac(novedad.tipo.codigo)
        cls._bloquear_mes_liquidado(novedad.anio, novedad.mes, "eliminar")
        novedad.delete()

    @staticmethod
    def _tipo(tipo_id: int) -> TipoNovedadPila:
        try:
            return TipoNovedadPila.objects.get(pk=tipo_id, activo=True)
        except TipoNovedadPila.DoesNotExist:
            raise NominaNotFoundError(
                message="Tipo de novedad PILA no encontrado", field="tipo"
            )

    @staticmethod
    def _empleado(empleado_id: int) -> Empleado:
        try:
            return Empleado.objects.get(pk=empleado_id)
        except Empleado.DoesNotExist:
            raise NominaNotFoundError(
                message="Empleado no encontrado", field="empleado"
            )

    @staticmethod
    def _obtener(novedad_id: int) -> NominaNovedadPila:
        try:
            return NominaNovedadPila.objects.select_related("tipo").get(pk=novedad_id)
        except NominaNovedadPila.DoesNotExist:
            raise NominaNotFoundError(message="Novedad PILA no encontrada")
