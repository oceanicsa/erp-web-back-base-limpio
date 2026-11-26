from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.response import Response

MSG_NO_ACCESO_USUARIOS = "No tiene acceso a usuarios"
MSG_SOLICITAR_ACCESO_USUARIOS = (
    "Comunicarse con el administrador y solicitar acceso a usuarios"
)


class UserAlreadyExistsError(APIException):
    """
    Error cuando el usuario ya existe.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = _lazy("Usuario ya existente")
    default_code = "USR_0002"

    def __init__(self, email=None, detail=None, code=None):
        if detail is None:
            correo = email or _("especificado")
            detail = {
                "message": _("Usuario ya existente"),
                "errors": [
                    {
                        "code": "USR_0002",
                        "message": _(
                            "Ya existe un usuario con el correo {email}"
                        ).format(email=correo),
                        "solution": _("Verificar datos del correo"),
                        "field": "email",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)

    @classmethod
    def for_username(cls) -> "UserAlreadyExistsError":
        return cls(
            detail={
                "message": _("Usuario ya existente"),
                "errors": [
                    {
                        "code": "USR_0002",
                        "message": _(
                            "Ya existe un usuario con el nombre especificado"
                        ),
                        "solution": _("Verificar datos del usuario"),
                        "field": "username",
                    }
                ],
            }
        )


class MissingRequiredDataError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "USR_0003"

    def get_response(self, errors=None):
        """
        Devuelve la respuesta formateada para datos faltantes.
        """
        if not errors:
            errors = [
                {
                    "code": "USR_0003",
                    "message": "Se debe proporcionar un valor.",
                    "solution": "Verifique los campos requeridos y envíelos nuevamente",
                    "field": "general",
                }
            ]
        elif isinstance(errors, dict):
            normalized = []
            for field, entries in errors.items():
                if not isinstance(entries, list):
                    entries = [entries]
                for entry in entries:
                    normalized.append(
                        {
                            "code": entry.get("code", "USR_0003"),
                            "message": entry.get(
                                "message", "Se debe proporcionar un valor."
                            ),
                            "solution": entry.get(
                                "solution",
                                f"Proporcione un valor válido para el campo {field}",
                            ),
                            "field": field,
                        }
                    )
            errors = normalized
        return Response(
            {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


class UserCreationError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear usuario"
    default_code = "USR_0004"

    def get_response(self, error_message=None):
        """
        Devuelve la respuesta formateada para error al crear usuario.
        """
        return Response(
            {
                "message": "Error al crear usuario",
                "errors": [
                    {
                        "code": "USR_0004",
                        "message": error_message or "Error interno del sistema",
                        "solution": "Contactar al administrador del sistema",
                        "field": "sistema",
                    }
                ],
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


class UserAccessDeniedError(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = MSG_NO_ACCESO_USUARIOS
    default_code = "USR_0001"

    def get_response(self):
        """
        Devuelve la respuesta formateada para acceso denegado.
        """
        return Response(
            {
                "message": MSG_NO_ACCESO_USUARIOS,
                "errors": [
                    {
                        "code": "USR_0001",
                        "message": "No tiene permiso para acceder usuarios",
                        "solution": MSG_SOLICITAR_ACCESO_USUARIOS,
                        "field": "permiso",
                    }
                ],
            },
            status=status.HTTP_403_FORBIDDEN,
        )


class UserPermissionError(Exception):
    """
    Error de permisos de usuarios (mismo patrón que otros permisos).
    """

    DEFAULT_SOLUTION = MSG_SOLICITAR_ACCESO_USUARIOS
    BASE_MESSAGE = MSG_NO_ACCESO_USUARIOS

    def __init__(self, detail=None):
        self.message = self.BASE_MESSAGE
        self.status_code = status.HTTP_403_FORBIDDEN
        self.default_code = "USR_0001"
        self.detail = self._build_detail(detail)
        super().__init__(self.message)

    def _build_detail(self, detail):
        if isinstance(detail, dict) and "errors" in detail:
            return detail

        errors = []

        if isinstance(detail, dict):
            for field, messages in detail.items():
                normalized_messages = (
                    messages if isinstance(messages, list) else [messages]
                )
                for message in normalized_messages:
                    if isinstance(message, dict):
                        errors.append(
                            {
                                "code": message.get("code", self.default_code),
                                "message": message.get("message", self.message),
                                "solution": message.get(
                                    "solution", self.DEFAULT_SOLUTION
                                ),
                                "field": message.get("field", field),
                            }
                        )
                    else:
                        errors.append(
                            {
                                "code": self.default_code,
                                "message": str(message),
                                "solution": self.DEFAULT_SOLUTION,
                                "field": field,
                            }
                        )
        else:
            normalized_messages = (
                detail if isinstance(detail, list) else [detail] if detail else []
            )
            for message in normalized_messages:
                errors.append(
                    {
                        "code": self.default_code,
                        "message": str(message) if message else self.message,
                        "solution": self.DEFAULT_SOLUTION,
                        "field": "general",
                    }
                )

        if not errors:
            errors.append(
                {
                    "code": self.default_code,
                    "message": self.message,
                    "solution": self.DEFAULT_SOLUTION,
                    "field": "permiso",
                }
            )

        return {"message": self.message, "errors": errors}


class UserNotFoundError(APIException):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló el usuario"
    default_code = "USR_0006"

    def get_response(self, user_id=None):
        """
        Devuelve la respuesta formateada para usuario no encontrado.
        """
        return Response(
            {
                "message": "No se halló el usuario",
                "errors": [
                    {
                        "code": "USR_0006",
                        "message": (
                            f"No existe el usuario con ID "
                            f"{user_id or 'especificado'}."
                        ),
                        "solution": (
                            "Verificar el usuario no se haya eliminado. "
                            "Recargar datos."
                        ),
                        "field": "usuario",
                    }
                ],
            },
            status=status.HTTP_404_NOT_FOUND,
        )


class UserUpdateError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar el usuario"
    default_code = "USR_0007"

    def get_response(self, errors=None):
        """
        Devuelve la respuesta formateada para error al modificar usuario.
        """
        if errors is None:
            errors = {}
        return Response(
            {
                "message": "Error al modificar el usuario",
                "errors": errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


class UserSelfDeleteError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El usuario no se puede auto eliminar"
    default_code = "USR_0005"

    def get_response(self):
        """
        Devuelve la respuesta formateada para auto-eliminación.
        """
        return Response(
            {
                "message": "El usuario no se puede auto eliminar",
                "errors": [
                    {
                        "code": "USR_0005",
                        "message": (
                            "No se permite que el usuario se elimine a el mismo"
                        ),
                        "solution": (
                            "Eliminar desde otro usuario que tenga los permisos."
                        ),
                        "field": "usuario",
                    }
                ],
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


class UserAdminDeleteError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "No se pueden eliminar todos los administradores"
    default_code = "USR_0008"

    def get_response(self):
        """
        Devuelve la respuesta formateada para eliminación de administradores.
        """
        return Response(
            {
                "message": "No se pueden eliminar todos los administradores",
                "errors": [
                    {
                        "code": "USR_0008",
                        "message": "No se permite eliminar todos los administradores",
                        "solution": (
                            "Para eliminar el administrador seleccionado, se debe "
                            "crear otro administrador o convertir un usuario en "
                            "administrador."
                        ),
                        "field": "administrador",
                    }
                ],
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


class UserInactivoError(APIException):
    """
    Error cuando el usuario está inactivo (mismo cuerpo que login por contraseña).
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Usuario inactivo"
    default_code = "AUTH_003"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Usuario inactivo",
                "errors": [
                    {
                        "code": "AUTH_003",
                        "message": (
                            "El usuario está inactivo. Las credenciales son "
                            "correctas pero la cuenta está desactivada."
                        ),
                        "solution": "Contacte al administrador para activar su cuenta.",
                        "field": None,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UserNotRegisteredError(APIException):
    """
    Error cuando el usuario no está registrado en el sistema.
    """

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Usuario no registrado"
    default_code = "USR_0010"

    def __init__(self, email=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Usuario no registrado",
                "errors": [
                    {
                        "code": "USR_0010",
                        "message": (
                            f"El correo {email or ''} no tiene cuenta en Oceanic. "
                            "Debe registrarse antes de iniciar sesión con Google."
                        ),
                        "solution": (
                            "Use la opción de registro o solicite al administrador "
                            "de su empresa que le cree el usuario."
                        ),
                        "field": "email",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GoogleTokenError(APIException):
    """
    Error cuando el token de Google es inválido o no se puede verificar.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Token de Google inválido"
    default_code = "AUTH_007"

    def __init__(self, error_message=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error en la autenticación con Google",
                "errors": [
                    {
                        "code": "AUTH_007",
                        "message": error_message
                        or (
                            "No se pudo validar el token de Google. "
                            "Intente iniciar sesión de nuevo."
                        ),
                        "solution": (
                            "Cierre el cuadro de Google, recargue la página e "
                            "intente otra vez."
                        ),
                        "field": "token",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GoogleAuthenticationError(APIException):
    """
    Error inesperado en la autenticación con Google.
    """

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Error en la autenticación con Google"
    default_code = "AUTH_009"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error en la autenticación con Google",
                "errors": [
                    {
                        "code": "AUTH_009",
                        "message": (
                            "Ocurrió un error inesperado al iniciar sesión "
                            "con Google."
                        ),
                        "solution": (
                            "Intente de nuevo más tarde o contacte al "
                            "administrador del sistema."
                        ),
                        "field": "sistema",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class EmailAsociadoMultiplesEmpresasError(APIException):
    """
    El mismo email está asociado a varias empresas; requiere NIT.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "AUTH_004"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": (
                    "El email está asociado a varias empresas. "
                    "Debe indicar el NIT de la empresa."
                ),
                "errors": [
                    {
                        "code": "AUTH_004",
                        "message": (
                            "El correo está asociado a varias empresas. "
                            "Indique el NIT de su empresa para continuar."
                        ),
                        "solution": (
                            "Ingrese el NIT de su empresa en el campo "
                            "correspondiente."
                        ),
                        "field": "nit_empresa",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class EmpresaConNitNoExisteError(APIException):
    """
    La empresa indicada por NIT no existe.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "AUTH_004"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La empresa con ese NIT no existe",
                "errors": [
                    {
                        "code": "AUTH_004",
                        "message": (
                            "La empresa con ese NIT no existe. Verifique el "
                            "NIT o contacte al administrador."
                        ),
                        "solution": "Indique el NIT correcto de su empresa.",
                        "field": "nit_empresa",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class EmailNoTieneCuentaEnEmpresaError(APIException):
    """
    El email existe en otras empresas pero no en la indicada por NIT.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "AUTH_005"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene cuenta en esa empresa",
                "errors": [
                    {
                        "code": "AUTH_005",
                        "message": (
                            "Su correo está asociado a otras empresas, pero no "
                            "a la indicada por el NIT."
                        ),
                        "solution": (
                            "Indique el NIT correcto de su empresa o contacte "
                            "al administrador."
                        ),
                        "field": "nit_empresa",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class EnvioCorreoUsuarioError(APIException):
    """
    Fallo al enviar correo; mensaje genérico para el usuario final.
    """

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "EMAIL_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            from ewoa.common.services.email_user_errors import (
                MENSAJE_ENVIO_CORREO_USUARIO,
            )

            detail = {
                "message": MENSAJE_ENVIO_CORREO_USUARIO,
                "errors": [
                    {
                        "code": "EMAIL_001",
                        "message": MENSAJE_ENVIO_CORREO_USUARIO,
                        "solution": "Inténtalo de nuevo en unos minutos.",
                        "field": "email",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
