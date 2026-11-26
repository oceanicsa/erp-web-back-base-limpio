"""
Persistencia de auditoría contabilización IA.
"""

from __future__ import annotations

from typing import Any

from ewoa.contabilidad.models.contabilidad_ia_auditoria import ContabilidadIaAuditoria


class ContabilidadIaAuditoriaService:
    @classmethod
    def ultima_por_documento(
        cls,
        documento_id: int,
        *,
        origen: str = "inventario",
    ) -> ContabilidadIaAuditoria | None:
        return (
            ContabilidadIaAuditoria.objects.filter(
                origen=origen,
                documento_inv_id=documento_id,
            )
            .order_by("-created_at")
            .first()
        )

    @classmethod
    def ultima_por_documento_inventario(
        cls,
        documento_inv_id: int,
    ) -> ContabilidadIaAuditoria | None:
        return cls.ultima_por_documento(documento_inv_id, origen="inventario")

    @staticmethod
    def serializar(fila: ContabilidadIaAuditoria) -> dict[str, Any]:
        return {
            "id": fila.pk,
            "origen": fila.origen,
            "documento_inv_id": fila.documento_inv_id,
            "documento_ct_id": fila.documento_ct_id,
            "operacion": fila.operacion,
            "prompt_version": fila.prompt_version,
            "modelo": fila.modelo,
            "tokens_entrada": fila.tokens_entrada,
            "tokens_salida": fila.tokens_salida,
            "iteraciones": fila.iteraciones,
            "exito": fila.exito,
            "created_at": fila.created_at.isoformat() if fila.created_at else "",
        }

    @classmethod
    def registrar(  # pylint: disable=too-many-arguments
        cls,
        *,
        documento_inv_id: int,
        documento_ct_id: int | None,
        origen: str = "inventario",
        operacion: str,
        resultado: dict[str, Any],
        tokens_entrada: int,
        tokens_salida: int,
        iteraciones: int,
        exito: bool,
    ) -> ContabilidadIaAuditoria:
        raw = resultado.get("_resultado_raw") or resultado
        return ContabilidadIaAuditoria.objects.create(
            origen=origen,
            documento_inv_id=documento_inv_id,
            documento_ct_id=documento_ct_id,
            operacion=operacion,
            prompt_version=str(raw.get("_meta_prompt_version") or ""),
            modelo=str(raw.get("_meta_modelo") or ""),
            tokens_entrada=tokens_entrada,
            tokens_salida=tokens_salida,
            iteraciones=iteraciones,
            exito=exito,
            respuesta_json=raw,
        )
