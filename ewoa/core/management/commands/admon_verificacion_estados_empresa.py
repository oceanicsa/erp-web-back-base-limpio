"""
Cron diario: verificación de certificados digitales próximos a expirar o ya expirados.

A partir de la tabla empresa_certificado_digital (BD default).
Solo se consideran certificados con estado activo (activo=True).

- Si los días para expirar coinciden con certificado_digital_dias_aviso_expiracion → notificación "próximo a expirar".
- Si el certificado está expirado y la empresa está activa (no inactiva) → notificación "expirado".

Notificación por correo al email registrado en SuscriptorEmpresa.

Uso:
    python manage.py admon_verificacion_estados_empresa
    python manage.py admon_verificacion_estados_empresa 33    # Solo empresa 33
"""

import logging
import warnings

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from requests.exceptions import RequestsDependencyWarning

from ewoa.common.services.correo_transaccional import enviar_correo_certificado_digital
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.models.suscriptor import EmpresaCertificadoDigital, SuscriptorEmpresa

logger = logging.getLogger(__name__)

# Silenciar mismatch de dependencias de requests/urllib3 que no afecta la lógica del comando.
warnings.filterwarnings("ignore", category=RequestsDependencyWarning)

CONFIG_DIAS_AVISO = "certificado_digital_dias_aviso_expiracion"
DEFAULT_DIAS_AVISO = 30


def _obtener_dias_aviso() -> list:
    """
    Obtiene los días de aviso desde configuración (default DB) o settings.
    La BD default puede ser la del admin (ewoa_test), donde la tabla se llama
    core_configuraciongeneral; el modelo del back usa db_table='configuracion'.
    Si el ORM falla, se intenta leer de core_configuraciongeneral.
    """
    from django.db import connection
    from django.db.utils import OperationalError, ProgrammingError

    # 1) Intentar con el ORM (tabla "configuracion")
    try:
        config = (
            ConfiguracionGeneral.objects.using("default")
            .filter(configuracion=CONFIG_DIAS_AVISO)
            .first()
        )
        if config:
            if config.valor_texto and "," in (config.valor_texto or ""):
                try:
                    return [
                        int(x.strip())
                        for x in config.valor_texto.split(",")
                        if x.strip()
                    ]
                except (ValueError, TypeError):
                    pass
            if config.valor_numero is not None:
                return [int(config.valor_numero)]
    except (ProgrammingError, OperationalError):
        # Tabla "configuracion" no existe (default = BD admin con core_configuraciongeneral)
        pass
    except Exception as e:
        logger.debug("No se pudo leer %s por ORM: %s", CONFIG_DIAS_AVISO, e)

    # 2) Fallback: leer de core_configuraciongeneral (esquema del admin)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT valor_texto, valor_numero FROM core_configuraciongeneral WHERE configuracion = %s LIMIT 1",
                [CONFIG_DIAS_AVISO],
            )
            row = cursor.fetchone()
            if row:
                valor_texto, valor_numero = row
                if valor_texto and "," in (valor_texto or ""):
                    try:
                        return [
                            int(x.strip()) for x in valor_texto.split(",") if x.strip()
                        ]
                    except (ValueError, TypeError):
                        pass
                if valor_numero is not None:
                    return [int(valor_numero)]
    except (ProgrammingError, OperationalError) as e:
        logger.info(
            "Config %s no en core_configuraciongeneral, usando valor por defecto: %s",
            CONFIG_DIAS_AVISO,
            e,
        )
    except Exception as e:
        logger.debug("Fallback core_configuraciongeneral: %s", e)

    # 3) Fallback: settings o valor por defecto
    val = getattr(
        settings, "CERTIFICADO_DIGITAL_DIAS_AVISO_EXPIRACION", DEFAULT_DIAS_AVISO
    )
    if isinstance(val, (list, tuple)):
        return [int(x) for x in val]
    return [int(val)] if val is not None else [DEFAULT_DIAS_AVISO]


def _email_empresa(empresa) -> str:
    """Email de la empresa (SuscriptorEmpresa) o del suscriptor."""
    if not empresa:
        return ""
    return (empresa.email or "").strip() or (
        getattr(empresa.suscriptor, "email", "") or ""
    ).strip()


def _notificar_por_expirar(empresa, cert, dias_restantes: int) -> bool:
    """Envía correo de recordatorio por certificado próximo a expirar."""
    email = _email_empresa(empresa)
    if not email:
        return False
    razon = empresa.razon_social or "Su empresa"
    asunto = f"Certificado digital próximo a expirar - {razon}"
    cuerpo = """El certificado digital está próximo a expirar.

Mensaje de recordación: adquiera o renueve su certificado antes de que expire para no interrumpir el envío de documentos electrónicos."""
    try:
        return enviar_correo_certificado_digital(
            destinatario=email,
            asunto=asunto,
            cuerpo=cuerpo,
            empresa=razon,
            dias_restantes=dias_restantes,
        )
    except Exception as e:
        logger.warning(
            "Error enviando correo por certificado próximo a expirar (empresa_id=%s): %s",
            empresa.id,
            e,
        )
        return False


def _notificar_expirado(empresa, cert) -> bool:
    """Envía correo porque el certificado ya expiró."""
    email = _email_empresa(empresa)
    if not email:
        return False
    razon = empresa.razon_social or "Su empresa"
    asunto = f"Certificado digital expirado - {razon}"
    cuerpo = """El certificado digital expiró.

Se requiere un nuevo certificado para poder realizar envíos de documentos electrónicos. Por favor adquiera uno."""
    try:
        return enviar_correo_certificado_digital(
            destinatario=email,
            asunto=asunto,
            cuerpo=cuerpo,
            empresa=razon,
        )
    except Exception as e:
        logger.warning(
            "Error enviando correo por certificado expirado (empresa_id=%s): %s",
            empresa.id,
            e,
        )
        return False


class Command(BaseCommand):
    help = (
        "Verifica certificados digitales (empresa_certificado_digital): notifica por correo "
        "si están próximos a expirar (según config) o ya expirados (empresa activa)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID de SuscriptorEmpresa. Si no se pasa, procesa todas las empresas con certificados.",
        )

    def handle(self, *args, **options):
        empresa_id = options.get("empresa_id")
        today = timezone.now().date()

        # Solo certificados con estado activo (activo=True); el del segundo año es el activo, el anterior queda inactivo
        qs = (
            EmpresaCertificadoDigital.objects.using("default")
            .filter(activo=True)
            .select_related("suscriptor_empresa", "suscriptor_empresa__suscriptor")
        )
        if empresa_id:
            qs = qs.filter(suscriptor_empresa_id=empresa_id)

        dias_aviso_list = _obtener_dias_aviso()
        count_por_expirar = 0
        count_expirado = 0

        for cert in qs:
            empresa = cert.suscriptor_empresa
            if not cert.vigencia_hasta:
                continue
            # No notificar si empresa está inactiva (solo activa o “expirada” en sentido plan)
            if not empresa.activo:
                continue

            dias_restantes = (cert.vigencia_hasta - today).days

            if dias_restantes > 0:
                if dias_restantes in dias_aviso_list:
                    if _notificar_por_expirar(empresa, cert, dias_restantes):
                        count_por_expirar += 1
                        self.stdout.write(
                            self.style.SUCCESS(
                                f"Empresa {empresa.id} ({empresa.razon_social}): aviso por expirar en {dias_restantes} días enviado."
                            )
                        )
                    else:
                        self.stdout.write(
                            self.style.WARNING(
                                f"Empresa {empresa.id}: sin email o error al enviar (próximo a expirar)."
                            )
                        )
            else:
                # Ya expirado y empresa activa
                if _notificar_expirado(empresa, cert):
                    count_expirado += 1
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Empresa {empresa.id} ({empresa.razon_social}): aviso de certificado expirado enviado."
                        )
                    )
                else:
                    self.stdout.write(
                        self.style.WARNING(
                            f"Empresa {empresa.id}: sin email o error al enviar (expirado)."
                        )
                    )

        self.stdout.write(
            self.style.SUCCESS(
                f"Verificación de certificados: {count_por_expirar} avisos por expirar, {count_expirado} avisos de expirado."
            )
        )
