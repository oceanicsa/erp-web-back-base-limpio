"""Archivo plano Anexo Técnico 2 v30: tipo 1 y tipo 2 (registros 01 y 02)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

LARGO_TIPO1 = 567
LARGO_REG_01 = 359
LARGO_REG_02 = 693


def _texto(valor: object, largo: int) -> str:
    texto = "" if valor is None else str(valor)
    return texto.ljust(largo)[:largo]


def _numero(valor: object, largo: int) -> str:
    texto = "0" if valor in (None, "") else str(valor)
    if len(texto) > largo:
        raise ValueError(f"El valor {texto} no cabe en {largo} dígitos")
    return texto.rjust(largo, "0")


def _campo(valor: object, largo: int, tipo: str) -> str:
    if tipo == "N":
        return _numero(valor, largo)
    return _texto(valor, largo)


def _tarifa(porcentaje: Decimal) -> str:
    """Porcentaje de ley (16) → '0.16000' (7)."""
    tasa = (Decimal(porcentaje) / Decimal("100")).quantize(Decimal("0.00000"))
    return f"{tasa:.5f}"


def _pesos(valor: Decimal) -> str:
    entero = int(Decimal(valor).to_integral_value())
    if entero < 0:
        entero = 0
    return str(entero)


def _flag(activo: bool) -> str:
    return "X" if activo else ""


@dataclass
class DatosAportante:
    razon_social: str
    nit: str
    digito: str
    codigo_arl: str = ""
    clase_aportante: str = "B"
    naturaleza: str = "2"
    tipo_persona: str = "J"
    direccion: str = ""


@dataclass
class LineaCotizante:
    secuencia: int
    tipo_documento: str
    identificacion: str
    tipo_cotizante: str
    subtipo_cotizante: str = "0"
    departamento: str = ""
    municipio: str = ""
    apellido1: str = ""
    apellido2: str = ""
    nombre1: str = ""
    nombre2: str = ""
    ingreso: bool = False
    retiro: bool = False
    incapacidad: bool = False
    licencia_maternidad: bool = False
    dias_irp: int = 0
    sln: bool = False
    variacion_salario: bool = False
    vacaciones: bool = False
    marca_vac_lr: str = ""
    codigo_afp: str = ""
    codigo_eps: str = ""
    codigo_ccf: str = ""
    dias_pension: int = 0
    dias_salud: int = 0
    dias_riesgos: int = 0
    dias_ccf: int = 0
    salario_basico: Decimal = Decimal("0")
    tipo_salario: str = "F"
    ibc: Decimal = Decimal("0")
    ibc_pension: Decimal | None = None
    ibc_salud: Decimal | None = None
    ibc_arl: Decimal | None = None
    ibc_ccf: Decimal | None = None
    tarifa_pension: Decimal = Decimal("0")
    cotizacion_pension: Decimal = Decimal("0")
    tarifa_salud: Decimal = Decimal("0")
    cotizacion_salud: Decimal = Decimal("0")
    tarifa_arl: Decimal = Decimal("0")
    cotizacion_arl: Decimal = Decimal("0")
    tarifa_ccf: Decimal = Decimal("0")
    cotizacion_ccf: Decimal = Decimal("0")
    tarifa_sena: Decimal = Decimal("0")
    cotizacion_sena: Decimal = Decimal("0")
    tarifa_icbf: Decimal = Decimal("0")
    cotizacion_icbf: Decimal = Decimal("0")
    fsp_solidaridad: Decimal = Decimal("0")
    fsp_subsistencia: Decimal = Decimal("0")
    ibc_parafiscales: Decimal = Decimal("0")
    exonerado: bool = False


@dataclass
class PlanillaArchivo:
    anio: int
    mes: int
    aportante: DatosAportante
    lineas: list[LineaCotizante] = field(default_factory=list)
    tipo: str = "E"


def armar_archivo_tipo1(datos: DatosAportante) -> str:
    campos = [(largo, tipo) for largo, tipo in _SPEC_TIPO1]
    valores = {
        1: datos.razon_social,
        2: "NI",
        3: datos.nit,
        4: datos.digito or "0",
        7: datos.clase_aportante or "B",
        8: datos.naturaleza or "2",
        9: datos.tipo_persona or "J",
        10: "U",
        11: datos.direccion,
        30: "1",
        33: "N",
        34: "N",
    }
    linea = "".join(
        _campo(valores.get(i + 1, ""), largo, tipo)
        for i, (largo, tipo) in enumerate(campos)
    )
    if len(linea) != LARGO_TIPO1:
        raise ValueError(
            f"Archivo tipo 1 mide {len(linea)}, se esperaban {LARGO_TIPO1}"
        )
    return linea


def _periodo(anio: int, mes: int) -> str:
    return f"{anio:04d}-{mes:02d}"


def _mes_siguiente(anio: int, mes: int) -> str:
    if mes == 12:
        return _periodo(anio + 1, 1)
    return _periodo(anio, mes + 1)


def armar_registro_01(planilla: PlanillaArchivo) -> str:
    datos = planilla.aportante
    valores = {
        1: "01",
        2: "1",
        3: "1",
        4: datos.razon_social,
        5: "NI",
        6: datos.nit,
        7: datos.digito or "0",
        8: planilla.tipo or "E",
        11: "U",
        14: datos.codigo_arl,
        15: _periodo(planilla.anio, planilla.mes),
        16: _mes_siguiente(planilla.anio, planilla.mes),
    }
    linea = "".join(
        _campo(valores.get(i + 1, ""), largo, tipo)
        for i, (largo, tipo) in enumerate(_SPEC_REG01)
    )
    if len(linea) != LARGO_REG_01:
        raise ValueError(f"Registro 01 mide {len(linea)}, se esperaban {LARGO_REG_01}")
    return linea


def armar_registro_02(linea: LineaCotizante) -> str:
    ibc_pension = linea.ibc if linea.ibc_pension is None else linea.ibc_pension
    ibc_salud = linea.ibc if linea.ibc_salud is None else linea.ibc_salud
    ibc_arl = linea.ibc if linea.ibc_arl is None else linea.ibc_arl
    ibc_ccf = linea.ibc if linea.ibc_ccf is None else linea.ibc_ccf
    valores = {
        1: "02",
        2: str(linea.secuencia),
        3: linea.tipo_documento,
        4: linea.identificacion,
        5: linea.tipo_cotizante,
        6: linea.subtipo_cotizante or "0",
        9: linea.departamento,
        10: linea.municipio,
        11: linea.apellido1,
        12: linea.apellido2,
        13: linea.nombre1,
        14: linea.nombre2,
        15: _flag(linea.ingreso),
        16: _flag(linea.retiro),
        23: _flag(linea.variacion_salario),
        24: _flag(linea.sln),
        25: _flag(linea.incapacidad),
        26: _flag(linea.licencia_maternidad),
        30: str(linea.dias_irp or ""),
        27: (linea.marca_vac_lr or _flag(linea.vacaciones))[:1],
        31: linea.codigo_afp,
        33: linea.codigo_eps,
        35: linea.codigo_ccf,
        36: str(linea.dias_pension),
        37: str(linea.dias_salud),
        38: str(linea.dias_riesgos),
        39: str(linea.dias_ccf),
        40: _pesos(linea.salario_basico),
        41: linea.tipo_salario or "F",
        42: _pesos(ibc_pension),
        43: _pesos(ibc_salud),
        44: _pesos(ibc_arl),
        45: _pesos(ibc_ccf),
        46: _tarifa(linea.tarifa_pension),
        47: _pesos(linea.cotizacion_pension),
        50: _pesos(linea.cotizacion_pension),
        51: _pesos(linea.fsp_solidaridad),
        52: _pesos(linea.fsp_subsistencia),
        54: _tarifa(linea.tarifa_salud),
        55: _pesos(linea.cotizacion_salud),
        61: _tarifa(linea.tarifa_arl),
        63: _pesos(linea.cotizacion_arl),
        64: _tarifa(linea.tarifa_ccf),
        65: _pesos(linea.cotizacion_ccf),
        66: _tarifa(linea.tarifa_sena),
        67: _pesos(linea.cotizacion_sena),
        68: _tarifa(linea.tarifa_icbf),
        69: _pesos(linea.cotizacion_icbf),
        76: "S" if linea.exonerado else "N",
        95: _pesos(linea.ibc_parafiscales or linea.ibc),
    }
    texto = "".join(
        _campo(valores.get(i + 1, ""), largo, tipo)
        for i, (largo, tipo) in enumerate(_SPEC_REG02)
    )
    if len(texto) != LARGO_REG_02:
        raise ValueError(f"Registro 02 mide {len(texto)}, se esperaban {LARGO_REG_02}")
    return texto


def armar_archivo_tipo2(planilla: PlanillaArchivo) -> str:
    lineas = [armar_registro_01(planilla)]
    lineas.extend(armar_registro_02(linea) for linea in planilla.lineas)
    return "\n".join(lineas)


def validar_archivo_tipo2(contenido: str) -> list[str]:
    errores: list[str] = []
    filas = [fila for fila in contenido.splitlines() if fila != ""]
    if not filas:
        return ["El archivo tipo 2 está vacío."]
    if not filas[0].startswith("01"):
        errores.append("El archivo tipo 2 debe empezar con el registro 01.")
    if len(filas[0]) != LARGO_REG_01:
        errores.append(
            f"El registro 01 mide {len(filas[0])}; se esperaban {LARGO_REG_01}."
        )
    for indice, fila in enumerate(filas[1:], start=2):
        if fila.startswith("03"):
            errores.append("El aportante no envía registros de totales (03).")
        elif not fila.startswith("02"):
            errores.append(f"La línea {indice} no es un registro 02.")
        if len(fila) != LARGO_REG_02:
            errores.append(
                f"La línea {indice} mide {len(fila)}; se esperaban {LARGO_REG_02}."
            )
    return errores


_SPEC_TIPO1 = [
    (200, "A"),
    (2, "A"),
    (16, "A"),
    (1, "N"),
    (10, "A"),
    (40, "A"),
    (1, "A"),
    (1, "N"),
    (1, "A"),
    (1, "A"),
    (40, "A"),
    (3, "A"),
    (2, "A"),
    (4, "N"),
    (10, "N"),
    (10, "N"),
    (60, "A"),
    (16, "A"),
    (1, "N"),
    (2, "A"),
    (20, "A"),
    (30, "A"),
    (20, "A"),
    (30, "A"),
    (10, "A"),
    (1, "N"),
    (10, "A"),
    (2, "N"),
    (7, "N"),
    (2, "N"),
    (10, "A"),
    (2, "A"),
    (1, "A"),
    (1, "A"),
]

_SPEC_REG01 = [
    (2, "N"),
    (1, "N"),
    (4, "N"),
    (200, "A"),
    (2, "A"),
    (16, "A"),
    (1, "N"),
    (1, "A"),
    (10, "N"),
    (10, "A"),
    (1, "A"),
    (10, "A"),
    (40, "A"),
    (6, "A"),
    (7, "A"),
    (7, "A"),
    (10, "N"),
    (10, "A"),
    (5, "N"),
    (12, "N"),
    (2, "N"),
    (2, "N"),
]

_SPEC_REG02 = [
    (2, "N"),
    (5, "N"),
    (2, "A"),
    (16, "A"),
    (2, "N"),
    (2, "N"),
    (1, "A"),
    (1, "A"),
    (2, "A"),
    (3, "A"),
    (20, "A"),
    (30, "A"),
    (20, "A"),
    (30, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (1, "A"),
    (2, "N"),
    (6, "A"),
    (6, "A"),
    (6, "A"),
    (6, "A"),
    (6, "A"),
    (2, "N"),
    (2, "N"),
    (2, "N"),
    (2, "N"),
    (9, "N"),
    (1, "A"),
    (9, "N"),
    (9, "N"),
    (9, "N"),
    (9, "N"),
    (7, "N"),
    (9, "N"),
    (9, "N"),
    (9, "N"),
    (9, "N"),
    (9, "N"),
    (9, "N"),
    (9, "N"),
    (7, "N"),
    (9, "N"),
    (9, "N"),
    (15, "A"),
    (9, "N"),
    (15, "A"),
    (9, "N"),
    (9, "N"),
    (9, "N"),
    (9, "N"),
    (7, "N"),
    (9, "N"),
    (7, "N"),
    (9, "N"),
    (7, "N"),
    (9, "N"),
    (7, "N"),
    (9, "N"),
    (7, "N"),
    (9, "N"),
    (2, "A"),
    (16, "A"),
    (1, "A"),
    (6, "A"),
    (1, "A"),
    (1, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (10, "A"),
    (9, "N"),
    (3, "N"),
    (10, "A"),
    (7, "N"),
]
