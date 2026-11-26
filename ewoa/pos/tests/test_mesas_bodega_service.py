"""
Pruebas unitarias para el servicio del endpoint compuesto:
GET /api/pos/mesas-bodega
"""

from datetime import date

import pytest
from django.contrib.auth.models import Permission

from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoEdicionChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.errors.errores_seccion_bodega import (
    PosSeccionBodegaDatoInvalidoError,
    PosSeccionBodegaNotFoundError,
    PosSeccionBodegaRequiredFieldError,
)
from ewoa.pos.models.bodega_secciones import PosBodegaConfiguracion
from ewoa.pos.services.mesas_bodega_services import MesasBodegaService
from ewoa.pos.tests.factories import PosSeccionBodegaFactory, PosSeccionMesaFactory
from ewoa.users.tests.factories import UserFactory


def _create_user_with_mesas_bodega_permissions(*codenames: str):
    user = UserFactory()
    for codename in codenames:
        perm = Permission.objects.get(codename=codename)
        user.user_permissions.add(perm)
    user.save()
    return user


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestMesasBodegaService:
    def test_cuando_existen_secciones_entonces_retornar_mesas_bodega(self):
        user = _create_user_with_mesas_bodega_permissions(
            "view_posseccionbodega",
            "view_posseccionmesa",
        )
        bodega = BodegaFactory()
        seccion_1 = PosSeccionBodegaFactory(bodega=bodega, descripcion="Seccion 1")
        seccion_2 = PosSeccionBodegaFactory(bodega=bodega, descripcion="Seccion 2")

        PosSeccionMesaFactory(
            seccion_bodega=seccion_1, descripcion="Mesa 1", capacidad=2, activo=True
        )
        mesa_2_1 = PosSeccionMesaFactory(
            seccion_bodega=seccion_1, descripcion="Mesa 2", capacidad=3, activo=False
        )
        PosSeccionMesaFactory(
            seccion_bodega=seccion_2, descripcion="Mesa 3", capacidad=1, activo=True
        )

        PosBodegaConfiguracion.objects.create(
            bodega=bodega,
            seccion_bodega=seccion_2,
        )

        result = MesasBodegaService.get_secciones_con_mesas(user, bodega.id)

        assert result["seccion_predeterminada"] == seccion_2.id
        assert len(result["secciones"]) == 2

        secciones_por_id = {s["id"]: s for s in result["secciones"]}
        assert (
            secciones_por_id[seccion_1.id]["capacidad_mesas"]
            == seccion_1.capacidad_mesas
        )
        assert len(secciones_por_id[seccion_1.id]["mesas"]) == 2
        assert any(
            m["id"] == mesa_2_1.id and m["activo"] is False
            for m in secciones_por_id[seccion_1.id]["mesas"]
        )

    def test_cuando_falta_bodega_entonces_error_requerido(self):
        user = _create_user_with_mesas_bodega_permissions(
            "view_posseccionbodega",
            "view_posseccionmesa",
        )
        with pytest.raises(PosSeccionBodegaRequiredFieldError) as exc_info:
            MesasBodegaService.get_secciones_con_mesas(user, None)
        assert exc_info.value.detail["errors"][0]["field"] == "bodega"

    def test_cuando_bodega_no_existe_entonces_error_no_encontrada(self):
        user = _create_user_with_mesas_bodega_permissions(
            "view_posseccionbodega",
            "view_posseccionmesa",
        )
        with pytest.raises(BodegaNotFoundError):
            MesasBodegaService.get_secciones_con_mesas(user, 999999)

    def test_cuando_no_existen_secciones_entonces_error_404(self):
        user = _create_user_with_mesas_bodega_permissions(
            "view_posseccionbodega",
            "view_posseccionmesa",
        )
        bodega = BodegaFactory()
        with pytest.raises(PosSeccionBodegaNotFoundError):
            MesasBodegaService.get_secciones_con_mesas(user, bodega.id)

    def test_cuando_bodega_no_es_entero_entonces_error_dato_invalido(self):
        user = _create_user_with_mesas_bodega_permissions(
            "view_posseccionbodega",
            "view_posseccionmesa",
        )
        with pytest.raises(PosSeccionBodegaDatoInvalidoError):
            MesasBodegaService.get_secciones_con_mesas(user, "abc")

    def test_mesas_orden_natural_por_descripcion(self):
        user = _create_user_with_mesas_bodega_permissions(
            "view_posseccionbodega",
            "view_posseccionmesa",
        )
        bodega = BodegaFactory()
        seccion = PosSeccionBodegaFactory(bodega=bodega, descripcion="DISCOTECA")

        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="DIS10")
        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="DIS2")
        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="DIS1")
        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="DIS20")

        result = MesasBodegaService.get_secciones_con_mesas(user, bodega.id)
        seccion_data = next(s for s in result["secciones"] if s["id"] == seccion.id)
        descripciones = [m["descripcion"] for m in seccion_data["mesas"]]

        assert descripciones == ["DIS1", "DIS2", "DIS10", "DIS20"]

    def test_mesas_orden_natural_mezcla_numeros_y_texto(self):
        user = _create_user_with_mesas_bodega_permissions(
            "view_posseccionbodega",
            "view_posseccionmesa",
        )
        bodega = BodegaFactory()
        seccion = PosSeccionBodegaFactory(bodega=bodega, descripcion="Salon")

        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="10")
        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="Mesa 2")
        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="1")
        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="Mesa 10")
        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="Mesa 1")

        result = MesasBodegaService.get_secciones_con_mesas(user, bodega.id)
        seccion_data = next(s for s in result["secciones"] if s["id"] == seccion.id)
        descripciones = [m["descripcion"] for m in seccion_data["mesas"]]

        assert descripciones == ["1", "10", "Mesa 1", "Mesa 2", "Mesa 10"]

    def test_dismiss_qr_cierra_edicion_y_quita_pending(self, monkeypatch):
        user = _create_user_with_mesas_bodega_permissions(
            "view_posseccionbodega",
            "view_posseccionmesa",
        )
        bodega = BodegaFactory()
        seccion = PosSeccionBodegaFactory(bodega=bodega)
        mesa = PosSeccionMesaFactory(seccion_bodega=seccion)
        tipo = TipoDocumentoFactory(activo=True)
        fecha_op = date(2026, 5, 26)
        monkeypatch.setattr(
            "ewoa.pos.services.mesas_bodega_services.obtener_fecha_operativa_pos",
            lambda **_: fecha_op,
        )

        doc = DocumentoFactory(
            mesa_id=mesa.id,
            tipo_de_documento=tipo,
            fecha=fecha_op,
            fecha_cierre=fecha_op,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.PAGADO,
            qr_pagado=True,
            qr_pending_review=True,
        )

        result = MesasBodegaService.dismiss_qr_resalte(
            user, mesa_id=mesa.id, bodega_id=bodega.id
        )

        assert result["dismissed"] is True
        assert result["documento_id"] == doc.id
        doc.refresh_from_db()
        assert doc.estado_edicion == EstadoEdicionChoices.EDICION_CERRADA
        assert doc.qr_pending_review is False

        estado = MesasBodegaService.get_estado_mesas(user, bodega.id)
        assert all(m["mesa_id"] != mesa.id for m in estado["mesas"])

    def test_dismiss_qr_encuentra_doc_por_fecha_sin_fecha_cierre(self, monkeypatch):
        user = _create_user_with_mesas_bodega_permissions(
            "view_posseccionbodega",
            "view_posseccionmesa",
        )
        bodega = BodegaFactory()
        seccion = PosSeccionBodegaFactory(bodega=bodega)
        mesa = PosSeccionMesaFactory(seccion_bodega=seccion)
        tipo = TipoDocumentoFactory(activo=True)
        fecha_op = date(2026, 8, 26)
        monkeypatch.setattr(
            "ewoa.pos.services.mesas_bodega_services.obtener_fecha_operativa_pos",
            lambda **_: fecha_op,
        )

        doc = DocumentoFactory(
            mesa_id=mesa.id,
            tipo_de_documento=tipo,
            fecha=fecha_op,
            fecha_cierre=None,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.PAGADO,
            qr_pagado=True,
            qr_pending_review=True,
        )

        result = MesasBodegaService.dismiss_qr_resalte(
            user, mesa_id=mesa.id, bodega_id=bodega.id
        )

        assert result["dismissed"] is True
        assert result["documento_id"] == doc.id
        doc.refresh_from_db()
        assert doc.estado_edicion == EstadoEdicionChoices.EDICION_CERRADA
