"""
Pruebas — contabilización masiva (Utilidades > Eventos de cola).
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from rest_framework import status
from rest_framework.test import APIRequestFactory, force_authenticate

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    PENDIENTE_CONTABILIDAD,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    ORIGEN_CXC,
    ORIGEN_POS,
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.errors.errores_evento_cola_contabilidad import (
    ContabilizacionMasivaConfirmarExclusionError,
    ContabilizacionMasivaPreguntaPreModuloError,
)
from ewoa.contabilidad.services.contabilizacion_masiva_service import (
    ContabilizacionMasivaService,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory
from ewoa.contabilidad.views.evento_cola import EventoColaContabilidadViewSet
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.models.tipo_documento import ModoInterfazContabilidadChoices
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

PATCH_EMPRESA = (
    "ewoa.contabilidad.services.contabilizacion_masiva_service._resolver_empresa_id"
)
PATCH_MODULO = (
    "ewoa.contabilidad.services.contabilizacion_masiva_service."
    "empresa_tiene_modulo_contabilidad_para_usuario"
)


def _grant(user, codename: str) -> None:
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="contabilidad",
        content_type__model="documentoct",
    )
    user.user_permissions.add(perm)


@pytest.fixture
def user_masiva():
    user = UserFactory()
    _grant(user, "view_documentoct")
    _grant(user, "change_documentoct")
    return user


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestContabilizacionMasivaService:
    def test_ejecutar_exige_pregunta_pre_modulo(self, user_masiva):
        conteos = {"estandar": 1, "pre_modulo": 2, "total": 3}
        with patch(PATCH_EMPRESA, return_value=1), patch(
            PATCH_MODULO, return_value=True
        ), patch.object(
            ContabilizacionMasivaService,
            "_conteos_pendientes",
            return_value=conteos,
        ):
            with pytest.raises(ContabilizacionMasivaPreguntaPreModuloError):
                ContabilizacionMasivaService.ejecutar(
                    user_masiva,
                    incluir_pre_modulo=None,
                    confirmar_exclusion_pre_modulo=False,
                )

    def test_ejecutar_exige_confirmar_exclusion(self, user_masiva):
        conteos = {"estandar": 0, "pre_modulo": 1, "total": 1}
        with patch(PATCH_EMPRESA, return_value=1), patch(
            PATCH_MODULO, return_value=True
        ), patch.object(
            ContabilizacionMasivaService,
            "_conteos_pendientes",
            return_value=conteos,
        ):
            with pytest.raises(ContabilizacionMasivaConfirmarExclusionError):
                ContabilizacionMasivaService.ejecutar(
                    user_masiva,
                    incluir_pre_modulo=False,
                    confirmar_exclusion_pre_modulo=False,
                )

    def test_ejecutar_con_incluir_pre_modulo_sin_persistir_preferencia(
        self, user_masiva
    ):
        conteos = {"estandar": 0, "pre_modulo": 1, "total": 1}
        with patch(PATCH_EMPRESA, return_value=1), patch(
            PATCH_MODULO, return_value=True
        ), patch.object(
            ContabilizacionMasivaService,
            "_conteos_pendientes",
            return_value=conteos,
        ), patch.object(
            ContabilizacionMasivaService,
            "_procesar_documentos",
            return_value={
                "message": "ok",
                "data": {
                    "encolados": [],
                    "omitidos": [],
                    "total_encolados": 0,
                    "total_omitidos": 0,
                },
                "incluyo_pre_modulo": True,
                "preferencia_pre_modulo": None,
            },
        ) as procesar:
            out = ContabilizacionMasivaService.ejecutar(
                user_masiva,
                incluir_pre_modulo=True,
                confirmar_exclusion_pre_modulo=False,
            )
        procesar.assert_called_once()
        assert out["preferencia_pre_modulo"] is None

    def test_pos_bloqueados_discriminan_tipo_recibo_mismo_pk(
        self,
    ):  # pylint: disable=protected-access
        ref_id = 99
        EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type="contabilizar.pos",
            tenant_id=1,
            correlation_id="pos-ing",
            stream="erp_events:contabilidad",
            payload={"tipo_recibo_pos": TIPO_RECIBO_POS_INGRESO},
            origen=ORIGEN_POS,
            referencia_id=ref_id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )
        bloqueados_ingreso = ContabilizacionMasivaService._ids_con_evento_cola_activo(
            ORIGEN_POS,
            tipo_recibo_pos=TIPO_RECIBO_POS_INGRESO,
        )
        bloqueados_egreso = ContabilizacionMasivaService._ids_con_evento_cola_activo(
            ORIGEN_POS,
            tipo_recibo_pos=TIPO_RECIBO_POS_EGRESO,
        )
        assert ref_id in bloqueados_ingreso
        assert ref_id not in bloqueados_egreso

    def test_resumen_permite_solo_view_documentoct(self):
        user = UserFactory()
        _grant(user, "view_documentoct")
        with patch(PATCH_EMPRESA, return_value=1), patch(
            PATCH_MODULO, return_value=True
        ), patch.object(
            ContabilizacionMasivaService,
            "_conteos_pendientes",
            return_value={"estandar": 1, "pre_modulo": 0, "total": 1},
        ):
            data = ContabilizacionMasivaService.resumen(user)
        assert data["pendientes_total"] == 1

    def test_resumen_siempre_pregunta_si_hay_pre_modulo(self, user_masiva):
        with patch(PATCH_EMPRESA, return_value=1), patch(
            PATCH_MODULO, return_value=True
        ), patch.object(
            ContabilizacionMasivaService,
            "_conteos_pendientes",
            return_value={"estandar": 0, "pre_modulo": 4, "total": 4},
        ):
            data = ContabilizacionMasivaService.resumen(user_masiva)
        assert data["requiere_pregunta_pre_modulo"] is True
        assert data["pendientes_pre_modulo"] == 4
        assert data["preferencia_pre_modulo"] is None

    def test_nc_inventario_hereda_interfaz_es_candidato_masiva(self):
        modo_interfaz = ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_contabilidad=modo_interfaz,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.SIN_INTERFAZ,
        )
        factura = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=factura,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_contabilidad=PENDIENTE_CONTABILIDAD,
        )
        DocumentoItemFactory(documento=nc)
        assert ContabilizacionMasivaService._documento_inv_candidato(nc) is True

    def test_registro_cxc_nota_debito_aplica_en_masiva(self):
        TipoComprobanteFactory(activo=True, cxc_recibo_de_caja=True)
        recibo = type(
            "ReciboStub",
            (),
            {"tipo_documento_recibo": "nota_debito"},
        )()
        assert (  # pylint: disable=protected-access
            ContabilizacionMasivaService._registro_aplica_contabilizacion_masiva(
                recibo,
                ORIGEN_CXC,
            )
            is True
        )


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestContabilizacionMasivaApi:
    def test_ejecutar_api_devuelve_409_pregunta(self, user_masiva):
        with patch(PATCH_EMPRESA, return_value=1), patch(
            PATCH_MODULO, return_value=True
        ), patch.object(
            ContabilizacionMasivaService,
            "_conteos_pendientes",
            return_value={"estandar": 0, "pre_modulo": 2, "total": 2},
        ):
            factory = APIRequestFactory()
            request = factory.post(
                "/api/contabilidad/eventos-cola/contabilizacion-masiva/ejecutar/",
                {},
                format="json",
            )
            force_authenticate(request, user=user_masiva)
            response = EventoColaContabilidadViewSet.as_view(
                {"post": "contabilizacion_masiva_ejecutar"}
            )(request)

        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.data["errors"][0]["code"] == "CONT_EVT_010"
