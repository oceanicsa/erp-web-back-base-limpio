import pytest
from django.contrib.auth.models import Permission

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import ConsecutivoEgresoCxp
from ewoa.cxp.serializers import ConsecutivoEgresoCxpSerializer
from ewoa.cxp.services.consecutivo_egreso_cxp_service import ConsecutivoEgresoCxpService
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory


def _grant_perm(user, codename: str):
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxp",
        content_type__model="consecutivoegresocxp",
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_create_consecutivo_egreso_ok():
    user = UserFactory()
    _grant_perm(user, "add_consecutivoegresocxp")
    bodega = BodegaFactory(activo=True)
    serializer = ConsecutivoEgresoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": 10}
    )

    out = ConsecutivoEgresoCxpService.create(user, serializer)

    assert out["message"] == "Consecutivo creado exitosamente"
    assert out["data"]["bodega"] == bodega.id
    assert out["data"]["consecutivo"] == 10


@pytest.mark.django_db
def test_create_rechaza_sin_permiso():
    user = UserFactory()
    bodega = BodegaFactory(activo=True)
    serializer = ConsecutivoEgresoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": 10}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONEG_001"


@pytest.mark.django_db
def test_create_rechaza_bodega_no_existe():
    user = UserFactory()
    _grant_perm(user, "add_consecutivoegresocxp")
    serializer = ConsecutivoEgresoCxpSerializer(
        data={"bodega": 999999, "consecutivo": 0}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "BOD_003"


@pytest.mark.django_db
def test_create_rechaza_bodega_inactiva():
    user = UserFactory()
    _grant_perm(user, "add_consecutivoegresocxp")
    bodega = BodegaFactory(activo=False)
    serializer = ConsecutivoEgresoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": 0}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "BOD_007"


@pytest.mark.django_db
def test_create_rechaza_consecutivo_invalido():
    user = UserFactory()
    _grant_perm(user, "add_consecutivoegresocxp")
    bodega = BodegaFactory(activo=True)
    serializer = ConsecutivoEgresoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": -1}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONEG_006"


@pytest.mark.django_db
def test_create_rechaza_bodega_duplicada():
    user = UserFactory()
    _grant_perm(user, "add_consecutivoegresocxp")
    bodega = BodegaFactory(activo=True)
    ConsecutivoEgresoCxp.objects.create(bodega=bodega, consecutivo=1)
    serializer = ConsecutivoEgresoCxpSerializer(
        data={"bodega": bodega.id, "consecutivo": 2}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.create(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONEG_002"


@pytest.mark.django_db
def test_update_rechaza_no_existe():
    user = UserFactory()
    _grant_perm(user, "view_consecutivoegresocxp")
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.get_by_id(user, 999999)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONEG_003"


@pytest.mark.django_db
def test_update_rechaza_consecutivo_invalido():
    user = UserFactory()
    _grant_perm(user, "change_consecutivoegresocxp")
    bodega = BodegaFactory(activo=True)
    obj = ConsecutivoEgresoCxp.objects.create(bodega=bodega, consecutivo=1)
    serializer = ConsecutivoEgresoCxpSerializer(
        obj, data={"bodega": bodega.id, "consecutivo": -5}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.update(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONEG_006"


@pytest.mark.django_db
def test_update_rechaza_bodega_inactiva_si_se_envia():
    user = UserFactory()
    _grant_perm(user, "change_consecutivoegresocxp")
    bodega_activa = BodegaFactory(activo=True)
    bodega_inactiva = BodegaFactory(activo=False)
    obj = ConsecutivoEgresoCxp.objects.create(bodega=bodega_activa, consecutivo=1)
    serializer = ConsecutivoEgresoCxpSerializer(
        obj, data={"bodega": bodega_inactiva.id, "consecutivo": 2}
    )
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.update(user, serializer)
    assert exc.value.detail["errors"][0]["code"] == "BOD_007"


@pytest.mark.django_db
def test_delete_rechaza_no_existe():
    user = UserFactory()
    _grant_perm(user, "delete_consecutivoegresocxp")
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.delete(user, 999999)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONEG_003"


@pytest.mark.django_db
def test_delete_all_ok_no_quedan_registros(rf):
    user = UserFactory()
    _grant_perm(user, "delete_consecutivoegresocxp")
    ConsecutivoEgresoCxp.objects.create(
        bodega=BodegaFactory(activo=True), consecutivo=1
    )
    ConsecutivoEgresoCxp.objects.create(
        bodega=BodegaFactory(activo=True), consecutivo=2
    )
    request = rf.post("/api/cxp/consecutivo-egreso/delete-all")
    request.user = user

    out = ConsecutivoEgresoCxpService.delete_all(request)

    assert out["message"] == "Consecutivos eliminados exitosamente"
    assert ConsecutivoEgresoCxp.objects.count() == 0


@pytest.mark.django_db
def test_delete_all_rechaza_sin_permiso(rf):
    user = UserFactory()
    ConsecutivoEgresoCxp.objects.create(
        bodega=BodegaFactory(activo=True), consecutivo=1
    )
    request = rf.post("/api/cxp/consecutivo-egreso/delete-all")
    request.user = user

    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.delete_all(request)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONEG_001"


@pytest.mark.django_db
def test_list_requiere_permiso_view():
    user = UserFactory()
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.list_all(user)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONEG_001"


@pytest.mark.django_db
def test_retrieve_requiere_permiso_view():
    user = UserFactory()
    bodega = BodegaFactory(activo=True)
    obj = ConsecutivoEgresoCxp.objects.create(bodega=bodega, consecutivo=3)
    with pytest.raises(CxpError) as exc:
        ConsecutivoEgresoCxpService.get_by_id(user, obj.id)
    assert exc.value.detail["errors"][0]["code"] == "CXPCONEG_001"
