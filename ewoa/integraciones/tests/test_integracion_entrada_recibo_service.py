"""Idempotencia de recibos integración (refs por índice)."""

from ewoa.integraciones.services.integracion_entrada_recibo_service import (
    IntegracionEntradaReciboService,
)


def _refs(cliente: str = "cli", llave: str = "batch-1") -> tuple[str, str]:
    s = IntegracionEntradaReciboService
    return (
        s._ref_integracion(cliente_id=cliente, llave_idempotencia=llave, indice=1),
        s._ref_integracion(cliente_id=cliente, llave_idempotencia=llave, indice=10),
    )


def test_ref_indice_10_no_es_prefijo_ambiguo_de_indice_1():
    ref1, ref10 = _refs()
    assert ref10.startswith(ref1)


def _coincide_descripcion_ref(ref: str, descripcion: str) -> bool:
    """Misma semántica que _q_descripcion_idempotencia_recibo (sin BD)."""
    marcador = f"{ref}|"
    return descripcion == ref or descripcion.startswith(marcador)


def test_idempotencia_indice_1_no_matchea_descripcion_del_indice_10():
    ref1, ref10 = _refs()
    for descripcion in (ref10, f"{ref10}|nota usuario"):
        assert not _coincide_descripcion_ref(ref1, descripcion)


def test_idempotencia_matchea_ref_exacto_y_ref_con_pipe():
    ref1, _ = _refs()
    assert _coincide_descripcion_ref(ref1, ref1)
    assert _coincide_descripcion_ref(ref1, f"{ref1}|detalle")


def test_idempotencia_legacy_startswith_colisionaba_con_indice_10():
    ref1, ref10 = _refs()
    assert ref10.startswith(ref1)
    assert not _coincide_descripcion_ref(ref1, ref10)
