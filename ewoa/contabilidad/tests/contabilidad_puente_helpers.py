"""
Helpers compartidos para pruebas del puente de contabilización (HU-CTB-002).
"""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from ewoa.contabilidad.models.config_conceptos_venta import ConfigConceptosVentaEmpresa
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
)
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoInventarioCuentaContableFactory,
    TipoInventarioTarifaIvaCuentaContableFactory,
)
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.inventory.tests.factories import DianTarifaIvaFactory, ProductoFactory


def cuenta_detalle_contabilidad(**kwargs):
    suffix = kwargs.pop("suffix", uuid4().hex[:4])
    defaults = {
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "cuenta_contable": f"4135{suffix}",
        "activo": True,
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


def tarifa_iva_sin_impuesto():
    return DianTarifaIvaFactory(
        porcentaje=Decimal("0"),
        exento=True,
        excluido=False,
    )


def producto_servicio_sin_inventario(
    *,
    tipo_inventario: TipoDeInventario | None = None,
    tarifa_iva=None,
    **producto_kwargs,
):
    """
    Producto de servicio sin movimiento de inventario (asiento FP + base).
    """
    if tipo_inventario is None:
        tipo_inventario = TipoDeInventarioFactory(
            activo=True,
            es_servicio=True,
            controla_inventario=False,
        )
    if tarifa_iva is None:
        tarifa_iva = tarifa_iva_sin_impuesto()
    producto = ProductoFactory(
        activo=True,
        tipo_inventario=tipo_inventario,
        tarifa_iva=tarifa_iva,
        **producto_kwargs,
    )
    return producto, tarifa_iva


def parametrizar_tipo_inventario_contabilidad(
    *,
    tipo_inventario: TipoDeInventario,
    clase_documento: int,
    tarifa_iva,
    cuenta_proceso=None,
    cuenta_devoluciones_descuentos=None,
    cuenta_devoluciones_tarifa=None,
    cuenta_descuentos=None,
    cuenta_inventario=None,
    cuenta_costo=None,
) -> tuple[TipoInventarioCuentaContable, object]:
    """
    Crea parametrización TI + tarifa IVA requerida por el motor v1.
    """
    cuenta_proceso = cuenta_proceso or cuenta_detalle_contabilidad(
        cuenta_contable=f"61{uuid4().hex[:4]}"
    )
    registro = TipoInventarioCuentaContableFactory(
        tipo_inventario=tipo_inventario,
        clase_documento=clase_documento,
        cuenta_contable_proceso=cuenta_proceso,
        cuenta_contable_devoluciones_descuentos=cuenta_devoluciones_descuentos,
        cuenta_contable_descuentos=cuenta_descuentos,
    )
    TipoInventarioTarifaIvaCuentaContableFactory(
        tipo_inventario_cuenta=registro,
        tarifa_iva=tarifa_iva,
        cuenta_contable_proceso=cuenta_proceso,
        cuenta_contable_iva=cuenta_detalle_contabilidad(
            cuenta_contable=f"2408{uuid4().hex[:4]}"
        ),
        cuenta_contable_inventario=cuenta_inventario
        or cuenta_detalle_contabilidad(cuenta_contable=f"14{uuid4().hex[:4]}"),
        cuenta_contable_costo=cuenta_costo
        or cuenta_detalle_contabilidad(cuenta_contable=f"61{uuid4().hex[:4]}"),
        cuenta_contable_devoluciones=cuenta_devoluciones_tarifa,
    )
    return registro, cuenta_proceso


def parametrizar_conceptos_venta_contabilidad(
    *,
    cuenta_propina=None,
    cuenta_bolsa=None,
    cuenta_domicilio=None,
    cuenta_flete=None,
    cuenta_ajuste_al_peso=None,
    cuenta_anticipo_cliente=None,
) -> ConfigConceptosVentaEmpresa:
    """
    Crea parametrización de conceptos de venta para pruebas del motor.
    """
    registro, _ = ConfigConceptosVentaEmpresa.objects.get_or_create(
        registro_unico=True,
        defaults={},
    )
    suf = uuid4().hex[:4]
    registro.cuenta_propina = cuenta_propina or cuenta_detalle_contabilidad(
        cuenta_contable=f"2815{suf}"
    )
    registro.cuenta_bolsa = cuenta_bolsa or cuenta_detalle_contabilidad(
        cuenta_contable=f"2495{suf}"
    )
    registro.cuenta_domicilio = cuenta_domicilio or cuenta_detalle_contabilidad(
        cuenta_contable=f"4146{suf}"
    )
    registro.cuenta_flete = cuenta_flete or cuenta_detalle_contabilidad(
        cuenta_contable=f"4147{suf}"
    )
    registro.cuenta_ajuste_al_peso = (
        cuenta_ajuste_al_peso
        or cuenta_detalle_contabilidad(cuenta_contable=f"4295{suf}")
    )
    registro.cuenta_anticipo_cliente = (
        cuenta_anticipo_cliente
        or cuenta_detalle_contabilidad(cuenta_contable=f"2805{suf}")
    )
    registro.save()
    return registro
