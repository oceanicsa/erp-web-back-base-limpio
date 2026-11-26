"""Rutas API — facturación masiva (GET/PUT mismo url_path)."""

from rest_framework.routers import DefaultRouter

from ewoa.inventory.views.facturacion_masiva import FacturacionMasivaViewSet


def _ruta_base(url_path: str) -> dict[str, str] | None:
    router = DefaultRouter()
    router.register("facturacion-masiva", FacturacionMasivaViewSet, basename="fm-test")
    objetivo = f"^facturacion-masiva/{url_path}/$"
    for url in router.urls:
        if str(url.pattern) == objetivo:
            return dict(getattr(url.callback, "actions", {}))
    return None


def test_parametros_una_ruta_get_y_put():
    acciones = _ruta_base("parametros")
    assert acciones is not None
    assert acciones == {"get": "parametros", "put": "parametros"}


def test_terceros_una_ruta_get_y_post():
    acciones = _ruta_base("terceros")
    assert acciones is not None
    assert acciones == {"get": "terceros", "post": "terceros"}
