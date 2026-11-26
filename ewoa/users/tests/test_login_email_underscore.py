"""Login con correos que incluyen guion bajo en la parte local."""

import pytest
from django.contrib.auth import get_user_model

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.users.api.serializers import LoginSerializer

User = get_user_model()


@pytest.mark.django_db
def test_login_correo_con_guion_bajo_sin_nit_resuelve_empresa_unica(configuracion_db):
    """
    Correos como rafael_mejia1@dominio.com no deben confundirse con prefijo empresa.
    Si solo hay una cuenta 378_correo@..., el login sin NIT debe resolverla.
    """
    empresa = SuscriptorEmpresaFactory()

    email_base = "usuario_test_guion_1@hotmail.com"
    prefixed_email = f"{empresa.id}_{email_base}"
    password = "PruebaLogin01."

    user = User.all_objects.create(
        username=f"{empresa.id}_usuario_test_guion_1",
        email=prefixed_email,
        empresa_id=empresa.id,
        is_active=True,
    )
    user.set_password(password)
    user.save(update_fields=["password"])

    serializer = LoginSerializer(data={"username": email_base, "password": password})
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["user"].pk == user.pk

    user.delete()
