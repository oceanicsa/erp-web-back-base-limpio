"""
Utilidades para construir prefijos compatibles con FacLatam (NC y ND).
Siempre devuelve exactamente 4 caracteres.
"""


def prefijo_para_nc_faclatam(prefijo_bodega: str | None) -> str:
    return _get_prefijo_para_notas(prefijo_bodega, "NC")


def prefijo_para_nd_faclatam(prefijo_bodega: str | None) -> str:
    return _get_prefijo_para_notas(prefijo_bodega, "ND")


def prefijo_base_para_notas_faclatam(
    prefijo_facturacion: str | None,
    prefijo_bodega: str | None,
) -> str:
    """Misma base que al registrar resoluciones NC/ND en FacLatam."""
    return (prefijo_facturacion or "").strip() or (prefijo_bodega or "").strip()


def prefijo_faclatam_nota_credito_desde_facturacion(
    prefijo_facturacion: str | None,
    prefijo_bodega: str | None,
) -> str:
    return prefijo_para_nc_faclatam(
        prefijo_base_para_notas_faclatam(prefijo_facturacion, prefijo_bodega)
    )


def prefijo_faclatam_nota_debito_desde_facturacion(
    prefijo_facturacion: str | None,
    prefijo_bodega: str | None,
) -> str:
    return prefijo_para_nd_faclatam(
        prefijo_base_para_notas_faclatam(prefijo_facturacion, prefijo_bodega)
    )


def _get_prefijo_para_notas(prefijo_bodega: str | None, identificador: str) -> str:
    prefijo = _cambiar_prefijo_punto_por_zz(prefijo_bodega)

    if not prefijo:
        return identificador[:4]

    if len(prefijo) >= 4:
        return prefijo[:4]

    if len(prefijo) == 3:
        return f"{prefijo}{identificador[-1]}"

    if len(prefijo) == 2:
        return f"{prefijo}{identificador}"[:4]

    # 1 carácter: B -> B-NC / B-ND (ancho 4)
    return f"{prefijo}-{identificador}"


def _cambiar_prefijo_punto_por_zz(prefijo_bodega: str | None) -> str:
    prefijo = (prefijo_bodega or "").strip()
    if prefijo in {".", ".."}:
        return "ZZ"
    return prefijo
