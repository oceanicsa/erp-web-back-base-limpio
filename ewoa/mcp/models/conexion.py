from django.conf import settings
from django.db import models


class McpConexion(models.Model):
    """Consentimiento de un usuario para un cliente sobre una empresa concreta.

    La empresa se fija aquí y se copia al claim del token. Un usuario con acceso a
    varias empresas necesita una conexión por empresa.

    No usa ``CreateUpdateMixin`` a propósito: ese mixin aporta un campo ``activo``
    que competiría con ``revocada_en``, dejando dos respuestas posibles a si la
    conexión sigue viva. También arrastra el aparato de importación y exportación
    a Excel, que aquí no tiene sentido.
    """

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conexiones_mcp",
    )
    cliente = models.ForeignKey(
        "mcp.McpClient",
        on_delete=models.CASCADE,
        related_name="conexiones",
    )
    empresa_id = models.IntegerField()
    resource_aud = models.CharField(
        max_length=512,
        default="",
        blank=True,
        help_text="Audiencia OAuth (URL del recurso MCP).",
    )
    scopes = models.TextField(help_text="Scopes separados por espacio")
    ultimo_uso = models.DateTimeField(null=True, blank=True)
    revocada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "mcp_conexion"
        verbose_name = "Conexión MCP"
        verbose_name_plural = "Conexiones MCP"
        constraints = [
            models.UniqueConstraint(
                fields=("usuario", "cliente", "empresa_id", "resource_aud"),
                name="mcp_conexion_usuario_cliente_empresa_aud_unique",
            )
        ]

    def __str__(self) -> str:
        return f"{self.usuario} → {self.cliente} (empresa {self.empresa_id})"

    def scopes_como_conjunto(self) -> frozenset[str]:
        return frozenset(self.scopes.split())

    @property
    def esta_activa(self) -> bool:
        return self.revocada_en is None
