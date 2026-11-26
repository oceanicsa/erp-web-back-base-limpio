"""Auditoría de consumo mensual — Consultas DIAN (BD tenant)."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _


class ConsultasDianAuditoria(models.Model):
    """Registro de cada consulta DIAN ejecutada contra el RPA."""

    tipo_consulta = models.CharField(
        _("tipo de consulta"),
        max_length=32,
        db_index=True,
    )
    empresa_id = models.PositiveIntegerField(
        _("ID empresa"),
        null=True,
        blank=True,
        db_index=True,
    )
    usuario_id = models.PositiveIntegerField(
        _("ID usuario"),
        null=True,
        blank=True,
    )
    exito = models.BooleanField(_("éxito"), default=True)
    tiempo_respuesta_ms = models.PositiveIntegerField(
        _("tiempo de respuesta (ms)"),
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(_("fecha"), auto_now_add=True, db_index=True)

    class Meta:
        app_label = "contabilidad"
        verbose_name = _("auditoría consulta DIAN")
        verbose_name_plural = _("auditorías consultas DIAN")
        db_table = "ctp_consultas_dian_auditoria"

    def __str__(self) -> str:
        estado = "exitoso" if self.exito else "fallido"
        return (
            f"ConsultasDianAuditoria({self.tipo_consulta}, {estado}, {self.created_at})"
        )

    @classmethod
    def registrar(
        cls,
        *,
        tipo_consulta: str,
        usuario_id: int | None,
        empresa_id: int | None = None,
        exito: bool = True,
        tiempo_respuesta_ms: int | None = None,
    ) -> None:
        cls.objects.create(
            tipo_consulta=tipo_consulta,
            usuario_id=usuario_id,
            empresa_id=empresa_id,
            exito=exito,
            tiempo_respuesta_ms=tiempo_respuesta_ms,
        )

    @classmethod
    def consumo_mes_actual(cls) -> int:
        from django.utils import timezone

        inicio = timezone.now().replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        return cls.objects.filter(created_at__gte=inicio, exito=True).count()
