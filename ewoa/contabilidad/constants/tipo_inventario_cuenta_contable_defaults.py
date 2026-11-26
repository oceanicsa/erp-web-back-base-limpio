"""
Plantillas de parametrización contable por tipo de inventario.

Los códigos PUC son los del catálogo Oceanic (PUC.csv). Cuando el diagrama de
negocio cita otro código (p. ej. 240405), se usa la cuenta equivalente del PUC.

Tipos de inventario por defecto: Mercancía, Servicio y Materia prima.
FC = Factura de compra. FV = Factura de venta.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_inventario import TipoInventarioClasificacionChoices

# Mercancía — FC / Documento Soporte (DS hereda FC)
CUENTA_FC_MERCANCIA_COMPRA_0 = "14350501"
CUENTA_FC_MERCANCIA_COMPRA_EXENTO = "14350502"
CUENTA_FC_MERCANCIA_COMPRA_EXCLUIDO = "14350503"
CUENTA_FC_MERCANCIA_COMPRA_5 = "14350504"
CUENTA_FC_MERCANCIA_COMPRA_19 = "14350505"
CUENTA_FC_MERCANCIA_IVA_5 = "24080503"
CUENTA_FC_MERCANCIA_IVA_19 = "24080504"
CUENTA_FC_MERCANCIA_IBUA = "14350506"
CUENTA_FC_MERCANCIA_ICUI = "14350507"
CUENTA_FC_MERCANCIA_CIGARRILLO = "14350508"
CUENTA_FC_MERCANCIA_LICOR = "14350509"

# Servicio — FC legacy (Honorarios/Arrendamientos FC; Servicio no se pobla en FC/DS)
CUENTA_FC_SERVICIO_BASE = "513595"
CUENTA_FC_SERVICIO_IVA_5 = "24081501"
CUENTA_FC_SERVICIO_IVA_19 = "24081502"
CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO = "14350501"

# Mercancía — FV (diagrama: ventas 413501xx, IVA gen. 2408050x, inv/costo 143505/613595)
CUENTA_FV_MERCANCIA_VENTAS_0 = "41350101"
CUENTA_FV_MERCANCIA_VENTAS_EXENTO = "41350102"
CUENTA_FV_MERCANCIA_VENTAS_EXCLUIDO = "41350103"
CUENTA_FV_MERCANCIA_VENTAS_5 = "41350104"
CUENTA_FV_MERCANCIA_VENTAS_19 = "41350105"
CUENTA_FV_MERCANCIA_VENTAS_BASE = CUENTA_FV_MERCANCIA_VENTAS_0
CUENTA_FV_MERCANCIA_IVA_5 = "24080501"
CUENTA_FV_MERCANCIA_IVA_19 = "24080502"
CUENTA_FV_MERCANCIA_INC = "249501"
CUENTA_FV_MERCANCIA_IBUA = "24089901"
CUENTA_FV_MERCANCIA_ICUI = "24089902"
CUENTA_FV_MERCANCIA_LICOR = "246405"
CUENTA_FV_MERCANCIA_CIGARRILLO = "246415"
CUENTA_FV_MERCANCIA_DEVOLUCIONES = "41750101"
CUENTA_FV_MERCANCIA_INVENTARIO_0 = "14350501"
CUENTA_FV_MERCANCIA_INVENTARIO_EXENTO = "14350502"
CUENTA_FV_MERCANCIA_INVENTARIO_EXCLUIDO = "14350503"
CUENTA_FV_MERCANCIA_INVENTARIO_5 = "14350504"
CUENTA_FV_MERCANCIA_INVENTARIO_19 = "14350505"
CUENTA_FV_MERCANCIA_COSTO_0 = "61359501"
CUENTA_FV_MERCANCIA_COSTO_EXENTO = "61359502"
CUENTA_FV_MERCANCIA_COSTO_EXCLUIDO = "61359503"
CUENTA_FV_MERCANCIA_COSTO_5 = "61359504"
CUENTA_FV_MERCANCIA_COSTO_19 = "61359505"

# Servicio — FV (sin inventario/costo; sin FC/DS)
CUENTA_FV_SERVICIO_0 = "41350106"
CUENTA_FV_SERVICIO_EXENTO = "41350107"
CUENTA_FV_SERVICIO_EXCLUIDO = "41350108"
CUENTA_FV_SERVICIO_5 = "41350109"
CUENTA_FV_SERVICIO_19 = "41350110"
CUENTA_FV_SERVICIO_INGRESOS = CUENTA_FV_SERVICIO_0
CUENTA_FV_SERVICIO_IVA_5 = "24080505"
CUENTA_FV_SERVICIO_IVA_19 = "24080506"
CUENTA_FV_SERVICIO_DEVOLUCIONES = "41750101"

# Materia prima — FC (compras 1405050x, IVA compras 2408050x; sin INC)
CUENTA_FC_MATERIA_PRIMA_0 = "14050501"
CUENTA_FC_MATERIA_PRIMA_EXCLUIDO = "14050502"
CUENTA_FC_MATERIA_PRIMA_EXENTO = "14050503"
CUENTA_FC_MATERIA_PRIMA_5 = "14050504"
CUENTA_FC_MATERIA_PRIMA_19 = "14050505"
CUENTA_FC_MATERIA_PRIMA_BASE = CUENTA_FC_MATERIA_PRIMA_0
CUENTA_FC_MATERIA_PRIMA_IVA_5 = "24080503"
CUENTA_FC_MATERIA_PRIMA_IVA_19 = "24080504"
# IBUA/ICUI/cigarrillo/licor → mayor valor inventario MP
CUENTA_FC_MATERIA_PRIMA_IMPUESTOS = "140505"
CUENTA_FC_MATERIA_PRIMA_DEVOLUCIONES = "41750101"

# Activo fijo — FC (diagrama: 4245xx utilidad venta PPE, IVA generado 240805)
CUENTA_FC_ACTIVO_FIJO_BASE = "424520"
CUENTA_FC_ACTIVO_FIJO_IVA_5 = "24080502"
CUENTA_FC_ACTIVO_FIJO_IVA_19 = "24080503"

# Activo fijo — FV (diagrama: 15xxxx PPE, IVA descontable 240810)
CUENTA_FV_ACTIVO_FIJO_BASE = "152405"
CUENTA_FV_ACTIVO_FIJO_IVA_5 = "24081001"
CUENTA_FV_ACTIVO_FIJO_IVA_19 = "24081002"


@dataclass(frozen=True)
class TarifaIvaPlantilla:
    """Identifica una tarifa DIAN y las cuentas PUC asociadas."""

    clave: str
    porcentaje: Decimal | None = None
    exento: bool = False
    excluido: bool = False
    cuenta_proceso: str = ""
    cuenta_iva: str | None = None
    cuenta_inventario: str = ""
    cuenta_costo: str = ""


@dataclass(frozen=True)
class PlantillaFacturaCompra:
    """Parametrización FC/FV para un tipo de inventario."""

    etiqueta: str
    tipo_inventario_datos: dict[str, Any]
    clase_documento: int
    cuenta_proceso_padre: str
    cuentas_opcionales: dict[str, str]
    tarifas_iva: tuple[TarifaIvaPlantilla, ...]
    # Misma cuenta PUC para todas las tarifas INC activas del tipo/clase.
    cuenta_inc: str | None = None


MERCANCIA_TIPO_INVENTARIO = {
    "descripcion": "Mercancía",
    "tipo_inventario": TipoInventarioClasificacionChoices.MERCANCIA,
    "controla_inventario": True,
    "es_producto_final": True,
    "es_servicio": False,
    "es_activo_fijo": False,
    "es_insumo": False,
    "concepto_compra": ConceptoCompraChoices.COMPRAS,
}

SERVICIO_TIPO_INVENTARIO = {
    "descripcion": "Servicio",
    "tipo_inventario": TipoInventarioClasificacionChoices.SERVICIO,
    "controla_inventario": False,
    "es_producto_final": False,
    "es_servicio": True,
    "es_activo_fijo": False,
    "es_insumo": False,
    "concepto_compra": ConceptoCompraChoices.SERVICIOS,
}

MATERIA_PRIMA_TIPO_INVENTARIO = {
    "descripcion": "Materia prima",
    "tipo_inventario": TipoInventarioClasificacionChoices.MATERIA_PRIMA,
    "controla_inventario": True,
    "es_producto_final": False,
    "es_servicio": False,
    "es_activo_fijo": False,
    "es_insumo": True,
    "concepto_compra": ConceptoCompraChoices.COMPRAS,
}

HONORARIOS_TIPO_INVENTARIO = {
    "descripcion": "Honorarios",
    "tipo_inventario": TipoInventarioClasificacionChoices.SERVICIO,
    "controla_inventario": False,
    "es_producto_final": False,
    "es_servicio": True,
    "es_activo_fijo": False,
    "es_insumo": False,
    "concepto_compra": ConceptoCompraChoices.HONORARIOS,
}

ARRENDAMIENTOS_TIPO_INVENTARIO = {
    "descripcion": "Arrendamientos",
    "tipo_inventario": TipoInventarioClasificacionChoices.SERVICIO,
    "controla_inventario": False,
    "es_producto_final": False,
    "es_servicio": True,
    "es_activo_fijo": False,
    "es_insumo": False,
    "concepto_compra": ConceptoCompraChoices.ARRENDAMIENTOS,
}

ACTIVO_FIJO_TIPO_INVENTARIO = {
    "descripcion": "Activo fijo",
    "tipo_inventario": TipoInventarioClasificacionChoices.ACTIVO_FIJO,
    "controla_inventario": False,
    "es_producto_final": False,
    "es_servicio": False,
    "es_activo_fijo": True,
    "es_insumo": False,
    "concepto_compra": ConceptoCompraChoices.COMPRAS,
}

MERCANCIA_FACTURA_COMPRA = PlantillaFacturaCompra(
    etiqueta="Mercancía / FC",
    tipo_inventario_datos=MERCANCIA_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    cuenta_proceso_padre=CUENTA_FC_MERCANCIA_COMPRA_0,
    # Sin INC (diagrama: quitar INCs). IBUA/ICUI/cigarrillo/licor → inventario.
    # Documento Soporte hereda esta parametrización FC.
    cuentas_opcionales={
        "cuenta_contable_ibua": CUENTA_FC_MERCANCIA_IBUA,
        "cuenta_contable_icui": CUENTA_FC_MERCANCIA_ICUI,
        "cuenta_contable_cigarrillo": CUENTA_FC_MERCANCIA_CIGARRILLO,
        "cuenta_contable_licor": CUENTA_FC_MERCANCIA_LICOR,
    },
    tarifas_iva=(
        TarifaIvaPlantilla(
            clave="iva_0",
            porcentaje=Decimal("0"),
            cuenta_proceso=CUENTA_FC_MERCANCIA_COMPRA_0,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_MERCANCIA_COMPRA_0,
            cuenta_costo=CUENTA_FC_MERCANCIA_COMPRA_0,
        ),
        TarifaIvaPlantilla(
            clave="iva_exento",
            exento=True,
            cuenta_proceso=CUENTA_FC_MERCANCIA_COMPRA_EXENTO,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_MERCANCIA_COMPRA_EXENTO,
            cuenta_costo=CUENTA_FC_MERCANCIA_COMPRA_EXENTO,
        ),
        TarifaIvaPlantilla(
            clave="iva_excluido",
            excluido=True,
            cuenta_proceso=CUENTA_FC_MERCANCIA_COMPRA_EXCLUIDO,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_MERCANCIA_COMPRA_EXCLUIDO,
            cuenta_costo=CUENTA_FC_MERCANCIA_COMPRA_EXCLUIDO,
        ),
        TarifaIvaPlantilla(
            clave="iva_5",
            porcentaje=Decimal("5"),
            cuenta_proceso=CUENTA_FC_MERCANCIA_COMPRA_5,
            cuenta_iva=CUENTA_FC_MERCANCIA_IVA_5,
            cuenta_inventario=CUENTA_FC_MERCANCIA_COMPRA_5,
            cuenta_costo=CUENTA_FC_MERCANCIA_COMPRA_5,
        ),
        TarifaIvaPlantilla(
            clave="iva_19",
            porcentaje=Decimal("19"),
            cuenta_proceso=CUENTA_FC_MERCANCIA_COMPRA_19,
            cuenta_iva=CUENTA_FC_MERCANCIA_IVA_19,
            cuenta_inventario=CUENTA_FC_MERCANCIA_COMPRA_19,
            cuenta_costo=CUENTA_FC_MERCANCIA_COMPRA_19,
        ),
    ),
)

SERVICIO_FACTURA_COMPRA = PlantillaFacturaCompra(
    etiqueta="Servicio / FC",
    tipo_inventario_datos=SERVICIO_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    cuenta_proceso_padre=CUENTA_FC_SERVICIO_BASE,
    cuentas_opcionales={
        "cuenta_contable_ibua": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
        "cuenta_contable_icui": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
        "cuenta_contable_licor": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
        "cuenta_contable_cigarrillo": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
    },
    tarifas_iva=(
        TarifaIvaPlantilla(
            clave="iva_0",
            porcentaje=Decimal("0"),
            cuenta_proceso=CUENTA_FC_SERVICIO_BASE,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_SERVICIO_BASE,
            cuenta_costo=CUENTA_FC_SERVICIO_BASE,
        ),
        TarifaIvaPlantilla(
            clave="iva_exento",
            exento=True,
            cuenta_proceso=CUENTA_FC_SERVICIO_BASE,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_SERVICIO_BASE,
            cuenta_costo=CUENTA_FC_SERVICIO_BASE,
        ),
        TarifaIvaPlantilla(
            clave="iva_5",
            porcentaje=Decimal("5"),
            cuenta_proceso=CUENTA_FC_SERVICIO_BASE,
            cuenta_iva=CUENTA_FC_SERVICIO_IVA_5,
            cuenta_inventario=CUENTA_FC_SERVICIO_BASE,
            cuenta_costo=CUENTA_FC_SERVICIO_BASE,
        ),
        TarifaIvaPlantilla(
            clave="iva_19",
            porcentaje=Decimal("19"),
            cuenta_proceso=CUENTA_FC_SERVICIO_BASE,
            cuenta_iva=CUENTA_FC_SERVICIO_IVA_19,
            cuenta_inventario=CUENTA_FC_SERVICIO_BASE,
            cuenta_costo=CUENTA_FC_SERVICIO_BASE,
        ),
    ),
)

MATERIA_PRIMA_FACTURA_COMPRA = PlantillaFacturaCompra(
    etiqueta="Materia prima / FC",
    tipo_inventario_datos=MATERIA_PRIMA_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    cuenta_proceso_padre=CUENTA_FC_MATERIA_PRIMA_BASE,
    # Sin INC. Impuestos especiales → mayor valor inventario (140505).
    cuentas_opcionales={
        "cuenta_contable_devoluciones_descuentos": CUENTA_FC_MATERIA_PRIMA_DEVOLUCIONES,
        "cuenta_contable_ibua": CUENTA_FC_MATERIA_PRIMA_IMPUESTOS,
        "cuenta_contable_icui": CUENTA_FC_MATERIA_PRIMA_IMPUESTOS,
        "cuenta_contable_cigarrillo": CUENTA_FC_MATERIA_PRIMA_IMPUESTOS,
        "cuenta_contable_licor": CUENTA_FC_MATERIA_PRIMA_IMPUESTOS,
    },
    tarifas_iva=(
        TarifaIvaPlantilla(
            clave="iva_0",
            porcentaje=Decimal("0"),
            cuenta_proceso=CUENTA_FC_MATERIA_PRIMA_0,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_MATERIA_PRIMA_0,
            cuenta_costo=CUENTA_FC_MATERIA_PRIMA_0,
        ),
        TarifaIvaPlantilla(
            clave="iva_excluido",
            excluido=True,
            cuenta_proceso=CUENTA_FC_MATERIA_PRIMA_EXCLUIDO,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_MATERIA_PRIMA_EXCLUIDO,
            cuenta_costo=CUENTA_FC_MATERIA_PRIMA_EXCLUIDO,
        ),
        TarifaIvaPlantilla(
            clave="iva_exento",
            exento=True,
            cuenta_proceso=CUENTA_FC_MATERIA_PRIMA_EXENTO,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_MATERIA_PRIMA_EXENTO,
            cuenta_costo=CUENTA_FC_MATERIA_PRIMA_EXENTO,
        ),
        TarifaIvaPlantilla(
            clave="iva_5",
            porcentaje=Decimal("5"),
            cuenta_proceso=CUENTA_FC_MATERIA_PRIMA_5,
            cuenta_iva=CUENTA_FC_MATERIA_PRIMA_IVA_5,
            cuenta_inventario=CUENTA_FC_MATERIA_PRIMA_5,
            cuenta_costo=CUENTA_FC_MATERIA_PRIMA_5,
        ),
        TarifaIvaPlantilla(
            clave="iva_19",
            porcentaje=Decimal("19"),
            cuenta_proceso=CUENTA_FC_MATERIA_PRIMA_19,
            cuenta_iva=CUENTA_FC_MATERIA_PRIMA_IVA_19,
            cuenta_inventario=CUENTA_FC_MATERIA_PRIMA_19,
            cuenta_costo=CUENTA_FC_MATERIA_PRIMA_19,
        ),
    ),
)

HONORARIOS_FACTURA_COMPRA = PlantillaFacturaCompra(
    etiqueta="Honorarios / FC",
    tipo_inventario_datos=HONORARIOS_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    cuenta_proceso_padre=CUENTA_FC_SERVICIO_BASE,
    cuentas_opcionales={
        "cuenta_contable_ibua": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
        "cuenta_contable_icui": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
        "cuenta_contable_licor": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
        "cuenta_contable_cigarrillo": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
    },
    tarifas_iva=SERVICIO_FACTURA_COMPRA.tarifas_iva,
)

ARRENDAMIENTOS_FACTURA_COMPRA = PlantillaFacturaCompra(
    etiqueta="Arrendamientos / FC",
    tipo_inventario_datos=ARRENDAMIENTOS_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    cuenta_proceso_padre=CUENTA_FC_SERVICIO_BASE,
    cuentas_opcionales={
        "cuenta_contable_ibua": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
        "cuenta_contable_icui": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
        "cuenta_contable_licor": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
        "cuenta_contable_cigarrillo": CUENTA_FC_SERVICIO_OPCIONALES_INVENTARIO,
    },
    tarifas_iva=SERVICIO_FACTURA_COMPRA.tarifas_iva,
)

ACTIVO_FIJO_FACTURA_COMPRA = PlantillaFacturaCompra(
    etiqueta="Activo fijo / FC",
    tipo_inventario_datos=ACTIVO_FIJO_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    cuenta_proceso_padre=CUENTA_FC_ACTIVO_FIJO_BASE,
    cuentas_opcionales={
        "cuenta_contable_ibua": CUENTA_FC_ACTIVO_FIJO_BASE,
        "cuenta_contable_icui": CUENTA_FC_ACTIVO_FIJO_BASE,
        "cuenta_contable_licor": CUENTA_FC_ACTIVO_FIJO_BASE,
        "cuenta_contable_cigarrillo": CUENTA_FC_ACTIVO_FIJO_BASE,
    },
    tarifas_iva=(
        TarifaIvaPlantilla(
            clave="iva_0",
            porcentaje=Decimal("0"),
            cuenta_proceso=CUENTA_FC_ACTIVO_FIJO_BASE,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_ACTIVO_FIJO_BASE,
            cuenta_costo=CUENTA_FC_ACTIVO_FIJO_BASE,
        ),
        TarifaIvaPlantilla(
            clave="iva_exento",
            exento=True,
            cuenta_proceso=CUENTA_FC_ACTIVO_FIJO_BASE,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FC_ACTIVO_FIJO_BASE,
            cuenta_costo=CUENTA_FC_ACTIVO_FIJO_BASE,
        ),
        TarifaIvaPlantilla(
            clave="iva_5",
            porcentaje=Decimal("5"),
            cuenta_proceso=CUENTA_FC_ACTIVO_FIJO_BASE,
            cuenta_iva=CUENTA_FC_ACTIVO_FIJO_IVA_5,
            cuenta_inventario=CUENTA_FC_ACTIVO_FIJO_BASE,
            cuenta_costo=CUENTA_FC_ACTIVO_FIJO_BASE,
        ),
        TarifaIvaPlantilla(
            clave="iva_19",
            porcentaje=Decimal("19"),
            cuenta_proceso=CUENTA_FC_ACTIVO_FIJO_BASE,
            cuenta_iva=CUENTA_FC_ACTIVO_FIJO_IVA_19,
            cuenta_inventario=CUENTA_FC_ACTIVO_FIJO_BASE,
            cuenta_costo=CUENTA_FC_ACTIVO_FIJO_BASE,
        ),
    ),
)

# Servicio no se pobla en FC/DS (solo FV). Honorarios/Arrendamientos/Activo fijo
# quedan definidos por si se parametrizan a mano, pero NO entran en el seed por defecto.
PLANTILLAS_FACTURA_COMPRA: tuple[PlantillaFacturaCompra, ...] = (
    MERCANCIA_FACTURA_COMPRA,
    MATERIA_PRIMA_FACTURA_COMPRA,
)

MERCANCIA_FACTURA_VENTA = PlantillaFacturaCompra(
    etiqueta="Mercancía / FV",
    tipo_inventario_datos=MERCANCIA_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    cuenta_proceso_padre=CUENTA_FV_MERCANCIA_VENTAS_BASE,
    cuentas_opcionales={
        "cuenta_contable_devoluciones_descuentos": CUENTA_FV_MERCANCIA_DEVOLUCIONES,
        "cuenta_contable_ibua": CUENTA_FV_MERCANCIA_IBUA,
        "cuenta_contable_icui": CUENTA_FV_MERCANCIA_ICUI,
        "cuenta_contable_licor": CUENTA_FV_MERCANCIA_LICOR,
        "cuenta_contable_cigarrillo": CUENTA_FV_MERCANCIA_CIGARRILLO,
    },
    # Sin cuenta IVA en 0 / exento / excluido (no hay IVA generado).
    # INC: una sola cuenta para todas las tarifas INC del tipo.
    cuenta_inc=CUENTA_FV_MERCANCIA_INC,
    tarifas_iva=(
        TarifaIvaPlantilla(
            clave="iva_0",
            porcentaje=Decimal("0"),
            cuenta_proceso=CUENTA_FV_MERCANCIA_VENTAS_0,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FV_MERCANCIA_INVENTARIO_0,
            cuenta_costo=CUENTA_FV_MERCANCIA_COSTO_0,
        ),
        TarifaIvaPlantilla(
            clave="iva_exento",
            exento=True,
            cuenta_proceso=CUENTA_FV_MERCANCIA_VENTAS_EXENTO,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FV_MERCANCIA_INVENTARIO_EXENTO,
            cuenta_costo=CUENTA_FV_MERCANCIA_COSTO_EXENTO,
        ),
        TarifaIvaPlantilla(
            clave="iva_excluido",
            excluido=True,
            cuenta_proceso=CUENTA_FV_MERCANCIA_VENTAS_EXCLUIDO,
            cuenta_iva=None,
            cuenta_inventario=CUENTA_FV_MERCANCIA_INVENTARIO_EXCLUIDO,
            cuenta_costo=CUENTA_FV_MERCANCIA_COSTO_EXCLUIDO,
        ),
        TarifaIvaPlantilla(
            clave="iva_5",
            porcentaje=Decimal("5"),
            cuenta_proceso=CUENTA_FV_MERCANCIA_VENTAS_5,
            cuenta_iva=CUENTA_FV_MERCANCIA_IVA_5,
            cuenta_inventario=CUENTA_FV_MERCANCIA_INVENTARIO_5,
            cuenta_costo=CUENTA_FV_MERCANCIA_COSTO_5,
        ),
        TarifaIvaPlantilla(
            clave="iva_19",
            porcentaje=Decimal("19"),
            cuenta_proceso=CUENTA_FV_MERCANCIA_VENTAS_19,
            cuenta_iva=CUENTA_FV_MERCANCIA_IVA_19,
            cuenta_inventario=CUENTA_FV_MERCANCIA_INVENTARIO_19,
            cuenta_costo=CUENTA_FV_MERCANCIA_COSTO_19,
        ),
    ),
)

SERVICIO_FACTURA_VENTA = PlantillaFacturaCompra(
    etiqueta="Servicio / FV",
    tipo_inventario_datos=SERVICIO_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    cuenta_proceso_padre=CUENTA_FV_SERVICIO_INGRESOS,
    # Sin inventario/costo. Sin IVA en 0 / exento / excluido.
    cuentas_opcionales={
        "cuenta_contable_devoluciones_descuentos": CUENTA_FV_SERVICIO_DEVOLUCIONES,
    },
    tarifas_iva=(
        TarifaIvaPlantilla(
            clave="iva_0",
            porcentaje=Decimal("0"),
            cuenta_proceso=CUENTA_FV_SERVICIO_0,
            cuenta_iva=None,
        ),
        TarifaIvaPlantilla(
            clave="iva_exento",
            exento=True,
            cuenta_proceso=CUENTA_FV_SERVICIO_EXENTO,
            cuenta_iva=None,
        ),
        TarifaIvaPlantilla(
            clave="iva_excluido",
            excluido=True,
            cuenta_proceso=CUENTA_FV_SERVICIO_EXCLUIDO,
            cuenta_iva=None,
        ),
        TarifaIvaPlantilla(
            clave="iva_5",
            porcentaje=Decimal("5"),
            cuenta_proceso=CUENTA_FV_SERVICIO_5,
            cuenta_iva=CUENTA_FV_SERVICIO_IVA_5,
        ),
        TarifaIvaPlantilla(
            clave="iva_19",
            porcentaje=Decimal("19"),
            cuenta_proceso=CUENTA_FV_SERVICIO_19,
            cuenta_iva=CUENTA_FV_SERVICIO_IVA_19,
        ),
    ),
)

HONORARIOS_FACTURA_VENTA = PlantillaFacturaCompra(
    etiqueta="Honorarios / FV",
    tipo_inventario_datos=HONORARIOS_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    cuenta_proceso_padre=CUENTA_FV_SERVICIO_INGRESOS,
    cuentas_opcionales={
        "cuenta_contable_ibua": CUENTA_FV_SERVICIO_INGRESOS,
        "cuenta_contable_icui": CUENTA_FV_SERVICIO_INGRESOS,
        "cuenta_contable_licor": CUENTA_FV_SERVICIO_INGRESOS,
        "cuenta_contable_cigarrillo": CUENTA_FV_SERVICIO_INGRESOS,
    },
    tarifas_iva=SERVICIO_FACTURA_VENTA.tarifas_iva,
)

ARRENDAMIENTOS_FACTURA_VENTA = PlantillaFacturaCompra(
    etiqueta="Arrendamientos / FV",
    tipo_inventario_datos=ARRENDAMIENTOS_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    cuenta_proceso_padre=CUENTA_FV_SERVICIO_INGRESOS,
    cuentas_opcionales={
        "cuenta_contable_ibua": CUENTA_FV_SERVICIO_INGRESOS,
        "cuenta_contable_icui": CUENTA_FV_SERVICIO_INGRESOS,
        "cuenta_contable_licor": CUENTA_FV_SERVICIO_INGRESOS,
        "cuenta_contable_cigarrillo": CUENTA_FV_SERVICIO_INGRESOS,
    },
    tarifas_iva=SERVICIO_FACTURA_VENTA.tarifas_iva,
)

ACTIVO_FIJO_FACTURA_VENTA = PlantillaFacturaCompra(
    etiqueta="Activo fijo / FV",
    tipo_inventario_datos=ACTIVO_FIJO_TIPO_INVENTARIO,
    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    cuenta_proceso_padre=CUENTA_FV_ACTIVO_FIJO_BASE,
    cuentas_opcionales={
        "cuenta_contable_ibua": CUENTA_FV_ACTIVO_FIJO_BASE,
        "cuenta_contable_icui": CUENTA_FV_ACTIVO_FIJO_BASE,
        "cuenta_contable_licor": CUENTA_FV_ACTIVO_FIJO_BASE,
        "cuenta_contable_cigarrillo": CUENTA_FV_ACTIVO_FIJO_BASE,
    },
    tarifas_iva=(
        TarifaIvaPlantilla(
            clave="iva_0",
            porcentaje=Decimal("0"),
            cuenta_proceso=CUENTA_FV_ACTIVO_FIJO_BASE,
            cuenta_iva=CUENTA_FV_ACTIVO_FIJO_BASE,
        ),
        TarifaIvaPlantilla(
            clave="iva_exento",
            exento=True,
            cuenta_proceso=CUENTA_FV_ACTIVO_FIJO_BASE,
            cuenta_iva=CUENTA_FV_ACTIVO_FIJO_BASE,
        ),
        TarifaIvaPlantilla(
            clave="iva_5",
            porcentaje=Decimal("5"),
            cuenta_proceso=CUENTA_FV_ACTIVO_FIJO_BASE,
            cuenta_iva=CUENTA_FV_ACTIVO_FIJO_IVA_5,
        ),
        TarifaIvaPlantilla(
            clave="iva_19",
            porcentaje=Decimal("19"),
            cuenta_proceso=CUENTA_FV_ACTIVO_FIJO_BASE,
            cuenta_iva=CUENTA_FV_ACTIVO_FIJO_IVA_19,
        ),
    ),
)

# Tipos de inventario por defecto: Mercancía, Servicio y Materia prima.
PLANTILLAS_FACTURA_VENTA: tuple[PlantillaFacturaCompra, ...] = (
    MERCANCIA_FACTURA_VENTA,
    SERVICIO_FACTURA_VENTA,
)

PLANTILLAS_TIPO_INVENTARIO_CUENTA_CONTABLE: tuple[PlantillaFacturaCompra, ...] = (
    *PLANTILLAS_FACTURA_COMPRA,
    *PLANTILLAS_FACTURA_VENTA,
)
