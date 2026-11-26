"""
Motor — líneas contables propuestas desde nómina liquidada.
"""

# pylint: disable=too-many-instance-attributes,too-many-locals

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.db.models import Prefetch
from django.utils.translation import gettext as _

from ewoa.contabilidad.constants.nomina_contabilidad import (
    CODIGO_CONTRAPARTIDA_DIFERENCIA,
    CODIGOS_ENTIDAD_ARL,
    CODIGOS_ENTIDAD_CCF,
    CODIGOS_ENTIDAD_ICBF,
    CODIGOS_ENTIDAD_PENSION,
    CODIGOS_ENTIDAD_SALUD,
    CODIGOS_ENTIDAD_SENA,
    TERCERO_EMPLEADO,
    TERCERO_ENTIDAD,
    TIPO_REGLA_CONTRAPARTIDA,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.nomina_regla_contable import NominaReglaContable
from ewoa.contabilidad.services.nomina_contabilidad_catalogo_service import (
    bloque_para_codigo,
    tipos_regla_para_concepto,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable
from ewoa.nomina.models.contrato import ContratoEmpleado
from ewoa.nomina.models.liquidacion import (
    EstadoNominaChoices,
    NominaDetalle,
    NominaEncabezado,
)


def _split_debito_credito(valor: Decimal, naturaleza: str) -> tuple[Decimal, Decimal]:
    if naturaleza == "D":
        return valor, Decimal("0")
    return Decimal("0"), valor


@dataclass
class LineaPropuestaNomina:
    bloque: str
    centro_costo_id: int
    codigo_concepto: str
    cuenta_contable_id: int
    naturaleza: str
    valor: Decimal
    tercero_id: int | None
    empleado_id: int | None
    descripcion: str
    detalle_id: int
    regla_id: int | None = None


@dataclass
class ResultadoMotorNomina:
    bloques: dict[str, list[LineaPropuestaNomina]] = field(default_factory=dict)
    pendientes: list[dict] = field(default_factory=list)
    totales_debito: dict[str, Decimal] = field(default_factory=dict)
    totales_credito: dict[str, Decimal] = field(default_factory=dict)
    diferencia: dict[str, Decimal] = field(default_factory=dict)


def _tercero_empleado(detalle: NominaDetalle) -> int | None:
    emp = detalle.empleado
    tid = getattr(emp, "tercero_id", None)
    return int(tid) if tid else None


def _tercero_entidad(detalle: NominaDetalle, codigo: str) -> int | None:
    contrato = getattr(detalle.empleado, "contrato_vigente", None)
    if contrato is None:
        contratos = list(detalle.empleado.contratos.all())
        contratos.sort(key=lambda c: c.fecha_ingreso, reverse=True)
        contrato = contratos[0] if contratos else None
    if contrato is None:
        return None
    entidad = None
    if codigo in CODIGOS_ENTIDAD_SALUD:
        entidad = contrato.entidad_eps
    elif codigo in CODIGOS_ENTIDAD_PENSION:
        entidad = contrato.entidad_afp
    elif codigo in CODIGOS_ENTIDAD_ARL:
        entidad = contrato.entidad_arl
    elif codigo in CODIGOS_ENTIDAD_CCF:
        entidad = contrato.entidad_ccf
    elif codigo in CODIGOS_ENTIDAD_SENA or codigo in CODIGOS_ENTIDAD_ICBF:
        # Sin entidad SENA/ICBF en contrato: se usa CCF (parafiscal).
        entidad = contrato.entidad_ccf
    if entidad is None:
        return None
    tid = getattr(entidad, "tercero_id", None)
    return int(tid) if tid else None


def _resolver_tercero(detalle: NominaDetalle, modo: str, codigo: str) -> int | None:
    if modo == TERCERO_EMPLEADO:
        return _tercero_empleado(detalle)
    if modo == TERCERO_ENTIDAD:
        return _tercero_entidad(detalle, codigo)
    return None


def _regla_lookup(
    cc_id: int,
    bloque: str,
    codigo: str,
    tipo_regla: str,
    cache: dict,
) -> NominaReglaContable | None:
    clave = (cc_id, bloque, codigo, tipo_regla)
    if clave in cache:
        return cache[clave]
    regla = (
        NominaReglaContable.objects.filter(
            centro_costo_id=cc_id,
            bloque=bloque,
            codigo_concepto=codigo,
            tipo_regla=tipo_regla,
            activo=True,
        )
        .select_related("cuenta_contable")
        .first()
    )
    cache[clave] = regla
    return regla


class MotorReglasNomina:
    @classmethod
    def generar(cls, encabezado: NominaEncabezado) -> ResultadoMotorNomina:
        resultado = ResultadoMotorNomina()
        cache_reglas: dict = {}
        cache_tipos_regla: dict[tuple[str, str], list[str]] = {}
        contratos_qs = ContratoEmpleado.objects.order_by("-fecha_ingreso")
        detalles = (
            NominaDetalle.objects.filter(
                encabezado=encabezado,
                estado=EstadoNominaChoices.LIQUIDADA,
            )
            .select_related("empleado", "centro_costo")
            .prefetch_related(
                "conceptos_calculados__concepto",
                Prefetch("empleado__contratos", queryset=contratos_qs),
            )
        )
        for detalle in detalles:
            cc_id = detalle.centro_costo_id
            if not cc_id:
                resultado.pendientes.append(
                    {
                        "tipo": "sin_cc",
                        "detalle_id": detalle.pk,
                        "empleado_id": detalle.empleado_id,
                        "mensaje": _("Empleado sin centro de costo en liquidación."),
                    }
                )
                continue
            for linea in detalle.conceptos_calculados.all():
                valor = normalizar_monto_contable(linea.valor)
                if valor == 0:
                    continue
                concepto = linea.concepto
                bloque = bloque_para_codigo(linea.codigo, concepto)
                if bloque is None:
                    continue
                clave_tipos = (linea.codigo, bloque)
                if clave_tipos not in cache_tipos_regla:
                    cache_tipos_regla[clave_tipos] = tipos_regla_para_concepto(
                        linea.codigo, bloque
                    )
                tipos = cache_tipos_regla[clave_tipos]
                for tipo_regla in tipos:
                    monto = valor
                    regla = _regla_lookup(
                        cc_id, bloque, linea.codigo, tipo_regla, cache_reglas
                    )
                    if regla is None or not regla.configurado:
                        resultado.pendientes.append(
                            {
                                "tipo": "sin_regla",
                                "bloque": bloque,
                                "centro_costo_id": cc_id,
                                "codigo": linea.codigo,
                                "tipo_regla": tipo_regla,
                            }
                        )
                        continue
                    tercero_id = _resolver_tercero(
                        detalle, regla.tercero_modo, linea.codigo
                    )
                    desc = f"{linea.nombre} — {detalle.empleado}"
                    propuesta = LineaPropuestaNomina(
                        bloque=bloque,
                        centro_costo_id=cc_id,
                        codigo_concepto=linea.codigo,
                        cuenta_contable_id=int(regla.cuenta_contable_id),
                        naturaleza=regla.naturaleza,
                        valor=monto,
                        tercero_id=tercero_id,
                        empleado_id=detalle.empleado_id,
                        descripcion=desc[:250],
                        detalle_id=detalle.pk,
                        regla_id=regla.pk,
                    )
                    resultado.bloques.setdefault(bloque, []).append(propuesta)
        cls._cuadrar_y_diferencia(resultado, cache_reglas)
        return resultado

    @classmethod
    def _cuadrar_y_diferencia(cls, resultado: ResultadoMotorNomina, cache: dict):
        for bloque, lineas in resultado.bloques.items():
            cc_set = {ln.centro_costo_id for ln in lineas}
            for cc_id in sorted(cc_set):
                deb_cc = Decimal("0")
                cred_cc = Decimal("0")
                for ln in lineas:
                    if ln.centro_costo_id != cc_id:
                        continue
                    d, c = _split_debito_credito(ln.valor, ln.naturaleza)
                    deb_cc += d
                    cred_cc += c
                dif_cc = deb_cc - cred_cc
                if dif_cc == 0:
                    continue
                regla = _regla_lookup(
                    cc_id,
                    bloque,
                    CODIGO_CONTRAPARTIDA_DIFERENCIA,
                    TIPO_REGLA_CONTRAPARTIDA,
                    cache,
                )
                if regla is None or not regla.configurado:
                    resultado.pendientes.append(
                        {
                            "tipo": "sin_contrapartida",
                            "bloque": bloque,
                            "centro_costo_id": cc_id,
                        }
                    )
                    continue
                nat = "D" if dif_cc < 0 else "C"
                monto = abs(dif_cc)
                lineas.append(
                    LineaPropuestaNomina(
                        bloque=bloque,
                        centro_costo_id=cc_id,
                        codigo_concepto=CODIGO_CONTRAPARTIDA_DIFERENCIA,
                        cuenta_contable_id=int(regla.cuenta_contable_id),
                        naturaleza=nat,
                        valor=monto,
                        tercero_id=None,
                        empleado_id=None,
                        descripcion=str(_("Contrapartida diferencia nómina")),
                        detalle_id=0,
                        regla_id=regla.pk,
                    )
                )
            deb = Decimal("0")
            cred = Decimal("0")
            for ln in lineas:
                d, c = _split_debito_credito(ln.valor, ln.naturaleza)
                deb += d
                cred += c
            resultado.totales_debito[bloque] = deb
            resultado.totales_credito[bloque] = cred
            resultado.diferencia[bloque] = deb - cred

    @staticmethod
    def linea_a_payload(
        linea: LineaPropuestaNomina, documento_ct_id: int
    ) -> dict[str, Any]:
        nat = (
            DebitoCreditoChoices.DEBITO
            if linea.naturaleza == "D"
            else DebitoCreditoChoices.CREDITO
        )
        payload: dict[str, Any] = {
            "documento": documento_ct_id,
            "cuenta_contable": linea.cuenta_contable_id,
            "valor_movimiento": str(normalizar_monto_contable(linea.valor)),
            "debito_credito": nat,
            "observaciones": (linea.descripcion or "")[:250],
            "regla_motor": {
                "origen": "nomina",
                "bloque": linea.bloque,
                "codigo_concepto": linea.codigo_concepto,
                "regla_id": linea.regla_id,
            },
        }
        if linea.tercero_id is not None:
            payload["tercero"] = linea.tercero_id
        if linea.centro_costo_id:
            payload["centro_costo"] = linea.centro_costo_id
        return payload
