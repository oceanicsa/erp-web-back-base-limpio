"""Errores del módulo Consultas DIAN."""

from rest_framework import status

from ewoa.common.services.email_user_errors import MENSAJE_ENVIO_CORREO_USUARIO
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

MENSAJE_CONEXION_DIAN = "El servicio DIAN no se encuentra disponible temporalmente."
MENSAJE_TIMEOUT_DIAN = "El servicio DIAN no se encuentra disponible temporalmente."
MENSAJE_AUTOMATION_DIAN = "No fue posible completar la consulta en la DIAN."
MENSAJE_CREDENCIALES_DIAN = "Las credenciales DIAN configuradas son inválidas."
MENSAJE_CUPO_AGOTADO = "No cuenta con consultas disponibles para este período."
MENSAJE_CONSULTA_EXITOSA = "La información fue obtenida correctamente."
MENSAJE_CORREO_ENVIADO = "El documento fue enviado exitosamente al correo indicado."
MENSAJE_CORREO_CONSULTA_OK = (
    "No pudimos enviar el archivo al correo. "
    "El documento se abrió en una nueva ventana."
)


def mensaje_renovacion_pendiente(fecha) -> str:
    return f"Sus consultas serán renovadas el {fecha.strftime('%d/%m/%Y')}."


def mensaje_pdf_no_encontrado_formulario(
    formulario: int, ano: int, periodo: int
) -> str:
    """Mensaje alineado con RPA formularios.js cuando no hay PDF para el periodo."""
    if periodo == 0:
        periodo_desc = f"año {ano} (anual)"
    else:
        periodo_desc = f"año {ano} periodo {periodo}"
    return (
        f"No se ha encontrado formulario {formulario} para {periodo_desc}, "
        "verifica el periodo o intenta con otro"
    )


def mensaje_pdf_no_encontrado_recibo_pago(ano: int, periodo: str) -> str:
    """Mensaje alineado con RPA recibopago.js cuando no hay recibos."""
    return (
        f"No se ha encontrado recibo de pago para el año {ano} y período {periodo}, "
        "verifica el periodo o intenta con otro"
    )


def mensaje_pdf_no_encontrado_renta(ano: int) -> str:
    return (
        f"No se encontró declaración de renta para el año {ano}. "
        "Verifique el año e intente nuevamente."
    )


MENSAJE_PDF_NO_ENCONTRADO_RUT = (
    "No se pudo obtener el documento RUT. Intente nuevamente."
)


def mensaje_automation_dian_para_usuario(mensaje_rpa: str | None) -> str:
    """Convierte mensajes técnicos del RPA en texto apto para usuario final."""
    texto = (mensaje_rpa or "").strip()
    if not texto:
        return MENSAJE_AUTOMATION_DIAN

    lower = texto.lower()
    if any(
        k in lower
        for k in ("credencial", "contraseña", "contrasena", "password", "incorrect")
    ):
        return MENSAJE_CREDENCIALES_DIAN
    if any(
        k in lower
        for k in (
            "http ",
            "http/",
            "exception",
            "traceback",
            "axios",
            "selenium",
            "connection",
            "timeout",
            "error http",
            "unboundlocal",
            "undefined",
        )
    ):
        return MENSAJE_AUTOMATION_DIAN
    if len(texto) > 180:
        return MENSAJE_AUTOMATION_DIAN
    return texto


class ConsultasDianPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTDIAN_001",
            message="No tiene permiso para acceder a las Consultas DIAN.",
            solution="Esta función está disponible solo para usuarios administradores.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ConsultasDianConfigIncompletaError(ContabilidadError):
    def __init__(self, campos: list[str] | None = None) -> None:
        detalle = ""
        if campos:
            detalle = f" Campos faltantes: {', '.join(campos)}."
        super().__init__(
            code="INFCTDIAN_002",
            message=f"La configuración DIAN está incompleta.{detalle}",
            solution=(
                "Vaya a Consultas DIAN → Configuración y complete la cédula del "
                "representante y la contraseña DIAN."
            ),
            field="config",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ConsultasDianDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str, message: str | None = None) -> None:
        labels: dict[str, str] = {
            "cedula_representante": "cédula del representante",
            "correo_electronico": "correo electrónico",
            "contrasena": "contraseña",
            "formulario": "formulario DIAN",
            "ano": "año",
            "periodo": "periodo",
            "estado": "estado",
            "nit": "NIT de la empresa",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="INFCTDIAN_003",
            message=message or f"El campo {label} es obligatorio.",
            solution="Complete los parámetros requeridos e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ConsultasDianDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "parametros") -> None:
        super().__init__(
            code="INFCTDIAN_004",
            message=message,
            solution="Corrija los parámetros e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ConsultasDianRpaConnectionError(ContabilidadError):
    def __init__(self, *, timeout: bool = False) -> None:
        super().__init__(
            code="INFCTDIAN_005",
            message=MENSAJE_TIMEOUT_DIAN if timeout else MENSAJE_CONEXION_DIAN,
            solution=(
                "Si el problema persiste, contacte al administrador de su empresa."
            ),
            field="rpa",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class ConsultasDianRpaAutomationError(ContabilidadError):
    def __init__(
        self,
        message: str | None = None,
        status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY,
    ) -> None:
        msg = mensaje_automation_dian_para_usuario(message)
        super().__init__(
            code="INFCTDIAN_006",
            message=msg,
            solution=(
                "Verifique las credenciales en Configuración y que el documento "
                "exista para el periodo indicado."
            ),
            field="rpa",
            status_code=status_code,
        )


class ConsultasDianEmailError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTDIAN_007",
            message=MENSAJE_ENVIO_CORREO_USUARIO,
            solution=(
                "Verifique que el correo configurado sea correcto o descargue "
                "el documento directamente."
            ),
            field="correo_electronico",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


class ConsultasDianModuloNoHabilitadoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTDIAN_008",
            message=(
                "Las Consultas DIAN no están habilitadas en su plan. "
                "Contacte a su asesor comercial para activarlas."
            ),
            solution="Solicite la activación del módulo Consultas DIAN a comercial.",
            field="dian_consultas_activo",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ConsultasDianCupoAgotadoError(ContabilidadError):
    def __init__(self, proxima_renovacion=None) -> None:
        solution = (
            mensaje_renovacion_pendiente(proxima_renovacion)
            if proxima_renovacion
            else "La renovación ocurre automáticamente el primer día del mes siguiente."
        )
        super().__init__(
            code="INFCTDIAN_009",
            message=MENSAJE_CUPO_AGOTADO,
            solution=solution,
            field="cupo",
            status_code=status.HTTP_403_FORBIDDEN,
        )
