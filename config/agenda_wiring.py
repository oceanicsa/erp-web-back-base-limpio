"""
Registro app Agenda (evita tocar settings/base con E501 legado).
"""

AGENDA_APP = "ewoa.agenda.apps.AgendaConfig"
AGENDA_MIDDLEWARE = "ewoa.agenda.middleware.AgendaPublicTenantMiddleware"


def apply_agenda_wiring(*, installed_apps: list, middleware: list) -> None:
    if AGENDA_APP not in installed_apps:
        installed_apps.append(AGENDA_APP)
    if not middleware:
        return
    marker = "ewoa.facturacion_qr.middleware.FacturacionQrPublicTenantMiddleware"
    if AGENDA_MIDDLEWARE not in middleware:
        try:
            idx = middleware.index(marker)
            middleware.insert(idx + 1, AGENDA_MIDDLEWARE)
        except ValueError:
            middleware.append(AGENDA_MIDDLEWARE)
