"""Reparto de la app ``mcp`` entre la base global y la base de la empresa."""

from ewoa.core.routers import DynamicDatabaseRouter


def test_los_modelos_globales_de_mcp_van_a_default():
    router = DynamicDatabaseRouter()

    assert router.db_for_read(_modelo_falso("mcp", "mcpclient")) == "default"
    assert router.db_for_read(_modelo_falso("mcp", "mcpconexion")) == "default"
    assert router.db_for_read(_modelo_falso("mcp", "mcprefreshtoken")) == "default"


def test_la_auditoria_mcp_sigue_a_la_empresa_activa(monkeypatch):
    """La bitácora se resuelve por el mismo camino que ``ewoa.audit``.

    El plan pedía comprobar que la auditoría "no se fuerza a default". Con un
    único router registrado en ``DATABASE_ROUTERS``, devolver ``None`` sería
    equivalente a devolver ``default``: Django cae a ``DEFAULT_DB_ALIAS`` cuando
    ningún router opina. Por eso la comprobación útil es que la decisión se
    delega en el resolutor de tenant, y no que devuelva algo distinto de
    ``default`` (fuera de una petición no hay empresa y ese es el valor correcto).
    """
    _fijar_empresa_activa(monkeypatch, "empresa_42")
    router = DynamicDatabaseRouter()

    assert router.db_for_read(_modelo_falso("mcp", "mcpauditentry")) == "empresa_42"
    assert router.db_for_read(_modelo_falso("mcp", "mcpclient")) == "default"


def test_la_escritura_de_mcp_usa_el_mismo_reparto_que_la_lectura(monkeypatch):
    _fijar_empresa_activa(monkeypatch, "empresa_42")
    router = DynamicDatabaseRouter()

    assert router.db_for_write(_modelo_falso("mcp", "mcpconexion")) == "default"
    assert router.db_for_write(_modelo_falso("mcp", "mcpauditentry")) == "empresa_42"


def test_solo_default_migra_los_modelos_globales_de_mcp():
    router = DynamicDatabaseRouter()

    assert router.allow_migrate("default", "mcp", model_name="mcpclient") is True
    assert router.allow_migrate("empresa_42", "mcp", model_name="mcpclient") is False
    assert router.allow_migrate("empresa_42", "mcp", model_name="mcpconexion") is False
    assert (
        router.allow_migrate("empresa_42", "mcp", model_name="mcprefreshtoken") is False
    )
    assert router.allow_migrate("empresa_42", "mcp", model_name="mcpauditentry") is True


def test_el_enrutamiento_de_las_demas_apps_no_cambia(monkeypatch):
    """Guardia de regresión: la regla de ``mcp`` no debe mover a nadie más."""
    _fijar_empresa_activa(monkeypatch, "empresa_42")
    router = DynamicDatabaseRouter()

    assert router.db_for_read(_modelo_falso("sessions", "session")) == "default"
    assert router.db_for_read(_modelo_falso("core", "suscriptor")) == "default"
    assert router.db_for_read(_modelo_falso("core", "suscriptorempresa")) == "default"
    assert router.db_for_read(_modelo_falso("users", "user")) == "default"
    assert router.db_for_read(_modelo_falso("admin", "logentry")) == "default"
    assert router.db_for_read(_modelo_falso("pos_qr", "qrtabletokenindex")) == "default"
    assert router.db_for_read(_modelo_falso("audit", "logentry")) == "empresa_42"
    assert router.db_for_read(_modelo_falso("users", "logacceso")) == "empresa_42"
    assert router.db_for_read(_modelo_falso("inventory", "producto")) == "empresa_42"
    assert (
        router.allow_migrate("empresa_42", "inventory", model_name="producto") is True
    )
    assert router.allow_migrate("empresa_42", "audit", model_name="logentry") is True


def _fijar_empresa_activa(monkeypatch, alias: str) -> None:
    """Evita depender de thread locals y de conexiones reales al tenant."""
    monkeypatch.setattr(
        DynamicDatabaseRouter, "_get_database_for_user", lambda self: alias
    )


def _modelo_falso(app_label: str, model_name: str):
    class _Meta:
        pass

    _Meta.app_label = app_label
    _Meta.model_name = model_name

    class _Modelo:
        _meta = _Meta

    return _Modelo
