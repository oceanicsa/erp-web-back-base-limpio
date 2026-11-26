"""
Utilidades de formateo de números y valores.

Este módulo centraliza las funciones de formateo para evitar duplicación
en servicios y templatetags.
"""

from decimal import Decimal


def formato_colombiano(value, decimales=2):
    """
    Formatea un número en formato colombiano: 1.234.567,89

    Args:
        value: Número a formatear (int, float, Decimal, str)
        decimales: Número de decimales a mostrar (default: 2)

    Returns:
        String formateado en formato colombiano

    Example:
        formato_colombiano(1234567.89)  # "1.234.567,89"
        formato_colombiano(1234.5678, 4)  # "1.234,5678"
    """
    if value is None or value == "":
        return "0,00"

    try:
        # Si es string, validar y normalizar antes de convertir
        if isinstance(value, str):
            # Verificar si ya está en formato colombiano válido (punto como miles, coma como decimal)
            # Formato colombiano válido: 1.234,56 o 1.234.567,89
            punto_count = value.count(".")
            coma_count = value.count(",")

            # Si tiene formato colombiano válido:
            # - Debe tener exactamente una coma (decimal)
            # - Todos los puntos deben estar ANTES de la coma
            # - Los puntos separan grupos de 3 dígitos
            if coma_count == 1 and punto_count >= 0:
                punto_pos = value.rfind(".")
                coma_pos = value.rfind(",")

                # Verificar que el punto (si existe) esté antes de la coma
                if punto_pos == -1 or punto_pos < coma_pos:
                    # Verificar que después de la coma solo hay dígitos (parte decimal)
                    parte_decimal = value[coma_pos + 1 :]
                    if parte_decimal.isdigit() or parte_decimal == "":
                        # Ya está en formato colombiano válido, retornar tal cual
                        return value

            # Normalizar: convertir separadores al formato estándar para Decimal
            # Remover puntos (separador de miles) y convertir coma a punto (decimal)
            value = value.replace(".", "").replace(",", ".")

        # Convertir a Decimal para precisión
        num = Decimal(str(value))

        # Formatear con decimales
        formato_str = f"{{:,.{decimales}f}}"
        formatted = formato_str.format(float(num))

        # Convertir separadores: . por miles, , por decimales
        # Python format usa , para miles y . para decimales (formato US)
        # Necesitamos intercambiarlos para formato colombiano
        formatted = formatted.replace(",", "TEMP")
        formatted = formatted.replace(".", ",")
        formatted = formatted.replace("TEMP", ".")

        return formatted

    except (ValueError, TypeError, ArithmeticError):
        return "0,00"


def formato_nit_colombiano(value) -> str:
    """
    Formatea NIT (u otra identificación numérica) con separador de miles con punto,
    uso habitual en Colombia (ej. ``901057473`` → ``901.057.473``).

    Si incluye dígito de verificación tras guion, solo se agrupa la parte numérica
    principal (ej. ``901057473-1`` → ``901.057.473-1``).

    Valores no numéricos (salvo guion y DV) se devuelven tal cual.
    ``None``, cadena vacía o marcadores como ``N/A`` se devuelven sin cambios.
    """
    if value is None:
        return ""
    s = str(value).strip()
    if not s:
        return ""
    upper = s.upper()
    if upper in ("N/A", "—", "-", "NA"):
        return s

    raw = s.replace(" ", "")
    partes = raw.split("-", 1)
    main = partes[0].replace(".", "")
    sufijo = ""
    if len(partes) == 2:
        sufijo = f"-{partes[1].strip()}"

    if not main.isdigit():
        return s

    grupos = []
    resto = main
    while resto:
        grupos.insert(0, resto[-3:])
        resto = resto[:-3]
    return ".".join(grupos) + sufijo
