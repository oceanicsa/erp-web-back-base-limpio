"""Pruebas — retención manual documento (pasos 1–2)."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory, force_authenticate

from ewoa.common.tests.factories import TerceroFactory
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.models.log_retencion_aplicada import LogRetencionAplicada
from ewoa.inventory.services.retenciones.retencion_manual_service import (
    RetencionManualService,
)
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    GrupoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.views.documentos import DocumentoViewSet
from ewoa.users.tests.factories import UserFactory


def _user_with_perms(*codenames: str):
    user = UserFactory()
    for codename in codenames:
        perm = Permission.objects.get(codename=codename)
        user.user_permissions.add(perm)
    user.save()
    return user


def _doc(clase: int, **kwargs):
    tipo = TipoDocumentoFactory(
        clase_documento=clase,
        codigo=f"T{uuid4().hex[:10].upper()}",
    )
    tercero = TerceroFactory(identificacion=f"T{uuid4().hex[:12]}")
    defaults = dict(
        tipo_de_documento=tipo,
        tercero=tercero,
        fecha=date(2026, 3, 15),
        tot_gran_total=Decimal("1000000"),
        tot_valor_iva=Decimal("190000"),
        tot_valor_retefuente=Decimal("0"),
        tot_valor_reteica=Decimal("0"),
        retencion_manual=False,
    )
    defaults.update(kwargs)
    return DocumentoFactory(**defaults)


@pytest.mark.django_db
@pytest.mark.unit
class TestRetencionManualService:
    def test_detalle_fc_incluye_bloque_retenciones(self):
        user = _user_with_perms("view_documento")
        doc = _doc(
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            tot_valor_retefuente=Decimal("15000"),
            tot_valor_reteica=Decimal("2000"),
        )
        out = RetencionManualService.obtener_detalle(user, doc.id)
        assert out["data"]["documento_id"] == doc.id
        assert out["data"]["tot_valor_retefuente"] == "15000.000000"
        assert out["data"]["retencion_manual"] is False
        nombres = {r["nombre"] for r in out["data"]["retenciones"]}
        assert "Retención en la fuente" in nombres
        assert "Retención ICA" in nombres

    def test_detalle_sugerencias_rf_por_grupo(self):
        user = _user_with_perms("view_documento")
        grupo_a = GrupoFactory(descripcion="Grupo A")
        grupo_b = GrupoFactory(descripcion="Grupo B")
        doc = _doc(TipoDocumentoConstants.CLASE_FACTURA_VENTA)
        producto_a = ProductoFactory(grupo=grupo_a)
        producto_b = ProductoFactory(grupo=grupo_b)
        DocumentoItemFactory(
            documento=doc,
            producto=producto_a,
            tot_base=Decimal("300000"),
        )
        DocumentoItemFactory(
            documento=doc,
            producto=producto_b,
            tot_base=Decimal("700000"),
        )
        out = RetencionManualService.obtener_detalle(user, doc.id)
        sugerencias = out["data"]["sugerencias_rf_grupo"]
        assert len(sugerencias) == 2
        por_grupo = {row["grupo"]: row for row in sugerencias}
        assert por_grupo[grupo_a.id]["base"] == "300000.000000"
        assert por_grupo[grupo_b.id]["base"] == "700000.000000"
        assert por_grupo[grupo_a.id]["grupo_desc"] == "Grupo A"

    def test_detalle_incluye_sugerencia_reteica(self):
        user = _user_with_perms("view_documento")
        doc = _doc(TipoDocumentoConstants.CLASE_FACTURA_COMPRA)
        out = RetencionManualService.obtener_detalle(user, doc.id)
        sug = out["data"]["sugerencia_reteica"]
        assert "porcentaje" in sug
        assert Decimal(sug["porcentaje"]) >= 0

    def test_detalle_clase_fuera_de_alcance(self):
        user = _user_with_perms("view_documento")
        doc = _doc(TipoDocumentoConstants.CLASE_MOVIMIENTO)
        with pytest.raises(DocumentoInvalidDataError) as exc:
            RetencionManualService.obtener_detalle(user, doc.id)
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_RET_003"

    def test_aplicar_manual_marca_flag_y_log(self):
        user = _user_with_perms("view_documento", "change_documento")
        doc = _doc(TipoDocumentoConstants.CLASE_FACTURA_VENTA)
        doc.tipo_operacion = ConceptoCompraChoices.COMPRAS
        doc.save(update_fields=["tipo_operacion"])
        doc.tercero.es_declarante = True
        doc.tercero.save(update_fields=["es_declarante"])
        out = RetencionManualService.aplicar_manual(
            user,
            doc.id,
            tot_valor_retefuente=Decimal("10000"),
            tot_valor_reteica=Decimal("500"),
            motivo="Ajuste contable",
        )
        assert out["data"]["retencion_manual"] is True
        assert out["data"]["tot_valor_retefuente"] == "10000.000000"
        assert out["data"]["tot_valor_reteica"] == "500.000000"
        doc.refresh_from_db()
        assert doc.retencion_manual is True
        assert doc.tot_valor_retefuente == Decimal("10000.000000")
        assert LogRetencionAplicada.objects.filter(
            documento=doc, regla_ejecutada="retencion.manual", aplico=True
        ).exists()

    def test_aplicar_manual_ds(self):
        user = _user_with_perms("change_documento")
        doc = _doc(TipoDocumentoConstants.CLASE_DOC_SOPORTE)
        out = RetencionManualService.aplicar_manual(
            user,
            doc.id,
            tot_valor_retefuente="1.5",
            tot_valor_reteica="0",
        )
        assert (
            out["data"]["clase_documento"] == TipoDocumentoConstants.CLASE_DOC_SOPORTE
        )
        assert out["data"]["retencion_manual"] is True

    def test_aplicar_manual_rechaza_porcentaje_mayor_100(self):
        user = _user_with_perms("change_documento")
        doc = _doc(TipoDocumentoConstants.CLASE_FACTURA_VENTA)
        with pytest.raises(DocumentoInvalidDataError) as exc:
            RetencionManualService.aplicar_manual(
                user,
                doc.id,
                impuestos=[
                    {
                        "tipo": "retefuente",
                        "base": "100000",
                        "porcentaje": "100.000001",
                        "valor": "100000",
                    }
                ],
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_RET_007"
        assert exc.value.detail["errors"][0]["field"] == "porcentaje"

    def test_aplicar_manual_acepta_porcentaje_100(self):
        user = _user_with_perms("change_documento")
        doc = _doc(TipoDocumentoConstants.CLASE_FACTURA_VENTA)
        out = RetencionManualService.aplicar_manual(
            user,
            doc.id,
            impuestos=[
                {
                    "tipo": "retefuente",
                    "base": "100000",
                    "porcentaje": "100",
                    "valor": "100000",
                }
            ],
        )
        assert out["data"]["retencion_manual"] is True
        assert out["data"]["tot_valor_retefuente"] == "100000.000000"

    def test_aplicar_manual_rechaza_base_mayor_al_documento(self):
        user = _user_with_perms("change_documento")
        doc = _doc(
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            tot_gran_total=Decimal("1000000"),
            tot_valor_iva=Decimal("0"),
        )
        with pytest.raises(DocumentoInvalidDataError) as exc:
            RetencionManualService.aplicar_manual(
                user,
                doc.id,
                impuestos=[
                    {
                        "tipo": "retefuente",
                        "base": "1000000.000001",
                        "porcentaje": "2.5",
                        "valor": "25000",
                    }
                ],
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_RET_008"

    def test_aplicar_manual_acepta_base_igual_al_subtotal(self):
        user = _user_with_perms("change_documento")
        doc = _doc(
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            tot_gran_total=Decimal("1000000"),
            tot_valor_iva=Decimal("0"),
        )
        out = RetencionManualService.aplicar_manual(
            user,
            doc.id,
            impuestos=[
                {
                    "tipo": "retefuente",
                    "base": "1000000",
                    "porcentaje": "2.5",
                    "valor": "25000",
                }
            ],
        )
        assert out["data"]["retencion_manual"] is True
        assert out["data"]["tot_valor_retefuente"] == "25000.000000"

    def test_aplicar_manual_rechaza_valor_mayor_que_base(self):
        user = _user_with_perms("change_documento")
        doc = _doc(
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            tot_gran_total=Decimal("500000"),
            tot_valor_iva=Decimal("0"),
        )
        with pytest.raises(DocumentoInvalidDataError) as exc:
            RetencionManualService.aplicar_manual(
                user,
                doc.id,
                impuestos=[
                    {
                        "tipo": "retefuente",
                        "base": "200000",
                        "porcentaje": "10",
                        "valor": "250000",
                    }
                ],
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_RET_009"

    def test_aplicar_manual_rechaza_suma_retenciones_mayor_total(self):
        user = _user_with_perms("change_documento")
        doc = _doc(
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            tot_gran_total=Decimal("210000"),
            tot_valor_iva=Decimal("10000"),
        )
        with pytest.raises(DocumentoInvalidDataError) as exc:
            RetencionManualService.aplicar_manual(
                user,
                doc.id,
                tot_valor_retefuente="200000",
                tot_valor_reteica="20000",
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_RET_010"

    def test_aplicar_manual_reteica_por_mil_equivalente(self):
        user = _user_with_perms("change_documento")
        doc = _doc(
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            tot_gran_total=Decimal("210000"),
            tot_valor_iva=Decimal("10000"),
            tipo_operacion=ConceptoCompraChoices.SERVICIOS,
        )
        out = RetencionManualService.aplicar_manual(
            user,
            doc.id,
            impuestos=[
                {
                    "tipo": "reteica",
                    "base": "200000",
                    "porcentaje": "0.0966",
                    "valor": "19.32",
                }
            ],
        )
        assert out["data"]["tot_valor_reteica"] == "19.320000"


@pytest.mark.django_db
@pytest.mark.unit
class TestRetencionManualApi:
    def test_get_retencion_y_post_manual(self, monkeypatch):
        user = _user_with_perms("view_documento", "change_documento")
        doc = _doc(
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            tot_valor_retefuente=Decimal("100"),
            tipo_operacion=ConceptoCompraChoices.SERVICIOS,
        )
        monkeypatch.setattr(
            DocumentoViewSet,
            "get_permissions",
            lambda self: [],
        )
        factory = APIRequestFactory()

        req_get = factory.get(f"/api/inventario/documentos-inv/{doc.id}/retencion/")
        force_authenticate(req_get, user=user)
        view_get = DocumentoViewSet.as_view({"get": "retencion_detalle"})
        resp_get = view_get(req_get, pk=doc.id)
        assert resp_get.status_code == 200
        assert resp_get.data["data"]["tot_valor_retefuente"] == "100.000000"

        req_post = factory.post(
            f"/api/inventario/documentos-inv/{doc.id}/retencion-manual/",
            {
                "tot_valor_retefuente": "25000.00",
                "tot_valor_reteica": "3000.00",
                "motivo": "Corrección param",
            },
            format="json",
        )
        force_authenticate(req_post, user=user)
        view_post = DocumentoViewSet.as_view({"post": "retencion_manual"})
        resp_post = view_post(req_post, pk=doc.id)
        assert resp_post.status_code == 200
        assert resp_post.data["data"]["retencion_manual"] is True
        assert resp_post.data["data"]["tot_valor_retefuente"] == "25000.000000"
