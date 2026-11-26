"""Servicio de configuración funcional contabilidad (firmas de informes)."""

from __future__ import annotations

from typing import Any

from ewoa.contabilidad.constants.configuracion_contabilidad_keys import (
    FIRMAS_INFORME_CONTABILIDAD,
)
from ewoa.contabilidad.errors.errores_configuracion_contabilidad import (
    ConfiguracionContabilidadDatosInvalidosError,
    ConfiguracionContabilidadPermissionError,
)
from ewoa.contabilidad.utils.firmas_contabilidad_storage import (
    MAX_FIRMA_BYTES,
    SLUGS_VALIDOS,
    delete_firma_file,
    get_firma_for_pdf,
    get_firma_url,
    upload_firma_file,
)
from ewoa.core.models.configuracion_general import ConfiguracionGeneral


class ConfiguracionContabilidadService:
    """Gestión de firmas para informes contables."""

    @staticmethod
    def _validar_permiso(user, action: str) -> None:
        permiso = (
            "contabilidad.view_plandecuentas"
            if action == "view"
            else "contabilidad.change_plandecuentas"
        )
        if not user or not user.is_authenticated or not user.has_perm(permiso):
            raise ConfiguracionContabilidadPermissionError(
                action="ver" if action == "view" else "modificar"
            )

    @staticmethod
    def _texto(valor: Any) -> str:
        if valor is None:
            return ""
        return str(valor).strip()

    @classmethod
    def _leer_firma(
        cls,
        clave_nombre: str,
        clave_id: str,
        clave_tarjeta: str,
        slug: str = "",
    ) -> dict[str, str]:
        return {
            "nombre": ConfiguracionGeneral.get_text(clave_nombre, default=""),
            "identificacion": ConfiguracionGeneral.get_text(clave_id, default=""),
            "tarjeta_profesional": ConfiguracionGeneral.get_text(
                clave_tarjeta, default=""
            ),
            "firma_url": get_firma_url(slug) if slug else "",
        }

    @classmethod
    def _guardar_texto(cls, clave: str, valor: str) -> None:
        texto = cls._texto(valor)
        config = ConfiguracionGeneral.objects.filter(configuracion=clave).first()
        if not texto:
            if config:
                config.delete()
            return
        if config:
            config.valor_texto = texto[:100]
            config.save(update_fields=["valor_texto"])
        else:
            ConfiguracionGeneral.objects.create(
                configuracion=clave,
                valor_texto=texto[:100],
            )

    @classmethod
    def obtener_firmas(cls, user) -> dict[str, Any]:
        cls._validar_permiso(user, "view")
        firmas = {}
        for item in FIRMAS_INFORME_CONTABILIDAD:
            slug = item[0]
            clave_nombre, clave_id, clave_tarjeta = item[2], item[3], item[4]
            firmas[slug] = cls._leer_firma(
                clave_nombre, clave_id, clave_tarjeta, slug=slug
            )
        return {
            "message": "Configuración de firmas contables",
            "data": {"firmas": firmas},
        }

    @classmethod
    def registrar_firmas(cls, user, payload: dict[str, Any]) -> dict[str, Any]:
        cls._validar_permiso(user, "change")
        firmas_payload = payload.get("firmas")
        if not isinstance(firmas_payload, dict):
            raise ConfiguracionContabilidadDatosInvalidosError(
                "Debe enviar el objeto firmas con la configuración.",
                field="firmas",
            )

        for item in FIRMAS_INFORME_CONTABILIDAD:
            slug = item[0]
            clave_nombre, clave_id, clave_tarjeta = item[2], item[3], item[4]
            datos = firmas_payload.get(slug)
            if datos is None:
                continue
            if not isinstance(datos, dict):
                raise ConfiguracionContabilidadDatosInvalidosError(
                    f"La firma '{slug}' debe ser un objeto.",
                    field=f"firmas.{slug}",
                )
            cls._guardar_texto(clave_nombre, datos.get("nombre", ""))
            cls._guardar_texto(clave_id, datos.get("identificacion", ""))
            cls._guardar_texto(clave_tarjeta, datos.get("tarjeta_profesional", ""))

        return cls.obtener_firmas(user)

    @classmethod
    def subir_firma_imagen(cls, user, slug: str, file) -> dict[str, Any]:
        cls._validar_permiso(user, "change")
        if not slug or slug not in SLUGS_VALIDOS:
            raise ConfiguracionContabilidadDatosInvalidosError(
                f"El rol de firma '{slug}' no es válido.",
                field="slug",
            )
        if not file:
            raise ConfiguracionContabilidadDatosInvalidosError(
                "Debe enviar un archivo de imagen.",
                field="imagen",
            )
        if getattr(file, "size", 0) > MAX_FIRMA_BYTES:
            raise ConfiguracionContabilidadDatosInvalidosError(
                f"La imagen supera el tamaño máximo permitido ({MAX_FIRMA_BYTES // (1024 * 1024)} MB).",
                field="imagen",
            )
        try:
            upload_firma_file(user, slug, file)
            url = get_firma_url(slug)
            return {
                "message": "Firma actualizada correctamente",
                "data": {"slug": slug, "firma_url": url},
            }
        except ValueError as exc:
            raise ConfiguracionContabilidadDatosInvalidosError(
                str(exc), field="imagen"
            ) from exc

    @classmethod
    def eliminar_firma_imagen(cls, user, slug: str) -> dict[str, Any]:
        cls._validar_permiso(user, "change")
        if not slug or slug not in SLUGS_VALIDOS:
            raise ConfiguracionContabilidadDatosInvalidosError(
                f"El rol de firma '{slug}' no es válido.",
                field="slug",
            )
        delete_firma_file(user, slug, delete_config_row=True)
        return {
            "message": "Firma eliminada correctamente",
            "data": {"slug": slug},
        }

    @classmethod
    def firmas_para_informe(cls) -> dict[str, dict[str, Any]]:
        """Lectura sin permiso para plantillas PDF/Excel."""
        firmas = {}
        for item in FIRMAS_INFORME_CONTABILIDAD:
            slug = item[0]
            clave_nombre, clave_id, clave_tarjeta = item[2], item[3], item[4]
            datos = cls._leer_firma(clave_nombre, clave_id, clave_tarjeta, slug=slug)
            firma_pdf = get_firma_for_pdf(slug)
            if firma_pdf:
                datos["firma_base64"] = firma_pdf[0]
                datos["firma_mime_type"] = firma_pdf[1]
            else:
                datos["firma_base64"] = None
                datos["firma_mime_type"] = None
            firmas[slug] = datos
        return firmas
