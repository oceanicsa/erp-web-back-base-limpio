from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.nomina.errors.errores_nomina import NominaNotFoundError, NominaValidationError
from ewoa.nomina.models import (
    ContratoEmpleado,
    DiaFestivo,
    EstadoContratoChoices,
    EstadoNominaChoices,
    NominaConcepto,
    NominaDetalle,
    NominaNovedad,
    NominaNovedadPila,
    TipoNovedadPila,
    TipoVacacionMovimiento,
    VacacionMovimiento,
)
from ewoa.nomina.services.vacaciones_dias import (
    TOPE_DINERO,
    anios_cumplidos,
    dias_a_liquidar,
    dias_disponibles,
    fecha_fin_disfrute,
    fin_anio_servicio,
    inicio_anio_servicio,
)

MSG_CRUCE_DISFRUTE = _lazy("El disfrute se cruza con otro ya registrado.")
MSG_CRUCE_AUSENCIA = _lazy("Esos días se cruzan con una incapacidad o una licencia.")
MSG_NOMINA_LIQUIDADA = _lazy(
    "La nómina de esos días ya está liquidada. Devuélvala a borrador."
)
MSG_TOPE_DINERO = _lazy("En dinero se pueden pagar hasta 7 días.")
MSG_TOPE_ANIO = _lazy(
    "En dinero solo se pueden pagar 7 días por año de servicio."
)
MSG_SOLO_DISFRUTE = _lazy("Solo se puede anular un disfrute.")
MSG_MOVIMIENTO = _lazy("El movimiento de vacaciones no existe.")
MSG_ANTES_INGRESO = _lazy("El disfrute no puede empezar antes de la fecha de ingreso.")
MSG_FECHA_ANTES_INGRESO = _lazy("La fecha no puede ser anterior a la fecha de ingreso.")
MSG_DIAS_HABILES = _lazy("Indique al menos un día hábil.")
MSG_CONTRATO_INACTIVO = _lazy("El contrato no está activo.")
MSG_CONCEPTO = _lazy("Falta el concepto %(nombre)s. Vuelva a cargar los catálogos.")
MSG_TIPO_PILA = _lazy(
    "Falta el tipo de novedad PILA %(codigo)s. Vuelva a cargar los catálogos."
)
AUSENCIAS_PILA = ("INC", "IRL", "LMA")
ESTADOS_NOMINA_CERRADA = (
    EstadoNominaChoices.LIQUIDADA,
    EstadoNominaChoices.ENVIADA_DIAN,
)
VENTANA_FESTIVOS = 400
NOMBRE_CONCEPTO = {
    "VACACIONES": "Vacaciones",
    "VACACIONES_DINERO": "Vacaciones en dinero",
}


def _contrato(
    contrato_id: int, *, activo: bool, bloquear: bool = False
) -> ContratoEmpleado:
    consulta = ContratoEmpleado.objects.select_related("empleado")
    if bloquear:
        consulta = consulta.select_for_update()
    try:
        contrato = consulta.get(pk=contrato_id)
    except ContratoEmpleado.DoesNotExist as exc:
        raise NominaNotFoundError(
            message=_("Contrato no encontrado"),
            field="contrato",
        ) from exc
    if activo and contrato.estado_contrato != EstadoContratoChoices.ACTIVO:
        raise NominaValidationError(str(MSG_CONTRATO_INACTIVO), field="contrato")
    return contrato


def _concepto(codigo: str) -> NominaConcepto:
    try:
        return NominaConcepto.objects.get(codigo=codigo, activo=True)
    except NominaConcepto.DoesNotExist as exc:
        texto = str(MSG_CONCEPTO) % {"nombre": NOMBRE_CONCEPTO[codigo]}
        raise NominaValidationError(texto, field="concepto") from exc


def _tipo_pila(codigo: str) -> TipoNovedadPila:
    try:
        return TipoNovedadPila.objects.get(codigo=codigo, activo=True)
    except TipoNovedadPila.DoesNotExist as exc:
        texto = str(MSG_TIPO_PILA) % {"codigo": codigo}
        raise NominaValidationError(texto, field="tipo") from exc


def _festivos(inicio: date) -> set[date]:
    limite = inicio + timedelta(days=VENTANA_FESTIVOS)
    fechas = DiaFestivo.objects.filter(
        activo=True,
        fecha__gte=inicio,
        fecha__lte=limite,
    ).values_list("fecha", flat=True)
    return set(fechas)


def _rechazar_cruce_disfrute(empleado_id: int, inicio: date, fin: date) -> None:
    cruza = VacacionMovimiento.objects.filter(
        empleado_id=empleado_id,
        tipo=TipoVacacionMovimiento.DISFRUTE,
        fecha_inicio__lte=fin,
        fecha_fin__gte=inicio,
    ).exists()
    if cruza:
        raise NominaValidationError(str(MSG_CRUCE_DISFRUTE), field="fecha_inicio")


def _rechazar_cruce_ausencia(empleado_id: int, inicio: date, fin: date) -> None:
    cruza = NominaNovedadPila.objects.filter(
        empleado_id=empleado_id,
        tipo__codigo__in=AUSENCIAS_PILA,
        fecha_inicio__lte=fin,
        fecha_fin__gte=inicio,
    ).exists()
    if cruza:
        raise NominaValidationError(str(MSG_CRUCE_AUSENCIA), field="fecha_inicio")


def _rechazar_nomina_cerrada(empleado_id: int, inicio: date, fin: date) -> None:
    cruza = NominaDetalle.objects.filter(
        empleado_id=empleado_id,
        estado__in=ESTADOS_NOMINA_CERRADA,
        encabezado__fecha_inicio__lte=fin,
        encabezado__fecha_fin__gte=inicio,
    ).exists()
    if cruza:
        raise NominaValidationError(str(MSG_NOMINA_LIQUIDADA), field="fecha_inicio")


def _meses(inicio: date, fin: date):
    cursor = inicio
    while cursor <= fin:
        ultimo = monthrange(cursor.year, cursor.month)[1]
        cierre = min(fin, date(cursor.year, cursor.month, ultimo))
        dias = (cierre - cursor).days + 1
        yield cursor.year, cursor.month, cursor, cierre, dias
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)


def _crear_filas_pila(empleado_id: int, tipo, inicio: date, fin: date) -> None:
    for anio, mes, corte_ini, corte_fin, dias in _meses(inicio, fin):
        NominaNovedadPila.objects.create(
            tipo=tipo,
            empleado_id=empleado_id,
            anio=anio,
            mes=mes,
            fecha_inicio=corte_ini,
            fecha_fin=corte_fin,
            dias=dias,
        )


def _movimiento_bloqueado(movimiento_id: int) -> VacacionMovimiento:
    try:
        return VacacionMovimiento.objects.select_for_update().get(pk=movimiento_id)
    except VacacionMovimiento.DoesNotExist as exc:
        raise NominaNotFoundError(
            message=str(MSG_MOVIMIENTO),
            field="movimiento",
        ) from exc


def _fila(movimiento: VacacionMovimiento) -> dict:
    return {
        "id": movimiento.pk,
        "tipo": movimiento.tipo,
        "fecha_inicio": movimiento.fecha_inicio,
        "fecha_fin": movimiento.fecha_fin,
        "dias_habiles": movimiento.dias_habiles,
        "dias_calendario": movimiento.dias_calendario,
    }


def _dias_dinero_del_anio(contrato, fecha: date) -> int:
    desde = inicio_anio_servicio(contrato.fecha_ingreso, fecha)
    hasta = fin_anio_servicio(contrato.fecha_ingreso, fecha)
    total = VacacionMovimiento.objects.filter(
        contrato_id=contrato.pk,
        tipo=TipoVacacionMovimiento.DINERO,
        fecha_inicio__gte=desde,
        fecha_inicio__lt=hasta,
    ).aggregate(total=Sum("dias_habiles"))["total"]
    return int(total or 0)


class VacacionService:
    @staticmethod
    def consultar(contrato_id: int, al: date | None = None) -> dict:
        contrato = _contrato(contrato_id, activo=False)
        movimientos = list(
            VacacionMovimiento.objects.filter(contrato_id=contrato.pk).order_by(
                "fecha_inicio", "id"
            )
        )
        corte = al or date.today()
        considerados = movimientos
        if al is not None:
            considerados = [
                item for item in movimientos if item.fecha_inicio <= al
            ]
        if any(
            item.tipo == TipoVacacionMovimiento.CIERRE for item in considerados
        ):
            dias = 0
        else:
            tomados = sum(item.dias_habiles for item in considerados)
            dias = dias_disponibles(contrato.fecha_ingreso, corte, tomados)
        return {
            "dias": dias,
            "adelantados": dias < 0,
            "anios": anios_cumplidos(contrato.fecha_ingreso, corte),
            "movimientos": [_fila(item) for item in movimientos],
        }

    @staticmethod
    def disfrutar(user, contrato_id: int, inicio: date, dias_habiles: int):
        if dias_habiles < 1:
            raise NominaValidationError(str(MSG_DIAS_HABILES), field="dias_habiles")
        contrato = _contrato(contrato_id, activo=True)
        if inicio < contrato.fecha_ingreso:
            raise NominaValidationError(str(MSG_ANTES_INGRESO), field="inicio")
        fin = fecha_fin_disfrute(inicio, dias_habiles, _festivos(inicio))
        dias_calendario = (fin - inicio).days + 1
        return _guardar_disfrute(
            user,
            contrato_id,
            inicio,
            fin,
            dias_habiles,
            dias_calendario,
        )

    @staticmethod
    def pagar_dinero(user, contrato_id: int, fecha: date, dias_habiles: int):
        if dias_habiles < 1:
            raise NominaValidationError(str(MSG_DIAS_HABILES), field="dias_habiles")
        if dias_habiles > 7:
            raise NominaValidationError(str(MSG_TOPE_DINERO), field="dias_habiles")
        contrato = _contrato(contrato_id, activo=True)
        if fecha < contrato.fecha_ingreso:
            raise NominaValidationError(
                str(MSG_FECHA_ANTES_INGRESO),
                field="fecha",
            )
        return _guardar_dinero(user, contrato_id, fecha, dias_habiles)

    @staticmethod
    def anular_disfrute(user, movimiento_id: int) -> None:
        alias = resolve_tenant_db_alias(user)
        with transaction.atomic(using=alias):
            movimiento = _movimiento_bloqueado(movimiento_id)
            if movimiento.tipo != TipoVacacionMovimiento.DISFRUTE:
                raise NominaValidationError(
                    str(MSG_SOLO_DISFRUTE),
                    field="movimiento",
                )
            if movimiento.fecha_fin is None:
                raise NominaValidationError(
                    str(MSG_SOLO_DISFRUTE),
                    field="movimiento",
                )
            contrato = _contrato(
                movimiento.contrato_id,
                activo=True,
                bloquear=True,
            )
            _rechazar_nomina_cerrada(
                contrato.empleado_id,
                movimiento.fecha_inicio,
                movimiento.fecha_fin,
            )
            NominaNovedadPila.objects.filter(
                empleado_id=contrato.empleado_id,
                tipo__codigo="VAC",
                fecha_inicio__gte=movimiento.fecha_inicio,
                fecha_fin__lte=movimiento.fecha_fin,
            ).delete()
            novedad_id = movimiento.novedad_id
            movimiento.delete()
            if novedad_id is not None:
                NominaNovedad.objects.filter(pk=novedad_id).delete()

    @staticmethod
    def cerrar(contrato, fecha_retiro: date, liquidacion):
        tomados = sum(
            VacacionMovimiento.objects.filter(
                contrato_id=contrato.pk,
                fecha_inicio__lte=fecha_retiro,
            ).values_list("dias_habiles", flat=True)
        )
        dias = dias_a_liquidar(contrato.fecha_ingreso, fecha_retiro, tomados)
        if dias <= 0:
            return None
        concepto = _concepto("VACACIONES_DINERO")
        novedad = NominaNovedad.objects.create(
            empleado_id=contrato.empleado_id,
            concepto=concepto,
            fecha_inicio=fecha_retiro,
            fecha_fin=fecha_retiro,
            cantidad=dias,
        )
        return VacacionMovimiento.objects.create(
            contrato=contrato,
            empleado_id=contrato.empleado_id,
            tipo=TipoVacacionMovimiento.CIERRE,
            fecha_inicio=fecha_retiro,
            fecha_fin=None,
            dias_habiles=dias,
            dias_calendario=0,
            novedad=novedad,
            liquidacion_contrato=liquidacion,
        )


def _guardar_disfrute(  # pylint: disable=too-many-arguments
    user,
    contrato_id: int,
    inicio: date,
    fin: date,
    dias_habiles: int,
    dias_calendario: int,
) -> VacacionMovimiento:
    concepto = _concepto("VACACIONES")
    tipo = _tipo_pila("VAC")
    alias = resolve_tenant_db_alias(user)
    with transaction.atomic(using=alias):
        contrato = _contrato(contrato_id, activo=True, bloquear=True)
        _rechazar_cruce_disfrute(contrato.empleado_id, inicio, fin)
        _rechazar_cruce_ausencia(contrato.empleado_id, inicio, fin)
        _rechazar_nomina_cerrada(contrato.empleado_id, inicio, fin)
        novedad = NominaNovedad.objects.create(
            empleado_id=contrato.empleado_id,
            concepto=concepto,
            fecha_inicio=inicio,
            fecha_fin=fin,
            cantidad=Decimal(dias_calendario),
        )
        movimiento = VacacionMovimiento.objects.create(
            contrato=contrato,
            empleado_id=contrato.empleado_id,
            tipo=TipoVacacionMovimiento.DISFRUTE,
            fecha_inicio=inicio,
            fecha_fin=fin,
            dias_habiles=dias_habiles,
            dias_calendario=dias_calendario,
            novedad=novedad,
        )
        _crear_filas_pila(contrato.empleado_id, tipo, inicio, fin)
        return movimiento


def _guardar_dinero(
    user, contrato_id: int, fecha: date, dias_habiles: int
) -> VacacionMovimiento:
    concepto = _concepto("VACACIONES_DINERO")
    alias = resolve_tenant_db_alias(user)
    with transaction.atomic(using=alias):
        contrato = _contrato(contrato_id, activo=True, bloquear=True)
        _rechazar_nomina_cerrada(contrato.empleado_id, fecha, fecha)
        usados = _dias_dinero_del_anio(contrato, fecha)
        if usados + dias_habiles > TOPE_DINERO:
            raise NominaValidationError(str(MSG_TOPE_ANIO), field="dias_habiles")
        novedad = NominaNovedad.objects.create(
            empleado_id=contrato.empleado_id,
            concepto=concepto,
            fecha_inicio=fecha,
            fecha_fin=fecha,
            cantidad=Decimal(dias_habiles),
        )
        return VacacionMovimiento.objects.create(
            contrato=contrato,
            empleado_id=contrato.empleado_id,
            tipo=TipoVacacionMovimiento.DINERO,
            fecha_inicio=fecha,
            fecha_fin=None,
            dias_habiles=dias_habiles,
            dias_calendario=0,
            novedad=novedad,
        )
