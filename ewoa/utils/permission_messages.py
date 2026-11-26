"""
Mensajes legibles para errores de permisos (evitar codenames técnicos en la UI).
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

# Acciones estándar de Django auth.Permission (codename: add_, change_, view_, delete_)
PERMISSION_ACTION_LABELS = {
    "add": "crear",
    "view": "ver",
    "change": "modificar",
    "delete": "eliminar",
}

# Nombres de módulos frecuentes
APP_LABEL_LABELS = {
    "core": "Configuración",
    "inventory": "Inventario",
    "common": "Tablas comunes",
    "users": "Usuarios",
    "pos": "Punto de venta",
    "customers": "Clientes",
    "cxc": "Cuentas por cobrar",
    "cxp": "Cuentas por pagar",
}

# Modelos compuestos sin separación clara en el codename
KNOWN_MODEL_LABELS = {
    "configuraciongeneral": "configuración general",
    "tipodocumento": "tipos de documento",
    "tipodocumentoinv": "tipos de documento de inventario",
    "unidaddemedida": "unidades de medida",
    "centrodecosto": "centros de costo",
    "tipotercero": "tipos de tercero",
    "tipodeidentificacion": "tipos de identificación",
    "formadepago": "formas de pago",
    "mediodepago": "medios de pago",
    "resoluciondocumento": "resoluciones de documento",
    "resoluciondocumentosoporte": "resoluciones de documento soporte",
}


def _humanize_model_name(model_part: str) -> str:
    key = (model_part or "").lower().replace("_", "")
    if key in KNOWN_MODEL_LABELS:
        return KNOWN_MODEL_LABELS[key]

    text = (model_part or "").replace("_", " ").strip().lower()
    if not text:
        return model_part or ""

    # camelCase -> palabras
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)", model_part)
    if len(parts) > 1:
        return " ".join(parts).lower()

    if len(text) >= 8:
        for sep in ("de", "tipo", "documento", "configuracion"):
            if sep in text and not text.startswith(sep):
                idx = text.find(sep)
                before, after = text[:idx].strip(), text[idx:].strip()
                if before and after:
                    return f"{before} {after}"

    return text


def _lookup_spanish_from_db(
    app_label: str, codename: str, *, db_alias: Optional[str] = None
) -> Optional[str]:
    try:
        from django.contrib.auth.models import Permission

        from ewoa.users.models import PermissionEspanol

        qs = Permission.objects.using(db_alias) if db_alias else Permission.objects
        perm = (
            qs.filter(
                codename=codename,
                content_type__app_label=app_label,
            )
            .select_related("content_type")
            .first()
        )
        if not perm:
            return None

        pe_qs = (
            PermissionEspanol.objects.using(db_alias)
            if db_alias
            else PermissionEspanol.objects
        )
        pe = pe_qs.filter(permission_id=perm.id).first()
        if pe and pe.nombre_espanol:
            return pe.nombre_espanol.strip()
    except Exception:
        pass
    return None


def _parse_permission(full_perm: str) -> tuple[Optional[str], str, str]:
    """Devuelve (acción, parte_modelo, app_label). full_perm: app.codename"""
    if "." not in full_perm:
        return None, full_perm, ""

    app_label, codename = full_perm.split(".", 1)
    for action_key in PERMISSION_ACTION_LABELS:
        prefix = f"{action_key}_"
        if codename.startswith(prefix):
            return action_key, codename[len(prefix) :], app_label

    return None, codename, app_label


def format_permission_label(full_perm: str, *, db_alias: Optional[str] = None) -> str:
    """
    Convierte p. ej. core.change_configuraciongeneral -> "modificar configuración general".
    """
    if not full_perm:
        return ""

    action, model_part, app_label = _parse_permission(full_perm)
    codename = full_perm.split(".", 1)[-1] if "." in full_perm else full_perm

    db_label = _lookup_spanish_from_db(app_label, codename, db_alias=db_alias)
    if db_label:
        return db_label[0].lower() + db_label[1:] if db_label else db_label

    action_label = PERMISSION_ACTION_LABELS.get(action or "", "")
    model_label = _humanize_model_name(model_part)

    if action_label and model_label:
        return f"{action_label} {model_label}"

    if model_label:
        module = APP_LABEL_LABELS.get(app_label, app_label)
        return f"{model_label} ({module})" if module else model_label

    return full_perm


def format_missing_permissions_message(
    missing_perms: Iterable[str],
    *,
    db_alias: Optional[str] = None,
) -> str:
    perms = [p for p in missing_perms if p]
    if not perms:
        return "No tiene permiso para realizar esta acción."

    labels = [format_permission_label(p, db_alias=db_alias) for p in perms]
    labels = [lbl for lbl in labels if lbl]

    if len(labels) == 1:
        return f"No tiene permiso para {labels[0]}."

    joined = ", ".join(labels[:-1]) + f" y {labels[-1]}"
    return f"No tiene permisos para {joined}."


def resolve_company_db_alias_from_request(request) -> Optional[str]:
    if request is None:
        return None
    try:
        user = getattr(request, "user", None)
        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id:
            from ewoa.core.middleware import get_current_empresa

            empresa = get_current_empresa()
            empresa_id = getattr(empresa, "id", None) if empresa else None
        if not empresa_id:
            return None
        from ewoa.core.services.company_db_resolver import get_company_db_name

        return get_company_db_name(empresa_id)
    except Exception:
        return None
