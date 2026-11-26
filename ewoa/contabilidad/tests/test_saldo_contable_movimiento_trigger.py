"""
Pruebas unitarias — cálculo de saldos contables vía triggers (spec SALDOS CONTABLES).

Casos 1–30 de docs/documento-contabilidad.md (sin verificación/recálculo).
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtDatoRequeridoError
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
)
from ewoa.core.tests.factories import CentroDeCostoFactory
from ewoa.users.tests.factories import UserFactory


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _periodos_abiertos(anio: int, *meses: int):
    for mes in meses:
        PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)


def _cuenta_detalle(**kwargs):
    suffix = kwargs.pop("suffix", uuid4().hex[:4])
    defaults = {
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "cuenta_contable": f"110505{suffix}",
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


def _crear_tercero(*, activo: bool = True) -> Tercero:
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(
            descripcion="Tipo identificación saldo CT"
        )
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"TS{uuid4().hex[:10]}",
        descripcion=f"Tercero saldo CT {uuid4().hex[:8]}",
        activo=activo,
    )


def _obtener_saldo(anio, mes, cuenta, tercero=None, centro=None):
    return SaldoContable.objects.get(
        anio=anio,
        mes=mes,
        cuenta_contable=cuenta,
        tercero=tercero,
        centro_costo=centro,
    )


def _item(doc, cuenta, valor, dc, *, tercero=None, centro=None, numero_item=1):
    return DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        centro_costo=centro,
        valor_movimiento=Decimal(str(valor)),
        debito_credito=dc,
        numero_item=numero_item,
    )


def _grant_add_documentoct(user):
    perm = Permission.objects.get(
        codename="add_documentoct",
        content_type__app_label="contabilidad",
        content_type__model="documentoct",
    )
    user.user_permissions.add(perm)


def _saldo_posterior(anio, mes, cuenta, tercero=None, centro=None):
    SaldoContableFactory(
        anio=anio,
        mes=mes,
        cuenta_contable=cuenta,
        tercero=tercero,
        centro_costo=centro,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )


# --- Adición (casos 1–5, 22, 25, 28) ---


@pytest.mark.django_db
def test_caso_01_adicion_sin_saldo_previo_crea_fila_con_saldo_anterior_cero():
    """Caso 1: llave nueva → saldo_anterior=0 y acumula débito/crédito."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    doc = DocumentoCtFactory(anio=2024, mes=6)
    _item(doc, cuenta, 100, "D")

    saldo = _obtener_saldo(2024, 6, cuenta)
    assert saldo.saldo_anterior == Decimal("0")
    assert saldo.total_debitos == Decimal("100")
    assert saldo.total_creditos == Decimal("0")
    assert saldo.saldo_final == Decimal("100")


@pytest.mark.django_db
def test_caso_02_adicion_con_saldo_previo_existente_suma_en_misma_llave():
    """Caso 2: misma llave en el período → actualiza fila existente."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    SaldoContableFactory(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        saldo_anterior=Decimal("10"),
        total_debitos=Decimal("40"),
        total_creditos=Decimal("5"),
    )
    doc = DocumentoCtFactory(anio=2024, mes=6)
    _item(doc, cuenta, 25, "D", numero_item=1)
    _item(doc, cuenta, 15, "C", numero_item=2)

    saldo = _obtener_saldo(2024, 6, cuenta)
    assert saldo.saldo_anterior == Decimal("10")
    assert saldo.total_debitos == Decimal("65")
    assert saldo.total_creditos == Decimal("20")
    assert saldo.saldo_final == Decimal("55")


@pytest.mark.django_db
def test_caso_03_adicion_movimiento_debito():
    """Caso 3: débito incrementa total_debitos y cascada en posteriores."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2024, 7, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    _item(doc, cuenta, 80, "D")

    saldo = _obtener_saldo(2024, 6, cuenta)
    assert saldo.total_debitos == Decimal("80")
    assert _obtener_saldo(2024, 7, cuenta).saldo_anterior == Decimal("80")


@pytest.mark.django_db
def test_caso_04_adicion_movimiento_credito():
    """Caso 4: crédito incrementa total_creditos y cascada en posteriores."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2024, 7, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    _item(doc, cuenta, 45, "C")

    saldo = _obtener_saldo(2024, 6, cuenta)
    assert saldo.total_creditos == Decimal("45")
    assert saldo.saldo_final == Decimal("-45")
    assert _obtener_saldo(2024, 7, cuenta).saldo_anterior == Decimal("-45")


@pytest.mark.django_db
def test_caso_05_adicion_afecta_saldo_anterior_periodos_posteriores():
    """Caso 5: períodos posteriores existentes ajustan saldo_anterior en cascada."""
    _periodos_abiertos(2024, 6, 7, 8)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2024, 7, cuenta)
    _saldo_posterior(2024, 8, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    _item(doc, cuenta, 200, "D")

    assert _obtener_saldo(2024, 7, cuenta).saldo_anterior == Decimal("200")
    assert _obtener_saldo(2024, 8, cuenta).saldo_anterior == Decimal("200")


@pytest.mark.django_db
def test_caso_22_movimiento_en_periodo_cierre_mes_13():
    """Caso 22: movimiento en mes 13 y propagación al mes 1 del año siguiente."""
    _periodos_abiertos(2024, 12, 13)
    _periodos_abiertos(2025, 1)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2025, 1, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=13)
    _item(doc, cuenta, 300, "D")

    saldo_13 = _obtener_saldo(2024, 13, cuenta)
    assert saldo_13.total_debitos == Decimal("300")
    assert _obtener_saldo(2025, 1, cuenta).saldo_anterior == Decimal("300")


@pytest.mark.django_db
def test_caso_25_trigger_insert_actualiza_cte_saldo_contable():
    """Caso 25: INSERT en ctm_documento_item dispara cálculo de saldos."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    assert SaldoContable.objects.filter(cuenta_contable=cuenta).count() == 0
    doc = DocumentoCtFactory(anio=2024, mes=6)
    _item(doc, cuenta, 1, "D")
    assert SaldoContable.objects.filter(cuenta_contable=cuenta).count() == 1


@pytest.mark.django_db
def test_caso_28_varios_movimientos_misma_llave_mismo_periodo():
    """Caso 28: varios ítems misma llave → suma acumulada sin duplicar."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    doc = DocumentoCtFactory(anio=2024, mes=6)
    _item(doc, cuenta, 100, "D", numero_item=1)
    _item(doc, cuenta, 50, "D", numero_item=2)
    _item(doc, cuenta, 20, "C", numero_item=3)

    saldo = _obtener_saldo(2024, 6, cuenta)
    assert saldo.total_debitos == Decimal("150")
    assert saldo.total_creditos == Decimal("20")
    assert saldo.saldo_final == Decimal("130")


# --- Modificación (casos 7–15, 26) ---


@pytest.mark.django_db
def test_caso_07_modificacion_sin_cambios_relevantes_no_altera_saldos():
    """Caso 7: cambio solo en observaciones → saldos iguales."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 60, "D")
    antes = _obtener_saldo(2024, 6, cuenta)

    item.observaciones = "Solo texto"
    item.save(update_fields=["observaciones", "updated_at"])

    despues = _obtener_saldo(2024, 6, cuenta)
    assert despues.total_debitos == antes.total_debitos
    assert despues.total_creditos == antes.total_creditos
    assert despues.saldo_anterior == antes.saldo_anterior


@pytest.mark.django_db
def test_caso_08_modificacion_valor_debito_ajusta_periodo_y_posteriores():
    """Caso 8: cambio de valor en débito."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2024, 7, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 40, "D")

    item.valor_movimiento = Decimal("90")
    item.save(update_fields=["valor_movimiento", "updated_at"])

    assert _obtener_saldo(2024, 6, cuenta).total_debitos == Decimal("90")
    assert _obtener_saldo(2024, 7, cuenta).saldo_anterior == Decimal("90")


@pytest.mark.django_db
def test_caso_09_modificacion_valor_credito_ajusta_periodo_y_posteriores():
    """Caso 9: cambio de valor en crédito."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2024, 7, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 30, "C")

    item.valor_movimiento = Decimal("55")
    item.save(update_fields=["valor_movimiento", "updated_at"])

    assert _obtener_saldo(2024, 6, cuenta).total_creditos == Decimal("55")
    assert _obtener_saldo(2024, 7, cuenta).saldo_anterior == Decimal("-55")


@pytest.mark.django_db
def test_caso_10_cambio_debito_a_credito():
    """Caso 10: D → C revierte débito y aplica crédito."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2024, 7, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 30, "D")

    item.debito_credito = "C"
    item.save(update_fields=["debito_credito", "updated_at"])

    saldo = _obtener_saldo(2024, 6, cuenta)
    assert saldo.total_debitos == Decimal("0")
    assert saldo.total_creditos == Decimal("30")
    assert _obtener_saldo(2024, 7, cuenta).saldo_anterior == Decimal("-30")


@pytest.mark.django_db
def test_caso_11_cambio_credito_a_debito():
    """Caso 11: C → D revierte crédito y aplica débito."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 25, "C")

    item.debito_credito = "D"
    item.save(update_fields=["debito_credito", "updated_at"])

    saldo = _obtener_saldo(2024, 6, cuenta)
    assert saldo.total_creditos == Decimal("0")
    assert saldo.total_debitos == Decimal("25")


@pytest.mark.django_db
def test_caso_12_cambio_cuenta_contable():
    """Caso 12: mueve impacto entre cuentas."""
    _periodos_abiertos(2024, 6)
    cuenta_a = _cuenta_detalle(suffix="a1")
    cuenta_b = _cuenta_detalle(suffix="b1")
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta_a, 60, "D")

    item.cuenta_contable = cuenta_b
    item.save(update_fields=["cuenta_contable", "updated_at"])

    assert _obtener_saldo(2024, 6, cuenta_a).total_debitos == Decimal("0")
    assert _obtener_saldo(2024, 6, cuenta_b).total_debitos == Decimal("60")


@pytest.mark.django_db
def test_caso_13_cambio_tercero():
    """Caso 13: revierte llave anterior y aplica en nueva llave (tercero)."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    t1 = _crear_tercero()
    t2 = _crear_tercero()
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 70, "D", tercero=t1)

    item.tercero = t2
    item.save(update_fields=["tercero", "updated_at"])

    assert _obtener_saldo(2024, 6, cuenta, tercero=t1).total_debitos == Decimal("0")
    assert _obtener_saldo(2024, 6, cuenta, tercero=t2).total_debitos == Decimal("70")


@pytest.mark.django_db
def test_caso_14_cambio_centro_costo():
    """Caso 14: revierte llave anterior y aplica en nueva llave (centro)."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    c1 = CentroDeCostoFactory(activo=True)
    c2 = CentroDeCostoFactory(activo=True)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 35, "D", centro=c1)

    item.centro_costo = c2
    item.save(update_fields=["centro_costo", "updated_at"])

    assert _obtener_saldo(2024, 6, cuenta, centro=c1).total_debitos == Decimal("0")
    assert _obtener_saldo(2024, 6, cuenta, centro=c2).total_debitos == Decimal("35")


@pytest.mark.django_db
def test_caso_15_cambio_simultaneo_llave_tipo_y_valor():
    """Caso 15: reversión completa del estado anterior y aplicación del nuevo."""
    _periodos_abiertos(2024, 6, 7)
    cuenta_a = _cuenta_detalle(suffix="x1")
    cuenta_b = _cuenta_detalle(suffix="x2")
    _saldo_posterior(2024, 7, cuenta_b)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta_a, 100, "D")

    item.cuenta_contable = cuenta_b
    item.valor_movimiento = Decimal("40")
    item.debito_credito = "C"
    item.save(
        update_fields=[
            "cuenta_contable",
            "valor_movimiento",
            "debito_credito",
            "updated_at",
        ]
    )

    assert _obtener_saldo(2024, 6, cuenta_a).total_debitos == Decimal("0")
    saldo_b = _obtener_saldo(2024, 6, cuenta_b)
    assert saldo_b.total_creditos == Decimal("40")
    assert _obtener_saldo(2024, 7, cuenta_b).saldo_anterior == Decimal("-40")


@pytest.mark.django_db
def test_caso_26_trigger_update_recalcula_saldos():
    """Caso 26: UPDATE dispara recálculo vía trigger."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 10, "D")
    item.valor_movimiento = Decimal("99")
    item.save(update_fields=["valor_movimiento", "updated_at"])
    assert _obtener_saldo(2024, 6, cuenta).total_debitos == Decimal("99")


# --- Eliminación (casos 16–18, 27) ---


@pytest.mark.django_db
def test_caso_16_eliminacion_movimiento_debito():
    """Caso 16: DELETE débito reduce total_debitos y cascada."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2024, 7, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 50, "D")
    item.delete()

    assert _obtener_saldo(2024, 6, cuenta).total_debitos == Decimal("0")
    assert _obtener_saldo(2024, 7, cuenta).saldo_anterior == Decimal("0")


@pytest.mark.django_db
def test_caso_17_eliminacion_movimiento_credito():
    """Caso 17: DELETE crédito reduce total_creditos y cascada."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2024, 7, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 40, "C")
    item.delete()

    assert _obtener_saldo(2024, 6, cuenta).total_creditos == Decimal("0")
    assert _obtener_saldo(2024, 7, cuenta).saldo_anterior == Decimal("0")


@pytest.mark.django_db
def test_caso_18_eliminacion_ultimo_movimiento_deja_saldo_periodo_en_cero():
    """Caso 18: único movimiento de la llave → acumulados en cero."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    _saldo_posterior(2024, 7, cuenta)
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 88, "D")
    item.delete()

    saldo = _obtener_saldo(2024, 6, cuenta)
    assert saldo.total_debitos == Decimal("0")
    assert saldo.total_creditos == Decimal("0")
    assert saldo.saldo_final == saldo.saldo_anterior
    assert _obtener_saldo(2024, 7, cuenta).saldo_anterior == Decimal("0")


@pytest.mark.django_db
def test_caso_27_trigger_delete_revierte_cte_saldo_contable():
    """Caso 27: DELETE dispara reversión en saldos."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    doc = DocumentoCtFactory(anio=2024, mes=6)
    item = _item(doc, cuenta, 5, "D")
    item.delete()
    assert _obtener_saldo(2024, 6, cuenta).total_debitos == Decimal("0")


# --- Cambio de fecha cabecera (casos 19–21, 30) ---


@pytest.mark.django_db
def test_caso_19_cambio_mes_documento_reprocesa_items():
    """Caso 19: cambio de mes revierte período anterior y aplica en el nuevo."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    doc = DocumentoCtFactory(anio=2024, mes=6)
    _item(doc, cuenta, 120, "D")

    doc.mes = 7
    doc.save(update_fields=["mes", "updated_at"])

    assert not SaldoContable.objects.filter(
        anio=2024, mes=6, cuenta_contable=cuenta, total_debitos__gt=0
    ).exists()
    saldo_jul = _obtener_saldo(2024, 7, cuenta)
    assert saldo_jul.total_debitos == Decimal("120")


@pytest.mark.django_db
def test_caso_20_cambio_anio_documento_reprocesa_items():
    """Caso 20: cambio de año mueve saldos al nuevo año."""
    _periodos_abiertos(2024, 6)
    _periodos_abiertos(2025, 6)
    cuenta = _cuenta_detalle()
    doc = DocumentoCtFactory(anio=2024, mes=6)
    _item(doc, cuenta, 150, "D")

    doc.anio = 2025
    doc.save(update_fields=["anio", "updated_at"])

    assert not SaldoContable.objects.filter(
        anio=2024, mes=6, cuenta_contable=cuenta, total_debitos__gt=0
    ).exists()
    assert _obtener_saldo(2025, 6, cuenta).total_debitos == Decimal("150")


@pytest.mark.django_db
def test_caso_21_cambio_solo_dia_no_reprocesa_saldos():
    """Caso 21: mismo año y mes → sin reproceso de saldos."""
    _periodos_abiertos(2024, 6)
    cuenta = _cuenta_detalle()
    doc = DocumentoCtFactory(anio=2024, mes=6, dia=10)
    _item(doc, cuenta, 77, "D")
    antes = _obtener_saldo(2024, 6, cuenta)

    doc.dia = 28
    doc.fecha_texto = "2024-06-28"
    doc.save(update_fields=["dia", "fecha_texto", "updated_at"])

    despues = _obtener_saldo(2024, 6, cuenta)
    assert despues.total_debitos == antes.total_debitos
    assert despues.saldo_anterior == antes.saldo_anterior


@pytest.mark.django_db
def test_caso_30_reproceso_cambio_fecha_equivale_a_crear_en_nuevo_periodo():
    """Caso 30: tras mover documento, saldo = como si ítems nacieran en nuevo período."""
    _periodos_abiertos(2024, 5, 6)
    cuenta_movida = _cuenta_detalle(suffix="m30")
    doc_origen = DocumentoCtFactory(
        anio=2024,
        mes=5,
        prefijo="MV1",
        numero_documento=DocumentoCt.objects.count() + 100,
    )
    _item(doc_origen, cuenta_movida, 100, "D", numero_item=1)
    _item(doc_origen, cuenta_movida, 30, "D", numero_item=2)

    doc_origen.mes = 6
    doc_origen.save(update_fields=["mes", "updated_at"])
    saldo_movido = _obtener_saldo(2024, 6, cuenta_movida)

    cuenta_referencia = _cuenta_detalle(suffix="r30")
    doc_directo = DocumentoCtFactory(
        anio=2024,
        mes=6,
        prefijo="MV2",
        numero_documento=DocumentoCt.objects.count() + 200,
    )
    _item(doc_directo, cuenta_referencia, 100, "D", numero_item=1)
    _item(doc_directo, cuenta_referencia, 30, "D", numero_item=2)
    saldo_referencia = _obtener_saldo(2024, 6, cuenta_referencia)

    assert (
        saldo_movido.total_debitos == saldo_referencia.total_debitos == Decimal("130")
    )
    assert not SaldoContable.objects.filter(
        anio=2024, mes=5, cuenta_contable=cuenta_movida, total_debitos__gt=0
    ).exists()


# --- Validación negocio (casos 23–24): sin ítem → sin saldo ---


@pytest.mark.django_db
def test_caso_23_cuenta_requiere_tercero_falla_antes_de_trigger():
    """Caso 23: sin tercero cuando la cuenta lo exige → no hay saldo."""
    _periodos_abiertos(2024, 6)
    user = UserFactory()
    _grant_add_documentoct(user)
    cuenta = _cuenta_detalle(requiere_nit=True)
    doc = DocumentoCtFactory(anio=2024, mes=6)

    with pytest.raises(DocumentoCtDatoRequeridoError):
        DocumentoCtItemService.adicionar(
            user,
            {
                "documento": doc.id,
                "cuenta_contable": cuenta.id,
                "valor_movimiento": 100,
                "debito_credito": "D",
            },
        )

    assert SaldoContable.objects.filter(cuenta_contable=cuenta).count() == 0


@pytest.mark.django_db
def test_caso_24_cuenta_requiere_centro_falla_antes_de_trigger():
    """Caso 24: sin centro cuando la cuenta lo exige → no hay saldo."""
    _periodos_abiertos(2024, 6)
    user = UserFactory()
    _grant_add_documentoct(user)
    cuenta = _cuenta_detalle(requiere_centro_costo=True)
    doc = DocumentoCtFactory(anio=2024, mes=6)

    with pytest.raises(DocumentoCtDatoRequeridoError):
        DocumentoCtItemService.adicionar(
            user,
            {
                "documento": doc.id,
                "cuenta_contable": cuenta.id,
                "valor_movimiento": 100,
                "debito_credito": "D",
            },
        )

    assert SaldoContable.objects.filter(cuenta_contable=cuenta).count() == 0


# --- Consistencia períodos consecutivos (caso 29) ---


@pytest.mark.django_db
def test_caso_29_movimientos_periodos_consecutivos_saldo_anterior_en_cadena():
    """Caso 29: saldo_anterior de cada mes = cierre del mes inmediatamente anterior."""
    _periodos_abiertos(2024, 6, 7)
    cuenta = _cuenta_detalle()
    doc_jun = DocumentoCtFactory(
        anio=2024,
        mes=6,
        prefijo="C29",
        numero_documento=901,
    )
    _item(doc_jun, cuenta, 100, "D")

    doc_jul = DocumentoCtFactory(
        anio=2024,
        mes=7,
        prefijo="C29",
        numero_documento=902,
    )
    _item(doc_jul, cuenta, 50, "D")

    saldo_jun = _obtener_saldo(2024, 6, cuenta)
    saldo_jul = _obtener_saldo(2024, 7, cuenta)
    assert saldo_jun.saldo_final == Decimal("100")
    assert saldo_jul.saldo_anterior == Decimal("100")
    assert saldo_jul.total_debitos == Decimal("50")
    assert saldo_jul.saldo_final == Decimal("150")
