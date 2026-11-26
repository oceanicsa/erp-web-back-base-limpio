"""Helpers para siguiente número de documento sin resolución DIAN."""


def numero_si_maestro_sin_documentos(
    max_usado: int,
    consecutivo_maestro: int,
) -> int | None:
    """
    Migración: maestro > 0 y sin documentos en BD → último + 1.
    """
    if max_usado == 0 and consecutivo_maestro > 0:
        return consecutivo_maestro + 1
    return None
