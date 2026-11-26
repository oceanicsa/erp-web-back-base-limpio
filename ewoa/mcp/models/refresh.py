from django.db import models


class McpRefreshToken(models.Model):
    """Refresh token rotativo.

    Se guarda solo el hash: si la base se filtra, los tokens no son utilizables.
    Al rotar, el token consumido queda con ``reemplazado_por`` apuntando al nuevo.
    Si alguien presenta un token ya reemplazado es señal de robo, y la conexión
    entera se revoca.
    """

    conexion = models.ForeignKey(
        "mcp.McpConexion",
        on_delete=models.CASCADE,
        related_name="refresh_tokens",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    expira_en = models.DateTimeField()
    consumido_en = models.DateTimeField(null=True, blank=True)
    reemplazado_por = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reemplaza_a",
    )

    class Meta:
        db_table = "mcp_refresh_token"
        verbose_name = "Refresh token MCP"
        verbose_name_plural = "Refresh tokens MCP"

    def __str__(self) -> str:
        return f"Refresh #{self.pk} (conexión {self.conexion_id})"

    @property
    def fue_consumido(self) -> bool:
        return self.consumido_en is not None
