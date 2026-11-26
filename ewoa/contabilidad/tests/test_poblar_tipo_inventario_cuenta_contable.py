from decimal import Decimal

import pytest
from django.core.management import call_command

from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
    TipoInventarioTarifaIncCuentaContable,
    TipoInventarioTarifaIvaCuentaContable,
)
from ewoa.contabilidad.services.poblar_tipo_inventario_cuenta_contable_loader import (
    parametrizacion_activo_fijo_fc_existe,
    parametrizacion_activo_fijo_fv_existe,
    parametrizacion_honorarios_fc_existe,
    parametrizacion_materia_prima_fc_existe,
    parametrizacion_mercancia_fc_existe,
    parametrizacion_mercancia_fv_existe,
    parametrizacion_servicio_fv_existe,
    poblar_activo_fijo_factura_compra,
    poblar_honorarios_factura_compra,
    poblar_materia_prima_factura_compra,
    poblar_mercancia_factura_compra,
    poblar_mercancia_factura_venta,
    poblar_servicio_factura_venta,
)
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tasa_impuestos import DianTarifaInc, DianTarifaIva
from ewoa.inventory.models.tipo_inventario import (
    TipoDeInventario,
    TipoInventarioClasificacionChoices,
)


@pytest.fixture
def puc_y_tarifas_iva(db):
    call_command("poblar_plan_de_cuentas")
    tarifas = [
        DianTarifaIva.objects.create(
            descripcion="IVA 0%", porcentaje=Decimal("0"), activo=True
        ),
        DianTarifaIva.objects.create(
            descripcion="IVA 5%", porcentaje=Decimal("5"), activo=True
        ),
        DianTarifaIva.objects.create(
            descripcion="IVA 19%", porcentaje=Decimal("19"), activo=True
        ),
        DianTarifaIva.objects.create(
            descripcion="Exento", porcentaje=Decimal("0"), exento=True, activo=True
        ),
        DianTarifaIva.objects.create(
            descripcion="Excluido",
            porcentaje=Decimal("0"),
            excluido=True,
            activo=True,
        ),
    ]
    DianTarifaInc.objects.create(
        descripcion="INC 8%", porcentaje=Decimal("8"), activo=True
    )
    DianTarifaInc.objects.create(
        descripcion="INC 16%", porcentaje=Decimal("16"), activo=True
    )
    return tarifas


@pytest.mark.django_db
def test_poblar_mercancia_factura_compra_crea_parametrizacion(puc_y_tarifas_iva):
    resultado = poblar_mercancia_factura_compra()

    assert resultado.creado is True
    assert resultado.tarifas_iva == 5
    assert resultado.tarifas_inc == 0
    assert not resultado.advertencias

    mercancia = TipoDeInventario.objects.get(
        tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA
    )
    assert mercancia.descripcion == "Mercancía"
    assert mercancia.controla_inventario is True
    assert mercancia.es_producto_final is True

    registro = TipoInventarioCuentaContable.objects.get(
        tipo_inventario=mercancia,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    )
    assert registro.cuenta_contable_proceso.cuenta_contable == "14350501"
    assert registro.cuenta_contable_ibua.cuenta_contable == "14350506"
    assert registro.cuenta_contable_icui.cuenta_contable == "14350507"
    assert registro.cuenta_contable_cigarrillo.cuenta_contable == "14350508"
    assert registro.cuenta_contable_licor.cuenta_contable == "14350509"
    assert registro.tarifas_inc.count() == 0

    tarifas = {}
    for t in TipoInventarioTarifaIvaCuentaContable.objects.filter(
        tipo_inventario_cuenta=registro
    ).select_related("tarifa_iva"):
        if t.tarifa_iva.exento:
            tarifas["exento"] = t
        elif t.tarifa_iva.excluido:
            tarifas["excluido"] = t
        else:
            tarifas[t.tarifa_iva.porcentaje] = t

    assert len(tarifas) == 5
    assert tarifas[Decimal("0")].cuenta_contable_proceso.cuenta_contable == "14350501"
    assert tarifas["exento"].cuenta_contable_proceso.cuenta_contable == "14350502"
    assert tarifas["excluido"].cuenta_contable_proceso.cuenta_contable == "14350503"
    assert tarifas[Decimal("5")].cuenta_contable_proceso.cuenta_contable == "14350504"
    assert tarifas[Decimal("5")].cuenta_contable_iva.cuenta_contable == "24080503"
    assert tarifas[Decimal("19")].cuenta_contable_proceso.cuenta_contable == "14350505"
    assert tarifas[Decimal("19")].cuenta_contable_iva.cuenta_contable == "24080504"


@pytest.mark.django_db
def test_poblar_mercancia_factura_compra_idempotente(puc_y_tarifas_iva):
    poblar_mercancia_factura_compra()
    count_antes = TipoInventarioTarifaIvaCuentaContable.objects.count()

    resultado = poblar_mercancia_factura_compra()

    assert resultado.creado is False
    assert resultado.tarifas_iva == 0
    assert TipoInventarioTarifaIvaCuentaContable.objects.count() == count_antes
    assert parametrizacion_mercancia_fc_existe()


@pytest.mark.django_db
def test_poblar_mercancia_factura_compra_force_actualiza(puc_y_tarifas_iva):
    poblar_mercancia_factura_compra()
    registro = TipoInventarioCuentaContable.objects.first()
    registro.cuenta_contable_proceso_id = None
    registro.save(update_fields=["cuenta_contable_proceso"])

    resultado = poblar_mercancia_factura_compra(force=True)

    assert resultado.tarifas_iva == 5
    registro.refresh_from_db()
    assert registro.cuenta_contable_proceso.cuenta_contable == "14350501"


@pytest.mark.django_db
def test_comando_poblar_tipo_inventario_cuenta_contable(puc_y_tarifas_iva):
    call_command("poblar_tipo_inventario_cuenta_contable")
    assert parametrizacion_mercancia_fc_existe()
    assert parametrizacion_materia_prima_fc_existe()
    assert parametrizacion_mercancia_fv_existe()
    assert parametrizacion_servicio_fv_existe()
    # Solo 3 tipos por defecto: Mercancía, Servicio, Materia prima.
    descripciones = set(TipoDeInventario.objects.values_list("descripcion", flat=True))
    assert descripciones == {"Mercancía", "Servicio", "Materia prima"}
    assert not parametrizacion_honorarios_fc_existe()
    assert not parametrizacion_activo_fijo_fc_existe()
    assert not parametrizacion_activo_fijo_fv_existe()
    # Servicio no se pobla en FC/DS (solo FV).
    assert not TipoInventarioCuentaContable.objects.filter(
        tipo_inventario__descripcion="Servicio",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    ).exists()


@pytest.mark.django_db
def test_poblar_activo_fijo_factura_compra_crea_parametrizacion(puc_y_tarifas_iva):
    resultado = poblar_activo_fijo_factura_compra()

    assert resultado.creado is True
    assert resultado.tarifas_iva == 4
    assert not resultado.advertencias

    activo = TipoDeInventario.objects.get(
        tipo_inventario=TipoInventarioClasificacionChoices.ACTIVO_FIJO
    )
    assert activo.descripcion == "Activo fijo"
    assert activo.es_activo_fijo is True

    registro = TipoInventarioCuentaContable.objects.get(
        tipo_inventario=activo,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    )
    assert registro.cuenta_contable_proceso.cuenta_contable == "424520"


@pytest.mark.django_db
def test_poblar_honorarios_factura_compra_crea_tipo_separado(puc_y_tarifas_iva):
    resultado = poblar_honorarios_factura_compra()

    assert resultado.creado is True
    honorarios = TipoDeInventario.objects.get(descripcion="Honorarios")
    assert honorarios.concepto_compra == ConceptoCompraChoices.HONORARIOS

    poblar_servicio_factura_venta()
    servicio = TipoDeInventario.objects.get(descripcion="Servicio")
    assert honorarios.pk != servicio.pk


@pytest.mark.django_db
def test_poblar_mercancia_factura_venta_crea_parametrizacion(puc_y_tarifas_iva):
    resultado = poblar_mercancia_factura_venta()

    assert resultado.creado is True
    assert resultado.tarifas_iva == 5
    assert resultado.tarifas_inc == 2
    assert not resultado.advertencias

    mercancia = TipoDeInventario.objects.get(
        tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA
    )
    registro = TipoInventarioCuentaContable.objects.get(
        tipo_inventario=mercancia,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    assert registro.cuenta_contable_proceso.cuenta_contable == "41350101"
    assert (
        registro.cuenta_contable_devoluciones_descuentos.cuenta_contable == "41750101"
    )
    assert registro.cuenta_contable_ibua.cuenta_contable == "24089901"
    assert registro.cuenta_contable_icui.cuenta_contable == "24089902"
    assert registro.cuenta_contable_licor.cuenta_contable == "246405"
    assert registro.cuenta_contable_cigarrillo.cuenta_contable == "246415"

    tarifas = {}
    for t in TipoInventarioTarifaIvaCuentaContable.objects.filter(
        tipo_inventario_cuenta=registro
    ).select_related("tarifa_iva"):
        if t.tarifa_iva.exento:
            tarifas["exento"] = t
        elif t.tarifa_iva.excluido:
            tarifas["excluido"] = t
        else:
            tarifas[t.tarifa_iva.porcentaje] = t

    assert len(tarifas) == 5
    assert tarifas[Decimal("0")].cuenta_contable_proceso.cuenta_contable == "41350101"
    assert (
        tarifas[Decimal("0")].cuenta_contable_inventario.cuenta_contable == "14350501"
    )
    assert tarifas[Decimal("0")].cuenta_contable_costo.cuenta_contable == "61359501"
    # Sin IVA generado: el loader reutiliza la cuenta de proceso (FK obligatoria).
    assert (
        tarifas[Decimal("0")].cuenta_contable_iva.cuenta_contable
        == tarifas[Decimal("0")].cuenta_contable_proceso.cuenta_contable
    )

    assert tarifas["exento"].cuenta_contable_proceso.cuenta_contable == "41350102"
    assert tarifas["exento"].cuenta_contable_inventario.cuenta_contable == "14350502"
    assert tarifas["exento"].cuenta_contable_costo.cuenta_contable == "61359502"

    assert tarifas["excluido"].cuenta_contable_proceso.cuenta_contable == "41350103"
    assert tarifas["excluido"].cuenta_contable_inventario.cuenta_contable == "14350503"
    assert tarifas["excluido"].cuenta_contable_costo.cuenta_contable == "61359503"

    assert tarifas[Decimal("5")].cuenta_contable_proceso.cuenta_contable == "41350104"
    assert tarifas[Decimal("5")].cuenta_contable_iva.cuenta_contable == "24080501"
    assert (
        tarifas[Decimal("5")].cuenta_contable_inventario.cuenta_contable == "14350504"
    )
    assert tarifas[Decimal("5")].cuenta_contable_costo.cuenta_contable == "61359504"

    assert tarifas[Decimal("19")].cuenta_contable_proceso.cuenta_contable == "41350105"
    assert tarifas[Decimal("19")].cuenta_contable_iva.cuenta_contable == "24080502"
    assert (
        tarifas[Decimal("19")].cuenta_contable_inventario.cuenta_contable == "14350505"
    )
    assert tarifas[Decimal("19")].cuenta_contable_costo.cuenta_contable == "61359505"

    for t in tarifas.values():
        assert t.cuenta_contable_devoluciones.cuenta_contable == "41750101"

    cuentas_inc = list(
        TipoInventarioTarifaIncCuentaContable.objects.filter(
            tipo_inventario_cuenta=registro
        ).values_list("cuenta_contable__cuenta_contable", flat=True)
    )
    assert len(cuentas_inc) == 2
    assert set(cuentas_inc) == {"249501"}


@pytest.mark.django_db
def test_poblar_servicio_factura_venta_crea_parametrizacion(puc_y_tarifas_iva):
    resultado = poblar_servicio_factura_venta()

    assert resultado.creado is True
    assert resultado.tarifas_iva == 5
    assert not resultado.advertencias

    servicio = TipoDeInventario.objects.get(
        tipo_inventario=TipoInventarioClasificacionChoices.SERVICIO,
        descripcion="Servicio",
    )
    registro = TipoInventarioCuentaContable.objects.get(
        tipo_inventario=servicio,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    assert registro.cuenta_contable_proceso.cuenta_contable == "41350106"
    assert (
        registro.cuenta_contable_devoluciones_descuentos.cuenta_contable == "41750101"
    )

    tarifas = {}
    for t in TipoInventarioTarifaIvaCuentaContable.objects.filter(
        tipo_inventario_cuenta=registro
    ).select_related("tarifa_iva"):
        if t.tarifa_iva.exento:
            tarifas["exento"] = t
        elif t.tarifa_iva.excluido:
            tarifas["excluido"] = t
        else:
            tarifas[t.tarifa_iva.porcentaje] = t

    assert len(tarifas) == 5
    assert tarifas[Decimal("0")].cuenta_contable_proceso.cuenta_contable == "41350106"
    assert tarifas["exento"].cuenta_contable_proceso.cuenta_contable == "41350107"
    assert tarifas["excluido"].cuenta_contable_proceso.cuenta_contable == "41350108"
    assert tarifas[Decimal("5")].cuenta_contable_proceso.cuenta_contable == "41350109"
    assert tarifas[Decimal("5")].cuenta_contable_iva.cuenta_contable == "24080505"
    assert tarifas[Decimal("19")].cuenta_contable_proceso.cuenta_contable == "41350110"
    assert tarifas[Decimal("19")].cuenta_contable_iva.cuenta_contable == "24080506"
    # Sin inventario/costo propios: reutilizan proceso.
    assert (
        tarifas[Decimal("5")].cuenta_contable_inventario.cuenta_contable == "41350109"
    )
    assert tarifas[Decimal("5")].cuenta_contable_costo.cuenta_contable == "41350109"


@pytest.mark.django_db
def test_poblar_servicio_factura_compra_no_incluido_en_plantillas(puc_y_tarifas_iva):
    """
    Servicio solo se parametriza en FV; FC/DS no tienen plantilla por defecto.
    """
    from ewoa.contabilidad.constants.tipo_inventario_cuenta_contable_defaults import (
        PLANTILLAS_FACTURA_COMPRA,
        PLANTILLAS_TIPO_INVENTARIO_CUENTA_CONTABLE,
    )

    assert all(
        p.tipo_inventario_datos.get("descripcion") != "Servicio"
        or p.clase_documento != TipoDocumentoConstants.CLASE_FACTURA_COMPRA
        for p in PLANTILLAS_TIPO_INVENTARIO_CUENTA_CONTABLE
    )
    assert all(
        p.tipo_inventario_datos.get("descripcion") != "Servicio"
        for p in PLANTILLAS_FACTURA_COMPRA
    )


@pytest.mark.django_db
def test_poblar_materia_prima_factura_compra_crea_parametrizacion(puc_y_tarifas_iva):
    resultado = poblar_materia_prima_factura_compra()

    assert resultado.creado is True
    assert resultado.tarifas_iva == 5
    assert resultado.tarifas_inc == 0
    assert not resultado.advertencias

    materia_prima = TipoDeInventario.objects.get(
        tipo_inventario=TipoInventarioClasificacionChoices.MATERIA_PRIMA
    )
    assert materia_prima.descripcion == "Materia prima"
    assert materia_prima.es_insumo is True
    assert materia_prima.controla_inventario is True

    registro = TipoInventarioCuentaContable.objects.get(
        tipo_inventario=materia_prima,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    )
    assert registro.cuenta_contable_proceso.cuenta_contable == "14050501"
    assert (
        registro.cuenta_contable_devoluciones_descuentos.cuenta_contable == "41750101"
    )
    assert registro.cuenta_contable_ibua.cuenta_contable == "140505"
    assert registro.cuenta_contable_icui.cuenta_contable == "140505"
    assert registro.cuenta_contable_cigarrillo.cuenta_contable == "140505"
    assert registro.cuenta_contable_licor.cuenta_contable == "140505"

    tarifas = {}
    for t in TipoInventarioTarifaIvaCuentaContable.objects.filter(
        tipo_inventario_cuenta=registro
    ).select_related("tarifa_iva"):
        if t.tarifa_iva.exento:
            tarifas["exento"] = t
        elif t.tarifa_iva.excluido:
            tarifas["excluido"] = t
        else:
            tarifas[t.tarifa_iva.porcentaje] = t

    assert len(tarifas) == 5
    assert tarifas[Decimal("0")].cuenta_contable_proceso.cuenta_contable == "14050501"
    assert tarifas["excluido"].cuenta_contable_proceso.cuenta_contable == "14050502"
    assert tarifas["exento"].cuenta_contable_proceso.cuenta_contable == "14050503"
    assert tarifas[Decimal("5")].cuenta_contable_proceso.cuenta_contable == "14050504"
    assert tarifas[Decimal("5")].cuenta_contable_iva.cuenta_contable == "24080503"
    assert tarifas[Decimal("19")].cuenta_contable_proceso.cuenta_contable == "14050505"
    assert tarifas[Decimal("19")].cuenta_contable_iva.cuenta_contable == "24080504"
