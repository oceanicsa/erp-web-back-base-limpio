"""Mixin de confirmación en dos pasos para tools de escritura."""

from __future__ import annotations

from typing import Any

from ewoa.mcp_oceanic.services.confirmacion_service import (
    consumir_token_confirmacion,
    emitir_token_confirmacion,
    serializar_preview,
)


class ConfirmacionEscrituraMixin:
    """Requiere confirmado + token_confirmacion para ejecutar."""

    def _flujo_confirmacion(
        self,
        *,
        contexto: Any,
        argumentos: dict[str, Any],
        preview: dict[str, Any],
        ejecutar: Any,
    ) -> dict[str, Any]:
        confirmado = bool(argumentos.get("confirmado"))
        if not confirmado:
            token = emitir_token_confirmacion(
                usuario_id=contexto.usuario.id,
                tool=self.nombre,
                payload=dict(argumentos),
            )
            return {
                "resumen": "Revise el resumen y confirme con confirmado=true.",
                "datos": {
                    "estado": "pendiente_confirmacion",
                    "token_confirmacion": token,
                    "vista_previa": serializar_preview(preview),
                },
            }

        token = (argumentos.get("token_confirmacion") or "").strip()
        if not token:
            raise ValueError("Falta token_confirmacion.")
        payload = consumir_token_confirmacion(
            usuario_id=contexto.usuario.id,
            tool=self.nombre,
            token=token,
        )
        resultado = ejecutar(payload)
        return {
            "resumen": str(resultado.get("message") or "Operación completada."),
            "datos": serializar_preview(resultado),
        }
