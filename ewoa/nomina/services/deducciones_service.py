"""Descuenta embargos y préstamos después de la seguridad social."""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.db.models import Q
from django.utils.translation import gettext as _

from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import (
    ContratoEmpleado,
    Embargo,
    EstadoNominaChoices,
    ModoEmbargo,
    NominaConcepto,
    NominaDeduccionAplicada,
    NominaEncabezado,
    Prestamo,
    PrestamoPeriodo,
    TipoExcepcionPrestamo,
)
from ewoa.nomina.services.motor.contexto import ContextoLiquidacion

CERO = Decimal("0")
CODIGOS_SS_EMPLEADO = frozenset({"SALUD_EMP", "PENSION_EMP", "FSP"})


def _disponible_abono(ctx: ContextoLiquidacion, codigo: str) -> Decimal:
    """Lo que queda de la provisión, más lo que este período va a causar."""
    from ewoa.nomina.services.motor.etapas import montos_de_provision
    from ewoa.nomina.services.provision_service import ProvisionService

    periodo = montos_de_provision(ctx).get(codigo, CERO)
    ya = CERO
    for abono in ctx.bases.get("abonos") or []:
        if abono["codigo"] == codigo:
            ya += Decimal(str(abono["valor"]))
    libre = ProvisionService.saldo_libre(ctx.empleado.pk, codigo, ctx.detalle.pk)
    disponible = libre + periodo - ya
    if disponible < CERO:
        return CERO
    return disponible


def _neto_despues_de_ss(ctx: ContextoLiquidacion) -> tuple[Decimal, Decimal]:
    """Neto tras salud, pensión y FSP, y el resto de deducciones ya emitidas."""
    devengos = CERO
    seguridad_social = CERO
    otras = CERO
    for linea in ctx.lineas:
        concepto = linea.concepto
        if concepto.clase != NominaConcepto.Clase.EMPLEADO:
            continue
        if concepto.tipo == NominaConcepto.Tipo.DEVENGO:
            devengos += linea.valor
        elif concepto.tipo == NominaConcepto.Tipo.DEDUCCION:
            if concepto.codigo in CODIGOS_SS_EMPLEADO:
                seguridad_social += linea.valor
            else:
                otras += linea.valor
    return devengos - seguridad_social, otras


class DeduccionService:
    @classmethod
    def aplicar(cls, ctx: ContextoLiquidacion) -> ContextoLiquidacion:
        if ctx.detalle.pk:
            cls._bloquear_empleado(ctx.empleado.pk)
            cls._revertir_detalle(ctx.detalle.pk)
        neto_ss, otras = _neto_despues_de_ss(ctx)
        neto_ss = max(neto_ss, CERO)
        disponible = max(neto_ss - otras, CERO)
        fraccion = ctx.valores_ley["TOPE_EMBARGO_FRACCION"]
        cap = neto_ss * fraccion if neto_ss > CERO else CERO
        cap = min(cap, disponible)
        descontado = cls._aplicar_embargos(ctx, neto_ss, cap)
        restante = disponible - descontado
        if restante < 0:
            restante = CERO
        # Libranza: el empleado conserva al menos la mitad del neto tras la SS.
        mitad = neto_ss * Decimal("0.5")
        cls._aplicar_prestamos(ctx, min(restante, mitad))
        return ctx

    @classmethod
    def revertir_encabezado(cls, encabezado) -> None:
        aplicaciones = list(
            NominaDeduccionAplicada.objects.filter(
                detalle__encabezado=encabezado
            ).select_related("prestamo", "embargo")
        )
        cls._bloquear_aplicaciones(aplicaciones)
        for aplicacion in aplicaciones:
            cls._exigir_sin_posterior(encabezado, aplicacion)
        for aplicacion in aplicaciones:
            cls._restaurar(aplicacion)
        if aplicaciones:
            NominaDeduccionAplicada.objects.filter(
                pk__in=[fila.pk for fila in aplicaciones]
            ).delete()

    @staticmethod
    def _revertir_detalle(detalle_id: int) -> None:
        previas = list(
            NominaDeduccionAplicada.objects.filter(
                detalle_id=detalle_id
            ).select_related("prestamo", "embargo")
        )
        for aplicacion in previas:
            DeduccionService._restaurar(aplicacion)
        if previas:
            NominaDeduccionAplicada.objects.filter(
                pk__in=[fila.pk for fila in previas]
            ).delete()

    @staticmethod
    def _bloquear_empleado(empleado_id: int) -> None:
        list(Prestamo.objects.select_for_update().filter(empleado_id=empleado_id))
        list(Embargo.objects.select_for_update().filter(empleado_id=empleado_id))

    @staticmethod
    def _bloquear_aplicaciones(aplicaciones: list) -> None:
        prestamos = [fila.prestamo_id for fila in aplicaciones if fila.prestamo_id]
        embargos = [fila.embargo_id for fila in aplicaciones if fila.embargo_id]
        if prestamos:
            list(Prestamo.objects.select_for_update().filter(pk__in=prestamos))
        if embargos:
            list(Embargo.objects.select_for_update().filter(pk__in=embargos))

    @staticmethod
    def _exigir_sin_posterior(encabezado, aplicacion) -> None:
        posteriores = NominaDeduccionAplicada.objects.filter(
            detalle__estado=EstadoNominaChoices.LIQUIDADA,
        ).exclude(detalle__encabezado=encabezado)
        if aplicacion.embargo_id:
            posteriores = posteriores.filter(embargo_id=aplicacion.embargo_id)
        else:
            posteriores = posteriores.filter(prestamo_id=aplicacion.prestamo_id)
        misma_fecha = Q(
            detalle__encabezado__fecha_inicio=encabezado.fecha_inicio,
            detalle__encabezado__fecha_fin__gt=encabezado.fecha_fin,
        ) | Q(
            detalle__encabezado__fecha_inicio=encabezado.fecha_inicio,
            detalle__encabezado__fecha_fin=encabezado.fecha_fin,
            detalle__encabezado_id__gt=encabezado.id,
        )
        posteriores = posteriores.filter(
            Q(detalle__encabezado__fecha_inicio__gt=encabezado.fecha_inicio)
            | misma_fecha
        )
        if posteriores.exists():
            raise NominaValidationError(
                "Hay una nómina posterior que ya descontó este saldo. "
                "Devuélvala a borrador primero.",
                field="estado",
            )

    @staticmethod
    def _restaurar(aplicacion: NominaDeduccionAplicada) -> None:
        if aplicacion.embargo_id:
            embargo = aplicacion.embargo
            embargo.saldo_pendiente = aplicacion.saldo_antes
            embargo.save(update_fields=["saldo_pendiente", "updated_at"])
        if aplicacion.prestamo_id:
            prestamo = aplicacion.prestamo
            prestamo.saldo = aplicacion.saldo_antes
            prestamo.save(update_fields=["saldo", "updated_at"])

    @classmethod
    def _aplicar_embargos(
        cls, ctx: ContextoLiquidacion, neto: Decimal, cap: Decimal
    ) -> Decimal:
        restante = cap
        descontado = CERO
        embargos = Embargo.objects.filter(empleado=ctx.empleado, activo=True).order_by(
            "prioridad", "id"
        )
        for embargo in embargos:
            tomado, pendiente = cls._tomar_embargo(embargo, neto, restante)
            antes = embargo.saldo_pendiente
            if tomado == 0 and pendiente == antes:
                continue
            if ctx.detalle.pk is None:
                if tomado > 0:
                    ctx.emitir("EMBARGO", tomado)
                    restante -= tomado
                    descontado += tomado
                continue
            embargo.saldo_pendiente = pendiente
            embargo.save(update_fields=["saldo_pendiente", "updated_at"])
            NominaDeduccionAplicada.objects.create(
                detalle=ctx.detalle,
                embargo=embargo,
                valor=tomado,
                saldo_antes=antes,
                saldo_despues=pendiente,
            )
            if tomado > 0:
                ctx.emitir("EMBARGO", tomado)
                restante -= tomado
                descontado += tomado
        return descontado

    @staticmethod
    def _tomar_embargo(
        embargo: Embargo, neto: Decimal, restante: Decimal
    ) -> tuple[Decimal, Decimal]:
        if embargo.modo == ModoEmbargo.PORCENTAJE:
            objetivo = neto * embargo.valor / Decimal("100")
            objetivo += embargo.saldo_pendiente
        elif embargo.saldo_pendiente > 0:
            objetivo = embargo.saldo_pendiente
        elif NominaDeduccionAplicada.objects.filter(embargo=embargo).exists():
            objetivo = CERO
        else:
            objetivo = embargo.valor
        if objetivo < 0:
            objetivo = CERO
        tomado = objetivo if objetivo < restante else restante
        if tomado < 0:
            tomado = CERO
        return tomado, objetivo - tomado

    @staticmethod
    def _abono_ya_aplicado(prestamo, ctx, anio: int, mes: int) -> bool:
        return (
            NominaDeduccionAplicada.objects.filter(
                prestamo=prestamo,
                detalle__estado=EstadoNominaChoices.LIQUIDADA,
                detalle__encabezado__fecha_fin__year=anio,
                detalle__encabezado__fecha_fin__month=mes,
            )
            .exclude(detalle_id=ctx.detalle.pk)
            .exists()
        )

    @classmethod
    def _aplicar_prestamos(cls, ctx: ContextoLiquidacion, restante: Decimal) -> None:
        prestamos = Prestamo.objects.filter(
            empleado=ctx.empleado, activo=True, saldo__gt=0
        ).order_by("id")
        anio = ctx.fecha_fin.year
        mes = ctx.fecha_fin.month
        for prestamo in prestamos:
            if (
                prestamo.fecha_inicio is not None
                and prestamo.fecha_inicio > ctx.fecha_fin
            ):
                continue
            excepcion = PrestamoPeriodo.objects.filter(
                prestamo=prestamo, anio=anio, mes=mes
            ).first()
            if (
                excepcion is not None
                and excepcion.tipo == TipoExcepcionPrestamo.NO_DESCONTAR
            ):
                continue
            es_abono = excepcion is not None
            if es_abono and cls._abono_ya_aplicado(prestamo, ctx, anio, mes):
                continue
            if es_abono:
                monto = prestamo.cuota
                if excepcion.valor is not None:
                    monto = excepcion.valor
                codigo_abono = (
                    "PRIMA"
                    if excepcion.tipo == TipoExcepcionPrestamo.ABONO_PRIMA
                    else "CESANTIAS"
                )
                tomado = min(
                    monto,
                    prestamo.saldo,
                    _disponible_abono(ctx, codigo_abono),
                )
            else:
                tomado = min(prestamo.cuota, prestamo.saldo, restante)
            if tomado <= 0:
                continue
            if ctx.detalle.pk is None:
                if es_abono:
                    ctx.bases.setdefault("abonos", []).append(
                        {"codigo": codigo_abono, "valor": str(tomado)}
                    )
                    continue
                ctx.emitir("PRESTAMO", tomado)
                restante -= tomado
                continue
            antes = prestamo.saldo
            prestamo.saldo = antes - tomado
            prestamo.save(update_fields=["saldo", "updated_at"])
            NominaDeduccionAplicada.objects.create(
                detalle=ctx.detalle,
                prestamo=prestamo,
                valor=tomado,
                saldo_antes=antes,
                saldo_despues=prestamo.saldo,
            )
            if es_abono:
                ctx.bases.setdefault("abonos", []).append(
                    {"codigo": codigo_abono, "valor": str(tomado)}
                )
                continue
            ctx.emitir("PRESTAMO", tomado)
            restante -= tomado


def eliminar_excepcion_prestamo(prestamo: Prestamo, excepcion_id: int | None) -> bool:
    """Borra la excepción. False si no existe."""
    if excepcion_id is None:
        return False
    fila = prestamo.excepciones.filter(pk=excepcion_id).first()
    if fila is None:
        return False
    if _mes_de_nomina_cerrado(prestamo.empleado, fila.anio, fila.mes):
        raise NominaValidationError(
            _("No se puede eliminar la excepción: el período está liquidado."),
            field="mes",
            solution=_("Devuelva la nómina a borrador para quitar la excepción."),
        )
    fila.delete()
    return True


def _mes_de_nomina_cerrado(empleado, anio: int, mes: int) -> bool:
    from ewoa.nomina.services.novedad_service import periodo_bloqueado

    ultimo = monthrange(anio, mes)[1]
    inicio = date(anio, mes, 1)
    fin = date(anio, mes, ultimo)
    if periodo_bloqueado(empleado, inicio, fin):
        return True
    tipos = ContratoEmpleado.objects.filter(empleado=empleado).values_list(
        "tipo_nomina_id", flat=True
    )
    return NominaEncabezado.objects.filter(
        tipo_nomina_id__in=tipos,
        fecha_inicio__lte=fin,
        fecha_fin__gte=inicio,
        estado=EstadoNominaChoices.ENVIADA_DIAN,
    ).exists()
