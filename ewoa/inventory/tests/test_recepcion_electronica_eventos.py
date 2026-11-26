"""
Pruebas exhaustivas de recepción electrónica DIAN (eventos).

Cubre:
- Combos (cadenas): Acuse+Recibo+Expresa / Acuse+Recibo+Reclamo
- Secuencia 1 → 3 → (4 | 2)
- Venta solo tácita; compra sin tácita
- Otros documentos bloqueados
- Consulta solo FV
- Motivo obligatorio en reclamo
"""

from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.utils import timezone

from ewoa.inventory.constants.evento_documento_electronico_constants import (
    ACEPTACION_EXPRESA,
    ACEPTACION_TACITA,
    ACUSE_RECIBIDO,
    RECIBO_BIEN,
    RECLAMO,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_evento_documento_electronico import (
    EventoAceptacionConRechazoError,
    EventoAceptacionTacitaNoAplicaError,
    EventoAceptacionTacitaPlazoInsuficienteError,
    EventoAceptacionTacitaSinAcuseError,
    EventoNoPermitidoParaTipoDocumentoError,
    EventoRechazoConAceptacionError,
    EventoRechazoSinTipoError,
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
from ewoa.inventory.services.consulta_eventos_cufe_service import (
    ConsultaEventosCufeError,
    ConsultaEventosCufeService,
)
from ewoa.inventory.services.evento_documento_electronico_service import (
    EventoDocumentoElectronicoService,
)
from ewoa.inventory.tests.factories import FormaDePagoFactory, TipoDocumentoFactory
from ewoa.inventory.validators.evento_secuencia_validator import (
    EventoSecuenciaValidator,
)


def _crear_doc(*, tipo_doc, forma_pago, prefijo, numero, cufe):
    documento = Documento.objects.create(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma_pago,
        prefijo=prefijo,
        numero_documento=numero,
        fecha=timezone.now().date(),
        anulado=False,
    )
    doc_elec = DocumentoElectronico.objects.create(
        documento=documento,
        cufe=cufe,
        estado_envio=EstadoEnvioChoices.ENVIADO,
    )
    return documento, doc_elec


def _registrar(doc_elec, tipo, *, dias_atras=0):
    DocumentoElectronicoEvento.objects.create(
        documento_electronico=doc_elec,
        tipo_evento=tipo,
        fecha_envio=timezone.now() - timedelta(days=dias_atras),
    )


class _BaseEventosTestCase(TestCase):
    def setUp(self):
        self.tipo_compra = TipoDocumentoFactory(
            codigo="FC",
            descripcion="Factura Compra",
            naturaleza=NaturalezaChoices.ENTRADA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            es_documento_electronico=True,
        )
        self.tipo_venta = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura Venta",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_documento_electronico=True,
        )
        self.tipo_nc = TipoDocumentoFactory(
            codigo="NC",
            descripcion="Nota Crédito Venta",
            naturaleza=NaturalezaChoices.ENTRADA,
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            es_documento_electronico=True,
        )
        self.tipo_ds = TipoDocumentoFactory(
            codigo="DS",
            descripcion="Doc Soporte",
            naturaleza=NaturalezaChoices.ENTRADA,
            clase_documento=TipoDocumentoConstants.CLASE_DOC_SOPORTE,
            es_documento_electronico=True,
        )
        self.forma_credito = FormaDePagoFactory(
            descripcion="Crédito",
            metodo_pago_dian=ValoresMetodoDePagoDian.CREDITO,
        )
        self.forma_contado = FormaDePagoFactory(
            descripcion="Efectivo",
            metodo_pago_dian=ValoresMetodoDePagoDian.CONTADO,
        )

        self.doc_compra, self.elec_compra = _crear_doc(
            tipo_doc=self.tipo_compra,
            forma_pago=self.forma_credito,
            prefijo="FC",
            numero=100,
            cufe="CUFE_COMPRA",
        )
        self.doc_venta, self.elec_venta = _crear_doc(
            tipo_doc=self.tipo_venta,
            forma_pago=self.forma_credito,
            prefijo="FV",
            numero=200,
            cufe="CUFE_VENTA",
        )
        self.doc_nc, self.elec_nc = _crear_doc(
            tipo_doc=self.tipo_nc,
            forma_pago=self.forma_credito,
            prefijo="NC",
            numero=300,
            cufe="CUFE_NC",
        )
        self.doc_ds, self.elec_ds = _crear_doc(
            tipo_doc=self.tipo_ds,
            forma_pago=self.forma_credito,
            prefijo="DS",
            numero=400,
            cufe="CUFE_DS",
        )


class TestComboCadenasCompra(_BaseEventosTestCase):
    """
    Si el front manda el combo completo, se ejecutan TODOS en orden
    (no solo el último). El back valida la cadena y deja el resto en eventos_siguientes.
    """

    def test_validar_cadena_acuse_recibo_expresa_ok(self):
        v = EventoSecuenciaValidator(self.elec_compra)
        self.assertTrue(
            v.validar_cadena(
                [
                    {"tipo": ACUSE_RECIBIDO},
                    {"tipo": RECIBO_BIEN},
                    {"tipo": ACEPTACION_EXPRESA},
                ]
            )
        )

    def test_validar_cadena_acuse_recibo_reclamo_ok(self):
        v = EventoSecuenciaValidator(self.elec_compra)
        self.assertTrue(
            v.validar_cadena(
                [
                    {"tipo": ACUSE_RECIBIDO},
                    {"tipo": RECIBO_BIEN},
                    {"tipo": RECLAMO, "tipo_rechazo": 1},
                ]
            )
        )

    def test_validar_cadena_reclamo_sin_motivo_falla(self):
        v = EventoSecuenciaValidator(self.elec_compra)
        with self.assertRaises(EventoRechazoSinTipoError):
            v.validar_cadena(
                [
                    {"tipo": ACUSE_RECIBIDO},
                    {"tipo": RECIBO_BIEN},
                    {"tipo": RECLAMO},
                ]
            )

    def test_validar_cadena_expresa_sin_previos_en_lista_falla(self):
        """Solo Expresa sin Acuse/Recibo (y sin ellos en BD) debe fallar."""
        v = EventoSecuenciaValidator(self.elec_compra)
        with self.assertRaises(EventoSecuenciaError):
            v.validar_cadena([{"tipo": ACEPTACION_EXPRESA}])

    def test_validar_cadena_solo_expresa_si_ya_hay_acuse_y_recibo(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        v = EventoSecuenciaValidator(self.elec_compra)
        self.assertTrue(v.validar_cadena([{"tipo": ACEPTACION_EXPRESA}]))

    def test_validar_cadena_parcial_recibo_expresa_si_hay_acuse(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        v = EventoSecuenciaValidator(self.elec_compra)
        self.assertTrue(
            v.validar_cadena(
                [
                    {"tipo": RECIBO_BIEN},
                    {"tipo": ACEPTACION_EXPRESA},
                ]
            )
        )

    @patch.object(EventoDocumentoElectronicoService, "_enviar_eventos_impl")
    def test_servicio_recibe_combo_completo(self, mock_impl):
        """Documenta el contrato: el front manda la lista completa del combo."""
        mock_impl.return_value = {
            "enviados": [{"tipo": ACUSE_RECIBIDO}],
            "errores": [],
            "data": {},
        }
        service = EventoDocumentoElectronicoService(self.doc_compra.id)
        combo = [
            {"tipo": ACUSE_RECIBIDO},
            {"tipo": RECIBO_BIEN},
            {"tipo": ACEPTACION_EXPRESA},
        ]
        # Pasamos por _enviar_eventos_impl real vía mock later — aquí verificamos
        # que validar_cadena acepta el mismo payload que arma el front.
        EventoSecuenciaValidator(self.elec_compra).validar_cadena(combo)

    @patch(
        "ewoa.inventory.services.evento_documento_electronico_service.FaclatamService"
    )
    def test_enviar_combo_encola_primero_y_deja_siguientes(self, mock_faclatam_cls):
        """
        Combo Acuse+Recibo+Expresa → SQS solo el Acuse; Recibo y Expresa en
        eventos_siguientes (se ejecutan tras cada callback exitoso).
        """
        mock_svc = MagicMock()
        mock_svc.enviar_peticion.return_value = {"id": 99}
        mock_faclatam_cls.return_value = mock_svc

        service = EventoDocumentoElectronicoService(self.doc_compra.id)
        result = service.enviar_eventos(
            [
                {"tipo": ACUSE_RECIBIDO},
                {"tipo": RECIBO_BIEN},
                {"tipo": ACEPTACION_EXPRESA},
            ]
        )

        self.assertEqual(len(result["errores"]), 0)
        self.assertEqual(len(result["enviados"]), 1)
        self.assertEqual(result["enviados"][0]["tipo"], ACUSE_RECIBIDO)

        kwargs = mock_svc.enviar_peticion.call_args.kwargs
        self.assertEqual(kwargs["payload"]["event_id"], ACUSE_RECIBIDO)
        self.assertEqual(
            kwargs["eventos_siguientes"],
            [
                {"tipo": RECIBO_BIEN, "tipo_rechazo": None},
                {"tipo": ACEPTACION_EXPRESA, "tipo_rechazo": None},
            ],
        )

    @patch(
        "ewoa.inventory.services.evento_documento_electronico_service.FaclatamService"
    )
    def test_enviar_combo_reclamo_incluye_motivo_en_siguientes(self, mock_faclatam_cls):
        mock_svc = MagicMock()
        mock_svc.enviar_peticion.return_value = {"id": 100}
        mock_faclatam_cls.return_value = mock_svc

        service = EventoDocumentoElectronicoService(self.doc_compra.id)
        result = service.enviar_eventos(
            [
                {"tipo": ACUSE_RECIBIDO},
                {"tipo": RECIBO_BIEN},
                {"tipo": RECLAMO, "tipo_rechazo": 2},
            ]
        )
        self.assertEqual(len(result["errores"]), 0)
        siguientes = mock_svc.enviar_peticion.call_args.kwargs["eventos_siguientes"]
        self.assertEqual(
            siguientes[-1],
            {"tipo": RECLAMO, "tipo_rechazo": 2},
        )

    @patch(
        "ewoa.inventory.services.evento_documento_electronico_service.FaclatamService"
    )
    def test_enviar_solo_expresa_cuando_previos_ya_existen(self, mock_faclatam_cls):
        """Si ya hay Acuse+Recibo, el combo restante es solo Expresa → solo se encola Expresa."""
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        mock_svc = MagicMock()
        mock_svc.enviar_peticion.return_value = {"id": 101}
        mock_faclatam_cls.return_value = mock_svc

        service = EventoDocumentoElectronicoService(self.doc_compra.id)
        result = service.enviar_eventos([{"tipo": ACEPTACION_EXPRESA}])

        self.assertEqual(len(result["errores"]), 0)
        kwargs = mock_svc.enviar_peticion.call_args.kwargs
        self.assertEqual(kwargs["payload"]["event_id"], ACEPTACION_EXPRESA)
        self.assertIsNone(kwargs["eventos_siguientes"])

    def test_filtrar_omite_ya_enviados_deja_expresa(self):
        """
        Caso: primero se mandó Acuse+Recibo; luego el front reenvía el combo
        Acuse+Recibo+Expresa → solo queda Expresa pendiente.
        """
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        v = EventoSecuenciaValidator(self.elec_compra)
        pendientes = v.filtrar_eventos_pendientes(
            [
                {"tipo": ACUSE_RECIBIDO},
                {"tipo": RECIBO_BIEN},
                {"tipo": ACEPTACION_EXPRESA},
            ]
        )
        self.assertEqual(
            pendientes, [{"tipo": ACEPTACION_EXPRESA, "tipo_rechazo": None}]
        )
        self.assertTrue(v.validar_cadena(pendientes))

    @patch(
        "ewoa.inventory.services.evento_documento_electronico_service.FaclatamService"
    )
    def test_reenvio_combo_completo_solo_encola_expresa(self, mock_faclatam_cls):
        """
        Ya en DIAN: Acuse + Recibo.
        Payload (combo completo): Acuse + Recibo + Expresa.
        Resultado: solo se encola Expresa a Faclatam (no se reenvían los dos primeros).
        """
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        mock_svc = MagicMock()
        mock_svc.enviar_peticion.return_value = {"id": 202}
        mock_faclatam_cls.return_value = mock_svc

        result = EventoDocumentoElectronicoService(self.doc_compra.id).enviar_eventos(
            [
                {"tipo": ACUSE_RECIBIDO},
                {"tipo": RECIBO_BIEN},
                {"tipo": ACEPTACION_EXPRESA},
            ]
        )
        self.assertEqual(len(result["errores"]), 0)
        kwargs = mock_svc.enviar_peticion.call_args.kwargs
        self.assertEqual(kwargs["payload"]["event_id"], ACEPTACION_EXPRESA)
        self.assertIsNone(kwargs["eventos_siguientes"])

    @patch(
        "ewoa.inventory.services.evento_documento_electronico_service.FaclatamService"
    )
    def test_reenvio_combo_todo_ya_enviado_no_llama_faclatam(self, mock_faclatam_cls):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        _registrar(self.elec_compra, ACEPTACION_EXPRESA)
        mock_svc = MagicMock()
        mock_faclatam_cls.return_value = mock_svc

        result = EventoDocumentoElectronicoService(self.doc_compra.id).enviar_eventos(
            [
                {"tipo": ACUSE_RECIBIDO},
                {"tipo": RECIBO_BIEN},
                {"tipo": ACEPTACION_EXPRESA},
            ]
        )
        self.assertTrue(result["errores"])
        self.assertTrue(result["data"].get("omitidos_ya_enviados"))
        mock_svc.enviar_peticion.assert_not_called()

    @patch(
        "ewoa.inventory.services.evento_documento_electronico_service.FaclatamService"
    )
    def test_reenvio_combo_con_acuse_ya_enviado_encola_recibo_y_expresa(
        self, mock_faclatam_cls
    ):
        """Solo Acuse ya enviado; combo Acuse+Recibo+Expresa → pendientes Recibo+Expresa."""
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        mock_svc = MagicMock()
        mock_svc.enviar_peticion.return_value = {"id": 203}
        mock_faclatam_cls.return_value = mock_svc

        result = EventoDocumentoElectronicoService(self.doc_compra.id).enviar_eventos(
            [
                {"tipo": ACUSE_RECIBIDO},
                {"tipo": RECIBO_BIEN},
                {"tipo": ACEPTACION_EXPRESA},
            ]
        )
        self.assertEqual(len(result["errores"]), 0)
        kwargs = mock_svc.enviar_peticion.call_args.kwargs
        self.assertEqual(kwargs["payload"]["event_id"], RECIBO_BIEN)
        self.assertEqual(
            kwargs["eventos_siguientes"],
            [{"tipo": ACEPTACION_EXPRESA, "tipo_rechazo": None}],
        )


class TestSecuenciaCompra(_BaseEventosTestCase):
    def test_acuse_primero_ok(self):
        self.assertTrue(
            EventoSecuenciaValidator(self.elec_compra).validar_evento(ACUSE_RECIBIDO)
        )

    def test_recibo_sin_acuse_falla(self):
        with self.assertRaises(EventoSecuenciaError):
            EventoSecuenciaValidator(self.elec_compra).validar_evento(RECIBO_BIEN)

    def test_recibo_con_acuse_ok(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        self.assertTrue(
            EventoSecuenciaValidator(self.elec_compra).validar_evento(RECIBO_BIEN)
        )

    def test_expresa_sin_recibo_falla(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        with self.assertRaises(EventoSecuenciaError):
            EventoSecuenciaValidator(self.elec_compra).validar_evento(
                ACEPTACION_EXPRESA
            )

    def test_reclamo_sin_recibo_falla(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        with self.assertRaises(EventoSecuenciaError):
            EventoSecuenciaValidator(self.elec_compra).validar_evento(
                RECLAMO, tipo_rechazo=1
            )

    def test_reclamo_con_acuse_recibo_y_motivo_ok(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        self.assertTrue(
            EventoSecuenciaValidator(self.elec_compra).validar_evento(
                RECLAMO, tipo_rechazo=3
            )
        )

    def test_reclamo_sin_motivo_falla(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        with self.assertRaises(EventoRechazoSinTipoError):
            EventoSecuenciaValidator(self.elec_compra).validar_evento(RECLAMO)

    def test_no_expresa_si_hay_reclamo(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        _registrar(self.elec_compra, RECLAMO)
        with self.assertRaises(EventoAceptacionConRechazoError):
            EventoSecuenciaValidator(self.elec_compra).validar_evento(
                ACEPTACION_EXPRESA
            )

    def test_no_reclamo_si_hay_expresa(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        _registrar(self.elec_compra, ACEPTACION_EXPRESA)
        with self.assertRaises(EventoRechazoConAceptacionError):
            EventoSecuenciaValidator(self.elec_compra).validar_evento(
                RECLAMO, tipo_rechazo=1
            )

    def test_duplicado_falla(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        with self.assertRaises(EventoYaEnviadoError):
            EventoSecuenciaValidator(self.elec_compra).validar_evento(ACUSE_RECIBIDO)

    def test_tacita_en_compra_falla(self):
        with self.assertRaises(EventoAceptacionTacitaNoAplicaError):
            EventoSecuenciaValidator(self.elec_compra).validar_evento(ACEPTACION_TACITA)

    def test_cadena_con_tacita_en_compra_falla(self):
        with self.assertRaises(EventoAceptacionTacitaNoAplicaError):
            EventoSecuenciaValidator(self.elec_compra).validar_cadena(
                [
                    {"tipo": ACUSE_RECIBIDO},
                    {"tipo": RECIBO_BIEN},
                    {"tipo": ACEPTACION_TACITA},
                ]
            )


class TestReglasVenta(_BaseEventosTestCase):
    def test_no_acuse(self):
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            EventoSecuenciaValidator(self.elec_venta).validar_evento(ACUSE_RECIBIDO)

    def test_no_recibo(self):
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            EventoSecuenciaValidator(self.elec_venta).validar_evento(RECIBO_BIEN)

    def test_no_expresa(self):
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            EventoSecuenciaValidator(self.elec_venta).validar_evento(ACEPTACION_EXPRESA)

    def test_no_reclamo(self):
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            EventoSecuenciaValidator(self.elec_venta).validar_evento(
                RECLAMO, tipo_rechazo=1
            )

    def test_combo_estilo_compra_en_venta_falla(self):
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            EventoSecuenciaValidator(self.elec_venta).validar_cadena(
                [
                    {"tipo": ACUSE_RECIBIDO},
                    {"tipo": RECIBO_BIEN},
                    {"tipo": ACEPTACION_EXPRESA},
                ]
            )

    def test_tacita_sin_acuse_falla(self):
        with self.assertRaises(EventoAceptacionTacitaSinAcuseError):
            EventoSecuenciaValidator(self.elec_venta).validar_evento(ACEPTACION_TACITA)

    def test_tacita_con_acuse_sin_recibo_falla(self):
        _registrar(self.elec_venta, ACUSE_RECIBIDO, dias_atras=10)
        with self.assertRaises(EventoSecuenciaError):
            EventoSecuenciaValidator(self.elec_venta).validar_evento(ACEPTACION_TACITA)

    @patch(
        "ewoa.inventory.validators.evento_secuencia_validator.dias_habiles_desde",
        return_value=3,
    )
    def test_tacita_plazo_insuficiente(self, _mock):
        _registrar(self.elec_venta, ACUSE_RECIBIDO, dias_atras=10)
        _registrar(self.elec_venta, RECIBO_BIEN, dias_atras=3)
        with self.assertRaises(EventoAceptacionTacitaPlazoInsuficienteError):
            EventoSecuenciaValidator(self.elec_venta).validar_evento(ACEPTACION_TACITA)

    @patch(
        "ewoa.inventory.validators.evento_secuencia_validator.dias_habiles_desde",
        return_value=4,
    )
    def test_tacita_ok(self, _mock):
        _registrar(self.elec_venta, ACUSE_RECIBIDO, dias_atras=10)
        _registrar(self.elec_venta, RECIBO_BIEN, dias_atras=5)
        self.assertTrue(
            EventoSecuenciaValidator(self.elec_venta).validar_evento(ACEPTACION_TACITA)
        )

    @patch(
        "ewoa.inventory.validators.evento_secuencia_validator.dias_habiles_desde",
        return_value=5,
    )
    def test_tacita_falla_si_hay_expresa(self, _mock):
        _registrar(self.elec_venta, ACUSE_RECIBIDO, dias_atras=10)
        _registrar(self.elec_venta, RECIBO_BIEN, dias_atras=5)
        _registrar(self.elec_venta, ACEPTACION_EXPRESA, dias_atras=1)
        from ewoa.inventory.errors.errores_evento_documento_electronico import (
            EventoAceptacionTacitaConAceptacionExpresaError,
        )

        with self.assertRaises(EventoAceptacionTacitaConAceptacionExpresaError):
            EventoSecuenciaValidator(self.elec_venta).validar_evento(ACEPTACION_TACITA)

    @patch(
        "ewoa.inventory.services.evento_documento_electronico_service.FaclatamService"
    )
    @patch(
        "ewoa.inventory.validators.evento_secuencia_validator.dias_habiles_desde",
        return_value=5,
    )
    def test_enviar_tacita_en_venta(self, _mock_dias, mock_faclatam_cls):
        _registrar(self.elec_venta, ACUSE_RECIBIDO, dias_atras=10)
        _registrar(self.elec_venta, RECIBO_BIEN, dias_atras=5)
        mock_svc = MagicMock()
        mock_svc.enviar_peticion.return_value = {"id": 55}
        mock_faclatam_cls.return_value = mock_svc

        result = EventoDocumentoElectronicoService(self.doc_venta.id).enviar_eventos(
            [{"tipo": ACEPTACION_TACITA}]
        )
        self.assertEqual(len(result["errores"]), 0)
        self.assertEqual(
            mock_svc.enviar_peticion.call_args.kwargs["payload"]["event_id"],
            ACEPTACION_TACITA,
        )


class TestOtrosDocumentos(_BaseEventosTestCase):
    def test_nc_no_puede_enviar_acuse(self):
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            EventoSecuenciaValidator(self.elec_nc).validar_evento(ACUSE_RECIBIDO)

    def test_doc_soporte_no_puede_enviar(self):
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            EventoSecuenciaValidator(self.elec_ds).validar_evento(ACUSE_RECIBIDO)

    def test_nc_no_puede_cadena(self):
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            EventoSecuenciaValidator(self.elec_nc).validar_cadena(
                [{"tipo": ACUSE_RECIBIDO}]
            )

    def test_servicio_rechaza_nc(self):
        service = EventoDocumentoElectronicoService(self.doc_nc.id)
        with self.assertRaises(EventoNoPermitidoParaTipoDocumentoError):
            service.enviar_eventos([{"tipo": ACUSE_RECIBIDO}])


class TestConsultaSoloFacturaVenta(_BaseEventosTestCase):
    def test_consulta_compra_falla(self):
        with self.assertRaises(ConsultaEventosCufeError) as ctx:
            ConsultaEventosCufeService(
                self.doc_compra.id
            )._cargar_documento_electronico()
        self.assertIn("Factura de Venta", ctx.exception.mensaje)

    def test_consulta_nc_falla(self):
        with self.assertRaises(ConsultaEventosCufeError):
            ConsultaEventosCufeService(self.doc_nc.id)._cargar_documento_electronico()

    def test_consulta_venta_carga_ok(self):
        svc = ConsultaEventosCufeService(self.doc_venta.id)
        svc._cargar_documento_electronico()
        self.assertEqual(svc.documento_electronico.cufe, "CUFE_VENTA")


class TestCreditoObligatorio(_BaseEventosTestCase):
    def test_compra_contado_no_envia(self):
        from ewoa.inventory.errors.errores_evento_documento_electronico import (
            EventoDocumentoNoCreditoError,
        )

        doc, _ = _crear_doc(
            tipo_doc=self.tipo_compra,
            forma_pago=self.forma_contado,
            prefijo="FC",
            numero=999,
            cufe="CUFE_CONTADO",
        )
        with self.assertRaises(EventoDocumentoNoCreditoError):
            EventoDocumentoElectronicoService(doc.id).enviar_eventos(
                [{"tipo": ACUSE_RECIBIDO}]
            )


class TestServicioErroresCombo(_BaseEventosTestCase):
    @patch(
        "ewoa.inventory.services.evento_documento_electronico_service.FaclatamService"
    )
    def test_combo_invalido_no_llama_faclatam(self, mock_faclatam_cls):
        """Si la cadena falla, no se encola nada a SQS."""
        mock_svc = MagicMock()
        mock_faclatam_cls.return_value = mock_svc

        result = EventoDocumentoElectronicoService(self.doc_compra.id).enviar_eventos(
            [
                {"tipo": ACUSE_RECIBIDO},
                {"tipo": RECIBO_BIEN},
                {"tipo": RECLAMO},  # sin motivo
            ]
        )
        self.assertTrue(result["errores"])
        mock_svc.enviar_peticion.assert_not_called()

    @patch(
        "ewoa.inventory.services.evento_documento_electronico_service.FaclatamService"
    )
    def test_venta_combo_compra_no_llama_faclatam(self, mock_faclatam_cls):
        mock_svc = MagicMock()
        mock_faclatam_cls.return_value = mock_svc
        result = EventoDocumentoElectronicoService(self.doc_venta.id).enviar_eventos(
            [
                {"tipo": ACUSE_RECIBIDO},
                {"tipo": RECIBO_BIEN},
                {"tipo": ACEPTACION_EXPRESA},
            ]
        )
        self.assertTrue(result["errores"])
        mock_svc.enviar_peticion.assert_not_called()


class TestSugerenciasUiEventos(_BaseEventosTestCase):
    def test_compra_sin_eventos_ofrece_combos_completos(self):
        s = EventoSecuenciaValidator(self.elec_compra).obtener_sugerencias_ui()
        self.assertEqual(s["rol"], "compra")
        self.assertTrue(s["puede_enviar_eventos"])
        self.assertFalse(s["puede_consultar_eventos"])
        tipos = {e["tipo"] for e in s["eventos_disponibles"]}
        self.assertEqual(tipos, {ACUSE_RECIBIDO})
        ids = {c["id"] for c in s["combos_sugeridos"]}
        self.assertIn("acuse_recibo_expresa", ids)
        self.assertIn("acuse_recibo_reclamo", ids)
        self.assertIn("acuse_recibo", ids)

    def test_compra_con_acuse_y_recibo_solo_expresa_o_reclamo(self):
        _registrar(self.elec_compra, ACUSE_RECIBIDO)
        _registrar(self.elec_compra, RECIBO_BIEN)
        s = EventoSecuenciaValidator(self.elec_compra).obtener_sugerencias_ui()
        tipos = {e["tipo"] for e in s["eventos_disponibles"]}
        self.assertEqual(tipos, {ACEPTACION_EXPRESA, RECLAMO})
        ids = {c["id"] for c in s["combos_sugeridos"]}
        self.assertEqual(ids, {"aceptacion_expresa", "reclamo"})

    def test_nc_sin_sugerencias_de_envio(self):
        _, elec = _crear_doc(
            tipo_doc=self.tipo_nc,
            forma_pago=self.forma_credito,
            prefijo="NC",
            numero=1,
            cufe="CUFE_NC_SUG",
        )
        s = EventoSecuenciaValidator(elec).obtener_sugerencias_ui()
        self.assertFalse(s["puede_enviar_eventos"])
        self.assertFalse(s["puede_consultar_eventos"])
        self.assertEqual(s["combos_sugeridos"], [])

    def test_venta_consulta_si_tacita_no_lista(self):
        s = EventoSecuenciaValidator(self.elec_venta).obtener_sugerencias_ui()
        self.assertEqual(s["rol"], "venta")
        self.assertTrue(s["puede_consultar_eventos"])
        self.assertFalse(s["puede_enviar_eventos"])
        self.assertEqual(s["eventos_disponibles"], [])

    def test_venta_tacita_disponible(self):
        _registrar(self.elec_venta, ACUSE_RECIBIDO, dias_atras=10)
        _registrar(self.elec_venta, RECIBO_BIEN, dias_atras=10)
        with patch(
            "ewoa.inventory.validators.evento_secuencia_validator.dias_habiles_desde",
            return_value=5,
        ):
            s = EventoSecuenciaValidator(self.elec_venta).obtener_sugerencias_ui()
        self.assertTrue(s["puede_enviar_eventos"])
        self.assertEqual(s["eventos_disponibles"][0]["tipo"], ACEPTACION_TACITA)
        self.assertEqual(s["combos_sugeridos"][0]["id"], "aceptacion_tacita")
