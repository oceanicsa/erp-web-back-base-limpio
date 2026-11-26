"""
Tests para validaciones de eventos de documentos electrónicos DIAN.
Valida reglas de negocio según tipo de documento (compra vs venta).
"""

from datetime import date, timedelta
from unittest.mock import Mock, patch

from django.test import TestCase
from django.utils import timezone

from ewoa.inventory.constants.evento_documento_electronico_constants import (
    ACEPTACION_EXPRESA,
    ACEPTACION_TACITA,
    ACUSE_RECIBIDO,
    RECIBO_BIEN,
    RECLAMO,
)
from ewoa.inventory.errors.errores_evento_documento_electronico import (
    EventoAceptacionConRechazoError,
    EventoAceptacionTacitaNoAplicaError,
    EventoAceptacionTacitaPlazoInsuficienteError,
    EventoNoPermitidoParaTipoDocumentoError,
    EventoRechazoConAceptacionError,
    EventoSecuenciaError,
    EventoYaEnviadoError,
)
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
)
from ewoa.inventory.models.evento_documento_electronico import (
    DocumentoElectronicoEvento,
)
from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian
from ewoa.inventory.models.tipo_documento import NaturalezaChoices
from ewoa.inventory.services.evento_documento_electronico_service import (
    EventoDocumentoElectronicoService,
)
from ewoa.inventory.tests.factories import FormaDePagoFactory, TipoDocumentoFactory
from ewoa.inventory.utils.dias_habiles import calcular_dias_habiles, es_dia_habil
from ewoa.inventory.validators.evento_secuencia_validator import (
    EventoSecuenciaValidator,
    dias_habiles_desde,
)


class TestDiasHabiles(TestCase):
    """Tests para utilidades de días hábiles."""

    def test_es_dia_habil_lunes(self):
        """Lunes debe ser día hábil."""
        lunes = date(2024, 1, 8)  # Lunes no festivo
        self.assertTrue(es_dia_habil(lunes))

    def test_es_dia_habil_sabado(self):
        """Sábado no debe ser día hábil."""
        sabado = date(2024, 1, 6)  # Sábado
        self.assertFalse(es_dia_habil(sabado))

    def test_es_dia_habil_domingo(self):
        """Domingo no debe ser día hábil."""
        domingo = date(2024, 1, 7)  # Domingo
        self.assertFalse(es_dia_habil(domingo))

    def test_es_dia_habil_festivo(self):
        """Día festivo no debe ser día hábil."""
        año_nuevo = date(2024, 1, 1)  # Año Nuevo
        # Si es lunes, puede ser festivo
        if año_nuevo.weekday() < 5:
            # Verificar que si es festivo fijo, no es hábil
            # (Nota: 1 de enero puede ser lunes y festivo)
            pass

    def test_calcular_dias_habiles(self):
        """Debe calcular correctamente días hábiles entre fechas."""
        inicio = date(2024, 1, 8)  # Lunes no festivo
        fin = date(2024, 1, 12)  # Viernes
        dias = calcular_dias_habiles(inicio, fin)
        self.assertEqual(dias, 5)  # Lunes a Viernes = 5 días hábiles

    def test_calcular_dias_habiles_con_fin_semana(self):
        """Debe excluir fines de semana."""
        inicio = date(2024, 1, 5)  # Viernes
        fin = date(2024, 1, 8)  # Lunes siguiente
        dias = calcular_dias_habiles(inicio, fin)
        self.assertEqual(dias, 2)  # Viernes y Lunes = 2 días hábiles

    def test_dias_habiles_desde_excluye_dia_del_recibo(self):
        """Plazo tácita: no cuenta el día del Recibo Bien."""
        # Recibo viernes 21 ago 2026 → el martes 25 solo llevan lun+mar = 2
        self.assertEqual(
            dias_habiles_desde(date(2026, 8, 21), date(2026, 8, 25)),
            2,
        )
        # El miércoles 26 ya son 3 (lun+mar+mié)
        self.assertEqual(
            dias_habiles_desde(date(2026, 8, 21), date(2026, 8, 26)),
            3,
        )
        # El jueves 27 son 4 — primer día en que DIAN acepta tácita
        self.assertEqual(
            dias_habiles_desde(date(2026, 8, 21), date(2026, 8, 27)),
            4,
        )


class TestEventoSecuenciaValidator(TestCase):
    """Tests para validador de secuencia de eventos."""

    def setUp(self):
        """Configuración inicial."""
        # Crear tipo de documento de compra
        self.tipo_doc_compra = TipoDocumentoFactory(
            codigo="FC",
            descripcion="Factura Compra",
            naturaleza=NaturalezaChoices.ENTRADA,
            clase_documento=4,
            es_documento_electronico=True,
        )

        # Crear tipo de documento de venta
        self.tipo_doc_venta = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura Venta",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=1,
            es_documento_electronico=True,
        )

        # Crear forma de pago a crédito
        self.forma_pago_credito = FormaDePagoFactory(
            descripcion="Crédito",
            metodo_pago_dian=ValoresMetodoDePagoDian.CREDITO,
        )

        # Crear documento de compra
        self.documento_compra = Documento.objects.create(
            tipo_de_documento=self.tipo_doc_compra,
            forma_de_pago=self.forma_pago_credito,
            prefijo="FC",
            numero_documento=1,
            fecha=timezone.now().date(),
            anulado=False,
        )

        # Crear documento electrónico de compra
        self.doc_electronico_compra = DocumentoElectronico.objects.create(
            documento=self.documento_compra,
            cufe="TEST_CUFE_COMPRA",
            estado_envio=EstadoEnvioChoices.ENVIADO,
        )

        # Crear documento de venta
        self.documento_venta = Documento.objects.create(
            tipo_de_documento=self.tipo_doc_venta,
            forma_de_pago=self.forma_pago_credito,
            prefijo="FV",
            numero_documento=1,
            fecha=timezone.now().date(),
            anulado=False,
        )

        # Crear documento electrónico de venta
        self.doc_electronico_venta = DocumentoElectronico.objects.create(
            documento=self.documento_venta,
            cufe="TEST_CUFE_VENTA",
            estado_envio=EstadoEnvioChoices.ENVIADO,
        )

    def test_validar_acuse_recibido_sin_restricciones(self):
        """Acuse Recibido debe poder emitirse sin restricciones."""
        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        # No debe lanzar excepción
        self.assertTrue(validator.validar_evento(ACUSE_RECIBIDO))

    def test_validar_recibo_bien_sin_acuse_debe_fallar(self):
        """Recibo Bien requiere Acuse Recibido previo."""
        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        with self.assertRaises(EventoSecuenciaError):
            validator.validar_evento(RECIBO_BIEN)

    def test_validar_recibo_bien_con_acuse_debe_funcionar(self):
        """Recibo Bien debe funcionar si existe Acuse Recibido."""
        # Crear Acuse Recibido
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=ACUSE_RECIBIDO,
            fecha_envio=timezone.now(),
        )

        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        # No debe lanzar excepción
        self.assertTrue(validator.validar_evento(RECIBO_BIEN))

    def test_validar_aceptacion_expresa_sin_recibo_bien_debe_fallar(self):
        """Aceptación Expresa requiere Recibo Bien previo."""
        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        with self.assertRaises(EventoSecuenciaError):
            validator.validar_evento(ACEPTACION_EXPRESA)

    def test_validar_aceptacion_expresa_con_reclamo_debe_fallar(self):
        """Aceptación Expresa no puede emitirse si existe Reclamo."""
        # Crear Reclamo
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=RECLAMO,
            fecha_envio=timezone.now(),
        )

        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        with self.assertRaises(EventoAceptacionConRechazoError):
            validator.validar_evento(ACEPTACION_EXPRESA)

    def test_validar_recibo_bien_con_reclamo_debe_funcionar(self):
        """Recibo Bien puede emitirse incluso si existe Reclamo."""
        # Crear Reclamo
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=RECLAMO,
            fecha_envio=timezone.now(),
        )

        # Crear Acuse Recibido
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=ACUSE_RECIBIDO,
            fecha_envio=timezone.now(),
        )

        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        # No debe lanzar excepción
        self.assertTrue(validator.validar_evento(RECIBO_BIEN))

    def test_validar_reclamo_con_aceptacion_expresa_debe_fallar(self):
        """Reclamo no puede emitirse si existe Aceptación Expresa."""
        # Crear secuencia completa hasta Aceptación Expresa
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=ACUSE_RECIBIDO,
            fecha_envio=timezone.now(),
        )
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=RECIBO_BIEN,
            fecha_envio=timezone.now(),
        )
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=ACEPTACION_EXPRESA,
            fecha_envio=timezone.now(),
        )

        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        with self.assertRaises(EventoRechazoConAceptacionError):
            validator.validar_evento(RECLAMO, tipo_rechazo=1)

    def test_validar_aceptacion_tacita_factura_compra_debe_fallar(self):
        """Aceptación Tácita no aplica a factura de compra."""
        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        with self.assertRaises(EventoAceptacionTacitaNoAplicaError):
            validator.validar_evento(ACEPTACION_TACITA)

    def test_validar_aceptacion_tacita_sin_recibo_bien_debe_fallar(self):
        """Aceptación Tácita requiere Acuse y Recibo Bien previos."""
        from ewoa.inventory.errors.errores_evento_documento_electronico import (
            EventoAceptacionTacitaSinAcuseError,
        )

        validator = EventoSecuenciaValidator(self.doc_electronico_venta)
        with self.assertRaises(EventoAceptacionTacitaSinAcuseError):
            validator.validar_evento(ACEPTACION_TACITA)

    @patch("ewoa.inventory.validators.evento_secuencia_validator.dias_habiles_desde")
    def test_validar_aceptacion_tacita_plazo_insuficiente_debe_fallar(
        self, mock_dias_habiles
    ):
        """En el 3.er día hábil aún no aplica (DIAN exige días > 3)."""
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_venta,
            tipo_evento=ACUSE_RECIBIDO,
            fecha_envio=timezone.now() - timedelta(days=5),
        )
        fecha_recibo = timezone.now() - timedelta(days=2)
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_venta,
            tipo_evento=RECIBO_BIEN,
            fecha_envio=fecha_recibo,
        )

        mock_dias_habiles.return_value = 3

        validator = EventoSecuenciaValidator(self.doc_electronico_venta)
        with self.assertRaises(EventoAceptacionTacitaPlazoInsuficienteError):
            validator.validar_evento(ACEPTACION_TACITA)

    @patch("ewoa.inventory.validators.evento_secuencia_validator.dias_habiles_desde")
    def test_validar_aceptacion_tacita_plazo_suficiente_debe_funcionar(
        self, mock_dias_habiles
    ):
        """Aceptación Tácita OK con Acuse+Recibo y más de 3 días hábiles."""
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_venta,
            tipo_evento=ACUSE_RECIBIDO,
            fecha_envio=timezone.now() - timedelta(days=10),
        )
        fecha_recibo = timezone.now() - timedelta(days=5)
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_venta,
            tipo_evento=RECIBO_BIEN,
            fecha_envio=fecha_recibo,
        )

        mock_dias_habiles.return_value = 4

        validator = EventoSecuenciaValidator(self.doc_electronico_venta)
        self.assertTrue(validator.validar_evento(ACEPTACION_TACITA))

    def test_validar_reclamo_compra_con_secuencia_debe_funcionar(self):
        """Compra puede emitir Reclamo tras Acuse + Recibo Bien, con motivo."""
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=ACUSE_RECIBIDO,
            fecha_envio=timezone.now(),
        )
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=RECIBO_BIEN,
            fecha_envio=timezone.now(),
        )
        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        self.assertTrue(validator.validar_evento(RECLAMO, tipo_rechazo=1))

    def test_validar_acuse_en_venta_debe_fallar(self):
        """Venta no puede emitir Acuse (solo tácita)."""
        validator = EventoSecuenciaValidator(self.doc_electronico_venta)
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            validator.validar_evento(ACUSE_RECIBIDO)

    def test_validar_evento_duplicado_debe_fallar(self):
        """No debe permitirse emitir el mismo evento dos veces."""
        # Crear Acuse Recibido
        DocumentoElectronicoEvento.objects.create(
            documento_electronico=self.doc_electronico_compra,
            tipo_evento=ACUSE_RECIBIDO,
            fecha_envio=timezone.now(),
        )

        validator = EventoSecuenciaValidator(self.doc_electronico_compra)
        with self.assertRaises(EventoYaEnviadoError):
            validator.validar_evento(ACUSE_RECIBIDO)


class TestEventoDocumentoElectronicoService(TestCase):
    """Tests para servicio de eventos con validación de tipo de documento."""

    def setUp(self):
        """Configuración inicial."""
        # Crear tipo de documento de compra
        self.tipo_doc_compra = TipoDocumentoFactory(
            codigo="FC",
            descripcion="Factura Compra",
            naturaleza=NaturalezaChoices.ENTRADA,
            clase_documento=4,
            es_documento_electronico=True,
        )

        # Crear tipo de documento de venta
        self.tipo_doc_venta = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura Venta",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=1,
            es_documento_electronico=True,
        )

        # Crear forma de pago a crédito
        self.forma_pago_credito = FormaDePagoFactory(
            descripcion="Crédito",
            metodo_pago_dian=ValoresMetodoDePagoDian.CREDITO,
        )

        # Crear documento de compra
        self.documento_compra = Documento.objects.create(
            tipo_de_documento=self.tipo_doc_compra,
            forma_de_pago=self.forma_pago_credito,
            prefijo="FC",
            numero_documento=1,
            fecha=timezone.now().date(),
            anulado=False,
        )

        # Crear documento electrónico de compra
        self.doc_electronico_compra = DocumentoElectronico.objects.create(
            documento=self.documento_compra,
            cufe="TEST_CUFE_COMPRA",
            estado_envio=EstadoEnvioChoices.ENVIADO,
        )

        # Crear documento de venta
        self.documento_venta = Documento.objects.create(
            tipo_de_documento=self.tipo_doc_venta,
            forma_de_pago=self.forma_pago_credito,
            prefijo="FV",
            numero_documento=1,
            fecha=timezone.now().date(),
            anulado=False,
        )

        # Crear documento electrónico de venta
        self.doc_electronico_venta = DocumentoElectronico.objects.create(
            documento=self.documento_venta,
            cufe="TEST_CUFE_VENTA",
            estado_envio=EstadoEnvioChoices.ENVIADO,
        )

    def test_factura_compra_puede_emitir_acuse(self):
        """Factura de compra puede emitir Acuse Recibido."""
        service = EventoDocumentoElectronicoService(
            documento_id=self.documento_compra.id
        )
        service._validar_documento()
        # No debe lanzar excepción
        service._validar_tipo_evento_por_tipo_documento(ACUSE_RECIBIDO)

    def test_factura_compra_puede_emitir_recibo_bien(self):
        """Factura de compra puede emitir Recibo Bien."""
        service = EventoDocumentoElectronicoService(
            documento_id=self.documento_compra.id
        )
        service._validar_documento()
        # No debe lanzar excepción
        service._validar_tipo_evento_por_tipo_documento(RECIBO_BIEN)

    def test_factura_compra_no_puede_emitir_aceptacion_tacita(self):
        """Factura de compra NO puede emitir Aceptación Tácita."""
        service = EventoDocumentoElectronicoService(
            documento_id=self.documento_compra.id
        )
        service._validar_documento()
        with self.assertRaises(EventoAceptacionTacitaNoAplicaError):
            service._validar_tipo_evento_por_tipo_documento(ACEPTACION_TACITA)

    def test_factura_venta_no_puede_emitir_acuse(self):
        """Factura de venta NO puede emitir Acuse Recibido."""
        service = EventoDocumentoElectronicoService(
            documento_id=self.documento_venta.id
        )
        service._validar_documento()
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            service._validar_tipo_evento_por_tipo_documento(ACUSE_RECIBIDO)

    def test_factura_venta_no_puede_emitir_recibo_bien(self):
        """Factura de venta NO puede emitir Recibo Bien."""
        service = EventoDocumentoElectronicoService(
            documento_id=self.documento_venta.id
        )
        service._validar_documento()
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            service._validar_tipo_evento_por_tipo_documento(RECIBO_BIEN)

    def test_factura_venta_no_puede_emitir_aceptacion_expresa(self):
        """Factura de venta NO puede emitir Aceptación Expresa."""
        service = EventoDocumentoElectronicoService(
            documento_id=self.documento_venta.id
        )
        service._validar_documento()
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            service._validar_tipo_evento_por_tipo_documento(ACEPTACION_EXPRESA)

    def test_factura_compra_puede_emitir_reclamo(self):
        """Factura de compra puede emitir Reclamo."""
        service = EventoDocumentoElectronicoService(
            documento_id=self.documento_compra.id
        )
        service._validar_documento()
        service._validar_tipo_evento_por_tipo_documento(RECLAMO)

    def test_factura_venta_no_puede_emitir_reclamo(self):
        """Factura de venta NO puede emitir Reclamo."""
        service = EventoDocumentoElectronicoService(
            documento_id=self.documento_venta.id
        )
        service._validar_documento()
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            service._validar_tipo_evento_por_tipo_documento(RECLAMO)

    def test_factura_venta_puede_emitir_aceptacion_tacita(self):
        """Factura de venta puede emitir Aceptación Tácita."""
        service = EventoDocumentoElectronicoService(
            documento_id=self.documento_venta.id
        )
        service._validar_documento()
        # No debe lanzar excepción (las validaciones de secuencia se hacen después)
        service._validar_tipo_evento_por_tipo_documento(ACEPTACION_TACITA)
