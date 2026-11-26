from ewoa.informes_personalizables.models import EstructuraInforme
from ewoa.users.tests.factories import UserFactory


def estructura_payload(**overrides):
    data = {
        "nombre": "Terceros activos",
        "tabla_base": "terceros",
        "campos": [
            {"key": "identificacion", "orden": 0},
            {"key": "nombre", "orden": 1},
        ],
        "filtros_habilitados": ["ciudad_id"],
        "filtros_default": {},
    }
    data.update(overrides)
    return data


def crear_estructura(usuario=None, **overrides):
    usuario = usuario or UserFactory()
    payload = estructura_payload(**overrides)
    return EstructuraInforme.objects.create(usuario=usuario, **payload), usuario
