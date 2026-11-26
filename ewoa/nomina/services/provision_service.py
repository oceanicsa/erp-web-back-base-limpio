"""Causación mensual y pagos de cesantías, prima y vacaciones."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils.translation import gettext as _

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.nomina.errors.errores_nomina import NominaNotFoundError, NominaValidationError
from ewoa.nomina.models import (
    ContratoEmpleado,
    Empleado,
    EstadoNominaChoices,
    NominaConcepto,
    NominaNovedad,
    ProvisionMovimiento,
    TipoProvisionMovimiento,
)
from ewoa.nomina.services.motor.contexto import ContextoLiquidacion
from ewoa.nomina.services.motor.salario import salario_vigente
from ewoa.nomina.services.pila.exportar import tipo_documento_pila

CERO = Decimal("0")
DOS_DECIMALES = Decimal("0.01")
DIAS_FONDO = Decimal("360")
CODIGOS = ("CESANTIAS", "INT_CESANTIAS", "PRIMA", "VACACIONES_PROV")
_ESTADOS_LIQUIDADOS = (
    EstadoNominaChoices.LIQUIDADA,
    EstadoNominaChoices.LIQUIDADA_PARCIAL,
    EstadoNominaChoices.ENVIADA_DIAN,
)


class ProvisionService:
    @classmethod
    def registrar_causacion(cls, ctx: ContextoLiquidacion) -> None:
        cls._borrar_detalle(ctx.detalle.pk)
        montos = ctx.bases.get("provisiones") or {}
        for codigo in CODIGOS:
            valor = Decimal(str(montos.get(codigo) or 0))
            if valor <= 0:
                continue
            ProvisionMovimiento.objects.create(
                empleado=ctx.empleado,
                codigo=codigo,
                tipo=TipoProvisionMovimiento.CAUSACION,
                anio=ctx.fecha_fin.year,
                mes=ctx.fecha_fin.month,
                valor=valor,
                detalle=ctx.detalle,
            )
        for abono in ctx.bases.get("abonos") or []:
            valor = Decimal(str(abono["valor"]))
            if valor <= 0:
                continue
            ProvisionMovimiento.objects.create(
                empleado=ctx.empleado,
                codigo=abono["codigo"],
                tipo=TipoProvisionMovimiento.PAGO,
                anio=ctx.fecha_fin.year,
                mes=ctx.fecha_fin.month,
                valor=valor,
                detalle=ctx.detalle,
            )

    @staticmethod
    def revertir_encabezado(encabezado) -> None:
        ProvisionMovimiento.objects.filter(detalle__encabezado=encabezado).delete()

    @staticmethod
    def _borrar_detalle(detalle_id: int) -> None:
        ProvisionMovimiento.objects.filter(detalle_id=detalle_id).delete()

    @classmethod
    def registrar_pago(  # pylint: disable=too-many-arguments
        cls,
        *,
        empleado_id: int,
        codigo: str,
        anio: int,
        mes: int,
        valor: Decimal,
    ) -> ProvisionMovimiento:
        if codigo not in CODIGOS:
            raise NominaValidationError(
                "El código de provisión no es válido", field="codigo"
            )
        if not 1 <= mes <= 12:
            raise NominaValidationError("El mes no es válido", field="mes")
        if valor <= 0:
            raise NominaValidationError(
                "El pago debe ser mayor que cero", field="valor"
            )
        if not Empleado.objects.filter(pk=empleado_id).exists():
            raise NominaNotFoundError(
                message="Empleado no encontrado", field="empleado"
            )
        alias = resolve_tenant_db_alias()
        with transaction.atomic(using=alias):
            saldo = cls._saldo(empleado_id, codigo)
            if valor > saldo:
                raise NominaValidationError(
                    _("El pago supera el saldo de la provisión."),
                    field="valor",
                    solution=_("Registre un valor menor o igual al saldo."),
                )
            return ProvisionMovimiento.objects.create(
                empleado_id=empleado_id,
                codigo=codigo,
                tipo=TipoProvisionMovimiento.PAGO,
                anio=anio,
                mes=mes,
                valor=valor,
            )

    @staticmethod
    def _saldo(empleado_id: int, codigo: str) -> Decimal:
        movimientos = ProvisionMovimiento.objects.select_for_update().filter(
            empleado_id=empleado_id,
            codigo=codigo,
        )

        def _suma(tipo: str) -> Decimal:
            total = movimientos.filter(tipo=tipo).aggregate(total=Sum("valor"))["total"]
            return total or CERO

        return _suma(TipoProvisionMovimiento.CAUSACION) - _suma(
            TipoProvisionMovimiento.PAGO
        )

    @staticmethod
    def saldo_libre(
        empleado_id: int, codigo: str, detalle_id: int | None
    ) -> Decimal:
        consulta = ProvisionMovimiento.objects.select_for_update().filter(
            empleado_id=empleado_id,
            codigo=codigo,
        )
        if detalle_id is not None:
            consulta = consulta.exclude(detalle_id=detalle_id)

        def _suma(tipo: str) -> Decimal:
            total = consulta.filter(tipo=tipo).aggregate(total=Sum("valor"))
            return total["total"] or CERO

        return _suma(TipoProvisionMovimiento.CAUSACION) - _suma(
            TipoProvisionMovimiento.PAGO
        )

    @classmethod
    def consultar(cls, empleado_id: int | None = None) -> list[dict]:
        qs = ProvisionMovimiento.objects.select_related("empleado")
        if empleado_id is not None:
            qs = qs.filter(empleado_id=empleado_id)
        personas: dict[int, dict] = {}
        for movimiento in qs.order_by("empleado_id", "anio", "mes", "id"):
            persona = personas.get(movimiento.empleado_id)
            if persona is None:
                persona = {
                    "empleado": movimiento.empleado_id,
                    "empleado_nombre": str(movimiento.empleado),
                    "saldos": {
                        codigo: {"causado": CERO, "pagado": CERO, "saldo": CERO}
                        for codigo in CODIGOS
                    },
                    "pagos": [],
                    "causaciones": [],
                }
                personas[movimiento.empleado_id] = persona
            saldo = persona["saldos"].get(movimiento.codigo)
            if saldo is None:
                continue
            if movimiento.tipo == TipoProvisionMovimiento.CAUSACION:
                saldo["causado"] += movimiento.valor
                persona["causaciones"].append(
                    {
                        "id": movimiento.pk,
                        "codigo": movimiento.codigo,
                        "anio": movimiento.anio,
                        "mes": movimiento.mes,
                        "valor": str(movimiento.valor),
                    }
                )
            else:
                saldo["pagado"] += movimiento.valor
                persona["pagos"].append(
                    {
                        "id": movimiento.pk,
                        "codigo": movimiento.codigo,
                        "anio": movimiento.anio,
                        "mes": movimiento.mes,
                        "valor": str(movimiento.valor),
                    }
                )
            saldo["saldo"] = saldo["causado"] - saldo["pagado"]
        resultado = []
        for persona in personas.values():
            for saldo in persona["saldos"].values():
                saldo["causado"] = str(saldo["causado"])
                saldo["pagado"] = str(saldo["pagado"])
                saldo["saldo"] = str(saldo["saldo"])
            resultado.append(persona)
        return resultado

    @staticmethod
    def sugerir_prima(hoy: date) -> tuple[int, int]:
        mes = hoy.month
        if mes in (6, 7):
            return hoy.year, 1
        if mes == 12:
            return hoy.year, 2
        if mes <= 5:
            return hoy.year - 1, 2
        return hoy.year, 1

    @staticmethod
    def sugerir_cesantias(hoy: date) -> int:
        return hoy.year - 1

    @staticmethod
    def meses_semestre(semestre: int) -> tuple[int, int]:
        if semestre == 1:
            return 1, 6
        if semestre == 2:
            return 7, 12
        raise NominaValidationError(
            _("El semestre debe ser 1 o 2."),
            field="semestre",
        )

    @staticmethod
    def _exigir_codigo(codigo: str) -> None:
        if codigo not in CODIGOS:
            raise NominaValidationError(
                _("El código de provisión no es válido"), field="codigo"
            )

    @classmethod
    def _movimientos(  # pylint: disable=too-many-arguments
        cls,
        codigo: str,
        anio: int,
        mes_desde: int,
        mes_hasta: int,
        empleado_id: int | None,
        *,
        bloquear: bool,
    ):
        consulta = ProvisionMovimiento.objects.select_related("empleado").filter(
            codigo=codigo,
            anio=anio,
            mes__gte=mes_desde,
            mes__lte=mes_hasta,
        )
        if empleado_id is not None:
            consulta = consulta.filter(empleado_id=empleado_id)
        consulta = consulta.order_by("empleado_id", "id")
        if bloquear:
            consulta = consulta.select_for_update(of=("self",))
        return consulta

    @staticmethod
    def _acumular(movimientos) -> list[dict]:
        personas: dict[int, dict] = {}
        for movimiento in movimientos:
            fila = personas.get(movimiento.empleado_id)
            if fila is None:
                fila = {
                    "empleado": movimiento.empleado_id,
                    "empleado_nombre": str(movimiento.empleado),
                    "saldo": CERO,
                }
                personas[movimiento.empleado_id] = fila
            if movimiento.tipo == TipoProvisionMovimiento.CAUSACION:
                fila["saldo"] += movimiento.valor
            else:
                fila["saldo"] -= movimiento.valor
        return [
            {
                "empleado": fila["empleado"],
                "empleado_nombre": fila["empleado_nombre"],
                "saldo": str(fila["saldo"]),
            }
            for fila in personas.values()
            if fila["saldo"] > 0
        ]

    @classmethod
    def saldos_ventana(
        cls,
        codigo: str,
        anio: int,
        mes_desde: int,
        mes_hasta: int,
        empleado_id: int | None = None,
    ) -> list[dict]:
        cls._exigir_codigo(codigo)
        return cls._acumular(
            cls._movimientos(
                codigo,
                anio,
                mes_desde,
                mes_hasta,
                empleado_id,
                bloquear=False,
            )
        )

    @classmethod
    def filas_fondo(
        cls, anio: int, empleado_id: int | None = None
    ) -> list[dict]:
        """Una fila por empleado con saldo, en el orden del Excel del fondo."""
        movimientos = cls._movimientos(
            "CESANTIAS",
            anio,
            1,
            12,
            empleado_id,
            bloquear=False,
        ).select_related("empleado__tipo_identificacion", "detalle")
        personas = _personas_fondo(movimientos)
        if not personas:
            return []
        contratos = _contratos_del_anio(list(personas.values()), anio)
        filas = [
            _fila_fondo(persona, contratos.get(persona["empleado"]), anio)
            for persona in personas.values()
            if persona["saldo"] > 0
        ]
        filas.sort(
            key=lambda fila: (
                fila["codigo_fondo"],
                fila["apellido1"],
                fila["apellido2"],
                fila["nombre1"],
            )
        )
        return filas

    @classmethod
    def pagar_ventana(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        *,
        codigo: str,
        anio: int,
        mes_desde: int,
        mes_hasta: int,
        observacion: str,
        hoy: date | None = None,
        empleado_id: int | None = None,
        fechas_novedad=None,
    ) -> list[dict]:
        cls._exigir_codigo(codigo)
        concepto = NominaConcepto.objects.filter(codigo=codigo, activo=True).first()
        if concepto is None:
            raise NominaValidationError(
                _("No hay un concepto activo para ese pago."),
                field="codigo",
            )
        dia = hoy or date.today()
        ultimo_pago = calendar.monthrange(dia.year, dia.month)[1]
        inicio = date(dia.year, dia.month, 1)
        fin = date(dia.year, dia.month, ultimo_pago)
        alias = resolve_tenant_db_alias()
        with transaction.atomic(using=alias):
            filas = cls._acumular(
                cls._movimientos(
                    codigo,
                    anio,
                    mes_desde,
                    mes_hasta,
                    empleado_id,
                    bloquear=True,
                )
            )
            if not filas:
                raise NominaValidationError(
                    _("No hay saldo para pagar en ese período."),
                    field="anio",
                )
            for fila in filas:
                valor = Decimal(fila["saldo"])
                inicio_nov, fin_nov = (
                    fechas_novedad(fila["empleado"])
                    if fechas_novedad is not None
                    else (inicio, fin)
                )
                ProvisionMovimiento.objects.create(
                    empleado_id=fila["empleado"],
                    codigo=codigo,
                    tipo=TipoProvisionMovimiento.PAGO,
                    anio=anio,
                    mes=mes_hasta,
                    valor=valor,
                )
                NominaNovedad.objects.create(
                    empleado_id=fila["empleado"],
                    concepto=concepto,
                    fecha_inicio=inicio_nov,
                    fecha_fin=fin_nov,
                    valor=valor,
                    valor_resuelto=valor,
                    observacion=observacion[:255],
                )
        return filas


def fechas_novedad_intereses(
    anio_saldo: int, quincena: int, empleado_id: int
) -> tuple[date, date]:
    """La novedad cae en enero del año siguiente, no en el mes del botón."""
    anio = anio_saldo + 1
    contrato = (
        ContratoEmpleado.objects.filter(empleado_id=empleado_id)
        .select_related("tipo_nomina")
        .order_by("-fecha_ingreso", "-id")
        .first()
    )
    periodos = 1
    if contrato is not None and contrato.tipo_nomina_id:
        periodos = contrato.tipo_nomina.numero_periodos_mes or 1
    if periodos == 2 and quincena == 2:
        return date(anio, 1, 16), date(anio, 1, 31)
    if periodos == 2:
        return date(anio, 1, 1), date(anio, 1, 15)
    return date(anio, 1, 1), date(anio, 1, 31)


def _pesos(valor: Decimal) -> Decimal:
    return Decimal(valor).quantize(DOS_DECIMALES, rounding=ROUND_HALF_UP)


def _personas_fondo(movimientos) -> dict[int, dict]:
    personas: dict[int, dict] = {}
    vistos: dict[int, set[int]] = {}
    for movimiento in movimientos:
        persona = personas.get(movimiento.empleado_id)
        if persona is None:
            persona = {
                "empleado": movimiento.empleado_id,
                "empleado_obj": movimiento.empleado,
                "saldo": CERO,
                "dias": CERO,
            }
            personas[movimiento.empleado_id] = persona
            vistos[movimiento.empleado_id] = set()
        if movimiento.tipo == TipoProvisionMovimiento.CAUSACION:
            persona["saldo"] += movimiento.valor
            persona["dias"] += _dias_del_movimiento(
                movimiento, vistos[movimiento.empleado_id]
            )
        else:
            persona["saldo"] -= movimiento.valor
    return personas


def _dias_del_movimiento(movimiento, vistos: set[int]) -> Decimal:
    detalle = movimiento.detalle
    if detalle is None or detalle.pk in vistos:
        return CERO
    vistos.add(detalle.pk)
    if detalle.estado not in _ESTADOS_LIQUIDADOS:
        return CERO
    return Decimal(detalle.dias_netos or 0)


def _contratos_del_anio(personas: list, anio: int) -> dict[int, ContratoEmpleado]:
    inicio = date(anio, 1, 1)
    fin = date(anio, 12, 31)
    ids = [persona["empleado"] for persona in personas]
    consulta = ContratoEmpleado.objects.select_related("entidad_cesantia").filter(
        empleado_id__in=ids,
        fecha_ingreso__lte=fin,
    )
    elegidos: dict[int, ContratoEmpleado] = {}
    for contrato in consulta.order_by("fecha_ingreso", "id"):
        if contrato.fecha_retiro and contrato.fecha_retiro < inicio:
            continue
        elegidos[contrato.empleado_id] = contrato
    return elegidos


def _fila_fondo(persona: dict, contrato, anio: int) -> dict:
    empleado = persona["empleado_obj"]
    aporte = _pesos(persona["saldo"])
    dias = min(Decimal(persona["dias"]), DIAS_FONDO)
    dias_enteros = int(dias.to_integral_value(rounding=ROUND_HALF_UP))
    basico = CERO
    codigo_fondo = ""
    if contrato is not None:
        corte = date(anio, 12, 31)
        if contrato.fecha_retiro and contrato.fecha_retiro < corte:
            corte = contrato.fecha_retiro
        basico = _pesos(salario_vigente(contrato, corte))
        entidad = contrato.entidad_cesantia
        if entidad is not None:
            codigo_fondo = entidad.codigo_pila or ""
    if dias_enteros > 0:
        base = _pesos(aporte * DIAS_FONDO / Decimal(dias_enteros))
    else:
        base = basico
    tipo = ""
    if empleado.tipo_identificacion_id:
        tipo = tipo_documento_pila(empleado.tipo_identificacion.codigo_dian or "")
    return {
        "tipo_doc": tipo,
        "numero_doc": empleado.identificacion,
        "apellido1": empleado.apellido1,
        "apellido2": empleado.apellido2,
        "nombre1": empleado.nombre1,
        "nombre2": empleado.nombre2,
        "salario_basico": basico,
        "dias": dias_enteros,
        "salario_base": base,
        "aporte": aporte,
        "codigo_fondo": codigo_fondo,
    }
