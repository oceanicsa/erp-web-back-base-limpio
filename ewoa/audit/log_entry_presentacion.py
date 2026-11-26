"""Texto legible para bitácora (usuario final)."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any, Dict, List, Optional

from ewoa.audit.log_entry_model_meta import (
    campo_es_relacion_inversa,
    etiqueta_plural_modelo,
    etiqueta_singular_modelo,
    model_class_from_log,
    verbose_name_campo,
)
from ewoa.audit.models import LogEntry

_ACCION_VERBO = {
    LogEntry.ACTIONS.delete: "Eliminó",
    LogEntry.ACTIONS.update: "Actualizó",
    LogEntry.ACTIONS.create: "Creó",
    LogEntry.ACTIONS.custom: "Registró",
}

_CAMPOS_OMITIR = frozenset(
    {
        "id",
        "pk",
        "created_at",
        "updated_at",
        "created_by",
        "updated_by",
        "uuid",
        "estado_edicion",
        "modo_detalle",
    }
)

_CAMPOS_PRIORIDAD = (
    "prefijo",
    "numero",
    "numero_documento",
    "human_identification",
    "tercero",
    "producto",
    "cantidad",
    "precio_unitario",
    "valor_total",
    "total",
    "nombre",
    "descripcion",
    "accion",
    "motivo",
    "fecha",
    "fecha_cierre",
    "anulado",
    "pagado",
    "precuenta_generada",
)

_PATRONES_CAMPO_OMITIR = (
    "_historial",
    "_exportaciones",
    "_auditorias",
    "envios_",
    "correos_",
    "documentos_",
    "logs_",
    "cxc_",
    "cxp_",
)


def etiqueta_tabla_legible(entry: LogEntry) -> str:
    return etiqueta_singular_modelo(
        entry.tabla or "",
        entry.content_type,
    )


def etiqueta_tabla_filtro(tabla: str) -> str:
    return etiqueta_plural_modelo(tabla, content_type=None)


def es_origen_pos(entry: LogEntry) -> bool:
    ad = entry.additional_data if isinstance(entry.additional_data, dict) else {}
    origen = str(ad.get("origen") or "").lower()
    if origen in ("pos", "mesa", "restaurante", "salon", "pos_mesa"):
        return True
    if ad.get("desde_mesa_pos") is True:
        return True
    if ad.get("contexto") in ("pos", "pos_mesa", "mesa"):
        return True
    mesa_id = ad.get("mesa_id")
    if mesa_id not in (None, "", 0, "0", False):
        return True
    return False


def _referencia_objeto(entry: LogEntry) -> str:
    ref = (entry.human_identification or "").strip()
    if not ref:
        ref = (entry.object_repr or "").strip()
    if not ref and entry.object_id:
        ref = f"#{entry.object_id}"
    ref = re.sub(r"\s+", " ", ref)
    if len(ref) > 100:
        return ref[:97] + "..."
    return ref


def _valor_es_ruido_tecnico(valor: Any) -> bool:
    if valor is None or valor == "":
        return True
    if isinstance(valor, (bool, int, float, Decimal)):
        return False
    texto = str(valor).strip()
    if not texto or texto == "None":
        return True
    if texto.endswith(".None") or ".None" in texto:
        return True
    if "RelatedManager" in texto or "ManyRelatedManager" in texto:
        return True
    if re.match(r"^[a-z_]+\.[A-Z][A-Za-z0-9_]+\.None$", texto):
        return True
    return False


def _debe_omitir_campo(
    model: Optional[type], campo: str, antes: Any, despues: Any, action: int
) -> bool:
    clave = (campo or "").strip()
    if not clave or clave in _CAMPOS_OMITIR:
        return True
    clave_lower = clave.lower()
    if any(p in clave_lower for p in _PATRONES_CAMPO_OMITIR):
        return True
    if campo_es_relacion_inversa(model, clave):
        return True
    if action == LogEntry.ACTIONS.create:
        return _valor_es_ruido_tecnico(despues)
    if action == LogEntry.ACTIONS.delete:
        return _valor_es_ruido_tecnico(antes)
    return _valor_es_ruido_tecnico(antes) and _valor_es_ruido_tecnico(despues)


def _formatear_valor_cambio(valor: Any) -> str:
    if valor is None or valor == "":
        return "—"
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    texto = str(valor).strip()
    if len(texto) > 80:
        return texto[:77] + "..."
    return texto


def build_cambios_detallados(entry: LogEntry) -> List[Dict[str, Any]]:
    if not entry.changes:
        return []
    model = model_class_from_log(entry.tabla or "", entry.content_type)

    try:
        cambios_dict = json.loads(entry.changes)
    except json.JSONDecodeError:
        return [
            {
                "campo": "Detalle",
                "antes": None,
                "despues": entry.changes,
            }
        ]

    filas: List[Dict[str, Any]] = []
    if not isinstance(cambios_dict, dict):
        return filas

    for campo, cambio in cambios_dict.items():
        if not isinstance(cambio, (list, tuple)) or len(cambio) < 2:
            continue
        antes, despues = cambio[0], cambio[1]
        if _debe_omitir_campo(model, campo, antes, despues, entry.action):
            continue
        if entry.action == LogEntry.ACTIONS.update and antes == despues:
            continue

        filas.append(
            {
                "campo": verbose_name_campo(model, campo),
                "antes": antes,
                "despues": despues,
                "_orden": _indice_prioridad(campo),
            }
        )

    filas.sort(key=lambda f: (f["_orden"], f["campo"]))
    for fila in filas:
        fila.pop("_orden", None)
    return filas


def _indice_prioridad(campo: str) -> int:
    clave = (campo or "").lower()
    try:
        return _CAMPOS_PRIORIDAD.index(clave)
    except ValueError:
        return len(_CAMPOS_PRIORIDAD) + 1


def build_detalle_cambios_corto(entry: LogEntry) -> str:
    filas = build_cambios_detallados(entry)
    if not filas:
        if entry.action == LogEntry.ACTIONS.custom and entry.changes:
            try:
                json.loads(entry.changes)
            except json.JSONDecodeError:
                return _formatear_valor_cambio(entry.changes)
        return "Sin cambios visibles"

    partes: List[str] = []
    for fila in filas[:3]:
        campo = fila["campo"]
        if entry.action == LogEntry.ACTIONS.create:
            partes.append(f"{campo}: {_formatear_valor_cambio(fila['despues'])}")
        elif entry.action == LogEntry.ACTIONS.delete:
            partes.append(f"{campo}: {_formatear_valor_cambio(fila['antes'])}")
        else:
            partes.append(
                f"{campo}: {_formatear_valor_cambio(fila['antes'])} → "
                f"{_formatear_valor_cambio(fila['despues'])}"
            )
    texto = "; ".join(partes)
    if len(filas) > 3:
        texto += f" (+{len(filas) - 3} más)"
    return texto


def build_resumen_usuario(entry: LogEntry) -> str:
    verbo = _ACCION_VERBO.get(entry.action, "Modificó")
    tabla = etiqueta_tabla_legible(entry)
    ref = _referencia_objeto(entry)
    partes = [f"{verbo} {tabla}"]
    if ref:
        partes.append(ref)
    if es_origen_pos(entry):
        partes.append("(desde mesa POS)")

    detalle = build_detalle_cambios_corto(entry)
    if detalle and detalle != "Sin cambios visibles":
        partes.append(f"— {detalle}")

    if entry.action == LogEntry.ACTIONS.custom and entry.changes:
        try:
            json.loads(entry.changes)
        except json.JSONDecodeError:
            texto = entry.changes.strip()
            if texto and texto not in " ".join(partes):
                if len(texto) > 120:
                    texto = texto[:117] + "..."
                partes.append(f"— {texto}")

    return " ".join(partes)


def build_mensaje_cliente(entry: LogEntry) -> str:
    """Mensaje principal para UI (misma lógica que resumen, nombre explícito)."""
    return build_resumen_usuario(entry)
