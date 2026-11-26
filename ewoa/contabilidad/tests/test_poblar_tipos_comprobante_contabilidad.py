"""Pruebas — management command poblar_tipos_comprobante_contabilidad."""

import pytest
from django.core.management import call_command

from ewoa.contabilidad.constants.tipos_comprobante_contabilidad_defaults import (
    PLANTILLAS_TIPOS_COMPROBANTE_CONTABILIDAD,
)
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante

CATALOGO_ESPERADO = len(PLANTILLAS_TIPOS_COMPROBANTE_CONTABILIDAD)


@pytest.mark.django_db
def test_poblar_tipos_comprobante_contabilidad_crea_catalogo():
    assert TipoComprobante.objects.count() == 0

    call_command("poblar_tipos_comprobante_contabilidad", verbosity=0)

    assert TipoComprobante.objects.count() == CATALOGO_ESPERADO
    nota = TipoComprobante.objects.get(codigo="NC")
    assert nota.descripcion == "Nota Contable"
    assert nota.activo is True

    bancarias = TipoComprobante.objects.get(codigo="NB")
    assert bancarias.descripcion == "Notas Bancarias"

    ri = TipoComprobante.objects.get(codigo="RI")
    assert ri.pos_recibo_ingreso is True
    assert ri.pos_recibo_egreso is False

    re = TipoComprobante.objects.get(codigo="RE")
    assert re.pos_recibo_egreso is True
    assert re.pos_recibo_ingreso is False


@pytest.mark.django_db
def test_poblar_tipos_comprobante_contabilidad_idempotente():
    call_command("poblar_tipos_comprobante_contabilidad", verbosity=0)
    call_command("poblar_tipos_comprobante_contabilidad", verbosity=0)

    assert TipoComprobante.objects.count() == CATALOGO_ESPERADO


@pytest.mark.django_db
def test_poblar_tipos_comprobante_contabilidad_force_actualiza_descripcion():
    TipoComprobante.objects.create(
        codigo="RC",
        descripcion="Reembolsos viejos",
        activo=False,
    )

    call_command(
        "poblar_tipos_comprobante_contabilidad",
        force=True,
        verbosity=0,
    )

    reembolsos = TipoComprobante.objects.get(codigo="RC")
    assert reembolsos.descripcion == "Reembolsos Caja Menor"
    assert reembolsos.activo is True


@pytest.mark.django_db
def test_poblar_tipos_comprobante_agrega_flags_pos_en_catalogo_existente():
    for codigo, desc, clase in (
        ("NC", "Nota Contable", 102),
        ("RI", "Recibo ingreso viejo", 104),
    ):
        TipoComprobante.objects.create(
            codigo=codigo,
            descripcion=desc,
            clase_documento=clase,
            activo=True,
        )

    call_command("poblar_tipos_comprobante_contabilidad", verbosity=0)

    ri = TipoComprobante.objects.get(codigo="RI")
    assert ri.pos_recibo_ingreso is True
    assert TipoComprobante.objects.filter(pos_recibo_ingreso=True).count() == 1


@pytest.mark.django_db
def test_poblar_tipos_comprobante_reutiliza_descripcion_existente_con_force():
    """Empresa con «Nota Contable» creada desde el front con código distinto a NC."""
    TipoComprobante.objects.create(
        codigo="TD01",
        descripcion="Nota Contable",
        clase_documento=102,
        activo=True,
    )

    call_command(
        "poblar_tipos_comprobante_contabilidad",
        force=True,
        verbosity=0,
    )

    nota = TipoComprobante.objects.get(codigo="NC")
    assert nota.descripcion == "Nota Contable"
    assert TipoComprobante.objects.filter(descripcion="Nota Contable").count() == 1
    ri = TipoComprobante.objects.get(codigo="RI")
    assert ri.pos_recibo_ingreso is True
    re = TipoComprobante.objects.get(codigo="RE")
    assert re.pos_recibo_egreso is True
