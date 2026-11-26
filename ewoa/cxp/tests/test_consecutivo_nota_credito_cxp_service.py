import pytest
from django.contrib.auth.models import Permission

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import ConsecutivoNotaCreditoCxp
from ewoa.cxp.serializers import ConsecutivoNotaCreditoCxpSerializer
from ewoa.cxp.services.consecutivo_nota_credito_cxp_service import (
    ConsecutivoNotaCreditoCxpService,
)
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory


def _grant_perm(user, codename: str):
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxp",
        content_type__model="consecutivonotacreditocxp",
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_create_consecutivo_nota_credito_ok():
    user = UserFactory()
    _grant_perm(user, "add_consecutivonotacreditocxp")
    bodega = BodegaFactory(activo=True)
    serializer = ConsecutivoNotaCreditoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": 10}
    )

    out = ConsecutivoNotaCreditoCxpService.create(user, serializer)

    assert out["message"] == "Consecutivo creado exitosamente"
    assert out["data"]["bodega"] == bodega.id
    assert out["data"]["consecutivo"] == 10


@pytest.mark.django_db
def test_create_rechaza_sin_permiso():
    user = UserFactory()
    bodega = BodegaFactory(activo=True)
    serializer = ConsecutivoNotaCreditoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": 10}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONNC_001"


@pytest.mark.django_db
def test_create_rechaza_bodega_no_existe():
    user = UserFactory()
    _grant_perm(user, "add_consecutivonotacreditocxp")
    serializer = ConsecutivoNotaCreditoCxpSerializer(
        data={"bodega": 999999, "consecutivo": 0}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "BOD_003"


@pytest.mark.django_db
def test_create_rechaza_bodega_inactiva():
    user = UserFactory()
    _grant_perm(user, "add_consecutivonotacreditocxp")
    bodega = BodegaFactory(activo=False)
    serializer = ConsecutivoNotaCreditoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": 0}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "BOD_007"


@pytest.mark.django_db
def test_create_rechaza_consecutivo_invalido():
    user = UserFactory()
    _grant_perm(user, "add_consecutivonotacreditocxp")
    bodega = BodegaFactory(activo=True)
    serializer = ConsecutivoNotaCreditoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": -1}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONNC_006"


@pytest.mark.django_db
def test_create_rechaza_bodega_duplicada():
    user = UserFactory()
    _grant_perm(user, "add_consecutivonotacreditocxp")
    bodega = BodegaFactory(activo=True)
    ConsecutivoNotaCreditoCxp.objects.create(bodega=bodega, consecutivo=1)
    serializer = ConsecutivoNotaCreditoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": 2}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONNC_002"


@pytest.mark.django_db
def test_update_rechaza_no_existe():
    user = UserFactory()
    _grant_perm(user, "view_consecutivonotacreditocxp")
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.get_by_id(user, 999999)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONNC_003"


@pytest.mark.django_db
def test_update_rechaza_consecutivo_invalido():
    user = UserFactory()
    _grant_perm(user, "change_consecutivonotacreditocxp")
    bodega = BodegaFactory(activo=True)
    obj = ConsecutivoNotaCreditoCxp.objects.create(bodega=bodega, consecutivo=1)
    serializer = ConsecutivoNotaCreditoCxpSerializer(
        obj, data={"bodega": bodega.id, "consecutivo": -5}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.update(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONNC_006"


@pytest.mark.django_db
def test_update_rechaza_bodega_inactiva_si_se_envia():
    user = UserFactory()
    _grant_perm(user, "change_consecutivonotacreditocxp")
    bodega_activa = BodegaFactory(activo=True)
    bodega_inactiva = BodegaFactory(activo=False)
    obj = ConsecutivoNotaCreditoCxp.objects.create(bodega=bodega_activa, consecutivo=1)
    serializer = ConsecutivoNotaCreditoCxpSerializer(
        obj, data={"bodega": bodega_inactiva.id, "consecutivo": 2}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.update(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "BOD_007"


@pytest.mark.django_db
def test_delete_rechaza_no_existe():
    user = UserFactory()
    _grant_perm(user, "delete_consecutivonotacreditocxp")
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.delete(user, 999999)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONNC_003"


@pytest.mark.django_db
def test_delete_all_ok_no_quedan_registros(rf):
    user = UserFactory()
    _grant_perm(user, "delete_consecutivonotacreditocxp")
    ConsecutivoNotaCreditoCxp.objects.create(
        bodega=BodegaFactory(activo=True), consecutivo=1
    )
    ConsecutivoNotaCreditoCxp.objects.create(
        bodega=BodegaFactory(activo=True), consecutivo=2
    )
    request = rf.post("/api/cxp/consecutivo-nota-credito/delete-all")
    request.user = user

    out = ConsecutivoNotaCreditoCxpService.delete_all(request)

    assert out["message"] == "Consecutivos eliminados exitosamente"
    assert ConsecutivoNotaCreditoCxp.objects.count() == 0


@pytest.mark.django_db
def test_delete_all_rechaza_sin_permiso(rf):
    user = UserFactory()
    ConsecutivoNotaCreditoCxp.objects.create(
        bodega=BodegaFactory(activo=True), consecutivo=1
    )
    request = rf.post("/api/cxp/consecutivo-nota-credito/delete-all")
    request.user = user

    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.delete_all(request)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONNC_001"


@pytest.mark.django_db
def test_list_requiere_permiso_view():
    user = UserFactory()
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.list_all(user)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONNC_001"


@pytest.mark.django_db
def test_retrieve_requiere_permiso_view():
    user = UserFactory()
    bodega = BodegaFactory(activo=True)
    obj = ConsecutivoNotaCreditoCxp.objects.create(bodega=bodega, consecutivo=3)
    with pytest.raises(CxpError) as exc:
        ConsecutivoNotaCreditoCxpService.get_by_id(user, obj.id)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONNC_001"
