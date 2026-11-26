"""Cierra el contrato: nómina pendiente, saldo de provisiones y retiro."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from django.utils.translation import gettext as _

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.nomina.errors.errores_nomina import NominaNotFoundError, NominaValidationError
from ewoa.nomina.models import (
    ContratoEmpleado,
    Empleado,
    EstadoContratoChoices,
    EstadoNominaChoices,
    LiquidacionContrato,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEncabezado,
    NominaNovedad,
    ProvisionMovimiento,
    RetiroMotivo,
    TipoContrato,
    TipoProvisionMovimiento,
    VacacionMovimiento,
)
from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.motor.salario import salario_vigente
from ewoa.nomina.services.motor.selector import ValorLeySelector
from ewoa.nomina.services.periodo import resolver_periodo
from ewoa.nomina.services.provision_service import CODIGOS, ProvisionService
from ewoa.nomina.services.vacacion_service import VacacionService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

_SEIS = Decimal("0.000001")
_DIAS_MES = Decimal("30")
_DIAS_ANIO = Decimal("365")
_SMMLV_INDEMNIZACION = Decimal("10")
_DURACIONES_SIN_FORMULA = frozenset(
    {
        TipoContrato.TipoDuracion.ND,
        TipoContrato.TipoDuracion.OCASIONAL,
        TipoContrato.TipoDuracion.APRENDIZAJE,
        TipoContrato.TipoDuracion.PRACTICA,
    }
)


def _seis(valor: Decimal) -> Decimal:
    return Decimal(valor).quantize(_SEIS, rounding=ROUND_HALF_UP)


def _dias_hasta_vencimiento(contrato: ContratoEmpleado, fecha_retiro: date) -> Decimal:
    vencimiento = contrato.fecha_vencimiento
    if vencimiento is None or vencimiento <= fecha_retiro:
        raise NominaValidationError(
            "El contrato no tiene fecha de vencimiento posterior al retiro.",
            field="fecha_vencimiento",
        )
    return Decimal((vencimiento - fecha_retiro).days)


def _dias_indefinido(anios: Decimal, salario: Decimal, smlv: Decimal) -> Decimal:
    if salario < smlv * _SMMLV_INDEMNIZACION:
        if anios < 1:
            return Decimal("30") * anios
        return Decimal("30") + Decimal("20") * (anios - 1)
    if anios < 1:
        return Decimal("20")
    return Decimal("20") + Decimal("15") * (anios - 1)


def _dias_articulo_64(
    contrato: ContratoEmpleado,
    fecha_retiro: date,
    salario: Decimal,
    smlv: Decimal,
) -> Decimal:
    duracion = contrato.tipo_contrato.tipo_duracion
    if duracion == TipoContrato.TipoDuracion.INDEFINIDO:
        dias_servicio = Decimal((fecha_retiro - contrato.fecha_ingreso).days)
        return _dias_indefinido(dias_servicio / _DIAS_ANIO, salario, smlv)
    if duracion == TipoContrato.TipoDuracion.FIJO:
        if contrato.fecha_vencimiento == fecha_retiro:
            return Decimal("0")
        return _dias_hasta_vencimiento(contrato, fecha_retiro)
    if duracion == TipoContrato.TipoDuracion.OBRA:
        vencimiento = contrato.fecha_vencimiento
        if vencimiento is None or vencimiento <= fecha_retiro:
            return Decimal("0")
        return max(_dias_hasta_vencimiento(contrato, fecha_retiro), Decimal("15"))
    if duracion in _DURACIONES_SIN_FORMULA:
        raise NominaValidationError(
            "El artículo 64 no tiene fórmula para este tipo de contrato.",
            field="tipo_contrato",
        )
    raise NominaValidationError(
        "El artículo 64 no tiene fórmula para este tipo de contrato.",
        field="tipo_contrato",
    )


def _inicio_promedio(fecha_retiro: date) -> date:
    try:
        return fecha_retiro.replace(year=fecha_retiro.year - 1)
    except ValueError:
        return fecha_retiro.replace(year=fecha_retiro.year - 1, day=28)


def _promedio_devengos(empleado_id: int, fecha_retiro: date) -> Decimal | None:
    """Promedio mensual de devengos liquidados. Sin historia, el salario vigente."""
    filas = NominaConceptoCalculado.objects.filter(
        detalle__empleado_id=empleado_id,
        detalle__estado=EstadoNominaChoices.LIQUIDADA,
        detalle__encabezado__fecha_fin__gte=_inicio_promedio(fecha_retiro),
        detalle__encabezado__fecha_fin__lte=fecha_retiro,
        concepto__tipo=NominaConcepto.Tipo.DEVENGO,
        concepto__clase=NominaConcepto.Clase.EMPLEADO,
        concepto__salarial=True,
    ).select_related("detalle__encabezado")
    total = Decimal("0")
    meses: set[tuple[int, int]] = set()
    for fila in filas:
        total += fila.valor or Decimal("0")
        fin = fila.detalle.encabezado.fecha_fin
        meses.add((fin.year, fin.month))
    if not meses:
        return None
    return total / Decimal(len(meses))


def _valor_indemnizacion(
    contrato: ContratoEmpleado,
    fecha_retiro: date,
    liquidar: bool,
) -> Decimal:
    if not liquidar:
        return Decimal("0")
    salario = salario_vigente(contrato, fecha_retiro)
    promedio = _promedio_devengos(contrato.empleado_id, fecha_retiro)
    if promedio is None:
        promedio = salario
    smlv = ValorLeySelector.vigente("SMLV", fecha_retiro)
    dias = _dias_articulo_64(contrato, fecha_retiro, salario, smlv)
    bruto = promedio / _DIAS_MES * dias
    return bruto.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


class LiquidacionContratoService:
    @classmethod
    @atomic_tenant
    def ejecutar(  # pylint: disable=too-many-locals,too-many-arguments
        cls,
        user: "AbstractUser",
        *,
        empleado_id: int,
        fecha_retiro: date,
        retiro_motivo_id: int,
        liquidar_indemnizacion: bool = False,
    ) -> dict:
        LiquidacionService.validar_permiso(user)
        empleado = cls._empleado(empleado_id)
        contrato = cls._contrato_activo(empleado_id)
        motivo = cls._motivo(retiro_motivo_id)
        cls._validar_cierre(contrato, fecha_retiro, motivo)
        indemnizacion = _seis(
            _valor_indemnizacion(contrato, fecha_retiro, liquidar_indemnizacion)
        )
        contrato.fecha_retiro = fecha_retiro
        contrato.save(update_fields=["fecha_retiro", "updated_at"])
        liquidacion = LiquidacionContrato.objects.create(
            empleado=empleado,
            contrato=contrato,
            fecha_retiro=fecha_retiro,
            retiro_motivo=motivo,
            neto_pendiente=Decimal("0"),
            provision_pagada=Decimal("0"),
            liquidar_indemnizacion=liquidar_indemnizacion,
            valor_indemnizacion=indemnizacion,
            detalles_generados=[],
        )
        VacacionService.cerrar(contrato, fecha_retiro, liquidacion)
        neto_crudo, creados, reliquidados = cls._liquidar_pendientes(
            user, contrato, fecha_retiro
        )
        neto = _seis(neto_crudo)
        liquidacion.neto_pendiente = neto
        liquidacion.detalles_generados = creados
        liquidacion.detalles_reliquidados = reliquidados
        liquidacion.save(
            update_fields=[
                "neto_pendiente",
                "detalles_generados",
                "detalles_reliquidados",
                "updated_at",
            ]
        )
        pagado = _seis(cls._pagar_provisiones(empleado, fecha_retiro, liquidacion))
        liquidacion.provision_pagada = pagado
        liquidacion.save(update_fields=["provision_pagada", "updated_at"])
        ContratoEmpleadoService.retirar(
            user,
            contrato.pk,
            {
                "fecha_retiro": fecha_retiro,
                "retiro_motivo": motivo,
                "observaciones": contrato.observaciones or "",
            },
            validar_permiso=False,
        )
        contrato.refresh_from_db()
        return cls._respuesta(liquidacion, contrato.estado_contrato)

    @classmethod
    @atomic_tenant
    def deshacer(cls, user: "AbstractUser", liquidacion_id: int) -> dict:
        LiquidacionService.validar_permiso(user)
        try:
            liquidacion = (
                LiquidacionContrato.objects.select_for_update()
                .select_related("contrato")
                .get(pk=liquidacion_id)
            )
        except LiquidacionContrato.DoesNotExist as exc:
            raise NominaNotFoundError(
                message=_("Liquidación no encontrada"),
                field="liquidacion",
            ) from exc
        ids = [int(pk) for pk in (liquidacion.detalles_generados or [])]
        cls._negar_deshacer(liquidacion, ids)
        cls._borrar_cierre_vacaciones(liquidacion)
        ProvisionMovimiento.objects.filter(liquidacion_contrato=liquidacion).delete()
        encabezados = set(
            NominaDetalle.objects.filter(pk__in=ids).values_list(
                "encabezado_id", flat=True
            )
        )
        NominaDetalle.objects.filter(pk__in=ids).delete()
        for encabezado_id in encabezados:
            if NominaDetalle.objects.filter(encabezado_id=encabezado_id).exists():
                continue
            NominaEncabezado.objects.filter(pk=encabezado_id).delete()
        contrato = liquidacion.contrato
        contrato.estado_contrato = EstadoContratoChoices.ACTIVO
        contrato.fecha_retiro = None
        contrato.retiro_motivo = None
        contrato.save(
            update_fields=[
                "estado_contrato",
                "fecha_retiro",
                "retiro_motivo",
                "updated_at",
            ]
        )
        cls._revertir_detalles_previos(user, liquidacion)
        liquidacion.delete()
        return {
            "contrato": contrato.pk,
            "estado_contrato": contrato.estado_contrato,
        }

    @staticmethod
    def _borrar_cierre_vacaciones(liquidacion) -> None:
        movimientos = VacacionMovimiento.objects.filter(
            liquidacion_contrato=liquidacion
        )
        novedad_ids = list(
            movimientos.exclude(novedad_id=None).values_list("novedad_id", flat=True)
        )
        movimientos.delete()
        if novedad_ids:
            NominaNovedad.objects.filter(pk__in=novedad_ids).delete()

    @staticmethod
    def _revertir_detalles_previos(user, liquidacion) -> None:
        ids = [int(pk) for pk in (liquidacion.detalles_reliquidados or [])]
        if not ids:
            return
        enviada = (
            NominaDetalle.objects.filter(pk__in=ids)
            .filter(estado=EstadoNominaChoices.ENVIADA_DIAN)
            .exists()
            or NominaDetalle.objects.filter(pk__in=ids)
            .filter(encabezado__estado=EstadoNominaChoices.ENVIADA_DIAN)
            .exists()
        )
        if enviada:
            raise NominaValidationError(
                _(
                    "No se puede deshacer: la nómina previa al cierre "
                    "ya fue enviada a la DIAN."
                ),
                field="estado",
                solution=_("La nómina enviada a la DIAN no se puede reliquidar."),
            )
        previos = NominaDetalle.objects.filter(pk__in=ids).select_related("encabezado")
        for detalle in previos:
            LiquidacionService.reliquidar_detalle(
                user, detalle.encabezado_id, detalle.pk
            )

    @staticmethod
    def _negar_deshacer(liquidacion, ids: list[int]) -> None:
        enviada = (
            NominaDetalle.objects.filter(pk__in=ids)
            .filter(estado=EstadoNominaChoices.ENVIADA_DIAN)
            .exists()
            or NominaDetalle.objects.filter(pk__in=ids)
            .filter(encabezado__estado=EstadoNominaChoices.ENVIADA_DIAN)
            .exists()
        )
        if enviada:
            raise NominaValidationError(
                _(
                    "No se puede deshacer: la nómina del cierre "
                    "ya fue enviada a la DIAN."
                ),
                field="estado",
                solution=_("La nómina enviada a la DIAN no se puede borrar."),
            )
        posterior = (
            NominaDetalle.objects.filter(
                empleado_id=liquidacion.empleado_id,
                estado=EstadoNominaChoices.LIQUIDADA,
                encabezado__fecha_inicio__gt=liquidacion.fecha_retiro,
            )
            .exclude(pk__in=ids)
            .exists()
        )
        if posterior:
            raise NominaValidationError(
                _("No se puede deshacer: hay una nómina posterior al cierre."),
                field="fecha_retiro",
                solution=_("Revierta primero la nómina posterior."),
            )

    @classmethod
    def listar(cls, empleado_id: int | None):
        consulta = LiquidacionContrato.objects.select_related(
            "empleado", "retiro_motivo", "contrato"
        )
        if empleado_id is not None:
            consulta = consulta.filter(empleado_id=empleado_id)
        return consulta

    @classmethod
    @atomic_tenant
    def actualizar_motivo(
        cls,
        user: "AbstractUser",
        liquidacion_id: int,
        retiro_motivo_id: int,
    ) -> LiquidacionContrato:
        LiquidacionService.validar_permiso(user)
        try:
            liquidacion = (
                LiquidacionContrato.objects.select_for_update()
                .select_related("contrato")
                .get(pk=liquidacion_id)
            )
        except LiquidacionContrato.DoesNotExist as exc:
            raise NominaNotFoundError(
                message=_("Liquidación de contrato no encontrada"),
                field="id",
            ) from exc
        motivo = cls._motivo(retiro_motivo_id)
        if not motivo.activo:
            raise NominaValidationError(
                _("El motivo de retiro no está activo"),
                field="retiro_motivo",
            )
        liquidacion.retiro_motivo = motivo
        liquidacion.save(update_fields=["retiro_motivo", "updated_at"])
        contrato = liquidacion.contrato
        contrato.retiro_motivo = motivo
        contrato.save(update_fields=["retiro_motivo", "updated_at"])
        return liquidacion

    @staticmethod
    def _respuesta(liquidacion: LiquidacionContrato, estado: str) -> dict:
        neto = liquidacion.neto_pendiente
        pagado = liquidacion.provision_pagada
        indemnizacion = liquidacion.valor_indemnizacion
        return {
            "id": liquidacion.pk,
            "empleado": liquidacion.empleado_id,
            "contrato": liquidacion.contrato_id,
            "fecha_retiro": liquidacion.fecha_retiro.isoformat(),
            "retiro_motivo": liquidacion.retiro_motivo_id,
            "estado_contrato": estado,
            "neto_pendiente": format(neto, "f"),
            "provision_pagada": format(pagado, "f"),
            "liquidar_indemnizacion": liquidacion.liquidar_indemnizacion,
            "valor_indemnizacion": format(indemnizacion, "f"),
            "total": format(_seis(neto + pagado + indemnizacion), "f"),
        }

    @staticmethod
    def _empleado(empleado_id: int) -> Empleado:
        try:
            return Empleado.objects.get(pk=empleado_id)
        except Empleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Empleado no encontrado", field="empleado"
            ) from exc

    @staticmethod
    def _contrato_activo(empleado_id: int) -> ContratoEmpleado:
        try:
            return (
                ContratoEmpleado.objects.select_for_update()
                .select_related("tipo_nomina", "empleado", "tipo_contrato")
                .get(
                    empleado_id=empleado_id,
                    estado_contrato=EstadoContratoChoices.ACTIVO,
                )
            )
        except ContratoEmpleado.DoesNotExist as exc:
            raise NominaValidationError(
                "El empleado no tiene un contrato activo",
                field="empleado",
            ) from exc
        except ContratoEmpleado.MultipleObjectsReturned as exc:
            raise NominaValidationError(
                "El empleado tiene más de un contrato activo",
                field="empleado",
            ) from exc

    @staticmethod
    def _motivo(retiro_motivo_id: int) -> RetiroMotivo:
        try:
            return RetiroMotivo.objects.get(pk=retiro_motivo_id)
        except RetiroMotivo.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Motivo de retiro no encontrado",
                field="retiro_motivo",
            ) from exc

    @staticmethod
    def _validar_cierre(contrato, fecha_retiro: date, motivo: RetiroMotivo) -> None:
        if fecha_retiro < contrato.fecha_ingreso:
            raise NominaValidationError(
                "La fecha de retiro no puede ser anterior a la fecha de ingreso",
                field="fecha_retiro",
            )
        if not motivo.activo:
            raise NominaValidationError(
                "El motivo de retiro no está activo",
                field="retiro_motivo",
            )

    @staticmethod
    def _periodos(contrato, fecha_retiro: date) -> list[tuple[date, date]]:
        periodos_mes = contrato.tipo_nomina.numero_periodos_mes
        anio = contrato.fecha_ingreso.year
        mes = contrato.fecha_ingreso.month
        limite = (fecha_retiro.year, fecha_retiro.month)
        quincenas = (None,) if periodos_mes == 1 else (1, 2)
        periodos: list[tuple[date, date]] = []
        while (anio, mes) <= limite:
            for quincena in quincenas:
                inicio, fin = resolver_periodo(periodos_mes, anio, mes, quincena)
                if fin < contrato.fecha_ingreso or inicio > fecha_retiro:
                    continue
                periodos.append((inicio, fin))
            if mes == 12:
                anio, mes = anio + 1, 1
            else:
                mes += 1
        return periodos

    @classmethod
    def _liquidar_pendientes(cls, user, contrato, fecha_retiro: date):
        neto = Decimal("0")
        creados: list[int] = []
        reliquidados: list[int] = []
        for inicio, fin in cls._periodos(contrato, fecha_retiro):
            ya = (
                NominaDetalle.objects.filter(
                    empleado_id=contrato.empleado_id,
                    encabezado__tipo_nomina_id=contrato.tipo_nomina_id,
                    encabezado__fecha_inicio=inicio,
                    encabezado__fecha_fin=fin,
                    estado=EstadoNominaChoices.LIQUIDADA,
                )
                .select_related("encabezado")
                .first()
            )
            if ya is not None:
                if ya.encabezado.estado == EstadoNominaChoices.ENVIADA_DIAN:
                    raise NominaValidationError(
                        "No se puede reliquidar una nómina enviada a la DIAN",
                        field="estado",
                    )
                anterior = ya.neto or Decimal("0")
                detalle = LiquidacionService.reliquidar_detalle(
                    user, ya.encabezado_id, ya.pk
                )
                reliquidados.append(detalle.pk)
                neto += (detalle.neto or Decimal("0")) - anterior
                continue
            LiquidacionService.abrir_periodo_si_falta(
                tipo_nomina_id=contrato.tipo_nomina_id,
                fecha_inicio=inicio,
                fecha_fin=fin,
            )
            detalle = LiquidacionService.liquidar_empleado(
                user,
                empleado_id=contrato.empleado_id,
                fecha_inicio=inicio,
                fecha_fin=fin,
                tipo_nomina_id=contrato.tipo_nomina_id,
            )
            creados.append(detalle.pk)
            neto += detalle.neto or Decimal("0")
        return neto, creados, reliquidados

    @staticmethod
    def _pagar_provisiones(empleado, fecha_retiro: date, liquidacion) -> Decimal:
        filas = ProvisionService.consultar(empleado.pk)
        saldos = filas[0]["saldos"] if filas else {}
        total = Decimal("0")
        for codigo in CODIGOS:
            if codigo == "VACACIONES_PROV":
                continue
            info = saldos.get(codigo) or {}
            saldo = Decimal(str(info.get("saldo") or 0))
            if saldo <= 0:
                continue
            ProvisionMovimiento.objects.create(
                empleado=empleado,
                codigo=codigo,
                tipo=TipoProvisionMovimiento.PAGO,
                anio=fecha_retiro.year,
                mes=fecha_retiro.month,
                valor=saldo,
                liquidacion_contrato=liquidacion,
            )
            total += saldo
        return total
