"""Formato de presentación de documentos POS / inventario (sin depender de servicios)."""


def numero_documento_prefijo_guion(prefijo: str, numero: int) -> str:
    """
    Representación ``prefijo-número`` para tirillas e informes.

    Si el prefijo está vacío o es solo ``.``, devuelve solo el número (evita ``-123``).
    """
    p = (prefijo or "").strip()
    if not p or p == ".":
        return str(numero)
    return f"{p}-{numero}"
