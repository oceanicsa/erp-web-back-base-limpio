"""
Filas de Excel y PDF para los listados de nómina que no usan el catálogo.
"""

from __future__ import annotations

from decimal import Decimal

from django.utils import timezone

from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import DotacionEntrega, Embargo, Prestamo
from ewoa.nomina.serializers.deducciones import anotar_pagado
from ewoa.nomina.services.costo_empleador_service import CostoEmpleadorService
from ewoa.nomina.services.dotacion_service import DotacionService
from ewoa.nomina.services.provision_service import CODIGOS, ProvisionService

NOMBRES_PROVISION = {
    "CESANTIAS": "Cesantías",
    "INT_CESANTIAS": "Intereses",
    "PRIMA": "Prima",
    "VACACIONES_PROV": "Vacaciones",
}


def _columna(llave: str, titulo: str, ancho: int, **extra) -> ExportarColumnaProp:
    return ExportarColumnaProp(
        llave=llave,
        titulo=titulo,
        ancho_porcentaje=ancho,
        **extra,
    )


def _numero(llave: str, titulo: str, ancho: int) -> ExportarColumnaProp:
    return _columna(llave, titulo, ancho, es_numero_formateado=True)


def _fecha(llave: str, titulo: str, ancho: int) -> ExportarColumnaProp:
    return _columna(llave, titulo, ancho, es_fecha=True)


def _dia_local(momento):
    if timezone.is_aware(momento):
        momento = timezone.localtime(momento)
    return momento.date()


def empleado_filtrado(request) -> int | None:
    valor = request.query_params.get("empleado")
    if valor in (None, ""):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError) as exc:
        raise NominaValidationError(
            "El empleado no es válido", field="empleado"
        ) from exc


def anio_mes(request) -> tuple[int, int]:
    try:
        anio = int(request.query_params.get("anio") or 0)
        mes = int(request.query_params.get("mes") or 0)
    except (TypeError, ValueError):
        anio, mes = 0, 0
    if anio < 2000 or not 1 <= mes <= 12:
        raise NominaValidationError(
            "Indique año y mes de la nómina liquidada", field="mes"
        )
    return anio, mes


def listado_prestamos(empleado_id: int | None = None):
    columnas = [
        _columna("empleado_nombre", "Empleado", 28),
        _fecha("fecha", "Fecha", 14),
        _numero("monto", "Monto", 16),
        _numero("saldo", "Saldo", 16),
        _numero("cuota", "Cuota", 14),
        _columna("activo", "Activo", 12),
    ]
    qs = Prestamo.objects.select_related("empleado").order_by("id")
    if empleado_id is not None:
        qs = qs.filter(empleado_id=empleado_id)
    filas = [
        {
            "empleado_nombre": str(prestamo.empleado),
            "fecha": prestamo.fecha_inicio or _dia_local(prestamo.created_at),
            "monto": prestamo.monto,
            "saldo": prestamo.saldo,
            "cuota": prestamo.cuota,
            "activo": prestamo.activo,
        }
        for prestamo in qs
    ]
    return "Préstamos", "prestamos", columnas, filas


def listado_embargos(empleado_id: int | None = None):
    columnas = [
        _columna("empleado_nombre", "Empleado", 18),
        _fecha("fecha", "Fecha", 12),
        _columna("modo", "Modo", 10),
        _numero("valor", "Valor", 10),
        _numero("pagado", "Descontado", 10),
        _numero("saldo_pendiente", "Pendiente", 10),
        _columna("prioridad", "Orden", 8),
        _columna("beneficiario_nombre", "Beneficiario", 14),
        _columna("activo", "Activo", 8),
    ]
    qs = anotar_pagado(
        Embargo.objects.select_related("empleado", "beneficiario").order_by(
            "prioridad", "id"
        )
    )
    if empleado_id is not None:
        qs = qs.filter(empleado_id=empleado_id)
    filas = [
        {
            "empleado_nombre": str(embargo.empleado),
            "fecha": _dia_local(embargo.created_at),
            "modo": embargo.get_modo_display(),
            "valor": embargo.valor,
            "pagado": embargo.pagado_total,
            "prioridad": embargo.prioridad,
            "beneficiario_nombre": str(embargo.beneficiario),
            "saldo_pendiente": embargo.saldo_pendiente,
            "activo": embargo.activo,
        }
        for embargo in qs
    ]
    return "Embargos", "embargos", columnas, filas


def listado_provisiones(empleado_id: int | None):
    columnas = [
        _columna("registro", "Registro", 10),
        _columna("empleado_nombre", "Empleado", 22),
        _columna("concepto", "Concepto", 14),
        _numero("causado", "Causado", 12),
        _numero("pagado", "Pagado", 12),
        _numero("saldo", "Saldo", 12),
        _columna("anio", "Año", 6),
        _columna("mes", "Mes", 6),
        _numero("valor", "Valor", 6),
    ]
    filas: list[dict] = []
    for persona in ProvisionService.consultar(empleado_id):
        nombre = persona["empleado_nombre"]
        for codigo in CODIGOS:
            saldo = persona["saldos"][codigo]
            filas.append(
                {
                    "registro": "Saldo",
                    "empleado_nombre": nombre,
                    "concepto": NOMBRES_PROVISION.get(codigo, codigo),
                    "causado": Decimal(saldo["causado"]),
                    "pagado": Decimal(saldo["pagado"]),
                    "saldo": Decimal(saldo["saldo"]),
                    "anio": "",
                    "mes": "",
                    "valor": "",
                }
            )
        for pago in persona["pagos"]:
            codigo = pago["codigo"]
            filas.append(
                {
                    "registro": "Pago",
                    "empleado_nombre": nombre,
                    "concepto": NOMBRES_PROVISION.get(codigo, codigo),
                    "causado": "",
                    "pagado": "",
                    "saldo": "",
                    "anio": pago["anio"],
                    "mes": pago["mes"],
                    "valor": Decimal(pago["valor"]),
                }
            )
    return "Provisiones", "provisiones", columnas, filas


def listado_dotacion(empleado_id: int | None = None):
    columnas = [
        _columna("empleado_nombre", "Empleado", 40),
        _fecha("fecha", "Fecha", 20),
        _columna("descripcion", "Descripción", 28),
        _numero("valor", "Valor", 16),
    ]
    entregas = DotacionService.listar(empleado_id)
    filas = [
        {
            "empleado_nombre": _nombre_dotacion(entrega),
            "fecha": entrega.fecha,
            "descripcion": entrega.descripcion,
            "valor": entrega.valor,
        }
        for entrega in entregas
    ]
    return "Dotación", "dotacion", columnas, filas


def listado_novedades_pila(novedades):
    columnas = [
        _columna("tipo_codigo", "Tipo", 10),
        _columna("tipo_descripcion", "Descripción", 22),
        _columna("empleado_nombre", "Empleado", 24),
        _fecha("fecha_inicio", "Inicio", 12),
        _fecha("fecha_fin", "Fin", 12),
        _columna("dias", "Días", 8),
        _columna("anio", "Año", 6),
        _columna("mes", "Mes", 6),
    ]
    filas = [
        {
            "tipo_codigo": novedad.tipo.codigo,
            "tipo_descripcion": novedad.tipo.descripcion,
            "empleado_nombre": str(novedad.empleado),
            "fecha_inicio": novedad.fecha_inicio,
            "fecha_fin": novedad.fecha_fin,
            "dias": novedad.dias,
            "anio": novedad.anio,
            "mes": novedad.mes,
        }
        for novedad in novedades
    ]
    return "Novedades PILA", "novedades-pila", columnas, filas


def listado_costo(anio: int, mes: int):
    columnas = [
        _columna("empleado_nombre", "Empleado", 24),
        _columna("exonerado", "Exonerado", 12),
        _numero("ibc_empleador", "IBC", 12),
        _numero("salud", "Salud", 10),
        _numero("pension", "Pensión", 10),
        _numero("arl", "ARL", 8),
        _numero("sena", "SENA", 8),
        _numero("icbf", "ICBF", 8),
        _numero("ccf", "CCF", 8),
    ]
    filas = []
    for fila in CostoEmpleadorService.consultar(anio, mes):
        lineas = fila["lineas"]
        filas.append(
            {
                "empleado_nombre": fila["empleado_nombre"],
                "exonerado": bool(fila["exonerado"]),
                "ibc_empleador": fila["ibc_empleador"],
                "salud": lineas.get("SALUD_PAT") or Decimal("0"),
                "pension": lineas.get("PENSION_PAT") or Decimal("0"),
                "arl": lineas.get("ARL") or Decimal("0"),
                "sena": lineas.get("SENA") or Decimal("0"),
                "icbf": lineas.get("ICBF") or Decimal("0"),
                "ccf": lineas.get("CCF") or Decimal("0"),
            }
        )
    return "Costo empleador", "costo-empleador", columnas, filas


def _nombre_dotacion(entrega: DotacionEntrega) -> str:
    empleado = entrega.empleado
    return (empleado.nombre_completo or str(empleado)).strip()
