"""
Prueba E2E de facturación electrónica (FEP + NCV) para empresa de pruebas.

Invocado desde admin-back vía API interna. Reutiliza DocumentoService,
DocumentoItemService y el envío electrónico ya disparado por pagar_documento.
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from decimal import Decimal
from typing import Any, Dict, Iterator, Optional, Tuple

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from ewoa.core.middleware import (
    _thread_locals,
    clear_current_db_name,
    set_current_db_name,
    set_current_user,
)
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    DocumentoItem,
    EstadoEdicionChoices,
    EstadoEnvioChoices,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_payload_adapter import DocumentoPayloadSerializer
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.reenvio_facturacion_electronica_service import (
    ejecutar_envio_facturacion_electronica,
)

logger = logging.getLogger(__name__)

MENSAJE_ERROR_INTERNO = (
    "Error interno al ejecutar la prueba de facturación electrónica."
)

OBSERVACION_PRUEBA = "DOCUMENTO ELECTRONICO DE PRUEBA DIAN DESDE ADMIN"
VALOR_PRUEBA = Decimal("100")
_LOCK_KEY_FMT = "prueba_fe_admin:lock:empresa:{empresa_id}"

# Reexport para tests (valor por defecto en settings)
EMPRESA_PRUEBA_ID = settings.PRUEBA_FE_ADMIN_EMPRESA_ID


class PruebaFacturacionElectronicaAdminError(Exception):
    def __init__(
        self,
        mensaje: str,
        etapa: str,
        detalle: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.etapa = etapa
        self.detalle = detalle or {}


@contextmanager
def _tenant_operacion_context(using_db: str) -> Iterator[None]:
    """
    En /api/internal/ force_default_db=True fuerza el router a default.
    Desactivarlo mientras se opera el tenant.
    """
    prev_force = getattr(_thread_locals, "force_default_db", False)
    _thread_locals.force_default_db = False
    set_current_db_name(using_db)
    try:
        yield
    finally:
        clear_current_db_name()
        _thread_locals.force_default_db = prev_force


@contextmanager
def _actor_auditoria_context(user) -> Iterator[None]:
    """
    audit_logentry toma el actor de request.user (threadlocal), no del usuario
    que pasa DocumentoService. En /api/internal/ forzamos el usuario de servicio.
    """
    from ewoa.audit.middleware import threadlocal as audit_threadlocal

    prev_tl_user = getattr(_thread_locals, "current_user", None)
    had_auditlog = hasattr(audit_threadlocal, "auditlog")
    prev_auditlog = dict(audit_threadlocal.auditlog) if had_auditlog else None

    set_current_user(user)
    if had_auditlog:
        audit_threadlocal.auditlog["user"] = user
    else:
        audit_threadlocal.auditlog = {
            "signal_duid": None,
            "remote_addr": None,
            "user": user,
        }
    try:
        yield
    finally:
        if prev_tl_user is not None:
            set_current_user(prev_tl_user)
        elif hasattr(_thread_locals, "current_user"):
            delattr(_thread_locals, "current_user")
        if prev_auditlog is not None:
            audit_threadlocal.auditlog = prev_auditlog
        elif had_auditlog:
            delattr(audit_threadlocal, "auditlog")


class PruebaFacturacionElectronicaAdminService:
    @classmethod
    def ejecutar(cls, empresa_id: int) -> Dict[str, Any]:
        empresa_prueba_id = settings.PRUEBA_FE_ADMIN_EMPRESA_ID
        if empresa_id != empresa_prueba_id:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=(
                    f"Solo está permitida la empresa de pruebas id={empresa_prueba_id}."
                ),
                etapa="validacion_empresa",
            )

        using_db = get_company_db_name(empresa_id)
        if not using_db:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=f"No se resolvió la BD del tenant para empresa {empresa_id}.",
                etapa="validacion_empresa",
            )

        lock_key = _LOCK_KEY_FMT.format(empresa_id=empresa_id)
        if not cache.add(lock_key, "1", timeout=settings.PRUEBA_FE_ADMIN_LOCK_SECONDS):
            raise PruebaFacturacionElectronicaAdminError(
                mensaje="Ya hay una prueba de facturación electrónica en ejecución.",
                etapa="ejecucion_en_curso",
            )

        try:
            user = cls._preparar_usuario_servicio_para_documentos(
                cls._asegurar_usuario_en_tenant(
                    cls._obtener_usuario_servicio(empresa_prueba_id),
                    using_db,
                ),
                using_db=using_db,
                empresa_id=empresa_prueba_id,
            )
            inicio = timezone.now()
            resultado: Dict[str, Any] = {
                "empresa_id": empresa_id,
                "observacion": OBSERVACION_PRUEBA,
                "exito": False,
                "etapa": None,
                "factura": None,
                "nota_credito": None,
                "inicio": inicio.isoformat(),
            }

            with _tenant_operacion_context(using_db), _actor_auditoria_context(user):
                factura_id: Optional[int] = None
                nc_id: Optional[int] = None
                try:
                    factura_id, factura_item_id = cls._crear_factura_con_item(
                        user, using_db
                    )
                    resultado["factura"] = cls._esperar_documento_electronico_tras_pago(
                        documento_id=factura_id,
                        empresa_id=empresa_id,
                        using_db=using_db,
                        user=user,
                        etiqueta="factura",
                    )

                    if not resultado["factura"].get("exito"):
                        resultado["etapa"] = (
                            resultado["factura"].get("etapa") or "esperar_factura_dian"
                        )
                        resultado["mensaje"] = resultado["factura"].get("mensaje")
                        resultado["limpieza"] = (
                            cls._limpiar_documentos_prueba_al_fallar(
                                user, factura_id=factura_id, nc_id=None
                            )
                        )
                        return cls._finalizar(resultado, inicio)

                    nc_id = cls._crear_nota_credito(
                        user, factura_id, factura_item_id, using_db
                    )
                    resultado["nota_credito"] = (
                        cls._esperar_documento_electronico_tras_pago(
                            documento_id=nc_id,
                            empresa_id=empresa_id,
                            using_db=using_db,
                            user=user,
                            etiqueta="nota_credito",
                        )
                    )

                    factura_ok = bool(resultado["factura"].get("exito"))
                    nc_ok = bool(resultado["nota_credito"].get("exito"))
                    resultado["exito"] = factura_ok and nc_ok
                    if not resultado["exito"]:
                        if not nc_ok:
                            resultado["etapa"] = (
                                resultado["nota_credito"].get("etapa")
                                or "esperar_nc_dian"
                            )
                            resultado["mensaje"] = resultado["nota_credito"].get(
                                "mensaje"
                            )
                        resultado["limpieza"] = (
                            cls._limpiar_documentos_prueba_al_fallar(
                                user, factura_id=factura_id, nc_id=nc_id
                            )
                        )
                        return cls._finalizar(resultado, inicio)

                    resultado["mensaje"] = (
                        "Prueba de facturación electrónica completada exitosamente."
                    )
                    return cls._finalizar(resultado, inicio)
                except PruebaFacturacionElectronicaAdminError as exc:
                    resultado["etapa"] = exc.etapa
                    resultado["mensaje"] = exc.mensaje
                    resultado["detalle"] = exc.detalle
                    detalle = exc.detalle or {}
                    if factura_id is None and detalle.get("factura_id"):
                        factura_id = int(detalle["factura_id"])
                    if nc_id is None and detalle.get("nc_id"):
                        nc_id = int(detalle["nc_id"])
                    if (
                        nc_id is None
                        and factura_id is not None
                        and detalle.get("documento_id")
                    ):
                        doc_id = int(detalle["documento_id"])
                        if doc_id != factura_id:
                            nc_id = doc_id
                    elif factura_id is None and detalle.get("documento_id"):
                        factura_id = int(detalle["documento_id"])
                    resultado["limpieza"] = cls._limpiar_documentos_prueba_al_fallar(
                        user, factura_id=factura_id, nc_id=nc_id
                    )
                    return cls._finalizar(resultado, inicio)
                except Exception:
                    logger.exception(
                        "[PRUEBA_FE_ADMIN] Error inesperado empresa_id=%s", empresa_id
                    )
                    resultado["etapa"] = resultado.get("etapa") or "error_inesperado"
                    resultado["mensaje"] = MENSAJE_ERROR_INTERNO
                    resultado["limpieza"] = cls._limpiar_documentos_prueba_al_fallar(
                        user, factura_id=factura_id, nc_id=nc_id
                    )
                    return cls._finalizar(resultado, inicio)
        finally:
            cache.delete(lock_key)

    @staticmethod
    def _limpiar_documentos_prueba_al_fallar(
        user,
        *,
        factura_id: Optional[int],
        nc_id: Optional[int],
    ) -> Dict[str, Any]:
        """Elimina documentos creados en la prueba si el flujo no terminó bien."""
        eliminados: list[int] = []
        errores: list[Dict[str, Any]] = []
        vistos: set[int] = set()
        for doc_id in (nc_id, factura_id):
            if not doc_id or doc_id in vistos:
                continue
            vistos.add(doc_id)
            if not Documento.objects.filter(id=doc_id).exists():
                continue
            try:
                DocumentoService.delete_documento(user, doc_id)
                eliminados.append(doc_id)
            except Exception as exc:
                logger.warning(
                    "[PRUEBA_FE_ADMIN] No se pudo eliminar documento_id=%s: %s",
                    doc_id,
                    exc,
                )
                errores.append({"documento_id": doc_id, "mensaje": str(exc)})
        return {"eliminados": eliminados, "errores": errores}

    @staticmethod
    def _obtener_usuario_servicio(empresa_prueba_id: int):
        usuario_id = settings.PRUEBA_FE_ADMIN_USUARIO
        User = get_user_model()
        try:
            user = User.all_objects.using("default").get(
                id=usuario_id, empresa_id=empresa_prueba_id, is_active=True
            )
        except User.DoesNotExist:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=(
                    f"Usuario de servicio id={usuario_id} no encontrado "
                    f"para empresa {empresa_prueba_id}."
                ),
                etapa="validacion_usuario",
            )
        return user

    @staticmethod
    def _asegurar_usuario_en_tenant(user, using_db: str):
        """
        audit_logentry en tenant referencia users_user por FK; el usuario de
        servicio vive en default y debe existir en la BD de la empresa.

        No usar finalizar_empresa_bodega: en tenant no hace falta replicar
        core_suscriptorempresa ni forzar empresa_id/bodega_id (eso rompe en RDS
        sin permiso session_replication_role). La bodega del ítem se resuelve aparte.
        """
        from django.db import connections

        from ewoa.users.utils import sync_user_to_company_db

        sync_user_to_company_db(user, finalizar_empresa_bodega=False)
        connections[using_db].ensure_connection()

        User = get_user_model()
        try:
            return User.all_objects.using(using_db).get(
                pk=user.pk,
                is_active=True,
                is_deleted=False,
            )
        except User.DoesNotExist:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=(
                    f"El usuario de servicio id={user.pk} no está disponible en la "
                    f"BD tenant ({using_db}). Sincronice el usuario en la empresa o "
                    f"ajuste PRUEBA_FE_ADMIN_USUARIO."
                ),
                etapa="validacion_usuario",
            )

    @staticmethod
    def _prefijo_documento_prueba_configurado() -> str:
        """Igual que el flujo que funcionó en prod: PRUEBA_FE_ADMIN_PREFIJO (default '.')."""
        return (settings.PRUEBA_FE_ADMIN_PREFIJO or ".").strip()

    @classmethod
    def _bodega_tenant_para_prefijo_prueba(cls, using_db: str) -> Tuple[int, str]:
        from ewoa.inventory.models.bodega import Bodega

        prefijo = cls._prefijo_documento_prueba_configurado()
        bodega = (
            Bodega.objects.using(using_db).filter(prefijo=prefijo, activo=True).first()
        )
        if not bodega:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=(
                    f"No hay bodega activa con prefijo '{prefijo}' en la empresa "
                    f"(variable PRUEBA_FE_ADMIN_PREFIJO)."
                ),
                etapa="validacion_bodega",
            )
        return int(bodega.pk), prefijo

    @classmethod
    def _preparar_usuario_servicio_para_documentos(
        cls, user, *, using_db: str, empresa_id: int
    ):
        """
        DocumentoService exige que el prefijo del documento coincida con la bodega
        del usuario. Alineamos el actor en tenant a la bodega de PRUEBA_FE_ADMIN_PREFIJO.
        """
        from ewoa.users.utils import forzar_empresa_bodega_usuario_en_tenant

        bodega_id, _ = cls._bodega_tenant_para_prefijo_prueba(using_db)
        forzar_empresa_bodega_usuario_en_tenant(
            user, empresa_id=empresa_id, bodega_id=bodega_id
        )
        User = get_user_model()
        tenant_user = User.all_objects.using(using_db).get(
            pk=user.pk,
            is_active=True,
            is_deleted=False,
        )
        tenant_user.empresa_id = empresa_id
        tenant_user.bodega_id = bodega_id
        return tenant_user

    @classmethod
    def _bodega_id_para_documento_prueba(cls, user, using_db: str) -> int:
        return cls._bodega_tenant_para_prefijo_prueba(using_db)[0]

    @classmethod
    def _prefijo_bodega_para_documento_prueba(cls, user, using_db: str) -> str:
        return cls._prefijo_documento_prueba_configurado()

    @classmethod
    def _crear_factura_con_item(cls, user, using_db: str) -> Tuple[int, int]:
        etapa = "crear_factura"
        prefijo_bodega = cls._prefijo_bodega_para_documento_prueba(user, using_db)
        try:
            payload = {
                "tipo_de_documento": settings.PRUEBA_FE_ADMIN_TIPO_FEP_ID,
                "prefijo": prefijo_bodega,
                "fecha": timezone.localdate().isoformat(),
                "tercero": settings.PRUEBA_FE_ADMIN_TERCERO_ID,
                "forma_de_pago": settings.PRUEBA_FE_ADMIN_FORMA_PAGO_ID,
                "vendedor": settings.PRUEBA_FE_ADMIN_VENDEDOR_ID,
                "observaciones": OBSERVACION_PRUEBA,
            }
            creado = DocumentoService.crear_documento(
                user, DocumentoPayloadSerializer(payload)
            )
            factura_id = int(creado["data"]["id"])
        except Exception as exc:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=f"No se pudo crear la factura de prueba: {exc}",
                etapa=etapa,
            ) from exc

        etapa = "item_factura"
        bodega_id = cls._bodega_id_para_documento_prueba(user, using_db)
        try:
            item_payload = {
                "documento": factura_id,
                "producto": settings.PRUEBA_FE_ADMIN_PRODUCTO_ID,
                "bodega": bodega_id,
                "cantidad": "1",
                "precio_unitario": str(VALOR_PRUEBA),
            }
            item_res = DocumentoItemService.crear_item(
                user, DocumentoPayloadSerializer(item_payload)
            )
            item_id = int(item_res["data"]["id"])
        except Exception as exc:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=f"No se pudo crear el ítem de la factura: {exc}",
                etapa=etapa,
                detalle={"factura_id": factura_id},
            ) from exc

        cls._cerrar_y_pagar(
            user,
            factura_id,
            using_db,
            etapa_cerrar="cerrar_factura",
            etapa_pagar="pagar_factura",
        )
        return factura_id, item_id

    @classmethod
    def _crear_nota_credito(
        cls, user, factura_id: int, factura_item_id: int, using_db: str
    ) -> int:
        etapa = "crear_nc"
        prefijo_bodega = cls._prefijo_bodega_para_documento_prueba(user, using_db)
        try:
            payload = {
                "tipo_de_documento": settings.PRUEBA_FE_ADMIN_TIPO_NCV_ID,
                "prefijo": prefijo_bodega,
                "fecha": timezone.localdate().isoformat(),
                "tercero": settings.PRUEBA_FE_ADMIN_TERCERO_ID,
                "vendedor": settings.PRUEBA_FE_ADMIN_VENDEDOR_ID,
                "factura_origen": factura_id,
                "observaciones": OBSERVACION_PRUEBA,
                "info_electronica": {
                    "motivo_nota_dian": settings.PRUEBA_FE_ADMIN_MOTIVO_NOTA_DIAN_ID,
                    "tipo_operacion_dian": settings.PRUEBA_FE_ADMIN_TIPO_OPERACION_DIAN_ID,
                },
            }
            creado = DocumentoService.crear_documento(
                user, DocumentoPayloadSerializer(payload)
            )
            nc_id = int(creado["data"]["id"])
        except Exception as exc:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=f"No se pudo crear la nota crédito: {exc}",
                etapa=etapa,
                detalle={"factura_id": factura_id},
            ) from exc

        etapa = "item_nc"
        try:
            factura_item = DocumentoItem.objects.using(using_db).get(id=factura_item_id)
            item_payload = {
                "documento": nc_id,
                "producto": factura_item.producto_id,
                "bodega": factura_item.bodega_id,
                "cantidad": str(factura_item.cantidad),
                "precio_unitario": str(factura_item.precio_unitario),
                "item_origen": factura_item_id,
            }
            DocumentoItemService.crear_item(
                user, DocumentoPayloadSerializer(item_payload)
            )
        except Exception as exc:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=f"No se pudo crear el ítem de la nota crédito: {exc}",
                etapa=etapa,
                detalle={"factura_id": factura_id, "nc_id": nc_id},
            ) from exc

        cls._cerrar_y_pagar(
            user,
            nc_id,
            using_db,
            etapa_cerrar="cerrar_nc",
            etapa_pagar="pagar_nc",
            factura_id=factura_id,
        )
        return nc_id

    @staticmethod
    def _cerrar_y_pagar(
        user,
        documento_id: int,
        using_db: str,
        *,
        etapa_cerrar: str,
        etapa_pagar: str,
        factura_id: Optional[int] = None,
    ) -> None:
        detalle = {"documento_id": documento_id}
        if factura_id:
            detalle["factura_id"] = factura_id

        documento = Documento.objects.using(using_db).get(id=documento_id)
        pago_payload = {
            "pagos": [
                {
                    "forma_pago": settings.PRUEBA_FE_ADMIN_FORMA_PAGO_ID,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
            "imprimir": False,
        }
        # FEP/NCV con pago múltiple + CxC: interfaz exige pagado antes de cerrar.
        # pagar_documento cierra edición, marca pagado e encola FE (flujo UI estándar).
        try:
            DocumentoService.pagar_documento(user, documento_id, pago_payload)
        except Exception as exc:
            raise PruebaFacturacionElectronicaAdminError(
                mensaje=f"No se pudo pagar el documento: {exc}",
                etapa=etapa_pagar,
                detalle=detalle,
            ) from exc

        documento.refresh_from_db()
        if documento.estado_edicion != EstadoEdicionChoices.EDICION_CERRADA:
            try:
                DocumentoService.cerrar_edicion(user, documento_id)
            except Exception as exc:
                raise PruebaFacturacionElectronicaAdminError(
                    mensaje=f"No se pudo cerrar el documento: {exc}",
                    etapa=etapa_cerrar,
                    detalle=detalle,
                ) from exc

    @classmethod
    def _esperar_documento_electronico_tras_pago(
        cls,
        *,
        documento_id: int,
        empresa_id: int,
        using_db: str,
        user,
        etiqueta: str,
    ) -> Dict[str, Any]:
        """
        pagar_documento ya encola el envío vía ejecutar_envio_facturacion_electronica.
        Aquí solo reintenta si quedó SIN_ENVIAR/ERROR y luego espera la respuesta DIAN.
        """
        esperar_etapa = f"esperar_{etiqueta}_dian"
        reenviar_etapa = f"reenviar_{etiqueta}"
        documento = Documento.objects.using(using_db).get(id=documento_id)

        de = (
            DocumentoElectronico.objects.using(using_db)
            .filter(documento_id=documento_id)
            .first()
        )
        if not de:
            return {
                "exito": False,
                "etapa": esperar_etapa,
                "mensaje": "No existe registro electrónico del documento.",
                "documento_id": documento_id,
                "prefijo": documento.prefijo,
                "numero_documento": documento.numero_documento,
            }

        if de.estado_envio == EstadoEnvioChoices.ENVIADO:
            resultado = cls._resultado_desde_documento_electronico(de, exito=True)
        elif de.estado_envio in (
            EstadoEnvioChoices.SIN_ENVIAR,
            EstadoEnvioChoices.ERROR,
        ):
            try:
                ejecutar_envio_facturacion_electronica(
                    documento_id=documento_id,
                    db_name=using_db,
                    user=user,
                    company_id_override=empresa_id,
                )
            except Exception as exc:
                logger.warning(
                    "[PRUEBA_FE_ADMIN] Reenvío electrónico documento_id=%s: %s",
                    documento_id,
                    exc,
                )
                return {
                    "exito": False,
                    "etapa": reenviar_etapa,
                    "mensaje": str(exc),
                    "documento_id": documento_id,
                    "prefijo": documento.prefijo,
                    "numero_documento": documento.numero_documento,
                }
            resultado = cls._esperar_respuesta_dian(documento_id, using_db)
        else:
            resultado = cls._esperar_respuesta_dian(documento_id, using_db)

        resultado["documento_id"] = documento_id
        resultado["prefijo"] = documento.prefijo
        resultado["numero_documento"] = documento.numero_documento
        if not resultado.get("exito"):
            resultado["etapa"] = resultado.get("etapa") or esperar_etapa
        return resultado

    @staticmethod
    def _resultado_desde_documento_electronico(
        de: DocumentoElectronico, *, exito: bool
    ) -> Dict[str, Any]:
        return {
            "exito": exito,
            "estado_envio": de.estado_envio,
            "estado_envio_desc": "Enviado" if exito else "Error",
            "cufe": de.cufe or "",
            "response_mensaje": de.response_mensaje or "",
            "mensaje": (
                de.response_mensaje or "DIAN devolvió error en el envío."
                if not exito
                else ""
            ),
        }

    @staticmethod
    def _esperar_respuesta_dian(documento_id: int, using_db: str) -> Dict[str, Any]:
        poll_timeout = settings.PRUEBA_FE_ADMIN_POLL_TIMEOUT_SECONDS
        poll_interval = settings.PRUEBA_FE_ADMIN_POLL_INTERVAL_SECONDS
        deadline = time.monotonic() + poll_timeout
        while time.monotonic() < deadline:
            de = (
                DocumentoElectronico.objects.using(using_db)
                .filter(documento_id=documento_id)
                .first()
            )
            if not de:
                return {
                    "exito": False,
                    "mensaje": "No existe registro electrónico del documento.",
                    "estado_envio": None,
                }
            if de.estado_envio == EstadoEnvioChoices.ENVIADO:
                return PruebaFacturacionElectronicaAdminService._resultado_desde_documento_electronico(
                    de, exito=True
                )
            if de.estado_envio == EstadoEnvioChoices.ERROR:
                return PruebaFacturacionElectronicaAdminService._resultado_desde_documento_electronico(
                    de, exito=False
                )
            time.sleep(poll_interval)

        de = (
            DocumentoElectronico.objects.using(using_db)
            .filter(documento_id=documento_id)
            .first()
        )
        return {
            "exito": False,
            "mensaje": (
                f"Tiempo de espera agotado ({poll_timeout}s) sin respuesta DIAN."
            ),
            "estado_envio": de.estado_envio if de else None,
            "cufe": (de.cufe or "") if de else "",
            "response_mensaje": (de.response_mensaje or "") if de else "",
        }

    @staticmethod
    def _finalizar(resultado: Dict[str, Any], inicio) -> Dict[str, Any]:
        fin = timezone.now()
        resultado["fin"] = fin.isoformat()
        resultado["duracion_segundos"] = round((fin - inicio).total_seconds(), 2)
        return resultado
