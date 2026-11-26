"""
Cifrado para passwords enviadas al microservicio RPA.

El RPA aplica ``desEncriptarContrasena`` (src/utils/crypto.js) al recibirla,
por lo que debemos enviarla con esta transformación inversa.

Importar desde aquí en lugar de duplicar la función.
"""


def encriptar_password_rpa(plano: str) -> str:
    """
    Transforma la contraseña plana con el algoritmo inverso de
    ``desEncriptarContrasena`` en el microservicio RPA Node.js.
    """
    if not plano:
        return ""
    cadena = []
    for ch in plano:
        cod = ord(ch)
        if cod + 33 <= 90:
            enc = cod + 33
        elif cod + 27 <= 122:
            enc = cod + 27
        elif cod + 55 <= 255:
            enc = cod + 55
        else:
            enc = cod  # fuera de rango: sin transformar
        cadena.append(chr(enc))
    return "".join(reversed(cadena))
