"""Errores API — documentos contables (ctm_documento)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

CAMPOS_DOCUMENTO_CT_LABELS = {
    "tipo_comprobante": "tipo de documento contabilidad",
    "prefijo": "prefijo",
    "numero_documento": "número de documento",
    "anio": "año",
    "mes": "mes",
    "dia": "día",
    "fecha_inicial": "fecha inicial",
    "fecha_final": "fecha final",
    "documento": "documento",
    "cuenta_contable": "cuenta contable",
    "valor_movimiento": "valor del movimiento",
    "debito_credito": "débito/crédito",
    "tercero": "tercero",
    "centro_costo": "centro de costo",
    "tarifa_origen": "tarifa de origen",
    "valor_tarifa_origen": "valor de la tarifa de origen",
    "base_tarifa_origen": "base de la tarifa de origen",
    "tarifa_iva_origen": "tarifa IVA de origen",
    "documento_externo": "documento externo",
    "observaciones": "observaciones",
}


def etiqueta_campo_documento_ct(field: str) -> str:
    return CAMPOS_DOCUMENTO_CT_LABELS.get(field, field.replace("_", " "))


class DocumentoCtPermissionError(ContabilidadError):
    def __init__(self, action: str = "adicionar") -> None:
        super().__init__(
            code="DOCCT_001",
            message=f"No tiene permiso para {action} documentos contables.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "en Documentos Contabilidad."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class DocumentoCtExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCCT_002",
            message="Documento contable existente.",
            solution="Use otro prefijo o número de documento.",
            field="numero_documento",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DocumentoCtNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCCT_003",
            message="Documento contable no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class DocumentoCtDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = etiqueta_campo_documento_ct(field)
        super().__init__(
            code="DOCCT_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DocumentoCtDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "documento") -> None:
        super().__init__(
            code="DOCCT_006",
            message=message,
            solution="Corrija los datos y vuelva a intentar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    @classmethod
    def por_campo(cls, field: str, motivo: str) -> "DocumentoCtDatosInvalidosError":
        etiqueta = etiqueta_campo_documento_ct(field)
        return cls(f"El campo {etiqueta} {motivo}.", field=field)


class DocumentoCtCerradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCCT_008",
            message="El documento contable está cerrado.",
            solution="Reapertúrelo o cree un nuevo documento.",
            field="estado_edicion",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DocumentoCtAnuladoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCCT_010",
            message="El documento contable está anulado.",
            solution="No se puede modificar un documento anulado.",
            field="anulado",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DocumentoCtEnEdicionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCCT_005",
            message="El documento contable ya está en edición.",
            solution="El documento ya se encuentra abierto para edición.",
            field="estado_edicion",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DocumentoCtSinItemsError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCCT_007",
            message="El documento contable no tiene ítems.",
            solution="Agregue ítems al documento antes de cerrar la edición.",
            field="documento",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DocumentoCtDescuadradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCCT_009",
            message="El documento contable está descuadrado.",
            solution="Los totales de débitos y créditos deben ser iguales.",
            field="total_debitos",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DocumentoCtItemNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="ITEMDCT_003",
            message="Ítem de documento contable no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class DocumentoCtItemCuentaRequiereNitError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="ITEMDCT_020",
            message="Cuenta contable requiere nit.",
            solution="Indique el tercero requerido por la cuenta contable.",
            field="tercero",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DocumentoCtItemCuentaRequiereCentroCostoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="ITEMDCT_021",
            message="Cuenta contable requiere centro de costo.",
            solution="Indique el centro de costo requerido por la cuenta contable.",
            field="centro_costo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
