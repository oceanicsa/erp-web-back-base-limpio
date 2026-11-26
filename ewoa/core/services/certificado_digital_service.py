"""
Servicio para certificados digitales (habilitación DIAN).
"""

import base64
import logging
from datetime import timedelta
from typing import TYPE_CHECKING, Any, Dict, Optional

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ewoa.core.errors.errores_certificado import (
    CertificadoCreateError,
    CertificadoEmpresaRequiredError,
    CertificadoNoPerteneceEmpresaError,
    CertificadoSoftwareRequiredError,
)
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.models.suscriptor import (
    EmpresaCertificadoDigital,
    TipoCompraCertificadoChoices,
)
from ewoa.core.models.transaccion_pago import (
    TipoCompraChoices as TransaccionTipoCompraChoices,
)
from ewoa.core.models.transaccion_pago import (
    TransaccionPago,
    TransaccionPagoEstadoChoices,
)
from ewoa.core.services.company_db_resolver import (
    get_company_db_name,
    get_empresa_from_default,
)
from ewoa.core.views.habilitacion_dian._helpers import (
    validar_certificado_contra_empresa,
)
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
    CONFIG_FACLATAM_SOFTWARE_PIN_EMPRESA_PREFIX,
)
from ewoa.inventory.models.certificado_digital import CertificadoDigital
from ewoa.inventory.services.faclatam_setup_secuencial_service import (
    _obtener_token_faclatam_empresa,
    encolar_setup_habilitacion_certificado,
    encolar_solo_certificado_faclatam,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

logger = logging.getLogger(__name__)


def alias_bd_catalogo_certificado() -> str:
    """
    BD del catálogo admin (empresa_certificado_digital).
    """
    from ewoa.core.services.admin_db_service import AdminDbService

    try:
        AdminDbService._ensure_admin_connection()
        return AdminDbService.ADMIN_DB_NAME
    except ValueError:
        return "default"


def _catalogo_tiene_certificado_activo_vigente(
    catalog_db: str, empresa_id: int
) -> bool:
    emp = (
        EmpresaCertificadoDigital.objects.using(catalog_db)
        .filter(suscriptor_empresa_id=empresa_id, activo=True)
        .order_by("-vigencia_hasta", "-created_at")
        .first()
    )
    if not emp or not emp.vigencia_hasta:
        return False
    return emp.vigencia_hasta >= timezone.localdate()


def _enviar_correo_renovacion_certificado(
    empresa_id: int, cert_activo: CertificadoDigital
) -> None:
    """Envía correo de renovación de certificado al email de SuscriptorEmpresa.

    Si falla o no hay email, solo registra warning (no rompe el flujo).
    """
    try:
        empresa = get_empresa_from_default(empresa_id)
        if not empresa:
            return
        email_destino = (empresa.email or "").strip() or (
            getattr(empresa.suscriptor, "email", "") or ""
        ).strip()
        if not email_destino:
            logger.warning(
                "No se encontró email en SuscriptorEmpresa para empresa_id=%s; correo de renovación no enviado.",
                empresa_id,
            )
            return
        razon_social = empresa.razon_social or "Su empresa"
        vigencia_hasta_str = (
            str(cert_activo.vigencia_hasta) if cert_activo.vigencia_hasta else "N/A"
        )
        from ewoa.common.services.correo_transaccional import (
            enviar_correo_certificado_digital,
        )

        asunto = f"Renovación de certificado digital registrada - {razon_social}"
        cuerpo = """Se ha registrado la renovación (segundo año) de su certificado digital.

Su certificado continúa vigente. No es necesario realizar ninguna acción adicional."""
        enviar_correo_certificado_digital(
            destinatario=email_destino,
            asunto=asunto,
            cuerpo=cuerpo,
            empresa=razon_social,
            vigencia_hasta=vigencia_hasta_str,
        )
        logger.info(
            "Correo de renovación enviado a %s para empresa_id=%s",
            email_destino,
            empresa_id,
        )
    except Exception as e:
        logger.warning(
            "No se pudo enviar correo de renovación para empresa_id=%s: %s",
            empresa_id,
            e,
            exc_info=True,
        )


class CertificadoDigitalService:
    """
    Servicio para operaciones sobre certificados digitales.
    """

    @staticmethod
    def sincronizar_catalogo_desde_tenant_si_ausente(empresa_id: int) -> bool:
        """Catálogo admin sin certificado activo pero tenant con .p12 vigente:

        copia a empresa_certificado_digital (catálogo admin) para sesión y permisos FE.
        """
        catalog_db = alias_bd_catalogo_certificado()
        if _catalogo_tiene_certificado_activo_vigente(catalog_db, empresa_id):
            return False

        db_name = get_company_db_name(empresa_id)
        if not db_name:
            return False

        cert = (
            CertificadoDigital.objects.using(db_name)
            .filter(activo=True)
            .order_by("-created_at")
            .first()
        )
        if not cert or not cert.vigente:
            return False

        try:
            archivo_bytes = cert.get_archivo()
            password = cert.get_password()
        except Exception as exc:
            logger.warning(
                "Sync cert catálogo: no se leyó tenant empresa_id=%s: %s",
                empresa_id,
                exc,
            )
            return False

        try:
            with transaction.atomic(using=catalog_db):
                emp_cert = EmpresaCertificadoDigital(
                    suscriptor_empresa_id=empresa_id,
                    tipo_compra=cert.tipo_compra,
                    clave=(password or "")[:250],
                    vigencia_desde=cert.vigencia_desde,
                    vigencia_hasta=cert.vigencia_hasta,
                    activo=True,
                    archivo=archivo_bytes,
                    emitido_por_nit=cert.emitido_por_nit,
                    emitido_por_nombre=cert.emitido_por_nombre,
                    emitido_por_serial=cert.emitido_por_serial,
                )
                emp_cert.save(using=catalog_db)
                EmpresaCertificadoDigital.objects.using(catalog_db).filter(
                    suscriptor_empresa_id=empresa_id
                ).exclude(pk=emp_cert.pk).update(activo=False)
            logger.info(
                "Certificado catálogo sincronizado desde tenant "
                "empresa_id=%s emp_cert_id=%s",
                empresa_id,
                emp_cert.pk,
            )
            return True
        except Exception as exc:
            logger.warning(
                "Sync cert catálogo falló empresa_id=%s: %s",
                empresa_id,
                exc,
                exc_info=True,
            )
            return False

    @staticmethod
    def tenant_tiene_certificado_vigente(empresa_id: int) -> bool:
        db_name = get_company_db_name(empresa_id)
        if not db_name:
            return False
        cert = (
            CertificadoDigital.objects.using(db_name)
            .filter(activo=True)
            .order_by("-created_at")
            .first()
        )
        return cert is not None and cert.vigente

    @staticmethod
    def refrescar_sesion_certificado_catalogo(request, empresa_id: int) -> bool:
        """
        Relee plan/catálogo y actualiza session certificado_digital.
        """
        from ewoa.core.services.plan_admin_service import (
            get_plan_suscripcion_from_admin,
        )
        from ewoa.core.services.plan_session import sync_user_plan_session

        payload = get_plan_suscripcion_from_admin(empresa_id)
        if not payload:
            return False
        sync_user_plan_session(request, payload)
        request.session.modified = True
        cert = request.session.get("certificado_digital") or {}
        return cert.get("activo") is True

    @staticmethod
    def obtener_certificado_activo(
        user: "AbstractUser",
    ) -> Optional[Dict[str, Any]]:
        """
        Metadatos del certificado activo en la BD de la empresa (sin archivo ni clave).
        """
        empresa = getattr(user, "empresa", None)
        if not empresa:
            raise CertificadoEmpresaRequiredError()

        cert = CertificadoDigital.objects.filter(activo=True).first()
        if not cert:
            return None

        payload_val = {
            "nit_certificado": cert.emitido_por_nit or "",
            "emitido_para": cert.emitido_por_nombre or "",
        }
        validacion = validar_certificado_contra_empresa(empresa, payload_val)

        return {
            "certificado_id": cert.pk,
            "vigencia_desde": (
                str(cert.vigencia_desde) if cert.vigencia_desde else None
            ),
            "vigencia_hasta": (
                str(cert.vigencia_hasta) if cert.vigencia_hasta else None
            ),
            "emitido_por_nit": cert.emitido_por_nit,
            "emitido_por_nombre": cert.emitido_por_nombre,
            "emitido_por_serial": cert.emitido_por_serial,
            "activo": cert.activo,
            "vigente": cert.vigente,
            "dias_restantes": cert.dias_restantes,
            "validacion_empresa": validacion,
            "tiene_clave_guardada": True,
            "nombre_archivo": "certificado_digital.p12",
        }

    @staticmethod
    def _resolver_credenciales_software(
        validated_data: Dict[str, Any],
    ) -> tuple[str, str]:
        """Prioridad: body de la request → ConfiguracionGeneral.

        Si faltan, lanza CertificadoSoftwareRequiredError.
        """
        software_id = (validated_data.get("software_id") or "").strip()
        software_pin = (validated_data.get("software_pin") or "").strip()
        if not software_id:
            software_id = ConfiguracionGeneral.get_text(
                CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX, default=""
            )
        if not software_pin:
            software_pin = ConfiguracionGeneral.get_text(
                CONFIG_FACLATAM_SOFTWARE_PIN_EMPRESA_PREFIX, default=""
            )
        if not software_id or not software_pin:
            raise CertificadoSoftwareRequiredError()
        return software_id, software_pin

    @staticmethod
    def _persistir_credenciales_software(software_id: str, software_pin: str) -> None:
        """
        Guarda ID/PIN en configuración general de la empresa (tenant).
        """
        for clave, valor in (
            (CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX, software_id),
            (CONFIG_FACLATAM_SOFTWARE_PIN_EMPRESA_PREFIX, software_pin),
        ):
            ConfiguracionGeneral.objects.update_or_create(
                configuracion=clave,
                defaults={"valor_texto": str(valor)},
            )

    @staticmethod
    def sincronizar_certificado_activo_con_faclatam(
        user: "AbstractUser",
        empresa,
        *,
        incluir_environment_produccion: bool = True,
    ) -> bool:
        """Encola en Faclatam el certificado activo de la empresa (si existe).

        Usado tras configurar software en pruebas si el certificado se subió antes.
        """
        cert = CertificadoDigital.objects.filter(activo=True).first()
        if not cert:
            return False

        queue_url = getattr(settings, "FACLATAM_SQS_REQUEST_QUEUE_URL", "") or ""
        if not queue_url:
            return False

        archivo_bytes = cert.get_archivo()
        password = cert.get_password()
        certificate_b64 = base64.b64encode(archivo_bytes).decode("ascii")
        company_id = empresa.id

        try:
            software_id, software_pin = (
                CertificadoDigitalService._resolver_credenciales_software({})
            )
        except CertificadoSoftwareRequiredError:
            if not _obtener_token_faclatam_empresa(company_id):
                return False
            encolar_solo_certificado_faclatam(
                company_id,
                certificate_b64=certificate_b64,
                certificate_password=password,
                incluir_environment_produccion=incluir_environment_produccion,
            )
            return True

        reconfigurar = CertificadoDigital.objects.exists()
        encolar_setup_habilitacion_certificado(
            user,
            empresa,
            software_id,
            software_pin,
            certificate_b64=certificate_b64,
            certificate_password=password,
            reconfigurar_faclatam=reconfigurar,
            incluir_environment_produccion=incluir_environment_produccion,
        )
        return True

    @staticmethod
    def subir_certificado_manual(
        user: "AbstractUser", validated_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Valida empresa, configura Faclatam (empresa → software → certificado) y
        persiste el certificado.

        Returns:
            {"message": str, "data": dict} con datos del certificado guardado.

        Raises:
            CertificadoEmpresaRequiredError: Si el usuario no tiene empresa.
            CertificadoNoPerteneceEmpresaError: Si el NIT del certificado no coincide.
            CertificadoSoftwareRequiredError: Si faltan ID/PIN de software.
            CertificadoCreateError: Si falla al guardar o encolar.
        """
        empresa = getattr(user, "empresa", None)
        if not empresa:
            raise CertificadoEmpresaRequiredError()

        validacion = validar_certificado_contra_empresa(empresa, validated_data)
        if not validacion["es_valido"]:
            raise CertificadoNoPerteneceEmpresaError(validacion_empresa=validacion)

        omitir_faclatam = bool(validated_data.get("omitir_faclatam"))
        software_id = ""
        software_pin = ""
        faclatam_pendiente_sin_software = False
        if omitir_faclatam:
            software_id = (validated_data.get("software_id") or "").strip()
            software_pin = (validated_data.get("software_pin") or "").strip()
            if software_id and software_pin:
                CertificadoDigitalService._persistir_credenciales_software(
                    software_id, software_pin
                )
        else:
            try:
                software_id, software_pin = (
                    CertificadoDigitalService._resolver_credenciales_software(
                        validated_data
                    )
                )
                CertificadoDigitalService._persistir_credenciales_software(
                    software_id, software_pin
                )
            except CertificadoSoftwareRequiredError:
                if not _obtener_token_faclatam_empresa(empresa.id):
                    faclatam_pendiente_sin_software = True
                else:
                    raise

        # Leer archivo una vez (se usa para SQS y para guardar en BD)
        archivo_bytes = validated_data["archivo"].read()
        password = validated_data["password"]

        queue_url = getattr(settings, "FACLATAM_SQS_REQUEST_QUEUE_URL", "") or ""
        if queue_url and not omitir_faclatam and not faclatam_pendiente_sin_software:
            try:
                certificate_b64 = base64.b64encode(archivo_bytes).decode("ascii")
                reconfigurar = bool(validated_data.get("reconfigurar_faclatam"))
                if not reconfigurar:
                    # Re-subida: re-sincronizar Faclatam (limpia token y recrea cadena).
                    reconfigurar = CertificadoDigital.objects.exists()
                if software_id and software_pin:
                    encolar_setup_habilitacion_certificado(
                        user,
                        empresa,
                        software_id,
                        software_pin,
                        certificate_b64=certificate_b64,
                        certificate_password=password,
                        reconfigurar_faclatam=reconfigurar,
                    )
                else:
                    encolar_solo_certificado_faclatam(
                        empresa.id,
                        certificate_b64=certificate_b64,
                        certificate_password=password,
                    )
            except (
                CertificadoEmpresaRequiredError,
                CertificadoNoPerteneceEmpresaError,
                CertificadoSoftwareRequiredError,
            ):
                raise
            except Exception as e:
                logger.exception("Error al enviar setup/certificado a SQS: %s", e)
                raise CertificadoCreateError(
                    mensaje=f"Error al encolar configuración en Faclatam: {e!s}",
                    solucion="Verifique la configuración de SQS e intente nuevamente.",
                ) from e
        elif faclatam_pendiente_sin_software:
            logger.info(
                "Certificado se guardará sin Faclatam aún (falta ID/PIN software); "
                "empresa_id=%s",
                empresa.id,
            )
        elif omitir_faclatam:
            logger.info(
                "omitir_faclatam=True: certificado se guardará sin encolar Faclatam "
                "(empresa_id=%s)",
                empresa.id,
            )
        else:
            logger.warning(
                "FACLATAM_SQS_REQUEST_QUEUE_URL no configurado; "
                "empresa/software/certificado no enviados a SQS."
            )

        # Guardar en nuestra base de datos
        try:
            cert = CertificadoDigital(
                vigencia_desde=validated_data.get("valido_desde"),
                vigencia_hasta=validated_data.get("valido_hasta"),
                emitido_por_nit=(validated_data.get("nit_certificado") or "")[:20],
                emitido_por_nombre=(validated_data.get("emitido_para") or "")[:150],
                emitido_por_serial=(validated_data.get("serial") or "")[:50],
                activo=True,
                tipo_compra=TipoCompraCertificadoChoices.COMPRA,
            )
            cert.set_archivo(archivo_bytes)
            cert.set_password(password)
            cert.save()
            cert.desactivar_otros()
        except (CertificadoEmpresaRequiredError, CertificadoNoPerteneceEmpresaError):
            raise
        except Exception as exc:
            logger.exception("Error al guardar certificado: %s", exc)
            raise CertificadoCreateError(
                mensaje=str(exc),
                solucion="Verifique el archivo y la contraseña e intente nuevamente.",
            ) from exc

        # Guardar también en EmpresaCertificadoDigital (catálogo admin)
        catalog_db = alias_bd_catalogo_certificado()
        try:
            with transaction.atomic(using=catalog_db):
                emp_cert = EmpresaCertificadoDigital(
                    suscriptor_empresa_id=empresa.id,
                    tipo_compra=TipoCompraCertificadoChoices.COMPRA,
                    clave=(password or "")[:250],
                    vigencia_desde=validated_data.get("valido_desde"),
                    vigencia_hasta=validated_data.get("valido_hasta"),
                    activo=True,
                    archivo=archivo_bytes,
                    emitido_por_nit=(validated_data.get("nit_certificado") or "")[:20],
                    emitido_por_nombre=(validated_data.get("emitido_para") or "")[:150],
                    emitido_por_serial=(validated_data.get("serial") or "")[:50],
                )
                emp_cert.save(using=catalog_db)
                EmpresaCertificadoDigital.objects.using(catalog_db).filter(
                    suscriptor_empresa_id=empresa.id
                ).exclude(pk=emp_cert.pk).update(activo=False)
                logger.info(
                    "Certificado registrado en EmpresaCertificadoDigital "
                    "(%s): id=%s, suscriptor_empresa_id=%s",
                    catalog_db,
                    emp_cert.pk,
                    empresa.id,
                )
                transaccion = (
                    TransaccionPago.objects.using(catalog_db)
                    .filter(
                        suscriptor_empresa_id=empresa.id,
                        tipo_compra=TransaccionTipoCompraChoices.CERTIFICADO_DIGITAL,
                        estado=TransaccionPagoEstadoChoices.PAGADA,
                        empresa_certificado_digital_id__isnull=True,
                    )
                    .order_by("-fecha_hora")
                    .first()
                )
                if transaccion:
                    transaccion.empresa_certificado_digital_id = emp_cert.pk
                    transaccion.save(
                        using=catalog_db,
                        update_fields=["empresa_certificado_digital_id"],
                    )
                    logger.info(
                        "TransaccionPago id=%s enlazada a "
                        "EmpresaCertificadoDigital id=%s (certificado subido "
                        "desde ERP).",
                        transaccion.id,
                        emp_cert.pk,
                    )
        except Exception as e:
            logger.warning(
                "No se pudo guardar en EmpresaCertificadoDigital (default): %s. Certificado ya guardado en BD empresa.",
                e,
                exc_info=True,
            )

        data = {
            "certificado_id": cert.pk,
            "vigencia_desde": str(cert.vigencia_desde) if cert.vigencia_desde else None,
            "vigencia_hasta": str(cert.vigencia_hasta) if cert.vigencia_hasta else None,
            "emitido_por_nit": cert.emitido_por_nit,
            "emitido_por_nombre": cert.emitido_por_nombre,
            "emitido_por_serial": cert.emitido_por_serial,
            "activo": cert.activo,
            "vigente": cert.vigente,
            "dias_restantes": cert.dias_restantes,
            "validacion_empresa": validacion,
        }
        return {
            "message": "Certificado guardado exitosamente.",
            "data": data,
        }

    @staticmethod
    def registrar_renovacion_si_corresponde(empresa_id: int) -> Dict[str, Any]:
        """Registra la renovación (segundo año del certificado) si corresponde.

        El certificado se compra por 2 años; la renovación para el cliente es cada año.
        Cuando ha pasado 1 año desde vigencia_desde, se crea un registro de RENOVACION
        en tabla de certificado (BD empresa) y en EmpresaCertificadoDigital (BD default).

        Returns:
            {"renovado": bool, "razon": str, "certificado_id": int|None, ...}
        """
        today = timezone.now().date()
        db_name = get_company_db_name(empresa_id)
        if not db_name:
            return {
                "renovado": False,
                "razon": "No se pudo resolver la BD de la empresa.",
            }

        cert_activo = (
            CertificadoDigital.objects.using(db_name).filter(activo=True).first()
        )
        if not cert_activo:
            return {"renovado": False, "razon": "No hay certificado activo."}

        if cert_activo.tipo_compra == TipoCompraCertificadoChoices.RENOVACION:
            return {
                "renovado": False,
                "razon": "El certificado actual ya es una renovación.",
            }

        if not cert_activo.vigencia_desde or not cert_activo.vigencia_hasta:
            return {
                "renovado": False,
                "razon": "El certificado no tiene fechas de vigencia.",
            }

        inicio_segundo_anno = cert_activo.vigencia_desde + timedelta(days=365)
        if today < inicio_segundo_anno:
            return {
                "renovado": False,
                "razon": f"Aún no ha pasado 1 año desde vigencia_desde ({cert_activo.vigencia_desde}).",
            }

        if today > cert_activo.vigencia_hasta:
            return {
                "renovado": False,
                "razon": "El certificado ya expiró. Debe subir uno nuevo (Compra).",
            }

        archivo_bytes = cert_activo.get_archivo()
        password = cert_activo.get_password()

        try:
            cert_renov = CertificadoDigital(
                vigencia_desde=cert_activo.vigencia_desde,
                vigencia_hasta=cert_activo.vigencia_hasta,
                emitido_por_nit=cert_activo.emitido_por_nit,
                emitido_por_nombre=cert_activo.emitido_por_nombre,
                emitido_por_serial=cert_activo.emitido_por_serial,
                activo=True,
                tipo_compra=TipoCompraCertificadoChoices.RENOVACION,
            )
            cert_renov.set_archivo(archivo_bytes)
            cert_renov.set_password(password)
            cert_renov.save(using=db_name)

            CertificadoDigital.objects.using(db_name).filter(activo=True).exclude(
                pk=cert_renov.pk
            ).update(activo=False)

            catalog_db = alias_bd_catalogo_certificado()
            emp_cert = EmpresaCertificadoDigital(
                suscriptor_empresa_id=empresa_id,
                tipo_compra=TipoCompraCertificadoChoices.RENOVACION,
                clave=(password or "")[:250],
                vigencia_desde=cert_activo.vigencia_desde,
                vigencia_hasta=cert_activo.vigencia_hasta,
                activo=True,
                archivo=archivo_bytes,
                emitido_por_nit=cert_activo.emitido_por_nit,
                emitido_por_nombre=cert_activo.emitido_por_nombre,
                emitido_por_serial=cert_activo.emitido_por_serial,
            )
            emp_cert.save(using=catalog_db)
            # Dejar solo este registro activo: el del segundo año (RENOVACION); el del año pasado queda activo=False
            EmpresaCertificadoDigital.objects.using(catalog_db).filter(
                suscriptor_empresa_id=empresa_id
            ).exclude(pk=emp_cert.pk).update(activo=False)

            logger.info(
                "Renovación registrada: empresa_id=%s, cert_id=%s, emp_cert_id=%s",
                empresa_id,
                cert_renov.pk,
                emp_cert.pk,
            )

            # Enviar correo al email registrado en SuscriptorEmpresa
            _enviar_correo_renovacion_certificado(empresa_id, cert_activo)

            return {
                "renovado": True,
                "razon": "Renovación (segundo año) registrada correctamente.",
                "certificado_id": cert_renov.pk,
            }
        except Exception as exc:
            logger.exception(
                "Error al registrar renovación para empresa %s: %s", empresa_id, exc
            )
            return {"renovado": False, "razon": str(exc)}

    @staticmethod
    def subir_certificado_rpa(
        validated_data: Dict[str, Any], db_name: str
    ) -> Dict[str, Any]:
        """Guarda un certificado digital enviado por el microservicio RPA.

        A diferencia de subir_certificado_manual, no requiere usuario con empresa:
        el db_name ya fue resuelto en la vista a partir del nit_empresa.

        Args:
            validated_data: Datos validados del serializer (archivo, password, metadatos).
            db_name: Nombre de la conexión a la BD de la empresa (ej. "empresa_15").

        Returns:
            {"message": str, "data": dict}

        Raises:
            CertificadoCreateError: Si falla al guardar.
        """
        archivo_bytes = validated_data["archivo"].read()
        password = validated_data["password"]

        try:
            cert = CertificadoDigital(
                vigencia_desde=validated_data.get("valido_desde"),
                vigencia_hasta=validated_data.get("valido_hasta"),
                emitido_por_nit=(validated_data.get("nit_certificado") or "")[:20],
                emitido_por_nombre=(validated_data.get("emitido_para") or "")[:150],
                emitido_por_serial=(validated_data.get("serial") or "")[:50],
                activo=True,
            )
            cert.set_archivo(archivo_bytes)
            cert.set_password(password)
            cert.save(using=db_name)

            # Desactivar otros certificados activos en la misma BD
            CertificadoDigital.objects.using(db_name).filter(activo=True).exclude(
                pk=cert.pk
            ).update(activo=False)

        except Exception as exc:
            logger.exception("Error al guardar certificado (RPA): %s", exc)
            raise CertificadoCreateError(
                mensaje=str(exc),
                solucion="Verifique el archivo y la contraseña e intente nuevamente.",
            ) from exc

        data = {
            "certificado_id": cert.pk,
            "vigencia_desde": str(cert.vigencia_desde) if cert.vigencia_desde else None,
            "vigencia_hasta": str(cert.vigencia_hasta) if cert.vigencia_hasta else None,
            "emitido_por_nit": cert.emitido_por_nit,
            "emitido_por_nombre": cert.emitido_por_nombre,
            "emitido_por_serial": cert.emitido_por_serial,
            "activo": cert.activo,
            "vigente": cert.vigente,
            "dias_restantes": cert.dias_restantes,
            "nit_empresa": validated_data.get("nit_empresa", ""),
            "db_name": db_name,
        }

        logger.info(
            "[RPA] Certificado guardado en %s — NIT cert: %s, emitido_para: %s",
            db_name,
            cert.emitido_por_nit,
            cert.emitido_por_nombre,
        )

        return {
            "message": "Certificado guardado exitosamente por RPA.",
            "data": data,
        }
