from typing import Optional

from django.db.models import QuerySet

from ewoa.informes_personalizables.models import EstructuraInforme


def listar_por_usuario(usuario) -> QuerySet[EstructuraInforme]:
    return EstructuraInforme.objects.filter(usuario=usuario, activo=True)


def obtener_de_usuario(usuario, estructura_id: int) -> Optional[EstructuraInforme]:
    return EstructuraInforme.objects.filter(
        pk=estructura_id, usuario=usuario, activo=True
    ).first()
