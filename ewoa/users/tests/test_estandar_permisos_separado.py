"""
Grupo Estándar incluye permisos operativos del módulo Separados.
"""

import pytest
from django.contrib.auth.models import Group

from ewoa.users.services.user_role_service import sync_role_groups

PERMISOS_SEPARADO = (
    "add_documentopago",
    "view_documentopago",
    "change_documentopago",
    "add_documento",
    "view_documento",
    "change_documento",
    "add_documentoseparadoabono",
    "view_documentoseparadoabono",
    "change_documentoseparadoabono",
    "add_documentoinventariocompromiso",
    "view_documentoinventariocompromiso",
    "change_documentoinventariocompromiso",
)


@pytest.mark.django_db
def test_grupo_estandar_incluye_permisos_separado():
    sync_role_groups("default")
    estandar = Group.objects.using("default").get(name="Estandar")
    codenames = set(
        estandar.permissions.using("default").values_list("codename", flat=True)
    )
    faltantes = [c for c in PERMISOS_SEPARADO if c not in codenames]
    assert not faltantes, f"Faltan en Estándar: {faltantes}"
