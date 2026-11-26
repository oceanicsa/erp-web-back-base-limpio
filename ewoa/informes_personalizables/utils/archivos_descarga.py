from __future__ import annotations


def sanitizar_nombre_archivo(nombre: str, extension: str) -> str:
    base = nombre.rsplit(".", 1)[0] if "." in nombre else nombre
    safe_base = "".join(
        caracter
        for caracter in base
        if caracter.isalnum() or caracter in (" ", "-", "_")
    ).strip()
    safe_base = safe_base.replace(" ", "_")[:150] or "informe"
    safe_ext = "".join(caracter for caracter in extension if caracter.isalnum()).lower()
    return f"{safe_base}.{safe_ext or 'bin'}"


def content_disposition_attachment(nombre: str, extension: str) -> str:
    filename = sanitizar_nombre_archivo(nombre, extension)
    return f'attachment; filename="{filename}"'
