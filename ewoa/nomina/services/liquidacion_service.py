"""
Orquestación de liquidación técnica de un empleado.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.core.tenant_transaction import atomic_tenant, resolve_tenant_db_alias
from ewoa.nomina.errors.errores_nomina import (
    NominaError,
    NominaNotFoundError,
    NominaPeriodoError,
    NominaPermissionError,
    NominaRequiredFieldError,
    NominaValidationError,
    NominaYaLiquidadaError,
)
from ewoa.nomina.models import (
    ContratoEmpleado,
    Empleado,
    EstadoNominaChoices,
    NominaConcepto,
    NominaDetalle,
    NominaEncabezado,
    NominaNovedad,
    TipoNomina,
)
from ewoa.nomina.services.motor.constantes import CODIGOS_LEY_REQUERIDOS, VERSION_MOTOR
from ewoa.nomina.services.motor.contexto import neto_de_lineas
from ewoa.nomina.services.motor.etapas import (
    ausencias_pila_por_empleado,
    datos_compartidos_lote,
    mapa_conceptos_motor,
)
from ewoa.nomina.services.motor.pipeline import LiquidacionMotorV1, construir_contexto
from ewoa.nomina.services.motor.selector import ValorLeySelector
from ewoa.nomina.services.novedad_service import NovedadService
from ewoa.nomina.services.periodo import resolver_periodo

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

PERMISO_LIQUIDAR = "nomina.liquidar"
PERMISO_REABRIR = "nomina.reabrir"


class ResultadoLiquidarSiguiente:
    def __init__(
        self,
        encabezado: NominaEncabezado,
        hecho: int,
        total: int,
        empleado_nombre: str,
    ):
        self.encabezado = encabezado
        self.hecho = hecho
        self.total = total
        self.empleado_nombre = empleado_nombre


def _dinero(valor: Decimal) -> str:
    return str(valor.quantize(Decimal("0.01")))


def _mensaje_nomina(exc: NominaError) -> str:
    detail = exc.detail
    if isinstance(detail, dict):
        mensaje = detail.get("message")
        if mensaje:
            return str(mensaje)
    return str(exc)


def _iniciales(nombre: str) -> str:
    partes = [parte for parte in (nombre or "").split() if parte]
    if not partes:
        return "?"
    if len(partes) == 1:
        return partes[0][:2].upper()
    return (partes[0][0] + partes[-1][0]).upper()


def _simular_contrato(  # pylint: disable=too-many-locals
    contrato, fecha_inicio, fecha_fin, compartido
) -> dict:
    from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService

    vacio = {
        "faltantes": [],
        "error": "",
        "devengado": None,
        "deducido": None,
        "costo": None,
        "neto": None,
        "conceptos": [],
    }
    estado = ContratoEmpleadoService.obtener_estado_listo(contrato)
    if not estado.get("listo"):
        faltantes = estado.get("faltantes") or []
        vacio["faltantes"] = faltantes
        vacio["error"] = "Falta: " + ", ".join(faltantes)
        return vacio
    empleado = contrato.empleado
    encabezado = NominaEncabezado(
        tipo_nomina=contrato.tipo_nomina,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        estado=EstadoNominaChoices.BORRADOR,
    )
    detalle = NominaDetalle(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.BORRADOR,
    )
    try:
        db_alias = resolve_tenant_db_alias()
        with transaction.atomic(using=db_alias):
            ctx = construir_contexto(
                empleado=empleado,
                contrato=contrato,
                fecha_inicio=fecha_inicio,
                fecha_fin=fecha_fin,
                encabezado=encabezado,
                detalle=detalle,
                compartido=compartido,
            )
            ctx = LiquidacionMotorV1.simular(ctx)
            transaction.set_rollback(True, using=db_alias)
    except NominaError as exc:
        vacio["error"] = _mensaje_nomina(exc)
        return vacio
    devengos, deducciones = neto_de_lineas(ctx.lineas)
    costo = Decimal("0")
    conceptos = []
    for linea in ctx.lineas:
        if linea.concepto.clase != NominaConcepto.Clase.EMPLEADO:
            costo += linea.valor
        conceptos.append(
            {
                "codigo": linea.concepto.codigo,
                "nombre": linea.concepto.nombre,
                "tipo": linea.concepto.tipo,
                "clase": linea.concepto.clase,
                "valor": _dinero(linea.valor),
            }
        )
    vacio.update(
        {
            "devengado": _dinero(devengos),
            "deducido": _dinero(deducciones),
            "costo": _dinero(costo),
            "neto": _dinero(ctx.neto),
            "conceptos": conceptos,
        }
    )
    return vacio


class LiquidacionService:
    @staticmethod
    def validar_permiso(user: "AbstractUser") -> None:
        if not user.is_authenticated or not user.has_perm(PERMISO_LIQUIDAR):
            raise NominaPermissionError(_("No tiene permiso para liquidar nómina"))

    @staticmethod
    def _q_dias_en_periodo(fecha_inicio: date, fecha_fin: date) -> Q:
        return Q(fecha_ingreso__lte=fecha_fin) & (
            Q(fecha_retiro__isnull=True) | Q(fecha_retiro__gte=fecha_inicio)
        )

    @classmethod
    def _contrato_del_periodo(
        cls,
        empleado: Empleado,
        fecha_inicio: date,
        fecha_fin: date,
    ) -> ContratoEmpleado:
        contrato = (
            ContratoEmpleado.objects.select_related(
                "tipo_nomina",
                "tipo_cotizante",
                "sub_tipo_cotizante",
                "empleado",
            )
            .filter(empleado=empleado)
            .filter(cls._q_dias_en_periodo(fecha_inicio, fecha_fin))
            .order_by("-fecha_ingreso", "-id")
            .first()
        )
        if contrato is None:
            raise NominaNotFoundError(
                message="El empleado no tiene contrato con días activos en el período",
                field="empleado_id",
            )
        return contrato

    @classmethod
    def _obtener_o_crear_encabezado(
        cls,
        contrato: ContratoEmpleado,
        fecha_inicio: date,
        fecha_fin: date,
    ) -> NominaEncabezado:
        encabezado, _creado = NominaEncabezado.objects.get_or_create(
            tipo_nomina=contrato.tipo_nomina,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            defaults={
                "estado": EstadoNominaChoices.BORRADOR,
                "version_motor": VERSION_MOTOR,
                "nombre": f"Nómina {fecha_inicio.isoformat()}",
            },
        )
        if encabezado.estado == EstadoNominaChoices.ENVIADA_DIAN:
            raise NominaValidationError(
                "No se puede liquidar una nómina enviada a la DIAN",
                field="estado",
            )
        return encabezado

    @classmethod
    def _empleados_del_periodo(
        cls, tipo_nomina_id: int, fecha_inicio: date, fecha_fin: date
    ) -> QuerySet[ContratoEmpleado]:
        return (
            ContratoEmpleado.objects.select_related("empleado")
            .filter(tipo_nomina_id=tipo_nomina_id)
            .filter(cls._q_dias_en_periodo(fecha_inicio, fecha_fin))
            .order_by("empleado_id", "-fecha_ingreso", "-id")
        )

    @staticmethod
    def _unicos_por_empleado(
        contratos: QuerySet[ContratoEmpleado] | list[ContratoEmpleado],
    ) -> list[ContratoEmpleado]:
        vistos: set[int] = set()
        unicos: list[ContratoEmpleado] = []
        for contrato in contratos:
            if contrato.empleado_id in vistos:
                continue
            vistos.add(contrato.empleado_id)
            unicos.append(contrato)
        return unicos

    @classmethod
    def _ids_en_curso(
        cls, tipo_nomina_id: int, fecha_inicio: date, fecha_fin: date
    ) -> set[int]:
        estados = (
            EstadoNominaChoices.BORRADOR,
            EstadoNominaChoices.LIQUIDADA_PARCIAL,
        )
        return set(
            NominaDetalle.objects.filter(
                encabezado__tipo_nomina_id=tipo_nomina_id,
                encabezado__fecha_inicio=fecha_inicio,
                encabezado__fecha_fin=fecha_fin,
                encabezado__estado__in=estados,
            ).values_list("empleado_id", flat=True)
        )

    @classmethod
    def _ids_licencia_total(
        cls,
        empleado_ids: list[int],
        fecha_inicio: date,
        fecha_fin: date,
    ) -> set[int]:
        if not empleado_ids:
            return set()
        return set(
            NominaNovedad.objects.filter(
                empleado_id__in=empleado_ids,
                concepto__codigo="LICENCIA_NO_REMUNERADA",
                fecha_inicio__lte=fecha_inicio,
                fecha_fin__gte=fecha_fin,
            ).values_list("empleado_id", flat=True)
        )

    @staticmethod
    def _licencias_total_desde_novedades(
        novedades_por_empleado: dict,
        fecha_inicio: date,
        fecha_fin: date,
    ) -> set[int]:
        licencias: set[int] = set()
        for empleado_id, lista in novedades_por_empleado.items():
            for nov in lista:
                if nov.concepto.codigo != "LICENCIA_NO_REMUNERADA":
                    continue
                if nov.fecha_inicio <= fecha_inicio and nov.fecha_fin >= fecha_fin:
                    licencias.add(empleado_id)
                    break
        return licencias

    @classmethod
    def _contratos_a_incluir(  # pylint: disable=too-many-arguments
        cls,
        tipo_nomina_id: int,
        fecha_inicio: date,
        fecha_fin: date,
        presentes: set[int],
        *,
        novedades_por_empleado: dict | None = None,
    ) -> list[ContratoEmpleado]:
        contratos = cls._unicos_por_empleado(
            cls._empleados_del_periodo(tipo_nomina_id, fecha_inicio, fecha_fin)
        )
        ids = [contrato.empleado_id for contrato in contratos]
        if novedades_por_empleado is not None:
            licencias = cls._licencias_total_desde_novedades(
                novedades_por_empleado, fecha_inicio, fecha_fin
            )
        else:
            licencias = cls._ids_licencia_total(ids, fecha_inicio, fecha_fin)
        candidatos: list[ContratoEmpleado] = []
        for contrato in contratos:
            empleado_id = contrato.empleado_id
            if not contrato.empleado.activo and empleado_id not in presentes:
                continue
            candidatos.append(contrato)
        activos = [c for c in candidatos if c.empleado_id not in licencias]
        if not activos:
            return []
        return candidatos

    @classmethod
    def _resolver_tipo_y_periodo(
        cls,
        *,
        tipo_nomina_id: int,
        anio: int,
        mes: int,
        quincena: int | None,
    ) -> tuple[TipoNomina, date, date]:
        try:
            tipo = TipoNomina.objects.get(pk=tipo_nomina_id, activo=True)
        except TipoNomina.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Tipo de nómina no encontrado", field="tipo_nomina_id"
            ) from exc
        fecha_inicio, fecha_fin = resolver_periodo(
            tipo.numero_periodos_mes, anio, mes, quincena
        )
        return tipo, fecha_inicio, fecha_fin

    @classmethod
    def _tipo_de_preview(
        cls,
        *,
        tipo_nomina_id: int,
        anio: int,
        mes: int,
        quincena: int | None,
        encabezado_id: int | None,
    ) -> tuple[TipoNomina, date, date]:
        if encabezado_id is None:
            return cls._resolver_tipo_y_periodo(
                tipo_nomina_id=tipo_nomina_id,
                anio=anio,
                mes=mes,
                quincena=quincena,
            )
        encabezado = (
            NominaEncabezado.objects.select_related("tipo_nomina")
            .filter(pk=encabezado_id)
            .first()
        )
        if encabezado is None or encabezado.tipo_nomina_id != tipo_nomina_id:
            raise NominaNotFoundError(
                message="Tipo de nómina no encontrado",
                field="tipo_nomina_id",
            )
        tipo = encabezado.tipo_nomina
        fecha_inicio, fecha_fin = resolver_periodo(
            tipo.numero_periodos_mes, anio, mes, quincena
        )
        mismo_periodo = (
            fecha_inicio == encabezado.fecha_inicio
            and fecha_fin == encabezado.fecha_fin
        )
        if not mismo_periodo:
            raise NominaValidationError(
                _("El período no coincide con la nómina"),
                field="periodo",
            )
        return tipo, fecha_inicio, fecha_fin

    @classmethod
    def previsualizar_empleados(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        user: "AbstractUser",
        *,
        tipo_nomina_id: int,
        anio: int,
        mes: int,
        quincena: int | None,
        encabezado_id: int | None = None,
    ) -> dict:
        """
        Filas del período, con neto en memoria, sin crear el borrador.
        """
        cls.validar_permiso(user)
        tipo, fecha_inicio, fecha_fin = cls._tipo_de_preview(
            tipo_nomina_id=tipo_nomina_id,
            anio=anio,
            mes=mes,
            quincena=quincena,
            encabezado_id=encabezado_id,
        )
        contratos = cls._unicos_por_empleado(
            cls._empleados_del_periodo(tipo.pk, fecha_inicio, fecha_fin)
        )
        ids = [contrato.empleado_id for contrato in contratos]
        en_curso = cls._ids_en_curso(tipo.pk, fecha_inicio, fecha_fin)
        licencias = cls._ids_licencia_total(ids, fecha_inicio, fecha_fin)
        existente = NominaEncabezado.objects.filter(
            tipo_nomina=tipo,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
        ).first()
        compartido = None
        error_catalogo = ""
        try:
            compartido = {
                "valores_ley": ValorLeySelector.vigentes(
                    CODIGOS_LEY_REQUERIDOS, fecha_fin
                ),
                "conceptos": mapa_conceptos_motor(),
            }
        except NominaError as exc:
            error_catalogo = _mensaje_nomina(exc)
        empleados = []
        incluidos = 0
        for contrato in contratos:
            empleado = contrato.empleado
            incluido = True
            motivo = ""
            deshabilitado = False
            if empleado.pk in licencias:
                incluido = False
                motivo = "licencia no remunerada"
            elif not empleado.activo and empleado.pk in en_curso:
                deshabilitado = True
                motivo = "inactiva"
            elif not empleado.activo:
                incluido = False
                motivo = "inactiva"
            fila = {
                "id": empleado.pk,
                "nombre": empleado.nombre_completo,
                "iniciales": _iniciales(empleado.nombre_completo),
                "incluido": incluido,
                "motivo_exclusion": motivo,
                "deshabilitado": deshabilitado,
                "faltantes": [],
                "error": "",
                "devengado": None,
                "deducido": None,
                "costo": None,
                "neto": None,
                "conceptos": [],
            }
            if incluido and not deshabilitado:
                incluidos += 1
                if error_catalogo:
                    fila["error"] = error_catalogo
                elif compartido is not None:
                    fila.update(
                        _simular_contrato(contrato, fecha_inicio, fecha_fin, compartido)
                    )
            empleados.append(fila)
        return {
            "count": incluidos,
            "incluidos": incluidos,
            "total": len(empleados),
            "fecha_inicio": fecha_inicio,
            "fecha_fin": fecha_fin,
            "encabezado_existente_id": existente.pk if existente else None,
            "encabezado_existente_estado": (existente.estado if existente else None),
            "empleados": empleados,
        }

    @classmethod
    @atomic_tenant
    def crear_borrador(  # pylint: disable=too-many-arguments
        cls,
        user: "AbstractUser",
        *,
        tipo_nomina_id: int,
        anio: int,
        mes: int,
        quincena: int | None,
        nombre: str | None,
        fecha_pago: date | None = None,
        descripcion: str | None = None,
    ) -> NominaEncabezado:
        cls.validar_permiso(user)
        tipo = TipoNomina.objects.filter(pk=tipo_nomina_id).first()
        if tipo is None:
            raise NominaNotFoundError(
                message="Tipo de nómina no encontrado",
                field="tipo_nomina_id",
            )
        fecha_inicio, fecha_fin = resolver_periodo(
            tipo.numero_periodos_mes, anio, mes, quincena
        )
        existente = NominaEncabezado.objects.filter(
            tipo_nomina=tipo,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
        ).first()
        if existente is None and not tipo.activo:
            raise NominaNotFoundError(
                message="Tipo de nómina no encontrado",
                field="tipo_nomina_id",
            )
        titulo = (nombre or "").strip()
        if existente is not None:
            if existente.estado == EstadoNominaChoices.ENVIADA_DIAN:
                raise NominaValidationError(
                    "No se puede liquidar una nómina enviada a la DIAN",
                    field="estado",
                )
            if existente.estado == EstadoNominaChoices.LIQUIDADA:
                raise NominaYaLiquidadaError()
            cls._aplicar_cabecera(
                existente,
                nombre=titulo or None,
                fecha_pago=fecha_pago,
                descripcion=descripcion,
            )
            cls._agregar_empleados_faltantes(existente)
            cls._quitar_borradores_sin_dias(existente)
            return existente
        if not titulo:
            raise NominaRequiredFieldError("nombre")
        return cls._crear_encabezado_periodo(
            tipo_nomina_id=tipo.pk,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            nombre=titulo,
            fecha_pago=fecha_pago,
            descripcion=descripcion or "",
        )

    @classmethod
    def _crear_encabezado_periodo(  # pylint: disable=too-many-arguments
        cls,
        *,
        tipo_nomina_id: int,
        fecha_inicio: date,
        fecha_fin: date,
        nombre: str,
        fecha_pago: date | None = None,
        descripcion: str = "",
    ) -> NominaEncabezado:
        contratos = cls._contratos_a_incluir(
            tipo_nomina_id, fecha_inicio, fecha_fin, set()
        )
        if not contratos:
            raise NominaValidationError(
                "No hay empleados con días activos de este tipo de nómina "
                "en el período",
                field="empleados",
            )
        encabezado = NominaEncabezado.objects.create(
            tipo_nomina_id=tipo_nomina_id,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            nombre=nombre,
            descripcion=descripcion,
            fecha_pago=fecha_pago,
            estado=EstadoNominaChoices.BORRADOR,
            version_motor=VERSION_MOTOR,
        )
        for contrato in contratos:
            NominaDetalle.objects.create(
                encabezado=encabezado,
                empleado=contrato.empleado,
                estado=EstadoNominaChoices.BORRADOR,
            )
        return encabezado

    @classmethod
    def _aplicar_cabecera(
        cls,
        encabezado: NominaEncabezado,
        *,
        nombre: str | None,
        fecha_pago: date | None,
        descripcion: str | None,
    ) -> None:
        fields: list[str] = []
        if nombre:
            encabezado.nombre = nombre
            fields.append("nombre")
        if fecha_pago is not None:
            encabezado.fecha_pago = fecha_pago
            fields.append("fecha_pago")
        if descripcion is not None:
            encabezado.descripcion = descripcion
            fields.append("descripcion")
        if fields:
            encabezado.save(update_fields=[*fields, "updated_at"])

    @classmethod
    def _agregar_empleados_faltantes(
        cls,
        encabezado: NominaEncabezado,
        *,
        novedades_por_empleado: dict | None = None,
    ) -> None:
        presentes = set(
            NominaDetalle.objects.filter(encabezado=encabezado).values_list(
                "empleado_id", flat=True
            )
        )
        contratos = cls._contratos_a_incluir(
            encabezado.tipo_nomina_id,
            encabezado.fecha_inicio,
            encabezado.fecha_fin,
            presentes,
            novedades_por_empleado=novedades_por_empleado,
        )
        agrego = False
        for contrato in contratos:
            if contrato.empleado_id in presentes:
                continue
            NominaDetalle.objects.create(
                encabezado=encabezado,
                empleado=contrato.empleado,
                estado=EstadoNominaChoices.BORRADOR,
            )
            agrego = True
        if agrego:
            cls._sincronizar_estado_encabezado(encabezado)

    @classmethod
    def _ids_con_dias(
        cls, tipo_nomina_id: int, fecha_inicio: date, fecha_fin: date
    ) -> set[int]:
        contratos = cls._unicos_por_empleado(
            cls._empleados_del_periodo(tipo_nomina_id, fecha_inicio, fecha_fin)
        )
        return {contrato.empleado_id for contrato in contratos}

    @classmethod
    def _quitar_borradores_sin_dias(cls, encabezado: NominaEncabezado) -> None:
        """
        Saca del borrador a quien ya no tiene días en el período.
        """
        con_dias = cls._ids_con_dias(
            encabezado.tipo_nomina_id,
            encabezado.fecha_inicio,
            encabezado.fecha_fin,
        )
        consulta = NominaDetalle.objects.filter(
            encabezado=encabezado,
            estado=EstadoNominaChoices.BORRADOR,
        )
        if con_dias:
            consulta = consulta.exclude(empleado_id__in=con_dias)
        if not consulta.exists():
            return
        consulta.delete()
        cls._sincronizar_estado_encabezado(encabezado)

    @classmethod
    def abrir_periodo_si_falta(
        cls,
        *,
        tipo_nomina_id: int,
        fecha_inicio: date,
        fecha_fin: date,
    ) -> NominaEncabezado:
        """Abre el período con un borrador por empleado.

        No cierra la nómina.
        """
        existente = NominaEncabezado.objects.filter(
            tipo_nomina_id=tipo_nomina_id,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
        ).first()
        if existente is not None:
            if existente.estado == EstadoNominaChoices.ENVIADA_DIAN:
                raise NominaValidationError(
                    "No se puede liquidar una nómina enviada a la DIAN",
                    field="estado",
                )
            return existente
        return cls._crear_encabezado_periodo(
            tipo_nomina_id=tipo_nomina_id,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            nombre=f"Nómina {fecha_inicio.isoformat()}",
        )

    @classmethod
    @atomic_tenant
    def liquidar_empleado(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        user: "AbstractUser",
        *,
        empleado_id: int,
        fecha_inicio: date,
        fecha_fin: date,
        tipo_nomina_id: int | None = None,
        ausencias_pila: list | None = None,
        compartido: dict | None = None,
    ) -> NominaDetalle:
        cls.validar_permiso(user)
        if not empleado_id:
            raise NominaRequiredFieldError("empleado_id")
        if fecha_inicio > fecha_fin:
            raise NominaPeriodoError("fecha_inicio no puede ser posterior a fecha_fin")
        try:
            empleado = Empleado.objects.get(pk=empleado_id)
        except Empleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Empleado no encontrado", field="empleado_id"
            ) from exc
        contrato = cls._contrato_del_periodo(empleado, fecha_inicio, fecha_fin)
        if (
            tipo_nomina_id is not None
            and int(tipo_nomina_id) != contrato.tipo_nomina_id
        ):
            raise NominaValidationError(
                "tipo_nomina_id no coincide con el contrato del período",
                field="tipo_nomina_id",
            )
        dias_calendario = (fecha_fin - fecha_inicio).days + 1
        periodos = contrato.tipo_nomina.numero_periodos_mes
        if periodos == 1 and not 27 <= dias_calendario <= 31:
            raise NominaPeriodoError(
                "El período mensual debe cubrir un mes calendario (27 a 31 días)"
            )
        if periodos == 2 and not 13 <= dias_calendario <= 16:
            raise NominaPeriodoError(
                "El período quincenal debe cubrir una quincena (13 a 16 días)"
            )
        encabezado = cls._obtener_o_crear_encabezado(contrato, fecha_inicio, fecha_fin)
        detalle, _ = NominaDetalle.objects.get_or_create(
            encabezado=encabezado,
            empleado=empleado,
            defaults={"estado": EstadoNominaChoices.BORRADOR},
        )
        if detalle.estado == EstadoNominaChoices.LIQUIDADA:
            raise NominaYaLiquidadaError()
        ctx = construir_contexto(
            empleado=empleado,
            contrato=contrato,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            encabezado=encabezado,
            detalle=detalle,
            ausencias_pila=ausencias_pila,
            compartido=compartido,
        )
        ctx = LiquidacionMotorV1.liquidar(ctx)
        cls._sincronizar_estado_encabezado(encabezado, user)
        return ctx.detalle

    @classmethod
    def _sincronizar_estado_encabezado(cls, encabezado, user=None):
        if encabezado.estado == EstadoNominaChoices.ENVIADA_DIAN:
            return
        dets = NominaDetalle.objects.filter(encabezado=encabezado)
        total = dets.count()
        liquidados = dets.filter(estado=EstadoNominaChoices.LIQUIDADA).count()
        con_error = (
            dets.exclude(error_liquidacion__isnull=True)
            .exclude(error_liquidacion="")
            .count()
        )
        borradores = dets.filter(estado=EstadoNominaChoices.BORRADOR).count()

        if liquidados == total and total > 0 and con_error == 0:
            nuevo = EstadoNominaChoices.LIQUIDADA
        elif liquidados >= 1 and (borradores >= 1 or con_error >= 1):
            nuevo = EstadoNominaChoices.LIQUIDADA_PARCIAL
        else:
            nuevo = EstadoNominaChoices.BORRADOR

        encabezado.estado = nuevo
        fields = ["estado", "updated_at"]
        if nuevo == EstadoNominaChoices.LIQUIDADA and user is not None:
            encabezado.liquidado_por = user
            encabezado.liquidado_en = timezone.now()
            encabezado.version_motor = VERSION_MOTOR
            fields += ["liquidado_por", "liquidado_en", "version_motor"]
        encabezado.save(update_fields=fields)

    @classmethod
    def liquidar_lote(
        cls, user: "AbstractUser", encabezado_id: int
    ) -> NominaEncabezado:
        cls.validar_permiso(user)
        try:
            encabezado = NominaEncabezado.objects.get(pk=encabezado_id)
        except NominaEncabezado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Nómina no encontrada", field="id"
            ) from exc
        if encabezado.estado == EstadoNominaChoices.ENVIADA_DIAN:
            raise NominaValidationError(
                "No se puede liquidar una nómina enviada a la DIAN",
                field="estado",
            )
        if encabezado.estado == EstadoNominaChoices.LIQUIDADA:
            raise NominaYaLiquidadaError()
        contratos_periodo = cls._unicos_por_empleado(
            cls._empleados_del_periodo(
                encabezado.tipo_nomina_id,
                encabezado.fecha_inicio,
                encabezado.fecha_fin,
            )
        )
        presentes = set(
            NominaDetalle.objects.filter(encabezado=encabezado).values_list(
                "empleado_id", flat=True
            )
        )
        ids_periodo = {c.empleado_id for c in contratos_periodo} | presentes
        novedades_lote = (
            NovedadService.listar_para_empleados(
                list(ids_periodo),
                encabezado.fecha_inicio,
                encabezado.fecha_fin,
            )
            if ids_periodo
            else {}
        )
        cls._agregar_empleados_faltantes(
            encabezado, novedades_por_empleado=novedades_lote
        )
        detalles = list(
            NominaDetalle.objects.filter(
                encabezado=encabezado,
                estado=EstadoNominaChoices.BORRADOR,
            ).select_related("empleado")
        )
        cls._liquidar_borradores(
            user, encabezado, detalles, novedades_lote=novedades_lote
        )
        cls._sincronizar_estado_encabezado(encabezado, user)
        encabezado.refresh_from_db()
        return encabezado

    @classmethod
    def _liquidar_borradores(
        cls,
        user,
        encabezado,
        detalles,
        *,
        novedades_lote: dict | None = None,
    ) -> None:
        empleado_ids = [detalle.empleado_id for detalle in detalles]
        ausencias = ausencias_pila_por_empleado(
            empleado_ids,
            encabezado.fecha_inicio,
            encabezado.fecha_fin,
        )
        novedades = novedades_lote
        if novedades is not None:
            novedades = {
                empleado_id: novedades.get(empleado_id, [])
                for empleado_id in empleado_ids
            }
        try:
            compartido = datos_compartidos_lote(
                empleado_ids,
                [detalle.pk for detalle in detalles],
                encabezado.fecha_inicio,
                encabezado.fecha_fin,
                novedades=novedades,
            )
        except NominaError:
            compartido = None
        for detalle in detalles:
            try:
                cls.liquidar_empleado(
                    user,
                    empleado_id=detalle.empleado_id,
                    fecha_inicio=encabezado.fecha_inicio,
                    fecha_fin=encabezado.fecha_fin,
                    tipo_nomina_id=encabezado.tipo_nomina_id,
                    ausencias_pila=ausencias.get(detalle.empleado_id, []),
                    compartido=compartido,
                )
            except NominaError as exc:
                mensaje = ""
                if isinstance(exc.detail, dict):
                    mensaje = str(exc.detail.get("message") or "")
                if not mensaje:
                    mensaje = str(exc)
                NominaDetalle.objects.filter(pk=detalle.pk).update(
                    error_liquidacion=mensaje
                )

    @staticmethod
    def _borrador_sin_error():
        return Q(error_liquidacion__isnull=True) | Q(error_liquidacion="")

    @classmethod
    def _detalle_borrador_siguiente(cls, encabezado):
        return (
            NominaDetalle.objects.filter(
                encabezado=encabezado,
                estado=EstadoNominaChoices.BORRADOR,
            )
            .filter(cls._borrador_sin_error())
            .select_related("empleado")
            .order_by("id")
            .first()
        )

    @classmethod
    def _contadores_progreso(cls, encabezado) -> tuple[int, int]:
        dets = NominaDetalle.objects.filter(encabezado=encabezado)
        total = dets.count()
        pendientes = (
            dets.filter(estado=EstadoNominaChoices.BORRADOR)
            .filter(cls._borrador_sin_error())
            .count()
        )
        return total - pendientes, total

    @classmethod
    def _resultado_sin_liquidar(cls, encabezado) -> ResultadoLiquidarSiguiente:
        encabezado.refresh_from_db()
        hecho, total = cls._contadores_progreso(encabezado)
        return ResultadoLiquidarSiguiente(
            encabezado=encabezado,
            hecho=hecho,
            total=total,
            empleado_nombre="",
        )

    @classmethod
    def liquidar_siguiente(
        cls,
        user: "AbstractUser",
        encabezado_id: int,
        *,
        reintentar_errores: bool = False,
    ) -> ResultadoLiquidarSiguiente:
        cls.validar_permiso(user)
        try:
            encabezado = NominaEncabezado.objects.get(pk=encabezado_id)
        except NominaEncabezado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Nómina no encontrada", field="id"
            ) from exc
        if encabezado.estado == EstadoNominaChoices.ENVIADA_DIAN:
            raise NominaValidationError(
                "No se puede liquidar una nómina enviada a la DIAN",
                field="estado",
            )
        if reintentar_errores:
            NominaDetalle.objects.filter(
                encabezado=encabezado,
                estado=EstadoNominaChoices.BORRADOR,
            ).update(error_liquidacion=None)
        cls._agregar_empleados_faltantes(encabezado)
        cls._quitar_borradores_sin_dias(encabezado)
        detalle = cls._detalle_borrador_siguiente(encabezado)
        if detalle is None:
            return cls._resultado_sin_liquidar(encabezado)
        if encabezado.estado == EstadoNominaChoices.LIQUIDADA:
            raise NominaYaLiquidadaError()
        nombre = detalle.empleado.nombre_completo or ""
        try:
            cls.liquidar_empleado(
                user,
                empleado_id=detalle.empleado_id,
                fecha_inicio=encabezado.fecha_inicio,
                fecha_fin=encabezado.fecha_fin,
                tipo_nomina_id=encabezado.tipo_nomina_id,
            )
        except NominaError as exc:
            mensaje = ""
            if isinstance(exc.detail, dict):
                mensaje = str(exc.detail.get("message") or "")
            if not mensaje:
                mensaje = str(exc)
            NominaDetalle.objects.filter(pk=detalle.pk).update(
                error_liquidacion=mensaje
            )
        cls._sincronizar_estado_encabezado(encabezado, user)
        encabezado.refresh_from_db()
        hecho, total = cls._contadores_progreso(encabezado)
        return ResultadoLiquidarSiguiente(
            encabezado=encabezado,
            hecho=hecho,
            total=total,
            empleado_nombre=nombre,
        )

    @classmethod
    def liquidar_pendientes(
        cls, user: "AbstractUser", encabezado_id: int
    ) -> NominaEncabezado:
        cls.validar_permiso(user)
        try:
            encabezado = NominaEncabezado.objects.get(pk=encabezado_id)
        except NominaEncabezado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Nómina no encontrada", field="id"
            ) from exc
        if encabezado.estado not in (
            EstadoNominaChoices.BORRADOR,
            EstadoNominaChoices.LIQUIDADA_PARCIAL,
        ):
            raise NominaValidationError(
                "No se pueden liquidar pendientes en el estado actual",
                field="estado",
            )
        cls._agregar_empleados_faltantes(encabezado)
        cls._quitar_borradores_sin_dias(encabezado)
        detalles = list(
            NominaDetalle.objects.filter(
                encabezado=encabezado,
                estado=EstadoNominaChoices.BORRADOR,
            ).select_related("empleado")
        )
        cls._liquidar_borradores(user, encabezado, detalles)
        cls._sincronizar_estado_encabezado(encabezado, user)
        encabezado.refresh_from_db()
        return encabezado

    @classmethod
    @atomic_tenant
    def reliquidar_detalle(
        cls,
        user: "AbstractUser",
        encabezado_id: int,
        detalle_id: int,
    ) -> NominaDetalle:
        cls.validar_permiso(user)
        try:
            detalle = NominaDetalle.objects.select_related(
                "encabezado", "empleado"
            ).get(pk=detalle_id, encabezado_id=encabezado_id)
        except NominaDetalle.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Detalle no encontrado", field="id"
            ) from exc
        if detalle.encabezado.estado == EstadoNominaChoices.ENVIADA_DIAN:
            raise NominaValidationError(
                "No se puede reliquidar una nómina enviada a la DIAN",
                field="estado",
            )
        detalle.estado = EstadoNominaChoices.BORRADOR
        detalle.error_liquidacion = None
        detalle.save(update_fields=["estado", "error_liquidacion", "updated_at"])
        from ewoa.nomina.services.pila.generador import PilaGenerador

        aviso = PilaGenerador.marcar_por_reliquidacion(
            detalle.encabezado.fecha_inicio.year,
            detalle.encabezado.fecha_inicio.month,
        )
        nuevo = cls.liquidar_empleado(
            user,
            empleado_id=detalle.empleado_id,
            fecha_inicio=detalle.encabezado.fecha_inicio,
            fecha_fin=detalle.encabezado.fecha_fin,
            tipo_nomina_id=detalle.encabezado.tipo_nomina_id,
        )
        nuevo.pila_aviso = aviso
        return nuevo

    @classmethod
    @atomic_tenant
    def devolver_borrador(
        cls, user: "AbstractUser", encabezado_id: int
    ) -> NominaEncabezado:
        if not user.is_authenticated or not user.has_perm(PERMISO_REABRIR):
            raise NominaPermissionError(
                "No tiene permiso para devolver nómina a borrador"
            )
        try:
            encabezado = NominaEncabezado.objects.get(pk=encabezado_id)
        except NominaEncabezado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Nómina no encontrada", field="id"
            ) from exc
        if encabezado.estado == EstadoNominaChoices.ENVIADA_DIAN:
            raise NominaValidationError(
                "No se puede devolver a borrador una nómina enviada a la DIAN",
                field="estado",
            )
        from ewoa.nomina.services.nomina_interfaz_contabilidad_service import (
            NominaInterfazContabilidadService,
        )

        NominaInterfazContabilidadService.encolar_reversion_si_aplica(user, encabezado)
        encabezado.estado = EstadoNominaChoices.BORRADOR
        encabezado.save(update_fields=["estado", "updated_at"])
        NominaDetalle.objects.filter(encabezado=encabezado).update(
            estado=EstadoNominaChoices.BORRADOR,
            error_liquidacion=None,
        )
        from ewoa.nomina.services.deducciones_service import DeduccionService
        from ewoa.nomina.services.pila.generador import PilaGenerador
        from ewoa.nomina.services.provision_service import ProvisionService

        DeduccionService.revertir_encabezado(encabezado)
        ProvisionService.revertir_encabezado(encabezado)
        PilaGenerador.marcar_por_reliquidacion(
            encabezado.fecha_inicio.year,
            encabezado.fecha_inicio.month,
        )
        return encabezado
