TITULO_PRIMERA_VENTA = "¡Primera venta registrada! 🎉"
DESCRIPCION_PRIMERA_VENTA = (
    "Acabas de dar el paso que todo negocio recuerda. "
    "Desde hoy, tu historia en Oceanic empieza a construirse contigo."
)
BOTON_PRIMERA_VENTA = "Ver mi logro"
MICRO_PRIMERA_VENTA = "Este momento queda guardado en tu perfil para siempre."

PUSH_RACHA_TITULO_TPL = "¡Racha de {hito} ventas! 🔥"
PUSH_RACHA_MENSAJE_TPL = (
    "Vas con todo. {hito} ventas seguidas muestran que tu negocio tiene ritmo. "
    "Sigue así."
)

LOGRO_DESCRIPCIONES: dict[str, str] = {
    "primera_venta": DESCRIPCION_PRIMERA_VENTA,
    "racha_10_ventas": (
        "Completaste una racha de 10 ventas seguidas. Tu negocio tiene ritmo."
    ),
    "cumpleanos_3m": "Tres meses construyendo tu negocio con Oceanic al lado.",
    "cumpleanos_6m": "Medio año construyendo tu negocio con Oceanic al lado.",
    "cumpleanos_1a": "Un año de historia compartida con tu negocio.",
    "cumpleanos_3a": "Tres años de confianza y camino recorrido juntos.",
}


def primera_venta_modal_copy() -> dict[str, str]:
    return {
        "titulo": TITULO_PRIMERA_VENTA,
        "cuerpo": DESCRIPCION_PRIMERA_VENTA,
        "boton_primario": BOTON_PRIMERA_VENTA,
        "micro_texto": MICRO_PRIMERA_VENTA,
    }
