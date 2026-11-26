"""Bloqueo de mutaciones en inventario cuando el documento ya está interfazado a CxC (DOC FUN)."""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.errors.errores_documento import (
    DocumentoInterfazCxcBloqueaMutacionError,
)
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoInterfazCxcChoices,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _user_con_delete_documento():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="delete_documento",
        content_type__app_label="inventory",
        content_type__model="documento",
    )
    user.user_permissions.add(perm)
    return user


@pytest.mark.django_db
def test_delete_documento_rechaza_si_interfazado_cxc():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=TerceroFactory(activo=True),
        forma_de_pago=FormaDePagoFactory(activo=True),
        fecha=date(2026, 4, 5),
        estado_interfaz_cxc=EstadoInterfazCxcChoices.INTERFAZADO,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        tot_gran_total=Decimal("1.00"),
        anulado=False,
    )
    user = _user_con_delete_documento()

    with pytest.raises(DocumentoInterfazCxcBloqueaMutacionError) as exc:
        DocumentoService.delete_documento(user, doc.id)

    assert exc.value.detail["errors"][0]["code"] == "DOCINV_CXC_001"
    assert "eliminar" in exc.value.detail["errors"][0]["message"].lower()
