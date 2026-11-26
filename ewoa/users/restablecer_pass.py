from django.contrib.auth import get_user_model
from django.db import models

User = get_user_model()


class RestablecerPassChoices(models.TextChoices):
    PENDIENTE = "PENDIENTE"
    CANCELADO = "CANCELADO"
    PROCESADO = "PROCESADO"


HORAS_VIGENCIA_ENLACE_RESTABLECIMIENTO = 4


class RestablecerPass(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    fecha_solicitud = models.DateTimeField(auto_now_add=True)
    token = models.CharField(max_length=255)
    expiracion = models.DateTimeField()
    fecha_restablecido = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(
        max_length=20,
        choices=RestablecerPassChoices.choices,
        default=RestablecerPassChoices.PENDIENTE,
    )
    # True = primer acceso (correo bienvenida usuario nuevo). False = olvidé mi contraseña.
    es_activacion_inicial = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.user.email} - {self.fecha_solicitud} - {self.estado}"

    class Meta:
        app_label = "users"
        verbose_name = "Restablecer contraseña"
        verbose_name_plural = "Restablecer contraseñas"

    @property
    def nombre_espanol(self):
        return "Restablecer contraseña"
