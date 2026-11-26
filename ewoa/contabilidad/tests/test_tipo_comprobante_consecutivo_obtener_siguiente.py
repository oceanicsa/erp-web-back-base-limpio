import pytest
from django.db import IntegrityError, transaction

from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.services.tipo_comprobante_consecutivo_service import (
    TipoComprobanteConsecutivoService,
)
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory


@pytest.mark.django_db
class TestObtenerSiguienteConsecutivoEIncrementar:
    def test_sin_registro_previo_asigna_uno(self):
        tipo = TipoComprobanteFactory(activo=True)
        bodega = BodegaFactory()

        with transaction.atomic():
            numero = TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
                tipo, bodega
            )

        assert numero == 1
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 2

    def test_sin_registro_con_docs_existentes_no_reutiliza(self):
        tipo = TipoComprobanteFactory(activo=True)
        bodega = BodegaFactory(prefijo="NP")
        DocumentoCtFactory(
            tipo_comprobante=tipo, prefijo=bodega.prefijo, numero_documento=1
        )
        DocumentoCtFactory(
            tipo_comprobante=tipo, prefijo=bodega.prefijo, numero_documento=2
        )

        with transaction.atomic():
            numero = TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
                tipo, bodega
            )

        assert numero == 3
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 4

    def test_registro_atrasado_salta_docs_existentes(self):
        tipo = TipoComprobanteFactory(activo=True)
        bodega = BodegaFactory(prefijo="NQ")
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo, bodega=bodega, consecutivo=1
        )
        DocumentoCtFactory(
            tipo_comprobante=tipo, prefijo=bodega.prefijo, numero_documento=7
        )

        with transaction.atomic():
            numero = TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
                tipo, bodega
            )

        assert numero == 8
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 9

    def test_registro_legacy_en_cero_asigna_uno(self):
        tipo = TipoComprobanteFactory(activo=True)
        bodega = BodegaFactory()
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo, bodega=bodega, consecutivo=0
        )

        with transaction.atomic():
            numero = TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
                tipo, bodega
            )

        assert numero == 1
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 2

    def test_con_registro_previo_asigna_siguiente(self):
        tipo = TipoComprobanteFactory(activo=True)
        bodega = BodegaFactory()
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo, bodega=bodega, consecutivo=5
        )

        with transaction.atomic():
            numero = TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
                tipo, bodega
            )

        assert numero == 5
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 6

    def test_numero_manual_actualiza_consecutivo_si_es_mayor(self):
        tipo = TipoComprobanteFactory(activo=True)
        bodega = BodegaFactory()
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo, bodega=bodega, consecutivo=3
        )

        with transaction.atomic():
            numero = TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
                tipo, bodega, numero_solicitado=10
            )

        assert numero == 10
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 11

    def test_numero_manual_no_reduce_consecutivo_existente(self):
        tipo = TipoComprobanteFactory(activo=True)
        bodega = BodegaFactory()
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo, bodega=bodega, consecutivo=20
        )

        with transaction.atomic():
            numero = TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
                tipo, bodega, numero_solicitado=5
            )

        assert numero == 5
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 20

    def test_numero_manual_rechaza_si_ya_existe_documento(self):
        from ewoa.contabilidad.errors.errores_documento_ct import (
            DocumentoCtExistenteError,
        )

        tipo = TipoComprobanteFactory(activo=True)
        bodega = BodegaFactory(prefijo="NM")
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo, bodega=bodega, consecutivo=3
        )
        DocumentoCtFactory(
            tipo_comprobante=tipo, prefijo=bodega.prefijo, numero_documento=10
        )

        with transaction.atomic():
            with pytest.raises(DocumentoCtExistenteError):
                TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
                    tipo, bodega, numero_solicitado=10
                )

        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 3

    def test_create_concurrente_reintenta_tras_integrity_error(self, monkeypatch):
        """Si el create choca (carrera), reintenta y reserva sobre la fila existente."""
        tipo = TipoComprobanteFactory(activo=True)
        bodega = BodegaFactory()
        # Fila que “ganó” la carrera (otra transacción).
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo, bodega=bodega, consecutivo=2
        )

        calls = {"n": 0}
        real_reservar = (
            TipoComprobanteConsecutivoService._reservar_siguiente_consecutivo
        )

        def reservar_con_carrera(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise IntegrityError("uq_ctp_tipo_comprobante_consecutivo_tipo_bodega")
            return real_reservar(*args, **kwargs)

        monkeypatch.setattr(
            TipoComprobanteConsecutivoService,
            "_reservar_siguiente_consecutivo",
            staticmethod(reservar_con_carrera),
        )

        with transaction.atomic():
            numero = TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
                tipo, bodega
            )

        assert calls["n"] == 2
        assert numero == 2
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 3
