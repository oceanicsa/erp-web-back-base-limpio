from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, reverse_lazy
from django.views import defaults as default_views
from django.views.generic.base import RedirectView, TemplateView
from rest_framework.authtoken.views import obtain_auth_token

from ewoa.core.views.admin_back_proxy import AdminBackProxyView

# Servir archivos estáticos cuando se accede directamente a Django (desarrollo/testing)
# En producción, estos archivos se sirven a través de nginx/Traefik
static_urlpatterns = []
if settings.DEBUG or getattr(settings, "TESTING", False):
    from django.urls import re_path  # pylint: disable=ungrouped-imports
    from django.views.static import serve

    # Servir archivos estáticos directamente desde STATIC_ROOT
    # Solo cuando se accede directamente a Django (no a través de nginx)
    static_urlpatterns = [
        re_path(
            r"^static/(?P<path>.*)$", serve, {"document_root": settings.STATIC_ROOT}
        ),
    ]

urlpatterns = [
    path("", RedirectView.as_view(url=reverse_lazy("admin:index"))),
    path(
        "api-admin/<path:subpath>",
        AdminBackProxyView.as_view(),
        name="admin-back-proxy",
    ),
    path("home", TemplateView.as_view(template_name="pages/home.html"), name="home"),
    path("grappelli/", include("grappelli.urls")),  # grappelli URLS
    # Django Admin, use {% url 'admin:index' %}
    path(settings.ADMIN_URL, admin.site.urls),
    # User management
    path("users/", include("ewoa.users.urls", namespace="users")),
    path("core/", include("ewoa.core.urls", namespace="core")),
    path("common/", include("ewoa.common.urls", namespace="common")),
    path("accounts/", include("allauth.urls")),
    # Your stuff: custom urls includes go here
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# Agregar URLs estáticas al principio para que tengan prioridad
urlpatterns = static_urlpatterns + urlpatterns

# API URLS
urlpatterns += [
    # API base url
    path("api/", include("config.api_router")),
    path("api/", include("config.google_login_compat")),
    # DRF auth token
    path("auth-token/", obtain_auth_token),
    path("", include("ewoa.mcp.urls")),
    path("", include("ewoa.mcp_oceanic.urls")),
]

if settings.DEBUG:
    # This allows the error pages to be debugged during development, just visit
    # these url in browser to see how these error pages look like.
    urlpatterns += [
        path(
            "400/",
            default_views.bad_request,
            kwargs={"exception": Exception("Bad Request!")},
        ),
        path(
            "403/",
            default_views.permission_denied,
            kwargs={"exception": Exception("Permission Denied")},
        ),
        path(
            "404/",
            default_views.page_not_found,
            kwargs={"exception": Exception("Page not Found")},
        ),
        path("500/", default_views.server_error),
    ]
    if "debug_toolbar" in settings.INSTALLED_APPS:
        import debug_toolbar

        urlpatterns = [path("__debug__/", include(debug_toolbar.urls))] + urlpatterns
