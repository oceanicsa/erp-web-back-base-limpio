"""
Errores API — borrador de impuestos (parametrización Fase 1).

Códigos ``BIMP_001`` … ``BIMP_006``. Heredan de :class:`ContabilidadError`
(formato estándar ``errors[]`` con ``code``, ``message``, ``solution``, ``field``).
"""

from rest_framework import status
from rest_framework.exceptions import APIException

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class BorradorImpuestoPermissionError(ContabilidadError):
    """BIMP_001 — Usuario sin permiso de configuración (403)."""

    def __init__(self) -> None:
        super().__init__(
            code="BIMP_001",
            message="No tiene permiso para configurar el borrador de impuestos.",
            solution=(
                "Solicite al administrador el permiso de configuración "
                "de borrador de impuestos."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class BorradorImpuestoDatoRequeridoError(ContabilidadError):
    """BIMP_002 — Campo obligatorio ausente (400)."""

    def __init__(self, field: str) -> None:
        labels = {
            "tipo_impuesto": "tipo de impuesto",
            "casilla_id": "casilla",
            "parametrizaciones": "parametrizaciones",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="BIMP_002",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class BorradorImpuestoDatosInvalidosError(ContabilidadError):
    """BIMP_003 — Valor fuera de dominio o mal formado (400)."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="BIMP_003",
            message=message,
            solution="Revise los valores ingresados.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class BorradorImpuestoCasillaNoEncontradaError(ContabilidadError):
    """BIMP_004 — ``casilla_id`` inexistente o de otro tipo de impuesto (404)."""

    def __init__(self) -> None:
        super().__init__(
            code="BIMP_004",
            message="La casilla no existe.",
            solution="Verifique el identificador de la casilla.",
            field="casilla_id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class BorradorImpuestoFormulaInvalidaError(APIException):
    """BIMP_005 — Sintaxis de fórmula o cuenta PUC inválida (400)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "BIMP_005"

    def __init__(
        self,
        message: str,
        *,
        cuenta: str | None = None,
        casilla_id: int | None = None,
    ) -> None:
        error_item: dict[str, object] = {
            "code": "BIMP_005",
            "message": message,
            "solution": (
                "Use cuentas PUC (@1110 o código existente), cifras (1, 2000) "
                "y operadores +, -, *, /."
            ),
            "field": cuenta or "formula",
        }
        if casilla_id is not None:
            error_item["casilla_id"] = casilla_id
        self.status_code = status.HTTP_400_BAD_REQUEST
        super().__init__(
            detail={"message": message, "errors": [error_item]},
            code="BIMP_005",
        )


class BorradorImpuestoCasillaNoParametrizableError(APIException):
    """BIMP_006 — Casilla calculada por la DIAN; no admite fórmula (400)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "BIMP_006"

    def __init__(self, numero_casilla: str, *, casilla_id: int | None = None) -> None:
        message = (
            f"La casilla {numero_casilla} es calculada por la DIAN "
            "y no admite fórmula."
        )
        error_item: dict[str, object] = {
            "code": "BIMP_006",
            "message": message,
            "solution": "Solo puede parametrizar casillas de captura.",
            "field": "casilla_id",
        }
        if casilla_id is not None:
            error_item["casilla_id"] = casilla_id
        self.status_code = status.HTTP_400_BAD_REQUEST
        super().__init__(
            detail={"message": message, "errors": [error_item]},
            code="BIMP_006",
        )


class BorradorImpuestoPeriodoInvalidoError(ContabilidadError):
    """BIMP_007 — Período inexistente o mes fuera de rango operativo (400)."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            code="BIMP_007",
            message=message or "El período indicado no es válido.",
            solution="Indique año y mes (1–12) de un período existente.",
            field="periodo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class BorradorImpuestoDeclaracionNoEncontradaError(ContabilidadError):
    """BIMP_008 — No hay borrador para el tipo y período solicitados (404)."""

    def __init__(self) -> None:
        super().__init__(
            code="BIMP_008",
            message="No existe borrador para el período indicado.",
            solution="Calcule primero la previsualización del período.",
            field="declaracion",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class BorradorImpuestoDeclaracionDefinitivaError(ContabilidadError):
    """BIMP_009 — El borrador está en estado definitivo y no admite cambios (400)."""

    def __init__(self) -> None:
        super().__init__(
            code="BIMP_009",
            message="El borrador está marcado como definitivo.",
            solution="Reabra el borrador o cree uno nuevo en otro período.",
            field="estado",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class BorradorImpuestoFormulaEvaluacionError(ContabilidadError):
    """BIMP_010 — Error al evaluar la fórmula con saldos del período (400)."""

    def __init__(self, message: str) -> None:
        super().__init__(
            code="BIMP_010",
            message=message,
            solution="Revise la fórmula y los saldos del período.",
            field="formula",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class BorradorImpuestoIcaActividadNoEncontradaError(ContabilidadError):
    """BIMP_011 — Actividad ICA inexistente (404)."""

    def __init__(self) -> None:
        super().__init__(
            code="BIMP_011",
            message="La actividad ICA no existe.",
            solution="Verifique el identificador de la actividad.",
            field="actividad_id",
            status_code=status.HTTP_404_NOT_FOUND,
        )
