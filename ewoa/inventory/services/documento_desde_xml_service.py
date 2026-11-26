"""Servicio para crear documentos desde archivos XML UBL.

Homologa la creación vía ``DocumentoService.crear_documento`` para reutilizar
validaciones (periodo, prefijo, consecutivos, resolución, documento externo, etc.).
"""

import json
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any, Dict, List, NamedTuple, Optional, Tuple

from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.pais import Ciudad
from ewoa.common.models.tercero import (
    Tercero,
    TerceroEmail,
    TerceroTelefono,
    TipoDeIdentificacion,
)
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoAlreadyExistsError
from ewoa.inventory.errors.errores_documento_item import (
    DocumentoItemCreateError,
    DocumentoItemPermissionError,
    DocumentoItemRequiredFieldError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    DocumentoItem,
    EstadoEnvioChoices,
)
from ewoa.inventory.models.forma_pago import FormaDePago, ValoresMetodoDePagoDian
from ewoa.inventory.models.producto_tercero_mapeo import ProductoTerceroMapeo
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento, TipoDocumentoConsecutivo
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.producto_tercero_mapeo_service import (
    ProductoTerceroMapeoService,
)
from ewoa.inventory.utils.importar_documento_utils import (
    obtener_nit_empresa,
    obtener_prefijos_bodega,
)
from ewoa.inventory.utils.xml_cabecera import (
    extraer_xml_desde_archivo,
    obtener_datos_cabecera_xml,
    parsear_numero_factura,
    parsear_xml_a_dict,
)
from ewoa.inventory.utils.xml_items import obtener_items_factura_xml

logger = logging.getLogger(__name__)

# TODO(pruebas): volver a True antes de producción — D8 NIT adquiriente vs empresa tenant
VALIDAR_NIT_ADQUIRIENTE_COMPRA_D8 = False

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class _PayloadSerializer:
    """
    Adaptador mínimo para ``DocumentoService.crear_documento``.
    """

    def __init__(self, data: Dict[str, Any]):
        self.initial_data = data


class _CabeceraCompraXml(NamedTuple):
    documento: Documento
    ya_existia: bool
    motivo: Optional[str]
    data: Optional[Dict[str, Any]] = None


class TerceroNoExisteError(Exception):
    """
    El tercero con el NIT del XML no existe.
    """

    def __init__(self, nit: str):
        self.nit = nit
        self.detail = {
            "mensaje": f"No existe un tercero con NIT {nit}. Debe registrarlo primero.",
            "solucion": "Registre el tercero en el módulo de terceros antes de crear el documento desde XML.",
        }
        self.status_code = 400
        super().__init__(self.detail["mensaje"])


class DocumentoDesdeXmlError(Exception):
    """
    Error genérico al crear documento desde XML.
    """

    def __init__(self, mensaje: str, solucion: str = ""):
        self.detail = {"mensaje": mensaje, "solucion": solucion}
        self.status_code = 400
        super().__init__(mensaje)


class DocumentoDesdeXmlService:
    """
    Servicio para crear documentos desde XML.
    """

    @staticmethod
    def _normalizar_nit(nit: str) -> str:
        """
        Normaliza un NIT removiendo puntos, guiones y espacios.
        """
        if not nit:
            return ""
        return nit.replace(".", "").replace("-", "").replace(" ", "").upper()

    @staticmethod
    def _obtener_tipo_identificacion_por_codigo(
        codigo_dian: str,
    ) -> Optional[TipoDeIdentificacion]:
        """Obtiene el tipo de identificación por código DIAN.

        Args:
            codigo_dian: Código DIAN (ej: "31" para NIT, "13" para Cédula)

        Returns:
            Instancia de TipoDeIdentificacion o None si hay error
        """
        try:
            tipo = TipoDeIdentificacion.objects.filter(codigo_dian=codigo_dian).first()
            if tipo:
                return tipo

            logger.warning(
                f"No se encontró tipo de identificación con código DIAN {codigo_dian}"
            )
            return None

        except Exception as e:
            logger.error(
                f"Error al obtener tipo de identificación código DIAN {codigo_dian}: {str(e)}",
                exc_info=True,
            )
            return None

    @staticmethod
    def _tipo_identificacion_por_reglas_nit(
        nit: str,
    ) -> Tuple[Optional[TipoDeIdentificacion], bool]:
        if len(nit) == 9 and (nit.startswith("9") or nit.startswith("8")):
            tipo = DocumentoDesdeXmlService._obtener_tipo_identificacion_por_codigo(
                "31"
            )
            return tipo, False
        tipo = DocumentoDesdeXmlService._obtener_tipo_identificacion_por_codigo("13")
        return tipo, True

    @staticmethod
    def _determinar_tipo_identificacion(
        nit: str,
    ) -> Tuple[Optional[TipoDeIdentificacion], bool]:
        """Determina el tipo de identificación basado en el NIT.

        Basado en la lógica de Visual Basic.

        Args:
            nit: NIT del tercero (normalizado)

        Returns:
            Tupla (TipoDeIdentificacion, es_cliente)
            - es_cliente: True si es cédula (persona natural), False si es NIT (empresa)
        """
        try:
            return DocumentoDesdeXmlService._tipo_identificacion_por_reglas_nit(nit)
        except Exception as e:
            logger.error(
                f"Error al determinar tipo de identificación para NIT {nit}: {str(e)}",
                exc_info=True,
            )
            # Fallback a NIT
            tipo = DocumentoDesdeXmlService._obtener_tipo_identificacion_por_codigo(
                "31"
            )
            return tipo, False

    @staticmethod
    def _separar_nombres_apellidos(nombre_completo: str) -> Tuple[str, str, str, str]:
        """Separa nombres y apellidos desde un nombre completo.

        Basado en la lógica de Visual Basic Devolver_Nombres_Apellidos.

        Args:
            nombre_completo: Nombre completo del cliente

        Returns:
            Tupla (nombre_1, nombre_2, apellido_1, apellido_2)
        """
        if not nombre_completo:
            return "", "", "", ""

        # Limpiar espacios múltiples
        nombre_limpio = nombre_completo.strip()
        while "  " in nombre_limpio:
            nombre_limpio = nombre_limpio.replace("  ", " ")

        partes = nombre_limpio.split()
        return DocumentoDesdeXmlService._partes_nombre_apellidos_por_conteo(partes)

    @staticmethod
    def _partes_nombre_apellidos_por_conteo(
        partes: List[str],
    ) -> Tuple[str, str, str, str]:
        num_partes = len(partes)
        if num_partes == 0:
            return "", "", "", ""
        if num_partes == 1:
            return partes[0], "", partes[0], ""
        if num_partes == 2:
            return partes[0], "", partes[1], ""
        if num_partes == 3:
            return partes[0], "", partes[1], partes[2]
        return partes[0], partes[1], partes[2], partes[3] if num_partes > 3 else ""

    @staticmethod
    def _resolver_ciudad(
        ciudad_codigo: str = "", ciudad_nombre: str = ""
    ) -> Optional[Ciudad]:
        if ciudad_codigo:
            ciudad = Ciudad.objects.filter(
                codigo_dane=str(ciudad_codigo).strip()
            ).first()
            if ciudad:
                return ciudad
        if ciudad_nombre:
            nombre = ciudad_nombre.strip()
            ciudad = Ciudad.objects.filter(descripcion__iexact=nombre).first()
            if ciudad:
                return ciudad
            return Ciudad.objects.filter(descripcion__icontains=nombre).first()
        return None

    @staticmethod
    def _resolver_actividad_economica(codigo: str = "") -> Optional[ActividadEconomica]:
        if not codigo:
            return None
        return ActividadEconomica.objects.filter(codigo=str(codigo).strip()).first()

    @staticmethod
    def _completar_contacto_tercero(
        tercero: Tercero, email: str = "", telefono: str = ""
    ) -> None:
        if email:
            email_limpio = email.strip()[:200]
            if (
                email_limpio
                and not TerceroEmail.objects.filter(
                    tercero=tercero, email__iexact=email_limpio
                ).exists()
            ):
                TerceroEmail.objects.create(tercero=tercero, email=email_limpio)
        if telefono:
            tel_limpio = telefono.strip()[:50]
            if (
                tel_limpio
                and not TerceroTelefono.objects.filter(
                    tercero=tercero, telefono=tel_limpio
                ).exists()
            ):
                TerceroTelefono.objects.create(tercero=tercero, telefono=tel_limpio)

    @staticmethod
    def _resolver_tipo_identificacion_tercero_xml(
        nit_normalizado: str,
        tipo_identificacion_codigo: str,
    ) -> Optional[Tuple[TipoDeIdentificacion, bool]]:
        tipo_identificacion = None
        es_persona_natural = False
        if tipo_identificacion_codigo:
            tipo_identificacion = (
                DocumentoDesdeXmlService._obtener_tipo_identificacion_por_codigo(
                    str(tipo_identificacion_codigo).strip()
                )
            )
            if tipo_identificacion:
                es_persona_natural = bool(tipo_identificacion.requiere_nombre_completo)
        if not tipo_identificacion:
            tipo_identificacion, es_persona_natural = (
                DocumentoDesdeXmlService._determinar_tipo_identificacion(
                    nit_normalizado
                )
            )
        if not tipo_identificacion:
            tipo_identificacion = (
                DocumentoDesdeXmlService._obtener_tipo_identificacion_por_codigo("31")
            )
            es_persona_natural = False
        if not tipo_identificacion:
            tipo_identificacion = (
                DocumentoDesdeXmlService._obtener_tipo_identificacion_por_codigo("13")
            )
            es_persona_natural = True
        if not tipo_identificacion:
            return None
        return tipo_identificacion, es_persona_natural

    @staticmethod
    def _actualizar_tercero_existente_desde_xml(
        tercero: Tercero,
        *,
        nombre: str,
        nombre_limpio: str,
        es_persona_natural: bool,
        dv: str,
        direccion_limpia: str,
        ciudad: Optional[Ciudad],
        actividad: Optional[ActividadEconomica],
        es_proveedor: bool,
        email: str,
        telefono: str,
    ) -> Tercero:
        update_fields: List[str] = []
        descripcion_actual = (tercero.descripcion or "").strip()
        if (
            (
                not descripcion_actual
                or descripcion_actual.upper().startswith("TERCERO ")
            )
            and nombre
            and nombre.strip()
        ):
            if es_persona_natural:
                n1, n2, a1, a2 = DocumentoDesdeXmlService._separar_nombres_apellidos(
                    nombre_limpio
                )
                tercero.nombre_1 = (n1 or "")[:30]
                tercero.nombre_2 = (n2 or "")[:30]
                tercero.apellido_1 = (a1 or "")[:30]
                tercero.apellido_2 = (a2 or "")[:30]
                update_fields.extend(
                    ["nombre_1", "nombre_2", "apellido_1", "apellido_2"]
                )
            else:
                tercero.nombre_1 = nombre_limpio[:30]
                tercero.descripcion = nombre_limpio[:200]
                update_fields.extend(["nombre_1", "descripcion"])

        if not tercero.digito_verificacion and dv:
            tercero.digito_verificacion = dv
            update_fields.append("digito_verificacion")
        if not tercero.direccion and direccion_limpia:
            tercero.direccion = direccion_limpia
            update_fields.append("direccion")
        if not tercero.ciudad_id and ciudad:
            tercero.ciudad = ciudad
            update_fields.append("ciudad")
        if not tercero.actividad_economica_id and actividad:
            tercero.actividad_economica = actividad
            update_fields.append("actividad_economica")
        if es_proveedor and not tercero.es_proveedor:
            tercero.es_proveedor = True
            update_fields.append("es_proveedor")
        if update_fields:
            tercero.save(update_fields=update_fields)
        DocumentoDesdeXmlService._completar_contacto_tercero(
            tercero, email=email, telefono=telefono
        )
        return tercero

    @staticmethod
    def _crear_tercero_nuevo_desde_xml(
        *,
        nit_normalizado: str,
        nombre_limpio: str,
        tipo_identificacion: TipoDeIdentificacion,
        es_persona_natural: bool,
        es_proveedor: bool,
        dv: str,
        direccion_limpia: str,
        ciudad: Optional[Ciudad],
        actividad: Optional[ActividadEconomica],
        email: str,
        telefono: str,
    ) -> Tercero:
        datos_tercero: Dict[str, Any] = {
            "identificacion": nit_normalizado,
            "descripcion": nombre_limpio[:200],
            "tipo_identificacion": tipo_identificacion,
            "activo": True,
            "contacto": "(CREADO DESDE XML)",
            "es_proveedor": bool(es_proveedor),
            "es_cliente": bool(es_persona_natural and not es_proveedor),
        }
        if dv:
            datos_tercero["digito_verificacion"] = dv
        if direccion_limpia:
            datos_tercero["direccion"] = direccion_limpia
        if ciudad:
            datos_tercero["ciudad"] = ciudad
        if actividad:
            datos_tercero["actividad_economica"] = actividad

        if es_persona_natural:
            n1, n2, a1, a2 = DocumentoDesdeXmlService._separar_nombres_apellidos(
                nombre_limpio
            )
            datos_tercero.update(
                {
                    "nombre_1": (n1 or "")[:30],
                    "nombre_2": (n2 or "")[:30],
                    "apellido_1": (a1 or "")[:30],
                    "apellido_2": (a2 or "")[:30],
                    "naturaleza_juridica": "N",
                }
            )
        else:
            datos_tercero.update(
                {
                    "nombre_1": nombre_limpio[:30],
                    "naturaleza_juridica": "J",
                }
            )

        logger.info(
            "Creando tercero desde XML - NIT: %s, Nombre: %s, proveedor=%s",
            nit_normalizado,
            nombre_limpio,
            es_proveedor,
        )
        tercero = Tercero.objects.create(**datos_tercero)
        DocumentoDesdeXmlService._completar_contacto_tercero(
            tercero, email=email, telefono=telefono
        )
        return tercero

    @staticmethod
    def _obtener_o_crear_tercero(
        nit: str,
        nombre: str = "",
        *,
        es_proveedor: bool = False,
        tipo_identificacion_codigo: str = "",
        digito_verificacion: str = "",
        direccion: str = "",
        ciudad_codigo: str = "",
        ciudad_nombre: str = "",
        email: str = "",
        telefono: str = "",
        actividad_economica: str = "",
    ) -> Optional[Tercero]:
        """Obtiene un tercero por NIT o lo crea con datos del XML.

        Si ya existe pero fue creado incompleto desde XML, completa campos vacíos.
        """
        if not nit:
            return None

        nit_normalizado = DocumentoDesdeXmlService._normalizar_nit(nit)
        if not nit_normalizado:
            return None

        try:
            tercero = Tercero.objects.filter(identificacion=nit_normalizado).first()
            resuelto = (
                DocumentoDesdeXmlService._resolver_tipo_identificacion_tercero_xml(
                    nit_normalizado, tipo_identificacion_codigo
                )
            )
            if resuelto is None:
                logger.error(
                    "No hay tipo de identificación disponible para crear tercero %s",
                    nit_normalizado,
                )
                return None
            tipo_identificacion, es_persona_natural = resuelto

            nombre_limpio = (nombre or "").strip().upper()
            if not nombre_limpio:
                nombre_limpio = f"Tercero {nit_normalizado}"

            ciudad = DocumentoDesdeXmlService._resolver_ciudad(
                ciudad_codigo, ciudad_nombre
            )
            actividad = DocumentoDesdeXmlService._resolver_actividad_economica(
                actividad_economica
            )
            dv = (digito_verificacion or "").strip()[:1]
            direccion_limpia = (direccion or "").strip()[:200]

            if tercero:
                return DocumentoDesdeXmlService._actualizar_tercero_existente_desde_xml(
                    tercero,
                    nombre=nombre,
                    nombre_limpio=nombre_limpio,
                    es_persona_natural=es_persona_natural,
                    dv=dv,
                    direccion_limpia=direccion_limpia,
                    ciudad=ciudad,
                    actividad=actividad,
                    es_proveedor=es_proveedor,
                    email=email,
                    telefono=telefono,
                )

            return DocumentoDesdeXmlService._crear_tercero_nuevo_desde_xml(
                nit_normalizado=nit_normalizado,
                nombre_limpio=nombre_limpio,
                tipo_identificacion=tipo_identificacion,
                es_persona_natural=es_persona_natural,
                es_proveedor=es_proveedor,
                dv=dv,
                direccion_limpia=direccion_limpia,
                ciudad=ciudad,
                actividad=actividad,
                email=email,
                telefono=telefono,
            )

        except Exception as e:
            logger.error(
                "Error al obtener/crear tercero NIT %s: %s",
                nit_normalizado,
                str(e),
                exc_info=True,
            )
            return None

    @staticmethod
    def _es_documento_compra(tipo_documento: TipoDocumento) -> bool:
        return (
            tipo_documento.clase_documento in TipoDocumentoConstants.get_clases_compra()
        )

    @staticmethod
    def _prefijo_erp_validado_parametro(
        prefijo: str, prefijos_bodega: List[str]
    ) -> str:
        prefijo_limpo = str(prefijo).strip()
        if prefijos_bodega and prefijo_limpo not in prefijos_bodega:
            prefijos_validos = ", ".join(prefijos_bodega)
            raise DocumentoDesdeXmlError(
                mensaje=(
                    f"El prefijo '{prefijo_limpo}' no está asociado a ninguna "
                    "bodega activa."
                ),
                solucion=f"Prefijos válidos: {prefijos_validos}.",
            )
        return prefijo_limpo

    @staticmethod
    def _prefijo_erp_desde_bodega_id(bodega_id: int) -> str:
        bodega = Bodega.objects.filter(id=int(bodega_id), activo=True).first()
        if not bodega:
            raise DocumentoDesdeXmlError(
                mensaje="La bodega indicada no existe o está inactiva.",
                solucion="Seleccione una bodega activa.",
            )
        if not (bodega.prefijo or "").strip():
            raise DocumentoDesdeXmlError(
                mensaje="La bodega no tiene prefijo configurado.",
                solucion="Configure el prefijo en la bodega.",
            )
        return bodega.prefijo.strip()

    @staticmethod
    def _prefijo_erp_por_defecto_compra(
        tipo_documento: TipoDocumento, prefijos_bodega: List[str]
    ) -> str:
        consec = (
            TipoDocumentoConsecutivo.objects.filter(
                tipo_documento=tipo_documento,
                bodega__activo=True,
            )
            .select_related("bodega")
            .order_by("id")
            .first()
        )
        if consec and (consec.bodega.prefijo or "").strip():
            return consec.bodega.prefijo.strip()
        if prefijos_bodega:
            return prefijos_bodega[0]
        raise DocumentoDesdeXmlError(
            mensaje="No hay prefijos de bodega activos para numerar el documento.",
            solucion=(
                "Configure el prefijo en una bodega activa o envíe el campo "
                "'prefijo' / 'bodega_id' en la petición."
            ),
        )

    @staticmethod
    def _resolver_prefijo_erp(
        tipo_documento: TipoDocumento,
        prefijo: Optional[str] = None,
        bodega_id: Optional[int] = None,
    ) -> str:
        """
        Prefijo interno del ERP (bodega/consecutivo), no el del XML del proveedor.
        """
        prefijos_bodega = obtener_prefijos_bodega()
        if prefijo and str(prefijo).strip():
            return DocumentoDesdeXmlService._prefijo_erp_validado_parametro(
                str(prefijo), prefijos_bodega
            )
        if bodega_id:
            return DocumentoDesdeXmlService._prefijo_erp_desde_bodega_id(bodega_id)
        return DocumentoDesdeXmlService._prefijo_erp_por_defecto_compra(
            tipo_documento, prefijos_bodega
        )

    @staticmethod
    def _parsear_fecha_factura_xml(fecha_str: str):
        fecha_raw = (fecha_str or "1999-01-01")[:10]
        try:
            return datetime.strptime(fecha_raw, "%Y-%m-%d").date()
        except ValueError:
            try:
                return datetime.strptime(fecha_raw, "%Y/%m/%d").date()
            except ValueError as exc:
                raise DocumentoDesdeXmlError(
                    mensaje=f"Fecha de factura inválida: {fecha_raw}",
                    solucion="El formato debe ser YYYY-MM-DD o YYYY/MM/DD.",
                ) from exc

    @staticmethod
    def _buscar_compra_existente_por_cufe_o_externo(
        tipo_documento: TipoDocumento,
        tercero: Tercero,
        cufe: Optional[str],
        documento_externo: str,
    ) -> Tuple[Optional[Documento], Optional[str]]:
        if cufe:
            ya_cufe = (
                DocumentoElectronico.objects.filter(cufe=cufe)
                .select_related("documento")
                .first()
            )
            if ya_cufe and ya_cufe.documento_id:
                return ya_cufe.documento, "cufe"

        doc_externo_existente = (
            Documento.objects.filter(
                tipo_de_documento=tipo_documento,
                tercero=tercero,
                documento_externo=documento_externo,
                anulado=False,
            )
            .order_by("id")
            .first()
        )
        if doc_externo_existente:
            return doc_externo_existente, "documento_externo"
        return None, None

    @staticmethod
    def _forma_pago_default_importacion_xml() -> Optional[FormaDePago]:
        return (
            FormaDePago.objects.filter(
                metodo_pago_dian=ValoresMetodoDePagoDian.CREDITO
            ).first()
            or FormaDePago.objects.first()
        )

    @staticmethod
    def _construir_payload_cabecera_compra_xml(
        *,
        tipo_documento: TipoDocumento,
        tercero: Tercero,
        prefijo_erp: str,
        fecha,
        documento_externo: str,
        forma_de_pago: Optional[FormaDePago],
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "tipo_de_documento": tipo_documento.id,
            "prefijo": prefijo_erp,
            "fecha": fecha.isoformat(),
            "tercero": tercero.id,
            "documento_externo": documento_externo,
        }
        if forma_de_pago:
            payload["forma_de_pago"] = forma_de_pago.id
        return payload

    @staticmethod
    def _nit_emisor_cabecera_o_error(cabecera: Dict[str, Any]) -> str:
        nit = str(cabecera.get("nit", "")).strip()
        if not nit:
            raise DocumentoDesdeXmlError(
                mensaje="No se pudo extraer el NIT del emisor del XML.",
                solucion="Verifique que el archivo XML tenga estructura UBL válida.",
            )
        return nit

    @staticmethod
    def _mapeos_activos_por_codigo_proveedor(
        tercero_id: Optional[int],
    ) -> Dict[str, ProductoTerceroMapeo]:
        mapeos_por_codigo: Dict[str, ProductoTerceroMapeo] = {}
        if not tercero_id:
            return mapeos_por_codigo
        qs = ProductoTerceroMapeo.objects.filter(
            tercero_id=tercero_id,
            activo=True,
        ).select_related("producto")
        for mapeo in qs:
            mapeos_por_codigo[mapeo.codigo_producto_proveedor] = mapeo
        return mapeos_por_codigo

    @staticmethod
    def _obtener_tipo_documento_compra_o_error(
        tipo_documento_id: int,
    ) -> TipoDocumento:
        try:
            tipo_documento = TipoDocumento.objects.get(id=tipo_documento_id)
        except TipoDocumento.DoesNotExist:
            raise DocumentoDesdeXmlError(
                mensaje=f"Tipo de documento con ID {tipo_documento_id} no existe.",
                solucion="Seleccione un tipo de documento válido.",
            )
        if not DocumentoDesdeXmlService._es_documento_compra(tipo_documento):
            raise DocumentoDesdeXmlError(
                mensaje="confirmar-xml-compra solo aplica a documentos de compra.",
                solucion="Seleccione un tipo factura de compra.",
            )
        return tipo_documento

    @staticmethod
    def _validar_documento_para_importar_items_xml(documento: Documento) -> None:
        if documento.anulado:
            raise DocumentoDesdeXmlError(
                mensaje="No se pueden importar ítems a un documento anulado.",
                solucion="Seleccione un documento activo.",
            )
        if not documento.en_estado_edicion():
            raise DocumentoDesdeXmlError(
                mensaje="El documento no está en edición.",
                solucion="Abra el documento en edición para importar ítems.",
            )
        if not DocumentoDesdeXmlService._es_documento_compra(
            documento.tipo_de_documento
        ):
            raise DocumentoDesdeXmlError(
                mensaje="Solo se pueden importar ítems XML a documentos de compra.",
                solucion="Use una factura de compra.",
            )

    @staticmethod
    def _validar_tercero_xml_coincide_factura(
        documento: Documento, tercero: Tercero
    ) -> None:
        if documento.tercero_id and documento.tercero_id != tercero.id:
            raise DocumentoDesdeXmlError(
                mensaje=(
                    "El proveedor del XML no coincide con el tercero de la factura."
                ),
                solucion=(
                    "Importe solo XML del mismo proveedor de la factura de compra."
                ),
            )

    @staticmethod
    def _validar_cufe_no_en_otro_documento(
        cufe: Optional[str], documento_id: int
    ) -> None:
        if not cufe:
            return
        ya_cufe = (
            DocumentoElectronico.objects.filter(cufe=cufe)
            .exclude(documento_id=documento_id)
            .select_related("documento")
            .first()
        )
        if ya_cufe and ya_cufe.documento_id:
            raise DocumentoDesdeXmlError(
                mensaje=(
                    "El CUFE del XML ya está asociado a otro documento "
                    f"(id={ya_cufe.documento_id})."
                ),
                solucion="Verifique que el XML corresponda a esta factura.",
            )

    @staticmethod
    def _construir_respuesta_preview_xml_compra(
        *,
        cabecera: Dict[str, Any],
        cufe: Optional[str],
        cufe_ya_existe: bool,
        documento_existente_id: Optional[int],
        tercero: Tercero,
        nombre_tercero: str,
        tercero_creado: bool,
        items: list,
        resumen: Dict[str, int],
        nit: str,
    ) -> Dict[str, Any]:
        return {
            "message": "XML de compra procesado (preview)",
            "cabecera": {
                "nit_emisor": nit,
                "nit_adquiriente": cabecera.get("nit_adquiriente", ""),
                "numero_factura": cabecera.get("numero_factura", ""),
                "fecha_factura": cabecera.get("fecha_factura", ""),
                "cufe": cufe,
                "nombre_tercero": nombre_tercero,
            },
            "nit_adquiriente_ok": True,
            "cufe_ya_existe": cufe_ya_existe,
            "documento_existente_id": documento_existente_id,
            "tercero": {
                "id": tercero.id,
                "identificacion": tercero.identificacion,
                "descripcion": getattr(tercero, "descripcion", None)
                or getattr(tercero, "nombre_completo", None)
                or nombre_tercero,
                "creado": tercero_creado,
            },
            "items": items,
            "resumen": resumen,
            "aviso_impuestos": (
                "Los impuestos de cada ítem se calculan según el producto ERP, "
                "no según el XML del proveedor."
            ),
        }

    @staticmethod
    def _crear_cabecera_compra_desde_xml(
        user: "AbstractUser",
        xml_str: str,
        cabecera: Dict[str, Any],
        tipo_documento: TipoDocumento,
        tercero: Tercero,
        prefijo: Optional[str] = None,
        bodega_id: Optional[int] = None,
    ) -> _CabeceraCompraXml:
        """Alta de cabecera de compra desde XML ya parseado.

        Si ya existe por CUFE o documento_externo, no crea otro documento.
        """
        numero_factura = (cabecera.get("numero_factura") or "").strip()
        if not numero_factura:
            raise DocumentoDesdeXmlError(
                mensaje="No se pudo extraer el número de factura del XML.",
                solucion="Verifique que el archivo XML tenga estructura UBL válida.",
            )

        fecha = DocumentoDesdeXmlService._parsear_fecha_factura_xml(
            cabecera.get("fecha_factura", "1999-01-01")
        )
        cufe = (cabecera.get("cufe") or "").strip() or None
        prefijo_erp = DocumentoDesdeXmlService._resolver_prefijo_erp(
            tipo_documento, prefijo=prefijo, bodega_id=bodega_id
        )
        documento_externo = numero_factura

        existente, motivo = (
            DocumentoDesdeXmlService._buscar_compra_existente_por_cufe_o_externo(
                tipo_documento, tercero, cufe, documento_externo
            )
        )
        if existente:
            return _CabeceraCompraXml(
                documento=existente, ya_existia=True, motivo=motivo
            )

        forma_de_pago = DocumentoDesdeXmlService._forma_pago_default_importacion_xml()
        payload = DocumentoDesdeXmlService._construir_payload_cabecera_compra_xml(
            tipo_documento=tipo_documento,
            tercero=tercero,
            prefijo_erp=prefijo_erp,
            fecha=fecha,
            documento_externo=documento_externo,
            forma_de_pago=forma_de_pago,
        )

        result = DocumentoService.crear_documento(user, _PayloadSerializer(payload))
        documento = Documento.objects.get(pk=result["data"]["id"])
        DocumentoDesdeXmlService._asegurar_documento_electronico_enviado(
            documento=documento,
            xml_str=xml_str,
            cufe=cufe,
        )
        return _CabeceraCompraXml(
            documento=documento,
            ya_existia=False,
            motivo=None,
            data=result["data"],
        )

    @staticmethod
    def _extraer_xml_y_cabecera_desde_archivo(
        archivo: UploadedFile,
    ) -> Tuple[str, Dict[str, Any]]:
        try:
            xml_str, _ = extraer_xml_desde_archivo(archivo)
            data_dict = parsear_xml_a_dict(xml_str)
        except ValueError as e:
            raise DocumentoDesdeXmlError(
                mensaje=str(e),
                solucion=(
                    "Suba un XML UBL DIAN válido (.xml) o un ZIP que contenga el XML. "
                    "Evite PDF, HTML o archivos corruptos."
                ),
            ) from e
        cabecera = obtener_datos_cabecera_xml(data_dict)
        nit = str(cabecera.get("nit", "")).strip()
        if not nit:
            raise DocumentoDesdeXmlError(
                mensaje="No se pudo extraer el NIT del XML.",
                solucion="Verifique que el archivo XML tenga estructura UBL válida.",
            )
        return xml_str, cabecera

    @staticmethod
    def _crear_documento_venta_desde_xml(
        user: "AbstractUser",
        xml_str: str,
        cabecera: Dict[str, Any],
        tipo_documento: TipoDocumento,
        tercero: Tercero,
    ) -> Dict[str, Any]:
        numero_factura = cabecera.get("numero_factura", "").strip()
        if not numero_factura:
            raise DocumentoDesdeXmlError(
                mensaje="No se pudo extraer el número de factura del XML.",
                solucion="Verifique que el archivo XML tenga estructura UBL válida.",
            )

        fecha = DocumentoDesdeXmlService._parsear_fecha_factura_xml(
            cabecera.get("fecha_factura", "1999-01-01")
        )
        cufe = cabecera.get("cufe", "").strip() or None

        try:
            prefijo, numero_documento = parsear_numero_factura(numero_factura)
        except ValueError as e:
            raise DocumentoDesdeXmlError(
                mensaje=str(e),
                solucion="El número de factura debe tener formato como FE-123 o FE123.",
            )

        prefijos_bodega = obtener_prefijos_bodega()
        if prefijo not in prefijos_bodega:
            prefijos_validos = (
                ", ".join(prefijos_bodega) if prefijos_bodega else "Ninguno"
            )
            raise DocumentoDesdeXmlError(
                mensaje=(
                    f"El prefijo '{prefijo}' no está asociado a ninguna "
                    "bodega activa."
                ),
                solucion=(
                    f"Prefijos válidos: {prefijos_validos}. Configure el "
                    "prefijo en una bodega activa antes de crear el documento."
                ),
            )
        documento_externo = numero_factura

        documento_existente = Documento.objects.filter(
            tipo_de_documento=tipo_documento,
            prefijo=prefijo,
            numero_documento=numero_documento,
        ).first()

        if documento_existente:
            if (
                cufe
                and documento_existente.documentos_electronicos.filter(
                    cufe=cufe
                ).exists()
            ):
                return DocumentoDesdeXmlService._respuesta_ya_existia(
                    documento_existente,
                    "El documento ya existe en el sistema con este CUFE",
                )

            raise DocumentoAlreadyExistsError(
                tipo_documento=tipo_documento.descripcion,
                prefijo=prefijo,
                numero_documento=numero_documento,
            )

        forma_de_pago = DocumentoDesdeXmlService._forma_pago_default_importacion_xml()
        payload: Dict[str, Any] = {
            "tipo_de_documento": tipo_documento.id,
            "prefijo": prefijo,
            "fecha": fecha.isoformat(),
            "tercero": tercero.id,
            "documento_externo": documento_externo,
            "numero_documento": numero_documento,
            "info_electronica": {
                "cufe": cufe,
                "documento_xml": xml_str,
                "estado_envio": EstadoEnvioChoices.ENVIADO,
            },
        }
        if forma_de_pago:
            payload["forma_de_pago"] = forma_de_pago.id

        result = DocumentoService.crear_documento(user, _PayloadSerializer(payload))
        documento = Documento.objects.get(pk=result["data"]["id"])

        DocumentoDesdeXmlService._asegurar_documento_electronico_enviado(
            documento=documento,
            xml_str=xml_str,
            cufe=cufe,
        )

        return {
            "message": "Documento creado exitosamente desde XML",
            "data": result["data"],
            "documento_id": documento.id,
            "numero_documento": f"{documento.prefijo}-{documento.numero_documento}",
            "documento_externo": documento.documento_externo,
        }

    @staticmethod
    def _respuesta_ya_existia(documento: Documento, mensaje: str) -> Dict[str, Any]:
        from ewoa.inventory.serializers.documentos import DocumentoSerializer

        return {
            "message": mensaje,
            "data": DocumentoSerializer(documento).data,
            "documento_id": documento.id,
            "numero_documento": f"{documento.prefijo}-{documento.numero_documento}",
            "ya_existia": True,
        }

    @staticmethod
    def _obtener_tipo_documento_desde_xml_o_error(
        tipo_documento_id: int,
    ) -> TipoDocumento:
        try:
            return TipoDocumento.objects.get(id=tipo_documento_id)
        except TipoDocumento.DoesNotExist:
            raise DocumentoDesdeXmlError(
                mensaje=f"Tipo de documento con ID {tipo_documento_id} no existe.",
                solucion="Seleccione un tipo de documento válido.",
            )

    @staticmethod
    def _respuesta_compra_si_ya_existia_al_crear(
        cabecera_compra: Any,
    ) -> Optional[Dict[str, Any]]:
        if not cabecera_compra.ya_existia:
            return None
        if cabecera_compra.motivo == "cufe":
            return DocumentoDesdeXmlService._respuesta_ya_existia(
                cabecera_compra.documento,
                "El documento ya existe en el sistema con este CUFE",
            )
        return DocumentoDesdeXmlService._respuesta_ya_existia(
            cabecera_compra.documento,
            (
                "Ya existe un documento de compra con este número de "
                "factura del proveedor (documento externo)."
            ),
        )

    @staticmethod
    def _respuesta_creacion_compra_exitosa_desde_xml(
        cabecera_compra: Any,
    ) -> Dict[str, Any]:
        documento = cabecera_compra.documento
        return {
            "message": "Documento creado exitosamente desde XML",
            "data": cabecera_compra.data,
            "documento_id": documento.id,
            "numero_documento": f"{documento.prefijo}-{documento.numero_documento}",
            "documento_externo": documento.documento_externo,
        }

    @staticmethod
    def _observaciones_marcador_linea_xml_item(item: Dict[str, Any]) -> str:
        return (
            f"XML_LIN:{item.get('linea') or 0}|COD:"
            f"{(item.get('codigo_producto_proveedor') or '').strip()}"
        )

    @staticmethod
    def _respuesta_confirmar_xml_compra_exitosa(
        documento: Documento,
        items_creados: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        from ewoa.inventory.serializers.documentos import DocumentoSerializer

        documento.refresh_from_db()
        return {
            "message": "Factura de compra creada desde XML con ítems",
            "data": DocumentoSerializer(documento).data,
            "documento_id": documento.id,
            "numero_documento": f"{documento.prefijo}-{documento.numero_documento}",
            "documento_externo": documento.documento_externo,
            "items_creados": items_creados,
            "items_count": len(items_creados),
        }

    @staticmethod
    def _respuesta_importar_items_desde_xml(
        documento: Documento,
        items_creados: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        from ewoa.inventory.serializers.documentos import DocumentoSerializer

        documento.refresh_from_db()
        return {
            "message": "Ítems importados desde XML",
            "data": DocumentoSerializer(documento).data,
            "documento_id": documento.id,
            "numero_documento": f"{documento.prefijo}-{documento.numero_documento}",
            "items_creados": items_creados,
            "items_count": len(items_creados),
            "items_totales_documento": DocumentoItem.objects.filter(
                documento=documento
            ).count(),
        }

    @staticmethod
    @atomic_tenant
    def crear_documento_desde_xml(
        user: "AbstractUser",
        archivo: UploadedFile,
        tipo_documento_id: int,
        prefijo: Optional[str] = None,
        bodega_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Crea un documento (solo cabecera) desde un archivo XML o ZIP.

        Delega el alta a ``DocumentoService.crear_documento`` con el payload
        armado desde el XML (tercero, fecha, externo).

        En **factura de compra** (y demás clases compra):
        - El número del XML del proveedor (ej. FEL22775) va a ``documento_externo``.
        - ``prefijo`` sale de bodega; el número lo asigna el servicio (consecutivo).
        - No se envía ``info_electronica`` al alta (no es emisión DIAN); CUFE/XML
          del proveedor se guardan después en ``DocumentoElectronico``.

        En clases venta se mantiene el uso del número del XML como
        prefijo+número interno e ``info_electronica`` en el alta.
        """
        xml_str, cabecera = (
            DocumentoDesdeXmlService._extraer_xml_y_cabecera_desde_archivo(archivo)
        )
        nit = str(cabecera.get("nit", "")).strip()
        nombre_tercero = cabecera.get("nombre_tercero", "").strip()

        logger.info(
            "Procesando documento desde XML - NIT: %s, Nombre tercero del XML: '%s'",
            nit,
            nombre_tercero if nombre_tercero else "No disponible",
        )

        tipo_documento = (
            DocumentoDesdeXmlService._obtener_tipo_documento_desde_xml_o_error(
                tipo_documento_id
            )
        )

        DocumentoService.asegurar_tipo_contabilidad_para_tipo_documento(
            user, tipo_documento
        )

        es_compra = DocumentoDesdeXmlService._es_documento_compra(tipo_documento)

        DocumentoDesdeXmlService._validar_nit_adquiriente_compra(
            user,
            cabecera.get("nit_adquiriente", ""),
            es_compra=es_compra,
        )

        try:
            tercero = DocumentoDesdeXmlService._obtener_tercero_cabecera_xml_o_error(
                nit,
                nombre_tercero,
                cabecera,
                es_proveedor=es_compra,
                mensaje_sin_tercero=f"No se pudo crear el tercero con NIT {nit}.",
                solucion_sin_tercero=(
                    "Verifique que el tipo de identificación esté configurado "
                    "correctamente en el sistema o registre el tercero manualmente."
                ),
            )
        except DocumentoDesdeXmlError:
            logger.error(
                "No se pudo obtener o crear tercero con NIT %s. Nombre: '%s'",
                nit,
                nombre_tercero if nombre_tercero else "No disponible",
            )
            raise

        logger.info(
            "Tercero obtenido/creado exitosamente - ID: %s, NIT: %s",
            tercero.id,
            tercero.identificacion,
        )

        if es_compra:
            cabecera_compra = DocumentoDesdeXmlService._crear_cabecera_compra_desde_xml(
                user=user,
                xml_str=xml_str,
                cabecera=cabecera,
                tipo_documento=tipo_documento,
                tercero=tercero,
                prefijo=prefijo,
                bodega_id=bodega_id,
            )
            respuesta_existente = (
                DocumentoDesdeXmlService._respuesta_compra_si_ya_existia_al_crear(
                    cabecera_compra
                )
            )
            if respuesta_existente is not None:
                return respuesta_existente
            return (
                DocumentoDesdeXmlService._respuesta_creacion_compra_exitosa_desde_xml(
                    cabecera_compra
                )
            )

        return DocumentoDesdeXmlService._crear_documento_venta_desde_xml(
            user, xml_str, cabecera, tipo_documento, tercero
        )

    @staticmethod
    def _validar_nit_adquiriente_compra(
        user: "AbstractUser",
        nit_adquiriente: str,
        *,
        es_compra: bool,
    ) -> None:
        """
        D8: en documentos de compra, el NIT adquiriente del XML debe coincidir con el
        NIT de la empresa del tenant.
        """
        if not es_compra:
            return

        if not VALIDAR_NIT_ADQUIRIENTE_COMPRA_D8:
            logger.warning(
                "D8 desactivado: no se valida NIT adquiriente vs empresa (pruebas XML)."
            )
            return

        nit_empresa = obtener_nit_empresa(user)
        if not nit_empresa:
            raise DocumentoDesdeXmlError(
                mensaje="No se pudo obtener el NIT de la empresa del usuario.",
                solucion=(
                    "Verifique que el usuario tenga empresa asignada con NIT "
                    "configurado."
                ),
            )

        nit_empresa_n = DocumentoDesdeXmlService._normalizar_nit(nit_empresa)
        nit_adq_n = DocumentoDesdeXmlService._normalizar_nit(nit_adquiriente or "")
        if not nit_adq_n:
            raise DocumentoDesdeXmlError(
                mensaje=(
                    "No se pudo extraer el NIT del adquiriente del XML. "
                    "La factura debe estar dirigida a la empresa."
                ),
                solucion=(
                    "Verifique que el XML tenga AccountingCustomerParty con "
                    "CompanyID (NIT del receptor)."
                ),
            )
        if nit_adq_n != nit_empresa_n:
            raise DocumentoDesdeXmlError(
                mensaje=(
                    f"El NIT del adquiriente '{nit_adquiriente}' no coincide "
                    f"con el NIT de la empresa '{nit_empresa}'."
                ),
                solucion=(
                    "Solo puede registrar facturas electrónicas dirigidas a "
                    "esta empresa."
                ),
            )

    @staticmethod
    def _kwargs_tercero_desde_cabecera_xml(
        cabecera: Dict[str, Any], *, es_proveedor: bool
    ) -> Dict[str, Any]:
        return {
            "es_proveedor": es_proveedor,
            "tipo_identificacion_codigo": cabecera.get(
                "tipo_identificacion_codigo", ""
            ),
            "digito_verificacion": cabecera.get("digito_verificacion", ""),
            "direccion": cabecera.get("direccion", ""),
            "ciudad_codigo": cabecera.get("ciudad_codigo", ""),
            "ciudad_nombre": cabecera.get("ciudad_nombre", ""),
            "email": cabecera.get("email", ""),
            "telefono": cabecera.get("telefono", ""),
            "actividad_economica": cabecera.get("actividad_economica", ""),
        }

    @staticmethod
    def _obtener_tercero_cabecera_xml_o_error(
        nit: str,
        nombre_tercero: str,
        cabecera: Dict[str, Any],
        *,
        es_proveedor: bool,
        mensaje_sin_tercero: str,
        solucion_sin_tercero: str,
    ) -> Tercero:
        tercero = DocumentoDesdeXmlService._obtener_o_crear_tercero(
            nit,
            nombre_tercero,
            **DocumentoDesdeXmlService._kwargs_tercero_desde_cabecera_xml(
                cabecera, es_proveedor=es_proveedor
            ),
        )
        if not tercero:
            raise DocumentoDesdeXmlError(
                mensaje=mensaje_sin_tercero,
                solucion=solucion_sin_tercero,
            )
        return tercero

    @staticmethod
    def _validar_tipo_documento_es_compra(
        tipo_documento_id: Optional[int],
        *,
        mensaje_no_compra: str,
        solucion_no_compra: str,
    ) -> None:
        if not tipo_documento_id:
            return
        try:
            tipo_documento = TipoDocumento.objects.get(id=tipo_documento_id)
        except TipoDocumento.DoesNotExist:
            raise DocumentoDesdeXmlError(
                mensaje=f"Tipo de documento con ID {tipo_documento_id} no existe.",
                solucion="Seleccione un tipo de documento válido.",
            )
        if not DocumentoDesdeXmlService._es_documento_compra(tipo_documento):
            raise DocumentoDesdeXmlError(
                mensaje=mensaje_no_compra,
                solucion=solucion_no_compra,
            )

    @staticmethod
    def _estado_cufe_documento_existente(
        cufe: Optional[str],
    ) -> Tuple[bool, Optional[int]]:
        if not cufe:
            return False, None
        ya_cufe = (
            DocumentoElectronico.objects.filter(cufe=cufe)
            .select_related("documento")
            .first()
        )
        if ya_cufe and ya_cufe.documento_id:
            return True, ya_cufe.documento_id
        return False, None

    @staticmethod
    def _mensaje_detalle_excepcion_item_xml(exc: Exception) -> str:
        detalle = getattr(exc, "detail", None)
        if isinstance(detalle, dict):
            return detalle.get("mensaje") or detalle.get("message") or str(exc)
        return str(exc)

    @staticmethod
    def _raise_si_cabecera_compra_duplicada(
        cabecera_compra: _CabeceraCompraXml,
    ) -> None:
        if not cabecera_compra.ya_existia:
            return
        documento_existente = cabecera_compra.documento
        if cabecera_compra.motivo == "cufe":
            raise DocumentoDesdeXmlError(
                mensaje=(
                    "Ya existe un documento con este CUFE "
                    f"(id={documento_existente.id})."
                ),
                solucion=(
                    "Use importar-items-xml sobre ese documento si corresponde, "
                    "o verifique el XML."
                ),
            )
        raise DocumentoDesdeXmlError(
            mensaje=(
                "Ya existe un documento de compra con este número de factura "
                f"del proveedor (id={documento_existente.id})."
            ),
            solucion=(
                "Abra ese documento e importe ítems con importar-items-xml, "
                "o anule el duplicado."
            ),
        )

    @staticmethod
    def _item_xml_enriquecido_con_mapeo(
        raw: Dict[str, Any],
        mapeos_por_codigo: Dict[str, ProductoTerceroMapeo],
        resumen: Dict[str, int],
    ) -> Dict[str, Any]:
        resumen["total_items"] += 1
        item = dict(raw)
        item["impuesto_origen"] = "producto_erp"
        codigo = (item.get("codigo_producto_proveedor") or "").strip()
        mapeo = mapeos_por_codigo.get(codigo) if codigo else None

        if mapeo and mapeo.producto_id:
            producto = mapeo.producto
            if producto and not producto.activo:
                item["estado"] = "error"
                item["mensaje_error"] = (
                    f"El producto ERP '{producto.codigo}' está inactivo."
                )
                item["producto"] = None
                item["mapeo_id"] = mapeo.id
                resumen["errores"] += 1
            else:
                item["estado"] = "identificado"
                item["mensaje_error"] = None
                item["mapeo_id"] = mapeo.id
                item["producto"] = {
                    "id": producto.id,
                    "codigo": producto.codigo,
                    "descripcion": producto.descripcion,
                }
                resumen["identificados"] += 1
        else:
            item["estado"] = "pendiente"
            item["mensaje_error"] = None
            item["producto"] = None
            item["mapeo_id"] = None
            if not codigo:
                item["mensaje_error"] = (
                    "La línea no trae código de producto del proveedor; "
                    "debe identificarlo manualmente (no se guardará mapeo "
                    "solo por descripción)."
                )
            resumen["pendientes"] += 1
        return item

    @staticmethod
    def _indices_overrides_mapeo_compra(
        overrides: List[Dict[str, Any]],
    ) -> Tuple[Dict[int, int], Dict[str, int], set[int]]:
        por_linea: Dict[int, int] = {}
        por_codigo: Dict[str, int] = {}
        producto_ids: set[int] = set()
        for ov in overrides:
            if not isinstance(ov, dict):
                continue
            producto_id = ov.get("producto_id")
            if producto_id in (None, ""):
                continue
            try:
                producto_id = int(producto_id)
            except (TypeError, ValueError):
                continue
            producto_ids.add(producto_id)
            if ov.get("linea") not in (None, ""):
                try:
                    por_linea[int(ov["linea"])] = producto_id
                except (TypeError, ValueError):
                    pass
            codigo = (ov.get("codigo_producto_proveedor") or "").strip()
            if codigo:
                por_codigo[codigo] = producto_id
        return por_linea, por_codigo, producto_ids

    @staticmethod
    def _aplicar_override_producto_a_item_xml(
        user: "AbstractUser",
        item: Dict[str, Any],
        *,
        por_linea: Dict[int, int],
        por_codigo: Dict[str, int],
        productos_por_id: Dict[int, Producto],
        tercero_id: int,
    ) -> Dict[str, Any]:
        item = dict(item)
        codigo = (item.get("codigo_producto_proveedor") or "").strip()
        producto_id = None
        if item.get("linea") in por_linea:
            producto_id = por_linea[int(item["linea"])]
        elif codigo and codigo in por_codigo:
            producto_id = por_codigo[codigo]

        if not producto_id:
            return item

        producto = productos_por_id.get(producto_id)
        if not producto:
            raise DocumentoDesdeXmlError(
                mensaje=f"No existe el producto id {producto_id}.",
                solucion="Seleccione un producto válido del ERP.",
            )
        if not producto.activo:
            raise DocumentoDesdeXmlError(
                mensaje=(
                    f"El producto '{producto.codigo}' está inactivo "
                    f"(línea {item.get('linea')})."
                ),
                solucion="Active el producto o elija otro.",
            )
        if codigo:
            ProductoTerceroMapeoService.guardar_mapeo(
                user,
                tercero_id=tercero_id,
                codigo_producto_proveedor=codigo,
                producto_id=producto.id,
            )
        item["estado"] = "identificado"
        item["mensaje_error"] = None
        item["producto"] = {
            "id": producto.id,
            "codigo": producto.codigo,
            "descripcion": producto.descripcion,
        }
        return item

    @staticmethod
    def _enriquecer_items_con_mapeo(
        items_xml: list,
        tercero_id: Optional[int],
    ) -> Tuple[list, Dict[str, int]]:
        """
        Añade estado de mapeo ERP a cada ítem del XML.
        """
        mapeos_por_codigo = (
            DocumentoDesdeXmlService._mapeos_activos_por_codigo_proveedor(tercero_id)
        )

        items_out = []
        resumen = {
            "total_items": 0,
            "identificados": 0,
            "pendientes": 0,
            "errores": 0,
        }
        for raw in items_xml:
            items_out.append(
                DocumentoDesdeXmlService._item_xml_enriquecido_con_mapeo(
                    raw, mapeos_por_codigo, resumen
                )
            )
        return items_out, resumen

    @staticmethod
    @atomic_tenant
    def procesar_xml_compra(
        user: "AbstractUser",
        archivo: UploadedFile,
        tipo_documento_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Preview de factura de compra desde XML: cabecera + ítems + estado de mapeo.

        No crea la factura. Sí puede crear/completar el proveedor (D1). Valida NIT
        adquiriente vs empresa (D8).
        """
        _xml_str, data_dict, cabecera = DocumentoDesdeXmlService._parsear_archivo_xml(
            archivo
        )
        nit = DocumentoDesdeXmlService._nit_emisor_cabecera_o_error(cabecera)

        DocumentoDesdeXmlService._validar_tipo_documento_es_compra(
            tipo_documento_id,
            mensaje_no_compra="El preview de ítems solo aplica a documentos de compra.",
            solucion_no_compra="Seleccione un tipo factura de compra / clase compra.",
        )

        DocumentoDesdeXmlService._validar_nit_adquiriente_compra(
            user,
            cabecera.get("nit_adquiriente", ""),
            es_compra=True,
        )

        nombre_tercero = cabecera.get("nombre_tercero", "").strip()
        nit_norm = DocumentoDesdeXmlService._normalizar_nit(nit)
        tercero_antes = Tercero.objects.filter(identificacion=nit_norm).first()

        tercero = DocumentoDesdeXmlService._obtener_tercero_cabecera_xml_o_error(
            nit,
            nombre_tercero,
            cabecera,
            es_proveedor=True,
            mensaje_sin_tercero=f"No se pudo obtener o crear el proveedor con NIT {nit}.",
            solucion_sin_tercero="Registre el tercero manualmente e intente de nuevo.",
        )

        cufe = cabecera.get("cufe", "").strip() or None
        cufe_ya_existe, documento_existente_id = (
            DocumentoDesdeXmlService._estado_cufe_documento_existente(cufe)
        )

        items_xml = obtener_items_factura_xml(data_dict)
        items, resumen = DocumentoDesdeXmlService._enriquecer_items_con_mapeo(
            items_xml, tercero.id
        )

        return DocumentoDesdeXmlService._construir_respuesta_preview_xml_compra(
            cabecera=cabecera,
            cufe=cufe,
            cufe_ya_existe=cufe_ya_existe,
            documento_existente_id=documento_existente_id,
            tercero=tercero,
            nombre_tercero=nombre_tercero,
            tercero_creado=tercero_antes is None,
            items=items,
            resumen=resumen,
            nit=nit,
        )

    @staticmethod
    def _parsear_archivo_xml(
        archivo: UploadedFile,
    ) -> Tuple[str, dict, Dict[str, str]]:
        try:
            xml_str, _ = extraer_xml_desde_archivo(archivo)
            data_dict = parsear_xml_a_dict(xml_str)
        except ValueError as e:
            raise DocumentoDesdeXmlError(
                mensaje=str(e),
                solucion=(
                    "Suba un XML UBL DIAN válido (.xml) o un ZIP que contenga el XML."
                ),
            ) from e
        cabecera = obtener_datos_cabecera_xml(data_dict)
        return xml_str, data_dict, cabecera

    @staticmethod
    def _decimal_desde_xml(
        valor: Any,
        *,
        linea: Any,
        campo: str,
        permitir_cero: bool = True,
    ) -> Decimal:
        try:
            if valor is None or valor == "":
                if permitir_cero:
                    return Decimal("0")
                raise DocumentoDesdeXmlError(
                    mensaje=f"La línea {linea} no tiene {campo} válido.",
                    solucion="Revise el XML del proveedor.",
                )
            d = Decimal(str(valor))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise DocumentoDesdeXmlError(
                mensaje=f"La línea {linea} tiene {campo} inválido: {valor!r}.",
                solucion="Revise cantidades, precios y descuentos del XML.",
            ) from exc
        if d < 0:
            raise DocumentoDesdeXmlError(
                mensaje=f"La línea {linea} tiene {campo} negativo ({d}).",
                solucion="El XML no puede importarse con valores negativos.",
            )
        if not permitir_cero and d == 0:
            raise DocumentoDesdeXmlError(
                mensaje=f"La línea {linea} requiere {campo} mayor a cero.",
                solucion="Revise el XML del proveedor.",
            )
        return d

    @staticmethod
    def _resolver_bodega_para_items(
        documento: Documento,
        bodega_id: Optional[int] = None,
    ) -> Bodega:
        if bodega_id:
            try:
                bodega = Bodega.objects.get(id=bodega_id)
            except Bodega.DoesNotExist as exc:
                raise DocumentoDesdeXmlError(
                    mensaje=f"No existe la bodega con id {bodega_id}.",
                    solucion="Seleccione una bodega activa.",
                ) from exc
        else:
            bodega = Bodega.objects.filter(
                prefijo=documento.prefijo, activo=True
            ).first()
            if not bodega:
                raise DocumentoDesdeXmlError(
                    mensaje=(
                        f"No hay bodega activa con el prefijo '{documento.prefijo}' "
                        "del documento."
                    ),
                    solucion=(
                        "Configure una bodega activa con ese prefijo o envíe "
                        "bodega_id en la petición."
                    ),
                )
        if not bodega:
            raise DocumentoDesdeXmlError(
                mensaje="No hay bodega activa para asignar a los ítems.",
                solucion="Configure una bodega activa con el prefijo del documento.",
            )
        if not bodega.activo:
            raise DocumentoDesdeXmlError(
                mensaje=f"La bodega '{bodega.descripcion}' está inactiva.",
                solucion="Active la bodega o elija otra.",
            )
        return bodega

    @staticmethod
    def _aplicar_overrides_mapeo(
        user: "AbstractUser",
        items: List[Dict[str, Any]],
        tercero_id: int,
        overrides: Optional[List[Dict[str, Any]]],
    ) -> List[Dict[str, Any]]:
        """Aplica producto_id enviados por el front y persiste mapeo si hay código.

        overrides: [{linea?, codigo_producto_proveedor?, producto_id}]
        """
        if not overrides:
            return items

        por_linea, por_codigo, producto_ids = (
            DocumentoDesdeXmlService._indices_overrides_mapeo_compra(overrides)
        )
        productos_por_id = Producto.objects.in_bulk(producto_ids)

        out = []
        for item in items:
            out.append(
                DocumentoDesdeXmlService._aplicar_override_producto_a_item_xml(
                    user,
                    item,
                    por_linea=por_linea,
                    por_codigo=por_codigo,
                    productos_por_id=productos_por_id,
                    tercero_id=tercero_id,
                )
            )
        return out

    @staticmethod
    def _tomar_items_identificados_para_importar(
        items: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Permite importar un subconjunto: solo líneas con producto ERP.

        Las pendientes quedan fuera (se pueden importar después).
        """
        seleccionados = [
            i
            for i in items
            if i.get("estado") == "identificado" and (i.get("producto") or {}).get("id")
        ]
        if not seleccionados:
            raise DocumentoDesdeXmlError(
                mensaje=("No hay ítems con producto ERP relacionado para importar."),
                solucion=(
                    "Relacione al menos un código del proveedor con un producto "
                    "activo (producto-tercero-mapeo) o envíe mapeos en la "
                    "confirmación. Puede dejar otros ítems pendientes e "
                    "importarlos después."
                ),
            )
        return seleccionados

    @staticmethod
    def _normalizar_texto_comparacion(valor: Any) -> str:
        import re
        import unicodedata

        texto = str(valor or "").strip().lower()
        if not texto:
            return ""
        texto = unicodedata.normalize("NFD", texto)
        texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
        return re.sub(r"[^a-z0-9]+", " ", texto).strip()

    @staticmethod
    def _normalizar_codigo_comparacion(valor: Any) -> str:
        import re

        return re.sub(r"[^a-z0-9]", "", str(valor or "").lower())

    @staticmethod
    def _parse_marcador_xml_item(
        observaciones: Any,
    ) -> Tuple[Optional[int], Optional[str]]:
        import re

        texto = str(observaciones or "")
        match = re.search(r"XML_LIN:(\d+)\|COD:([^\s|]*)", texto, flags=re.I)
        if not match:
            return None, None
        try:
            linea = int(match.group(1))
        except (TypeError, ValueError):
            linea = None
        codigo = (match.group(2) or "").strip() or None
        return linea, codigo

    @staticmethod
    def _decimales_casi_iguales_xml(
        a: Any, b: Any, tol: Decimal = Decimal("0.01")
    ) -> bool:
        try:
            return abs(Decimal(str(a)) - Decimal(str(b))) <= tol
        except Exception:
            return False

    @staticmethod
    def _disponibles_items_documento_para_filtro_xml(
        documento: Documento,
    ) -> List[Dict[str, Any]]:
        items_doc = list(
            DocumentoItem.objects.filter(documento=documento)
            .exclude(producto_id__isnull=True)
            .select_related("producto")
        )
        disponibles: List[Dict[str, Any]] = []
        for di in items_doc:
            prod = di.producto
            if not prod:
                continue
            xml_linea, xml_cod = DocumentoDesdeXmlService._parse_marcador_xml_item(
                getattr(di, "observaciones", None)
            )
            disponibles.append(
                {
                    "id": prod.id,
                    "codigo": getattr(prod, "codigo", "") or "",
                    "descripcion": getattr(prod, "descripcion", "") or "",
                    "cantidad": di.cantidad,
                    "costo": di.costo_unitario,
                    "xml_linea": xml_linea,
                    "xml_codigo": xml_cod,
                }
            )
        return disponibles

    @staticmethod
    def _indice_item_xml_en_disponibles(
        item: Dict[str, Any],
        disponibles: List[Dict[str, Any]],
    ) -> int:
        producto = item.get("producto") or {}
        producto_id = producto.get("id")
        try:
            producto_id_int = int(producto_id) if producto_id is not None else None
        except (TypeError, ValueError):
            producto_id_int = None

        try:
            linea_xml = int(item.get("linea"))
        except (TypeError, ValueError):
            linea_xml = None
        codigo_prov = (item.get("codigo_producto_proveedor") or "").strip()
        cantidad_xml = item.get("cantidad")
        precio_xml = item.get("precio_unitario")

        if linea_xml is not None:
            for i, disp in enumerate(disponibles):
                if disp.get("xml_linea") == linea_xml:
                    return i

        if codigo_prov:
            cod_norm = DocumentoDesdeXmlService._normalizar_codigo_comparacion(
                codigo_prov
            )
            for i, disp in enumerate(disponibles):
                if disp.get("xml_codigo") and (
                    DocumentoDesdeXmlService._normalizar_codigo_comparacion(
                        disp["xml_codigo"]
                    )
                    == cod_norm
                ):
                    return i

        if producto_id_int is not None and cantidad_xml not in (None, ""):
            for i, disp in enumerate(disponibles):
                if disp["id"] != producto_id_int:
                    continue
                if not DocumentoDesdeXmlService._decimales_casi_iguales_xml(
                    disp.get("cantidad"), cantidad_xml
                ):
                    continue
                if disp.get("costo") is not None and precio_xml not in (None, ""):
                    if not DocumentoDesdeXmlService._decimales_casi_iguales_xml(
                        disp.get("costo"), precio_xml, tol=Decimal("1")
                    ):
                        continue
                return i

        if producto_id_int is not None and cantidad_xml not in (None, ""):
            for i, disp in enumerate(disponibles):
                if disp["id"] == producto_id_int and (
                    DocumentoDesdeXmlService._decimales_casi_iguales_xml(
                        disp.get("cantidad"), cantidad_xml
                    )
                ):
                    return i

        if producto_id_int is not None:
            for i, disp in enumerate(disponibles):
                if disp["id"] == producto_id_int:
                    return i

        codigo_xml = DocumentoDesdeXmlService._normalizar_codigo_comparacion(
            item.get("codigo_producto_proveedor")
        )
        if codigo_xml:
            for i, disp in enumerate(disponibles):
                if (
                    DocumentoDesdeXmlService._normalizar_codigo_comparacion(
                        disp["codigo"]
                    )
                    == codigo_xml
                ):
                    return i

        desc_xml = DocumentoDesdeXmlService._normalizar_texto_comparacion(
            item.get("descripcion")
        )
        if desc_xml:
            for i, disp in enumerate(disponibles):
                desc_doc = DocumentoDesdeXmlService._normalizar_texto_comparacion(
                    disp["descripcion"]
                )
                if not desc_doc:
                    continue
                if desc_doc == desc_xml or desc_doc in desc_xml or desc_xml in desc_doc:
                    return i
        return -1

    @staticmethod
    def _filtrar_items_ya_en_documento(
        documento: Documento,
        items: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Omite líneas XML que ya están representadas en la FC.

        Prioridad: marcador XML_LIN/COD en observaciones → producto+cantidad+costo
        → producto → código/descripción.
        """
        disponibles = (
            DocumentoDesdeXmlService._disponibles_items_documento_para_filtro_xml(
                documento
            )
        )
        if not disponibles:
            return items

        faltantes: List[Dict[str, Any]] = []
        for item in items:
            idx = DocumentoDesdeXmlService._indice_item_xml_en_disponibles(
                item, disponibles
            )
            if idx >= 0:
                disponibles.pop(idx)
                continue
            faltantes.append(item)
        return faltantes

    @staticmethod
    def _costo_y_descuento_desde_item_xml(
        item: Dict[str, Any]
    ) -> Tuple[Decimal, Decimal]:
        linea = item.get("linea")
        cantidad = DocumentoDesdeXmlService._decimal_desde_xml(
            item.get("cantidad"), linea=linea, campo="cantidad", permitir_cero=False
        )
        precio = DocumentoDesdeXmlService._decimal_desde_xml(
            item.get("precio_unitario"), linea=linea, campo="precio unitario"
        )
        valor_linea = DocumentoDesdeXmlService._decimal_desde_xml(
            item.get("valor_linea"), linea=linea, campo="valor de línea"
        )
        descuento = DocumentoDesdeXmlService._decimal_desde_xml(
            item.get("descuento"), linea=linea, campo="descuento"
        )

        if precio <= 0 and cantidad > 0 and valor_linea > 0:
            precio = (valor_linea / cantidad).quantize(Decimal("0.000001"))
        if precio <= 0:
            raise DocumentoDesdeXmlError(
                mensaje=(
                    f"La línea {linea} no tiene costo/precio unitario " "válido (> 0)."
                ),
                solucion="Revise PriceAmount / LineExtensionAmount del XML.",
            )
        return precio, descuento

    @staticmethod
    def _crear_items_documento_desde_xml(
        user: "AbstractUser",
        documento: Documento,
        items: List[Dict[str, Any]],
        bodega_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        bodega = DocumentoDesdeXmlService._resolver_bodega_para_items(
            documento, bodega_id=bodega_id
        )
        creados: List[Dict[str, Any]] = []
        for item in items:
            producto_id = item["producto"]["id"]
            costo, descuento = (
                DocumentoDesdeXmlService._costo_y_descuento_desde_item_xml(item)
            )
            cantidad = DocumentoDesdeXmlService._decimal_desde_xml(
                item.get("cantidad"),
                linea=item.get("linea"),
                campo="cantidad",
                permitir_cero=False,
            )
            payload = {
                "documento": documento.id,
                "bodega": bodega.id,
                "producto": producto_id,
                "cantidad": str(cantidad),
                "costo_unitario": str(costo),
                "descuento_valor": str(descuento),
                "observaciones": (
                    DocumentoDesdeXmlService._observaciones_marcador_linea_xml_item(
                        item
                    )
                ),
            }
            try:
                result = DocumentoItemService.crear_item(
                    user, _PayloadSerializer(payload)
                )
            except (
                DocumentoItemPermissionError,
                DocumentoItemRequiredFieldError,
                DocumentoItemCreateError,
            ) as exc:
                mensaje = DocumentoDesdeXmlService._mensaje_detalle_excepcion_item_xml(
                    exc
                )
                raise DocumentoDesdeXmlError(
                    mensaje=(
                        f"Error al crear ítem línea {item.get('linea')} "
                        f"({item.get('codigo_producto_proveedor') or 'sin código'}): "
                        f"{mensaje}"
                    ),
                    solucion="Verifique producto, bodega, periodo y costos del XML.",
                ) from exc
            creados.append(
                {
                    "linea": item.get("linea"),
                    "codigo_producto_proveedor": item.get("codigo_producto_proveedor"),
                    "documento_item_id": (
                        result.get("data", {}).get("id")
                        if isinstance(result.get("data"), dict)
                        else None
                    ),
                    "producto_id": producto_id,
                }
            )
        return creados

    @staticmethod
    def _preparar_items_compra_desde_xml(
        user: "AbstractUser",
        data_dict: dict,
        tercero_id: int,
        overrides: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
        items_xml = obtener_items_factura_xml(data_dict)
        if not items_xml:
            raise DocumentoDesdeXmlError(
                mensaje=(
                    "El XML no contiene líneas de factura "
                    "(InvoiceLine / CreditNoteLine / DebitNoteLine)."
                ),
                solucion="Use un XML UBL con ítems para importar.",
            )
        items, resumen = DocumentoDesdeXmlService._enriquecer_items_con_mapeo(
            items_xml, tercero_id
        )
        items = DocumentoDesdeXmlService._aplicar_overrides_mapeo(
            user, items, tercero_id, overrides
        )
        items = DocumentoDesdeXmlService._tomar_items_identificados_para_importar(items)
        return items, resumen

    @staticmethod
    def parsear_overrides_mapeo(raw: Any) -> Optional[List[Dict[str, Any]]]:
        """
        Acepta lista o JSON string de overrides desde multipart.
        """
        if raw in (None, "", []):
            return None
        if isinstance(raw, list):
            return raw
        if isinstance(raw, str):
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise DocumentoDesdeXmlError(
                    mensaje="El campo mapeos no es un JSON válido.",
                    solucion='Envíe por ejemplo: [{"linea":1,"producto_id":55}]',
                ) from exc
            if not isinstance(data, list):
                raise DocumentoDesdeXmlError(
                    mensaje="El campo mapeos debe ser una lista JSON.",
                    solucion='Ejemplo: [{"linea":1,"producto_id":55}]',
                )
            return data
        raise DocumentoDesdeXmlError(
            mensaje="Formato de mapeos no soportado.",
            solucion="Envíe lista JSON en el campo mapeos.",
        )

    @staticmethod
    @atomic_tenant
    def confirmar_xml_compra(
        user: "AbstractUser",
        archivo: UploadedFile,
        tipo_documento_id: int,
        prefijo: Optional[str] = None,
        bodega_id: Optional[int] = None,
        overrides: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Crea factura de compra (cabecera + ítems) desde XML.

        Importa solo los ítems ya identificados (mapeo u overrides). Los pendientes se
        pueden agregar después con importar-items-xml. Transacción única: si falla un
        ítem, rollback total.
        """
        xml_str, data_dict, cabecera = DocumentoDesdeXmlService._parsear_archivo_xml(
            archivo
        )

        nit = DocumentoDesdeXmlService._nit_emisor_cabecera_o_error(cabecera)
        tipo_documento = (
            DocumentoDesdeXmlService._obtener_tipo_documento_compra_o_error(
                tipo_documento_id
            )
        )

        DocumentoService.asegurar_tipo_contabilidad_para_tipo_documento(
            user, tipo_documento
        )
        DocumentoDesdeXmlService._validar_nit_adquiriente_compra(
            user,
            cabecera.get("nit_adquiriente", ""),
            es_compra=True,
        )

        nombre_tercero = cabecera.get("nombre_tercero", "").strip()
        tercero = DocumentoDesdeXmlService._obtener_tercero_cabecera_xml_o_error(
            nit,
            nombre_tercero,
            cabecera,
            es_proveedor=True,
            mensaje_sin_tercero=f"No se pudo crear el tercero con NIT {nit}.",
            solucion_sin_tercero="Registre el tercero manualmente e intente de nuevo.",
        )

        items, _resumen = DocumentoDesdeXmlService._preparar_items_compra_desde_xml(
            user, data_dict, tercero.id, overrides
        )

        cabecera_compra = DocumentoDesdeXmlService._crear_cabecera_compra_desde_xml(
            user=user,
            xml_str=xml_str,
            cabecera=cabecera,
            tipo_documento=tipo_documento,
            tercero=tercero,
            prefijo=prefijo,
            bodega_id=bodega_id,
        )
        DocumentoDesdeXmlService._raise_si_cabecera_compra_duplicada(cabecera_compra)
        documento = cabecera_compra.documento

        items_creados = DocumentoDesdeXmlService._crear_items_documento_desde_xml(
            user=user,
            documento=documento,
            items=items,
            bodega_id=bodega_id,
        )

        return DocumentoDesdeXmlService._respuesta_confirmar_xml_compra_exitosa(
            documento, items_creados
        )

    @staticmethod
    def _validar_numero_factura_xml_vs_documento_externo(
        documento: Documento,
        cabecera: Dict[str, str],
    ) -> None:
        numero_factura = (cabecera.get("numero_factura") or "").strip()
        doc_externo = (documento.documento_externo or "").strip()
        if doc_externo and numero_factura and doc_externo != numero_factura:
            raise DocumentoDesdeXmlError(
                mensaje=(
                    "El número de factura del XML no coincide con el documento "
                    f"externo '{doc_externo}'."
                ),
                solucion="Importe el XML que corresponda a esta factura de compra.",
            )

    @staticmethod
    def _validar_cufe_xml_vs_documento_electronico(
        documento: Documento,
        cabecera: Dict[str, str],
    ) -> None:
        cufe_xml = (cabecera.get("cufe") or "").strip()
        if not cufe_xml:
            return
        electronico = documento.documentos_electronicos.first()
        if electronico and electronico.cufe and electronico.cufe.strip() != cufe_xml:
            raise DocumentoDesdeXmlError(
                mensaje="El CUFE del XML no coincide con el registrado en el documento.",
                solucion="Verifique que el archivo XML corresponda a esta factura.",
            )

    @staticmethod
    def _validar_xml_contra_documento_compra_existente(
        documento: Documento,
        cabecera: Dict[str, str],
    ) -> None:
        """
        Evita importar un XML distinto al de la FC (número externo / CUFE).
        """
        DocumentoDesdeXmlService._validar_numero_factura_xml_vs_documento_externo(
            documento, cabecera
        )
        DocumentoDesdeXmlService._validar_cufe_xml_vs_documento_electronico(
            documento, cabecera
        )

    @staticmethod
    @atomic_tenant
    def importar_items_xml_a_documento(
        user: "AbstractUser",
        documento_id: int,
        archivo: UploadedFile,
        bodega_id: Optional[int] = None,
        overrides: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Importa ítems del XML a una FC existente (en edición).

        No modifica la cabecera; actualiza CUFE/XML si faltan.
        """
        try:
            documento = Documento.objects.select_related(
                "tipo_de_documento", "tercero"
            ).get(pk=documento_id)
        except Documento.DoesNotExist as exc:
            raise DocumentoDesdeXmlError(
                mensaje=f"No existe el documento con id {documento_id}.",
                solucion="Indique un documento de compra válido.",
            ) from exc

        DocumentoDesdeXmlService._validar_documento_para_importar_items_xml(documento)

        xml_str, data_dict, cabecera = DocumentoDesdeXmlService._parsear_archivo_xml(
            archivo
        )
        DocumentoDesdeXmlService._validar_nit_adquiriente_compra(
            user,
            cabecera.get("nit_adquiriente", ""),
            es_compra=True,
        )

        nit = DocumentoDesdeXmlService._nit_emisor_cabecera_o_error(cabecera)
        nombre_tercero = cabecera.get("nombre_tercero", "").strip()
        tercero = DocumentoDesdeXmlService._obtener_tercero_cabecera_xml_o_error(
            nit,
            nombre_tercero,
            cabecera,
            es_proveedor=True,
            mensaje_sin_tercero=f"No se pudo resolver el proveedor NIT {nit}.",
            solucion_sin_tercero="Registre el tercero e intente de nuevo.",
        )

        DocumentoDesdeXmlService._validar_tercero_xml_coincide_factura(
            documento, tercero
        )
        DocumentoDesdeXmlService._validar_xml_contra_documento_compra_existente(
            documento, cabecera
        )

        cufe = cabecera.get("cufe", "").strip() or None
        DocumentoDesdeXmlService._validar_cufe_no_en_otro_documento(cufe, documento.id)

        items, _resumen = DocumentoDesdeXmlService._preparar_items_compra_desde_xml(
            user, data_dict, tercero.id, overrides
        )
        items = DocumentoDesdeXmlService._filtrar_items_ya_en_documento(
            documento, items
        )
        if not items:
            raise DocumentoDesdeXmlError(
                mensaje=(
                    "No quedan ítems del XML por importar: los productos "
                    "relacionados ya están en la factura."
                ),
                solucion=(
                    "Si eliminó un producto de la factura, vuelva a importar el "
                    "XML para recuperarlo. Los demás ítems pendientes deben "
                    "mapearse a productos que aún no estén en el documento."
                ),
            )

        DocumentoDesdeXmlService._asegurar_documento_electronico_enviado(
            documento=documento,
            xml_str=xml_str,
            cufe=cufe,
        )

        items_creados = DocumentoDesdeXmlService._crear_items_documento_desde_xml(
            user=user,
            documento=documento,
            items=items,
            bodega_id=bodega_id,
        )

        return DocumentoDesdeXmlService._respuesta_importar_items_desde_xml(
            documento, items_creados
        )

    @staticmethod
    def _asegurar_documento_electronico_enviado(
        documento: Documento,
        xml_str: str,
        cufe: Optional[str],
    ) -> None:
        """
        Crea o actualiza DocumentoElectronico con CUFE/XML y estado Enviado.
        """
        if not cufe and not xml_str:
            return

        ahora = timezone.now()
        electronico = documento.documentos_electronicos.first()
        if electronico is None:
            DocumentoDesdeXmlService._crear_documento_electronico_desde_xml(
                documento, xml_str=xml_str, cufe=cufe, ahora=ahora
            )
            return
        DocumentoDesdeXmlService._actualizar_documento_electronico_desde_xml(
            electronico, xml_str=xml_str, cufe=cufe, ahora=ahora
        )

    @staticmethod
    def _crear_documento_electronico_desde_xml(
        documento: Documento,
        *,
        xml_str: str,
        cufe: Optional[str],
        ahora,
    ) -> None:
        DocumentoElectronico.objects.create(
            documento=documento,
            documento_xml=xml_str or None,
            cufe=cufe,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            fecha_hora_envio=ahora,
        )

    @staticmethod
    def _actualizar_documento_electronico_desde_xml(
        electronico: DocumentoElectronico,
        *,
        xml_str: str,
        cufe: Optional[str],
        ahora,
    ) -> None:
        update_fields = []
        if electronico.estado_envio != EstadoEnvioChoices.ENVIADO:
            electronico.estado_envio = EstadoEnvioChoices.ENVIADO
            update_fields.append("estado_envio")
        if not electronico.fecha_hora_envio:
            electronico.fecha_hora_envio = ahora
            update_fields.append("fecha_hora_envio")
        if cufe and not electronico.cufe:
            electronico.cufe = cufe
            update_fields.append("cufe")
        if xml_str and not electronico.documento_xml:
            electronico.documento_xml = xml_str
            update_fields.append("documento_xml")
        if update_fields:
            electronico.save(update_fields=update_fields)
