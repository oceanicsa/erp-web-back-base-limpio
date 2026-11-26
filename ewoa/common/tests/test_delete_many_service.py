import pytest

from ewoa.common.services.delete_many_service import DeleteManyService


class _FakeServiceSingleDelete:
    deleted = []

    @staticmethod
    def validate_permissions(user, action):
        return True

    @staticmethod
    def delete_item(user, item_id):
        _FakeServiceSingleDelete.deleted.append(item_id)
        return {"ok": True}


class _FakeServiceAmbiguous:
    @staticmethod
    def delete_a(user, item_id):
        return None

    @staticmethod
    def delete_b(user, item_id):
        return None


def test_parse_ids_deduplica_y_valida():
    request = type(
        "Request",
        (),
        {"data": {"ids": [1, 2, 2, "3", 0, "x"]}},
    )()

    assert DeleteManyService.parse_ids(request) == [1, 2, 3]


def test_resolve_delete_one_method_con_un_solo_candidato():
    handler = DeleteManyService.resolve_delete_one_method(_FakeServiceSingleDelete)
    assert handler is _FakeServiceSingleDelete.delete_item


def test_resolve_delete_one_method_con_eliminar():
    class _FakeEliminar:
        @staticmethod
        def eliminar(user, item_id):
            return None

    handler = DeleteManyService.resolve_delete_one_method(_FakeEliminar)
    assert handler is _FakeEliminar.eliminar


def test_resolve_delete_one_method_bulk_delete_method_eliminar():
    class _FakeBulk:
        bulk_delete_method = "eliminar"

        @staticmethod
        def eliminar(user, item_id):
            return None

        @staticmethod
        def delete_other(user, item_id):
            return None

    handler = DeleteManyService.resolve_delete_one_method(_FakeBulk)
    assert handler is _FakeBulk.eliminar


def test_resolve_delete_one_method_ambiguo_lanza_error():
    with pytest.raises(AttributeError):
        DeleteManyService.resolve_delete_one_method(_FakeServiceAmbiguous)


def test_normalize_failure_detail_desde_nomina_error_detail():
    class _FakeNominaExc(Exception):
        def __init__(self):
            self.detail = {
                "message": "No se puede eliminar el empleado porque tiene contratos asociados",
                "errors": [
                    {
                        "code": "NOM_005",
                        "message": "No se puede eliminar el empleado porque tiene contratos asociados",
                        "solution": "Retire las dependencias asociadas antes de eliminar",
                        "field": "id",
                    }
                ],
            }

    normalized = DeleteManyService._normalize_failure_detail(_FakeNominaExc())
    assert normalized["message"].startswith("No se puede eliminar el empleado")
    assert normalized["errors"][0]["code"] == "NOM_005"
    assert isinstance(normalized["errors"], list)


def test_normalize_errors_for_payload_desde_envelope_anidado():
    detail = {
        "message": "Error al eliminar producto",
        "errors": [
            {
                "code": "PRO_009",
                "message": "El Producto ya fue utilizado no es posible eliminarlo.",
                "solution": "Recomendamos dejarlo inactivo.",
                "field": "producto",
            }
        ],
    }
    normalized = DeleteManyService.normalize_errors_for_payload(detail)
    assert len(normalized) == 1
    assert normalized[0]["code"] == "PRO_009"


@pytest.mark.django_db
def test_delete_many_for_service_falla_todo_con_envelope_negocio(monkeypatch):
    monkeypatch.setattr(
        "ewoa.common.services.delete_many_service.create_log_manual",
        lambda **kwargs: None,
    )

    class _BlockedService:
        bulk_delete_method = "eliminar"

        @staticmethod
        def eliminar(user, item_id):
            exc = Exception("blocked")
            exc.detail = {
                "message": "No se puede eliminar el contrato porque tiene historial de sueldos",
                "errors": [
                    {
                        "code": "NOM_006",
                        "message": "No se puede eliminar el contrato porque tiene historial de sueldos",
                        "solution": "Corrija los datos e intente nuevamente",
                        "field": "contrato",
                    }
                ],
            }
            exc.status_code = 400
            raise exc

    request = type(
        "Request",
        (),
        {
            "data": {"ids": [1, 2]},
            "user": type(
                "User",
                (),
                {"id": 1, "username": "tester", "is_authenticated": True},
            )(),
        },
    )()

    from ewoa.common.services.delete_many_service import DeleteManyFailedError

    with pytest.raises(DeleteManyFailedError) as raised:
        DeleteManyService.delete_many_for_service(
            request,
            _BlockedService,
            model_name_plural="contratos",
        )

    payload = raised.value.payload
    assert payload["errors"][0]["code"] == "NOM_006"
    assert payload["data"]["eliminados"] == 0
    assert payload["data"]["no_eliminados"] == 2
    assert "historial de sueldos" in payload["message"]


@pytest.mark.django_db
def test_delete_many_for_service_elimina_en_una_sola_peticion(monkeypatch):
    monkeypatch.setattr(
        "ewoa.common.services.delete_many_service.create_log_manual",
        lambda **kwargs: None,
    )
    _FakeServiceSingleDelete.deleted = []
    request = type(
        "Request",
        (),
        {
            "data": {"ids": [10, 11, 12]},
            "user": type(
                "User",
                (),
                {"id": 1, "username": "tester", "is_authenticated": True},
            )(),
        },
    )()

    result = DeleteManyService.delete_many_for_service(
        request,
        _FakeServiceSingleDelete,
        model_name_plural="items",
    )

    assert result["data"]["eliminados"] == 3
    assert result["data"]["no_eliminados"] == 0
    assert _FakeServiceSingleDelete.deleted == [10, 11, 12]


class _FakeServiceAlwaysFails:
    @staticmethod
    def validate_permissions(user, action):
        return True

    @staticmethod
    def delete_item(user, item_id):
        exc = Exception("fail")
        exc.detail = {
            "message": "Error al eliminar producto",
            "errors": [
                {
                    "code": "PRO_009",
                    "message": (
                        "El Producto ya fue utilizado no es posible eliminarlo."
                    ),
                    "solution": "Recomendamos dejarlo inactivo.",
                    "field": "producto",
                }
            ],
        }
        raise exc


def test_delete_many_for_service_expone_errors_como_lista(monkeypatch):
    from ewoa.common.services.delete_many_service import DeleteManyFailedError

    monkeypatch.setattr(
        "ewoa.common.services.delete_many_service.create_log_manual",
        lambda **kwargs: None,
    )
    request = type(
        "Request",
        (),
        {
            "data": {"ids": [1, 2]},
            "user": type(
                "User",
                (),
                {"id": 1, "username": "tester", "is_authenticated": True},
            )(),
        },
    )()

    with pytest.raises(DeleteManyFailedError) as exc_info:
        DeleteManyService.delete_many_for_service(
            request,
            _FakeServiceAlwaysFails,
            model_name_plural="productos",
        )

    payload = exc_info.value.payload
    assert isinstance(payload["errors"], list)
    assert payload["errors"][0]["code"] == "PRO_009"
    assert "utilizado" in payload["message"]
