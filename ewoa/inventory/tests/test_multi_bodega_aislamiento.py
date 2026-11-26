"""HU: Validación y Aislamiento de Datos en Entorno Multi-Bodega.

Pruebas de regresión que validan:
- Restricción de navegación/operación por rol y bodega asignada.
- Aislamiento de saldos, ventas, POS Touch y consecutivos por bodega.
- Consumo de folios DIAN global (pool único por empresa, sin cupo por bodega).
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.core.models.folios import IncFolio
from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoPrefijoBodegaError
from ewoa.inventory.models.documentos import (
    DocumentoItem,
    DocumentoResoluciones,
    EstadoEdicionChoices,
    EstadoPagoChoices,
    SaldoProducto,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    NaturalezaChoices,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.folio_resumen_service import (
    ResumenFolioRow,
    _totales_globales_desde_rows,
    obtener_proximo_inc_folio_disponible,
    obtener_resumen_folios_ordenado,
    obtener_totales_folios,
)
from ewoa.inventory.services.producto_saldo_listado_service import (
    ProductoSaldoListadoService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoElectronicoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    ProductoFactory,
    ResolucionesFactory,
    TipoDocumentoConsecutivoFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.tests.test_saldo_producto_procedure import _configurar_flags_saldos
from ewoa.inventory.tests.test_saldo_producto_procedure import (
    _crear_documento as _crear_documento_traslado,
)
from ewoa.inventory.tests.test_saldo_producto_procedure import (
    _crear_producto as _crear_producto_traslado,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboIngreso
from ewoa.pos.services.control_diario_services import PosControlDiarioService
from ewoa.pos.services.informe_ventas_pos_service import (
    InformeVentasPosParams,
    InformeVentasPosService,
)
from ewoa.pos.tests.factories import (
    PosConsecutivoReciboIngresoFactory,
    PosReciboEgresoFactory,
    PosReciboIngresoFactory,
    PosSeccionBodegaFactory,
    PosSeccionMesaFactory,
)
from ewoa.users.tests.factories import UserFactory


def _mesa_para_bodega(bodega):
    seccion = PosSeccionBodegaFactory(bodega=bodega)
    return PosSeccionMesaFactory(seccion_bodega=seccion)


def _item_en_bodega(documento, bodega):
    return DocumentoItemFactory(documento=documento, bodega=bodega)


@pytest.fixture(scope="module", autouse=True)
def _trigger_saldos_actualizado(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        call_command("instalar_trigger_saldos", verbosity=0)


def _user_con_bodega(bodega, *, is_superuser=False, perm_view_control=True):
    user = UserFactory(
        bodega=bodega,
        is_superuser=is_superuser,
        username=f"u_{uuid.uuid4().hex[:20]}",
        email=f"{uuid.uuid4().hex[:16]}@mb.test",
    )
    if perm_view_control:
        perm = Permission.objects.get(codename="view_poscontroldiario")
        user.user_permissions.add(perm)
    user.save()
    return user


def _user_ver_documento(bodega=None):
    user = UserFactory(
        username=f"vd_{uuid.uuid4().hex[:20]}",
        email=f"{uuid.uuid4().hex[:16]}@vd.test",
        bodega=bodega,
    )
    perm = Permission.objects.get(codename="view_documento")
    user.user_permissions.add(perm)
    user.save()
    return user


def _saldo(anio, mes, bodega, producto):
    return SaldoProducto.objects.filter(
        anio=anio, mes=mes, bodega=bodega, producto=producto
    ).first()


def _user_con_cuadre_caja(bodega):
    user = UserFactory(
        bodega=bodega,
        username=f"cu_{uuid.uuid4().hex[:20]}",
        email=f"{uuid.uuid4().hex[:16]}@cu.test",
    )
    perm = Permission.objects.get(codename="cuadre_caja_poscontroldiario")
    user.user_permissions.add(perm)
    user.save()
    return user


def _assert_sin_saldo(anio, mes, bodega, producto):
    saldo = _saldo(anio, mes, bodega, producto)
    if saldo is not None:
        assert saldo.saldo_total == Decimal("0")
    else:
        assert not SaldoProducto.objects.filter(
            anio=anio, mes=mes, bodega=bodega, producto=producto
        ).exists()


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaRestriccionPorRol:
    """
    CA1: admin y no-admin operan solo sobre su contexto de bodega en POS.
    """

    def test_superuser_lista_solo_control_diario_de_su_bodega(self):
        bodega_usuario = BodegaFactory()
        otra_bodega = BodegaFactory()
        admin = _user_con_bodega(bodega_usuario, is_superuser=True)

        PosControlDiario.objects.create(
            fecha=date(2026, 3, 1),
            bodega=bodega_usuario,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        PosControlDiario.objects.create(
            fecha=date(2026, 3, 1),
            bodega=otra_bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )

        data = PosControlDiarioService.listar_por_fecha(admin, "2026-03-01")
        assert len(data) == 1
        assert data[0]["bodega"] == bodega_usuario.id

    def test_usuario_no_admin_no_ve_control_diario_de_otra_bodega(self):
        bodega_usuario = BodegaFactory()
        otra_bodega = BodegaFactory()
        user = _user_con_bodega(bodega_usuario, is_superuser=False)

        PosControlDiario.objects.create(
            fecha=date(2026, 3, 5),
            bodega=bodega_usuario,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        PosControlDiario.objects.create(
            fecha=date(2026, 3, 5),
            bodega=otra_bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )

        data = PosControlDiarioService.listar_por_fecha(user, "2026-03-05")
        assert len(data) == 1
        assert data[0]["bodega"] == bodega_usuario.id


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaAislamientoSaldos:
    """
    CA2: movimientos en bodega A no alteran saldos de bodega B.
    """

    def test_entrada_en_bodega_1_no_modifica_saldo_bodega_2(self):
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)
        bodega_1 = BodegaFactory(maneja_existencias=True, activo=True)
        bodega_2 = BodegaFactory(maneja_existencias=True, activo=True)
        producto = _crear_producto_traslado(
            maneja_existencias=True, costo_ultimo=Decimal("10")
        )
        tipo_entrada = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
        )
        documento = _crear_documento_traslado(
            tipo_documento=tipo_entrada,
            fecha=date(2026, 4, 1),
            prefijo="EN",
            numero=1,
        )
        DocumentoItem.objects.create(
            documento=documento,
            numero_item=1,
            bodega=bodega_1,
            bodega_destino=bodega_1,
            producto=producto,
            cantidad=Decimal("7"),
            costo_unitario=Decimal("10"),
            costo_total=Decimal("70"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        saldo_b1 = _saldo(2026, 4, bodega_1, producto)
        saldo_b2 = _saldo(2026, 4, bodega_2, producto)

        assert saldo_b1 is not None
        assert saldo_b1.saldo_total == Decimal("7")
        if saldo_b2 is not None:
            assert saldo_b2.saldo_total == Decimal("0")
        else:
            assert not SaldoProducto.objects.filter(
                anio=2026, mes=4, bodega=bodega_2, producto=producto
            ).exists()


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaTraslados:
    """
    Validación adicional: traslado descuenta origen y suma destino.
    """

    def test_traslado_entre_dos_bodegas_mantiene_aislamiento(self):
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)
        tipo_traslado = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.TRASLADO,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=False,
        )
        bodega_origen = BodegaFactory(maneja_existencias=True, activo=True)
        bodega_destino = BodegaFactory(maneja_existencias=True, activo=True)
        producto = _crear_producto_traslado(
            maneja_existencias=True, costo_ultimo=Decimal("20")
        )

        doc_entrada = _crear_documento_traslado(
            tipo_documento=TipoDocumentoFactory(
                naturaleza=NaturalezaChoices.ENTRADA,
                afecta_inventario=True,
                requiere_cantidad=True,
            ),
            fecha=date(2026, 4, 2),
            prefijo="EN",
            numero=1,
        )
        DocumentoItem.objects.create(
            documento=doc_entrada,
            numero_item=1,
            bodega=bodega_origen,
            bodega_destino=bodega_origen,
            producto=producto,
            cantidad=Decimal("10"),
            costo_unitario=Decimal("20"),
            costo_total=Decimal("200"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        doc_traslado = _crear_documento_traslado(
            tipo_documento=tipo_traslado,
            fecha=date(2026, 4, 2),
            prefijo="TR",
            numero=1,
        )
        DocumentoItem.objects.create(
            documento=doc_traslado,
            numero_item=1,
            bodega=bodega_origen,
            bodega_destino=bodega_destino,
            producto=producto,
            cantidad=Decimal("4"),
            costo_unitario=Decimal("20"),
            costo_total=Decimal("80"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        saldo_origen = _saldo(2026, 4, bodega_origen, producto)
        saldo_destino = _saldo(2026, 4, bodega_destino, producto)
        assert saldo_origen is not None
        assert saldo_destino is not None
        assert saldo_origen.saldo_total == Decimal("6")
        assert saldo_destino.saldo_total == Decimal("4")


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaAislamientoVentas:
    """
    CA3: reportes de ventas filtran por bodega sin mezclar montos.
    """

    def test_informe_ventas_pos_excluye_lineas_de_otra_bodega(self):
        bodega_1 = BodegaFactory()
        bodega_2 = BodegaFactory()
        user = _user_ver_documento(bodega=bodega_1)
        forma_pago = FormaDePagoFactory()
        producto = ProductoFactory()
        tipo_fv = TipoDocumentoFactory(
            codigo="FV_MB_HU",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )

        doc_mixto = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(2026, 5, 10),
        )
        DocumentoItemFactory(
            documento=doc_mixto,
            producto=producto,
            bodega=bodega_1,
            bodega_destino=bodega_1,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("100"),
            tot_gran_total=Decimal("100"),
        )
        DocumentoItemFactory(
            documento=doc_mixto,
            producto=producto,
            bodega=bodega_2,
            bodega_destino=bodega_2,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("50"),
            tot_gran_total=Decimal("50"),
        )
        DocumentoPagoFactory(
            documento=doc_mixto, forma_pago=forma_pago, valor_pago=Decimal("150")
        )

        params = InformeVentasPosParams(
            fecha_desde=date(2026, 5, 1),
            fecha_hasta=date(2026, 5, 31),
            informe_por="forma_pago",
            sin_iva=False,
            bodega_id=bodega_1.pk,
        )
        out = InformeVentasPosService.generar(user, params)
        bloques = [r for r in out["data"]["registros"] if r.get("forma_pago_etiqueta")]
        total_docs = sum(len(b.get("documentos") or []) for b in bloques)
        assert total_docs == 0


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaConsecutivosPorBodega:
    """
    CA consecutivos: numeración operativa independiente por bodega.
    """

    def test_tipo_documento_consecutivo_es_por_bodega(self):
        tipo = TipoDocumentoFactory()
        bodega_1 = BodegaFactory()
        bodega_2 = BodegaFactory()
        c1 = TipoDocumentoConsecutivoFactory(
            tipo_documento=tipo, bodega=bodega_1, consecutivo=100
        )
        c2 = TipoDocumentoConsecutivoFactory(
            tipo_documento=tipo, bodega=bodega_2, consecutivo=200
        )
        assert c1.consecutivo != c2.consecutivo
        assert TipoDocumentoConsecutivo.objects.filter(tipo_documento=tipo).count() == 2

    def test_consecutivo_recibo_pos_independiente_por_bodega(self):
        bodega_1 = BodegaFactory()
        bodega_2 = BodegaFactory()
        PosConsecutivoReciboIngresoFactory(bodega=bodega_1, consecutivo=11)
        PosConsecutivoReciboIngresoFactory(bodega=bodega_2, consecutivo=22)
        assert (
            PosConsecutivoReciboIngreso.objects.get(bodega=bodega_1).consecutivo == 11
        )
        assert (
            PosConsecutivoReciboIngreso.objects.get(bodega=bodega_2).consecutivo == 22
        )


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaFoliosGlobales:
    """Folios DIAN (inc_folio): pool global por empresa.

    No existe cupo ni contador separado por bodega; cualquier factura electrónica de
    cualquier bodega consume del mismo saldo global.
    """

    def test_totales_folios_suma_global_sin_segmentar_bodega(self):
        rows = [
            ResumenFolioRow(inc_folio_id=1, folios_adquiridos=100, folios_usados=30),
            ResumenFolioRow(inc_folio_id=2, folios_adquiridos=50, folios_usados=10),
        ]
        totales = _totales_globales_desde_rows(rows)
        assert totales.folios_adquiridos_totales == 150
        assert totales.folios_disponibles == 110

    @pytest.mark.skipif(
        not IncFolio._meta.db_table,
        reason="IncFolio no disponible",
    )
    def test_consumo_desde_dos_bodegas_comparte_mismo_saldo_global(self):
        inc = IncFolio.objects.create(
            fecha=date(2026, 5, 1),
            folios_adquiridos=3,
            factura_venta="FV-FOLIO-GLOBAL",
        )
        bodega_1 = BodegaFactory()
        bodega_2 = BodegaFactory()
        producto = ProductoFactory()

        for idx, bodega in enumerate((bodega_1, bodega_2), start=1):
            doc = DocumentoFactory(
                prefijo=f"B{idx}",
                numero_documento=idx,
                fecha=date(2026, 5, 15),
            )
            DocumentoItemFactory(
                documento=doc,
                producto=producto,
                bodega=bodega,
                bodega_destino=bodega,
                cantidad=Decimal("1"),
                precio_unitario=Decimal("1000"),
                tot_gran_total=Decimal("1000"),
            )
            DocumentoElectronicoFactory(documento=doc, inc_folio=inc)

        totales = obtener_totales_folios()
        assert totales.folios_adquiridos_totales >= 3
        assert totales.folios_disponibles == max(
            0, totales.folios_adquiridos_totales - 2
        )

        resumen = obtener_resumen_folios_ordenado()
        fila = next((r for r in resumen if r.inc_folio_id == inc.pk), None)
        assert fila is not None
        assert fila.folios_usados >= 2
        assert fila.disponibles <= fila.folios_adquiridos - 2

    def test_obtener_proximo_inc_folio_no_depende_de_bodega(self):
        inc = IncFolio.objects.create(
            fecha=date(2026, 5, 2),
            folios_adquiridos=2,
            factura_venta="FV-FOLIO-UNICO",
        )
        assert obtener_proximo_inc_folio_disponible() == inc
        assert obtener_proximo_inc_folio_disponible() == inc


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaCuadreCajaTouch:
    """
    Apertura/cierre Touch: cuadre de caja aislado por bodega (prefijo).
    """

    def test_cuadre_no_suma_pagos_de_otra_bodega(self):
        fecha_d = date(2026, 6, 10)
        bodega_1 = BodegaFactory(prefijo="MB1")
        bodega_2 = BodegaFactory(prefijo="MB2")
        user = _user_con_cuadre_caja(bodega_1)

        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega_1,
            esta_aperturado=True,
            base_inicial=Decimal("100"),
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega_2,
            esta_aperturado=True,
            base_inicial=Decimal("500"),
        )

        forma_efectivo = FormaDePagoFactory()
        ConfiguracionGeneralFactory(
            configuracion="pago_doc_forma_pago_efectivo",
            valor_numero=forma_efectivo.id,
            valor_texto=None,
        )
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )

        mesa_b1 = _mesa_para_bodega(bodega_1)
        mesa_b2 = _mesa_para_bodega(bodega_2)
        doc_b1 = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega_1.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa_b1,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_b2 = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega_2.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa_b2,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_b1, bodega_1)
        _item_en_bodega(doc_b2, bodega_2)
        DocumentoPagoFactory(
            documento=doc_b1,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("80"),
        )
        DocumentoPagoFactory(
            documento=doc_b2,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("999"),
        )
        PosReciboIngresoFactory(
            bodega=bodega_1,
            fecha=fecha_d,
            forma_de_pago=forma_efectivo,
            valor=Decimal("10"),
        )
        PosReciboIngresoFactory(
            bodega=bodega_2,
            fecha=fecha_d,
            forma_de_pago=forma_efectivo,
            valor=Decimal("888"),
        )

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert out["bodega_id"] == bodega_1.id
        # base_final incluye base_inicial + movimientos en efectivo de ESTA bodega
        assert Decimal(str(out["totales_cuadre"]["base_final"])) == Decimal("190")
        # total_cierre_neto es neto de movimientos (sin base_inicial)
        assert Decimal(str(out["totales_cuadre"]["total_cierre_neto"])) == Decimal("90")


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaTipoDocumentoNoAfectaInventario:
    """
    Tipo doc con afecta_inventario=False: E/S/T no mueven saldos.
    """

    @pytest.mark.parametrize(
        "naturaleza,prefijo,setup_saldo",
        [
            (NaturalezaChoices.ENTRADA, "EN", False),
            (NaturalezaChoices.SALIDA, "SA", True),
            (NaturalezaChoices.TRASLADO, "TR", True),
        ],
    )
    def test_movimiento_no_afecta_saldos_por_bodega(
        self, naturaleza, prefijo, setup_saldo
    ):
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)
        bodega_1 = BodegaFactory(maneja_existencias=True, activo=True)
        bodega_2 = BodegaFactory(maneja_existencias=True, activo=True)
        producto = _crear_producto_traslado(
            maneja_existencias=True, costo_ultimo=Decimal("10")
        )

        if setup_saldo:
            tipo_entrada = TipoDocumentoFactory(
                naturaleza=NaturalezaChoices.ENTRADA,
                afecta_inventario=True,
                requiere_cantidad=True,
            )
            doc_seed = _crear_documento_traslado(
                tipo_documento=tipo_entrada,
                fecha=date(2026, 6, 11),
                prefijo="EN",
                numero=1,
            )
            DocumentoItem.objects.create(
                documento=doc_seed,
                numero_item=1,
                bodega=bodega_1,
                bodega_destino=bodega_1,
                producto=producto,
                cantidad=Decimal("20"),
                costo_unitario=Decimal("10"),
                costo_total=Decimal("200"),
                precio_unitario=Decimal("0"),
                precio_total=Decimal("0"),
            )
            assert _saldo(2026, 6, bodega_1, producto).saldo_total == Decimal("20")

        tipo_doc = TipoDocumentoFactory(
            naturaleza=naturaleza,
            afecta_inventario=False,
            requiere_cantidad=True,
            toma_costo_promedio=False,
        )
        documento = _crear_documento_traslado(
            tipo_documento=tipo_doc,
            fecha=date(2026, 6, 11),
            prefijo=prefijo,
            numero=99,
        )
        bodega_destino = (
            bodega_2 if naturaleza == NaturalezaChoices.TRASLADO else bodega_1
        )
        DocumentoItem.objects.create(
            documento=documento,
            numero_item=1,
            bodega=bodega_1,
            bodega_destino=bodega_destino,
            producto=producto,
            cantidad=Decimal("5"),
            costo_unitario=Decimal("10"),
            costo_total=Decimal("50"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        if setup_saldo:
            assert _saldo(2026, 6, bodega_1, producto).saldo_total == Decimal("20")
            _assert_sin_saldo(2026, 6, bodega_2, producto)
        else:
            _assert_sin_saldo(2026, 6, bodega_1, producto)
            _assert_sin_saldo(2026, 6, bodega_2, producto)


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaTipoDocumentoRequiereCantidad:
    """
    Tipo doc con requiere_cantidad=False y afecta_inventario=False: sin saldos.
    """

    def test_entrada_sin_cantidad_ni_inventario_no_mueve_saldos(self):
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)
        bodega = BodegaFactory(maneja_existencias=True, activo=True)
        producto = _crear_producto_traslado(
            maneja_existencias=True, costo_ultimo=Decimal("10")
        )
        tipo_doc = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=False,
            requiere_cantidad=False,
        )
        documento = _crear_documento_traslado(
            tipo_documento=tipo_doc,
            fecha=date(2026, 6, 12),
            prefijo="NC",
            numero=1,
        )
        DocumentoItem.objects.create(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            bodega_destino=bodega,
            producto=producto,
            cantidad=Decimal("15"),
            costo_unitario=Decimal("10"),
            costo_total=Decimal("150"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )
        _assert_sin_saldo(2026, 6, bodega, producto)

    def test_requiere_cantidad_false_no_mueve_saldos_aunque_afecta_inventario(self):
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)
        bodega = BodegaFactory(maneja_existencias=True, activo=True)
        producto = _crear_producto_traslado(
            maneja_existencias=True, costo_ultimo=Decimal("10")
        )
        tipo_doc = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=False,
        )
        documento = _crear_documento_traslado(
            tipo_documento=tipo_doc,
            fecha=date(2026, 6, 12),
            prefijo="RC",
            numero=1,
        )
        DocumentoItem.objects.create(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            bodega_destino=bodega,
            producto=producto,
            cantidad=Decimal("8"),
            costo_unitario=Decimal("10"),
            costo_total=Decimal("80"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )
        _assert_sin_saldo(2026, 6, bodega, producto)


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaResolucionPorBodega:
    """
    Factura FV: resolución DIAN asignada según prefijo/bodega del documento.
    """

    def test_asignar_resolucion_usa_bodega_del_prefijo(self):
        tipo_fv = TipoDocumentoFactory(
            codigo="FV_MB_RES",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        bodega_1 = BodegaFactory(prefijo="R1", activo=True)
        bodega_2 = BodegaFactory(prefijo="R2", activo=True)
        fecha_doc = date(2026, 6, 15)

        res_b1 = ResolucionesFactory(
            tipo_documento=tipo_fv,
            bodega=bodega_1,
            numero_resolucion=f"RES-MB1-{uuid.uuid4().hex[:8]}",
            fecha_expedicion=fecha_doc,
            fecha_hasta=date(2027, 6, 15),
            factura_inicial=1,
            factura_final=5000,
            prefijo_facturacion=bodega_1.prefijo,
        )
        res_b2 = ResolucionesFactory(
            tipo_documento=tipo_fv,
            bodega=bodega_2,
            numero_resolucion=f"RES-MB2-{uuid.uuid4().hex[:8]}",
            fecha_expedicion=fecha_doc,
            fecha_hasta=date(2027, 6, 15),
            factura_inicial=1,
            factura_final=5000,
            prefijo_facturacion=bodega_2.prefijo,
        )

        doc_b1 = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega_1.prefijo,
            numero_documento=10,
            fecha=fecha_doc,
        )
        doc_b2 = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega_2.prefijo,
            numero_documento=20,
            fecha=fecha_doc,
        )

        DocumentoService._asignar_resolucion(doc_b1)
        DocumentoService._asignar_resolucion(doc_b2)

        asig_b1 = DocumentoResoluciones.objects.get(documento=doc_b1)
        asig_b2 = DocumentoResoluciones.objects.get(documento=doc_b2)
        assert asig_b1.resolucion_id == res_b1.id
        assert asig_b2.resolucion_id == res_b2.id
        assert asig_b1.resolucion.bodega_id == bodega_1.id
        assert asig_b2.resolucion.bodega_id == bodega_2.id


@pytest.mark.django_db
@pytest.mark.unit
class TestMultiBodegaCambioBodegaUsuario:
    """
    Cambio de bodega del usuario: contexto operativo y saldos.
    """

    def test_cambio_bodega_aplica_sin_cierre_sesion(self):
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)
        bodega_1 = BodegaFactory(prefijo="CB1", maneja_existencias=True, activo=True)
        bodega_2 = BodegaFactory(prefijo="CB2", maneja_existencias=True, activo=True)
        user = _user_con_bodega(bodega_1)
        producto = _crear_producto_traslado(
            maneja_existencias=True, costo_ultimo=Decimal("1")
        )
        fecha_mov = date.today()

        tipo_entrada = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
        )
        for bodega, cantidad, numero in (
            (bodega_1, Decimal("10"), 1),
            (bodega_2, Decimal("25"), 2),
        ):
            doc = _crear_documento_traslado(
                tipo_documento=tipo_entrada,
                fecha=fecha_mov,
                prefijo="EN",
                numero=numero,
            )
            DocumentoItem.objects.create(
                documento=doc,
                numero_item=1,
                bodega=bodega,
                bodega_destino=bodega,
                producto=producto,
                cantidad=cantidad,
                costo_unitario=Decimal("1"),
                costo_total=cantidad,
                precio_unitario=Decimal("0"),
                precio_total=Decimal("0"),
            )

        fila = {"id": producto.id, "maneja_existencias": True}
        ProductoSaldoListadoService.enriquecer_resultados(user, [fila])
        assert fila["saldo_bodega_usuario"] == pytest.approx(10.0)

        user.bodega = bodega_2
        user.save(update_fields=["bodega"])
        user.refresh_from_db()

        fila_nueva = {"id": producto.id, "maneja_existencias": True}
        ProductoSaldoListadoService.enriquecer_resultados(user, [fila_nueva])
        assert fila_nueva["saldo_bodega_usuario"] == pytest.approx(25.0)

        ctx = PosControlDiarioService.obtener_contexto_apertura(user)
        assert ctx["bodega_id"] == bodega_2.id
        assert ctx["bodega_prefijo"] == bodega_2.prefijo

    def test_usuario_estandar_recibe_saldos_por_bodega_en_listado(self):
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)
        bodega_1 = BodegaFactory(prefijo="SB1", maneja_existencias=True, activo=True)
        bodega_2 = BodegaFactory(prefijo="SB2", maneja_existencias=True, activo=True)
        user = _user_con_bodega(bodega_1, is_superuser=False)
        assert user.is_staff is False
        producto = _crear_producto_traslado(
            maneja_existencias=True, costo_ultimo=Decimal("1")
        )
        fecha_mov = date.today()
        tipo_entrada = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
        )
        for bodega, cantidad, numero in (
            (bodega_1, Decimal("10"), 1),
            (bodega_2, Decimal("25"), 2),
        ):
            doc = _crear_documento_traslado(
                tipo_documento=tipo_entrada,
                fecha=fecha_mov,
                prefijo="EN",
                numero=numero,
            )
            DocumentoItem.objects.create(
                documento=doc,
                numero_item=1,
                bodega=bodega,
                bodega_destino=bodega,
                producto=producto,
                cantidad=cantidad,
                costo_unitario=Decimal("1"),
                costo_total=cantidad,
                precio_unitario=Decimal("0"),
                precio_total=Decimal("0"),
            )

        fila = {"id": producto.id, "maneja_existencias": True}
        ProductoSaldoListadoService.enriquecer_resultados(user, [fila])

        assert fila["saldo_bodega_usuario"] == pytest.approx(10.0)
        assert len(fila["saldos_por_bodega"]) >= 2
        saldos_map = {
            item["bodega_id"]: item["saldo"] for item in fila["saldos_por_bodega"]
        }
        assert saldos_map[bodega_1.id] == pytest.approx(10.0)
        assert saldos_map[bodega_2.id] == pytest.approx(25.0)

    def test_cuadre_tras_cambio_bodega_usa_prefijo_nuevo(self):
        fecha_d = date(2026, 6, 21)
        bodega_1 = BodegaFactory(prefijo="CX1")
        bodega_2 = BodegaFactory(prefijo="CX2")
        user = _user_con_cuadre_caja(bodega_1)

        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega_1,
            esta_aperturado=True,
            base_inicial=Decimal("50"),
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega_2,
            esta_aperturado=True,
            base_inicial=Decimal("300"),
        )

        forma_efectivo = FormaDePagoFactory()
        ConfiguracionGeneralFactory(
            configuracion="pago_doc_forma_pago_efectivo",
            valor_numero=forma_efectivo.id,
            valor_texto=None,
        )
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        mesa_b1 = _mesa_para_bodega(bodega_1)
        mesa_b2 = _mesa_para_bodega(bodega_2)
        doc_viejo = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega_1.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa_b1,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_nuevo = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega_2.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa_b2,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_viejo, bodega_1)
        _item_en_bodega(doc_nuevo, bodega_2)
        DocumentoPagoFactory(
            documento=doc_viejo,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("40"),
        )
        DocumentoPagoFactory(
            documento=doc_nuevo,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("120"),
        )

        user.bodega = bodega_2
        user.save(update_fields=["bodega"])
        user.refresh_from_db()

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)
        assert out["bodega_id"] == bodega_2.id
        assert Decimal(str(out["totales_cuadre"]["base_final"])) == Decimal("420")
        assert Decimal(str(out["totales_cuadre"]["total_cierre_neto"])) == Decimal(
            "120"
        )

    def test_listar_control_diario_tras_cambio_solo_muestra_bodega_nueva(self):
        bodega_1 = BodegaFactory()
        bodega_2 = BodegaFactory()
        user = _user_con_bodega(bodega_1)

        PosControlDiario.objects.create(
            fecha=date(2026, 6, 22),
            bodega=bodega_1,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        PosControlDiario.objects.create(
            fecha=date(2026, 6, 22),
            bodega=bodega_2,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )

        user.bodega = bodega_2
        user.save(update_fields=["bodega"])
        user.refresh_from_db()

        data = PosControlDiarioService.listar_por_fecha(user, "2026-06-22")
        assert len(data) == 1
        assert data[0]["bodega"] == bodega_2.id

    def test_usuario_no_consulta_documento_de_bodega_anterior(self):
        bodega_1 = BodegaFactory(prefijo="PX1")
        bodega_2 = BodegaFactory(prefijo="PX2")
        user = _user_ver_documento(bodega=bodega_2)
        doc_bodega_1 = DocumentoFactory(prefijo=bodega_1.prefijo, numero_documento=77)

        with pytest.raises(DocumentoPrefijoBodegaError):
            DocumentoService.get_documento_by_id(user, doc_bodega_1.id)

    def test_usuario_no_crea_documento_con_prefijo_de_otra_bodega(self):
        bodega_usuario = BodegaFactory(prefijo="CR1")
        otra_bodega = BodegaFactory(prefijo="CR2")
        user = UserFactory(bodega=bodega_usuario)
        perm = Permission.objects.get(codename="add_documento")
        user.user_permissions.add(perm)
        user.save()

        with pytest.raises(DocumentoPrefijoBodegaError):
            DocumentoService.validate_prefijo_bodega_usuario(
                user, otra_bodega.prefijo, action="create"
            )

    def test_administrador_puede_prefijo_de_otra_bodega(self):
        bodega_usuario = BodegaFactory(prefijo="CR3")
        otra_bodega = BodegaFactory(prefijo="CR4")
        user = UserFactory(bodega=bodega_usuario, is_staff=True)

        DocumentoService.validate_prefijo_bodega_usuario(
            user, otra_bodega.prefijo, action="create"
        )

    def test_listado_documentos_filtra_por_prefijo_bodega_usuario(self):
        bodega_1 = BodegaFactory(prefijo="FL1")
        bodega_2 = BodegaFactory(prefijo="FL2")
        user = _user_ver_documento(bodega=bodega_1)
        DocumentoFactory(prefijo=bodega_1.prefijo, numero_documento=1)
        DocumentoFactory(prefijo=bodega_2.prefijo, numero_documento=2)

        qs = DocumentoService.filtrar_queryset_por_bodega_usuario(
            user, DocumentoFactory._meta.model.objects.all()
        )
        prefijos = set(qs.values_list("prefijo", flat=True))
        assert prefijos == {bodega_1.prefijo}
