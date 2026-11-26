"""Arma la planilla PILA sumando snapshots de nómina ya liquidados."""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from django.db import IntegrityError
from django.utils.translation import gettext_lazy as _

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.nomina.errors.errores_nomina import (
    NominaNotFoundError,
    NominaPermissionError,
    NominaValidationError,
    PilaBaseFaltanteError,
)
from ewoa.nomina.models import (
    ContratoEmpleado,
    EstadoNominaChoices,
    EstadoPilaChoices,
    NominaDetalle,
    NominaEncabezado,
    NominaNovedadPila,
    PilaDetalle,
    PilaPlanilla,
)
from ewoa.nomina.services.contrato_periodo import contratos_del_periodo
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.motor.constantes import (
    CODIGO_ESTUDIANTE_RIESGO,
    CODIGO_TIEMPO_PARCIAL,
)
from ewoa.nomina.services.motor.etapas import _claves_dias
from ewoa.nomina.services.motor.ibc_sln import ibc_para_sln
from ewoa.nomina.services.motor.salario import salario_vigente
from ewoa.nomina.services.motor.selector import ValorLeySelector

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

CERO = Decimal("0")
DIAS_TOPE = 30
NOVEDADES_LINEA = {
    "INC": "novedad_ige",
    "IRL": "novedad_irl",
    "SLN": "novedad_sln",
    "VAC": "novedad_vac",
    "LMA": "novedad_lma",
    "LR": "",
}
MARCA_VAC_LR = {"VAC": "X", "LR": "L"}
BASES_COMO_VACACIONES = frozenset({"VAC", "LR"})
AVISO_RELIQUIDACION = _(
    "Reliquidaste la nómina. Hay que volver a armar y liquidar la PILA."
)


def periodo_del_mes(anio: int, mes: int) -> tuple[date, date]:
    ultimo = monthrange(anio, mes)[1]
    return date(anio, mes, 1), date(anio, mes, ultimo)


def _mes_anterior(fecha: date) -> tuple[int, int]:
    if fecha.month == 1:
        return fecha.year - 1, 12
    return fecha.year, fecha.month - 1


def _nombre_empleado(novedad: NominaNovedadPila) -> str:
    empleado = novedad.empleado
    nombre = (empleado.nombre_completo or "").strip()
    identificacion = str(empleado.identificacion or "").strip()
    if nombre and identificacion:
        return f"{nombre} ({identificacion})"
    return nombre or identificacion or str(novedad.empleado_id)


def _dias_enteros(valor: Decimal) -> int:
    entero = int(Decimal(valor).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if entero < 0:
        return 0
    return min(entero, DIAS_TOPE)


def _claves_novedad(
    novedad: NominaNovedadPila,
    inicio: date,
    fin: date,
    contrato: ContratoEmpleado | None = None,
    ventanas: list[tuple[date, date]] | None = None,
) -> set[int]:
    """Días comerciales del desprendible, recortados al contrato y a lo pagado."""
    desde = max(novedad.fecha_inicio, inicio)
    hasta = min(novedad.fecha_fin, fin)
    if contrato is not None:
        if contrato.fecha_ingreso:
            desde = max(desde, contrato.fecha_ingreso)
        if contrato.fecha_retiro:
            hasta = min(hasta, contrato.fecha_retiro)
    if hasta < desde:
        return set()
    claves = _claves_dias(fin, desde, hasta)
    if not ventanas:
        return claves
    pagados: set[int] = set()
    for ventana_inicio, ventana_fin in ventanas:
        desde_v = max(ventana_inicio, inicio)
        hasta_v = min(ventana_fin, fin)
        if hasta_v < desde_v:
            continue
        pagados |= _claves_dias(fin, desde_v, hasta_v)
    return claves & pagados


def _dias_y_extras(  # pylint: disable=too-many-arguments
    novedades: list[NominaNovedadPila],
    dias: int,
    inicio: date,
    fin: date,
    contrato: ContratoEmpleado | None = None,
    ventanas: list[tuple[date, date]] | None = None,
) -> tuple[int, list[tuple[NominaNovedadPila, int]]]:
    ocupados: set[int] = set()
    extras: list[tuple[NominaNovedadPila, int]] = []
    ordenadas = sorted(novedades, key=lambda fila: (fila.fecha_inicio, fila.id))
    for novedad in ordenadas:
        if novedad.tipo.codigo not in NOVEDADES_LINEA:
            continue
        nuevas = _claves_novedad(novedad, inicio, fin, contrato, ventanas) - ocupados
        ocupados |= nuevas
        if not nuevas:
            continue
        extras.append((novedad, len(nuevas)))
    return max(0, dias - len(ocupados)), extras


def _escala_por_vacaciones(
    extras: list[tuple[NominaNovedadPila, int]],
    totales: dict[str, Decimal],
) -> tuple[Decimal, Decimal]:
    """Baja el IBC de la base por los días de vacaciones o licencia remunerada."""
    dias_vac = sum(
        item[1] for item in extras if item[0].tipo.codigo in BASES_COMO_VACACIONES
    )
    snapshot = _dias_enteros(totales["dias"])
    factor = Decimal("1")
    if snapshot > 0 and dias_vac > 0:
        factor = Decimal(max(0, snapshot - dias_vac)) / Decimal(snapshot)
    tasa_fsp = CERO
    if totales["ibc"] > 0 and totales["fsp"] > 0:
        tasa_fsp = totales["fsp"] / totales["ibc"]
    return factor, tasa_fsp


def _hay_variacion_salario(
    novedades: list[NominaNovedadPila],
    inicio: date,
    fin: date,
    contrato: ContratoEmpleado | None,
    ventanas: list[tuple[date, date]] | None,
) -> bool:
    """VST es una marca de la línea base, no una línea de días."""
    for novedad in novedades:
        if novedad.tipo.codigo != "VST":
            continue
        if _claves_novedad(novedad, inicio, fin, contrato, ventanas):
            return True
    return False


def _ibc_sin_sln(detalle: NominaDetalle) -> Decimal:
    """El IBC de la SLN viaja en su línea extra, no en la línea base."""
    bases = detalle.bases_liquidacion or {}
    sln = Decimal(str(bases.get("ibc_sln") or 0))
    ibc = detalle.ibc_empleado or CERO
    if sln <= 0:
        return ibc
    return max(CERO, ibc - sln)


def _fsp_de(detalle: NominaDetalle) -> Decimal:
    bases = detalle.bases_liquidacion or {}
    aportes = bases.get("aportes") or {}
    return Decimal(str(aportes.get("fsp") or 0))


class PilaGenerador:
    @staticmethod
    def validar_permiso(user: "AbstractUser") -> None:
        LiquidacionService.validar_permiso(user)

    @classmethod
    def nominas_del_mes(cls, anio: int, mes: int) -> list[NominaEncabezado]:
        inicio, fin = periodo_del_mes(anio, mes)
        return list(
            NominaEncabezado.objects.filter(
                fecha_inicio__gte=inicio,
                fecha_inicio__lte=fin,
            ).order_by("fecha_inicio", "id")
        )

    @classmethod
    def exigir_bases(cls, nominas: list[NominaEncabezado]) -> None:
        if not nominas:
            raise PilaBaseFaltanteError(
                "No hay nóminas liquidadas en el mes. No se infieren bases."
            )
        cerradas = {
            EstadoNominaChoices.LIQUIDADA,
            EstadoNominaChoices.ENVIADA_DIAN,
        }
        for nomina in nominas:
            if nomina.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL:
                continue
            if nomina.estado not in cerradas:
                raise PilaBaseFaltanteError(
                    f"La nómina {nomina.nombre or nomina.pk} no está liquidada."
                )
            incompletos = NominaDetalle.objects.filter(
                encabezado=nomina,
                ibc_empleado__isnull=True,
            ).exists()
            if incompletos:
                raise PilaBaseFaltanteError(
                    "Hay empleados liquidados sin IBC. No se infieren bases."
                )
        hay_snapshot = NominaDetalle.objects.filter(
            encabezado__in=nominas,
            estado=EstadoNominaChoices.LIQUIDADA,
            ibc_empleado__isnull=False,
        ).exists()
        if not hay_snapshot:
            raise PilaBaseFaltanteError(
                "No hay nóminas liquidadas en el mes. No se infieren bases."
            )

    @classmethod
    def sumar_por_empleado(
        cls, nominas: list[NominaEncabezado]
    ) -> dict[int, dict[str, Decimal]]:
        totales: dict[int, dict[str, Decimal]] = {}
        detalles = NominaDetalle.objects.filter(
            encabezado__in=nominas,
            estado=EstadoNominaChoices.LIQUIDADA,
            ibc_empleado__isnull=False,
        )
        for detalle in detalles:
            fila = totales.setdefault(
                detalle.empleado_id,
                {"devengado": CERO, "ibc": CERO, "dias": CERO, "fsp": CERO},
            )
            fila["devengado"] += detalle.devengado_salarial or CERO
            fila["ibc"] += _ibc_sin_sln(detalle)
            fila["dias"] += detalle.dias_netos or CERO
            fila["fsp"] += _fsp_de(detalle)
        return totales

    @classmethod
    @atomic_tenant
    def generar(
        cls,
        user: "AbstractUser",
        *,
        anio: int,
        mes: int,
        operador: str = "",
    ) -> PilaPlanilla:
        cls.validar_permiso(user)
        if mes < 1 or mes > 12:
            raise NominaValidationError("El mes no es válido", field="mes")
        nominas = cls.nominas_del_mes(anio, mes)
        cls.exigir_bases(nominas)
        try:
            planilla = cls._planilla_borrador(anio, mes, operador, "E")
            planilla.nominas.set(nominas)
            planilla.detalles.all().delete()
            planilla = cls._escribir_detalles(planilla, nominas)
        except IntegrityError as exc:
            if "pila_planilla_periodo_version_uniq" not in str(exc):
                raise
            raise NominaValidationError(
                "Otra planilla de ese mes se está armando. Intente de nuevo.",
                field="mes",
            ) from exc
        return planilla

    @classmethod
    def _planilla_borrador(
        cls, anio: int, mes: int, operador: str, tipo: str = "E"
    ) -> PilaPlanilla:
        bloqueadas = list(
            PilaPlanilla.objects.select_for_update().filter(anio=anio, mes=mes)
        )
        del_tipo = [fila for fila in bloqueadas if fila.tipo_planilla == tipo]
        version = max((fila.version_pila for fila in del_tipo), default=0) + 1
        borradores = [
            fila for fila in del_tipo if fila.estado == EstadoPilaChoices.BORRADOR
        ]
        borrador = max(borradores, key=lambda fila: fila.version_pila, default=None)
        if borrador is not None:
            borrador.version_pila = version
            borrador.operador = operador or borrador.operador
            borrador.advertencia = ""
            borrador.save(
                update_fields=[
                    "version_pila",
                    "operador",
                    "advertencia",
                    "updated_at",
                ]
            )
            return borrador
        return PilaPlanilla.objects.create(
            anio=anio,
            mes=mes,
            estado=EstadoPilaChoices.BORRADOR,
            operador=operador,
            version_pila=version,
            tipo_planilla=tipo,
        )

    @classmethod
    def _escribir_detalles(  # pylint: disable=too-many-locals
        cls, planilla: PilaPlanilla, nominas: list[NominaEncabezado]
    ) -> PilaPlanilla:
        inicio, fin = periodo_del_mes(planilla.anio, planilla.mes)
        totales = cls.sumar_por_empleado(nominas)
        novedades = NominaNovedadPila.objects.filter(
            anio=planilla.anio,
            mes=planilla.mes,
            empleado_id__in=totales.keys(),
        ).select_related("tipo", "empleado")
        por_empleado: dict[int, list[NominaNovedadPila]] = {}
        for novedad in novedades:
            por_empleado.setdefault(novedad.empleado_id, []).append(novedad)
        secuencia_e = 1
        secuencia_k = 1
        planilla_k = None
        ventanas = [(nomina.fecha_inicio, nomina.fecha_fin) for nomina in nominas]
        contratos = contratos_del_periodo(
            totales.keys(),
            inicio,
            fin,
            "tipo_cotizante",
            "sub_tipo_cotizante",
            "entidad_eps",
            "entidad_afp",
            "entidad_ccf",
            "riesgo_arl",
            "ciudad_laboral",
            "empleado__tipo_identificacion",
        )
        for empleado_id in sorted(totales):
            contrato = contratos.get(empleado_id)
            estudiante = (
                contrato is not None
                and (contrato.tipo_cotizante.codigo or "")
                == CODIGO_ESTUDIANTE_RIESGO
            )
            destino = planilla
            secuencia = secuencia_e
            if estudiante:
                if planilla_k is None:
                    planilla_k = cls._planilla_borrador(
                        planilla.anio, planilla.mes, planilla.operador, "K"
                    )
                    planilla_k.nominas.set(nominas)
                    planilla_k.detalles.all().delete()
                destino = planilla_k
                secuencia = secuencia_k
            secuencia = cls._escribir_empleado(
                destino,
                empleado_id,
                totales[empleado_id],
                por_empleado.get(empleado_id, []),
                inicio,
                fin,
                secuencia,
                ventanas,
                contrato,
            )
            if estudiante:
                secuencia_k = secuencia
            else:
                secuencia_e = secuencia
        if planilla.detalles.exists() or planilla_k is None:
            return planilla
        return planilla_k

    @classmethod
    def _escribir_empleado(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        planilla: PilaPlanilla,
        empleado_id: int,
        totales_emp: dict[str, Decimal],
        novedades: list[NominaNovedadPila],
        inicio: date,
        fin: date,
        secuencia: int,
        ventanas: list[tuple[date, date]] | None = None,
        contrato: ContratoEmpleado | None = None,
    ) -> int:
        dias, extras = _dias_y_extras(
            novedades,
            _dias_enteros(totales_emp["dias"]),
            inicio,
            fin,
            contrato,
            ventanas,
        )
        dias_extra = sum(item[1] for item in extras)
        if dias + dias_extra > DIAS_TOPE:
            raise NominaValidationError(
                f"Los días PILA de {_nombre_empleado(extras[0][0])} superan 30.",
                field="dias",
            )
        ingreso = bool(contrato and inicio <= contrato.fecha_ingreso <= fin)
        retiro = bool(
            contrato
            and contrato.fecha_retiro
            and inicio <= contrato.fecha_retiro <= fin
        )
        variacion = _hay_variacion_salario(novedades, inicio, fin, contrato, ventanas)
        factor, tasa_fsp = _escala_por_vacaciones(extras, totales_emp)
        codigo = contrato.tipo_cotizante.codigo if contrato is not None else ""
        parcial = codigo == CODIGO_TIEMPO_PARCIAL
        estudiante = codigo == CODIGO_ESTUDIANTE_RIESGO
        dias_salud = 0 if parcial or estudiante else dias
        dias_pension = 0 if estudiante else dias
        dias_ccf = 0 if estudiante else dias
        dias_riesgos = DIAS_TOPE if parcial or estudiante else dias
        PilaDetalle.objects.create(
            planilla=planilla,
            empleado_id=empleado_id,
            contrato=contrato,
            secuencia=secuencia,
            es_linea_base=True,
            devengado_salarial=totales_emp["devengado"],
            ibc_calculado=totales_emp["ibc"] * factor,
            dias_netos=totales_emp["dias"],
            dias_pension=dias_pension,
            dias_salud=dias_salud,
            dias_riesgos=dias_riesgos,
            dias_ccf=dias_ccf,
            fsp=totales_emp["fsp"] * factor,
            novedad_ing=ingreso,
            novedad_ret=retiro,
            novedad_vst=variacion,
        )
        secuencia += 1
        for item in extras:
            secuencia = cls._guardar_linea_extra(
                planilla,
                contrato,
                secuencia,
                item[0],
                item[1],
                tasa_fsp,
            )
        return secuencia

    @classmethod
    def _guardar_linea_extra(  # pylint: disable=too-many-arguments
        cls,
        planilla: PilaPlanilla,
        contrato: ContratoEmpleado | None,
        secuencia: int,
        novedad: NominaNovedadPila,
        dias_nov: int,
        tasa_fsp: Decimal = CERO,
    ) -> int:
        codigo = novedad.tipo.codigo
        ibc_extra = CERO
        fsp_extra = CERO
        if codigo in BASES_COMO_VACACIONES:
            ibc_extra = cls._ibc_vacaciones(novedad, dias_nov, contrato)
            if ibc_extra > 0:
                fsp_extra = ibc_extra * tasa_fsp
        elif codigo == "SLN":
            ibc_extra = cls._ibc_sln(novedad, dias_nov, planilla)
        extra = PilaDetalle(
            planilla=planilla,
            empleado_id=novedad.empleado_id,
            contrato=contrato,
            secuencia=secuencia,
            es_linea_base=False,
            dias_netos=Decimal(dias_nov),
            ibc_calculado=ibc_extra,
            dias_pension=dias_nov,
            dias_salud=dias_nov,
            dias_riesgos=dias_nov,
            dias_ccf=dias_nov,
            fsp=fsp_extra,
            marca_vac_lr=MARCA_VAC_LR.get(codigo, ""),
        )
        campo = NOVEDADES_LINEA[codigo]
        if campo:
            setattr(extra, campo, True)
        extra.save()
        return secuencia + 1

    @staticmethod
    def _ibc_sln(
        novedad: NominaNovedadPila, dias_linea: int, planilla: PilaPlanilla
    ) -> Decimal:
        smlv = ValorLeySelector.vigente("SMLV", date(planilla.anio, planilla.mes, 1))
        return ibc_para_sln(novedad.empleado_id, novedad.fecha_inicio, dias_linea, smlv)

    @classmethod
    def _ibc_vacaciones(
        cls,
        novedad: NominaNovedadPila,
        dias_linea: int,
        contrato: ContratoEmpleado | None,
    ) -> Decimal:
        inicio = cls._inicio_disfrute(novedad)
        anio, mes = _mes_anterior(inicio)
        totales = cls.sumar_por_empleado(cls.nominas_del_mes(anio, mes))
        fila = totales.get(novedad.empleado_id)
        if fila is not None and fila["dias"] > 0:
            return (fila["ibc"] / fila["dias"]) * Decimal(dias_linea)
        if contrato is None:
            raise PilaBaseFaltanteError(
                "No hay contrato vigente de "
                f"{_nombre_empleado(novedad)} para calcular el IBC."
            )
        salario = salario_vigente(contrato, inicio)
        return (salario / Decimal(DIAS_TOPE)) * Decimal(dias_linea)

    @staticmethod
    def _inicio_disfrute(novedad: NominaNovedadPila) -> date:
        inicio = novedad.fecha_inicio
        vistos = {novedad.pk}
        while True:
            previa = (
                NominaNovedadPila.objects.filter(
                    empleado_id=novedad.empleado_id,
                    tipo__codigo=novedad.tipo.codigo,
                    fecha_fin=inicio - timedelta(days=1),
                )
                .order_by("fecha_inicio")
                .first()
            )
            if previa is None or previa.pk in vistos:
                return inicio
            vistos.add(previa.pk)
            inicio = previa.fecha_inicio

    @classmethod
    @atomic_tenant
    def liquidar(cls, user: "AbstractUser", planilla_id: int) -> PilaPlanilla:
        cls.validar_permiso(user)
        planilla = cls._bloquear(planilla_id)
        if planilla.estado != EstadoPilaChoices.BORRADOR:
            raise NominaValidationError(
                "Solo se liquida una planilla en borrador",
                field="estado",
            )
        nominas = cls.nominas_del_mes(planilla.anio, planilla.mes)
        cls.exigir_bases(nominas)
        planilla.nominas.set(nominas)
        planilla.detalles.all().delete()
        cls._escribir_detalles(planilla, nominas)
        planilla.estado = EstadoPilaChoices.LIQUIDADA
        planilla.advertencia = ""
        planilla.save(update_fields=["estado", "advertencia", "updated_at"])
        return planilla

    @classmethod
    @atomic_tenant
    def devolver_borrador(cls, user: "AbstractUser", planilla_id: int) -> PilaPlanilla:
        if not user.is_authenticated or not user.has_perm("nomina.reabrir"):
            raise NominaPermissionError(
                "No tiene permiso para devolver la planilla a borrador"
            )
        planilla = cls._bloquear(planilla_id)
        if planilla.estado != EstadoPilaChoices.LIQUIDADA:
            raise NominaValidationError(
                "Solo se devuelve a edición una planilla liquidada",
                field="estado",
            )
        planilla.estado = EstadoPilaChoices.BORRADOR
        planilla.advertencia = ""
        planilla.save(update_fields=["estado", "advertencia", "updated_at"])
        return planilla

    @staticmethod
    def _bloquear(planilla_id: int) -> PilaPlanilla:
        try:
            return PilaPlanilla.objects.select_for_update().get(pk=planilla_id)
        except PilaPlanilla.DoesNotExist as exc:
            raise NominaNotFoundError(message="Planilla PILA no encontrada") from exc

    @classmethod
    def marcar_por_reliquidacion(cls, anio: int, mes: int) -> str:
        aviso = str(AVISO_RELIQUIDACION)
        PilaPlanilla.objects.filter(
            anio=anio,
            mes=mes,
            estado=EstadoPilaChoices.BORRADOR,
        ).update(estado=EstadoPilaChoices.OBSOLETA)
        liquidadas = PilaPlanilla.objects.filter(
            anio=anio,
            mes=mes,
            estado=EstadoPilaChoices.LIQUIDADA,
        ).update(estado=EstadoPilaChoices.BORRADOR, advertencia=aviso)
        if liquidadas:
            return aviso
        return ""
