from ewoa.pos.utils.coercion import is_blank

__all__ = ["is_blank", "parse_positive_int"]


def parse_positive_int(value, *, campo: str) -> int:
    from ewoa.pos_qr.errors.errores_qr_table_token import QrTableTokenRequiredFieldError

    if is_blank(value):
        raise QrTableTokenRequiredFieldError(campo=campo)
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise QrTableTokenRequiredFieldError(campo=campo) from exc
    if parsed <= 0:
        raise QrTableTokenRequiredFieldError(campo=campo)
    return parsed
