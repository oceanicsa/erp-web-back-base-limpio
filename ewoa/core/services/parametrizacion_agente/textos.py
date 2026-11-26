"""Textos que el ERP muestra. Nefer redacta la pregunta; esto confirma el efecto."""

from __future__ import annotations

from typing import Any


def texto_feedback(accion: dict[str, Any], resultado: dict[str, Any]) -> str:
    nombre = accion["action"]
    params = accion.get("params") or {}
    if nombre == "actualizar_datos_generales":
        return "Datos generales actualizados."
    if nombre == "actualizar_responsable_iva":
        if params.get("responsable_iva"):
            return (
                "IVA configurado. Tu empresa quedó parametrizada "
                "como responsable de IVA."
            )
        return (
            "IVA configurado. Tu empresa quedó parametrizada "
            "como no responsable de IVA."
        )
    if nombre == "actualizar_responsable_inc":
        if params.get("responsable_inc"):
            return "Impuesto al consumo configurado con la tarifa indicada."
        return "Tu empresa quedó sin impuesto al consumo."
    if nombre == "actualizar_facturacion_electronica":
        if params.get("maneja_facturacion_electronica"):
            return (
                "Facturación electrónica configurada. Dejaremos el proceso "
                "correspondiente listo para que cargues los documentos."
            )
        return "Tu empresa quedó sin facturación electrónica."
    if nombre == "actualizar_caja_diaria":
        if params.get("maneja_caja_diaria"):
            return (
                "Caja diaria activada. Ahora definiremos si tu negocio "
                "es restaurante o tienda."
            )
        return (
            "Quedó configurado sin proceso diario (solo facturación). "
            "Puedes activarlo después en Configuración general."
        )
    if nombre == "actualizar_tipo_operacion":
        if params.get("negocio_restaurante"):
            return (
                "Tipo de negocio configurado como restaurante. "
                "Coincide con Configuración → General → Proceso diario."
            )
        return (
            "Tipo de negocio configurado como tienda/comercio. "
            "Coincide con Configuración → General → Proceso diario."
        )
    if nombre == "actualizar_manejo_inventario":
        if params.get("maneja_existencias"):
            return "Inventario configurado. Los productos podrán controlar existencias."
        return "Inventario configurado. No se controlarán existencias por defecto."
    if nombre == "actualizar_manejo_propina":
        return _bool_texto("Propina", params.get("maneja_propina"))
    if nombre == "actualizar_manejo_bolsa":
        return _bool_texto("Cobro de bolsa", params.get("maneja_bolsa"))
    if nombre == "actualizar_manejo_domicilio":
        return _bool_texto("Domicilio", params.get("maneja_domicilio"))
    if nombre == "crear_vendedores":
        nombres = resultado.get("creados") or [
            item.get("nombre") for item in params.get("vendedores") or []
        ]
        return "Vendedores creados: " + ", ".join(nombres) + "."
    if nombre == "crear_formas_pago":
        nombres = resultado.get("creadas") or [
            item.get("descripcion") for item in params.get("formas_pago") or []
        ]
        return "Formas de pago habilitadas: " + ", ".join(nombres) + "."
    if nombre == "omitir_vendedores":
        return "Dejaremos el registro de vendedores para después."
    if nombre == "omitir_formas_pago":
        return "Dejaremos las formas de pago para después."
    return "Configuración aplicada."


def texto_error_aplicar(detalle: str) -> str:
    base = (
        "Entendí la configuración, pero no pude completarla en este momento. "
        "Tu información no se ha perdido. Puedes intentarlo nuevamente."
    )
    detalle_limpio = (detalle or "").strip().replace("\n", " ")
    if not detalle_limpio or len(detalle_limpio) > 240:
        return base
    return f"{base} Detalle: {detalle_limpio}"


def texto_cupo(usadas: int, limite: int) -> str:
    return (
        f"Llegaste al límite de interacciones con el asistente "
        f"({usadas} de {limite}). Lo que ya configuramos sigue guardado. "
        "Puedes continuar con la parametrización paso a paso."
    )


TEXTO_ERROR_NEFER = (
    "No pude consultar al asistente en este momento. "
    "Tu información no se ha perdido. Puedes intentarlo nuevamente."
)

TEXTO_ACLARACION = (
    "Para dejarlo configurado correctamente necesito una respuesta más clara "
    "antes de aplicar el cambio."
)

TEXTO_CAMBIAR = "De acuerdo. Cuéntame qué quieres cambiar."

TEXTO_SIN_PROPUESTA = "No hay una configuración pendiente de confirmar."

TEXTO_FALTA_PARA_CERRAR = (
    "Aún falta información por confirmar. Seguimos con lo que queda pendiente."
)

TEXTO_CERRADA = "Listo. La configuración de tu empresa quedó guardada."


def _bool_texto(etiqueta: str, activo: Any) -> str:
    if activo:
        return f"{etiqueta} quedó habilitado."
    return f"{etiqueta} quedó deshabilitado."
