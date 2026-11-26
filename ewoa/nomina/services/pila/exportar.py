"""
Arma los archivos tipo 1 y tipo 2 a partir de una planilla liquidada.
"""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Sum

from ewoa.core.middleware import get_current_empresa
from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import (
    EstadoPilaChoices,
    NominaConceptoCalculado,
    NominaDetalle,
    PilaDetalle,
    PilaPlanilla,
    ValorLey,
)
from ewoa.nomina.services.motor.constantes import (
    CODIGO_APRENDIZ_LECTIVA,
    CODIGO_APRENDIZ_PRODUCTIVA,
    CODIGO_ESTUDIANTE_RIESGO,
    CODIGO_TIEMPO_PARCIAL,
    CODIGOS_COSTO_EMPLEADOR,
)
from ewoa.nomina.services.motor.salario import salario_vigente
from ewoa.nomina.services.motor.selector import ValorLeySelector
from ewoa.nomina.services.pila.archivo import (
    DatosAportante,
    LineaCotizante,
    PlanillaArchivo,
    armar_archivo_tipo1,
    armar_archivo_tipo2,
    validar_archivo_tipo2,
)
from ewoa.nomina.services.pila.generador import periodo_del_mes
from ewoa.nomina.services.pila.redondeo import redondear_aporte, redondear_ibc

CERO = Decimal("0")


def _base_minima(tarifas: dict[str, Decimal]) -> Decimal:
    return redondear_ibc(tarifas["smlv"], 30, tarifas["smlv"])


def _sin_salud(tipo: str) -> bool:
    return tipo in (CODIGO_TIEMPO_PARCIAL, CODIGO_ESTUDIANTE_RIESGO)


def _sin_pension(tipo: str) -> bool:
    return tipo == CODIGO_ESTUDIANTE_RIESGO


def _ibc_arl(tipo: str, ibc: Decimal, tarifas: dict[str, Decimal]) -> Decimal:
    if tipo in (CODIGO_TIEMPO_PARCIAL, CODIGO_ESTUDIANTE_RIESGO):
        return _base_minima(tarifas)
    return ibc


def _ibc_general(tipo: str, ibc: Decimal, tarifas: dict[str, Decimal]) -> Decimal:
    if tipo == CODIGO_ESTUDIANTE_RIESGO:
        return _base_minima(tarifas)
    return ibc


TIPO_SALARIO = {"Fijo": "F", "Variable": "V", "Integral": "X"}
_DOC_PILA = {
    "13": "CC",
    "22": "CE",
    "12": "TI",
    "41": "PA",
    "46": "CD",
    "47": "PE",
    "48": "PT",
    "CC": "CC",
    "CE": "CE",
    "TI": "TI",
    "PA": "PA",
    "CD": "CD",
    "SC": "SC",
    "PE": "PE",
    "PT": "PT",
}


def tipo_documento_pila(codigo: str) -> str:
    texto = (codigo or "").strip().upper()
    if texto in _DOC_PILA:
        return _DOC_PILA[texto]
    if len(texto) == 2 and texto.isalpha():
        return texto
    return "CC"


CODIGOS_SNAPSHOT = (
    "SALUD_EMP",
    "PENSION_EMP",
    *CODIGOS_COSTO_EMPLEADOR,
)


def partir_nit(nit: str) -> tuple[str, str]:
    texto = (nit or "").strip().replace(".", "")
    if "-" in texto:
        base, digito = texto.split("-", 1)
        return base.strip(), (digito.strip()[:1] or "0")
    if len(texto) > 1:
        return texto[:-1], texto[-1]
    return texto, "0"


def _codigo(entidad, largo: int = 6) -> str:
    if entidad is None:
        return ""
    return (entidad.codigo_pila or "")[:largo]


def _parte_fsp(fsp: Decimal, ibc: Decimal) -> tuple[Decimal, Decimal]:
    """0,5 % del IBC es solidaridad; el resto del FSP guardado es subsistencia."""
    if fsp <= 0:
        return CERO, CERO
    solidaridad = redondear_aporte(Decimal(ibc) * Decimal("0.005"))
    if solidaridad > fsp:
        solidaridad = redondear_aporte(fsp)
    subsistencia = redondear_aporte(Decimal(fsp) - solidaridad)
    if subsistencia < 0:
        subsistencia = CERO
    return solidaridad, subsistencia


def _dane(contrato) -> tuple[str, str]:
    if contrato is None or contrato.ciudad_laboral_id is None:
        return "", ""
    codigo = contrato.ciudad_laboral.codigo_dane or ""
    if len(codigo) >= 5:
        return codigo[:2], codigo[2:5]
    return codigo[:2], ""


class ExportadorPila:
    @classmethod
    def archivos(cls, planilla: PilaPlanilla) -> tuple[str, str]:
        if planilla.estado != EstadoPilaChoices.LIQUIDADA:
            raise NominaValidationError(
                "Descargue el archivo cuando la planilla esté liquidada",
                field="estado",
            )
        empresa = get_current_empresa()
        if empresa is None:
            raise NominaValidationError(
                "No hay empresa activa para el archivo del aportante",
                field="empresa",
            )
        nit, digito = partir_nit(empresa.nit)
        tipo_persona = getattr(empresa, "tipo_persona", "") or ""
        aportante = DatosAportante(
            razon_social=empresa.razon_social,
            nit=nit,
            digito=digito,
            tipo_persona="N" if str(tipo_persona).lower().startswith("n") else "J",
            direccion=getattr(empresa, "direccion", "") or "",
        )
        cotizantes = planilla.detalles.filter(es_linea_base=True).count()
        aportante.clase_aportante = "A" if cotizantes >= 200 else "B"
        plan = cls._planilla(planilla, aportante)
        try:
            tipo1 = armar_archivo_tipo1(aportante)
            tipo2 = armar_archivo_tipo2(plan)
        except ValueError as exc:
            raise NominaValidationError(str(exc), field="archivo") from exc
        errores = validar_archivo_tipo2(tipo2)
        if errores:
            raise NominaValidationError(" ".join(errores), field="archivo")
        return tipo1, tipo2

    @classmethod
    def _planilla(
        cls, planilla: PilaPlanilla, aportante: DatosAportante
    ) -> PlanillaArchivo:
        _, fin = periodo_del_mes(planilla.anio, planilla.mes)
        tarifas = cls._tarifas(fin)
        lineas = [
            cls._linea(detalle, tarifas)
            for detalle in planilla.detalles.select_related(
                "empleado__tipo_identificacion",
                "contrato__tipo_cotizante",
                "contrato__sub_tipo_cotizante",
                "contrato__entidad_eps",
                "contrato__entidad_afp",
                "contrato__entidad_ccf",
                "contrato__riesgo_arl",
                "contrato__ciudad_laboral",
            ).order_by("secuencia", "id")
        ]
        return PlanillaArchivo(
            anio=planilla.anio,
            mes=planilla.mes,
            aportante=aportante,
            lineas=lineas,
            tipo=planilla.tipo_planilla or "E",
        )

    @staticmethod
    def _tarifas(fecha) -> dict[str, Decimal]:
        codigo = ValorLey.Codigo
        return {
            "pension_empleado": ValorLeySelector.vigente(
                codigo.PCT_PENSION_EMPLEADO, fecha
            ),
            "pension_empleador": ValorLeySelector.vigente(
                codigo.PCT_PENSION_EMPLEADOR, fecha
            ),
            "salud_empleado": ValorLeySelector.vigente(
                codigo.PCT_SALUD_EMPLEADO, fecha
            ),
            "salud_empleador": ValorLeySelector.vigente(
                codigo.PCT_SALUD_EMPLEADOR, fecha
            ),
            "ccf": ValorLeySelector.vigente(codigo.PCT_CCF, fecha),
            "sena": ValorLeySelector.vigente(codigo.PCT_SENA, fecha),
            "icbf": ValorLeySelector.vigente(codigo.PCT_ICBF, fecha),
            "smlv": ValorLeySelector.vigente(codigo.SMLV, fecha),
        }

    @classmethod
    def _snapshot(cls, detalle: PilaDetalle) -> tuple[dict[str, Decimal], bool]:
        planilla = detalle.planilla
        nominas = planilla.nominas.all()
        totales = dict.fromkeys(CODIGOS_SNAPSHOT, CERO)
        filas = NominaConceptoCalculado.objects.filter(
            detalle__encabezado__in=nominas,
            detalle__empleado_id=detalle.empleado_id,
            codigo__in=CODIGOS_SNAPSHOT,
        )
        hay_empleador = False
        for fila in filas:
            totales[fila.codigo] += Decimal(fila.valor)
            if fila.codigo == "SALUD_PAT":
                hay_empleador = True
        if detalle.es_linea_base and not hay_empleador:
            raise NominaValidationError(
                "La nómina liquidada no tiene costo empleador. "
                "Reliquide el mes antes de descargar la PILA.",
                field="archivo",
            )
        return totales, cls._exonerado(detalle)

    @staticmethod
    def _factor_base(detalle: PilaDetalle) -> Decimal:
        """Parte del snapshot que sigue en la línea base tras vacaciones o LR."""
        if not detalle.es_linea_base:
            return Decimal("1")
        dias_snap = int(Decimal(detalle.dias_netos or 0))
        if dias_snap <= 0:
            return Decimal("1")
        dias_vac = (
            PilaDetalle.objects.filter(
                planilla_id=detalle.planilla_id,
                empleado_id=detalle.empleado_id,
                es_linea_base=False,
            )
            .exclude(marca_vac_lr="")
            .aggregate(total=Sum("dias_pension"))["total"]
            or 0
        )
        resto = dias_snap - int(dias_vac)
        if resto <= 0:
            return CERO
        if resto >= dias_snap:
            return Decimal("1")
        return Decimal(resto) / Decimal(dias_snap)

    @staticmethod
    def _totales_tarifa(
        detalle: PilaDetalle,
        tarifas: dict[str, Decimal],
        exonerado: bool,
    ) -> dict[str, Decimal]:
        ibc = Decimal(detalle.ibc_calculado)
        cien = Decimal("100")

        def parte(clave: str) -> Decimal:
            return ibc * Decimal(tarifas.get(clave) or 0) / cien

        arl = CERO
        contrato = detalle.contrato
        if contrato is not None and contrato.riesgo_arl_id:
            arl = ibc * Decimal(contrato.riesgo_arl.porcentaje) / cien
        return {
            "SALUD_EMP": parte("salud_empleado"),
            "SALUD_PAT": parte("salud_empleador"),
            "PENSION_EMP": parte("pension_empleado"),
            "PENSION_PAT": parte("pension_empleador"),
            "CCF": parte("ccf"),
            "SENA": CERO if exonerado else parte("sena"),
            "ICBF": CERO if exonerado else parte("icbf"),
            "ARL": arl,
        }

    @classmethod
    def _totales_linea(
        cls, detalle: PilaDetalle, tarifas: dict[str, Decimal]
    ) -> tuple[dict[str, Decimal], bool]:
        if detalle.es_linea_base:
            totales, exonerado = cls._snapshot(detalle)
            factor = cls._factor_base(detalle)
            if factor != 1:
                totales = {codigo: valor * factor for codigo, valor in totales.items()}
            return totales, exonerado
        exonerado = cls._exonerado(detalle)
        if not detalle.marca_vac_lr or detalle.ibc_calculado <= 0:
            return dict.fromkeys(CODIGOS_SNAPSHOT, CERO), exonerado
        return cls._totales_tarifa(detalle, tarifas, exonerado), exonerado

    @staticmethod
    def _exonerado(detalle: PilaDetalle) -> bool:
        return NominaDetalle.objects.filter(
            encabezado__in=detalle.planilla.nominas.all(),
            empleado_id=detalle.empleado_id,
            bases_liquidacion__exonerado=True,
        ).exists()

    @staticmethod
    def _aportes(
        totales: dict[str, Decimal],
        tarifas: dict[str, Decimal],
        contrato,
    ) -> dict[str, Decimal]:
        pension = redondear_aporte(totales["PENSION_EMP"] + totales["PENSION_PAT"])
        salud = redondear_aporte(totales["SALUD_EMP"] + totales["SALUD_PAT"])
        arl_monto = redondear_aporte(totales["ARL"])
        ccf = redondear_aporte(totales["CCF"])
        sena = redondear_aporte(totales["SENA"])
        icbf = redondear_aporte(totales["ICBF"])
        tarifa_pension = CERO
        if totales["PENSION_EMP"] > 0:
            tarifa_pension += tarifas["pension_empleado"]
        if totales["PENSION_PAT"] > 0:
            tarifa_pension += tarifas["pension_empleador"]
        tarifa_salud = CERO
        if totales["SALUD_EMP"] > 0:
            tarifa_salud += tarifas["salud_empleado"]
        if totales["SALUD_PAT"] > 0:
            tarifa_salud += tarifas["salud_empleador"]
        tarifa_arl = CERO
        if arl_monto > 0 and contrato is not None and contrato.riesgo_arl_id:
            tarifa_arl = Decimal(contrato.riesgo_arl.porcentaje)
        if (
            contrato is not None
            and (contrato.tipo_cotizante.codigo or "") == CODIGO_TIEMPO_PARCIAL
            and pension > 0
        ):
            tarifa_pension = (
                tarifas["pension_empleado"] + tarifas["pension_empleador"]
            )
            tarifa_salud = CERO
        return {
            "pension": pension,
            "salud": salud,
            "arl": arl_monto,
            "ccf": ccf,
            "sena": sena,
            "icbf": icbf,
            "tarifa_pension": tarifa_pension,
            "tarifa_salud": tarifa_salud,
            "tarifa_arl": tarifa_arl,
            "tarifa_ccf": tarifas["ccf"] if ccf > 0 else CERO,
            "tarifa_sena": tarifas["sena"] if sena > 0 else CERO,
            "tarifa_icbf": tarifas["icbf"] if icbf > 0 else CERO,
        }

    @classmethod
    def _linea(  # pylint: disable=too-many-locals
        cls, detalle: PilaDetalle, tarifas: dict[str, Decimal]
    ) -> LineaCotizante:
        contrato = detalle.contrato
        empleado = detalle.empleado
        tipo_doc = "CC"
        if empleado.tipo_identificacion_id:
            tipo_doc = tipo_documento_pila(
                empleado.tipo_identificacion.codigo_dian or ""
            )
        depto, municipio = _dane(contrato)
        dias = detalle.dias_pension
        ibc = redondear_ibc(
            detalle.ibc_calculado,
            dias,
            tarifas["smlv"],
            permitir_inferior=not detalle.es_linea_base,
        )
        totales, exonerado = cls._totales_linea(detalle, tarifas)
        aportes = cls._aportes(totales, tarifas, contrato)
        solidaridad, subsistencia = _parte_fsp(detalle.fsp, ibc)
        subtipo = "0"
        tipo_cot = "01"
        salario = CERO
        tipo_salario = "F"
        if contrato is not None:
            tipo_cot = contrato.tipo_cotizante.codigo or "01"
            if tipo_cot == CODIGO_APRENDIZ_LECTIVA:
                tipo_cot = CODIGO_APRENDIZ_PRODUCTIVA
            if contrato.sub_tipo_cotizante_id:
                subtipo = contrato.sub_tipo_cotizante.codigo or "0"
            if detalle.es_linea_base:
                _, fin_mes = periodo_del_mes(
                    detalle.planilla.anio, detalle.planilla.mes
                )
                salario = salario_vigente(contrato, fin_mes)
            tipo_salario = TIPO_SALARIO.get(contrato.tipo_salario, "F")
        return LineaCotizante(
            secuencia=detalle.secuencia,
            tipo_documento=tipo_doc,
            identificacion=empleado.identificacion,
            tipo_cotizante=tipo_cot,
            subtipo_cotizante=subtipo,
            departamento=depto,
            municipio=municipio,
            apellido1=empleado.apellido1,
            apellido2=empleado.apellido2,
            nombre1=empleado.nombre1,
            nombre2=empleado.nombre2,
            ingreso=detalle.novedad_ing,
            retiro=detalle.novedad_ret,
            incapacidad=detalle.novedad_ige,
            licencia_maternidad=detalle.novedad_lma,
            dias_irp=detalle.dias_pension if detalle.novedad_irl else 0,
            sln=detalle.novedad_sln,
            variacion_salario=detalle.novedad_vst,
            vacaciones=detalle.novedad_vac,
            marca_vac_lr=detalle.marca_vac_lr,
            codigo_afp=_codigo(getattr(contrato, "entidad_afp", None)),
            codigo_eps=_codigo(getattr(contrato, "entidad_eps", None)),
            codigo_ccf=_codigo(getattr(contrato, "entidad_ccf", None)),
            dias_pension=detalle.dias_pension,
            dias_salud=detalle.dias_salud,
            dias_riesgos=detalle.dias_riesgos,
            dias_ccf=detalle.dias_ccf,
            salario_basico=salario,
            tipo_salario=tipo_salario,
            ibc=_ibc_general(tipo_cot, ibc, tarifas),
            ibc_pension=CERO if _sin_pension(tipo_cot) else ibc,
            ibc_salud=CERO if _sin_salud(tipo_cot) else ibc,
            ibc_arl=_ibc_arl(tipo_cot, ibc, tarifas),
            ibc_ccf=CERO if tipo_cot == CODIGO_ESTUDIANTE_RIESGO else ibc,
            tarifa_pension=aportes["tarifa_pension"],
            cotizacion_pension=aportes["pension"],
            tarifa_salud=aportes["tarifa_salud"],
            cotizacion_salud=aportes["salud"],
            tarifa_arl=aportes["tarifa_arl"],
            cotizacion_arl=aportes["arl"],
            tarifa_ccf=aportes["tarifa_ccf"],
            cotizacion_ccf=aportes["ccf"],
            tarifa_sena=aportes["tarifa_sena"],
            cotizacion_sena=aportes["sena"],
            tarifa_icbf=aportes["tarifa_icbf"],
            cotizacion_icbf=aportes["icbf"],
            fsp_solidaridad=solidaridad,
            fsp_subsistencia=subsistencia,
            ibc_parafiscales=(
                CERO if tipo_cot == CODIGO_ESTUDIANTE_RIESGO else ibc
            ),
            exonerado=exonerado,
        )
