"""
Validaciones previas al encolado NEL (credenciales FacLatam y folios).
"""

# pylint: disable=protected-access

from __future__ import annotations

from django.conf import settings
from django.utils.translation import gettext as _

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
    CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
)
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.inventory.services.folio_resumen_service import obtener_totales_folios
from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.services.faclatam.constants import (
    CONFIG_NEL_AMBIENTE,
    CONFIG_NEL_VALIDAR_TOKEN,
    NEL_AMBIENTE_HABILITACION,
)
from ewoa.nomina.services.faclatam.resolucion_faclatam_service import (
    asegurar_resolucion_nomina_en_faclatam,
)


def _probar_token_apidian(*, company_id: int, using_db: str) -> bool:
    api_url = (
        getattr(settings, "URL_BASE_FACLATAM", "")
        or getattr(settings, "FACLATAM_API_URL", "")
        or ""
    ).rstrip("/")
    api_key = ConfiguracionGeneral.get_text(
        CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
        default="",
        using_db=using_db,
    ).strip()
    id_software = ConfiguracionGeneral.get_text(
        CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
        default="",
        using_db=using_db,
    ).strip()
    if not api_url or not api_key or not id_software:
        return False
    url = FaclatamService._url_numbering_range_faclatam(api_url)
    headers = FaclatamService._headers_bearer_numbering_range(api_key)
    body = {"IDSoftware": id_software}
    timeout = getattr(settings, "FACLATAM_TIMEOUT", 60)
    log_ctx = f"[NEL] validar token company_id={company_id}"
    data = FaclatamService._post_numbering_range_y_parsear_json(
        url,
        headers,
        body,
        timeout,
        contexto_log=log_ctx,
    )
    return data is not None


def _raise_nel_010_sin_folios() -> None:
    raise NominaError(
        code="NEL_010",
        message=_("No hay folios DIAN disponibles para el envío de nómina"),
        solution=_("Adquiera un paquete de folios e intente de nuevo"),
        field="folios",
    )


class NominaFaclatamPrecondicionesEnvio:
    def __init__(self, *, company_id: int, using_db: str):
        self.company_id = company_id
        self.using_db = using_db
        self._credenciales_ok = False

    @staticmethod
    def es_ambiente_habilitacion(using_db: str) -> bool:
        raw = ConfiguracionGeneral.get_text(
            CONFIG_NEL_AMBIENTE,
            default="",
            using_db=using_db,
        ).strip()
        return raw == NEL_AMBIENTE_HABILITACION

    def asegurar_credenciales(self) -> None:
        if self._credenciales_ok:
            return
        api_key = ConfiguracionGeneral.get_text(
            CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
            default="",
            using_db=self.using_db,
        ).strip()
        id_software = ConfiguracionGeneral.get_text(
            CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
            default="",
            using_db=self.using_db,
        ).strip()
        if not api_key or not id_software:
            raise NominaError(
                code="NEL_009",
                message=_(
                    "Configure token e ID software FacLatam de la empresa "
                    "antes de enviar nómina electrónica"
                ),
                solution=_(
                    "Complete habilitación DIAN / operador FacLatam en configuración"
                ),
                field="faclatam",
            )
        validar = ConfiguracionGeneral.get_text(
            CONFIG_NEL_VALIDAR_TOKEN,
            default="1",
            using_db=self.using_db,
        ).strip()
        if validar not in ("0", "false", "False"):
            if not _probar_token_apidian(
                company_id=self.company_id,
                using_db=self.using_db,
            ):
                raise NominaError(
                    code="NEL_009",
                    message=_(
                        "Token FacLatam de nómina inválido o Apidian no responde"
                    ),
                    solution=_("Renueve el token del operador y vuelva a intentar"),
                    field="faclatam",
                )
        self._credenciales_ok = True

    def asegurar_resolucion_faclatam(self) -> None:
        asegurar_resolucion_nomina_en_faclatam(
            company_id=self.company_id,
            using_db=self.using_db,
        )

    def asegurar_folios(self, cantidad: int) -> None:
        if cantidad < 1:
            return
        if NominaFaclatamPrecondicionesEnvio.es_ambiente_habilitacion(self.using_db):
            return
        totales = obtener_totales_folios(self.using_db)
        if totales.folios_disponibles < cantidad:
            _raise_nel_010_sin_folios()
