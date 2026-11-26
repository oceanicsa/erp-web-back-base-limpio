"""
Tests — preset consumo kits en tipos documento maestros.
"""

# pylint: disable=protected-access

import pytest
from django.db import connection

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.management.commands.poblar_tipos_documento import Command
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.tipo_documento_seed_service import (
    ensure_consumo_kits_tipos_documento,
)
from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService


def _poblar_tipos_documento_en_test():
    """
    Replica poblar_tipos_documento --solo-default sin cerrar la conexión del test.
    """
    with connection.cursor() as cursor:
        Command._apply_seed(cursor)
    ensure_consumo_kits_tipos_documento()


def _reset_preset_kits_fep_rem():
    TipoDocumento.objects.filter(codigo__in=["FEP", "REM"]).update(
        kit_tipo_documento=None,
        kit_generar_consumo=False,
    )
    ensure_consumo_kits_tipos_documento()


@pytest.mark.django_db
def test_poblar_tipos_documento_crea_si_saldos_iniciales_como_aje():
    _poblar_tipos_documento_en_test()
    sinv = TipoDocumento.objects.get(codigo="SINV")
    aje = TipoDocumento.objects.get(codigo="AJE")
    assert sinv.descripcion == "Saldos Iniciales"
    assert sinv.naturaleza == aje.naturaleza
    assert sinv.clase_documento == aje.clase_documento
    assert sinv.afecta_inventario == aje.afecta_inventario
    assert sinv.toma_costo_promedio == aje.toma_costo_promedio


@pytest.mark.django_db
def test_poblar_tipos_documento_crea_conk_y_preset_fv_remision():
    _poblar_tipos_documento_en_test()
    _reset_preset_kits_fep_rem()

    conk = TipoDocumento.objects.get(codigo=TipoDocumentoConstants.CODIGO_CONSUMO_KITS)
    assert conk.descripcion == "Consumo Kits"
    assert conk.clase_documento == TipoDocumentoConstants.CLASE_MOVIMIENTO
    assert conk.naturaleza == TipoDocumentoConstants.NATURALEZA_SALIDA
    assert conk.kit_generar_consumo is False
    assert conk.afecta_inventario is True
    assert conk.requiere_cantidad is True
    assert conk.activo is True

    rem = TipoDocumento.objects.get(codigo="REM")
    assert rem.clase_documento == TipoDocumentoConstants.CLASE_REMISION_VENTA
    assert rem.kit_generar_consumo is True
    assert rem.kit_tipo_documento_id == conk.id

    fep = TipoDocumento.objects.get(codigo="FEP")
    assert fep.clase_documento == TipoDocumentoConstants.CLASE_FACTURA_VENTA
    assert fep.kit_generar_consumo is True
    assert fep.kit_tipo_documento_id == conk.id


@pytest.mark.django_db
def test_poblar_tipos_documento_preset_consumo_kits_idempotente():
    _poblar_tipos_documento_en_test()
    _reset_preset_kits_fep_rem()
    conk_id = TipoDocumento.objects.get(
        codigo=TipoDocumentoConstants.CODIGO_CONSUMO_KITS
    ).id

    _poblar_tipos_documento_en_test()

    fep = TipoDocumento.objects.get(codigo="FEP")
    assert fep.kit_generar_consumo is True
    assert fep.kit_tipo_documento_id == conk_id
    assert (
        TipoDocumento.objects.filter(
            codigo=TipoDocumentoConstants.CODIGO_CONSUMO_KITS
        ).count()
        == 1
    )
    assert TipoDocumento.objects.filter(codigo="REM").count() == 1


@pytest.mark.django_db
def test_poblar_no_reescribe_kit_desactivado_en_fep():
    """
    Si el tenant desactiva kits en FEP dejando el FK a CONK, un re-poblado no debe
    reactivar kit_generar_consumo (solo enlaza cuando FK es NULL).
    """
    _poblar_tipos_documento_en_test()
    _reset_preset_kits_fep_rem()
    fep = TipoDocumento.objects.get(codigo="FEP")
    conk_id = fep.kit_tipo_documento_id
    assert conk_id is not None
    fep.kit_generar_consumo = False
    fep.save(update_fields=["kit_generar_consumo"])

    _poblar_tipos_documento_en_test()

    fep.refresh_from_db()
    assert fep.kit_generar_consumo is False
    assert fep.kit_tipo_documento_id == conk_id


@pytest.mark.django_db
def test_validar_fep_update_con_rem_comparte_conk():
    """
    Validación kit de FEP con REM presente no falla por compartir CONK.
    """
    _poblar_tipos_documento_en_test()
    _reset_preset_kits_fep_rem()
    fep = TipoDocumento.objects.get(codigo="FEP")
    conk = TipoDocumento.objects.get(codigo=TipoDocumentoConstants.CODIGO_CONSUMO_KITS)
    rem = TipoDocumento.objects.get(codigo="REM")
    assert rem.kit_tipo_documento_id == conk.id

    TipoDocumentoService._validar_kit_generar_consumo(
        {
            "naturaleza": fep.naturaleza,
            "kit_generar_consumo": True,
            "kit_tipo_documento": conk.id,
        },
        exclude_id=fep.id,
    )


@pytest.mark.django_db
def test_validar_nueva_fv_puede_compartir_conk_tras_poblar():
    """
    Tras seed, otra FV puede validar kits apuntando al mismo CONK.
    """
    _poblar_tipos_documento_en_test()
    _reset_preset_kits_fep_rem()
    conk = TipoDocumento.objects.get(codigo=TipoDocumentoConstants.CODIGO_CONSUMO_KITS)

    TipoDocumentoService._validar_kit_generar_consumo(
        {
            "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
            "kit_generar_consumo": True,
            "kit_tipo_documento": conk.id,
        }
    )
