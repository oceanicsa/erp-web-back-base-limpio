"""Whitelist de acciones. La regla de negocio vive en los servicios del wizard."""

from __future__ import annotations

from typing import Any

# slot → acción que lo cierra. Todas son críticas: no se aplican sin confirmación.
CATALOGO: dict[str, dict[str, Any]] = {
    "actualizar_datos_generales": {
        "params": ("razon_social", "nit", "email"),
        "slot": "datos_generales",
        "tipos": {"razon_social": "str", "nit": "str", "email": "str"},
    },
    "actualizar_responsable_iva": {
        "params": ("responsable_iva", "tarifa_iva_id"),
        "slot": "responsable_iva",
        "tipos": {"responsable_iva": "bool", "tarifa_iva_id": "int"},
        "requeridos": ("responsable_iva",),
    },
    "actualizar_responsable_inc": {
        "params": ("responsable_inc", "tarifa_inc_id", "porcentaje"),
        "slot": "responsable_inc",
        "tipos": {
            "responsable_inc": "bool",
            "tarifa_inc_id": "int",
            "porcentaje": "numero",
        },
        "requeridos": ("responsable_inc",),
    },
    "actualizar_facturacion_electronica": {
        "params": ("maneja_facturacion_electronica",),
        "slot": "facturacion_electronica",
        "tipos": {"maneja_facturacion_electronica": "bool"},
        "requeridos": ("maneja_facturacion_electronica",),
    },
    "actualizar_caja_diaria": {
        "params": ("maneja_caja_diaria",),
        "slot": "caja_diaria",
        "tipos": {"maneja_caja_diaria": "bool"},
        "requeridos": ("maneja_caja_diaria",),
    },
    "actualizar_tipo_operacion": {
        "params": ("negocio_restaurante",),
        "slot": "tipo_operacion",
        "tipos": {"negocio_restaurante": "bool"},
        "requeridos": ("negocio_restaurante",),
    },
    "actualizar_manejo_inventario": {
        "params": ("maneja_existencias",),
        "slot": "inventario",
        "tipos": {"maneja_existencias": "bool"},
        "requeridos": ("maneja_existencias",),
    },
    "actualizar_manejo_propina": {
        "params": ("maneja_propina",),
        "slot": "propina",
        "tipos": {"maneja_propina": "bool"},
        "requeridos": ("maneja_propina",),
    },
    "actualizar_manejo_bolsa": {
        "params": ("maneja_bolsa",),
        "slot": "bolsa",
        "tipos": {"maneja_bolsa": "bool"},
        "requeridos": ("maneja_bolsa",),
    },
    "actualizar_manejo_domicilio": {
        "params": ("maneja_domicilio",),
        "slot": "domicilio",
        "tipos": {"maneja_domicilio": "bool"},
        "requeridos": ("maneja_domicilio",),
    },
    "crear_vendedores": {
        "params": ("vendedores",),
        "slot": "vendedores",
        "tipos": {"vendedores": "vendedores"},
        "requeridos": ("vendedores",),
    },
    "omitir_vendedores": {
        "params": (),
        "slot": "vendedores",
        "tipos": {},
        "sesion": True,
    },
    "crear_formas_pago": {
        "params": ("formas_pago",),
        "slot": "formas_pago",
        "tipos": {"formas_pago": "formas_pago"},
        "requeridos": ("formas_pago",),
    },
    "omitir_formas_pago": {
        "params": (),
        "slot": "formas_pago",
        "tipos": {},
        "sesion": True,
    },
}

SLOTS_OBLIGATORIOS = (
    "datos_generales",
    "responsable_iva",
    "responsable_inc",
    "facturacion_electronica",
    "caja_diaria",
    "tipo_operacion",
    "inventario",
    "propina",
    "bolsa",
    "domicilio",
)

SLOTS_OPCIONALES = ("vendedores", "formas_pago")


def catalogo_para_nefer() -> list[dict[str, Any]]:
    salida = []
    for nombre, spec in CATALOGO.items():
        salida.append(
            {
                "action": nombre,
                "params": list(spec["params"]),
                "slot": spec["slot"],
                "critica": True,
            }
        )
    return salida
