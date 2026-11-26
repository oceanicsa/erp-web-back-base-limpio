"""Planos de pago. Las posiciones salen de las filas de muestra del banco.

La cabecera de los PAB y de SAP trae el NIT, la fecha de fin, la cantidad
de detalles y el total en centavos. La muestra no trae una columna aparte
para la cuenta pagadora, así que esa cuenta queda en la configuración y
no se escribe en una posición no verificada.
"""

from __future__ import annotations

from datetime import date


def _ljust(valor: object, largo: int) -> str:
    return str(valor or "")[:largo].ljust(largo)


def _zfill(valor: object, largo: int) -> str:
    digitos = "".join(caracter for caracter in str(valor or "") if caracter.isdigit())
    if not digitos:
        digitos = "0"
    return digitos[-largo:].rjust(largo, "0")


def _poner(linea: list[str], inicio: int, texto: str) -> None:
    for indice, caracter in enumerate(texto):
        linea[inicio + indice] = caracter


def _blanco(largo: int) -> list[str]:
    return [" "] * largo


def _fecha(valor: date) -> str:
    return valor.strftime("%Y%m%d")


def _fecha_corta(valor: date) -> str:
    return valor.strftime("%y%m%d")


def cabecera_pab1(nit: str, fecha: date, cantidad: int, total_centavos: int) -> str:
    linea = _blanco(115)
    _poner(linea, 0, "1")
    _poner(linea, 1, _zfill(nit, 15))
    _poner(linea, 16, "I")
    _poner(linea, 32, "225")
    _poner(linea, 35, _ljust("PagoNomina", 10))
    _poner(linea, 45, _fecha(fecha))
    _poner(linea, 53, "A")
    _poner(linea, 55, _fecha(fecha))
    _poner(linea, 63, _zfill(cantidad, 6))
    _poner(linea, 86, _zfill(total_centavos, 15))
    _poner(linea, 101, "00")
    _poner(linea, 103, "BANCOLOMBIAD")
    return "".join(linea)


def _cuenta_pab1(cuenta: str) -> str:
    """La ventana de 20 guarda 11 dígitos. El duodécimo no entra.

    Davivienda lleva la cuenta de 12. El plano aceptado deja fuera el
    último dígito y rellena con ceros a la izquierda.
    """
    digitos = "".join(caracter for caracter in str(cuenta or "") if caracter.isdigit())
    if len(digitos) > 11:
        digitos = digitos[:-1]
    if not digitos:
        digitos = "0"
    return digitos[-20:].rjust(20, "0")


def detalle_pab1(
    *,
    identificacion: str,
    nombre: str,
    cuenta: str,
    centavos: int,
) -> str:
    linea = _blanco(121)
    _poner(linea, 0, "6")
    _poner(linea, 1, _ljust(identificacion, 15))
    _poner(linea, 16, _ljust(nombre, 30))
    _poner(linea, 46, _cuenta_pab1(cuenta))
    _poner(linea, 73, "37")
    _poner(linea, 75, _zfill(centavos, 15))
    _poner(linea, 109, _ljust(identificacion, 12))
    return "".join(linea)


def cabecera_pab2(nit: str, fecha: date, cantidad: int, total_centavos: int) -> str:
    linea = _blanco(264)
    _poner(linea, 0, "1")
    _poner(linea, 1, _zfill(nit, 15))
    _poner(linea, 16, "I")
    _poner(linea, 32, "225")
    _poner(linea, 35, _ljust("PagoNomina", 10))
    _poner(linea, 45, _fecha(fecha))
    _poner(linea, 53, "A")
    _poner(linea, 55, _fecha(fecha))
    _poner(linea, 63, _zfill(cantidad, 6))
    _poner(linea, 88, _zfill(total_centavos, 15))
    _poner(linea, 103, "BANCOLOMBIAD")
    return "".join(linea)


def detalle_pab2(
    *,
    identificacion: str,
    nombre: str,
    cuenta: str,
    centavos: int,
    fecha: date,
) -> str:
    linea = _blanco(264)
    _poner(linea, 0, "6")
    _poner(linea, 1, _ljust(identificacion, 15))
    _poner(linea, 16, _ljust(nombre, 30))
    _poner(linea, 46, _zfill(cuenta, 21))
    # La S es igual en todas las filas. La ruta del banco, antes, cambia.
    _poner(linea, 72, "S")
    _poner(linea, 73, "37")
    _poner(linea, 77, _zfill(centavos, 15))
    _poner(linea, 92, _fecha(fecha))
    _poner(linea, 100, _ljust(identificacion, 15))
    return "".join(linea)


_MESES = (
    "ENE",
    "FEB",
    "MAR",
    "ABR",
    "MAY",
    "JUN",
    "JUL",
    "AGO",
    "SEP",
    "OCT",
    "NOV",
    "DIC",
)


def _etiqueta_nomina(fecha: date) -> str:
    return f"NOM {fecha.day:02d} {_MESES[fecha.month - 1]}"


def cabecera_pab3(nit: str, fecha: date, cantidad: int, total_centavos: int) -> str:
    linea = _blanco(264)
    _poner(linea, 0, "1")
    _poner(linea, 1, _zfill(nit, 15))
    _poner(linea, 16, "I")
    _poner(linea, 32, "225")
    _poner(linea, 35, _ljust(_etiqueta_nomina(fecha), 10))
    _poner(linea, 45, _fecha(fecha))
    _poner(linea, 53, "A")
    _poner(linea, 55, _fecha(fecha))
    _poner(linea, 63, _zfill(cantidad, 6))
    _poner(linea, 86, _zfill(total_centavos, 15))
    _poner(linea, 101, "00")
    _poner(linea, 103, "BANCOLOMBIAD")
    return "".join(linea)


def detalle_pab3(
    *,
    identificacion: str,
    nombre: str,
    cuenta: str,
    centavos: int,
    fecha: date,
) -> str:
    linea = _blanco(270)
    _poner(linea, 0, "6")
    _poner(linea, 1, _ljust(identificacion, 15))
    _poner(linea, 16, _ljust(nombre, 30))
    _poner(linea, 46, _zfill(cuenta, 21))
    # La S es igual en todas las filas. La ruta del banco, antes, cambia.
    _poner(linea, 72, "S")
    _poner(linea, 73, "37")
    _poner(linea, 75, _zfill(centavos, 15))
    _poner(linea, 92, _fecha(fecha))
    return "".join(linea)


def cabecera_sap(
    nit: str,
    razon_social: str,
    fecha: date,
    cantidad: int,
    total_centavos: int,
) -> str:
    linea = _blanco(95)
    _poner(linea, 0, "1")
    _poner(linea, 1, _zfill(nit, 10))
    _poner(linea, 11, _ljust(razon_social, 16))
    _poner(linea, 27, "225")
    _poner(linea, 30, _ljust("PagoNomina", 10))
    _poner(linea, 40, _fecha_corta(fecha))
    _poner(linea, 46, "A")
    _poner(linea, 47, _fecha_corta(fecha))
    _poner(linea, 53, _zfill(cantidad, 6))
    _poner(linea, 68, _zfill(total_centavos, 15))
    _poner(linea, 83, "BANCOLOMBIAD")
    return "".join(linea)


def detalle_sap(
    *,
    identificacion: str,
    nombre: str,
    cuenta: str,
    centavos: int,
) -> str:
    linea = _blanco(95)
    _poner(linea, 0, "6")
    _poner(linea, 1, _zfill(identificacion, 15))
    _poner(linea, 16, _ljust(nombre, 18))
    _poner(linea, 34, _zfill(cuenta, 22))
    # La S es igual en todas las filas. La ruta del banco, antes, cambia.
    _poner(linea, 60, "S")
    _poner(linea, 61, "37")
    _poner(linea, 63, _zfill(centavos, 10))
    _poner(linea, 86, _ljust(identificacion, 9))
    return "".join(linea)


def linea_davivienda(*, identificacion: str, cuenta: str, centavos: int) -> str:
    return f"{identificacion},02,{cuenta},CA,51,{centavos}"


def detalle_bogota(
    *,
    tipo_cuenta: str,
    cuenta: str,
    nombre: str,
    identificacion: str,
    centavos: int,
) -> str:
    linea = _blanco(250)
    tipo = (tipo_cuenta or "C")[:1] or "C"
    _poner(linea, 0, "2")
    _poner(linea, 1, tipo)
    _poner(linea, 2, _zfill(cuenta, 11))
    _poner(linea, 13, _ljust(nombre, 40))
    _poner(linea, 53, "02")
    _poner(linea, 55, _ljust(identificacion, 17))
    _poner(linea, 72, _zfill(centavos, 18))
    _poner(linea, 90, "A0000010000NOMINA")
    return "".join(linea)


def detalle_bbva(
    *,
    identificacion: str,
    cuenta: str,
    nombre: str,
    centavos: int,
    fecha: date,
) -> str:
    linea = _blanco(281)
    _poner(linea, 0, "01000001")
    _poner(linea, 8, _zfill(cuenta, 9))
    _poner(linea, 17, "010013")
    _poner(linea, 23, _zfill(identificacion, 16))
    _poner(linea, 39, "0" * 23)
    _poner(linea, 62, _zfill(centavos, 11))
    _poner(linea, 73, _fecha(fecha))
    _poner(linea, 81, "9999")
    _poner(linea, 85, _ljust(nombre, 40))
    _poner(linea, 241, "PAGO NOMINA")
    return "".join(linea)


def detalle_caja_social(
    *,
    tipo_cuenta: str,
    identificacion: str,
    cuenta: str,
    nombre: str,
    centavos: int,
    fecha: date,
) -> str:
    linea = _blanco(160)
    tipo = "3"
    if tipo_cuenta and tipo_cuenta[:1].isdigit():
        tipo = tipo_cuenta[:1]
    prefijo = f"6{tipo}2000{_zfill(centavos, 9)}"
    _poner(linea, 0, prefijo[:15])
    _poner(linea, 15, _ljust(identificacion, 17))
    _poner(linea, 32, _zfill(cuenta, 19))
    _poner(linea, 56, _ljust(nombre, 35))
    _poner(linea, 93, "Nomina")
    _poner(linea, 103, _fecha(fecha))
    return "".join(linea)


def detalle_colpatria(
    *,
    identificacion: str,
    cuenta: str,
    nombre: str,
    centavos: int,
    fecha: date,
    consecutivo: int = 2,
) -> str:
    linea = _blanco(280)
    _poner(linea, 0, _zfill(consecutivo, 5))
    _poner(linea, 5, "02")
    _poner(linea, 7, _zfill(identificacion, 12))
    _poner(linea, 19, _zfill(cuenta, 11))
    _poner(linea, 30, _ljust(nombre, 40))
    _poner(linea, 70, "90201")
    _poner(linea, 75, _zfill(centavos, 15))
    _poner(linea, 90, " " * 10 + "0" * 36)
    _poner(linea, 136, fecha.strftime("%d%m%Y"))
    return "".join(linea)
