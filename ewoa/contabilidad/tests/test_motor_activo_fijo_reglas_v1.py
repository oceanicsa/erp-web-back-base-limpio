"""Pruebas motor activo fijo v1 — HU-AF-05 contabilización automática en FC."""

# pylint: disable=no-member,unused-argument

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import CentroDeCostoFactory, TerceroFactory
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
)
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    ReglaDepreciacionActivoFijoFactory,
    TipoActivoFijoCuentaContableFactory,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _fc_solo_activo_fijo(*, con_param: bool = True, con_iva: bool = True):
    Periodo.objects.get_or_create(
        anio=2026,
        mes=6,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    suf = uuid4().hex[:4]
    bodega = BodegaFactory(
        activo=True,
        prefijo=f"A{suf}"[:5],
        descripcion=f"Bodega AF {suf}",
    )
    tipo_doc = TipoDocumentoFactory(
        clase_documento=FC,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_af = ReglaDepreciacionActivoFijoFactory(
        codigo=f"OF{suf}"[:8],
        descripcion=f"Equipo oficina {suf}",
        activo=True,
    )
    cuenta_activo = cuenta_detalle_contabilidad(cuenta_contable=f"1524{suf}")
    cuenta_iva = cuenta_detalle_contabilidad(cuenta_contable=f"2408{suf}")
    param = None
    if con_param:
        param = TipoActivoFijoCuentaContableFactory(
            tipo_activo_fijo=tipo_af,
            cuenta_contable_activo=cuenta_activo,
            cuenta_contable_iva=cuenta_iva,
        )

    forma = FormaDePagoFactory(activo=True)
    cuenta_fp = cuenta_detalle_contabilidad(cuenta_contable=f"2205{suf}")
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=FC,
        cuenta_contable=cuenta_fp,
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True)

    base = Decimal("1000000")
    iva = Decimal("190000") if con_iva else Decimal("0")
    total = base + iva

    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        tot_gran_total=total,
        tot_valor_iva=iva,
        usuario=user,
        anulado=False,
    )
    activo = ActivoFijo.objects.create(
        codigo=f"AF{suf}",
        descripcion=f"Escritorio {suf}",
        regla_depreciacion=tipo_af,
        vida_util=120,
        activo=True,
        created_by=user,
        updated_by=user,
    )
    linea = ActivoFijoDocumento.objects.create(
        documento=doc,
        activo_fijo=activo,
        bodega=bodega,
        cantidad=Decimal("1"),
        valor_unitario=base,
        porcentaje_iva=Decimal("19") if con_iva else Decimal("0"),
        valor_iva=iva,
        descuento_porcentaje=Decimal("0"),
        descuento_valor=Decimal("0"),
        descuento_total=Decimal("0"),
        valor_total=total,
    )
    return {
        "doc": doc,
        "linea": linea,
        "param": param,
        "cuenta_activo": cuenta_activo,
        "cuenta_iva": cuenta_iva,
        "cuenta_fp": cuenta_fp,
        "base": base,
        "iva": iva,
        "total": total,
        "tipo_af": tipo_af,
    }


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestActivoFijoReglasV1:
    def test_fc_solo_af_genera_debito_activo_iva_y_credito_fp(self):
        data = _fc_solo_activo_fijo()
        lineas = MotorReglasInventarioV1.generar_lineas(data["doc"])

        debitos = [l for l in lineas if l.debito_credito == DebitoCreditoChoices.DEBITO]
        creditos = [
            l for l in lineas if l.debito_credito == DebitoCreditoChoices.CREDITO
        ]
        assert sum(l.valor_movimiento for l in debitos) == data["total"]
        assert sum(l.valor_movimiento for l in creditos) == data["total"]

        activos = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "activo_fijo"
            and (l.regla_motor or {}).get("subcapa") == "activo_fijo"
        ]
        ivas = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "activo_fijo"
            and (l.regla_motor or {}).get("subcapa") == "iva_af"
        ]
        assert len(activos) == 1
        assert activos[0].cuenta_contable_id == data["cuenta_activo"].id
        assert activos[0].valor_movimiento == data["base"]
        assert len(ivas) == 1
        assert ivas[0].cuenta_contable_id == data["cuenta_iva"].id
        assert ivas[0].valor_movimiento == data["iva"]

        fp = [l for l in lineas if (l.regla_motor or {}).get("capa") == "forma_pago"]
        assert len(fp) == 1
        assert fp[0].cuenta_contable_id == data["cuenta_fp"].id
        assert fp[0].debito_credito == DebitoCreditoChoices.CREDITO

    def test_fc_af_distribuye_cuentas_por_tipo_de_activo_e_iva(self):
        data = _fc_solo_activo_fijo()
        doc = data["doc"]
        suf = uuid4().hex[:4]
        base_otro = Decimal("300000")
        iva_otro = Decimal("57000")
        total_otro = base_otro + iva_otro

        tipo_otro = ReglaDepreciacionActivoFijoFactory(
            codigo=f"EQ{suf}"[:8],
            descripcion=f"Equipo computo {suf}",
            activo=True,
        )
        cuenta_activo_otro = cuenta_detalle_contabilidad(cuenta_contable=f"1528{suf}")
        cuenta_iva_otro = cuenta_detalle_contabilidad(cuenta_contable=f"2410{suf}")
        TipoActivoFijoCuentaContableFactory(
            tipo_activo_fijo=tipo_otro,
            cuenta_contable_activo=cuenta_activo_otro,
            cuenta_contable_iva=cuenta_iva_otro,
        )
        activo_otro = ActivoFijo.objects.create(
            codigo=f"AF2{suf}",
            descripcion=f"Portatil {suf}",
            regla_depreciacion=tipo_otro,
            vida_util=60,
            activo=True,
            created_by=doc.usuario,
            updated_by=doc.usuario,
        )
        ActivoFijoDocumento.objects.create(
            documento=doc,
            activo_fijo=activo_otro,
            bodega=data["linea"].bodega,
            cantidad=Decimal("1"),
            valor_unitario=base_otro,
            porcentaje_iva=Decimal("19"),
            valor_iva=iva_otro,
            descuento_porcentaje=Decimal("0"),
            descuento_valor=Decimal("0"),
            descuento_total=Decimal("0"),
            valor_total=total_otro,
        )
        doc.tot_gran_total = data["total"] + total_otro
        doc.tot_valor_iva = data["iva"] + iva_otro
        doc.save(update_fields=["tot_gran_total", "tot_valor_iva"])

        lineas = MotorReglasInventarioV1.generar_lineas(doc)

        activos_por_cuenta = {
            l.cuenta_contable_id: l.valor_movimiento
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "activo_fijo"
            and (l.regla_motor or {}).get("subcapa") == "activo_fijo"
        }
        ivas_por_cuenta = {
            l.cuenta_contable_id: l.valor_movimiento
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "activo_fijo"
            and (l.regla_motor or {}).get("subcapa") == "iva_af"
        }
        assert activos_por_cuenta == {
            data["cuenta_activo"].id: data["base"],
            cuenta_activo_otro.id: base_otro,
        }
        assert ivas_por_cuenta == {
            data["cuenta_iva"].id: data["iva"],
            cuenta_iva_otro.id: iva_otro,
        }

        debitos = [l for l in lineas if l.debito_credito == DebitoCreditoChoices.DEBITO]
        creditos = [
            l for l in lineas if l.debito_credito == DebitoCreditoChoices.CREDITO
        ]
        assert sum(l.valor_movimiento for l in debitos) == doc.tot_gran_total
        assert sum(l.valor_movimiento for l in creditos) == doc.tot_gran_total

    def test_sin_parametrizacion_falla_ctbevt_041(self):
        data = _fc_solo_activo_fijo(con_param=False)
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.validar_reglas(data["doc"])
        assert exc.value.code == "CTBEVT_041"
        assert "Parámetros → Tipos activo fijo" in exc.value.message

    def test_fc_af_sin_iva_solo_debito_activo(self):
        data = _fc_solo_activo_fijo(con_iva=False)
        lineas = MotorReglasInventarioV1.generar_lineas(data["doc"])
        ivas = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "activo_fijo"
            and (l.regla_motor or {}).get("subcapa") == "iva_af"
        ]
        activos = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "activo_fijo"
            and (l.regla_motor or {}).get("subcapa") == "activo_fijo"
        ]
        assert ivas == []
        assert len(activos) == 1
        assert activos[0].valor_movimiento == data["base"]

    def test_fc_af_centro_costo_desde_bodega_linea_no_usuario(self):
        """El CC del débito activo debe salir de la bodega de la línea AF, no del usuario."""
        Periodo.objects.get_or_create(
            anio=2026,
            mes=6,
            defaults={"estado": EstadoPeriodoChoices.ABIERTO},
        )
        suf = uuid4().hex[:4]
        centro_linea = CentroDeCostoFactory(activo=True)
        centro_usuario = CentroDeCostoFactory(activo=True)
        bodega_linea = BodegaFactory(
            activo=True,
            prefijo=f"L{suf}"[:5],
            descripcion=f"Bodega linea AF {suf}",
            centro_costo=centro_linea,
        )
        bodega_usuario = BodegaFactory(
            activo=True,
            prefijo=f"U{suf}"[:5],
            descripcion=f"Bodega usuario AF {suf}",
            centro_costo=centro_usuario,
        )
        tipo_doc = TipoDocumentoFactory(
            clase_documento=FC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_af = ReglaDepreciacionActivoFijoFactory(
            codigo=f"CC{suf}"[:8],
            descripcion=f"Activo CC {suf}",
            activo=True,
        )
        cuenta_activo = cuenta_detalle_contabilidad(
            cuenta_contable=f"1529{suf}",
            requiere_centro_costo=True,
        )
        cuenta_iva = cuenta_detalle_contabilidad(cuenta_contable=f"2411{suf}")
        TipoActivoFijoCuentaContableFactory(
            tipo_activo_fijo=tipo_af,
            cuenta_contable_activo=cuenta_activo,
            cuenta_contable_iva=cuenta_iva,
        )
        forma = FormaDePagoFactory(activo=True)
        cuenta_fp = cuenta_detalle_contabilidad(cuenta_contable=f"2206{suf}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=FC,
            cuenta_contable=cuenta_fp,
        )
        user = UserFactory(is_superuser=True, bodega=bodega_usuario)
        tercero = TerceroFactory(activo=True)
        base = Decimal("500000")
        iva = Decimal("95000")
        total = base + iva

        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            forma_de_pago=forma,
            prefijo=bodega_linea.prefijo,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            tot_gran_total=total,
            tot_valor_iva=iva,
            usuario=user,
            anulado=False,
        )
        activo = ActivoFijo.objects.create(
            codigo=f"CC{suf}",
            descripcion=f"Activo CC {suf}",
            regla_depreciacion=tipo_af,
            vida_util=120,
            activo=True,
            created_by=user,
            updated_by=user,
        )
        ActivoFijoDocumento.objects.create(
            documento=doc,
            activo_fijo=activo,
            bodega=bodega_linea,
            cantidad=Decimal("1"),
            valor_unitario=base,
            porcentaje_iva=Decimal("19"),
            valor_iva=iva,
            descuento_porcentaje=Decimal("0"),
            descuento_valor=Decimal("0"),
            descuento_total=Decimal("0"),
            valor_total=total,
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        activos = [
            linea
            for linea in lineas
            if (linea.regla_motor or {}).get("capa") == "activo_fijo"
            and (linea.regla_motor or {}).get("subcapa") == "activo_fijo"
        ]

        assert len(activos) == 1
        assert activos[0].centro_costo_id == centro_linea.id
        assert activos[0].centro_costo_id != centro_usuario.id
