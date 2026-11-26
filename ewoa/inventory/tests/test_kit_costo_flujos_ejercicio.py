"""
Flujos de costo y consumo de kits (ejercicios Excel / Azure).
Sin contabilización. Documento de producción: costo simulado en subproducto.
"""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.models.documentos import DocumentoItem, OrigenChoices
from ewoa.inventory.services.documento_kit_services import DocumentoKitService
from ewoa.inventory.services.kit_costo_services import KitCostoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    KitComponenteFactory,
    ProductoFactory,
)
from ewoa.inventory.tests.test_documento_kit_service import (
    _tipo_documento_salida_kit,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
class TestKitCostoCalculado:
    def test_perro_caliente_costo_suma_componentes(self):
        pan = ProductoFactory(es_kit=False, costo_ultimo=Decimal("1000"))
        salchicha = ProductoFactory(es_kit=False, costo_ultimo=Decimal("2000"))
        perro = ProductoFactory(es_kit=True, costo_ultimo=Decimal("0"))
        KitComponenteFactory(
            producto_kit=perro, producto_componente=pan, cantidad=Decimal("1")
        )
        KitComponenteFactory(
            producto_kit=perro,
            producto_componente=salchicha,
            cantidad=Decimal("1"),
        )
        KitCostoService.sincronizar_costo_ultimo_kit(perro.id)
        perro.refresh_from_db()
        assert perro.costo_ultimo == Decimal("3000.0000")

    def test_costo_adicional_suma_al_kit(self):
        insumo = ProductoFactory(es_kit=False, costo_ultimo=Decimal("1000"))
        kit = ProductoFactory(
            es_kit=True, costo_ultimo=Decimal("0"), costo_adicional=Decimal("500")
        )
        KitComponenteFactory(
            producto_kit=kit, producto_componente=insumo, cantidad=Decimal("2")
        )
        KitCostoService.sincronizar_costo_ultimo_kit(kit.id)
        kit.refresh_from_db()
        assert kit.costo_ultimo == Decimal("2500.0000")

    def test_excel_bolsa_camarones_120g_a_150(self):
        camarones = ProductoFactory(es_kit=False, costo_ultimo=Decimal("150"))
        bolsa = ProductoFactory(es_kit=True, costo_ultimo=Decimal("0"))
        KitComponenteFactory(
            producto_kit=bolsa,
            producto_componente=camarones,
            cantidad=Decimal("120"),
        )
        KitCostoService.sincronizar_costo_ultimo_kit(bolsa.id)
        bolsa.refresh_from_db()
        assert bolsa.costo_ultimo == Decimal("18000.0000")

    def test_ceviche_kit_con_bolsa_subkit_y_salsa(self):
        """Ceviche = 1 bolsa (sub-kit) + salsa; costo 18.000 + 1.200."""
        camarones = ProductoFactory(es_kit=False, costo_ultimo=Decimal("150"))
        bolsa = ProductoFactory(es_kit=True, costo_ultimo=Decimal("0"))
        KitComponenteFactory(
            producto_kit=bolsa,
            producto_componente=camarones,
            cantidad=Decimal("120"),
        )
        KitCostoService.sincronizar_costo_ultimo_kit(bolsa.id)
        bolsa.refresh_from_db()

        salsa = ProductoFactory(es_kit=False, costo_ultimo=Decimal("1200"))
        ceviche = ProductoFactory(
            es_kit=True, costo_ultimo=Decimal("0"), maneja_existencias=False
        )
        KitComponenteFactory(
            producto_kit=ceviche, producto_componente=bolsa, cantidad=Decimal("1")
        )
        KitComponenteFactory(
            producto_kit=ceviche, producto_componente=salsa, cantidad=Decimal("1")
        )
        KitCostoService.sincronizar_costo_ultimo_kit(ceviche.id)
        ceviche.refresh_from_db()
        assert ceviche.costo_ultimo == Decimal("19200.0000")

    def test_propaga_cuando_cambia_costo_insumo(self):
        pan = ProductoFactory(es_kit=False, costo_ultimo=Decimal("1000"))
        perro = ProductoFactory(es_kit=True, costo_ultimo=Decimal("1000"))
        KitComponenteFactory(
            producto_kit=perro, producto_componente=pan, cantidad=Decimal("1")
        )
        KitCostoService.sincronizar_costo_ultimo_kit(perro.id)

        pan.costo_ultimo = Decimal("1500")
        pan.save(update_fields=["costo_ultimo"])
        KitCostoService.propagar_costo_a_kits_padre(pan.id)
        perro.refresh_from_db()
        assert perro.costo_ultimo == Decimal("1500.0000")

    def test_produccion_simulada_bolsa_6000_tras_merma(self):
        """
        4000 g × 18/g = 72.000 MP; 12 bolsas reales → 6.000/bolsa (Excel paso 5).
        Sin doc. producción: se fija costo_ultimo del subproducto bolsa.
        """
        bolsa = ProductoFactory(es_kit=True, costo_ultimo=Decimal("6000"))
        ceviche = ProductoFactory(es_kit=True, costo_ultimo=Decimal("0"))
        KitComponenteFactory(
            producto_kit=ceviche, producto_componente=bolsa, cantidad=Decimal("1")
        )
        KitCostoService.sincronizar_costo_ultimo_kit(ceviche.id)
        ceviche.refresh_from_db()
        assert ceviche.costo_ultimo == Decimal("6000.0000")

    def test_componente_inactivo_no_suma_al_costo(self):
        insumo = ProductoFactory(es_kit=False, costo_ultimo=Decimal("500"))
        extra = ProductoFactory(es_kit=False, costo_ultimo=Decimal("9999"))
        kit = ProductoFactory(es_kit=True, costo_ultimo=Decimal("0"))
        KitComponenteFactory(
            producto_kit=kit, producto_componente=insumo, cantidad=Decimal("2")
        )
        comp_inactivo = KitComponenteFactory(
            producto_kit=kit, producto_componente=extra, cantidad=Decimal("1")
        )
        comp_inactivo.activo = False
        comp_inactivo.save(update_fields=["activo"])
        costo = KitCostoService.calcular_costo_ultimo_kit(kit)
        assert costo == Decimal("1000.0000")


@pytest.mark.django_db
class TestKitCostoNoEditable:
    def test_costo_enviado_distinto_al_calculado_no_es_editable(self):
        pan = ProductoFactory(es_kit=False, costo_ultimo=Decimal("1000"))
        perro = ProductoFactory(es_kit=True, costo_ultimo=Decimal("1000"))
        KitComponenteFactory(
            producto_kit=perro, producto_componente=pan, cantidad=Decimal("1")
        )
        assert not KitCostoService.costo_ultimo_enviado_es_editable(
            perro, Decimal("9999")
        )
        assert KitCostoService.costo_ultimo_enviado_es_editable(
            perro, Decimal("1000")
        )


@pytest.mark.django_db
class TestConsumoKitSubkitEnVenta:
    def test_venta_ceviche_conk_descarga_bolsa_no_camarones(self):
        user = UserFactory(bodega=BodegaFactory())
        tipo_consumo = _tipo_documento_salida_kit()
        tipo_fv = _tipo_documento_salida_kit(
            kit_tipo_documento=tipo_consumo, kit_generar_consumo=True
        )
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
            estado_edicion=0,
        )

        camarones = ProductoFactory(es_kit=False)
        bolsa = ProductoFactory(es_kit=True)
        KitComponenteFactory(
            producto_kit=bolsa,
            producto_componente=camarones,
            cantidad=Decimal("120"),
        )
        salsa = ProductoFactory(es_kit=False)
        ceviche = ProductoFactory(es_kit=True)
        KitComponenteFactory(
            producto_kit=ceviche, producto_componente=bolsa, cantidad=Decimal("1")
        )
        KitComponenteFactory(
            producto_kit=ceviche, producto_componente=salsa, cantidad=Decimal("1")
        )

        item = DocumentoItemFactory(
            documento=documento, producto=ceviche, cantidad=Decimal("8")
        )
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        conk = documento.documento_consumo_kit
        assert conk is not None
        items = DocumentoItem.objects.filter(
            documento=conk,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
        )
        productos = set(items.values_list("producto_id", flat=True))
        assert bolsa.id in productos
        assert salsa.id in productos
        assert camarones.id not in productos
        assert items.get(producto_id=bolsa.id).cantidad == Decimal("8")
