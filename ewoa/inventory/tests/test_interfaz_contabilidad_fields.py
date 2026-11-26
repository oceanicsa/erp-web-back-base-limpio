"""Pruebas HU-CTB-002 F1 — campos interfaz contabilidad en inventario."""

import pytest
from django.core.exceptions import ValidationError

from ewoa.inventory.errors.errores_tipo_documento import TipoDocumentoValidationError
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.models.tipo_documento import ModoInterfazContabilidadChoices
from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestModoInterfazContabilidadTipoDocumento:
    def test_default_sin_interfaz(self):
        tipo = TipoDocumentoFactory()
        assert (
            tipo.modo_interfaz_contabilidad
            == ModoInterfazContabilidadChoices.SIN_INTERFAZ
        )

    def test_acepta_choices_validos(self):
        for choice in ModoInterfazContabilidadChoices:
            tipo = TipoDocumentoFactory(modo_interfaz_contabilidad=choice.value)
            assert tipo.modo_interfaz_contabilidad == choice.value

    def test_rechaza_valor_fuera_de_choices_en_modelo(self):
        tipo = TipoDocumentoFactory.build(modo_interfaz_contabilidad=9)
        with pytest.raises(ValidationError):
            tipo.full_clean()


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestEstadoInterfazContabilidadDocumento:
    def test_default_sin_interfazar(self):
        doc = DocumentoFactory()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )

    def test_acepta_en_proceso_y_interfazado(self):
        for valor in (
            EstadoInterfazContabilidadChoices.EN_PROCESO,
            EstadoInterfazContabilidadChoices.INTERFAZADO,
            EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD,
        ):
            doc = DocumentoFactory(estado_interfaz_contabilidad=valor)
            assert doc.estado_interfaz_contabilidad == valor


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestValidacionModoInterfazContabilidadService:
    def test_permite_valores_validos(self):
        for modo in (0, 1):
            TipoDocumentoService._validar_modo_interfaz_contabilidad(
                {"modo_interfaz_contabilidad": modo}
            )

    def test_rechaza_valor_invalido(self):
        with pytest.raises(TipoDocumentoValidationError) as exc:
            TipoDocumentoService._validar_modo_interfaz_contabilidad(
                {"modo_interfaz_contabilidad": 2}
            )
        assert exc.value.detail["errors"][0]["code"] == "TIPDINV_024"
        assert exc.value.detail["errors"][0]["field"] == "modo_interfaz_contabilidad"
