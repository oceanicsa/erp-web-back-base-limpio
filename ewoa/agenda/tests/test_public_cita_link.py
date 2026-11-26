"""Cita pública (link) sin usuario autenticado."""

import pytest

from ewoa.agenda.constants import CitaOrigenChoices
from ewoa.agenda.services.cita_service import AgendaCitaService
from ewoa.common.models.tercero import Tercero


@pytest.mark.django_db
def test_crear_cita_origen_link_sin_usuario(agenda_cita_base):
    """Checkout público: resolve tercero con actor QR, sin user de sesión."""
    resultado = AgendaCitaService.crear(
        user=None,
        origen=CitaOrigenChoices.LINK,
        documento_identidad="901555666",
        celular="3005556677",
        **agenda_cita_base,
    )
    assert resultado["cita"].origen == CitaOrigenChoices.LINK
    assert resultado["cita"].tercero_id is not None
    assert Tercero.objects.filter(identificacion="901555666").exists()
