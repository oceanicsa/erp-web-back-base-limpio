from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.utils.translation import gettext as _

from ewoa.contabilidad.services.uvt_service import UvtService
from ewoa.nomina.errors.errores_nomina import (
    NominaNoListoError,
    NominaPeriodoError,
    NominaValidationError,
    NominaValorLeyFaltanteError,
    NominaYaLiquidadaError,
)
from ewoa.nomina.models import (
    ContratoEmpleado,
    Empleado,
    EstadoNominaChoices,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEmpresaConfig,
    NominaEncabezado,
    NominaNovedad,
    NominaNovedadPila,
)
from ewoa.nomina.models.contrato import TipoSalarioChoices
from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService
from ewoa.nomina.services.motor.constantes import (
    CODIGO_APRENDIZ_LECTIVA,
    CODIGO_ESTUDIANTE_RIESGO,
    CODIGO_SUBTIPO_PENSIONADO,
    CODIGO_TIEMPO_PARCIAL,
    CODIGOS_APRENDIZ,
    CODIGOS_COSTO_EMPLEADOR,
    CODIGOS_LEY_REQUERIDOS,
    CODIGOS_PROVISION,
    DIAS_BASE_MENSUAL,
    DIAS_BASE_QUINCENAL,
    FSP_UMBRAL_SMMLV,
    UMBRAL_EXONERACION_SMMLV,
    UVT_TOPE_EXENTO_POR_ANIO,
    VERSION_MOTOR,
)
from ewoa.nomina.services.motor.contexto import (
    ContextoLiquidacion,
    LineaCalculada,
    NovedadMotor,
    neto_de_lineas,
)
from ewoa.nomina.services.motor.he import calcular_monto_he
from ewoa.nomina.services.motor.ibc_sln import ibc_para_sln
from ewoa.nomina.services.motor.salario import salario_vigente
from ewoa.nomina.services.motor.selector import TablaRangoSelector, ValorLeySelector
from ewoa.nomina.services.motor.tramos_incapacidad import (
    dias_previos_incapacidad,
    tramos_incapacidad,
)
from ewoa.nomina.services.novedad_service import NovedadService


def dias_base_por_periodos(numero_periodos_mes: int) -> Decimal:
    if numero_periodos_mes == 1:
        return DIAS_BASE_MENSUAL
    if numero_periodos_mes == 2:
        return DIAS_BASE_QUINCENAL
    raise NominaPeriodoError(
        "Solo se liquida mensual (1 período) o quincenal (2 períodos) en v1"
    )


NOMBRE_AUXILIO_CONECTIVIDAD = "Auxilio de conectividad"
# Pieza ordinaria que se suma al recargo dominical vigente.
_PIEZA_DOMINICAL = {
    "HODF": Decimal("0"),
    "HONF": Decimal("35"),
    "HEDF": Decimal("25"),
    "HENF": Decimal("75"),
}

NOMBRES_CONCEPTO_SISTEMA = {
    "SALARIO": "Salario",
    "AUX_TRANSPORTE": "Auxilio de transporte",
    "SALUD_EMP": "Salud empleado",
    "PENSION_EMP": "Pensión empleado",
    "FSP": "Fondo de solidaridad pensional",
    "RETEFUENTE": "Retención en la fuente",
    "PRESTAMO": "Descuento por préstamo",
    "EMBARGO": "Embargo",
    "INCAPACIDAD_COMUN": "Incapacidad común",
    "INCAPACIDAD_LABORAL": "Incapacidad profesional o laboral",
    "LICENCIA_MATERNIDAD": "Licencia de maternidad o paternidad",
    "VACACIONES": "Vacaciones",
    "LICENCIA_REMUNERADA": "Licencia remunerada",
    "LICENCIA_NO_REMUNERADA": "Licencia no remunerada",
}


def _mensaje_concepto_faltante(codigo: str) -> str:
    nombre = NOMBRES_CONCEPTO_SISTEMA.get(codigo, codigo)
    return (
        f"Falta el concepto de sistema {nombre}. "
        "Vuelva a cargar los catálogos de nómina."
    )


def _concepto_sistema(codigo: str) -> NominaConcepto:
    concepto = NominaConcepto.objects.filter(
        codigo=codigo, es_sistema=True, activo=True
    ).first()
    if concepto is None:
        raise NominaValidationError(
            _mensaje_concepto_faltante(codigo),
            field="concepto",
            solution="Vuelva a cargar los catálogos de nómina.",
        )
    return concepto


# pylint: disable=too-many-arguments
def build_contexto(
    *,
    empleado: Empleado,
    contrato: ContratoEmpleado,
    fecha_inicio: date,
    fecha_fin: date,
    encabezado: NominaEncabezado,
    detalle: NominaDetalle,
    ausencias_pila: list | None = None,
    compartido: dict | None = None,
) -> ContextoLiquidacion:
    listo = ContratoEmpleadoService.obtener_estado_listo(contrato)
    if not listo.get("listo"):
        raise NominaNoListoError(listo.get("faltantes") or [])
    if detalle.estado == EstadoNominaChoices.LIQUIDADA:
        raise NominaYaLiquidadaError()

    datos = _datos_de_empleado(empleado, detalle, fecha_inicio, fecha_fin, compartido)
    periodo = contrato.tipo_nomina.numero_periodos_mes
    return ContextoLiquidacion(
        empleado=empleado,
        contrato=contrato,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        encabezado=encabezado,
        detalle=detalle,
        valores_ley=datos["valores_ley"],
        conceptos=datos["conceptos"],
        exoneracion_114_1=datos["exoneracion"],
        salario_mensual=salario_vigente(contrato, fecha_fin),
        dias_base=dias_base_por_periodos(periodo),
        novedades=datos["novedades"],
        novedades_ya_liquidadas=datos["novedades_ya"],
        ausencias_pila=ausencias_pila,
        subsanar_previas=datos["subsanar_previas"],
    )


def _datos_de_empleado(empleado, detalle, fecha_inicio, fecha_fin, compartido):
    compartido = compartido or {}
    valores = compartido.get("valores_ley")
    if valores is None:
        valores = ValorLeySelector.vigentes(CODIGOS_LEY_REQUERIDOS, fecha_fin)
    conceptos = compartido.get("conceptos")
    if conceptos is None:
        conceptos = mapa_conceptos_motor()
    exoneracion = compartido.get("exoneracion")
    if exoneracion is None:
        exoneracion = bool(NominaEmpresaConfig.obtener().exoneracion_114_1)
    novedades = compartido.get("novedades")
    if novedades is None:
        novedades = NovedadService.listar_para_periodo(
            empleado, fecha_inicio, fecha_fin
        )
    elif isinstance(novedades, dict):
        novedades = novedades.get(empleado.pk, [])
    ya = compartido.get("novedades_ya")
    if ya is None:
        ya = _novedades_ya_liquidadas(empleado, detalle, novedades)
    elif isinstance(ya, dict):
        ya = ya.get(empleado.pk, set())
    return {
        "valores_ley": valores,
        "conceptos": conceptos,
        "exoneracion": bool(exoneracion),
        "novedades": novedades,
        "novedades_ya": ya,
        "subsanar_previas": _subsanar_previas(detalle, compartido),
    }


def _subsanar_por_detalle(detalle_ids) -> dict[int, list]:
    por_detalle: dict[int, list] = {detalle_id: [] for detalle_id in detalle_ids}
    if not por_detalle:
        return por_detalle
    filas = NominaNovedad.objects.filter(generada_por_detalle_id__in=list(por_detalle))
    for fila in filas:
        por_detalle.setdefault(fila.generada_por_detalle_id, []).append(fila)
    return por_detalle


def _subsanar_previas(detalle, compartido):
    if not compartido or "subsanar_previas" not in compartido:
        return None
    return compartido["subsanar_previas"].get(detalle.pk, [])


def _novedades_ya_liquidadas(empleado, detalle, novedades) -> set[int]:
    """
    Novedades ya cobradas en otro detalle liquidado del mismo empleado.
    """
    ids = [nov.novedad_id for nov in novedades if nov.novedad_id]
    if not ids:
        return set()
    aplicadas = NominaConceptoCalculado.objects.filter(
        novedad_id__in=ids,
        detalle__empleado_id=empleado.pk,
        detalle__estado=EstadoNominaChoices.LIQUIDADA,
    ).exclude(detalle_id=detalle.pk)
    return set(aplicadas.values_list("novedad_id", flat=True))


def novedades_ya_liquidadas_por_empleado(
    novedades_por_empleado: dict, detalle_ids
) -> dict[int, set[int]]:
    """
    Novedades ya cobradas, para todos los empleados del lote.
    """
    resultado = {empleado_id: set() for empleado_id in novedades_por_empleado}
    ids = [
        nov.novedad_id
        for lista in novedades_por_empleado.values()
        for nov in lista
        if nov.novedad_id
    ]
    if not ids:
        return resultado
    aplicadas = (
        NominaConceptoCalculado.objects.filter(
            novedad_id__in=ids,
            detalle__estado=EstadoNominaChoices.LIQUIDADA,
        )
        .exclude(detalle_id__in=list(detalle_ids))
        .values_list("detalle__empleado_id", "novedad_id")
    )
    for empleado_id, novedad_id in aplicadas:
        resultado.setdefault(empleado_id, set()).add(novedad_id)
    return resultado


def _dias_despues_del_retiro(fecha_fin: date, retiro: date) -> Decimal:
    """Días posteriores al retiro.

    El fin de mes comercial es el día 30.
    """
    ultimo = monthrange(fecha_fin.year, fecha_fin.month)[1]
    mismo_mes = retiro.year == fecha_fin.year and retiro.month == fecha_fin.month
    if fecha_fin.day != ultimo or not mismo_mes:
        return Decimal((fecha_fin - retiro).days)
    return Decimal(30 - min(retiro.day, 30))


def _dias_antes_del_ingreso(
    fecha_inicio: date, fecha_fin: date, ingreso: date
) -> Decimal:
    """Días anteriores al ingreso.

    El 31 se pliega en el 30.
    """
    if ingreso <= fecha_inicio:
        return Decimal("0")
    ultimo = monthrange(fecha_fin.year, fecha_fin.month)[1]
    mismo_mes = (
        ingreso.year == fecha_fin.year
        and ingreso.month == fecha_fin.month
        and fecha_fin.day == ultimo
    )
    if mismo_mes:
        return Decimal(min(ingreso.day, 30) - fecha_inicio.day)
    return Decimal((ingreso - fecha_inicio).days)


def calcular_dias_netos(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    ingreso = ctx.contrato.fecha_ingreso
    retiro = ctx.contrato.fecha_retiro
    dias_antes = Decimal("0")
    if ingreso and ingreso > ctx.fecha_inicio:
        dias_antes = _dias_antes_del_ingreso(ctx.fecha_inicio, ctx.fecha_fin, ingreso)
    dias_despues = Decimal("0")
    if retiro and retiro < ctx.fecha_fin:
        dias_despues = _dias_despues_del_retiro(ctx.fecha_fin, retiro)
    ctx.dias_netos = ctx.dias_base - dias_antes - dias_despues
    if ctx.dias_netos < 0:
        ctx.dias_netos = Decimal("0")
    return ctx


CODIGOS_AUSENCIA_NOMINA = {
    "VACACIONES": Decimal("1"),
    "LICENCIA_REMUNERADA": Decimal("1"),
    "LICENCIA_NO_REMUNERADA": Decimal("0"),
}
CODIGOS_OMITIR_CANTIDAD = frozenset(
    {
        "INCAPACIDAD_COMUN",
        "INCAPACIDAD_LABORAL",
        "LICENCIA_MATERNIDAD",
        *CODIGOS_AUSENCIA_NOMINA,
    }
)
CODIGOS_DIAS_NOVEDAD = frozenset({"LICENCIA_LUTO", "VACACIONES_DINERO"})
CODIGOS_CONCEPTO_MOTOR = (
    "SALARIO",
    "AUX_TRANSPORTE",
    "SALUD_EMP",
    "PENSION_EMP",
    "FSP",
    "RETEFUENTE",
    "PRESTAMO",
    "EMBARGO",
    *CODIGOS_COSTO_EMPLEADOR,
    *CODIGOS_PROVISION,
)


def mapa_conceptos_motor() -> dict[str, NominaConcepto]:
    """
    Conceptos de sistema del motor, en una consulta.
    """
    opcionales = (
        "INCAPACIDAD_COMUN",
        "INCAPACIDAD_LABORAL",
        "LICENCIA_MATERNIDAD",
        "DEDUCCION_POR_SUBSANAR",
        *CODIGOS_AUSENCIA_NOMINA,
    )
    codigos = CODIGOS_CONCEPTO_MOTOR + opcionales
    filas = NominaConcepto.objects.filter(
        codigo__in=codigos, es_sistema=True, activo=True
    )
    mapa = {fila.codigo: fila for fila in filas}
    for codigo in CODIGOS_CONCEPTO_MOTOR:
        if codigo not in mapa:
            raise NominaValidationError(
                _mensaje_concepto_faltante(codigo),
                field="concepto",
                solution="Vuelva a cargar los catálogos de nómina.",
            )
    return mapa


def datos_compartidos_lote(
    empleado_ids,
    detalle_ids,
    fecha_inicio: date,
    fecha_fin: date,
    *,
    novedades: dict | None = None,
) -> dict:
    """
    Ley, conceptos y novedades del lote, leídos una vez.
    """
    if novedades is None:
        novedades = NovedadService.listar_para_empleados(
            empleado_ids, fecha_inicio, fecha_fin
        )
    return {
        "valores_ley": ValorLeySelector.vigentes(CODIGOS_LEY_REQUERIDOS, fecha_fin),
        "conceptos": mapa_conceptos_motor(),
        "novedades": novedades,
        "novedades_ya": novedades_ya_liquidadas_por_empleado(novedades, detalle_ids),
        "subsanar_previas": _subsanar_por_detalle(detalle_ids),
        "exoneracion": bool(NominaEmpresaConfig.obtener().exoneracion_114_1),
    }


CONCEPTO_POR_PILA = {
    "INC": "INCAPACIDAD_COMUN",
    "IRL": "INCAPACIDAD_LABORAL",
    "LMA": "LICENCIA_MATERNIDAD",
}
CODIGOS_FILA_PILA = (*CONCEPTO_POR_PILA, "SLN")


def _claves_dias(periodo_fin: date, desde: date, hasta: date) -> set[int]:
    """Días del cruce.

    El 31 se pliega en el 30.     En un mes de menos de 30 días, quien cubre el último
    día real     también cubre los días comerciales que no tienen fecha.
    """
    if hasta < desde:
        return set()
    ultimo = monthrange(periodo_fin.year, periodo_fin.month)[1]
    mismo_mes = (
        desde.year == periodo_fin.year
        and desde.month == periodo_fin.month
        and hasta.year == periodo_fin.year
        and hasta.month == periodo_fin.month
    )
    if periodo_fin.day == ultimo and mismo_mes:
        primero = min(desde.day, 30)
        ultimo_dia = min(hasta.day, 30)
        if ultimo_dia < primero:
            return set()
        claves = set(range(primero, ultimo_dia + 1))
        if hasta.day >= ultimo and ultimo < 30:
            claves.update(range(ultimo + 1, 31))
        return claves
    claves: set[int] = set()
    cursor = desde
    while cursor <= hasta:
        claves.add(cursor.toordinal())
        cursor += timedelta(days=1)
    return claves


def _dias_pagados(ctx: ContextoLiquidacion) -> set[int]:
    desde = ctx.fecha_inicio
    hasta = ctx.fecha_fin
    ingreso = ctx.contrato.fecha_ingreso
    retiro = ctx.contrato.fecha_retiro
    if ingreso and ingreso > desde:
        desde = ingreso
    if retiro and retiro < hasta:
        hasta = retiro
    return _claves_dias(ctx.fecha_fin, desde, hasta)


def _cruce(ctx: ContextoLiquidacion, inicio: date, fin: date) -> set[int]:
    desde = max(ctx.fecha_inicio, inicio)
    hasta = min(ctx.fecha_fin, fin)
    return _claves_dias(ctx.fecha_fin, desde, hasta)


def _emitir_ausencia(  # pylint: disable=too-many-arguments
    ctx: ContextoLiquidacion,
    codigo: str,
    dias: int,
    *,
    concepto: NominaConcepto | None = None,
    porcentaje: Decimal | None = None,
    con_piso: bool = False,
    excluir_banco: bool = False,
) -> None:
    if dias <= 0:
        return
    if concepto is None:
        concepto = ctx.conceptos.get(codigo) or _concepto_sistema(codigo)
    diario = ctx.salario_mensual / DIAS_BASE_MENSUAL
    monto = diario * Decimal(dias)
    if porcentaje is not None:
        monto = monto * porcentaje
    if con_piso:
        piso = (ctx.valores_ley["SMLV"] / DIAS_BASE_MENSUAL) * Decimal(dias)
        monto = max(monto, piso)
    ctx.emitir_concepto(
        concepto,
        monto,
        es_novedad=True,
        cantidad=Decimal(dias),
        excluir_plano_banco=excluir_banco,
    )


def ausencias_pila_por_empleado(empleado_ids, inicio: date, fin: date) -> dict:
    """
    Una consulta para todas las INC e IRL del lote.
    """
    por_empleado = {empleado_id: [] for empleado_id in empleado_ids}
    if not por_empleado:
        return por_empleado
    filas = (
        NominaNovedadPila.objects.filter(
            empleado_id__in=list(por_empleado),
            fecha_inicio__lte=fin,
            fecha_fin__gte=inicio,
            tipo__codigo__in=CODIGOS_FILA_PILA,
        )
        .select_related("tipo")
        .order_by("fecha_inicio", "id")
    )
    for fila in filas:
        por_empleado.setdefault(fila.empleado_id, []).append(fila)
    return por_empleado


def _filas_ausencia(ctx: ContextoLiquidacion):
    if ctx.ausencias_pila is not None:
        return ctx.ausencias_pila
    return (
        NominaNovedadPila.objects.filter(
            empleado_id=ctx.empleado.pk,
            fecha_inicio__lte=ctx.fecha_fin,
            fecha_fin__gte=ctx.fecha_inicio,
            tipo__codigo__in=CODIGOS_FILA_PILA,
        )
        .select_related("tipo")
        .order_by("fecha_inicio", "id")
    )


def _aplicar_ausencias(ctx: ContextoLiquidacion) -> None:
    pagados = _dias_pagados(ctx)
    ocupados: set[int] = set()
    for fila in _filas_ausencia(ctx):
        nuevos = (_cruce(ctx, fila.fecha_inicio, fila.fecha_fin) & pagados) - ocupados
        ocupados |= nuevos
        if fila.tipo.codigo == "SLN":
            continue
        codigo = CONCEPTO_POR_PILA[fila.tipo.codigo]
        if fila.tipo.codigo == "INC":
            previos = dias_previos_incapacidad(fila, ctx.fecha_inicio)
            for dias, porcentaje, fuera in tramos_incapacidad(previos, len(nuevos)):
                _emitir_ausencia(
                    ctx,
                    codigo,
                    dias,
                    porcentaje=porcentaje,
                    con_piso=True,
                    excluir_banco=fuera,
                )
            continue
        _emitir_ausencia(ctx, codigo, len(nuevos))
    for nov in ctx.novedades:
        fraccion = CODIGOS_AUSENCIA_NOMINA.get(nov.concepto.codigo)
        if fraccion is None or nov.fecha_inicio is None or nov.fecha_fin is None:
            continue
        nuevos = (_cruce(ctx, nov.fecha_inicio, nov.fecha_fin) & pagados) - ocupados
        ocupados |= nuevos
        if fraccion == 0:
            continue
        _emitir_ausencia(ctx, nov.concepto.codigo, len(nuevos), concepto=nov.concepto)
    ctx.dias_salario = ctx.dias_netos - Decimal(len(ocupados & pagados))
    if ctx.dias_salario < 0:
        ctx.dias_salario = Decimal("0")


def _mensual_a_pagar(ctx: ContextoLiquidacion) -> Decimal:
    """
    El aprendiz lectivo se reporta como 19: un salario mínimo.
    """
    codigo = ctx.contrato.tipo_cotizante.codigo
    if codigo not in CODIGOS_APRENDIZ:
        return ctx.salario_mensual
    return ctx.valores_ley["SMLV"]


def devengos_base(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    _aplicar_ausencias(ctx)
    mensual = _mensual_a_pagar(ctx)
    salario = (mensual / DIAS_BASE_MENSUAL) * ctx.dias_salario
    ctx.salario_base_periodo = salario
    ctx.emitir("SALARIO", salario)
    ctx.devengado_salarial = salario
    if ctx.contrato.tipo_cotizante.codigo in CODIGOS_APRENDIZ:
        return ctx

    smlv = ctx.valores_ley["SMLV"]
    tope_n = ctx.valores_ley["TOPE_AUXILIO_SMMLV"]
    integral = ctx.contrato.tipo_salario == TipoSalarioChoices.INTEGRAL
    aplica_auxilio = (not integral) and ctx.salario_mensual <= (tope_n * smlv)
    if aplica_auxilio:
        auxilio_mes = ctx.valores_ley["AUXILIO_TRANSPORTE"]
        ctx.auxilio = (auxilio_mes / DIAS_BASE_MENSUAL) * ctx.dias_salario
        nombre = None
        if ctx.contrato.modalidad_remoto:
            nombre = NOMBRE_AUXILIO_CONECTIVIDAD
        ctx.emitir("AUX_TRANSPORTE", ctx.auxilio, nombre=nombre)
    return ctx


def _jornada_semanal_horas(ctx: ContextoLiquidacion) -> Decimal:
    codigo = "JORNADA_SEMANAL_HORAS"
    if codigo not in ctx.valores_ley:
        ctx.valores_ley[codigo] = ValorLeySelector.vigente(codigo, ctx.fecha_fin)
    return ctx.valores_ley[codigo]


def _recargo_he(ctx: ContextoLiquidacion, concepto: NominaConcepto) -> Decimal:
    """
    Dominical de sistema sale de la vigencia; el resto usa el concepto.
    """
    pieza = _PIEZA_DOMINICAL.get(concepto.codigo)
    if pieza is None or not concepto.es_sistema:
        return concepto.recargo_pct or Decimal("0")
    dominical = ValorLeySelector.vigente("RECARGO_DOMINICAL", ctx.fecha_fin)
    return dominical + pieza


def _monto_he(ctx: ContextoLiquidacion, nov: NovedadMotor) -> Decimal:
    jornada = _jornada_semanal_horas(ctx)
    return calcular_monto_he(
        ctx.salario_mensual,
        jornada,
        _recargo_he(ctx, nov.concepto),
        nov.cantidad or Decimal("0"),
    )


def _novedad_ya_pagada(ctx: ContextoLiquidacion, nov: NovedadMotor) -> bool:
    return bool(nov.novedad_id and nov.novedad_id in ctx.novedades_ya_liquidadas)


def _emitir_pago_prestacion(ctx: ContextoLiquidacion, nov) -> None:
    """Prima, cesantías e intereses usan el concepto de provisión.

    El catálogo los guarda como provisión. El desprendible y el neto solo cuentan
    devengos del empleado, así que la línea del pago se guarda así.
    """
    monto = nov.valor_resuelto or Decimal("0")
    if monto == 0:
        return
    concepto = nov.concepto
    clase = concepto.clase
    tipo = concepto.tipo
    if clase != NominaConcepto.Clase.EMPLEADO or tipo != NominaConcepto.Tipo.DEVENGO:
        clase = NominaConcepto.Clase.EMPLEADO
        tipo = NominaConcepto.Tipo.DEVENGO
    ctx.lineas.append(
        LineaCalculada(
            concepto=concepto,
            valor=monto,
            es_novedad=True,
            novedad_id=nov.novedad_id,
            clase_linea=clase,
            tipo_linea=tipo,
        )
    )


def devengos_novedades(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    for nov in ctx.novedades:
        c = nov.concepto
        if c.codigo in CODIGOS_OMITIR_CANTIDAD:
            continue
        if _novedad_ya_pagada(ctx, nov):
            continue
        if c.codigo in {"PRIMA", "CESANTIAS", "INT_CESANTIAS"} and nov.valor_resuelto:
            _emitir_pago_prestacion(ctx, nov)
            continue
        if c.tipo != NominaConcepto.Tipo.DEVENGO:
            continue
        if c.codigo in CODIGOS_DIAS_NOVEDAD:
            dias = nov.cantidad or Decimal("0")
            monto = ctx.salario_mensual / DIAS_BASE_MENSUAL * dias
        elif c.tipo_valor == NominaConcepto.TipoValor.CANTIDAD:
            monto = _monto_he(ctx, nov)
        else:
            monto = nov.valor_resuelto or Decimal("0")
        if monto == 0:
            continue
        ctx.emitir_concepto(
            c,
            monto,
            es_novedad=True,
            cantidad=nov.cantidad,
            novedad_id=nov.novedad_id,
        )
    _abonar_provision_vacaciones(ctx)
    return ctx


def _abonar_provision_vacaciones(ctx: ContextoLiquidacion) -> None:
    """Suma el desprendible ya emitido.

    No recalcula los días.
    """
    codigos = {"VACACIONES", "VACACIONES_DINERO"}
    total = Decimal("0")
    for linea in ctx.lineas:
        concepto = linea.concepto
        if concepto.clase != NominaConcepto.Clase.EMPLEADO:
            continue
        if concepto.codigo not in codigos:
            continue
        total += linea.valor
    if total == 0:
        return
    ctx.bases.setdefault("abonos", []).append(
        {"codigo": "VACACIONES_PROV", "valor": str(total)}
    )


def _suma_devengos_empleado(
    ctx: ContextoLiquidacion,
    *,
    salarial: bool | None = None,
    afecta_ibc: bool | None = None,
) -> Decimal:
    total = Decimal("0")
    for linea in ctx.lineas:
        concepto = linea.concepto
        if concepto.clase != NominaConcepto.Clase.EMPLEADO:
            continue
        if concepto.tipo != NominaConcepto.Tipo.DEVENGO:
            continue
        if salarial is not None and bool(concepto.salarial) is not salarial:
            continue
        if afecta_ibc is not None and bool(concepto.afecta_ibc) is not afecta_ibc:
            continue
        total += linea.valor
    return total


def _filas_sln(ctx: ContextoLiquidacion):
    if ctx.ausencias_pila is not None:
        return [fila for fila in ctx.ausencias_pila if fila.tipo.codigo == "SLN"]
    return NominaNovedadPila.objects.filter(
        empleado_id=ctx.empleado.pk,
        tipo__codigo="SLN",
        fecha_inicio__lte=ctx.fecha_fin,
        fecha_fin__gte=ctx.fecha_inicio,
    )


def _ibc_sln_del_periodo(
    ctx: ContextoLiquidacion, smlv: Decimal
) -> tuple[int, Decimal]:
    filas = _filas_sln(ctx)
    dias = 0
    ibc = Decimal("0")
    pagados = _dias_pagados(ctx)
    for fila in filas:
        cruce = _cruce(ctx, fila.fecha_inicio, fila.fecha_fin) & pagados
        cantidad = len(cruce)
        if cantidad <= 0:
            continue
        dias += cantidad
        ibc += ibc_para_sln(ctx.empleado.pk, fila.fecha_inicio, cantidad, smlv)
    return dias, ibc


def ibc_tiempo_parcial(dias: Decimal, smlv: Decimal) -> Decimal:
    """
    Tramo del cotizante 51: cuarto, medio, tres cuartos o un SMMLV.
    """
    from ewoa.nomina.services.pila.redondeo import redondear_ibc

    cantidad = int(Decimal(dias).to_integral_value(rounding=ROUND_HALF_UP))
    if cantidad <= 7:
        fraccion = Decimal("1") / Decimal("4")
    elif cantidad <= 14:
        fraccion = Decimal("1") / Decimal("2")
    elif cantidad <= 21:
        fraccion = Decimal("3") / Decimal("4")
    else:
        fraccion = Decimal("1")
    return redondear_ibc(smlv * fraccion, cantidad, smlv)


def _exigir_tiempo_parcial(ctx: ContextoLiquidacion, smlv: Decimal) -> None:
    if ctx.dias_netos >= DIAS_BASE_MENSUAL:
        raise NominaValidationError(
            _("El cotizante 51 exige menos de 30 días en el período."),
            field="dias",
            solution=_("Liquide solo los días trabajados, menos de un mes."),
        )
    if ctx.salario_mensual >= smlv:
        raise NominaValidationError(
            _("El cotizante 51 exige un salario mensual inferior al mínimo."),
            field="salario",
            solution=_("Use este cotizante solo si el mes no llega al salario mínimo."),
        )


def calcular_ibc(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    smlv = ctx.valores_ley["SMLV"]
    ctx.devengado_salarial = _suma_devengos_empleado(ctx, salarial=True)
    if ctx.contrato.tipo_cotizante.codigo == CODIGO_TIEMPO_PARCIAL:
        _exigir_tiempo_parcial(ctx, smlv)
        ctx.ibc_empleado = ibc_tiempo_parcial(ctx.dias_netos, smlv)
        return ctx
    if ctx.contrato.tipo_cotizante.codigo == CODIGO_ESTUDIANTE_RIESGO:
        ctx.ibc_empleado = smlv
        return ctx
    base = _suma_devengos_empleado(ctx, afecta_ibc=True)
    if ctx.contrato.tipo_salario == TipoSalarioChoices.INTEGRAL:
        pct = ctx.valores_ley["PCT_INTEGRAL_IBC"] / Decimal("100")
        base = ctx.salario_mensual * pct
        if ctx.dias_netos != DIAS_BASE_MENSUAL and DIAS_BASE_MENSUAL:
            base = (base / DIAS_BASE_MENSUAL) * ctx.dias_netos
    # Topes por período: siempre sobre base 30 (no dias_base), para que
    # quincena completa y días parciales no usen el SMMLV del mes entero.
    factor = (ctx.dias_netos / DIAS_BASE_MENSUAL) if DIAS_BASE_MENSUAL else Decimal("0")
    tope_min = ctx.valores_ley["TOPE_IBC_MIN_SMMLV"] * smlv * factor
    tope_max = ctx.valores_ley["TOPE_IBC_MAX_SMMLV"] * smlv * factor
    dias_sln, ibc_sln = _ibc_sln_del_periodo(ctx, smlv)
    if dias_sln:
        ctx.bases["ibc_sln"] = str(ibc_sln)
        ibc = base + ibc_sln
    else:
        ibc = base
        if ibc < tope_min:
            ibc = tope_min
            ctx.ibc_tope_min = tope_min
    if ibc > tope_max:
        ibc = tope_max
        ctx.ibc_tope_max = tope_max
    ctx.ibc_empleado = ibc
    return ctx


_CORTES_FSP = (
    Decimal("4"),
    Decimal("16"),
    Decimal("17"),
    Decimal("18"),
    Decimal("19"),
    Decimal("20"),
)


def _indice_fsp_cerrado(ratio: Decimal) -> int | None:
    """
    4 inclusive hasta 16 exclusive; de ahí cada entero cierra por arriba.
    """
    if ratio < _CORTES_FSP[0]:
        return None
    topes = (
        (_CORTES_FSP[1], 0, False),
        (_CORTES_FSP[2], 1, True),
        (_CORTES_FSP[3], 2, True),
        (_CORTES_FSP[4], 3, True),
        (_CORTES_FSP[5], 4, True),
    )
    for tope, indice, cerrado in topes:
        if ratio < tope or (cerrado and ratio == tope):
            return indice
    return 5


def _rango_fsp(rangos, ratio: Decimal):
    """Intervalos cerrados de la tabla legal.

    Otra tabla sigue el corte >=.
    """
    ordenados = sorted(rangos, key=lambda rango: Decimal(rango.cant_smmlv))
    cortes = tuple(Decimal(rango.cant_smmlv) for rango in ordenados)
    if cortes != _CORTES_FSP:
        aplicable = None
        for rango in ordenados:
            if ratio >= Decimal(rango.cant_smmlv):
                aplicable = rango
        return aplicable
    indice = _indice_fsp_cerrado(ratio)
    if indice is None:
        return None
    return ordenados[indice]


def deducciones_ss(  # pylint: disable=too-many-locals
    ctx: ContextoLiquidacion,
) -> ContextoLiquidacion:
    codigo_cotizante = ctx.contrato.tipo_cotizante.codigo
    if codigo_cotizante in (CODIGO_TIEMPO_PARCIAL, CODIGO_ESTUDIANTE_RIESGO):
        ctx.bases["aportes"] = {}
        return ctx
    subtipo = (
        ctx.contrato.sub_tipo_cotizante.codigo
        if ctx.contrato.sub_tipo_cotizante_id
        else None
    )
    aportes: dict[str, str] = {}
    pensionado = subtipo == CODIGO_SUBTIPO_PENSIONADO
    if codigo_cotizante not in CODIGOS_APRENDIZ:
        if pensionado:
            pct_salud = _pct_salud_pensionado(ctx)
        else:
            pct_salud = ctx.valores_ley["PCT_SALUD_EMPLEADO"] / Decimal("100")
        salud = ctx.ibc_empleado * pct_salud
        ctx.emitir("SALUD_EMP", salud)
        aportes["salud_empleado"] = str(salud)
    aprendiz = codigo_cotizante in CODIGOS_APRENDIZ
    if not pensionado and not aprendiz:
        pct_pension = ctx.valores_ley["PCT_PENSION_EMPLEADO"] / Decimal("100")
        pension = ctx.ibc_empleado * pct_pension
        ctx.emitir("PENSION_EMP", pension)
        aportes["pension_empleado"] = str(pension)

    smlv = ctx.valores_ley["SMLV"]
    if smlv > 0 and not pensionado and not aprendiz:
        ratio = _ibc_mensual(ctx) / smlv
        if ratio >= FSP_UMBRAL_SMMLV:
            rangos = TablaRangoSelector.rangos("FSP", ctx.fecha_fin)
            if rangos:
                aplicable = _rango_fsp(rangos, ratio)
                if aplicable is not None:
                    pct = Decimal(aplicable.porcentaje) / Decimal("100")
                    fsp = ctx.ibc_empleado * pct
                    ctx.emitir("FSP", fsp)
                    aportes["fsp"] = str(fsp)
                    aportes["fsp_porcentaje"] = str(aplicable.porcentaje)
            else:
                raise NominaValorLeyFaltanteError("FSP", ctx.fecha_fin)
    ctx.bases["aportes"] = aportes
    return ctx


def _ibc_mensual(ctx: ContextoLiquidacion) -> Decimal:
    """IBC de un mes completo.

    El integral aporta el 70 % del salario.
    """
    salario = ctx.salario_mensual
    if ctx.contrato.tipo_salario == TipoSalarioChoices.INTEGRAL:
        return salario * ctx.valores_ley["PCT_INTEGRAL_IBC"] / Decimal("100")
    return salario


def _empleado_exonerado(ctx: ContextoLiquidacion) -> bool:
    if not ctx.exoneracion_114_1:
        return False
    smlv = ctx.valores_ley["SMLV"]
    return ctx.salario_mensual < (UMBRAL_EXONERACION_SMMLV * smlv)


def _pct_salud_pensionado(ctx: ContextoLiquidacion) -> Decimal:
    """Menor tramo cuyo tope en SMMLV cubre el IBC.

    Sin tabla, la tarifa ordinaria.
    """
    ordinaria = ctx.valores_ley["PCT_SALUD_EMPLEADO"] / Decimal("100")
    smlv = ctx.valores_ley["SMLV"]
    if smlv <= 0:
        return ordinaria
    if ctx.dias_netos:
        mensual = ctx.ibc_empleado / ctx.dias_netos * DIAS_BASE_MENSUAL
    else:
        mensual = ctx.ibc_empleado
    ratio = mensual / smlv
    rangos = TablaRangoSelector.rangos("SALUD_PENSIONADO", ctx.fecha_fin)
    for rango in rangos:
        if ratio <= Decimal(rango.cant_smmlv):
            return Decimal(rango.porcentaje) / Decimal("100")
    if rangos:
        return Decimal(rangos[-1].porcentaje) / Decimal("100")
    return ordinaria


def _costo_tiempo_parcial(ctx: ContextoLiquidacion, riesgo) -> ContextoLiquidacion:
    """Pensión y caja sobre el tramo.

    ARL sobre un SMMLV. Sin salud ni parafiscales.
    """
    banda = ctx.ibc_empleado
    smlv = ctx.valores_ley["SMLV"]
    pct_pension = (
        ctx.valores_ley["PCT_PENSION_EMPLEADO"]
        + ctx.valores_ley["PCT_PENSION_EMPLEADOR"]
    )
    ctx.bases["exonerado"] = False
    ctx.emitir_costo("PENSION_PAT", banda * pct_pension / Decimal("100"))
    ctx.emitir_costo("CCF", banda * ctx.valores_ley["PCT_CCF"] / Decimal("100"))
    ctx.emitir_costo("ARL", smlv * Decimal(riesgo.porcentaje) / Decimal("100"))
    ctx.emitir_costo("SALUD_PAT", Decimal("0"))
    ctx.emitir_costo("SENA", Decimal("0"))
    ctx.emitir_costo("ICBF", Decimal("0"))
    return ctx


def _costo_estudiante(ctx: ContextoLiquidacion, riesgo) -> ContextoLiquidacion:
    """Solo ARL sobre un SMMLV.

    Sin salud, pensión, caja ni parafiscales.
    """
    smlv = ctx.valores_ley["SMLV"]
    ctx.bases["exonerado"] = False
    ctx.emitir_costo("ARL", smlv * Decimal(riesgo.porcentaje) / Decimal("100"))
    ctx.emitir_costo("SALUD_PAT", Decimal("0"))
    ctx.emitir_costo("PENSION_PAT", Decimal("0"))
    ctx.emitir_costo("CCF", Decimal("0"))
    ctx.emitir_costo("SENA", Decimal("0"))
    ctx.emitir_costo("ICBF", Decimal("0"))
    return ctx


def costo_empleador(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    if ctx.contrato.riesgo_arl_id is None:
        raise NominaNoListoError(["riesgo ARL"])
    riesgo = ctx.contrato.riesgo_arl
    if riesgo is None or riesgo.porcentaje is None:
        raise NominaNoListoError(["riesgo ARL"])
    codigo_cotizante = ctx.contrato.tipo_cotizante.codigo
    if codigo_cotizante == CODIGO_TIEMPO_PARCIAL:
        return _costo_tiempo_parcial(ctx, riesgo)
    if codigo_cotizante == CODIGO_ESTUDIANTE_RIESGO:
        return _costo_estudiante(ctx, riesgo)

    exonerado = _empleado_exonerado(ctx)
    ctx.bases["exonerado"] = exonerado
    ibc = ctx.ibc_empleado
    ceros = {"SALUD_PAT", "SENA", "ICBF"} if exonerado else set()
    if codigo_cotizante == CODIGO_APRENDIZ_LECTIVA:
        ceros.discard("SALUD_PAT")
    subtipo = (
        ctx.contrato.sub_tipo_cotizante.codigo
        if ctx.contrato.sub_tipo_cotizante_id
        else None
    )
    if subtipo == CODIGO_SUBTIPO_PENSIONADO:
        ceros |= {"SALUD_PAT", "PENSION_PAT"}
    tasas = {
        "SALUD_PAT": ctx.valores_ley["PCT_SALUD_EMPLEADOR"],
        "PENSION_PAT": ctx.valores_ley["PCT_PENSION_EMPLEADOR"],
        "SENA": ctx.valores_ley["PCT_SENA"],
        "ICBF": ctx.valores_ley["PCT_ICBF"],
        "CCF": ctx.valores_ley["PCT_CCF"],
    }
    for codigo, porcentaje in tasas.items():
        valor = Decimal("0")
        if codigo not in ceros:
            valor = ibc * porcentaje / Decimal("100")
        ctx.emitir_costo(codigo, valor)
    arl = ibc * Decimal(riesgo.porcentaje) / Decimal("100")
    ctx.emitir_costo("ARL", arl)
    return ctx


def deducciones_novedades(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    from ewoa.nomina.services.deducciones_service import DeduccionService

    DeduccionService.aplicar(ctx)
    devengos, deducciones = neto_de_lineas(ctx.lineas)
    disponible = devengos - deducciones
    if disponible < 0:
        disponible = Decimal("0")
    faltante = Decimal("0")
    origen = None
    for nov in ctx.novedades:
        c = nov.concepto
        if c.tipo != NominaConcepto.Tipo.DEDUCCION:
            continue
        if _novedad_ya_pagada(ctx, nov):
            continue
        monto = nov.valor_resuelto or Decimal("0")
        if monto == 0:
            continue
        tomar = monto if monto <= disponible else disponible
        if tomar > 0:
            ctx.emitir_concepto(
                c,
                tomar,
                es_novedad=True,
                cantidad=nov.cantidad,
                novedad_id=nov.novedad_id,
            )
            disponible -= tomar
        resto = monto - tomar
        if resto > 0:
            faltante += resto
            if origen is None:
                origen = nov.novedad_id
    ctx.bases["faltante_deduccion"] = str(faltante)
    ctx.bases["subsanar_origen"] = origen
    return ctx


def _suma_devengos_marca(ctx: ContextoLiquidacion, marca: str) -> Decimal:
    total = Decimal("0")
    for linea in ctx.lineas:
        concepto = linea.concepto
        if concepto.clase != NominaConcepto.Clase.EMPLEADO:
            continue
        if concepto.tipo != NominaConcepto.Tipo.DEVENGO:
            continue
        if not getattr(concepto, marca):
            continue
        total += linea.valor
    return total


def montos_de_provision(ctx: ContextoLiquidacion) -> dict[str, Decimal]:
    integral = ctx.contrato.tipo_salario == TipoSalarioChoices.INTEGRAL
    base_cesantias = _suma_devengos_marca(ctx, "afecta_cesantias")
    base_prima = _suma_devengos_marca(ctx, "afecta_prima")
    base_vacaciones = _suma_devengos_marca(ctx, "afecta_vacaciones")
    cesantias = Decimal("0")
    intereses = Decimal("0")
    prima = Decimal("0")
    if not integral:
        cesantias = base_cesantias * ctx.valores_ley["PCT_CESANTIAS"] / Decimal("100")
        intereses = (
            base_cesantias * ctx.valores_ley["PCT_INT_CESANTIAS"] / Decimal("100")
        )
        prima = base_prima * ctx.valores_ley["PCT_PRIMA"] / Decimal("100")
    vacaciones = base_vacaciones * ctx.valores_ley["PCT_VACACIONES"] / Decimal("100")
    return {
        "CESANTIAS": cesantias,
        "INT_CESANTIAS": intereses,
        "PRIMA": prima,
        "VACACIONES_PROV": vacaciones,
    }


def causar_provisiones(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    montos = montos_de_provision(ctx)
    ctx.bases["provisiones"] = {codigo: str(valor) for codigo, valor in montos.items()}
    for codigo, valor in montos.items():
        if valor > 0:
            ctx.emitir_costo(codigo, valor)
    return ctx


def _base_retencion(ctx: ContextoLiquidacion) -> Decimal:
    base = Decimal("0")
    for linea in ctx.lineas:
        concepto = linea.concepto
        if concepto.clase != NominaConcepto.Clase.EMPLEADO:
            continue
        if concepto.tipo != NominaConcepto.Tipo.DEVENGO:
            continue
        if not concepto.salarial or concepto.codigo == "AUX_TRANSPORTE":
            continue
        base += linea.valor
    for linea in ctx.lineas:
        if linea.concepto.codigo in {"SALUD_EMP", "PENSION_EMP", "FSP"}:
            base -= linea.valor
    if base < 0:
        return Decimal("0")
    return base


def _impuesto_marginal(base_uvt: Decimal, rangos) -> Decimal:
    ordenados = sorted(rangos, key=lambda rango: Decimal(rango.cant_smmlv))
    impuesto = Decimal("0")
    for indice, rango in enumerate(ordenados):
        inicio = Decimal(rango.cant_smmlv)
        if base_uvt <= inicio:
            break
        if indice + 1 < len(ordenados):
            fin = Decimal(ordenados[indice + 1].cant_smmlv)
        else:
            fin = base_uvt
        tramo = min(base_uvt, fin) - inicio
        if tramo <= 0:
            continue
        tasa = Decimal(rango.porcentaje) / Decimal("100")
        impuesto += tramo * tasa
    return impuesto


def _tope_tasa_positiva(rangos) -> Decimal | None:
    ordenados = sorted(rangos, key=lambda rango: Decimal(rango.cant_smmlv))
    for rango in ordenados:
        if Decimal(rango.porcentaje) > 0:
            return Decimal(rango.cant_smmlv)
    return None


def _en_tramo_exento(base: Decimal, tope_uvt: Decimal, uvt: Decimal) -> bool:
    return base <= tope_uvt * uvt


def _retencion_quincena_anterior(
    ctx: ContextoLiquidacion,
) -> tuple[Decimal, Decimal]:
    """
    Base y RETEFUENTE ya liquidados en la primera quincena del mes.
    """
    periodos = ctx.contrato.tipo_nomina.numero_periodos_mes
    if periodos != 2 or ctx.fecha_inicio.day <= 15:
        return Decimal("0"), Decimal("0")
    otro = (
        NominaDetalle.objects.filter(
            empleado_id=ctx.empleado.pk,
            estado=EstadoNominaChoices.LIQUIDADA,
            encabezado__tipo_nomina_id=ctx.encabezado.tipo_nomina_id,
            encabezado__fecha_fin__year=ctx.fecha_fin.year,
            encabezado__fecha_fin__month=ctx.fecha_fin.month,
            encabezado__fecha_inicio__lt=ctx.fecha_inicio,
        )
        .exclude(pk=ctx.detalle.pk)
        .order_by("-encabezado__fecha_inicio")
        .first()
    )
    if otro is None:
        return Decimal("0"), Decimal("0")
    bases = otro.bases_liquidacion or {}
    anterior = Decimal(str(bases.get("retencion_base") or 0))
    fila = otro.conceptos_calculados.filter(codigo="RETEFUENTE").first()
    ya = Decimal(fila.valor) if fila is not None else Decimal("0")
    return anterior, ya


def retencion_fuente(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    base = _base_retencion(ctx)
    ctx.bases["retencion_base"] = str(base)
    anterior, ya = _retencion_quincena_anterior(ctx)
    base_mes = base + anterior
    rangos = TablaRangoSelector.rangos("RETENCION", ctx.fecha_fin)
    uvt = UvtService.obtener_valor_por_anio(ctx.fecha_fin.year)
    ctx.uvt = uvt
    ctx.bases["uvt"] = str(uvt) if uvt is not None else None
    if not rangos:
        if base_mes > 0:
            raise NominaValidationError(
                "No hay tabla de retención.",
                field="retencion",
                solution=(
                    "Registre la tabla de retención en la fuente "
                    f"(art. 383) vigente para {ctx.fecha_fin.year}."
                ),
            )
        return ctx
    tope = _tope_tasa_positiva(rangos)
    if tope is None or base_mes <= 0:
        return ctx
    if uvt is None or uvt <= 0:
        uvt_tramo = UVT_TOPE_EXENTO_POR_ANIO.get(ctx.fecha_fin.year)
        if uvt_tramo is not None and _en_tramo_exento(base_mes, tope, uvt_tramo):
            return ctx
        raise NominaValidationError(
            f"No hay UVT para {ctx.fecha_fin.year}.",
            field="uvt",
            solution=f"Registre la UVT de {ctx.fecha_fin.year}.",
        )
    impuesto = _impuesto_marginal(base_mes / uvt, rangos) * uvt
    valor = impuesto.quantize(Decimal("1"), rounding=ROUND_HALF_UP) - ya
    if valor > 0:
        ctx.emitir("RETEFUENTE", valor)
    return ctx


def calcular_neto(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    devengos, deducciones = neto_de_lineas(ctx.lineas)
    ctx.neto = devengos - deducciones
    faltante = Decimal(ctx.bases.get("faltante_deduccion") or "0")
    corto = -ctx.neto if ctx.neto < 0 else Decimal("0")
    ctx.bases["subsanar_monto"] = str(faltante + corto)
    return ctx


def persistir(ctx: ContextoLiquidacion) -> ContextoLiquidacion:
    ctx.bases.update(
        {
            "exoneracion_114_1": ctx.exoneracion_114_1,
            "exonerado": bool(ctx.bases.get("exonerado")),
            "salario_integral": ctx.contrato.tipo_salario
            == TipoSalarioChoices.INTEGRAL,
            "modalidad_remoto": ctx.contrato.modalidad_remoto,
            "tipo_nomina": ctx.contrato.tipo_nomina.descripcion,
            "numero_periodos_mes": ctx.contrato.tipo_nomina.numero_periodos_mes,
            "ibc_tope_min": str(ctx.ibc_tope_min) if ctx.ibc_tope_min else None,
            "ibc_tope_max": str(ctx.ibc_tope_max) if ctx.ibc_tope_max else None,
            "auxilio": str(ctx.auxilio),
            "version_motor": VERSION_MOTOR,
        }
    )
    ctx.detalle.dias_netos = ctx.dias_netos
    ctx.detalle.salario_base_periodo = ctx.salario_base_periodo
    ctx.detalle.devengado_salarial = ctx.devengado_salarial
    ctx.detalle.ibc_empleado = ctx.ibc_empleado
    ctx.detalle.ibc_empleador = ctx.ibc_empleado
    ctx.detalle.neto = ctx.neto
    ctx.detalle.bases_liquidacion = ctx.bases
    ctx.detalle.error_liquidacion = None
    ctx.detalle.estado = EstadoNominaChoices.LIQUIDADA
    ctx.detalle.centro_costo_id = ctx.contrato.centro_costo_id
    ctx.detalle.save()

    NominaConceptoCalculado.objects.filter(detalle=ctx.detalle).delete()
    for linea in ctx.lineas:
        concepto = linea.concepto
        nombre = linea.nombre or concepto.nombre
        NominaConceptoCalculado.objects.create(
            detalle=ctx.detalle,
            concepto=concepto,
            codigo=concepto.codigo,
            nombre=nombre,
            descripcion=linea.nombre or concepto.descripcion or "",
            tipo=linea.tipo_linea or concepto.tipo,
            clase=linea.clase_linea or concepto.clase,
            valor=linea.valor,
            salarial=concepto.salarial,
            afecta_ibc=concepto.afecta_ibc,
            afecta_cesantias=concepto.afecta_cesantias,
            afecta_prima=concepto.afecta_prima,
            afecta_vacaciones=concepto.afecta_vacaciones,
            es_novedad=linea.es_novedad,
            cantidad=linea.cantidad,
            novedad_id=linea.novedad_id,
            excluir_plano_banco=linea.excluir_plano_banco,
        )
    from ewoa.nomina.services.provision_service import ProvisionService
    from ewoa.nomina.services.subsanar_service import sincronizar

    sincronizar(ctx)

    ProvisionService.registrar_causacion(ctx)
    return ctx
