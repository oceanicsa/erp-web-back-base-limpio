"""Pruebas — orquestador de retenciones (dispatcher)."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import transaction

from ewoa.common.models.tercero import SiNo
from ewoa.common.tests.factories import TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.log_retencion_aplicada import LogRetencionAplicada
from ewoa.inventory.services.retenciones.calculador_base import CalculadorBaseRetencion
from ewoa.inventory.services.retenciones.contratos import ResultadoRetencion
from ewoa.inventory.services.retenciones.orquestador import (
    RetencionesAutomaticasService,
    RetencionOrquestadorError,
)
from ewoa.inventory.services.retenciones.registro_reglas import (
    limpiar_registro,
    reemplazar_registro,
)
from ewoa.inventory.services.retenciones.reglas import (
    ReglaReteFuenteDeclaranteFC,
    cargar_reglas_default,
)
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory


@pytest.fixture(autouse=True)
def _reset_reglas():
    limpiar_registro()
    yield
    limpiar_registro()


def _doc_fc(*, es_declarante: bool = True, autorretenedor: bool = False):
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        codigo=f"FC{uuid4().hex[:10].upper()}",
    )
    tercero = TerceroFactory(
        identificacion=f"T{uuid4().hex[:12]}",
        es_declarante=es_declarante,
        autorretenedor_en_compra=SiNo.SI if autorretenedor else SiNo.NO,
    )
    return DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        fecha=date(2026, 3, 15),
        tot_gran_total=Decimal("1000000"),
        tot_valor_iva=Decimal("190000"),
        tot_valor_retefuente=Decimal("99"),
        tot_valor_reteica=Decimal("99"),
    )


@pytest.mark.django_db
@pytest.mark.unit
class TestOrquestadorRetenciones:
    def test_no_corre_en_clase_fuera_de_alcance(self):
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
            codigo=f"MV{uuid4().hex[:10].upper()}",
        )
        doc = DocumentoFactory(tipo_de_documento=tipo)
        assert RetencionesAutomaticasService.ejecutar_si_aplica(doc) is None
        assert LogRetencionAplicada.objects.filter(documento=doc).count() == 0

    def test_documento_id_inexistente_retorna_none(self):
        assert RetencionesAutomaticasService.ejecutar(999_999_999) is None

    def test_registro_vacio_no_pisa_cabecera(self, monkeypatch):
        monkeypatch.setattr(
            "ewoa.inventory.services.retenciones.orquestador.asegurar_registro_default",
            lambda: None,
        )
        limpiar_registro()
        doc = _doc_fc()
        out = RetencionesAutomaticasService.ejecutar(doc)
        assert out is not None
        assert out.reglas_evaluadas == 0
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("99")
        assert LogRetencionAplicada.objects.filter(
            documento=doc, regla_ejecutada="orquestador.sin_reglas_registradas"
        ).exists()

    def test_fc_declarante_stubs_conservan_cabecera_manual(self):
        """Con retencion_manual el orquestador no recalcula ni limpia totales."""
        cargar_reglas_default()
        doc = _doc_fc(es_declarante=True)
        doc.retencion_manual = True
        doc.save(update_fields=["retencion_manual"])
        out = RetencionesAutomaticasService.ejecutar(doc)

        assert out is not None
        assert out.reglas_evaluadas == 0
        assert out.reglas_aplicadas == 0
        assert out.tot_valor_retefuente == Decimal("99")
        assert out.tot_valor_reteica == Decimal("99")
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("99")
        assert doc.tot_valor_reteica == Decimal("99")
        assert "Retención manual" in (out.motivo_resumen or "")

        logs = list(
            LogRetencionAplicada.objects.filter(documento=doc).values_list(
                "regla_ejecutada", "aplico"
            )
        )
        codigos = {c for c, _ in logs}
        assert "orquestador.sin_aplicacion" not in codigos
        assert "rf.declarante.fc" not in codigos

    def test_autorretenedor_no_aplica_rf_compra(self):
        cargar_reglas_default()
        doc = _doc_fc(es_declarante=True, autorretenedor=True)
        RetencionesAutomaticasService.ejecutar(doc)
        log_rf = LogRetencionAplicada.objects.get(
            documento=doc, regla_ejecutada="rf.declarante.fc"
        )
        assert log_rf.aplico is False
        assert "autorretenedor" in log_rf.motivo.lower()

    def test_solo_ica_no_pisa_rf_manual(self):
        """Crítico: regla solo-RI no debe poner RF en 0."""

        class ReglaSoloIca:
            codigo = "ri.solo_test"
            descripcion = "solo ica"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                return ResultadoRetencion(
                    aplico=True,
                    motivo="solo ICA",
                    valor_retefuente=Decimal("0"),
                    valor_reteica=Decimal("50"),
                )

            def motivo_no_aplica(self, contexto):
                return "n/a"

        reemplazar_registro([ReglaSoloIca()])
        doc = _doc_fc()
        out = RetencionesAutomaticasService.ejecutar(doc)
        assert out.reglas_aplicadas == 1
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("99")
        assert doc.tot_valor_reteica == Decimal("50.000000")

    def test_rf_evaluada_en_cero_limpia_stale_sin_tocar_ri(self):
        """Si solo hay regla RF y resulta 0, limpia RF; sin regla RI no toca ICA."""

        class ReglaRfBajoMinimo:
            codigo = "rf.bajo_minimo_test"
            descripcion = "rf bajo minimo"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                return ResultadoRetencion(
                    aplico=False,
                    motivo="bajo mínimo UVT",
                    detalle={
                        "lineas": [
                            {
                                "origen": "producto",
                                "base": "100000",
                                "valor": "0",
                                "omitido": "base < mínima",
                            }
                        ]
                    },
                )

            def motivo_no_aplica(self, contexto):
                return "n/a"

        reemplazar_registro([ReglaRfBajoMinimo()])
        doc = _doc_fc()
        out = RetencionesAutomaticasService.ejecutar(doc)
        assert out is not None
        assert out.reglas_aplicadas == 0
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("0.000000")
        assert doc.tot_valor_reteica == Decimal("99")
        assert LogRetencionAplicada.objects.filter(
            documento=doc, regla_ejecutada="orquestador.cero_tras_evaluacion"
        ).exists()

    def test_ri_stale_se_limpia_cuando_rf_cae_bajo_minimo(self):
        """
        Regresión empresa 317 / FC 0194: con base alta aplican RF+RI; al editar
        la FC bajo el mínimo UVT de RF, ICA no debe quedar con base/valor stale
        (antes exigía ``base`` en detalle y ``ri.municipal`` salía solo con
        ``tot_rf_acumulado``, dejando p. ej. base 1.000.000 / RI 30.000).
        """

        class ReglaRfEditable:
            codigo = "rf.editable_test"
            descripcion = "rf editable"
            aplicar = True
            base = Decimal("1000000")
            valor = Decimal("35000")

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                if self.aplicar:
                    return ResultadoRetencion(
                        aplico=True,
                        motivo="RF ok",
                        valor_retefuente=self.valor,
                        detalle={
                            "lineas": [
                                {
                                    "origen": "producto",
                                    "base": str(self.base),
                                    "valor": str(self.valor),
                                    "pct": "3.5000",
                                    "omitido": None,
                                }
                            ]
                        },
                    )
                return ResultadoRetencion(
                    aplico=False,
                    motivo="bajo mínimo UVT",
                    detalle={
                        "lineas": [
                            {
                                "origen": "producto",
                                "base": "500000",
                                "valor": "0",
                                "omitido": "base < mínima",
                            }
                        ]
                    },
                )

            def motivo_no_aplica(self, contexto):
                return "n/a"

        class ReglaRiDependeRf:
            codigo = "ri.municipal_test"
            descripcion = "ri depende rf"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                tot_rf = Decimal(str(contexto.meta.get("tot_rf_acumulado") or 0))
                if tot_rf <= 0:
                    return ResultadoRetencion(
                        aplico=False,
                        motivo="no hubo ReteFuente — no se calcula ReteICA",
                        detalle={"tot_rf_acumulado": str(tot_rf)},
                    )
                base = Decimal(str(contexto.meta.get("base_rf_aplicada") or 0))
                valor = (base * Decimal("30") / Decimal("1000")).quantize(
                    Decimal("0.01")
                )
                return ResultadoRetencion(
                    aplico=True,
                    motivo="ICA ok",
                    valor_reteica=valor,
                    detalle={
                        "base": str(base),
                        "valor_por_1000": "30",
                        "tot_rf_acumulado": str(tot_rf),
                    },
                )

            def motivo_no_aplica(self, contexto):
                return "n/a"

        rf = ReglaRfEditable()
        reemplazar_registro([rf, ReglaRiDependeRf()])
        doc = _doc_fc()

        out1 = RetencionesAutomaticasService.ejecutar(doc)
        assert out1 is not None
        assert out1.reglas_aplicadas == 2
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("35000.000000")
        assert doc.tot_valor_reteica == Decimal("30000.000000")

        rf.aplicar = False
        out2 = RetencionesAutomaticasService.ejecutar(doc)
        assert out2 is not None
        assert out2.reglas_aplicadas == 0
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("0.000000")
        assert doc.tot_valor_reteica == Decimal("0.000000")
        assert LogRetencionAplicada.objects.filter(
            documento=doc, regla_ejecutada="orquestador.cero_tras_evaluacion"
        ).exists()
        cero = (
            LogRetencionAplicada.objects.filter(
                documento=doc, regla_ejecutada="orquestador.cero_tras_evaluacion"
            )
            .order_by("-id")
            .first()
        )
        assert cero.detalle.get("tocar_ri") is True

    def test_rf_sin_lineas_limpia_stale_automatico(self):
        """Sin lineas y totales previos: limpia RF/ICA al re-ejecutar reglas."""

        class ReglaRfSinItems:
            codigo = "rf.sin_items_test"
            descripcion = "sin items"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                return ResultadoRetencion(
                    aplico=False,
                    motivo="sin ítems",
                    detalle={"lineas": []},
                )

            def motivo_no_aplica(self, contexto):
                return "n/a"

        reemplazar_registro([ReglaRfSinItems()])
        doc = _doc_fc()
        RetencionesAutomaticasService.ejecutar(doc)
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("0.000000")
        assert doc.tot_valor_reteica == Decimal("0.000000")
        assert LogRetencionAplicada.objects.filter(
            documento=doc, regla_ejecutada="orquestador.limpieza_sin_aplicacion"
        ).exists()

    def test_dos_reglas_rf_abortan_por_exclusividad(self):
        class RF1:
            codigo = "rf.a"
            descripcion = "a"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                return ResultadoRetencion(
                    aplico=True, motivo="a", valor_retefuente=Decimal("10")
                )

            def motivo_no_aplica(self, contexto):
                return "n/a"

        class RF2:
            codigo = "rf.b"
            descripcion = "b"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                return ResultadoRetencion(
                    aplico=True, motivo="b", valor_retefuente=Decimal("20")
                )

            def motivo_no_aplica(self, contexto):
                return "n/a"

        reemplazar_registro([RF1(), RF2()])
        doc = _doc_fc()
        with pytest.raises(RetencionOrquestadorError) as exc:
            RetencionesAutomaticasService.ejecutar(doc)
        assert (
            "exclusividad" in exc.value.motivo.lower() or "rf" in str(exc.value).lower()
        )
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("99")

    def test_fallo_de_una_regla_aborta_sin_parciales(self):
        class ReglaQueExplota:
            codigo = "test.boom"
            descripcion = "falla"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                raise RuntimeError("boom")

            def motivo_no_aplica(self, contexto):
                return "n/a"

        class ReglaOk:
            codigo = "test.ok"
            descripcion = "ok"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                return ResultadoRetencion(
                    aplico=True,
                    motivo="aplicó test",
                    valor_retefuente=Decimal("1500"),
                )

            def motivo_no_aplica(self, contexto):
                return "n/a"

        reemplazar_registro([ReglaQueExplota(), ReglaOk()])
        doc = _doc_fc()
        with pytest.raises(RetencionOrquestadorError) as exc:
            RetencionesAutomaticasService.ejecutar(doc)
        assert exc.value.motivo
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("99")
        assert LogRetencionAplicada.objects.filter(
            documento=doc, regla_ejecutada="test.boom", aplico=False
        ).exists()
        assert LogRetencionAplicada.objects.filter(
            documento=doc, regla_ejecutada="orquestador.aborto"
        ).exists()
        assert not LogRetencionAplicada.objects.filter(
            documento=doc, regla_ejecutada="test.ok"
        ).exists()

    def test_aborto_incluye_motivo_en_excepcion_con_rollback_externo(self):
        """Crítico: el motivo viaja en la excepción aunque el outer atomic revierta."""

        class ReglaBoom:
            codigo = "test.boom2"
            descripcion = "boom"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                raise RuntimeError("boom2")

            def motivo_no_aplica(self, contexto):
                return "n/a"

        reemplazar_registro([ReglaBoom()])
        doc = _doc_fc()
        with pytest.raises(RetencionOrquestadorError) as exc:
            with transaction.atomic():
                RetencionesAutomaticasService.ejecutar(doc)
                raise AssertionError("no debería llegar")
        assert exc.value.motivo
        assert "boom2" in exc.value.motivo.lower() or "boom2" in str(exc.value).lower()
        assert exc.value.regla == "test.boom2"

    def test_historial_por_ejecucion_id_y_resumen_ultima(self):
        class ReglaFija:
            codigo = "test.fija"
            descripcion = "fija"

            def aplica(self, contexto):
                return True

            def calcular(self, contexto):
                return ResultadoRetencion(
                    aplico=True,
                    motivo="fijo",
                    valor_retefuente=Decimal("2000"),
                    valor_reteica=Decimal("100"),
                )

            def motivo_no_aplica(self, contexto):
                return "n/a"

        reemplazar_registro([ReglaFija()])
        doc = _doc_fc()
        RetencionesAutomaticasService.ejecutar(doc)
        RetencionesAutomaticasService.ejecutar(doc)
        assert LogRetencionAplicada.objects.filter(documento=doc).count() == 2
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("2000.000000")
        assert doc.tot_valor_reteica == Decimal("100.000000")
        ultima = RetencionesAutomaticasService.resumen_ultima_ejecucion(doc.id)
        assert len(ultima) == 1
        assert ultima[0]["regla_ejecutada"] == "test.fija"
        assert ultima[0]["aplico"] is True

    def test_fv_ejecuta_con_forzar(self):
        cargar_reglas_default()
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            codigo=f"FV{uuid4().hex[:10].upper()}",
        )
        tercero = TerceroFactory(es_declarante=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            fecha=date(2026, 3, 15),
            tot_gran_total=Decimal("500000"),
            tot_valor_iva=Decimal("95000"),
        )
        out = RetencionesAutomaticasService.ejecutar(doc, forzar=True)
        assert out is not None
        assert out.reglas_evaluadas == 5

    def test_resolver_contexto_calidad_declarante(self):
        from ewoa.inventory.services.retenciones.contratos import CalidadTercero
        from ewoa.inventory.services.retenciones.resolver_contexto import (
            ResolverContextoRetencion,
        )

        doc = _doc_fc(es_declarante=True)
        ctx = ResolverContextoRetencion.resolver(doc)
        assert ctx.clase_operacion.value == "FC"
        assert ctx.anio_documento == 2026
        assert ctx.calidad_tercero is not None
        assert ctx.calidad_tercero.calidad == CalidadTercero.DECLARANTE
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is True
        assert isinstance(ctx.items, tuple)

    def test_fc_no_declarante_evalua_rama_correspondiente(self):
        from ewoa.inventory.services.retenciones.reglas import (
            ReglaReteFuenteNoDeclaranteFC,
        )
        from ewoa.inventory.services.retenciones.resolver_contexto import (
            ResolverContextoRetencion,
        )

        cargar_reglas_default()
        doc = _doc_fc(es_declarante=False)
        RetencionesAutomaticasService.ejecutar(doc)
        log_decl = LogRetencionAplicada.objects.get(
            documento=doc, regla_ejecutada="rf.declarante.fc"
        )
        log_no = LogRetencionAplicada.objects.get(
            documento=doc, regla_ejecutada="rf.no_declarante.fc"
        )
        assert log_decl.aplico is False
        assert (
            "no declarante" in log_decl.motivo.lower()
            or "declarante" in log_decl.motivo.lower()
        )
        assert log_no.aplico is False
        # Sin ítems: no hay cálculo RF (no stub pendiente).
        assert "pendiente" not in log_no.motivo.lower()
        assert ReglaReteFuenteNoDeclaranteFC().aplica(
            ResolverContextoRetencion.resolver(doc)
        )

    def test_fv_ejecuta_reglas_venta(self):
        cargar_reglas_default()
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            codigo=f"FV{uuid4().hex[:10].upper()}",
        )
        tercero = TerceroFactory(es_declarante=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            fecha=date(2026, 3, 15),
            tot_gran_total=Decimal("500000"),
            tot_valor_iva=Decimal("95000"),
        )
        out = RetencionesAutomaticasService.ejecutar(doc)
        assert out is not None
        codigos = set(
            LogRetencionAplicada.objects.filter(documento=doc).values_list(
                "regla_ejecutada", flat=True
            )
        )
        assert "rf.declarante.fv" in codigos or "rf.no_declarante.fv" in codigos
        assert "ri.municipal" in codigos

    def test_ejecutar_si_aplica_fc_retorna_resultado(self):
        cargar_reglas_default()
        doc = _doc_fc()
        out = RetencionesAutomaticasService.ejecutar_si_aplica(doc)
        assert out is not None
        assert out.reglas_evaluadas >= 1


@pytest.mark.django_db
@pytest.mark.unit
class TestCalculadorBaseRetencion:
    def test_uvt_ausente_bloquea(self):
        supera, base_min, motivo = CalculadorBaseRetencion.supera_base_minima(
            Decimal("100000"), concepto="Compras", anio=2099
        )
        assert supera is False
        assert base_min is None
        assert motivo is not None
        assert "UVT" in motivo

    def test_supera_base_minima_con_uvt_y_concepto(self, monkeypatch):
        class _Row:
            valor_base_uvt = Decimal("10")

        class _QS:
            def only(self, *args, **kwargs):
                return self

            def first(self):
                return _Row()

        monkeypatch.setattr(
            CalculadorBaseRetencion,
            "valor_uvt",
            staticmethod(lambda anio: Decimal("1000")),
        )
        monkeypatch.setattr(
            "ewoa.inventory.services.retenciones.calculador_base.ConceptoRetencion.objects.filter",
            lambda **kwargs: _QS(),
        )
        supera, base_min, motivo = CalculadorBaseRetencion.supera_base_minima(
            Decimal("15000"), concepto="Compras test calc", anio=2026
        )
        assert motivo is None
        assert base_min == Decimal("10000.000000")
        assert supera is True
        supera2, _, _ = CalculadorBaseRetencion.supera_base_minima(
            Decimal("5000"), concepto="Compras test calc", anio=2026
        )
        assert supera2 is False

    def test_concepto_ausente_bloquea(self, monkeypatch):
        class _QS:
            def only(self, *args, **kwargs):
                return self

            def first(self):
                return None

        monkeypatch.setattr(
            CalculadorBaseRetencion,
            "valor_uvt",
            staticmethod(lambda anio: Decimal("1000")),
        )
        monkeypatch.setattr(
            "ewoa.inventory.services.retenciones.calculador_base.ConceptoRetencion.objects.filter",
            lambda **kwargs: _QS(),
        )
        supera, base_min, motivo = CalculadorBaseRetencion.supera_base_minima(
            Decimal("100"), concepto="X", anio=2026
        )
        assert supera is False
        assert base_min is None
        assert "concepto" in (motivo or "").lower()
