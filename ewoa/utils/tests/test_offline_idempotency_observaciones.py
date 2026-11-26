from ewoa.utils.offline_idempotency_observaciones import (
    MENSAJE_DOCUMENTO_OFFLINE,
    observaciones_para_impresion,
)


class TestObservacionesParaImpresion:
    def test_sin_marcador_devuelve_texto_igual(self):
        assert observaciones_para_impresion("PACIENTE: Juan") == "PACIENTE: Juan"

    def test_marcador_inv_order_se_sustituye(self):
        raw = (
            "[INV_OFFLINE_ORDER:0558aa53-5cfd-4c3c-8029-7bfebab1e239] PACIENTE: LIBARDO"
        )
        assert observaciones_para_impresion(raw) == (
            f"{MENSAJE_DOCUMENTO_OFFLINE} PACIENTE: LIBARDO"
        )

    def test_solo_marcador_muestra_mensaje(self):
        raw = "[INV_OFFLINE_ORDER:abc-123]"
        assert observaciones_para_impresion(raw) == MENSAJE_DOCUMENTO_OFFLINE

    def test_marcador_pos_order(self):
        raw = "[POS_OFFLINE_ORDER:key1] Nota"
        assert observaciones_para_impresion(raw) == (
            f"{MENSAJE_DOCUMENTO_OFFLINE} Nota"
        )

    def test_vacio(self):
        assert observaciones_para_impresion(None) == ""
        assert observaciones_para_impresion("") == ""
