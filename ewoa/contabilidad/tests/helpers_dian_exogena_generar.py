"""Helpers — pruebas generación información exógena DIAN."""

from __future__ import annotations

from decimal import Decimal

from ewoa.common.tests.factories import TerceroFactory, TipoDeIdentificacionFactory
from ewoa.contabilidad.constants.dian_exogena_generar import FORMATOS_IMPLEMENTADOS
from ewoa.contabilidad.data.dian_exogena_columna_destino_seed import (
    COLUMNAS_DESTINO_POR_FORMATO,
)
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    TipoCuentaChoices,
)
from ewoa.contabilidad.models.uvt import Uvt
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
)
from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaConceptoFactory,
    DianExogenaCuentaContableFactory,
    DianExogenaFormatoFactory,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory

FORMATOS_MOVIMIENTO_NIT = frozenset({1003, 2275})
FORMATOS_MOVIMIENTO_NIT_COLUMNA = frozenset({1004, 1005, 1006})
FORMATOS_MOVIMIENTO_CUENTA = frozenset({1001, 1007})
FORMATOS_SALDO_NIT = frozenset({1008, 1009, 1010, 1012})
FORMATOS_SALDO_CUENTA = frozenset({1011})
FORMATOS_ESPECIALES = frozenset({1647, 2276})


def seed_columnas_destino_formato(formato) -> None:
    from ewoa.contabilidad.data.dian_exogena_columna_destino_seed import (
        COLUMNAS_DESTINO_POR_FORMATO,
    )
    from ewoa.contabilidad.models.dian_exogena import DianExogenaColumnaDestino
    from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
        invalidar_cache_columnas_destino,
    )

    filas = COLUMNAS_DESTINO_POR_FORMATO.get(int(formato.formato), [])
    for columna, descripcion in filas:
        DianExogenaColumnaDestino.objects.update_or_create(
            formato=formato,
            columna=columna,
            defaults={"descripcion": descripcion},
        )
    if filas:
        invalidar_cache_columnas_destino(int(formato.formato))


def _setup_datos_formato_1647(
    *,
    anio: int,
    cuenta_anticipo,
    tercero_origen,
    valor_movimiento: Decimal,
) -> None:
    """Factura venta contabilizada + crédito en cuenta anticipo (requisito formato 1647)."""
    tipo_factura = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    tercero_destino = TerceroFactory(
        identificacion="8001647001",
        descripcion="TERCERO DESTINO 1647",
        tipo_identificacion=tercero_origen.tipo_identificacion,
    )
    documento_inv = DocumentoFactory(
        tipo_de_documento=tipo_factura,
        tercero=tercero_origen,
        tot_gran_total=valor_movimiento,
        anulado=False,
    )
    documento_ct = DocumentoCtFactory(
        anio=anio,
        mes=6,
        anulado=False,
        documento_inv_origen=documento_inv,
    )
    DocumentoCtItemFactory(
        documento=documento_ct,
        cuenta_contable=cuenta_anticipo,
        tercero=tercero_destino,
        valor_movimiento=valor_movimiento,
        debito_credito="C",
    )


def setup_formato_exogena(
    codigo_formato: int,
    *,
    anio: int = 2024,
    valor_movimiento: Decimal = Decimal("1500000"),
):
    """Crea formato, concepto, cuenta y datos contables mínimos para generar Excel."""
    Uvt.objects.get_or_create(
        anio=anio,
        defaults={"valor": Decimal("47000")},
    )
    formato = DianExogenaFormatoFactory(
        formato=codigo_formato,
        descripcion=f"Formato prueba {codigo_formato}",
        cuantia_minima_uvts=Decimal("0"),
    )
    seed_columnas_destino_formato(formato)

    kwargs_cuenta = {
        "cuenta_contable": f"51{codigo_formato:04d}01",
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "requiere_nit": True,
        "activo": True,
    }
    if codigo_formato == 2276:
        kwargs_cuenta["naturaleza"] = NaturalezaChoices.DEBITO

    cuenta = PlanDeCuentasFactory(**kwargs_cuenta)
    tipo_nit = TipoDeIdentificacionFactory(
        codigo_dian="31",
        requiere_nombre_completo=False,
    )
    tercero = TerceroFactory(
        identificacion=f"9{codigo_formato:08d}"[:10],
        descripcion=f"TERCERO FORMATO {codigo_formato}",
        tipo_identificacion=tipo_nit,
    )
    concepto = DianExogenaConceptoFactory(
        formato=formato,
        concepto=codigo_formato,
        descripcion=f"Concepto {codigo_formato}",
        aplica_cuantia_minima=False,
    )

    modo = "I" if codigo_formato == 2276 else "D"
    col_dest = None
    filas = COLUMNAS_DESTINO_POR_FORMATO.get(codigo_formato, [])
    if filas:
        col_dest = filas[0][0]

    DianExogenaCuentaContableFactory(
        concepto=concepto,
        cuenta_contable=cuenta,
        modo_calculo_valor=modo,
        columna_destino=col_dest,
    )

    if codigo_formato in FORMATOS_SALDO_NIT | FORMATOS_SALDO_CUENTA:
        SaldoContableFactory(
            anio=anio,
            mes=12,
            cuenta_contable=cuenta,
            tercero=tercero if codigo_formato in FORMATOS_SALDO_NIT else None,
            saldo_anterior=valor_movimiento,
            total_debitos=Decimal("0"),
            total_creditos=Decimal("0"),
        )
    elif codigo_formato == 1647:
        _setup_datos_formato_1647(
            anio=anio,
            cuenta_anticipo=cuenta,
            tercero_origen=tercero,
            valor_movimiento=valor_movimiento,
        )
    else:
        doc = DocumentoCtFactory(anio=anio, mes=6, anulado=False)
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=valor_movimiento,
            debito_credito="D",
            base_tarifa_origen=valor_movimiento,
        )

    payload_extra = {}
    if codigo_formato == 1647:
        payload_extra["cuenta_anticipo"] = cuenta.cuenta_contable[:4]

    return formato, payload_extra


def payload_generar_formato(formato, anio: int = 2024, **extra):
    data = {
        "formato": formato.id,
        "anio": anio,
        "incluir_telefono_en_dir": False,
    }
    data.update(extra)
    return data


def payload_generar_todos(anio: int = 2024, **extra):
    data = {
        "anio": anio,
        "incluir_telefono_en_dir": False,
    }
    data.update(extra)
    return data


def setup_todos_formatos_implementados(*, anio: int = 2024):
    """Crea en BD todos los formatos implementados con datos mínimos de prueba."""
    cuenta_anticipo = ""
    for codigo_formato in formatos_implementados_ordenados():
        _, extra = setup_formato_exogena(codigo_formato, anio=anio)
        if codigo_formato == 1647:
            cuenta_anticipo = extra.get("cuenta_anticipo", "")
    return cuenta_anticipo


def formatos_implementados_ordenados():
    return sorted(FORMATOS_IMPLEMENTADOS)
