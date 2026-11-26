"""Mensajes orientados al usuario final en el motor contable."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, DocumentoItem
from ewoa.utils.formatters import formato_colombiano

if TYPE_CHECKING:
    from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
    from ewoa.inventory.models.bodega import Bodega

MAX_DESCRIPCION_PRODUCTO = 50

# Capas del motor de inventario (``DocumentoCtItem.regla_motor["capa"]``).
# La reimputación de retención solo toca estas capas + forma de pago.
CAPA_MOTOR_RETENCION = "retencion"
CAPA_MOTOR_FORMA_PAGO = "forma_pago"
CAPA_MOTOR_TIPO_INVENTARIO = "tipo_inventario"
CAPA_MOTOR_GASTO = "gasto"
CAPA_MOTOR_ACTIVO_FIJO = "activo_fijo"
CAPA_MOTOR_CONCEPTOS_VENTA = "conceptos_venta"


def formato_importe(value, *, decimales: int = 0) -> str:
    """Importe legible en mensajes y logs del motor (formato colombiano)."""
    return formato_colombiano(value, decimales=decimales)


def _truncar_texto(texto: str, max_len: int = MAX_DESCRIPCION_PRODUCTO) -> str:
    texto = (texto or "").strip()
    if len(texto) <= max_len:
        return texto
    return f"{texto[: max_len - 1].rstrip()}…"


CAPA_IMPUESTO_DISPLAY = {
    "ibua": "IBUA",
    "icui": "ICUI",
    "licor": "licor",
    "cigarrillo": "cigarrillos",
    "inc": "INC",
}


def etiqueta_documento(documento: Documento) -> str:
    tipo = getattr(documento.tipo_de_documento, "codigo", None) or "documento"
    prefijo = documento.prefijo or ""
    numero = documento.numero_documento
    return f"{tipo} {prefijo}-{numero}"


def etiqueta_producto_item(item: DocumentoItem) -> str:
    producto = item.producto
    if producto is None:
        return f"línea {item.numero_item}"
    desc = _truncar_texto(producto.descripcion or "")
    codigo = (producto.codigo or "").strip()
    linea = f"línea {item.numero_item}"
    if desc and codigo:
        return f"{linea} — {desc} ({codigo})"
    if desc:
        return f"{linea} — {desc}"
    if codigo:
        return f"{linea} — {codigo}"
    return linea


def etiqueta_tipo_inventario(producto) -> str:
    tipo_inv = getattr(producto, "tipo_inventario", None)
    if tipo_inv is None:
        return "sin tipo asignado"
    desc = (tipo_inv.descripcion or "").strip()
    if desc:
        return desc
    tipo_id = getattr(producto, "tipo_inventario_id", None)
    return f"ID {tipo_id}" if tipo_id is not None else "sin tipo asignado"


def etiqueta_clase_documento(clase_documento: int) -> str:
    return TipoDocumentoConstants.get_clase_documento_display(clase_documento)


def nombre_capa_impuesto(capa: str) -> str:
    return CAPA_IMPUESTO_DISPLAY.get(capa.lower(), capa.upper())


def primer_item_sin_tipo_inventario(
    items: list[DocumentoItem],
) -> DocumentoItem | None:
    for item in items:
        producto = item.producto
        if producto is None or producto.tipo_inventario_id is None:
            return item
    return None


def etiqueta_forma_pago(*, forma_pago=None, forma_pago_id: int | None = None) -> str:
    fp = forma_pago
    if fp is None and forma_pago_id is not None:
        from ewoa.inventory.models.forma_pago import FormaDePago

        fp = FormaDePago.objects.filter(pk=forma_pago_id).only("descripcion").first()
    if fp is None:
        if forma_pago_id is not None:
            return f"forma de pago (ID {forma_pago_id})"
        return "forma de pago"
    desc = (getattr(fp, "descripcion", None) or "").strip()
    if desc:
        return f'"{desc}"'
    return f"forma de pago (ID {fp.pk})"


def etiqueta_recibo_cxc(recibo) -> str:
    prefijo = ""
    if getattr(recibo, "bodega_id", None):
        bodega = getattr(recibo, "bodega", None)
        prefijo = getattr(bodega, "prefijo", "") or ""
    tipo = getattr(recibo, "tipo_documento_recibo", "recibo")
    numero = getattr(recibo, "numero_recibo", recibo.pk)
    if prefijo:
        return f"recibo CxC {tipo} {prefijo}-{numero}"
    return f"recibo CxC {tipo} #{numero}"


def etiqueta_egreso_cxp(egreso) -> str:
    prefijo = ""
    if getattr(egreso, "bodega_id", None):
        bodega = getattr(egreso, "bodega", None)
        prefijo = getattr(bodega, "prefijo", "") or ""
    numero = getattr(egreso, "numero_egreso", egreso.pk)
    if prefijo:
        return f"egreso CxP {prefijo}-{numero}"
    return f"egreso CxP #{numero}"


def etiqueta_pos_recibo(recibo) -> str:
    prefijo = ""
    if getattr(recibo, "bodega_id", None):
        bodega = getattr(recibo, "bodega", None)
        prefijo = getattr(bodega, "prefijo", "") or ""
    numero = getattr(recibo, "numero", recibo.pk)
    clase = type(recibo).__name__
    tipo = "ingreso" if "Ingreso" in clase else "egreso"
    if prefijo:
        return f"recibo POS {tipo} {prefijo}-{numero}"
    return f"recibo POS {tipo} #{numero}"


def _descripcion_banco_caja(banco_caja) -> str:
    if banco_caja is None:
        return ""
    return (getattr(banco_caja, "descripcion", None) or "").strip()


def observaciones_forma_pago(
    *,
    forma_pago,
    documento_pago_id: int | None = None,
    forma_pago_id: int | None = None,
) -> str:
    """Deprecated: el motor ya no escribe observaciones técnicas."""
    return ""


def regla_motor_forma_pago(
    *,
    forma_pago=None,
    documento_pago_id: int | None = None,
    forma_pago_id: int | None = None,
) -> dict:
    fp_pk = forma_pago_id
    if fp_pk is None and forma_pago is not None:
        fp_pk = getattr(forma_pago, "pk", None)
    return {
        "capa": CAPA_MOTOR_FORMA_PAGO,
        "fp_id": fp_pk,
        "pago_id": documento_pago_id,
    }


def observaciones_retencion(
    *,
    tipo_retencion: str,
    tipo_operacion: str | None = None,
    declarante: str | None = None,
    cuenta,
) -> str:
    """Deprecated: metadatos van en ``regla_motor``."""
    return ""


def regla_motor_retencion(
    *,
    tipo_retencion: str,
    tipo_operacion: str | None = None,
    declarante: str | None = None,
    grupo_id: int | None = None,
    gasto_id: int | None = None,
    origen: str | None = None,
) -> dict:
    meta: dict = {
        "capa": CAPA_MOTOR_RETENCION,
        "tipo_ret": tipo_retencion,
    }
    if tipo_operacion:
        meta["tipo_op"] = tipo_operacion
    if declarante is not None:
        meta["declarante"] = declarante
    if grupo_id is not None:
        meta["grupo_id"] = grupo_id
    if gasto_id is not None:
        meta["gasto_id"] = gasto_id
    if origen:
        meta["origen"] = origen
    return meta


def observaciones_tipo_inventario(
    *,
    capa: str,
    item: DocumentoItem,
    producto,
    cuenta,
    origen_cuenta: str,
) -> str:
    return ""


def regla_motor_tipo_inventario(
    *,
    capa: str,
    item: DocumentoItem,
    producto,
    origen_cuenta: str,
) -> dict:
    return {
        "capa": "tipo_inventario",
        "subcapa": (capa or "").lower(),
        "item_id": getattr(item, "pk", None),
        "tipo_inv_id": getattr(producto, "tipo_inventario_id", None),
        "cuenta_origen": origen_cuenta,
    }


def regla_motor_conceptos_venta(*, concepto: str) -> dict:
    return {
        "capa": CAPA_MOTOR_CONCEPTOS_VENTA,
        "concepto": (concepto or "").lower(),
    }


def observaciones_activo_fijo(
    *,
    capa: str,
    linea_af,
    activo_fijo,
    tipo_activo,
    cuenta,
) -> str:
    return ""


def regla_motor_activo_fijo(
    *,
    capa: str,
    linea_af,
    activo_fijo,
    tipo_activo,
) -> dict:
    return {
        "capa": "activo_fijo",
        "subcapa": (capa or "").lower(),
        "af_doc_id": getattr(linea_af, "pk", None),
        "af_id": getattr(activo_fijo, "pk", None),
        "tipo_id": getattr(tipo_activo, "pk", None),
    }


def observaciones_pos_tesoreria(*, es_caja: bool, cuenta) -> str:
    return ""


def regla_motor_pos_tesoreria(*, es_caja: bool) -> dict:
    return {
        "capa": "pos",
        "subcapa": "caja" if es_caja else "contra",
    }


def observaciones_cabecera_documento_ct(
    *, etiqueta_origen: str, prefijo: str, numero
) -> str:
    return f"Contabilización automática de {etiqueta_origen} {prefijo}-{numero}"


def etiqueta_cuenta_bancaria_caja(
    cuenta_bancaria_caja=None,
    *,
    cuenta_bancaria_caja_id: int | None = None,
) -> str:
    """
    Etiqueta legible para tesorería CxC/CxP: banco o caja + número de cuenta.

    No expone el ID interno; prioriza datos del catálogo ``ttp_cuenta_bancaria_caja``.
    """
    cbc = cuenta_bancaria_caja
    if cbc is None and cuenta_bancaria_caja_id is not None:
        from ewoa.cxc.models.banco_caja import CuentaBancariaCaja

        cbc = (
            CuentaBancariaCaja.objects.select_related("banco_caja")
            .filter(pk=cuenta_bancaria_caja_id)
            .first()
        )
    if cbc is None:
        return "cuenta bancaria o caja"

    banco_desc = _descripcion_banco_caja(getattr(cbc, "banco_caja", None))
    if not banco_desc and getattr(cbc, "banco_caja_id", None):
        from ewoa.cxc.models.banco_caja import BancoCaja

        banco = (
            BancoCaja.objects.filter(pk=cbc.banco_caja_id).only("descripcion").first()
        )
        banco_desc = _descripcion_banco_caja(banco)

    numero = (getattr(cbc, "numero_cuenta", None) or "").strip()
    if banco_desc and numero:
        return f'"{banco_desc}" — número de cuenta {numero}'
    if banco_desc:
        return f'"{banco_desc}"'
    if numero:
        return f"número de cuenta {numero}"
    return "cuenta bancaria o caja (sin banco ni número configurados)"


CAPA_CONTABLE_DISPLAY = {
    "base": "venta o ingreso",
    "iva": "IVA",
    "inc": "INC",
    "ibua": "IBUA",
    "icui": "ICUI",
    "licor": "licor",
    "cigarrillo": "cigarrillos",
    "inventario": "inventario",
    "costo": "costo de venta",
}


def codigo_cuenta_contable(cuenta: PlanDeCuentas | None) -> str:
    if cuenta is None:
        return "contable"
    codigo = (cuenta.cuenta_contable or "").strip()
    return codigo or str(cuenta.pk or "contable")


def _capa_desde_observaciones(observaciones: str) -> str:
    """Fallback legacy: capa desde texto de observaciones (asientos viejos)."""
    texto = (observaciones or "").strip()
    if "|" in texto:
        texto = texto.split("|", 1)[0].strip()
    if texto.upper().startswith("TI "):
        capa = texto[3:].split("|", 1)[0].strip().lower()
        return CAPA_CONTABLE_DISPLAY.get(capa, capa)
    if "caja o banco" in texto.lower() or "tesorería pos" in texto.lower():
        return "tesorería (caja o banco)"
    if "contrapartida" in texto.lower():
        return "contrapartida"
    if "forma de pago" in texto.lower():
        return "forma de pago"
    if "retención" in texto.lower():
        return "retención"
    if "caja" in texto.lower():
        return "tesorería (caja o banco)"
    if "contra" in texto.lower():
        return "contrapartida"
    return "contable"


def capa_desde_linea(linea) -> str:
    """Resuelve capa legible desde ``regla_motor`` o, en legacy, observaciones."""
    meta = getattr(linea, "regla_motor", None) or {}
    if isinstance(meta, dict) and meta.get("capa"):
        capa = str(meta["capa"]).lower()
        sub = str(meta.get("subcapa") or "").lower()
        if capa == "tipo_inventario" and sub:
            return CAPA_CONTABLE_DISPLAY.get(sub, sub)
        if capa == "retencion":
            return "retención"
        if capa == "forma_pago":
            return "forma de pago"
        if capa == "activo_fijo":
            return (
                CAPA_CONTABLE_DISPLAY.get(sub, "activo fijo") if sub else "activo fijo"
            )
        if capa == "gasto":
            return CAPA_CONTABLE_DISPLAY.get(sub, "gasto") if sub else "gasto"
        if capa == "pos":
            return "tesorería (caja o banco)" if sub == "caja" else "contrapartida"
        return capa
    return _capa_desde_observaciones(getattr(linea, "observaciones", "") or "")


def _forma_pago_id_desde_linea(linea) -> int | None:
    meta = getattr(linea, "regla_motor", None) or {}
    if isinstance(meta, dict) and meta.get("fp_id") is not None:
        try:
            return int(meta["fp_id"])
        except (TypeError, ValueError):
            pass
    observaciones = getattr(linea, "observaciones", "") or ""
    marcador = "fp_id="
    if marcador not in observaciones:
        return None
    fragmento = observaciones.split(marcador, 1)[1]
    numero = fragmento.split("|", 1)[0].split(")", 1)[0].strip()
    try:
        return int(numero)
    except (TypeError, ValueError):
        return None


def validar_centro_costo_requerido(
    *,
    cuenta,
    centro_costo_id: int | None,
    contexto: str,
    solucion: str,
) -> None:
    """Lanza CTBEVT_028 si la cuenta PUC exige centro de costo y no se aportó."""
    if cuenta is None or not getattr(cuenta, "requiere_centro_costo", False):
        return
    if centro_costo_id is not None:
        return

    from ewoa.contabilidad.errors.errores_contabilizar_documento import (
        ContabilizarDocumentoReglaError,
    )

    codigo = codigo_cuenta_contable(cuenta)
    raise ContabilizarDocumentoReglaError(
        "CTBEVT_028",
        (
            f"{contexto} falta el centro de costo y la cuenta {codigo} lo exige. "
            f"{solucion}"
        ),
    )


def _etiqueta_bodega(bodega: Bodega | None) -> str:
    if bodega is None:
        return ""
    desc = (bodega.descripcion or "").strip()
    prefijo = (bodega.prefijo or "").strip()
    if desc and prefijo:
        return f"{desc} ({prefijo})"
    if desc:
        return desc
    if prefijo:
        return prefijo
    return f"ID {bodega.pk}" if bodega.pk is not None else "la bodega"


def _etiqueta_usuario(usuario) -> str:
    if usuario is None:
        return "el usuario"
    nombre = getattr(usuario, "username_sin_prefijo", None) or getattr(
        usuario, "username", None
    )
    return f"«{nombre}»" if nombre else "el usuario"


def centro_costo_id_desde_bodega_usuario(documento: Documento) -> int | None:
    """Centro de costo configurado en la bodega del usuario del documento."""
    usuario = getattr(documento, "usuario", None)
    if usuario is None:
        return None
    bodega = getattr(usuario, "bodega", None)
    if bodega is None:
        return None
    return bodega.centro_costo_id


def centro_costo_id_para_cuenta_desde_bodega(
    *,
    bodega: Bodega | None,
    cuenta: PlanDeCuentas | None,
    contexto: str,
) -> int | None:
    """
    Si la cuenta exige centro de costo, lo toma de la bodega indicada.

    Lanza CTBEVT_028 si falta bodega o centro de costo en la bodega.
    """
    if cuenta is None or not cuenta.requiere_centro_costo:
        return None

    from ewoa.contabilidad.errors.errores_contabilizar_documento import (
        ContabilizarDocumentoReglaError,
    )

    codigo = codigo_cuenta_contable(cuenta)
    if bodega is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_028",
            (
                f"{contexto} falta el centro de costo y la cuenta {codigo} lo exige. "
                "La línea no tiene bodega asociada."
            ),
        )

    if bodega.centro_costo_id is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_028",
            (
                f"{contexto} falta el centro de costo y la cuenta {codigo} lo exige. "
                f"La bodega «{_etiqueta_bodega(bodega)}» no tiene centro de costo. "
                "Asígnelo en Inventario → Bodegas."
            ),
        )

    return bodega.centro_costo_id


def centro_costo_id_para_cuenta_desde_bodega_usuario(
    *,
    documento: Documento,
    cuenta,
    contexto: str,
) -> int | None:
    """
    Si la cuenta exige centro de costo, lo toma de la bodega del usuario del documento.

    Lanza CTBEVT_028 si falta usuario, bodega o centro de costo en la bodega.
    """
    if cuenta is None or not getattr(cuenta, "requiere_centro_costo", False):
        return None

    from ewoa.contabilidad.errors.errores_contabilizar_documento import (
        ContabilizarDocumentoReglaError,
    )

    codigo = codigo_cuenta_contable(cuenta)
    usuario = getattr(documento, "usuario", None)
    if usuario is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_028",
            (
                f"{contexto} falta el centro de costo y la cuenta {codigo} lo exige. "
                "El documento no tiene usuario asociado; no se puede obtener la bodega."
            ),
        )

    from ewoa.users.utils import bodega_operativa_en_tenant_para_usuario

    bodega = bodega_operativa_en_tenant_para_usuario(usuario)
    if bodega is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_028",
            (
                f"{contexto} falta el centro de costo y la cuenta {codigo} lo exige. "
                f"El usuario {_etiqueta_usuario(usuario)} no tiene bodega asignada. "
                "Asigne una bodega al usuario en Administración → Usuarios."
            ),
        )

    return centro_costo_id_para_cuenta_desde_bodega(
        bodega=bodega,
        cuenta=cuenta,
        contexto=contexto,
    )


def error_centro_costo_desde_linea_asiento(
    linea,
    *,
    documento=None,
    origen: str | None = None,
):
    """
    Mensaje CTBEVT_028 según el origen del dato (producto, forma de pago, recibo, etc.).
    """
    from ewoa.contabilidad.errors.errores_contabilizar_documento import (
        ContabilizarDocumentoReglaError,
    )
    from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
    from ewoa.inventory.models.documentos import DocumentoItem

    cuenta = (
        PlanDeCuentas.objects.filter(pk=linea.cuenta_contable_id).first()
        if getattr(linea, "cuenta_contable_id", None)
        else None
    )
    codigo = codigo_cuenta_contable(cuenta)
    capa = capa_desde_linea(linea)

    if getattr(linea, "documento_item_id", None):
        item = (
            DocumentoItem.objects.select_related(
                "producto",
                "documento__tipo_de_documento",
            )
            .filter(pk=linea.documento_item_id)
            .first()
        )
        if item is not None:
            doc = documento or item.documento
            usuario = getattr(doc, "usuario", None)
            bodega = None
            if usuario is not None:
                from ewoa.users.utils import bodega_operativa_en_tenant_para_usuario

                bodega = bodega_operativa_en_tenant_para_usuario(usuario)
            if usuario is None:
                detalle = (
                    "El documento no tiene usuario asociado; no se puede obtener "
                    "el centro de costo desde la bodega."
                )
            elif bodega is None:
                detalle = (
                    f"El usuario {_etiqueta_usuario(usuario)} no tiene bodega asignada. "
                    "Asigne una bodega al usuario en Administración → Usuarios."
                )
            elif getattr(bodega, "centro_costo_id", None) is None:
                detalle = (
                    f"La bodega «{_etiqueta_bodega(bodega)}» del usuario no tiene centro de costo. "
                    "Asígnelo en Inventario → Bodegas."
                )
            else:
                detalle = "Revise la bodega del usuario y la parametrización contable del producto."
            return ContabilizarDocumentoReglaError(
                "CTBEVT_028",
                (
                    f"En {etiqueta_documento(doc)}, la {etiqueta_producto_item(item)} "
                    f"no aporta centro de costo y la cuenta {codigo} ({capa}) lo exige. "
                    f"{detalle}"
                ),
            )

    if getattr(linea, "documento_pago_id", None) and documento is not None:
        fp = etiqueta_forma_pago(forma_pago_id=_forma_pago_id_desde_linea(linea))
        return ContabilizarDocumentoReglaError(
            "CTBEVT_028",
            (
                f"En {etiqueta_documento(documento)} la forma de pago {fp} "
                f"no aporta centro de costo y la cuenta {codigo} ({capa}) lo exige. "
                "Asigne centro de costo en la bodega del usuario o revise "
                "Contabilidad → Formas de pago / PUC."
            ),
        )

    if origen == "cxc":
        return ContabilizarDocumentoReglaError(
            "CTBEVT_028",
            (
                f"En el recibo de caja falta el centro de costo para la cuenta {codigo} "
                f"({capa}). Revise la parametrización de tesorería o el tercero del recibo."
            ),
        )
    if origen == "cxp":
        return ContabilizarDocumentoReglaError(
            "CTBEVT_028",
            (
                f"En el egreso de pago falta el centro de costo para la cuenta {codigo} "
                f"({capa}). Revise la parametrización de tesorería o el tercero del egreso."
            ),
        )
    if origen == "pos":
        return ContabilizarDocumentoReglaError(
            "CTBEVT_028",
            (
                f"En el recibo POS falta el centro de costo para la cuenta {codigo} "
                f"({capa}). Asigne centro de costo al tercero del recibo o revise el PUC."
            ),
        )

    return ContabilizarDocumentoReglaError(
        "CTBEVT_028",
        (
            "Al contabilizar automáticamente falta el centro de costo exigido por una "
            "cuenta del PUC. Revise la bodega del usuario, la forma de pago y la "
            "parametrización contable."
        ),
    )
