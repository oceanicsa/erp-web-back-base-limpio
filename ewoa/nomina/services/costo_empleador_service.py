"""
Consulta el costo empleador ya liquidado de un mes.
"""

from __future__ import annotations

from decimal import Decimal

from ewoa.nomina.models import EstadoNominaChoices, NominaDetalle
from ewoa.nomina.services.motor.constantes import CODIGOS_COSTO_EMPLEADOR
from ewoa.nomina.services.pila.generador import periodo_del_mes

CERO = Decimal("0")


class CostoEmpleadorService:
    @classmethod
    def consultar(cls, anio: int, mes: int) -> list[dict]:
        inicio, fin = periodo_del_mes(anio, mes)
        detalles = (
            NominaDetalle.objects.filter(
                estado=EstadoNominaChoices.LIQUIDADA,
                encabezado__fecha_inicio__gte=inicio,
                encabezado__fecha_inicio__lte=fin,
            )
            .select_related("empleado")
            .prefetch_related("conceptos_calculados")
            .order_by("empleado_id", "id")
        )
        filas: dict[int, dict] = {}
        for detalle in detalles:
            fila = filas.get(detalle.empleado_id)
            if fila is None:
                fila = {
                    "empleado": detalle.empleado_id,
                    "empleado_nombre": str(detalle.empleado),
                    "exonerado": False,
                    "ibc_empleador": CERO,
                    "lineas": dict.fromkeys(CODIGOS_COSTO_EMPLEADOR, CERO),
                }
                filas[detalle.empleado_id] = fila
            bases = detalle.bases_liquidacion or {}
            if bases.get("exonerado"):
                fila["exonerado"] = True
            fila["ibc_empleador"] += detalle.ibc_empleador or CERO
            for concepto in detalle.conceptos_calculados.all():
                if concepto.codigo in fila["lineas"]:
                    fila["lineas"][concepto.codigo] += Decimal(concepto.valor)
        return list(filas.values())
