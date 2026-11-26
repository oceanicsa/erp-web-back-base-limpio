"""
Sesión certificado_digital tras sync_user_plan_session.
"""

from ewoa.core.services.plan_session import sync_user_plan_session


def test_sync_user_plan_session_guarda_certificado_digital():
    class _Session:
        def __init__(self):
            self.data = {}
            self.modified = False

        def __setitem__(self, key, value):
            self.data[key] = value

        def __getitem__(self, key):
            return self.data[key]

        def get(self, key, default=None):
            return self.data.get(key, default)

    session = _Session()
    request = type("Req", (), {"session": session, "user": None})()
    payload = {
        "plan_suscripcion": {"id": 1},
        "requiere_modal_seleccion_plan": False,
        "certificado_digital": {"activo": True, "alerta": None},
    }
    sync_user_plan_session(request, payload)
    assert session.get("certificado_digital") == payload["certificado_digital"]
