# -*- coding: utf-8 -*-
"""
Retención manual en documento (pasos 1–3).

Alcance: FV / FC / Documento soporte.

- Paso 1 ``obtener_detalle``: totales + ``impuestos[]`` + flags cartera.
- Paso 2 ``aplicar_manual``: persiste totales y/o detalle, marca
  ``retencion_manual``, log de auditoría. **No valida** agente retenedor,
  declarante ni base mínima del tercero (captura responsabilidad del usuario;
  coherencia de totales del documento es decisión del operador).
- Paso 3 (siempre): si el documento ya tiene asiento CT, reescribe capas
  retención + forma de pago. No depende del front: el flag
  ``recalcular_asiento`` del request se ignora (compat). Sin asiento previo
  se omite el paso 3 sin fallar. Endpoint ``.../retencion/recalcular/``
  sigue disponible para reimputar sin cambiar montos.

Códigos: ver ``constants.DOCINV_RET_*``.
"""

from __future__ import annotations

import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import (
    DocumentoAnuladoError,
    DocumentoInvalidDataError,
    DocumentoNotFoundError,
)
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.log_retencion_aplicada import LogRetencionAplicada
from ewoa.inventory.models.tipo_documento import (
    ModoInterfazCxcChoices,
    ModoInterfazCxpChoices,
)
from ewoa.inventory.services.retenciones.constants import (
    DOCINV_RET_002,
    DOCINV_RET_003,
    DOCINV_RET_004,
    DOCINV_RET_007,
    DOCINV_RET_008,
    DOCINV_RET_009,
    DOCINV_RET_010,
    SEIS_DECIMALES,
)
from ewoa.inventory.services.retenciones.documento_impuesto_service import (
    listar_serializado,
    reemplazar_impuestos_documento,
    sincronizar_desde_totales_cabecera,
    totales_desde_detalle,
)
from ewoa.inventory.services.retenciones.orquestador import (
    RetencionesAutomaticasService,
)
from ewoa.inventory.services.retenciones.resolver_contexto import CLASES_ORQUESTADOR
from ewoa.utils.formatters import formato_colombiano

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

_Q6 = SEIS_DECIMALES

CLASES_RETENCION_MANUAL = CLASES_ORQUESTADOR  # FV, FC, DS


def _q6(valor: Decimal) -> Decimal:
    return Decimal(str(valor)).quantize(_Q6, rounding=ROUND_HALF_UP)


def _normalizar_monto(valor: Any, *, campo: str) -> Decimal:
    try:
        monto = Decimal(str(valor))
    except Exception as exc:
        raise DocumentoInvalidDataError(
            mensaje=f"{campo} inválido",
            solucion="Enviar un número decimal ≥ 0.",
            error_code=DOCINV_RET_002,
            campo=campo,
        ) from exc
    if monto < 0:
        raise DocumentoInvalidDataError(
            mensaje=f"{campo} no puede ser negativo",
            solucion="Usar un valor mayor o igual a cero.",
            error_code=DOCINV_RET_002,
            campo=campo,
        )
    return _q6(monto)


def _normalizar_porcentaje(valor: Any) -> Decimal:
    """Porcentaje de retención: ≥ 0 y ≤ 100."""
    porcentaje = _normalizar_monto(valor, campo="porcentaje")
    if porcentaje > Decimal("100"):
        raise DocumentoInvalidDataError(
            mensaje="El porcentaje de retención no puede ser mayor a 100%.",
            solucion="Indique un porcentaje entre 0 y 100.",
            error_code=DOCINV_RET_007,
            campo="porcentaje",
        )
    return porcentaje


def _subtotal_sin_iva(documento: Documento) -> Decimal:
    total = _q6(Decimal(str(documento.tot_gran_total or 0)))
    iva = _q6(Decimal(str(documento.tot_valor_iva or 0)))
    sub = total - iva
    if sub < 0:
        return Decimal("0")
    return _q6(sub)


def _validar_base_vs_documento(base: Decimal, documento: Documento) -> None:
    """La base de cada línea no puede superar el subtotal sin IVA del documento."""
    tope = _subtotal_sin_iva(documento)
    if tope <= 0:
        tope = _q6(Decimal(str(documento.tot_gran_total or 0)))
    if base > tope:
        tope_fmt = formato_colombiano(tope)
        raise DocumentoInvalidDataError(
            mensaje=(
                "La base de retención no puede ser mayor al subtotal sin IVA "
                f"({tope_fmt})."
            ),
            solucion=(
                f"Ajuste la base para que no exceda el subtotal sin IVA "
                f"({tope_fmt})."
            ),
            error_code=DOCINV_RET_008,
            campo="base",
        )


def _validar_valor_vs_base(valor: Decimal, base: Decimal) -> None:
    if valor <= 0 or base <= 0:
        return
    if valor > base:
        raise DocumentoInvalidDataError(
            mensaje="El valor retenido no puede ser mayor que la base de la línea.",
            solucion="Reduzca el valor o aumente la base de la retención.",
            error_code=DOCINV_RET_009,
            campo="valor",
        )


def _validar_suma_retenciones(
    documento: Documento,
    *,
    tot_rf: Decimal,
    tot_ri: Decimal,
) -> None:
    total_doc = _q6(Decimal(str(documento.tot_gran_total or 0)))
    suma = _q6(tot_rf + tot_ri)
    if total_doc <= 0 or suma <= total_doc:
        return
    total_fmt = formato_colombiano(total_doc)
    raise DocumentoInvalidDataError(
        mensaje=(
            "La suma de retenciones no puede superar el total del documento "
            f"({total_fmt})."
        ),
        solucion=(f"Ajuste los valores para que RF + ICA no excedan {total_fmt}."),
        error_code=DOCINV_RET_010,
        campo="tot_valor_retefuente",
    )


def _validar_filas_impuestos(documento: Documento, filas: List[Dict[str, Any]]) -> None:
    for row in filas:
        base = _normalizar_monto(row.get("base", 0), campo="base")
        _validar_base_vs_documento(base, documento)
        valor = _normalizar_monto(row.get("valor", 0), campo="valor")
        _validar_valor_vs_base(valor, base)
        tipo = str(row.get("tipo") or "").lower()
        if "porcentaje" in row:
            if tipo == "reteica":
                _normalizar_por_mil_reteica(row.get("porcentaje", 0))
            else:
                _normalizar_porcentaje(row.get("porcentaje", 0))


def _normalizar_por_mil_reteica(valor: Any) -> Decimal:
    """
    ReteICA: ``porcentaje`` en impuestos[] = equivalente en % (por_mil / 10).

    Máximo 100 por mil → 10% equivalente.
    """
    pct = _normalizar_monto(valor, campo="porcentaje")
    if pct > Decimal("10"):
        raise DocumentoInvalidDataError(
            mensaje="El por mil de ReteICA no puede ser mayor a 100.",
            solucion="Use hasta 10% equivalente (100 por mil).",
            error_code=DOCINV_RET_007,
            campo="porcentaje",
        )
    return pct


def documento_aplica_cartera(documento: Documento) -> bool:
    """True si el tipo de documento tiene interfaz CxC o CxP activa."""
    tipo = documento.tipo_de_documento
    if tipo is None:
        return False
    modo_cxc = int(getattr(tipo, "modo_interfaz_cxc", 0) or 0)
    modo_cxp = int(getattr(tipo, "modo_interfaz_cxp", 0) or 0)
    return (
        modo_cxc == ModoInterfazCxcChoices.INTERFAZ_CXC
        or modo_cxp == ModoInterfazCxpChoices.INTERFAZ_CXP
    )


def documento_tiene_abonos_cartera(documento: Documento) -> bool:
    """
    Abonos reales en cartera (recibo CxC / egreso CxP), no el flag estado_pago INV.
    """
    if not documento_aplica_cartera(documento):
        return False
    clase = getattr(documento.tipo_de_documento, "clase_documento", None)
    if clase == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
        from ewoa.cxc.models.recibo import ReciboFacturaPagada

        return ReciboFacturaPagada.objects.filter(documento_id=documento.id).exists()
    if clase in (
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_DOC_SOPORTE,
    ):
        from ewoa.cxp.models.egreso_pago import EgresoObligacionPagada

        return EgresoObligacionPagada.objects.filter(documento_id=documento.id).exists()
    return False


def _bloquear_si_abonos_cartera(documento: Documento) -> None:
    if documento_tiene_abonos_cartera(documento):
        raise DocumentoInvalidDataError(
            mensaje=(
                "No se puede modificar la retención: el documento ya tiene "
                "abonos en cartera (CxC/CxP)."
            ),
            solucion=(
                "Anule o revierta los abonos de cartera antes de ajustar "
                "la retención, o cree una nota de ajuste."
            ),
            error_code=DOCINV_RET_004,
            campo="cartera",
        )


def _documento_cumple_base_minima_retencion(documento: Documento) -> bool:
    """True si al menos una línea del detalle alcanza la base mínima RF."""
    if documento.retencion_manual:
        return True

    impuestos = listar_serializado(documento.id)
    if any(
        Decimal(str(row.get("base") or 0)) > 0
        for row in impuestos
        if row.get("tipo") == "retefuente"
    ):
        return True

    from ewoa.inventory.services.retenciones.calculador_retefuente import (
        calcular_retefuente_items,
    )
    from ewoa.inventory.services.retenciones.resolver_contexto import (
        ResolverContextoRetencion,
        documento_aplica_orquestador,
    )

    if not documento_aplica_orquestador(documento):
        return False

    try:
        contexto = ResolverContextoRetencion.resolver(documento)
    except Exception:
        return False

    if not contexto.items:
        return False

    resultado = calcular_retefuente_items(contexto)
    for linea in resultado.lineas:
        if linea.valor > 0:
            return True
        if linea.base_minima is not None and linea.base >= linea.base_minima:
            return True
    return False


def _bloque_retenciones_impresion(documento: Documento) -> List[Dict[str, Any]]:
    impuestos = listar_serializado(documento.id)
    if impuestos:
        out: List[Dict[str, Any]] = []
        for row in impuestos:
            nombre = (
                "Retención en la fuente"
                if row["tipo"] == "retefuente"
                else "Retención ICA"
            )
            out.append(
                {
                    "nombre": nombre,
                    "porcentaje": float(Decimal(row["porcentaje"])),
                    "base": float(Decimal(row["base"])),
                    "total": float(Decimal(row["valor"])),
                    "grupo": row.get("grupo"),
                    "grupo_desc": row.get("grupo_desc"),
                    "gasto": row.get("gasto"),
                    "tipo": row["tipo"],
                }
            )
        return out
    base = Decimal(str(documento.tot_gran_total or 0)) - Decimal(
        str(documento.tot_valor_iva or 0)
    )
    if base < 0:
        base = Decimal("0")
    out = []
    rf = Decimal(str(documento.tot_valor_retefuente or 0))
    if rf > 0:
        pct = (
            float((rf * Decimal("100") / base).quantize(Decimal("0.01")))
            if base
            else 0.0
        )
        out.append(
            {
                "nombre": "Retención en la fuente",
                "porcentaje": pct,
                "base": float(base),
                "total": float(rf),
                "tipo": "retefuente",
            }
        )
    ri = Decimal(str(documento.tot_valor_reteica or 0))
    if ri > 0:
        pct = (
            float((ri * Decimal("100") / base).quantize(Decimal("0.01")))
            if base
            else 0.0
        )
        out.append(
            {
                "nombre": "Retención ICA",
                "porcentaje": pct,
                "base": float(base),
                "total": float(ri),
                "tipo": "reteica",
            }
        )
    return out


def _sugerencias_rf_por_grupo_gasto(documento: Documento) -> List[Dict[str, Any]]:
    """
    Filas RF sugeridas para captura manual: una por grupo (base agregada) y
    una por gasto del documento.
    """
    from collections import defaultdict

    from ewoa.inventory.models.documentos import DocumentoItem
    from ewoa.inventory.services.retenciones.resolver_contexto import (
        ResolverContextoRetencion,
    )

    filas: List[Dict[str, Any]] = []
    bases_grupo: dict[int, Decimal] = defaultdict(Decimal)
    desc_grupo: dict[int, str] = {}

    for row in DocumentoItem.objects.filter(documento_id=documento.id).select_related(
        "producto", "producto__grupo"
    ):
        producto = row.producto
        if producto is None or not producto.grupo_id:
            continue
        base = ResolverContextoRetencion._base_retencion_item_producto(row)
        if base <= 0:
            continue
        gid = int(producto.grupo_id)
        bases_grupo[gid] += base
        if gid not in desc_grupo:
            grupo = producto.grupo
            desc_grupo[gid] = str(getattr(grupo, "descripcion", None) or f"Grupo {gid}")

    for gid in sorted(bases_grupo):
        filas.append(
            {
                "tipo": "retefuente",
                "grupo": gid,
                "grupo_desc": desc_grupo[gid],
                "base": str(_q6(bases_grupo[gid])),
                "porcentaje": "0.000000",
                "valor": "0.000000",
                "origen": "manual",
            }
        )

    try:
        from ewoa.inventory.models.gasto_documento import GastoDocumento
    except ImportError:
        GastoDocumento = None  # type: ignore[misc, assignment]

    if GastoDocumento is not None:
        for row_g in GastoDocumento.objects.filter(
            documento_id=documento.id
        ).select_related("gasto"):
            base_g = Decimal(str(getattr(row_g, "valor_base", 0) or 0))
            gasto_id = getattr(row_g, "gasto_id", None)
            if base_g <= 0 or gasto_id is None:
                continue
            gasto = row_g.gasto
            nombre = (
                getattr(gasto, "nombre", None)
                or getattr(gasto, "descripcion", None)
                or f"Gasto {gasto_id}"
            )
            filas.append(
                {
                    "tipo": "retefuente",
                    "gasto": int(gasto_id),
                    "gasto_nombre": str(nombre),
                    "base": str(_q6(base_g)),
                    "porcentaje": "0.000000",
                    "valor": "0.000000",
                    "origen": "manual",
                }
            )

    return filas


def _sugerencia_reteica_config(documento: Documento) -> Dict[str, str]:
    """Porcentaje ICA / por mil configurado (empresa, gasto o tipo inventario)."""
    from django.db import transaction

    from ewoa.contabilidad.models.config_rete_ica import TipoConfigReteIca
    from ewoa.contabilidad.services.resolver_pct_ica import (
        resolver_pct_ica_porcentaje,
        resolver_valor_por_1000_ica,
    )
    from ewoa.inventory.services.retenciones.resolver_contexto import (
        ResolverContextoRetencion,
    )

    tipo_cfg: Optional[str] = None
    ref_id: Optional[int] = None
    try:
        with transaction.atomic():
            contexto = ResolverContextoRetencion.resolver(documento)
        for item in contexto.items:
            if item.origen == "gasto" and item.gasto_id is not None:
                tipo_cfg = TipoConfigReteIca.GASTO
                ref_id = int(item.gasto_id)
                break
            if item.origen == "producto" and item.tipo_inventario_id is not None:
                tipo_cfg = TipoConfigReteIca.TIPO_INVENTARIO
                ref_id = int(item.tipo_inventario_id)
                break
    except Exception:
        pass

    pct = resolver_pct_ica_porcentaje(tipo_cfg, ref_id)
    vpm = resolver_valor_por_1000_ica(tipo_cfg, ref_id)
    return {
        "porcentaje": str(pct.quantize(Decimal("0.000001"))),
        "valor_por_1000": str(_q6(vpm)),
    }


def _mensaje_reteica_no_aplica_contabilidad(
    *,
    clase_base: int,
    es_declarante: bool,
    tipo_operacion: int,
    tipo_operacion_desc: str,
) -> str:
    from ewoa.inventory.constants.concepto_compra_constants import (
        ConceptoCompraChoices,
    )
    from ewoa.inventory.constants.tipo_documento_constants import (
        TipoDocumentoConstants,
    )

    fc = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    fv = TipoDocumentoConstants.CLASE_FACTURA_VENTA
    if (
        clase_base == fc
        and es_declarante
        and tipo_operacion == ConceptoCompraChoices.COMPRAS
    ):
        return (
            f"En compras con tipo de operación «{tipo_operacion_desc}» y "
            "proveedor declarante la ReteICA no se contabiliza en el asiento "
            "(solo retefuente). Deje ReteICA en cero o cambie tipo de operación."
        )
    if clase_base == fv and not es_declarante:
        return (
            "En ventas la ReteICA solo aplica si el cliente es declarante. "
            "Deje ReteICA en cero o revise el tercero."
        )
    return (
        f"ReteICA no aplica para el tipo de operación «{tipo_operacion_desc}» "
        "en este documento. Deje ReteICA en cero antes de guardar."
    )


def _tipo_operacion_retencion_ui(
    documento: Documento,
) -> tuple[Optional[int], Optional[str]]:
    from ewoa.contabilidad.services.motor_reglas_contables.terceros_reglas_v1 import (
        resolver_tipo_operacion,
    )
    from ewoa.inventory.constants.concepto_compra_constants import (
        ConceptoCompraChoices,
    )
    from ewoa.inventory.models.documentos import DocumentoItem

    if documento.tipo_operacion is not None:
        valor = int(documento.tipo_operacion)
        if valor == ConceptoCompraChoices.NINGUNO:
            return None, None
        return valor, str(ConceptoCompraChoices(valor).label)

    items = DocumentoItem.objects.filter(documento_id=documento.id).select_related(
        "producto__tipo_inventario"
    )
    try:
        valor = resolver_tipo_operacion(documento, items)
    except Exception:
        return None, None
    return valor, str(ConceptoCompraChoices(valor).label)


def _reglas_contabilidad_retencion(documento: Documento) -> Dict[str, Any]:
    """Aplicabilidad RF/RI al contabilizar (misma tabla que motor terceros)."""
    from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
        clase_documento_cuenta_retencion,
    )
    from ewoa.contabilidad.services.motor_reglas_contables.terceros_reglas_v1 import (
        retenciones_aplicables,
    )

    tipo = documento.tipo_de_documento
    clase = getattr(tipo, "clase_documento", None)
    if clase is None:
        return {
            "aplica_retefuente": False,
            "aplica_reteica": False,
            "tipo_operacion": None,
            "tipo_operacion_desc": None,
            "tercero_es_declarante": False,
            "mensaje_reteica_no_aplica": None,
        }

    try:
        clase_base = clase_documento_cuenta_retencion(int(clase))
    except (TypeError, ValueError):
        return {
            "aplica_retefuente": False,
            "aplica_reteica": False,
            "tipo_operacion": None,
            "tipo_operacion_desc": None,
            "tercero_es_declarante": bool(
                documento.tercero and documento.tercero.es_declarante
            ),
            "mensaje_reteica_no_aplica": None,
        }

    es_declarante = bool(documento.tercero and documento.tercero.es_declarante)
    tipo_op, tipo_op_desc = _tipo_operacion_retencion_ui(documento)
    if tipo_op is None:
        aplica_rf, aplica_ri = False, False
        mensaje_ri = None
    else:
        aplica_rf, aplica_ri = retenciones_aplicables(
            int(clase), es_declarante, tipo_op
        )
        mensaje_ri = (
            None
            if aplica_ri
            else _mensaje_reteica_no_aplica_contabilidad(
                clase_base=clase_base,
                es_declarante=es_declarante,
                tipo_operacion=tipo_op,
                tipo_operacion_desc=tipo_op_desc or "",
            )
        )

    return {
        "aplica_retefuente": aplica_rf,
        "aplica_reteica": aplica_ri,
        "tipo_operacion": tipo_op,
        "tipo_operacion_desc": tipo_op_desc,
        "tercero_es_declarante": es_declarante,
        "mensaje_reteica_no_aplica": mensaje_ri,
    }


class RetencionManualService:
    """Consulta (paso 1), captura manual (paso 2) y reimputación (paso 3)."""

    @staticmethod
    def _cargar_documento(documento_id: int) -> Documento:
        try:
            return Documento.objects.select_related("tipo_de_documento", "tercero").get(
                id=documento_id
            )
        except Documento.DoesNotExist as exc:
            raise DocumentoNotFoundError() from exc

    @staticmethod
    def _validar_clase(documento: Documento) -> None:
        tipo = documento.tipo_de_documento
        clase = getattr(tipo, "clase_documento", None)
        if clase not in CLASES_RETENCION_MANUAL:
            raise DocumentoInvalidDataError(
                mensaje=(
                    "Retención manual solo aplica a Factura de Venta, "
                    "Factura de Compra o Documento soporte."
                ),
                solucion="Usar un documento de clase FV, FC o DS.",
                error_code=DOCINV_RET_003,
                campo="tipo_de_documento",
            )

    @staticmethod
    def _payload_detalle(documento: Documento) -> Dict[str, Any]:
        tipo = documento.tipo_de_documento
        aplica_cartera = documento_aplica_cartera(documento)
        tiene_abonos = documento_tiene_abonos_cartera(documento)
        return {
            "documento_id": documento.id,
            "tot_gran_total": str(_q6(Decimal(str(documento.tot_gran_total or 0)))),
            "subtotal_sin_iva": str(_subtotal_sin_iva(documento)),
            "clase_documento": getattr(tipo, "clase_documento", None),
            "clase_documento_desc": (
                TipoDocumentoConstants.get_clase_documento_display(
                    getattr(tipo, "clase_documento", None)
                )
                if tipo
                else None
            ),
            "tot_valor_retefuente": str(
                _q6(Decimal(str(documento.tot_valor_retefuente or 0)))
            ),
            "tot_valor_reteica": str(
                _q6(Decimal(str(documento.tot_valor_reteica or 0)))
            ),
            "retencion_manual": bool(documento.retencion_manual),
            "retenciones": _bloque_retenciones_impresion(documento),
            "impuestos": listar_serializado(documento.id),
            "aplica_cartera": aplica_cartera,
            "tiene_abonos_cartera": tiene_abonos,
            "puede_modificar_retencion": not tiene_abonos,
            "documento_pagado": documento.es_pagado(),
            "cumple_base_minima_retencion": _documento_cumple_base_minima_retencion(
                documento
            ),
            "logs": RetencionesAutomaticasService.resumen_ultima_ejecucion(
                documento.id
            ),
            "sugerencias_rf_grupo": _sugerencias_rf_por_grupo_gasto(documento),
            "sugerencia_reteica": _sugerencia_reteica_config(documento),
            "reglas_contabilidad_retencion": _reglas_contabilidad_retencion(
                documento
            ),
        }

    @staticmethod
    def obtener_detalle(
        usuario: "AbstractUser",
        documento_id: int,
        *,
        simular_automatica: bool = False,
    ) -> Dict[str, Any]:
        """Paso 1 — payload del modal (totales, impuestos[], flags cartera)."""
        from ewoa.inventory.services.documento_services import DocumentoService
        from ewoa.inventory.services.retenciones.notificacion_retenciones import (
            construir_payload_retenciones_documento,
            simular_retenciones_automaticas,
        )

        DocumentoService.validate_permissions(usuario, "read")
        documento = RetencionManualService._cargar_documento(documento_id)
        RetencionManualService._validar_clase(documento)
        data = RetencionManualService._payload_detalle(documento)
        if simular_automatica and not documento.es_pagado():
            preview = simular_retenciones_automaticas(documento.id)
            if preview:
                data["simulacion_automatica"] = preview
                data["tot_valor_retefuente"] = preview["tot_valor_retefuente"]
                data["tot_valor_reteica"] = preview["tot_valor_reteica"]
                if preview.get("logs"):
                    data["logs"] = preview["logs"]
        else:
            resumen = construir_payload_retenciones_documento(documento.id)
            if resumen:
                data["resumen_automatica"] = resumen
        return {
            "message": "Detalle de retención del documento",
            "data": data,
        }

    @staticmethod
    def _documento_tiene_asiento(documento: Documento) -> bool:
        from ewoa.contabilidad.models.documento_ct import DocumentoCt

        return DocumentoCt.objects.filter(
            documento_inv_origen_id=documento.id,
            anulado=False,
        ).exists()

    @staticmethod
    @atomic_tenant
    def aplicar_manual(
        usuario: "AbstractUser",
        documento_id: int,
        *,
        tot_valor_retefuente: Any = None,
        tot_valor_reteica: Any = None,
        impuestos: Optional[List[Dict[str, Any]]] = None,
        motivo: Optional[str] = None,
        recalcular_asiento: bool = True,
    ) -> Dict[str, Any]:
        """
        Persiste totales RF/RI (y/o detalle ``impuestos``), marca ``retencion_manual``
        y **siempre** reimputa el asiento CT si ya existe (paso 3).

        ``recalcular_asiento`` se ignora (compat con clientes viejos): el paso 3
        no es optativo del front. Sin asiento previo se omite sin error.
        """
        from ewoa.inventory.services.documento_services import DocumentoService
        from ewoa.inventory.services.retenciones.reimputacion_retencion_service import (
            ReimputacionRetencionService,
        )

        # El front no decide el paso 3; se mantiene el kwarg solo por compat.
        del recalcular_asiento

        DocumentoService.validate_permissions(usuario, "update")
        documento = RetencionManualService._cargar_documento(documento_id)
        RetencionManualService._validar_clase(documento)

        if documento.esta_anulado():
            raise DocumentoAnuladoError()

        _bloquear_si_abonos_cartera(documento)

        valor_ant_rf = _q6(Decimal(str(documento.tot_valor_retefuente or 0)))
        valor_ant_ri = _q6(Decimal(str(documento.tot_valor_reteica or 0)))

        if impuestos is not None:
            _validar_filas_impuestos(documento, impuestos)
            reemplazar_impuestos_documento(
                documento,
                [
                    {
                        **row,
                        "origen": row.get("origen") or "manual",
                    }
                    for row in impuestos
                ],
            )
            rf, ri = totales_desde_detalle(documento.id)
        else:
            if tot_valor_retefuente is None or tot_valor_reteica is None:
                raise DocumentoInvalidDataError(
                    mensaje="Debe enviar totales o lista de impuestos",
                    solucion=(
                        "Enviar tot_valor_retefuente y tot_valor_reteica, "
                        "o el arreglo impuestos[]."
                    ),
                    error_code=DOCINV_RET_002,
                    campo="tot_valor_retefuente",
                )
            rf = _normalizar_monto(tot_valor_retefuente, campo="tot_valor_retefuente")
            ri = _normalizar_monto(tot_valor_reteica, campo="tot_valor_reteica")

        _validar_suma_retenciones(documento, tot_rf=rf, tot_ri=ri)

        reglas_ctb = _reglas_contabilidad_retencion(documento)
        if ri > 0 and not reglas_ctb.get("aplica_reteica"):
            raise DocumentoInvalidDataError(
                mensaje=reglas_ctb.get("mensaje_reteica_no_aplica")
                or (
                    "Hay valor de ReteICA pero no aplica para contabilizar "
                    "este documento."
                ),
                solucion=(
                    "Deje ReteICA en cero, cambie el tipo de operación en "
                    "cabecera o revise el tercero (declarante)."
                ),
                error_code=DOCINV_RET_002,
                campo="tot_valor_reteica",
            )

        documento.tot_valor_retefuente = rf
        documento.tot_valor_reteica = ri
        documento.retencion_manual = True
        documento.save(
            update_fields=[
                "tot_valor_retefuente",
                "tot_valor_reteica",
                "retencion_manual",
                "updated_at",
            ]
        )

        if impuestos is None:
            sincronizar_desde_totales_cabecera(documento, origen="manual")

        tiene_asiento = RetencionManualService._documento_tiene_asiento(documento)
        reimputacion: Optional[Dict[str, Any]]
        if tiene_asiento:
            reimputacion = ReimputacionRetencionService.reimputar_asiento(documento)
        else:
            reimputacion = {
                "omitido": True,
                "motivo": "sin_asiento_previo",
            }

        motivo_txt = (motivo or "").strip() or (
            "Retención capturada manualmente desde el documento."
        )
        ejecucion_id = uuid.uuid4()
        LogRetencionAplicada.objects.create(
            documento_id=documento.id,
            ejecucion_id=ejecucion_id,
            regla_ejecutada="retencion.manual",
            aplico=True,
            motivo=motivo_txt,
            valor_calculado=rf + ri,
            valor_retefuente=rf,
            valor_reteica=ri,
            detalle={
                "origen": "retencion_manual",
                "usuario_id": getattr(usuario, "id", None),
                "valor_anterior_retefuente": str(valor_ant_rf),
                "valor_anterior_reteica": str(valor_ant_ri),
                "valor_nuevo_retefuente": str(rf),
                "valor_nuevo_reteica": str(ri),
                "recalcular_asiento": True,
                "reimputacion": reimputacion,
            },
        )

        documento.refresh_from_db(
            fields=["tot_valor_retefuente", "tot_valor_reteica", "retencion_manual"]
        )
        data = RetencionManualService._payload_detalle(documento)
        data["reimputacion"] = reimputacion
        asiento_reimputado = not bool(reimputacion.get("omitido"))
        return {
            "message": (
                "Retención manual aplicada y asiento reimputado"
                if asiento_reimputado
                else "Retención manual aplicada"
            ),
            "data": data,
        }
