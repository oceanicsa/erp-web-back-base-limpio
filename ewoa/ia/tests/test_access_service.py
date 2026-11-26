from ewoa.ia.services.access_service import normalize_usuarios_habilitados_ids


def test_normalize_usuarios_habilitados_ids_lista():
    assert normalize_usuarios_habilitados_ids([1, 2, "3"]) == [1, 2, 3]


def test_normalize_usuarios_habilitados_ids_entero_unico():
    assert normalize_usuarios_habilitados_ids(13) == [13]


def test_normalize_usuarios_habilitados_ids_vacio():
    assert normalize_usuarios_habilitados_ids(None) == []
    assert normalize_usuarios_habilitados_ids([]) == []
