"""Textos y contexto de plantilla para correos de Consultas DIAN."""

from __future__ import annotations

from typing import Any

from ewoa.contabilidad.constants.consultas_dian import FORMULARIO_LABELS

FIRMA_OCEANIC = "Software Empresarial Oceanic"


def _registro_obligacion(item: dict) -> dict[str, str]:
    return {
        "tipo_saldo": str(
            item.get("tipoSaldo") or item.get("tipo_saldo") or ""
        ).strip(),
        "cantidad": str(item.get("cantidad") or "").strip(),
        "valor": str(item.get("valor") or "").strip(),
    }


def _registro_vencimiento(item: dict) -> dict[str, str]:
    return {
        "fecha": str(item.get("fecha") or "").strip(),
        "obligacion": str(item.get("obligacion") or "").strip(),
    }


class ConsultasDianCorreoService:
    """Arma asunto y contexto de plantilla emails/consultas_dian."""

    @staticmethod
    def contexto_documento(*, documento: str) -> dict[str, Any]:
        documento = documento.strip()
        asunto = f"Tu documento DIAN está listo - {documento}"
        return {
            "asunto": asunto,
            "titulo_cabecera": asunto,
            "tipo": "documento",
            "saludo": "Estimado usuario 👋,",
            "intro": (
                f"En cumplimiento de tu solicitud, enviamos adjunto el documento oficial "
                f"obtenido de la DIAN para el documento {documento} 📬."
            ),
            "documento_nombre": documento,
            "firma": FIRMA_OCEANIC,
        }

    @classmethod
    def contexto_rut(cls) -> dict[str, Any]:
        return cls.contexto_documento(documento="RUT")

    @classmethod
    def contexto_formulario(cls, formulario: int) -> dict[str, Any]:
        etiqueta = FORMULARIO_LABELS.get(formulario, f"Formulario {formulario}")
        return cls.contexto_documento(documento=etiqueta)

    @classmethod
    def contexto_recibo_pago(cls) -> dict[str, Any]:
        return cls.contexto_documento(documento="Recibo de pago")

    @classmethod
    def contexto_renta_natural(cls, ano: int) -> dict[str, Any]:
        return cls.contexto_documento(documento=f"Renta natural {ano}")

    @staticmethod
    def contexto_obligaciones(registros: list[dict]) -> dict[str, Any]:
        asunto = "Tu reporte actualizado de obligaciones DIAN está listo"
        filas = [_registro_obligacion(item) for item in registros if item]
        return {
            "asunto": asunto,
            "titulo_cabecera": asunto,
            "tipo": "obligaciones",
            "saludo": "Hola 👋,",
            "intro": (
                "Adjuntamos el detalle actualizado de las obligaciones consultadas "
                "en la DIAN correspondientes ✅."
            ),
            "seccion_titulo": "DATOS DE OBLIGACIONES DIAN 📊",
            "filas_obligaciones": filas,
            "firma": FIRMA_OCEANIC,
        }

    @staticmethod
    def contexto_vencimientos(registros: list[dict]) -> dict[str, Any]:
        asunto = "Tu reporte actualizado de vencimientos DIAN está listo"
        filas = [_registro_vencimiento(item) for item in registros if item]
        return {
            "asunto": asunto,
            "titulo_cabecera": asunto,
            "tipo": "vencimientos",
            "saludo": "Hola 👋,",
            "intro": (
                "Adjuntamos el detalle actualizado de los vencimientos consultados "
                "en la DIAN correspondientes ✅."
            ),
            "seccion_titulo": "DATOS DE VENCIMIENTOS DIAN",
            "filas_vencimientos": filas,
            "firma": FIRMA_OCEANIC,
        }
