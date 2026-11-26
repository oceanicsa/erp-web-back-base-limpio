from datetime import date
from decimal import Decimal
from uuid import uuid4

import factory
from factory.django import DjangoModelFactory

from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion
from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.models.cuenta_base_retencion import (
    CuentaBaseRetencion,
    TipoCuentaBaseRetencionChoices,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.models.gasto_cuenta_contable import (
    GastoCuentaContable,
    GastoImpuestoConsumoCuentaContable,
)
from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.models.tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContable,
)
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
    TipoInventarioTarifaIvaCuentaContable,
)
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.models.uvt import Uvt
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.tests.factories import BodegaFactory, GrupoFactory


class PlanDeCuentasFactory(DjangoModelFactory):
    class Meta:
        model = PlanDeCuentas

    # uuid: con --reuse-db Sequence(n) colisiona al reiniciar el contador.
    cuenta_contable = factory.LazyFunction(lambda: f"11{uuid4().hex[:10]}")
    descripcion = factory.Sequence(lambda n: f"Cuenta contable {n}")
    tipo_cuenta = TipoCuentaChoices.MAYOR
    naturaleza = NaturalezaChoices.DEBITO
    requiere_nit = False
    requiere_centro_costo = False
    cuenta_padre = None
    activo = True


class ReglaDepreciacionActivoFijoFactory(DjangoModelFactory):
    """Tipo de activo = regla depreciación (catálogo sync)."""

    class Meta:
        model = ReglaDepreciacionActivoFijo

    codigo = factory.Sequence(lambda n: f"T{n:04d}")
    descripcion = factory.Sequence(lambda n: f"Tipo activo {n}")
    activo = True
    vida_util_meses = 120
    coeficiente_anual = Decimal("10.000000")
    permite_lineal = True
    permite_saldos_decrecientes = True


class SaldoContableFactory(DjangoModelFactory):
    class Meta:
        model = SaldoContable

    anio = 2024
    mes = 1
    cuenta_contable = factory.SubFactory(PlanDeCuentasFactory)
    tercero = None
    centro_costo = None
    saldo_anterior = Decimal("100")
    total_debitos = Decimal("30")
    total_creditos = Decimal("10")


class TipoComprobanteFactory(DjangoModelFactory):
    class Meta:
        model = TipoComprobante

    codigo = factory.Sequence(lambda n: f"{n + 1:03d}")
    descripcion = factory.Sequence(lambda n: f"Tipo comprobante {n}")
    clase_documento = ClaseDocumentoComprobanteChoices.NOTA_CONTABLE
    activo = True


class DocumentoCtFactory(DjangoModelFactory):
    class Meta:
        model = DocumentoCt

    tipo_comprobante = factory.SubFactory(TipoComprobanteFactory)
    prefijo = "B01"
    numero_documento = factory.Sequence(lambda n: n + 1)
    anio = 2024
    mes = 6
    dia = 15
    fecha_texto = "2024-06-15"
    anulado = False
    estado_edicion = 0
    usuario = factory.SubFactory("ewoa.users.tests.factories.UserFactory")


class DocumentoCtItemFactory(DjangoModelFactory):
    class Meta:
        model = DocumentoCtItem

    documento = factory.SubFactory(DocumentoCtFactory)
    numero_item = factory.Sequence(lambda n: n + 1)
    cuenta_contable = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable=factory.Sequence(lambda n: f"110505{n:02d}"),
        activo=True,
    )
    valor_movimiento = Decimal("100")
    debito_credito = "D"


class TipoComprobanteConsecutivoFactory(DjangoModelFactory):
    class Meta:
        model = TipoComprobanteConsecutivo

    tipo_comprobante = factory.SubFactory(TipoComprobanteFactory)
    bodega = factory.SubFactory(BodegaFactory)
    consecutivo = 0


class FormaPagoCuentaContableFactory(DjangoModelFactory):
    class Meta:
        model = FormaPagoCuentaContable

    forma_pago = factory.SubFactory("ewoa.inventory.tests.factories.FormaDePagoFactory")
    clase_documento = 1
    cuenta_contable = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    activo = True


class TipoActivoFijoCuentaContableFactory(DjangoModelFactory):
    class Meta:
        model = TipoActivoFijoCuentaContable

    tipo_activo_fijo = factory.SubFactory(ReglaDepreciacionActivoFijoFactory)
    cuenta_contable_activo = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_contable_iva = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    activo = True


class GastoCuentaContableFactory(DjangoModelFactory):
    class Meta:
        model = GastoCuentaContable

    @factory.lazy_attribute
    def gasto(self):
        from uuid import uuid4

        from ewoa.inventory.models.gasto import Gasto

        token = uuid4().hex[:8]
        return Gasto.objects.create(
            codigo=f"GT{token}",
            nombre=f"Gasto test {token}",
            activo=True,
        )

    cuenta_contable_gasto = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_contable_iva = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    activo = True


class GastoImpuestoConsumoCuentaContableFactory(DjangoModelFactory):
    class Meta:
        model = GastoImpuestoConsumoCuentaContable

    cuenta_contable = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    activo = True


class TipoInventarioCuentaContableFactory(DjangoModelFactory):
    class Meta:
        model = TipoInventarioCuentaContable

    tipo_inventario = factory.SubFactory(TipoDeInventarioFactory, activo=True)
    clase_documento = 1
    cuenta_contable_proceso = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_contable_devoluciones_descuentos = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_contable_descuentos = None
    activo = True


class TipoInventarioTarifaIvaCuentaContableFactory(DjangoModelFactory):
    class Meta:
        model = TipoInventarioTarifaIvaCuentaContable

    tipo_inventario_cuenta = factory.SubFactory(TipoInventarioCuentaContableFactory)
    tarifa_iva = factory.SubFactory(
        "ewoa.inventory.tests.factories.DianTarifaIvaFactory",
        porcentaje=Decimal("0"),
        exento=True,
        excluido=False,
    )
    cuenta_contable_proceso = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_contable_iva = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_contable_inventario = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_contable_costo = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_contable_devoluciones = None


class ConceptoRetencionFactory(DjangoModelFactory):
    class Meta:
        model = ConceptoRetencion

    concepto = factory.Sequence(lambda n: f"Concepto retención {n}")
    anio = 2026
    valor_base_uvt = Decimal("27")
    pct_declarante = Decimal("2.5000")
    pct_no_declarante = Decimal("3.5000")


class TipoInventarioRetencionCuentaContableFactory(DjangoModelFactory):
    class Meta:
        model = TipoInventarioRetencionCuentaContable

    grupo = factory.SubFactory(GrupoFactory)
    concepto_retencion = factory.SubFactory(ConceptoRetencionFactory)
    clase_documento = 4
    cuenta_retefuente_declarante = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_retefuente_no_declarante = factory.SelfAttribute(
        "cuenta_retefuente_declarante"
    )
    cuenta_reteica_declarante = factory.SelfAttribute("cuenta_retefuente_declarante")
    cuenta_reteica_no_declarante = factory.SelfAttribute("cuenta_retefuente_declarante")


class GastoRetencionCuentaContableFactory(DjangoModelFactory):
    class Meta:
        model = GastoRetencionCuentaContable

    gasto = factory.SubFactory(
        "ewoa.inventory.tests.factories.GastoFactory",
        activo=True,
    )
    concepto_retencion = factory.SubFactory(ConceptoRetencionFactory)
    cuenta_retefuente_declarante = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_retefuente_no_declarante = factory.SelfAttribute(
        "cuenta_retefuente_declarante"
    )
    cuenta_reteica_declarante = factory.SelfAttribute("cuenta_retefuente_declarante")
    cuenta_reteica_no_declarante = factory.SelfAttribute("cuenta_retefuente_declarante")
    activo = True


class UvtFactory(DjangoModelFactory):
    class Meta:
        model = Uvt

    anio = factory.Sequence(lambda n: 2020 + n)
    valor = factory.Sequence(lambda n: Decimal("50000") + n)


def asegurar_uvt(anio: int, valor: Decimal | None = None) -> Uvt:
    """Evita IntegrityError si migraciones ya sembraron el año (p.

    ej. 2026).
    """
    valor_defecto = valor if valor is not None else Decimal("52374")
    obj, created = Uvt.objects.get_or_create(
        anio=anio,
        defaults={"valor": valor_defecto},
    )
    if not created and valor is not None and obj.valor != valor:
        Uvt.objects.filter(pk=obj.pk).update(valor=valor)
        obj.refresh_from_db()
    return obj


class CuentaBaseRetencionFactory(DjangoModelFactory):
    class Meta:
        model = CuentaBaseRetencion

    cuenta_contable = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    tipo = TipoCuentaBaseRetencionChoices.RETENCION_FUENTE
    fecha = date(2026, 1, 15)
    monto_minimo = Decimal("1000000")
    porcentaje = Decimal("2.5")


class ActivoFijoDepreciacionFactory(DjangoModelFactory):
    class Meta:
        model = ActivoFijoDepreciacion

    regla_depreciacion = factory.SubFactory(ReglaDepreciacionActivoFijoFactory)
    descripcion = factory.Sequence(lambda n: f"Activo {n}")
    fecha_adquisicion = date(2024, 1, 1)
    valor_inicial = Decimal("1200000")
    valor_residual = Decimal("0")
    vida_util_meses = 120
    metodo_depreciacion = 1
    cuenta_gasto = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_acumulada = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    valor_libros = Decimal("1200000")
    meses_depreciados = 0
    estado = 1
    creado_por = factory.SubFactory("ewoa.users.tests.factories.UserFactory")
