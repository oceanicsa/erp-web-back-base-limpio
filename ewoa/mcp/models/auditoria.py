from django.db import models


class McpAuditEntry(models.Model):
    """Bitácora de llamadas MCP. Vive en la base de datos de la empresa.

    ``usuario_id`` y ``empresa_id`` son enteros sueltos, no claves foráneas:
    ``users.User`` y ``core.SuscriptorEmpresa`` viven en la base ``default`` y
    PostgreSQL no puede referenciar filas de otra base de datos.
    """

    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario_id = models.IntegerField()
    empresa_id = models.IntegerField(db_index=True)
    client_id = models.CharField(max_length=100)
    tool = models.CharField(max_length=100, db_index=True)
    argumentos = models.JSONField(default=dict)
    filas_devueltas = models.IntegerField(default=0)
    duracion_ms = models.IntegerField(default=0)
    exitoso = models.BooleanField(default=True)
    mensaje_error = models.TextField(blank=True, default="")
    jti = models.CharField(max_length=64, db_index=True)

    class Meta:
        db_table = "mcp_auditoria"
        verbose_name = "Llamada MCP"
        verbose_name_plural = "Llamadas MCP"
        ordering = ("-creado_en",)
        indexes = [
            models.Index(fields=["empresa_id", "creado_en"]),
        ]

    def __str__(self) -> str:
        # ``creado_en`` es nulo hasta que la fila se guarda, y un __str__ que
        # revienta estorba justo cuando se está depurando un error.
        if self.creado_en is None:
            return f"{self.tool} (sin guardar)"
        return f"{self.tool} @ {self.creado_en:%Y-%m-%d %H:%M}"
