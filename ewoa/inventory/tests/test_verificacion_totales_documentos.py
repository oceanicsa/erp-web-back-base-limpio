"""
Pruebas unitarias para verificación y recálculo de totales de documentos
"""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.inventory.errors.errores_documento import (
    DocumentoPermissionError,
    DocumentoRequiredFieldError,
    VerificacionTotalesPeriodoCerradoError,
    VerificacionTotalesPeriodoNoExisteError,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)

User = get_user_model()


@pytest.fixture(scope="session", autouse=True)
def instalar_trigger_verificar_totales_en_tests(django_db_setup, django_db_blocker):
    """
    Fixture que instala el procedimiento de verificación de totales antes de ejecutar los tests.
    Se ejecuta una vez por sesión de pruebas.
    """
    with django_db_blocker.unblock():
        from django.core.management import call_command

        try:
            call_command("instalar_trigger_verificar_totales", verbosity=0)
        except Exception:
            # Si falla, no es crítico - puede que ya esté instalado
            pass


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestVerificacionTotalesDocumentos:
    """Pruebas unitarias para verificación y recálculo de totales de documentos"""

    def _run_verificacion(self, user, data):
        """Ejecutar verificación en BD default con empresa simulada."""
        user.empresa = SuscriptorEmpresa(id=1)
        with patch(
            "ewoa.inventory.services.documento_services.get_company_db_name",
            return_value="default",
        ):
            return DocumentoService.verificar_recalcular_totales(user, data)

    def _create_user_with_permissions(self):
        """Crear usuario con permisos"""
        user = User.objects.create_user(
            username="testuser",
            email="test@example.com",
            password="testpass123",
        )

        permissions = Permission.objects.filter(
            codename__in=[
                "change_documento",
                "view_documento",
            ],
            content_type__app_label="inventory",
        )

        user.user_permissions.set(permissions)
        return user

    def _create_user_without_permissions(self):
        """Crear usuario sin permisos"""
        return User.objects.create_user(
            username="testuser_no_perm",
            email="test_no_perm@example.com",
            password="testpass123",
        )

    def _create_documento_con_items(self, periodo, tipo_documento):
        """Crear documento con items y totales calculados"""
        documento = DocumentoFactory(
            tipo_de_documento=tipo_documento,
            estado_edicion=0,  # En edición
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            anio=periodo.anio,
            mes=periodo.mes,
            tot_descuento=Decimal("0"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
            tot_valor_ibua=Decimal("0"),
            tot_valor_icui=Decimal("0"),
            tot_valor_licor=Decimal("0"),
            tot_valor_cigarrillo=Decimal("0"),
            tot_gran_total=Decimal("0"),
            valor_total_bolsas=Decimal("0"),
        )

        bodega = BodegaFactory()
        producto1 = ProductoFactory()
        producto2 = ProductoFactory()

        # Crear items con totales
        DocumentoItemFactory(
            documento=documento,
            bodega=bodega,
            producto=producto1,
            cantidad=Decimal("10"),
            precio_unitario=Decimal("1000"),
            tot_descuento=Decimal("500"),
            tot_valor_iva=Decimal("190"),
            tot_valor_inc=Decimal("80"),
            ibua_valor=Decimal("50"),
            icui_valor=Decimal("30"),
            licor_valor=Decimal("20"),
            cigarrillo_valor=Decimal("10"),
            tot_gran_total=Decimal("1080"),
        )

        DocumentoItemFactory(
            documento=documento,
            bodega=bodega,
            producto=producto2,
            cantidad=Decimal("5"),
            precio_unitario=Decimal("2000"),
            tot_descuento=Decimal("200"),
            tot_valor_iva=Decimal("342"),
            tot_valor_inc=Decimal("144"),
            ibua_valor=Decimal("100"),
            icui_valor=Decimal("60"),
            licor_valor=Decimal("40"),
            cigarrillo_valor=Decimal("20"),
            tot_gran_total=Decimal("2106"),
        )

        # Actualizar totales del documento usando el servicio
        from ewoa.inventory.services.documento_item_services import DocumentoItemService

        DocumentoItemService._actualizar_totales_documento(documento.id)

        # Refrescar documento
        documento.refresh_from_db()

        return documento

    def test_verificar_totales_sin_permisos(self):
        """Prueba que se requiere permiso para verificar totales"""
        user = self._create_user_without_permissions()
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory()

        data = {
            "anio": 2024,
            "mes": 1,
            "tipos_documento": [tipo_doc.id],
            "modo_corregir": False,
        }

        with pytest.raises(DocumentoPermissionError):
            DocumentoService.verificar_recalcular_totales(user, data)

    def test_verificar_totales_periodo_no_existe(self):
        """Prueba que se valida que el período exista"""
        user = self._create_user_with_permissions()
        tipo_doc = TipoDocumentoFactory()

        # Usar un mes válido pero un período que no existe
        data = {
            "anio": 2099,
            "mes": 12,
            "tipos_documento": [tipo_doc.id],
            "modo_corregir": False,
        }

        with pytest.raises(VerificacionTotalesPeriodoNoExisteError):
            self._run_verificacion(user, data)

    def test_verificar_totales_periodo_cerrado(self):
        """Prueba que se valida que el período esté abierto"""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.CERRADO)
        tipo_doc = TipoDocumentoFactory()

        data = {
            "anio": 2024,
            "mes": 1,
            "tipos_documento": [tipo_doc.id],
            "modo_corregir": False,
        }

        with pytest.raises(VerificacionTotalesPeriodoCerradoError):
            self._run_verificacion(user, data)

    def test_verificar_totales_campos_requeridos(self):
        """Prueba validación de campos requeridos"""
        user = self._create_user_with_permissions()

        # Sin anio
        data = {"mes": 1, "tipos_documento": [1], "modo_corregir": False}
        with pytest.raises(DocumentoRequiredFieldError):
            DocumentoService.verificar_recalcular_totales(user, data)

        # Sin mes
        data = {"anio": 2024, "tipos_documento": [1], "modo_corregir": False}
        with pytest.raises(DocumentoRequiredFieldError):
            DocumentoService.verificar_recalcular_totales(user, data)

        # Sin tipos_documento
        data = {"anio": 2024, "mes": 1, "modo_corregir": False}
        with pytest.raises(DocumentoRequiredFieldError):
            DocumentoService.verificar_recalcular_totales(user, data)

    def test_verificar_totales_solo_verificar(self):
        """Prueba verificación sin corregir (modo_corregir=False)"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory()

        # Crear documento con items
        documento = self._create_documento_con_items(periodo, tipo_doc)

        # Corromper totales manualmente
        documento.tot_descuento = Decimal("9999")
        documento.tot_valor_iva = Decimal("9999")
        documento.save()

        data = {
            "anio": 2024,
            "mes": 1,
            "tipos_documento": [tipo_doc.id],
            "modo_corregir": False,
        }

        result = self._run_verificacion(user, data)

        assert result["message"] == "Verificación de totales realizada"
        assert result["data"][0]["documentos_revisados"] == 1
        # En modo solo verificación, el servicio reporta documentos con diferencias detectadas.
        assert result["data"][0]["documentos_corregidos"] == 1

        # Verificar que los totales siguen corruptos
        documento.refresh_from_db()
        assert documento.tot_descuento == Decimal("9999")

    def test_verificar_totales_verificar_y_corregir(self):
        """Prueba verificación y corrección (modo_corregir=True)"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory()

        # Crear documento con items
        documento = self._create_documento_con_items(periodo, tipo_doc)

        # Guardar totales correctos antes de corromper
        tot_descuento_correcto = documento.tot_descuento
        tot_valor_iva_correcto = documento.tot_valor_iva
        tot_gran_total_correcto = documento.tot_gran_total

        # Corromper totales manualmente
        documento.tot_descuento = Decimal("9999")
        documento.tot_valor_iva = Decimal("9999")
        documento.tot_gran_total = Decimal("9999")
        documento.save()

        data = {
            "anio": 2024,
            "mes": 1,
            "tipos_documento": [tipo_doc.id],
            "modo_corregir": True,
        }

        result = self._run_verificacion(user, data)

        assert result["message"] == "Verificación de totales realizada"
        assert result["data"][0]["documentos_revisados"] == 1
        assert result["data"][0]["documentos_corregidos"] == 1

        # Verificar que los totales fueron corregidos
        documento.refresh_from_db()
        assert documento.tot_descuento == tot_descuento_correcto
        assert documento.tot_valor_iva == tot_valor_iva_correcto
        assert documento.tot_gran_total == tot_gran_total_correcto

    def test_verificar_totales_con_bolsas(self):
        """Prueba que tot_gran_total incluye valor_total_bolsas"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory()

        # Crear documento con items
        documento = self._create_documento_con_items(periodo, tipo_doc)

        # Agregar valor de bolsas
        documento.valor_total_bolsas = Decimal("5000")
        documento.save()

        # Calcular tot_gran_total esperado
        tot_gran_total_items = sum(
            item.tot_gran_total for item in documento.documentos_items.all()
        )
        tot_gran_total_esperado = tot_gran_total_items + Decimal("5000")

        # Corromper tot_gran_total
        documento.tot_gran_total = Decimal("9999")
        documento.save()

        data = {
            "anio": 2024,
            "mes": 1,
            "tipos_documento": [tipo_doc.id],
            "modo_corregir": True,
        }

        result = self._run_verificacion(user, data)

        assert result["data"][0]["documentos_corregidos"] == 1

        # Verificar que tot_gran_total incluye bolsas
        documento.refresh_from_db()
        assert abs(documento.tot_gran_total - tot_gran_total_esperado) < Decimal("0.01")

    def test_verificar_totales_con_flete(self):
        """Prueba que tot_gran_total incluye valor_flete"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory()

        documento = self._create_documento_con_items(periodo, tipo_doc)
        documento.valor_flete = Decimal("3500")
        documento.save()

        tot_gran_total_items = sum(
            item.tot_gran_total for item in documento.documentos_items.all()
        )
        tot_gran_total_esperado = tot_gran_total_items + Decimal("3500")

        documento.tot_gran_total = Decimal("9999")
        documento.save()

        data = {
            "anio": 2024,
            "mes": 1,
            "tipos_documento": [tipo_doc.id],
            "modo_corregir": True,
        }

        result = self._run_verificacion(user, data)
        assert result["data"][0]["documentos_corregidos"] == 1

        documento.refresh_from_db()
        assert abs(documento.tot_gran_total - tot_gran_total_esperado) < Decimal("0.01")

    def test_verificar_totales_multiple_documentos(self):
        """Prueba verificación con múltiples documentos"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory()

        # Crear múltiples documentos
        doc1 = self._create_documento_con_items(periodo, tipo_doc)
        self._create_documento_con_items(periodo, tipo_doc)

        # Corromper solo el primero
        doc1.tot_descuento = Decimal("9999")
        doc1.save()

        data = {
            "anio": 2024,
            "mes": 1,
            "tipos_documento": [tipo_doc.id],
            "modo_corregir": True,
        }

        result = self._run_verificacion(user, data)

        assert result["data"][0]["documentos_revisados"] == 2
        assert result["data"][0]["documentos_corregidos"] == 1

    def test_verificar_totales_solo_tipos_especificados(self):
        """Prueba que solo se revisan los tipos de documento especificados"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc1 = TipoDocumentoFactory()
        tipo_doc2 = TipoDocumentoFactory()

        # Crear documentos de diferentes tipos
        self._create_documento_con_items(periodo, tipo_doc1)
        self._create_documento_con_items(periodo, tipo_doc2)

        data = {
            "anio": 2024,
            "mes": 1,
            "tipos_documento": [tipo_doc1.id],  # Solo tipo 1
            "modo_corregir": False,
        }

        result = self._run_verificacion(user, data)

        # Solo debe revisar el documento del tipo especificado
        assert result["data"][0]["documentos_revisados"] == 1

    def test_verificar_totales_documentos_anulados_excluidos(self):
        """Prueba que los documentos anulados no se revisan"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory()

        # Crear documento normal
        self._create_documento_con_items(periodo, tipo_doc)

        # Crear documento anulado
        doc2 = self._create_documento_con_items(periodo, tipo_doc)
        doc2.anulado = True
        doc2.save()

        data = {
            "anio": 2024,
            "mes": 1,
            "tipos_documento": [tipo_doc.id],
            "modo_corregir": False,
        }

        result = self._run_verificacion(user, data)

        # Solo debe revisar el documento no anulado
        assert result["data"][0]["documentos_revisados"] == 1
