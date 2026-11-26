"""Router de BD solo para pytest (settings ``config.settings.test``).

En producción, ``facturacion_qr`` (salvo el índice público) vive en la BD tenant. Pytest
usa una sola BD ``default`` (``test_*``), sin alias ``empresa_*`` real; el router de
producción bloquea migraciones y lecturas tenant en ``default``.
"""

from ewoa.core.routers import DynamicDatabaseRouter


class TestingDynamicDatabaseRouter(DynamicDatabaseRouter):
    """
    Misma lógica que producción, excepto ``facturacion_qr`` en la BD de prueba.
    """

    def db_for_read(self, model, **hints):
        if model._meta.app_label == "facturacion_qr":
            if model._meta.model_name == "facturacionqrpublictokenindex":
                return "default"
            return "default"
        if model._meta.app_label == "agenda":
            return "default"
        if model._meta.app_label == "integraciones":
            if model._meta.model_name == "integracioncliente":
                return "default"
            return "default"
        return super().db_for_read(model, **hints)

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if app_label == "facturacion_qr":
            return db == "default"
        if app_label == "agenda":
            return db == "default"
        if app_label == "integraciones":
            return db == "default"
        return super().allow_migrate(db, app_label, model_name=model_name, **hints)
