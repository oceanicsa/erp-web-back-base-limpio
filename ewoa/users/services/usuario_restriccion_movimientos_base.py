# Helpers para flags de restricción en usuarios operativos (no staff).


def usuario_estandar_activo_con_flag(user, nombre_campo: str) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return False
    if getattr(user, "is_staff", False):
        return False
    return bool(getattr(user, nombre_campo, False))
