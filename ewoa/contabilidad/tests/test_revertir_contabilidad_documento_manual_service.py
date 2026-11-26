"""
Reversión manual de contabilidad desde documento inventario.
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

from unittest.mock import patch

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
)
from ewoa.contabilidad.services.revertir_contabilidad_documento_manual_service import (
    RevertirContabilidadDocumentoManualService,
)
from ewoa.contabilidad.tests.test_revertir_contabilidad_service import (
    PATCH_EMPRESA,
    PATCH_MODULO,
    PATCH_TENANT_DB,
    _contabilizar_documento,
    _setup_documento_contabilizable,
    _user_contabilidad,
)
from ewoa.inventory.models.documentos import EstadoInterfazContabilidadChoices

PATCH_TENANT_RESOLVE = (
    "ewoa.contabilidad.services.revertir_contabilidad_documento_manual_service."
    "resolve_tenant_db_alias"
)


@pytest.fixture
def tenant_db_default():
    with (
        patch(PATCH_TENANT_DB, return_value="default"),
        patch(PATCH_TENANT_RESOLVE, return_value="default"),
    ):
        yield


@pytest.fixture
def empresa_contabilidad():
    with (
        patch(PATCH_EMPRESA, return_value=1),
        patch(PATCH_MODULO, return_value=True),
        patch(
            "ewoa.contabilidad.services.revertir_contabilidad_documento_manual_service."
            "_modulo_contabilidad_activo",
            return_value=True,
        ),
    ):
        yield


@pytest.mark.django_db
def test_revertir_manual_deja_documento_sin_interfazar(
    tenant_db_default, empresa_contabilidad
):
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    user = _user_contabilidad()
    doc, _ = _setup_documento_contabilizable(user)
    documento_ct = _contabilizar_documento(doc)
    assert documento_ct.anulado is False

    result = RevertirContabilidadDocumentoManualService.ejecutar(user, doc.pk)

    doc.refresh_from_db()
    documento_ct.refresh_from_db()
    assert doc.estado_interfaz_contabilidad == (
        EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
    )
    assert documento_ct.anulado is True
    assert result["data"]["documento_id"] == doc.pk


@pytest.mark.django_db
def test_revertir_manual_periodo_cerrado(tenant_db_default, empresa_contabilidad):
    from ewoa.common.models.periodo import Periodo

    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    user = _user_contabilidad()
    doc, _ = _setup_documento_contabilizable(user)
    _contabilizar_documento(doc)
    Periodo.objects.filter(anio=2026, mes=6).update(
        estado=EstadoPeriodoChoices.CERRADO,
    )

    with pytest.raises(ContabilizarDocumentoManualError) as exc_info:
        RevertirContabilidadDocumentoManualService.ejecutar(user, doc.pk)
    assert "período" in str(exc_info.value.detail).lower()
