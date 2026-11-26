from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.permissions import BasePermission


def get_dynamic_permissions(perms, methods=None, require_auth=True) -> BasePermission:
    if methods is None:
        methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]

    methods = [m.upper() for m in methods]

    class HasPermission(BasePermission):
        def has_permission(self, request, view):
            if require_auth and request.method in methods:
                if not request.user.is_authenticated:
                    raise AuthenticationFailed(
                        {
                            "error": "Usuario no autenticado. Se requiere un token de sesión válido.",
                            "code": "AUTHENTICATION_REQUIRED",
                            "status": 412,
                        }
                    )
            if request.method in methods:
                missing_perms = [p for p in perms if not request.user.has_perm(p)]
                if missing_perms:
                    from ewoa.utils.permission_messages import (
                        format_missing_permissions_message,
                        resolve_company_db_alias_from_request,
                    )

                    db_alias = resolve_company_db_alias_from_request(request)
                    friendly_message = format_missing_permissions_message(
                        missing_perms, db_alias=db_alias
                    )
                    raise PermissionDenied(
                        {
                            "error": friendly_message,
                            "missing_permissions": missing_perms,
                            "code": "PERMISSION_DENIED",
                            "status": 403,
                        }
                    )
            return True

    return HasPermission
