"""
Pruebas para número consecutivo sugerido de documentos.
"""

from datetime import date

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.models.tipo_documento import (
    CabReqTipoDocumentoChoices,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
    UserFactory,
)


@pytest.mark.django_db
class TestDocumentoNumeroSugerido:
    def _user_con_permiso_create(self):
        user = UserFactory()
        perm = Permission.objects.get(
            codename="add_documento",
            content_type__app_label="inventory",
            content_type__model="documento",
        )
        user.user_permissions.add(perm)
        return user

    def test_obtener_numero_sugerido_sin_documentos_maestro_cero(self):
        user = self._user_con_permiso_create()
        prefijo = "FV"
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=False,
        )
        bodega = BodegaFactory(prefijo=prefijo)
        TipoDocumentoConsecutivo.objects.create(
            tipo_documento=tipo_doc, bodega=bodega, consecutivo=0
        )

        numero = DocumentoService.obtener_numero_documento_sugerido(
            user, tipo_doc.id, prefijo, date(2024, 1, 1)
        )
        assert numero == 1

    def test_obtener_numero_sugerido_sigue_tabla_no_hueco_bajo(self):
        user = self._user_con_permiso_create()
        prefijo = "FV"
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=False,
        )
        bodega = BodegaFactory(prefijo=prefijo)
        TipoDocumentoConsecutivo.objects.create(
            tipo_documento=tipo_doc, bodega=bodega, consecutivo=2
        )
        DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=prefijo,
            numero_documento=1,
            fecha=date(2024, 1, 1),
        )

        numero = DocumentoService.obtener_numero_documento_sugerido(
            user, tipo_doc.id, prefijo, date(2024, 1, 1)
        )
        assert numero == 3

    def test_obtener_numero_sugerido_ignora_max_outlier_si_tabla_manda(self):
        """Consecutivo 22441 y doc 122442 suelto → 22443 si 22442 ya existe."""
        user = self._user_con_permiso_create()
        prefijo = "01"
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=False,
        )
        bodega = BodegaFactory(prefijo=prefijo)
        TipoDocumentoConsecutivo.objects.create(
            tipo_documento=tipo_doc, bodega=bodega, consecutivo=22441
        )
        for n in (1, 15697, 22442, 122442):
            DocumentoFactory(
                tipo_de_documento=tipo_doc,
                prefijo=prefijo,
                numero_documento=n,
                fecha=date(2024, 1, 1),
            )

        numero = DocumentoService.obtener_numero_documento_sugerido(
            user, tipo_doc.id, prefijo, date(2024, 1, 1)
        )
        assert numero == 22443

    def test_obtener_numero_sugerido_serie_densa_sigue_al_max(self):
        """
        Con 1..5 usados debe sugerir 6 (no volver a 1).
        """
        user = self._user_con_permiso_create()
        prefijo = "01"
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=False,
        )
        BodegaFactory(prefijo=prefijo)
        for n in range(1, 6):
            DocumentoFactory(
                tipo_de_documento=tipo_doc,
                prefijo=prefijo,
                numero_documento=n,
                fecha=date(2024, 1, 1),
            )

        numero = DocumentoService.obtener_numero_documento_sugerido(
            user, tipo_doc.id, prefijo, date(2024, 1, 1)
        )
        assert numero == 6

    def test_obtener_numero_sugerido_electronico_usa_max(self):
        """
        FEP/electrónico: max(consecutivo, documentos) + 1.
        """
        user = self._user_con_permiso_create()
        prefijo = "01"
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=True,
            clase_documento=1,
        )
        bodega = BodegaFactory(prefijo=prefijo)
        TipoDocumentoConsecutivo.objects.create(
            tipo_documento=tipo_doc, bodega=bodega, consecutivo=0
        )
        for n in range(1, 6):
            DocumentoFactory(
                tipo_de_documento=tipo_doc,
                prefijo=prefijo,
                numero_documento=n,
                fecha=date(2024, 1, 1),
            )

        # Sin resolución válida puede fallar validación DIAN; mockear si hace falta.
        from unittest.mock import patch

        with patch(
            "ewoa.inventory.services.consecutivo_services.ConsecutivoService."
            "_validar_resolucion_facturacion",
            return_value=None,
        ):
            numero = DocumentoService.obtener_numero_documento_sugerido(
                user, tipo_doc.id, prefijo, date(2024, 1, 1)
            )
        assert numero == 6

    def test_crear_documento_usa_misma_logica_con_numero_enviado(self):
        user = self._user_con_permiso_create()
        prefijo = "FV"
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=False,
        )
        bodega = BodegaFactory(prefijo=prefijo)
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        TipoDocumentoConsecutivo.objects.create(
            tipo_documento=tipo_doc, bodega=bodega, consecutivo=0
        )

        sugerido = DocumentoService.obtener_numero_documento_sugerido(
            user, tipo_doc.id, prefijo, date(2024, 1, 1)
        )
        assert sugerido == 1

        class MockSerializer:
            def __init__(self, data):
                self.initial_data = data

        tercero = TerceroFactory()
        data = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": prefijo,
            "fecha": date(2024, 1, 1),
            "tercero": tercero.id,
            "numero_documento": sugerido,
        }
        resultado = DocumentoService.crear_documento(user, MockSerializer(data))
        from ewoa.inventory.models.documentos import Documento

        documento = Documento.objects.get(id=resultado["data"]["id"])
        assert documento.numero_documento == sugerido

    def test_obtener_numero_sugerido_maestro_por_encima_del_max(self):
        """
        FCP/migración: maestro 1353 con docs bajos → 1354, no hueco 4.
        """
        user = self._user_con_permiso_create()
        prefijo = "01"
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=False,
        )
        bodega = BodegaFactory(prefijo=prefijo)
        TipoDocumentoConsecutivo.objects.create(
            tipo_documento=tipo_doc, bodega=bodega, consecutivo=1353
        )
        for n in (1, 2, 3, 1353):
            DocumentoFactory(
                tipo_de_documento=tipo_doc,
                prefijo=prefijo,
                numero_documento=n,
                fecha=date(2024, 1, 1),
            )

        numero = DocumentoService.obtener_numero_documento_sugerido(
            user, tipo_doc.id, prefijo, date(2024, 1, 1)
        )
        assert numero == 1354

    def test_obtener_numero_sugerido_maestro_uno_detras_del_max(self):
        """
        Migración: maestro 1352 y doc 1353 → 1354 (no hueco 4).
        """
        user = self._user_con_permiso_create()
        prefijo = "01"
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=False,
        )
        bodega = BodegaFactory(prefijo=prefijo)
        TipoDocumentoConsecutivo.objects.create(
            tipo_documento=tipo_doc, bodega=bodega, consecutivo=1352
        )
        for n in (1, 2, 3, 1353):
            DocumentoFactory(
                tipo_de_documento=tipo_doc,
                prefijo=prefijo,
                numero_documento=n,
                fecha=date(2024, 1, 1),
            )

        numero = DocumentoService.obtener_numero_documento_sugerido(
            user, tipo_doc.id, prefijo, date(2024, 1, 1)
        )
        assert numero == 1354


def test_numero_si_maestro_sin_documentos_migracion():
    from ewoa.inventory.services.documento_numero_sin_resolucion import (
        numero_si_maestro_sin_documentos,
    )

    assert numero_si_maestro_sin_documentos(0, 1121) == 1122
    assert numero_si_maestro_sin_documentos(0, 0) is None
    assert numero_si_maestro_sin_documentos(5, 1121) is None
