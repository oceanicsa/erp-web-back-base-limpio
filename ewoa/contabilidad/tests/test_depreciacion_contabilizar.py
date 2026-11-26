"""Pruebas — contabilización de depreciaciones (Fase 2)."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion
from ewoa.contabilidad.models.depreciacion_periodo import DepreciacionPeriodo
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.services.depreciacion_constants import (
    EstadoDepreciacionPeriodoChoices,
)
from ewoa.contabilidad.services.depreciacion_contabilizar_service import (
    DepreciacionContabilizarService,
)
from ewoa.contabilidad.services.depreciacion_service import DepreciacionPeriodoService
from ewoa.contabilidad.tests.factories import (
    ActivoFijoDepreciacionFactory,
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory

User = get_user_model()

pytestmark = pytest.mark.django_db


def _usuario_contador_depreciacion():
    user = User.objects.create_user(
        username="cont_dep", email="cont_dep@test.com", password="test"
    )
    ct_activo = ContentType.objects.get_for_model(ActivoFijoDepreciacion)
    ct_doc = ContentType.objects.get_for_model(DocumentoCt)
    ct_item = ContentType.objects.get_for_model(DocumentoCtItem)
    perms = Permission.objects.filter(
        codename__in=[
            "depreciacionperiodo_generate",
            "depreciacionperiodo_account",
            "add_documentoct",
            "change_documentoct",
            "add_documentoctitem",
        ],
        content_type__in=[ct_activo, ct_doc, ct_item],
    )
    user.user_permissions.set(perms)
    user.is_staff = True
    user.save()
    return user


def _entorno_contabilizar(*, anio=2025, mes=3, prefijo="DP1"):
    PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo=prefijo)
    tipo = TipoComprobanteFactory(
        codigo="DP",
        activo=True,
        clase_documento=ClaseDocumentoComprobanteChoices.DEPRECIACION,
    )
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo,
        bodega=bodega,
        consecutivo=1,
    )
    return bodega, tipo


class TestDepreciacionContabilizar:
    def test_contabilizar_genera_documento_y_marca_periodos(self):
        user = _usuario_contador_depreciacion()
        bodega, _tipo = _entorno_contabilizar()
        activo = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("120000"),
            valor_residual=Decimal("0"),
            vida_util_meses=12,
            valor_libros=Decimal("120000"),
        )

        DepreciacionPeriodoService.guardar_periodo(
            user, anio=2025, mes=3, activo_ids=[activo.id]
        )

        resultado = DepreciacionContabilizarService.contabilizar_periodo(
            user,
            anio=2025,
            mes=3,
            prefijo=bodega.prefijo,
        )

        assert resultado["cantidad"] == 1
        assert len(resultado["documentos"]) == 1
        doc_id = resultado["documentos"][0]["documento_ct_id"]
        assert DocumentoCt.objects.filter(pk=doc_id).exists()

        periodo = DepreciacionPeriodo.objects.get(activo_fijo=activo, anio=2025, mes=3)
        assert periodo.estado == EstadoDepreciacionPeriodoChoices.CONTABILIZADO
        assert periodo.documento_ct_id == doc_id

        items = DocumentoCtItem.objects.filter(documento_id=doc_id)
        assert items.count() == 2

    def test_sin_periodos_pendientes_dep_012(self):
        user = _usuario_contador_depreciacion()
        bodega, _ = _entorno_contabilizar()

        from ewoa.contabilidad.errors.errores_depreciacion import (
            DepreciacionSinPeriodosPendientesError,
        )

        with pytest.raises(DepreciacionSinPeriodosPendientesError):
            DepreciacionContabilizarService.contabilizar_periodo(
                user,
                anio=2025,
                mes=3,
                prefijo=bodega.prefijo,
            )
