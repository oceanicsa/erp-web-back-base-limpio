"""Traducción de claims del token a un contexto de ejecución.

Además de construir el contexto, activa la base de datos de la empresa. Sin esta
activación las consultas irían a la base ``default``, que no tiene datos
operativos.
"""

from __future__ import annotations

from ewoa.core.middleware import set_current_user
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.routers import ensure_company_database
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.models import McpConexion
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.users.models import User


def construir_contexto(claims: dict) -> McpExecutionContext:
    usuario = User.objects.filter(id=int(claims["sub"]), is_active=True).first()
    if usuario is None:
        raise ErrorMcp(
            CodigoError.PERMISO_DENEGADO,
            "El usuario de la conexión ya no está activo.",
        )

    empresa_id = int(claims["empresa_id"])
    if usuario.empresa_id != empresa_id:
        raise ErrorMcp(
            CodigoError.PERMISO_DENEGADO,
            "La conexión apunta a una empresa que ya no corresponde al usuario.",
        )

    empresa = SuscriptorEmpresa.objects.filter(id=empresa_id).first()
    if empresa is None:
        raise ErrorMcp(
            CodigoError.PERMISO_DENEGADO,
            "La empresa de la conexión no existe.",
        )

    client_id = claims.get("client_id", "")
    if not McpConexion.objects.filter(
        usuario_id=usuario.id,
        cliente__client_id=client_id,
        empresa_id=empresa_id,
        revocada_en__isnull=True,
    ).exists():
        raise ErrorMcp(
            CodigoError.PERMISO_DENEGADO,
            "La conexión fue revocada.",
        )

    ensure_company_database(empresa)
    # El endpoint MCP autentica con Bearer JWT, no con sesión Django: el middleware
    # deja thread locals vacíos y el router enviaría el ORM a ``default``.
    set_current_user(usuario)

    return McpExecutionContext(
        usuario=usuario,
        empresa_id=empresa_id,
        client_id=claims.get("client_id", ""),
        scopes=frozenset((claims.get("scope") or "").split()),
        jti=claims["jti"],
    )
