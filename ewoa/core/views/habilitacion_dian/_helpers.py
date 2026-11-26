"""Funciones utilitarias compartidas para el módulo de habilitación DIAN.

Incluye:
    - Constructores de respuesta uniforme (_error)
    - Acceso a la empresa del usuario (_get_empresa)
    - Normalización de NIT y texto para comparación
    - Validación de certificado contra datos de la empresa
"""

import re
import unicodedata

from rest_framework import status
from rest_framework.response import Response

from ewoa.core.models.suscriptor import TipoPersonaEmpresaChoices
from ewoa.inventory.utils.nit_dv import calcular_dv_nit

# ── Respuesta de error uniforme ──────────────────────────────────────────


def _error(
    message: str,
    errors=None,
    extra=None,
    http_status=status.HTTP_400_BAD_REQUEST,
):
    """
    Construye una ``Response`` de error con estructura consistente.
    """
    body = {"success": False, "message": message}
    if errors:
        body["errors"] = errors
    if extra:
        body.update(extra)
    return Response(body, status=http_status)


# ── Acceso a empresa ─────────────────────────────────────────────────────


def _get_empresa(request):
    """
    Retorna la empresa asociada al usuario o ``None``.
    """
    return getattr(request.user, "empresa", None)


def _db_tenant_empresa(empresa) -> str:
    from ewoa.core.services.company_db_resolver import get_company_db_name

    return get_company_db_name(empresa.id) or "default"


def _tipo_y_bodega_habilitacion_desde_payload(db_name: str, data: dict):
    """
    Resuelve FKs validadas por el serializer (tipo_documento_id, bodega_id).
    """
    from ewoa.inventory.models.bodega import Bodega
    from ewoa.inventory.models.tipo_documento import TipoDocumento

    tipo_id = data["tipo_documento_id"]
    bodega_id = data["bodega_id"]
    try:
        tipo = TipoDocumento.objects.using(db_name).get(pk=tipo_id)
    except TipoDocumento.DoesNotExist:
        return None, None
    try:
        bodega = Bodega.objects.using(db_name).get(pk=bodega_id)
    except Bodega.DoesNotExist:
        return None, None
    return tipo, bodega


def _faclatam_registro_tras_resolucion_habilitacion(
    user, resolucion, serializer_validated: dict, *, tipo_facturacion=None
):
    """
    Encola Faclatam si hay datos; si no, devuelve aviso para el frontend.
    """
    from ewoa.core.services.habilitacion_resolucion_faclatam_service import (
        registrar_resolucion_habilitacion_en_faclatam,
    )

    if resolucion is None:
        return None
    return registrar_resolucion_habilitacion_en_faclatam(
        user,
        resolucion,
        tipo_documento_id=serializer_validated.get("tipo_documento_id"),
        bodega_id=serializer_validated.get("bodega_id"),
        tipo_facturacion=tipo_facturacion,
    )


# ── Normalización ────────────────────────────────────────────────────────


def _normalizar_nit(valor: str) -> str:
    """Limpia un NIT/cédula para comparación: quita puntos, espacios, guiones y dígito
    de verificación.

    Ejemplo::

        '900.123.456-7' → '900123456'
    """
    if not valor:
        return ""
    limpio = re.sub(r"[.\s]", "", valor.strip())
    limpio = re.sub(r"-\d$", "", limpio)  # quitar DV
    return limpio.replace("-", "")


def _solo_digitos_nit(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _es_empresa_juridica(empresa) -> bool:
    tipo = getattr(empresa, "tipo_persona", None) or ""
    return str(tipo).lower() == TipoPersonaEmpresaChoices.JURIDICA


def _nit_base_sin_dv_apendido(nit_digits: str) -> str:
    """
    Si el último dígito es DV válido del resto, devuelve la base.
    """
    if len(nit_digits) < 2 or not nit_digits.isdigit():
        return nit_digits
    base = nit_digits[:-1]
    dv = calcular_dv_nit(base)
    if dv and nit_digits[-1] == dv:
        return base
    return nit_digits


def _coincide_nit_empresa_certificado(empresa, nit_empresa: str, nit_cert: str) -> bool:
    if not nit_empresa or not nit_cert:
        return False
    if nit_empresa == nit_cert:
        return True

    emp_digits = _solo_digitos_nit(nit_empresa)
    cert_digits = _solo_digitos_nit(nit_cert)
    if emp_digits == cert_digits:
        return True
    if not _es_empresa_juridica(empresa):
        return False
    if not emp_digits.isdigit() or not cert_digits.isdigit():
        return False

    emp_base = _nit_base_sin_dv_apendido(emp_digits)
    cert_base = _nit_base_sin_dv_apendido(cert_digits)
    if emp_base == cert_base:
        return True

    dv = calcular_dv_nit(emp_base)
    if dv:
        if cert_digits == emp_base + dv or emp_digits == cert_base + dv:
            return True
    return False


def _normalizar_razon_comparacion(valor: str) -> str:
    """Como _normalizar_texto, ignorando puntos (S.A.S.

    vs SAS).
    """
    texto = _normalizar_texto(valor)
    return texto.replace(".", "")


def _normalizar_texto(valor: str) -> str:
    """
    Minúsculas, sin tildes ni caracteres especiales.
    """
    if not valor:
        return ""
    texto = valor.strip().lower()
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


# ── Validación de certificado vs empresa ─────────────────────────────────


def validar_certificado_contra_empresa(empresa, data: dict) -> dict:
    """Compara datos del certificado digital con los de la empresa.

    Retorna::

        {
            "es_valido": bool,
            "coincidencias": [...],
            "advertencias": [...],
            "detalle": { "nit": {...}, "razon_social": {...} },
        }
    """
    resultado = {
        "es_valido": True,
        "coincidencias": [],
        "advertencias": [],
        "detalle": {},
    }

    # ── NIT ────────────────────────────────────────────────────────────
    nit_empresa = _normalizar_nit(empresa.nit)
    nit_cert_raw = data.get("nit_certificado", "")
    nit_cert = _normalizar_nit(nit_cert_raw)

    if nit_cert:
        coincide = _coincide_nit_empresa_certificado(empresa, nit_empresa, nit_cert)
        resultado["detalle"]["nit"] = {
            "empresa": empresa.nit,
            "certificado": nit_cert_raw,
            "coincide": coincide,
        }
        if coincide:
            resultado["coincidencias"].append(
                f"El NIT del certificado ({nit_cert_raw}) coincide "
                f"con el de la empresa ({empresa.nit})."
            )
        else:
            resultado["advertencias"].append(
                f"El NIT del certificado ({nit_cert_raw}) NO coincide "
                f"con el de la empresa ({empresa.nit})."
            )
            resultado["es_valido"] = False
    else:
        resultado["detalle"]["nit"] = {
            "empresa": empresa.nit,
            "certificado": "",
            "coincide": None,
        }
        resultado["advertencias"].append(
            "No se pudo extraer el NIT del certificado para comparar."
        )

    # ── Razón social ───────────────────────────────────────────────────
    razon = _normalizar_razon_comparacion(empresa.razon_social)
    emitido = _normalizar_razon_comparacion(data.get("emitido_para", ""))
    subject = _normalizar_razon_comparacion(data.get("subject", ""))

    razon_coincide = False
    if razon and emitido:
        razon_coincide = razon in emitido or emitido in razon
    if not razon_coincide and razon and subject:
        razon_coincide = razon in subject

    resultado["detalle"]["razon_social"] = {
        "empresa": empresa.razon_social,
        "certificado": data.get("emitido_para", ""),
        "coincide": razon_coincide,
    }
    if razon_coincide:
        resultado["coincidencias"].append(
            "La razón social de la empresa aparece en el certificado."
        )
    elif emitido:
        resultado["advertencias"].append(
            f"La razón social ({empresa.razon_social}) no coincide con "
            f"'Emitido para' del certificado ({data.get('emitido_para', '')})."
        )

    return resultado
