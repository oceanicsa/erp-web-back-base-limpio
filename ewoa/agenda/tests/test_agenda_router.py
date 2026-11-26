"""
allow_migrate agenda — tablas en tenant salvo índice en default.
"""

from django.test import override_settings

from ewoa.core.routers import DynamicDatabaseRouter


@override_settings(ADMIN_DB_AS_DEFAULT=True)
def test_allow_migrate_agenda_tenant():
    router = DynamicDatabaseRouter()
    assert router.allow_migrate("empresa_1", "agenda", "cita") is True
    assert router.allow_migrate("default", "agenda", "cita") is False
    assert router.allow_migrate("default", "agenda", "agendapublictokenindex") is True
    assert (
        router.allow_migrate("empresa_1", "agenda", "agendapublictokenindex") is False
    )
