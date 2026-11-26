"""
Servicios para el modelo Documento.
"""

import logging
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple, Union

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, connections, transaction
from django.db.utils import DatabaseError
from rest_framework.exceptions import ValidationError as DRFValidationError

from ewoa.common.errors.errores_domiciliario import (
    DomiciliarioInactiveError,
    DomiciliarioNotFoundError,
)
from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.errors.errores_periodo import PeriodoClosedError
from ewoa.common.errors.errores_tercero import (
    TerceroInactiveError,
    TerceroNotFoundError,
)
from ewoa.common.errors.errores_vendedor import (
    VendedorInactiveError,
    VendedorNotFoundError,
)
from ewoa.common.models.domiciliario import Domiciliario
from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.models.tercero import (
    Tercero,
    TerceroDireccionDespacho,
    TerceroEmail,
    TerceroOperadorCrediticio,
)
from ewoa.common.models.vendedor import Vendedores
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.common.utils.enviar_correo import EnvioCorreo
from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.contabilidad.constants.eventos_contabilidad import ORIGEN_INVENTORY
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.core.tenant_transaction import (
    atomic_tenant,
    atomic_tenant_from_context,
    resolve_tenant_db_alias,
)
from ewoa.cxc.errors.errores_documento_interfaz_cxc import (
    DocumentoInterfazCxcConMovimientosError,
    DocumentoInterfazCxcError,
)
from ewoa.cxc.services.documento_interfaz_cxc_service import DocumentoInterfazCxcService
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.services.documento_interfaz_cxp_service import DocumentoInterfazCxpService
from ewoa.inventory.constants.documento_constants import (
    MENSAJE_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO,
    ClasesDocumentoConResolucion,
    EstadoEdicion,
    MensajesError,
    Origen,
    SolucionesError,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_consecutivo import (
    ConsecutivoCreateError,
    ConsecutivoFueraDeRangoError,
    ConsecutivoNoExisteError,
    ConsecutivoResolucionVencidaError,
)
from ewoa.inventory.errors.errores_documento import (
    DocumentoAlreadyExistsError,
    DocumentoAnuladoError,
    DocumentoCreateError,
    DocumentoDatosNoCuadranError,
    DocumentoDeleteError,
    DocumentoElectronicoNoAnulableError,
    DocumentoEnviadoDianError,
    DocumentoEnviadoErpPymeError,
    DocumentoEnvioCorreoError,
    DocumentoEstadoEdicionCerradaError,
    DocumentoGeneracionPdfError,
    DocumentoInterfazCxcBloqueaMutacionError,
    DocumentoInterfazCxpBloqueaMutacionError,
    DocumentoInUseError,
    DocumentoInvalidDataError,
    DocumentoNoPagadoError,
    DocumentoNoResolucionError,
    DocumentoNotEditableError,
    DocumentoNotFoundError,
    DocumentoPagadoError,
    DocumentoPagarPermissionError,
    DocumentoPeriodoCerradoError,
    DocumentoPeriodoError,
    DocumentoPermissionError,
    DocumentoPrefijoBodegaError,
    DocumentoRequiredFieldError,
    DocumentoTarifaBolsaError,
    DocumentoTipoDocumentoInactivoError,
    DocumentoUpdateError,
    VerificacionTotalesErrorInesperadoError,
    VerificacionTotalesPeriodoCerradoError,
    VerificacionTotalesPeriodoNoExisteError,
)
from ewoa.inventory.errors.errores_documento_electronico import (
    MotivoNotaDianNotFoundError,
    MotivoNotaDianRequiredError,
    TipoOperacionDianNotFoundError,
    TipoOperacionDianRequiredError,
)
from ewoa.inventory.errors.errores_documento_generacion import DocumentoGeneracionError
from ewoa.inventory.errors.errores_documento_item import DocumentoItemSinItemsError
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoInactiveError,
    FormaPagoNotFoundError,
)
from ewoa.inventory.errors.errores_tipo_documento import TipoDocumentoInactiveError
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoDato,
    DocumentoDatoTipoChoices,
    DocumentoElectronico,
    DocumentoElectronicoLogs,
    DocumentoItem,
    DocumentoPago,
    DocumentoResoluciones,
    EstadoEdicionChoices,
    EstadoEnvioChoices,
    EstadoInterfazCxcChoices,
    EstadoInterfazCxpChoices,
    EstadoPagoChoices,
    ModoDetalleDocumentoChoices,
    OrigenChoices,
    SaldoProducto,
    SaldoProductoLog,
)
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.models.tasa_impuestos import DianMotivosNotasDC
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
    ModoInterfazCxcChoices,
    ModoInterfazCxpChoices,
    NaturalezaChoices,
    TipoDocumento,
    TipoDocumentoValorPredeterminado,
)
from ewoa.inventory.serializers.documentos import (
    DocumentoElectronicoSerializer,
    DocumentoPagoReadSerializer,
    DocumentoReadSerializer,
    DocumentoSerializer,
    PagarDocumentoSerializer,
)
from ewoa.inventory.serializers.forma_pago import FormaDePagoDisplaySerializerPagosDatos
from ewoa.inventory.services.consecutivo_services import ConsecutivoService
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_interfaz_contabilidad_service import (
    DocumentoInterfazContabilidadService,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_kit_services import DocumentoKitService
from ewoa.inventory.utils.documento_observacion_limits import (
    validar_longitud_observaciones_cabecera_documento,
)
from ewoa.users.models import (
    UsuarioImprimirMarcado,
    UsuarioImprimirMarcadoConfiguracionChoices,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()
logger = logging.getLogger(__name__)


class DocumentoService:

    _SMALLINT_MAX = 32767

    @staticmethod
    def _humanizar_error_bd_documento(
        exc: Exception,
    ) -> tuple[str, str, Optional[str]]:
        """Traduce errores crudos de PostgreSQL (p.

        ej. smallint out of range) a mensaje/solución útiles para el usuario.
        """
        raw = " ".join(str(exc).strip().split())
        lower = raw.lower()
        if "smallint out of range" in lower or "integer out of range" in lower:
            return (
                "Un valor numérico supera el máximo permitido "
                f"({DocumentoService._SMALLINT_MAX}). "
                "Revisa cantidad de bolsas o el valor unitario de la bolsa "
                "en configuración.",
                f"Use enteros entre 0 y {DocumentoService._SMALLINT_MAX}. "
                "Si la tarifa de bolsa en configuración es muy alta, ajústela "
                "antes de guardar.",
                "documento",
            )
        if "value too long" in lower or "too long for type" in lower:
            return (
                "Un texto supera la longitud máxima permitida en el documento.",
                "Acortar el campo indicado e intentar de nuevo.",
                "documento",
            )
        return (
            raw or "Error de base de datos al actualizar el documento.",
            "Verifique los datos del documento e intente nuevamente.",
            "documento",
        )

    @classmethod
    def _raise_update_error_desde_exc(cls, exc: Exception) -> None:
        mensaje, solucion, field = cls._humanizar_error_bd_documento(exc)
        raise DocumentoUpdateError(
            mensaje=mensaje,
            solucion=solucion,
            detail={
                "message": "Error al actualizar documento",
                "errors": [
                    {
                        "code": "DOCINV_007",
                        "message": mensaje,
                        "solution": solucion,
                        "field": field,
                    }
                ],
            },
        ) from exc

    @staticmethod
    def _parsear_fecha(fecha: Union[str, date], is_update: bool = False) -> date:
        """Parsear fecha desde string o retornar date directamente.

        Args:
            fecha: String en formato 'YYYY-MM-DD' o instancia de date.
            is_update: Si es True, lanza DocumentoUpdateError en lugar de DocumentoCreateError.

        Returns:
            Instancia de date.

        Raises:
            ValueError: Si el string no está en el formato esperado o la fecha es inválida.
            DocumentoCreateError: Si la fecha es inválida y is_update=False.
            DocumentoUpdateError: Si la fecha es inválida y is_update=True.
        """
        if isinstance(fecha, str):
            try:
                return datetime.strptime(fecha, "%Y-%m-%d").date()
            except ValueError as e:
                error_msg = str(e).lower()
                # Detectar errores específicos de fecha inválida
                if (
                    "day is out of range" in error_msg
                    or "out of range for month" in error_msg
                ):
                    mensaje = f"La fecha '{fecha}' es inválida. El día está fuera del rango válido para ese mes."
                    solucion = "Verifique que la fecha sea válida. Ejemplo: el mes de febrero solo tiene 28 o 29 días."
                    if is_update:
                        raise DocumentoUpdateError(
                            mensaje=mensaje, solucion=solucion
                        ) from e
                    else:
                        raise DocumentoCreateError(
                            mensaje=mensaje, solucion=solucion
                        ) from e
                elif (
                    "invalid format" in error_msg
                    or "does not match format" in error_msg
                ):
                    mensaje = f"El formato de la fecha '{fecha}' es inválido."
                    solucion = "La fecha debe estar en formato YYYY-MM-DD (ejemplo: 2024-12-31)."
                    if is_update:
                        raise DocumentoUpdateError(
                            mensaje=mensaje, solucion=solucion
                        ) from e
                    else:
                        raise DocumentoCreateError(
                            mensaje=mensaje, solucion=solucion
                        ) from e
                else:
                    # Re-lanzar el error original si no es reconocido
                    raise
        return fecha

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        if not user.is_authenticated:
            raise DocumentoPermissionError()

        permission_map = {
            "create": "inventory.add_documento",
            "read": "inventory.view_documento",
            "update": "inventory.change_documento",
            "delete": "inventory.delete_documento",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if not user.has_perm(permission):
            raise DocumentoPermissionError()

    @staticmethod
    def validate_permissions_pagar_documento(user: "AbstractUser", action: str) -> None:
        if not user.is_authenticated:
            raise DocumentoPagarPermissionError()

        permission_map = {
            "read": "inventory.view_documentopago",
            "update": "inventory.change_documentopago",
            "delete": "inventory.delete_documentopago",
            "create": "inventory.add_documentopago",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if not user.has_perm(permission):
            raise DocumentoPagarPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        required_fields = ["tipo_de_documento", "prefijo", "fecha"]

        for field in required_fields:
            if not data.get(field):
                raise DocumentoRequiredFieldError(campo=field)

    @staticmethod
    def _usuario_es_administrador(user: "AbstractUser | None") -> bool:
        """
        Administrador del tenant: staff/superuser o grupo Administrador.
        """
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
            return True
        groups = getattr(user, "groups", None)
        if groups is None:
            return False
        return groups.filter(name__iexact="Administrador").exists()

    @staticmethod
    def _validar_documento_eliminable(
        documento: Documento,
        accion: str,
        user: "AbstractUser | None" = None,
    ) -> None:
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise DocumentoPeriodoCerradoError(
                anio=documento.fecha.year, mes=documento.fecha.month, accion=accion
            )

        if not documento.tipo_de_documento.activo:
            raise DocumentoTipoDocumentoInactivoError(
                descripcion=documento.tipo_de_documento.descripcion, accion=accion
            )

        # Misma regla que delete/update: evita que es-eliminable / es-editable digan “sí” y luego falle.
        accion_normalizada = "modificar" if accion == "editar" else accion
        DocumentoService._validar_documento_no_interfazado_cxc(
            documento, accion_normalizada
        )
        DocumentoService._validar_documento_no_interfazado_cxp(
            documento, accion_normalizada
        )
        DocumentoService._validar_documento_no_enviado_erp_pyme(documento, accion)

        if accion == "eliminar":
            if documento.esta_anulado():
                raise DocumentoAnuladoError(accion="eliminar")

            if documento.es_documento_electronico():
                enviado = DocumentoElectronico.objects.filter(
                    documento=documento, estado_envio=EstadoEnvioChoices.ENVIADO
                ).exists()
                if (
                    enviado
                    and not DocumentoService._documento_electronico_es_recepcion_proveedor(
                        documento
                    )
                ):
                    raise DocumentoEnviadoDianError()
                # Factura electrónica no enviada a DIAN: solo administrador.
                if user is not None and not DocumentoService._usuario_es_administrador(
                    user
                ):
                    raise DocumentoPermissionError(action="delete")

            DocumentoService._validar_eliminacion_no_genera_saldos_negativos(documento)

    @staticmethod
    def _validar_eliminacion_no_genera_saldos_negativos(documento: Documento) -> None:
        tipo = documento.tipo_de_documento
        if not tipo.afecta_inventario:
            return

        if ConfiguracionGeneral.get_bool(
            "empresa_saldos_inv_maneja_existencia_negativa", default=True
        ):
            return

        anio = documento.fecha.year
        mes = documento.fecha.month
        naturaleza = tipo.naturaleza

        def _validar_delta(producto_id: int, bodega_id: int, delta: Decimal) -> None:
            if delta >= 0 or not bodega_id:
                return
            saldo = SaldoProducto.objects.filter(
                anio=anio,
                mes=mes,
                producto_id=producto_id,
                bodega_id=bodega_id,
            ).first()
            saldo_actual = Decimal(str(saldo.saldo_total)) if saldo else Decimal("0")
            if saldo_actual + delta < 0:
                raise DocumentoDeleteError(
                    mensaje=(
                        "No se puede eliminar el documento porque generaría "
                        "saldos negativos en inventario."
                    ),
                    solucion=(
                        "Verifique las existencias actuales del producto antes de eliminar."
                    ),
                )

        for item in documento.documentos_items.all().only(
            "producto_id", "bodega_id", "bodega_destino_id", "cantidad"
        ):
            cantidad = Decimal(str(item.cantidad or 0))
            if cantidad <= 0:
                continue

            if naturaleza == NaturalezaChoices.ENTRADA:
                _validar_delta(item.producto_id, item.bodega_id, -cantidad)
            elif naturaleza == NaturalezaChoices.TRASLADO:
                _validar_delta(item.producto_id, item.bodega_id, cantidad)
                _validar_delta(
                    item.producto_id,
                    item.bodega_destino_id,
                    -cantidad,
                )

    @staticmethod
    def _validar_documento_no_interfazado_cxc(
        documento: Documento, accion: str
    ) -> None:
        if documento.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO:
            raise DocumentoInterfazCxcBloqueaMutacionError(accion=accion)

    @staticmethod
    def _validar_documento_no_interfazado_cxp(
        documento: Documento, accion: str
    ) -> None:
        if documento.estado_interfaz_cxp == EstadoInterfazCxpChoices.INTERFAZADO:
            raise DocumentoInterfazCxpBloqueaMutacionError(accion=accion)

    @staticmethod
    def _validar_documento_no_enviado_erp_pyme(
        documento: Documento, accion: str
    ) -> None:
        from ewoa.contabilidad.services.erp_pyme_envio_service import (
            ErpPymeEnvioService,
        )

        if ErpPymeEnvioService.documento_inventario_enviado_ok(documento.id):
            raise DocumentoEnviadoErpPymeError(accion=accion)

    @staticmethod
    def _validar_documento_editable(documento: Documento) -> None:
        DocumentoService._validar_documento_eliminable(documento, "editar")

        if not documento.en_estado_edicion():
            raise DocumentoEstadoEdicionCerradaError()

        if documento.esta_anulado():
            raise DocumentoAnuladoError(accion="editar")

        DocumentoService._validar_documento_no_enviado_erp_pyme(documento, "editar")

        if documento.es_documento_electronico():
            enviado = DocumentoElectronico.objects.filter(
                documento=documento, estado_envio=EstadoEnvioChoices.ENVIADO
            ).exists()
            if (
                enviado
                and not DocumentoService._documento_electronico_es_recepcion_proveedor(
                    documento
                )
            ):
                raise DocumentoEnviadoDianError()

    @staticmethod
    def validate_documento_editable(documento: Documento) -> None:
        """
        API pública para validar si un documento se puede editar.
        """
        DocumentoService._validar_documento_editable(documento)

    @staticmethod
    def _validar_factura_origen_compatible(documento: Documento) -> None:
        """NC/ND venta deben referenciar una Factura de Venta (no compra ni otras
        clases).

        Evita ambigüedad cuando coexisten documentos con el mismo prefijo-número.
        """
        tipo = getattr(documento, "tipo_de_documento", None)
        clase = getattr(tipo, "clase_documento", None)
        if clase not in (
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        ):
            return
        origen = getattr(documento, "factura_origen", None)
        if origen is None:
            origen_id = getattr(documento, "factura_origen_id", None)
            if origen_id in (None, ""):
                return
            origen = (
                Documento.objects.select_related("tipo_de_documento")
                .filter(pk=origen_id)
                .first()
            )
        if origen is None:
            return
        tipo_origen = getattr(origen, "tipo_de_documento", None)
        clase_origen = getattr(tipo_origen, "clase_documento", None)
        if clase_origen != TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            raise DocumentoInvalidDataError(
                mensaje=(
                    "La factura origen de la nota de venta debe ser una "
                    "Factura de Venta. El documento seleccionado es de otra clase "
                    f"(prefijo {origen.prefijo}-{origen.numero_documento})."
                ),
                solucion=(
                    "Seleccione la Factura de Venta correcta (clase Factura Venta). "
                    "Si hay varios documentos con el mismo número, elija el de venta."
                ),
                error_code="DOCINV_FACTURA_ORIGEN_001",
                campo="factura_origen",
            )

    @staticmethod
    def verificar_documento_eliminable(
        user: "AbstractUser", documento_id: Any
    ) -> Dict[str, Any]:
        try:
            DocumentoService.validate_permissions(user, "read")

            documento_id = int(documento_id)
        except DocumentoPermissionError:
            raise
        except (TypeError, ValueError):
            raise DocumentoNotFoundError()

        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        DocumentoService._validar_documento_eliminable(documento, "eliminar", user=user)

        return {
            "message": "Se puede eliminar",
            "data": {"id": documento.id},
        }

    @staticmethod
    def verificar_documento_editable(
        user: "AbstractUser", documento_id: Any
    ) -> Dict[str, Any]:
        try:
            DocumentoService.validate_permissions(user, "read")

            documento_id = int(documento_id)
        except DocumentoPermissionError:
            raise
        except (TypeError, ValueError):
            raise DocumentoNotFoundError()

        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        DocumentoService._validar_documento_editable(documento)

        return {
            "message": "Se puede editar",
            "data": {"id": documento.id},
        }

    @staticmethod
    def validate_required_fields_update(data: Dict[str, Any]) -> None:
        """Valida solo los campos que son siempre requeridos para actualizar un
        documento.

        Los demás campos se validan según la configuración del tipo de documento.
        """
        required_fields = [
            "prefijo",
            "numero_documento",
            "fecha",
        ]

        for field in required_fields:
            if not data.get(field):
                raise DocumentoRequiredFieldError(campo=field)

    @staticmethod
    def validate_tipo_documento(tipo_documento_id: int) -> TipoDocumento:
        try:
            tipo_documento = TipoDocumento.objects.only(
                "id", "descripcion", "activo"
            ).get(id=tipo_documento_id)
        except TipoDocumento.DoesNotExist:
            raise DocumentoCreateError(
                mensaje="El tipo de documento no existe.",
                solucion="Verificar que el tipo de documento esté registrado.",
            )

        if not tipo_documento.activo:
            raise DocumentoCreateError(
                mensaje=MensajesError.TIPO_DOCUMENTO_INACTIVO,
                solucion=SolucionesError.VERIFICAR_TIPO_DOCUMENTO,
            )

        return tipo_documento

    @staticmethod
    def asegurar_tipo_contabilidad_para_tipo_documento(
        user: "AbstractUser",
        tipo_documento: "TipoDocumento",
    ) -> None:
        """
        Crea el tipo contabilidad hermano si el plan incluye el módulo y aún no existe.
        """
        from ewoa.contabilidad.services.tipo_comprobante_service import (
            TipoComprobanteService,
        )

        TipoComprobanteService.asegurar_vinculo_desde_tipo_documento(
            user, tipo_documento
        )

    @staticmethod
    def validate_prefijo(prefijo: str, is_update: bool = False) -> None:
        if not Bodega.objects.filter(prefijo__iexact=prefijo).exists():
            if is_update:
                raise DocumentoUpdateError(
                    mensaje=f"El prefijo '{prefijo}' no corresponde a una bodega registrada.",
                    solucion=SolucionesError.VERIFICAR_PREFIJO,
                )
            else:
                raise DocumentoCreateError(
                    mensaje=f"El prefijo '{prefijo}' no corresponde a una bodega registrada.",
                    solucion=SolucionesError.VERIFICAR_PREFIJO,
                )

    @staticmethod
    def _prefijo_bodega_usuario(user: "AbstractUser | None") -> str | None:
        if user is None or not getattr(user, "is_authenticated", False):
            return None
        bodega_id = getattr(user, "bodega_id", None)
        if not bodega_id:
            return None
        bodega = Bodega.objects.filter(pk=bodega_id).only("prefijo").first()
        if not bodega:
            return None
        prefijo = (bodega.prefijo or "").strip()
        return prefijo or None

    @staticmethod
    def validate_prefijo_bodega_usuario(
        user: "AbstractUser",
        prefijo: str,
        *,
        action: str = "read",
    ) -> None:
        """
        Restringe operaciones al prefijo de la bodega asignada al usuario.
        """
        if DocumentoService._usuario_es_administrador(user):
            return
        prefijo_usuario = DocumentoService._prefijo_bodega_usuario(user)
        if not prefijo_usuario:
            return
        prefijo_doc = (prefijo or "").strip()
        if prefijo_doc and prefijo_doc.lower() != prefijo_usuario.lower():
            raise DocumentoPrefijoBodegaError(action=action)

    @staticmethod
    def filtrar_queryset_por_bodega_usuario(user, queryset):
        prefijo_usuario = DocumentoService._prefijo_bodega_usuario(user)
        if not prefijo_usuario:
            return queryset
        return queryset.filter(prefijo=prefijo_usuario)

    @staticmethod
    def get_correo_tercero(user: "AbstractUser", documento_id: int) -> Dict[str, Any]:
        empresa = getattr(user, "empresa", None)
        if not empresa:
            raise DocumentoInvalidDataError(
                mensaje="Usuario sin empresa asignada",
                error_code="DOCINV_EMAIL_001",
            )
        db_alias = get_company_db_name(empresa.id)
        if not db_alias or db_alias not in connections:
            raise DocumentoInvalidDataError(
                mensaje="Base de datos de la empresa no disponible",
                error_code="DOCINV_EMAIL_002",
            )
        try:
            documento = Documento.objects.using(db_alias).get(id=documento_id)
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()
        correo = (
            TerceroEmail.objects.using(db_alias)
            .filter(tercero=documento.tercero, envio_factura_electronica=True)
            .first()
        )
        if correo:
            return {
                "message": "Correo del tercero",
                "data": correo.email,
            }
        return {
            "message": "No se encontró correo del tercero",
            "data": None,
        }

    @staticmethod
    def validate_fecha_periodo(fecha, is_update: bool = False) -> None:
        fecha = DocumentoService._parsear_fecha(fecha, is_update=is_update)
        PeriodoService.ensure_periodo_abierto(fecha.year, fecha.month)

    @staticmethod
    def validate_tercero(tercero_id: int, tipo_documento: TipoDocumento) -> None:
        if tipo_documento.cab_req_tercero == 1:
            if not tercero_id:
                raise DocumentoRequiredFieldError(campo="tercero")

            try:
                tercero = Tercero.objects.only("id", "activo").get(id=tercero_id)
            except Tercero.DoesNotExist:
                raise DocumentoCreateError(
                    mensaje="El tercero no existe.",
                    solucion="Verificar que el tercero esté registrado.",
                )

            if not tercero.activo:
                raise DocumentoCreateError(
                    mensaje="El tercero debe estar activo.",
                    solucion="Seleccionar un tercero activo.",
                )

    @staticmethod
    def validate_direccion_despacho(
        direccion_id: int, tipo_documento: TipoDocumento
    ) -> TerceroDireccionDespacho:
        if tipo_documento.cab_req_dir_despacho == 1:
            if not direccion_id:
                raise DocumentoRequiredFieldError(campo="direccion_despacho")

            try:
                return TerceroDireccionDespacho.objects.only("id").get(id=direccion_id)
            except TerceroDireccionDespacho.DoesNotExist:
                raise DocumentoCreateError(
                    mensaje="La dirección de despacho no existe.",
                    solucion="Verificar que la dirección esté registrada.",
                )

        return None

    @staticmethod
    def validate_documento_externo(
        documento_externo: str,
        tercero_id: int,
        tipo_documento: TipoDocumento,
        exclude_id: int = None,
        *,
        exigir_obligatorio: bool = True,
    ) -> None:
        """Valida el documento externo según la configuración del tipo de documento.

        - Si cab_req_documento_externo es requerido (1), el campo es obligatorio
        - Para clases de documento de compra (4, 5, 6, 7, 8), se valida unicidad
          cuando se proporciona un valor
        - ``exigir_obligatorio=False``: POS u otros flujos sin captura de doc. externo
        """
        # Verificar si el documento externo es requerido según la configuración
        es_requerido = (
            exigir_obligatorio
            and tipo_documento.cab_req_documento_externo
            == TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
        )

        clases_compra = TipoDocumentoConstants.get_clases_compra()
        es_clase_compra = tipo_documento.clase_documento in clases_compra

        if es_requerido and not documento_externo:
            raise DocumentoRequiredFieldError(campo="documento_externo")

        # Validar unicidad solo si hay documento_externo y es clase de compra
        if documento_externo and es_clase_compra:
            query = Documento.objects.filter(
                tipo_de_documento=tipo_documento,
                tercero_id=tercero_id,
                documento_externo=documento_externo,
            )

            if exclude_id:
                query = query.exclude(id=exclude_id)

            existing_doc = query.select_related("tercero").first()
            if existing_doc:
                raise DocumentoAlreadyExistsError(
                    tercero=existing_doc.tercero.nombre_1
                    or existing_doc.tercero.identificacion,
                    documento_externo=documento_externo,
                )

    @staticmethod
    def validate_resolucion_fecha_change(
        documento: Documento, nueva_fecha: date
    ) -> None:
        if documento.fecha == nueva_fecha:
            return

        if not DocumentoService._requiere_resolucion(documento.tipo_de_documento):
            return

        # Usar atomic para garantizar atomicidad: si falla, se revierte TODO
        try:
            with transaction.atomic(using=resolve_tenant_db_alias()):
                # Eliminar resolución anterior
                DocumentoResoluciones.objects.filter(documento=documento).delete()

                # Actualizar fecha en el objeto (aún no se guarda en BD)
                documento.fecha = nueva_fecha

                # Intentar asignar nueva resolución
                DocumentoService._asignar_resolucion(documento)
                # Si llegamos aquí, todo fue exitoso
        except DocumentoNoResolucionError:
            # Si falla, transaction.atomic revierte automáticamente la eliminación
            # No es necesario revertir documento.fecha manualmente porque:
            # 1. No se ha llamado a documento.save(), por lo que el cambio no está en BD
            # 2. El objeto Python mantendrá el cambio en memoria, pero será sobrescrito
            #    cuando se guarde el documento (si es que se guarda)
            raise

    @staticmethod
    def validate_forma_pago(forma_pago_id: int, tipo_documento: TipoDocumento) -> None:
        # SI_UNICO / SI_MULTIPLE: la forma de pago se captura al pagar (DocumentoPago),
        # no en cabecera al guardar (NC/ND, FV diseño B, etc.).
        if not forma_pago_id:
            return

        try:
            forma_pago = FormaDePago.objects.only("id", "activo").get(id=forma_pago_id)
        except FormaDePago.DoesNotExist:
            raise FormaPagoNotFoundError()

        if not forma_pago.activo:
            raise FormaPagoInactiveError()

    @staticmethod
    def validate_vendedor(vendedor_id: int, tipo_documento: TipoDocumento) -> None:
        if tipo_documento.cab_req_vendedor == 1:
            if not vendedor_id:
                raise DocumentoRequiredFieldError(campo="vendedor")

            try:
                vendedor = Vendedores.objects.only("id", "activo").get(id=vendedor_id)
            except Vendedores.DoesNotExist:
                raise VendedorNotFoundError()

            if not vendedor.activo:
                raise VendedorInactiveError()

    @staticmethod
    def validate_operador_crediticio(
        operador_tercero_id: Optional[int], tipo_documento: TipoDocumento
    ) -> None:
        if tipo_documento.cab_req_operador_crediticio == 0:
            return
        if tipo_documento.cab_req_operador_crediticio == 1:
            if not operador_tercero_id:
                raise DocumentoRequiredFieldError(campo="operador_crediticio")
        if not operador_tercero_id:
            return
        if not TerceroOperadorCrediticio.objects.filter(
            tercero_id=operador_tercero_id, es_operador_crediticio=True
        ).exists():
            raise DocumentoCreateError(
                mensaje="El operador crediticio seleccionado no es válido.",
                solucion="Seleccione un tercero registrado como operador crediticio.",
            )

    @staticmethod
    def validate_unique_documento(
        tipo_documento_id: int, prefijo: str, numero_documento: int
    ) -> None:
        if Documento.objects.filter(
            tipo_de_documento_id=tipo_documento_id,
            prefijo=prefijo,
            numero_documento=numero_documento,
        ).exists():
            raise DocumentoAlreadyExistsError(
                prefijo=prefijo,
                numero_documento=numero_documento,
            )

    @staticmethod
    def _conversion_segura_entero(value: Any, field_name: str) -> int:
        """Convierte un valor a entero de forma segura.

        Maneja:
        - int: retorna directo (sin conversión)
        - str: convierte a int
        - Modelos Django: extrae .id
        - Otros: intenta convertir
        """
        try:
            if isinstance(value, int):
                return value
            if isinstance(value, str):
                return int(value)
            if hasattr(value, "id"):
                return value.id
            return int(value)
        except (ValueError, TypeError):
            raise DocumentoRequiredFieldError(campo=field_name)

    @staticmethod
    def _primer_numero_documento_libre(
        tipo_documento: TipoDocumento, prefijo: str
    ) -> int:
        """
        Primer hueco libre (1, 2, …) vía ORM en la BD del tenant.
        """
        from django.db.models import Max

        max_usado = (
            Documento.objects.filter(
                tipo_de_documento=tipo_documento,
                prefijo=prefijo,
            ).aggregate(m=Max("numero_documento"))["m"]
            or 0
        )
        if max_usado <= 0:
            return 1

        # Serie densa 1..N: siguiente es N+1 (evita escanear huecos).
        distintos = (
            Documento.objects.filter(
                tipo_de_documento=tipo_documento,
                prefijo=prefijo,
                numero_documento__gte=1,
                numero_documento__lte=max_usado,
            )
            .values("numero_documento")
            .distinct()
            .count()
        )
        if distintos >= max_usado:
            return max_usado + 1

        # Serie con huecos: primer ausente desde 1.
        usados = set(
            Documento.objects.filter(
                tipo_de_documento=tipo_documento,
                prefijo=prefijo,
                numero_documento__gte=1,
                numero_documento__lte=max_usado,
            ).values_list("numero_documento", flat=True)
        )
        for n in range(1, max_usado + 2):
            if n not in usados:
                return n
        return max_usado + 1

    @staticmethod
    def _siguiente_numero_segun_tabla_consecutivo(
        tipo_documento: TipoDocumento,
        prefijo: str,
        consecutivo_obj,
    ) -> int | None:
        """
        Si la tabla consecutivos tiene valor > 0, el siguiente es maestro + 1 (y
        siguientes libres), sin rellenar huecos bajos ni saltar a MAX outlier.
        """
        consecutivo_maestro = int(consecutivo_obj.consecutivo or 0)
        if consecutivo_maestro <= 0:
            return None

        numero = consecutivo_maestro + 1
        base_qs = Documento.objects.filter(
            tipo_de_documento=tipo_documento,
            prefijo=prefijo,
        )
        while base_qs.filter(numero_documento=numero).exists():
            numero += 1

        ultimo = numero - 1
        if ultimo > consecutivo_obj.consecutivo:
            consecutivo_obj.consecutivo = ultimo
            consecutivo_obj.save(update_fields=["consecutivo"])

        return numero

    @staticmethod
    @atomic_tenant
    def _calcular_numero_documento_sugerido(
        tipo_documento: TipoDocumento,
        prefijo: str,
        fecha_documento: date,
        user: "AbstractUser | None" = None,
    ) -> int:
        """Calcula el siguiente número bloqueando la fila de consecutivo.

        Con resolución / electrónico: max(consecutivo, MAX usado) + 1. Sin resolución:
        huecos desde 1; si maestro >= MAX usado, MAX + 1 (tabla consecutivos).
        """
        from django.db.models import Max

        bodega = ConsecutivoService._obtener_bodega_por_prefijo(prefijo)
        if not bodega:
            raise ConsecutivoCreateError(
                mensaje=f"No existe bodega con prefijo {prefijo}",
                solucion="Verificar prefijo del documento.",
            )

        # Bloqueo hasta el commit de la transacción (atomic_tenant).
        consecutivo_obj = ConsecutivoService._obtener_consecutivo_objeto(
            tipo_documento, bodega, crear_si_no_existe=True
        )

        max_usado = (
            Documento.objects.filter(
                tipo_de_documento=tipo_documento,
                prefijo=prefijo,
            ).aggregate(m=Max("numero_documento"))["m"]
            or 0
        )

        if ClasesDocumentoConResolucion.requiere_resolucion(tipo_documento):
            return DocumentoService._siguiente_numero_documento_con_resolucion(
                tipo_documento,
                bodega,
                consecutivo_obj,
                max_usado,
                fecha_documento,
            )

        return DocumentoService._siguiente_numero_documento_sin_resolucion(
            tipo_documento, prefijo, consecutivo_obj
        )

    @staticmethod
    def _siguiente_numero_documento_con_resolucion(
        tipo_documento: TipoDocumento,
        bodega,
        consecutivo_obj,
        max_usado: int,
        fecha_documento: date,
    ) -> int:
        numero_documento = DocumentoService._siguiente_numero_segun_tabla_consecutivo(
            tipo_documento, bodega.prefijo, consecutivo_obj
        )
        if numero_documento is None:
            base = int(max_usado)
            numero_documento = base + 1
            if consecutivo_obj.consecutivo < base:
                consecutivo_obj.consecutivo = base
                consecutivo_obj.save(update_fields=["consecutivo"])
        ConsecutivoService._validar_resolucion_facturacion(
            tipo_documento, bodega, numero_documento, fecha_documento
        )
        return numero_documento

    @staticmethod
    def _siguiente_numero_documento_sin_resolucion(
        tipo_documento: TipoDocumento,
        prefijo: str,
        consecutivo_obj,
    ) -> int:
        from django.db.models import Max

        max_usado = (
            Documento.objects.filter(
                tipo_de_documento=tipo_documento,
                prefijo=prefijo,
            ).aggregate(m=Max("numero_documento"))["m"]
            or 0
        )
        consecutivo_maestro = int(consecutivo_obj.consecutivo or 0)
        from ewoa.inventory.services.documento_numero_sin_resolucion import (
            numero_si_maestro_sin_documentos,
        )

        sugerido_maestro = numero_si_maestro_sin_documentos(
            max_usado, consecutivo_maestro
        )
        if sugerido_maestro is not None:
            return sugerido_maestro

        numero_tabla = DocumentoService._siguiente_numero_segun_tabla_consecutivo(
            tipo_documento, prefijo, consecutivo_obj
        )
        if numero_tabla is not None:
            return numero_tabla

        numero_documento = DocumentoService._primer_numero_documento_libre(
            tipo_documento, prefijo
        )
        if numero_documento - 1 > consecutivo_obj.consecutivo:
            consecutivo_obj.consecutivo = numero_documento - 1
            consecutivo_obj.save(update_fields=["consecutivo"])
        return numero_documento

    @staticmethod
    def obtener_numero_documento_sugerido(
        user: "AbstractUser",
        tipo_documento_id: int,
        prefijo: str,
        fecha: Union[str, date],
    ) -> int:
        """
        Siguiente número sugerido para alta de documento (tabla de consecutivos).
        """
        DocumentoService.validate_permissions(user, "create")
        tipo_documento = DocumentoService.validate_tipo_documento(tipo_documento_id)
        DocumentoService.validate_prefijo(prefijo)
        DocumentoService.validate_prefijo_bodega_usuario(user, prefijo, action="create")
        fecha_documento = DocumentoService._parsear_fecha(fecha)
        return DocumentoService._calcular_numero_documento_sugerido(
            tipo_documento, prefijo, fecha_documento, user=user
        )

    @staticmethod
    def _preparar_datos_documento(
        user: "AbstractUser", data: Dict[str, Any], tipo_documento: TipoDocumento
    ) -> Dict[str, Any]:
        numero_documento = data.get("numero_documento")
        documento_sin_numero = not numero_documento

        if documento_sin_numero:
            fecha_documento = DocumentoService._parsear_fecha(data.get("fecha"))
            numero_documento = DocumentoService._calcular_numero_documento_sugerido(
                tipo_documento, data["prefijo"], fecha_documento, user=user
            )
            data["numero_documento"] = DocumentoService._conversion_segura_entero(
                numero_documento, "numero_documento"
            )
            # Marcar que necesita incremento posterior
            data["_requiere_incremento_consecutivo"] = True
        else:
            data["numero_documento"] = DocumentoService._conversion_segura_entero(
                data["numero_documento"], "numero_documento"
            )
            data["_requiere_incremento_consecutivo"] = False

        DocumentoService.validate_unique_documento(
            data["tipo_de_documento"], data["prefijo"], data["numero_documento"]
        )

        data["anulado"] = False
        data["estado_edicion"] = DocumentoService._conversion_segura_entero(
            EstadoEdicionChoices.EN_EDICION, "estado_edicion"
        )
        if data.get("correo_message_id"):
            data["origen"] = DocumentoService._conversion_segura_entero(
                OrigenChoices.EMAIL, "origen"
            )
        elif int(data.get("origen") or 0) == OrigenChoices.IMPORTADO:
            data["origen"] = DocumentoService._conversion_segura_entero(
                OrigenChoices.IMPORTADO, "origen"
            )
            ngi = data.get("numero_grupo_importacion")
            if ngi is not None and ngi != "":
                data["numero_grupo_importacion"] = (
                    DocumentoService._conversion_segura_entero(
                        ngi, "numero_grupo_importacion"
                    )
                )
            else:
                data.pop("numero_grupo_importacion", None)
        else:
            data.pop("numero_grupo_importacion", None)
            data["origen"] = DocumentoService._conversion_segura_entero(
                OrigenChoices.DIGITADO, "origen"
            )
        data["usuario"] = DocumentoService._conversion_segura_entero(user.id, "usuario")

        # Asignar valores predeterminados si faltan campos requeridos
        DocumentoService._asignar_valores_predeterminados(data, tipo_documento)

        modo_detalle = data.get("modo_detalle")
        if modo_detalle in (None, ""):
            data["modo_detalle"] = ModoDetalleDocumentoChoices.PRODUCTO
        else:
            data["modo_detalle"] = DocumentoService._conversion_segura_entero(
                modo_detalle, "modo_detalle"
            )

        if data.get("domicilio_activo") is None:
            data["domicilio_activo"] = False
        if data.get("domicilio_monto") in (None, ""):
            data["domicilio_monto"] = Decimal("0")

        return data

    @staticmethod
    def _asignar_valores_predeterminados(
        data: Dict[str, Any], tipo_documento: TipoDocumento
    ) -> None:
        """
        Asignar valores predeterminados del tipo de documento si faltan campos
        requeridos.
        """
        try:
            valor_pred = TipoDocumentoValorPredeterminado.objects.select_related(
                "tercero", "vendedor", "forma_de_pago"
            ).get(tipo_documento=tipo_documento)
        except TipoDocumentoValorPredeterminado.DoesNotExist:
            valor_pred = None

        if not valor_pred:
            DocumentoService._asignar_operador_crediticio_predeterminado(
                data, tipo_documento
            )
            return

        # Asignar forma de pago predeterminada si se requiere y no está en el request
        if (
            tipo_documento.cab_req_forma_pago == 1
            and not data.get("forma_de_pago")
            and valor_pred.forma_de_pago_id
        ):
            # Verificar que el registro exista
            if FormaDePago.objects.filter(
                id=valor_pred.forma_de_pago_id, activo=True
            ).exists():
                data["forma_de_pago"] = valor_pred.forma_de_pago_id
            else:
                # El registro no existe, limpiar valor predeterminado
                valor_pred.forma_de_pago = None
                valor_pred.save(update_fields=["forma_de_pago"])

        # Asignar tercero predeterminado si se requiere y no está en el request.
        # En documentos originados por correo no se rellena: el proveedor debe
        # confirmarse manualmente o venir de la lectura IA.
        es_origen_correo = (
            bool(data.get("correo_message_id"))
            or int(data.get("origen") or 0) == OrigenChoices.EMAIL
        )
        if (
            tipo_documento.cab_req_tercero == 1
            and not data.get("tercero")
            and valor_pred.tercero_id
            and not es_origen_correo
        ):
            # Verificar que el registro exista
            if Tercero.objects.filter(id=valor_pred.tercero_id, activo=True).exists():
                data["tercero"] = valor_pred.tercero_id
            else:
                # El registro no existe, limpiar valor predeterminado
                valor_pred.tercero = None
                valor_pred.save(update_fields=["tercero"])

        # Asignar vendedor predeterminado si se requiere y no está en el request
        if (
            tipo_documento.cab_req_vendedor == 1
            and not data.get("vendedor")
            and valor_pred.vendedor_id
        ):
            # Verificar que el registro exista
            if Vendedores.objects.filter(
                id=valor_pred.vendedor_id, activo=True
            ).exists():
                data["vendedor"] = valor_pred.vendedor_id
            else:
                # El registro no existe, limpiar valor predeterminado
                valor_pred.vendedor = None
                valor_pred.save(update_fields=["vendedor"])

        DocumentoService._asignar_operador_crediticio_predeterminado(
            data, tipo_documento
        )

    @staticmethod
    def _asignar_operador_crediticio_predeterminado(
        data: Dict[str, Any], tipo_documento: TipoDocumento
    ) -> None:
        """
        Operador crediticio global (config empresa), no del tipo de documento.
        """
        if tipo_documento.cab_req_operador_crediticio <= 0:
            return
        if data.get("operador_crediticio"):
            return
        pred_id = (
            TerceroOperadorCrediticio.objects.filter(
                es_operador_crediticio=True,
                es_operador_crediticio_predeterminado=True,
            )
            .values_list("tercero_id", flat=True)
            .first()
        )
        if pred_id:
            data["operador_crediticio"] = pred_id

    @staticmethod
    def _validar_campos_opcionales(
        data: Dict[str, Any],
        tipo_documento: TipoDocumento,
        *,
        exigir_documento_externo: bool = True,
    ) -> Any:
        direccion_despacho = None

        tercero_id = data.get("tercero")
        if tercero_id:
            DocumentoService.validate_tercero(tercero_id, tipo_documento)

        direccion_despacho_id = data.get("direccion_despacho")
        if direccion_despacho_id:
            direccion_despacho = DocumentoService.validate_direccion_despacho(
                direccion_despacho_id, tipo_documento
            )

        documento_externo = data.get("documento_externo")
        if tercero_id:
            DocumentoService.validate_documento_externo(
                documento_externo,
                tercero_id,
                tipo_documento,
                exigir_obligatorio=exigir_documento_externo,
            )

        forma_pago_id = data.get("forma_de_pago")
        if forma_pago_id:
            DocumentoService.validate_forma_pago(forma_pago_id, tipo_documento)

        vendedor_id = data.get("vendedor")
        if vendedor_id:
            DocumentoService.validate_vendedor(vendedor_id, tipo_documento)

        if tipo_documento.cab_req_operador_crediticio == 0:
            data.pop("operador_crediticio", None)
        operador_id = data.get("operador_crediticio")
        DocumentoService.validate_operador_crediticio(operador_id, tipo_documento)

        return direccion_despacho

    @staticmethod
    def _incrementar_consecutivo(documento: Documento) -> None:
        """Incrementar el consecutivo después de crear exitosamente el documento.

        Se llama solo cuando el documento se creó con consecutivo automático.
        """
        fecha_documento = DocumentoService._parsear_fecha(documento.fecha)

        ConsecutivoService.obtener_siguiente_consecutivo_documento(
            tipo_documento=documento.tipo_de_documento,
            prefijo=documento.prefijo,
            fecha_documento=fecha_documento,
            incrementar=True,  # Ahora sí incrementamos
        )

    @staticmethod
    def _disminuir_consecutivo_si_es_ultimo(documento: Documento) -> None:
        ConsecutivoService.decrementar_consecutivo_si_es_ultimo(
            tipo_documento=documento.tipo_de_documento,
            prefijo=documento.prefijo,
            numero_documento=documento.numero_documento,
        )

    @staticmethod
    def _validar_reglas_negocio_actualizacion(
        data: Dict[str, Any],
        documento_existente: Documento,
        tipo_documento: TipoDocumento,
    ) -> Any:
        fecha_nueva = DocumentoService._parsear_fecha(data["fecha"], is_update=True)
        if (
            fecha_nueva.month != documento_existente.fecha.month
            or fecha_nueva.year != documento_existente.fecha.year
        ):
            raise DocumentoPeriodoError()

        DocumentoService.validate_resolucion_fecha_change(
            documento_existente, fecha_nueva
        )

        direccion_despacho = DocumentoService._validar_campos_opcionales(
            data, tipo_documento
        )

        return direccion_despacho

    @staticmethod
    def _validar_unicidad_actualizacion(
        data: Dict[str, Any], documento_existente: Documento, documento_id: int
    ) -> None:
        if (
            data.get("prefijo") != documento_existente.prefijo
            or data.get("numero_documento") != documento_existente.numero_documento
        ):
            existing_doc = (
                Documento.objects.filter(
                    tipo_de_documento=data["tipo_de_documento"],
                    prefijo=data["prefijo"],
                    numero_documento=data["numero_documento"],
                )
                .exclude(id=documento_id)
                .first()
            )

            if existing_doc:
                raise DocumentoAlreadyExistsError(
                    prefijo=data["prefijo"],
                    numero_documento=data["numero_documento"],
                )

    @staticmethod
    def get_next_numero_documento(
        tipo_documento: TipoDocumento,
        prefijo: str,
        fecha_documento: Optional[date] = None,
    ) -> int:
        """
        Siguiente número con bloqueo de consecutivo (ver ``_calcular_...``).
        """
        fecha = fecha_documento or date.today()
        return DocumentoService._calcular_numero_documento_sugerido(
            tipo_documento, prefijo, fecha
        )

    @staticmethod
    def _parse_offline_order_key(value: Any) -> str | None:
        if value is None:
            return None
        key = str(value).strip()
        if not key:
            return None
        if len(key) > 120:
            raise DocumentoInvalidDataError(
                mensaje="La clave offline del documento es inválida.",
                solucion="Reintente la sincronización para generar un identificador válido.",
                error_code="INV_OFFLINE_ORDER_INVALID",
            )
        if not re.fullmatch(r"[A-Za-z0-9:_-]+", key):
            raise DocumentoInvalidDataError(
                mensaje="La clave offline del documento es inválida.",
                solucion="Reintente la sincronización para generar un identificador válido.",
                error_code="INV_OFFLINE_ORDER_INVALID",
            )
        return key

    @staticmethod
    def _build_offline_order_marker(offline_order_key: str) -> str:
        return f"[INV_OFFLINE_ORDER:{offline_order_key}]"

    @staticmethod
    def _find_documento_by_offline_order_key(
        offline_order_key: str,
    ) -> Optional["Documento"]:
        marker = DocumentoService._build_offline_order_marker(offline_order_key)
        return (
            Documento.objects.select_for_update()
            .filter(observaciones__contains=marker)
            .order_by("-id")
            .first()
        )

    @staticmethod
    def _append_offline_order_marker(observaciones: Any, offline_order_key: str) -> str:
        marker = DocumentoService._build_offline_order_marker(offline_order_key)
        obs = (str(observaciones).strip() if observaciones else "") or ""
        if marker in obs:
            return obs
        return f"{marker} {obs}".strip() if obs else marker

    @staticmethod
    @atomic_tenant
    def crear_documento(
        user: "AbstractUser",
        serializer,
        *,
        contexto_pos: bool = False,
        omitir_validacion_dia_caja: bool = False,
    ) -> Dict[str, Any]:
        try:
            DocumentoService.validate_permissions(user, "create")

            data = serializer.initial_data.copy()
            offline_order_key = DocumentoService._parse_offline_order_key(
                data.pop("offline_order_key", None)
            )
            if offline_order_key:
                existente = DocumentoService._find_documento_by_offline_order_key(
                    offline_order_key
                )
                if existente is not None:
                    serializer_existente = DocumentoSerializer(existente)
                    return {
                        "message": "Documento creado exitosamente",
                        "data": serializer_existente.data,
                    }
                data["observaciones"] = DocumentoService._append_offline_order_marker(
                    data.get("observaciones"), offline_order_key
                )

            DocumentoService.validate_required_fields(data)
            validar_longitud_observaciones_cabecera_documento(data, es_creacion=True)

            tipo_documento = DocumentoService.validate_tipo_documento(
                data["tipo_de_documento"]
            )

            DocumentoService.asegurar_tipo_contabilidad_para_tipo_documento(
                user, tipo_documento
            )

            from ewoa.users.services.usuario_tipo_documento_service import (
                validar_tipo_documento_permitido_para_usuario,
            )

            validar_tipo_documento_permitido_para_usuario(user, tipo_documento.id)

            from ewoa.pos.services.proceso_diario_operacion_service import (
                ProcesoDiarioOperacionService,
            )

            if not omitir_validacion_dia_caja:
                ProcesoDiarioOperacionService.validar_dia_abierto_si_proceso_diario(
                    user, tipo_documento
                )
            DocumentoService.validate_prefijo(data["prefijo"])
            DocumentoService.validate_prefijo_bodega_usuario(
                user, data["prefijo"], action="create"
            )
            DocumentoService.validate_fecha_periodo(data["fecha"])

            direccion_despacho = DocumentoService._validar_campos_opcionales(
                data,
                tipo_documento,
                exigir_documento_externo=not contexto_pos,
            )

            data = DocumentoService._preparar_datos_documento(
                user, data, tipo_documento
            )

            # Guardar si requiere incremento de consecutivo
            requiere_incremento = data.pop("_requiere_incremento_consecutivo", False)

            # Extraer info_electronica antes de crear el serializer interno
            info_electronica = data.pop("info_electronica", None)

            if direccion_despacho:
                data["despacho_direccion"] = direccion_despacho.direccion
                data["despacho_ciudad"] = direccion_despacho.ciudad_id

            serializer = DocumentoSerializer(data=data)
            serializer.is_valid(raise_exception=True)
            db_alias = resolve_tenant_db_alias(user)
            savepoint_id = transaction.savepoint(using=db_alias)
            try:
                documento = serializer.save()
                transaction.savepoint_commit(savepoint_id, using=db_alias)
            except IntegrityError as exc:
                transaction.savepoint_rollback(savepoint_id, using=db_alias)
                pgcode = getattr(getattr(exc, "__cause__", None), "pgcode", None)
                is_unique = pgcode == "23505" or "unique" in str(exc).lower()
                if not is_unique:
                    raise DocumentoCreateError(
                        mensaje=str(exc),
                        solucion=(
                            "Verifique datos del documento. Si el error menciona "
                            "domicilio, aplique migraciones del tenant (0096+)."
                        ),
                    ) from exc
                # Carrera residual en unique (tipo, prefijo, número).
                if requiere_incremento:
                    data["numero_documento"] = (
                        DocumentoService._calcular_numero_documento_sugerido(
                            tipo_documento,
                            data["prefijo"],
                            DocumentoService._parsear_fecha(data.get("fecha")),
                            user=user,
                        )
                    )
                    DocumentoService.validate_unique_documento(
                        data["tipo_de_documento"],
                        data["prefijo"],
                        data["numero_documento"],
                    )
                    serializer = DocumentoSerializer(data=data)
                    serializer.is_valid(raise_exception=True)
                    try:
                        documento = serializer.save()
                    except IntegrityError:
                        raise DocumentoAlreadyExistsError(
                            prefijo=data["prefijo"],
                            numero_documento=data["numero_documento"],
                        ) from exc
                else:
                    raise DocumentoAlreadyExistsError(
                        prefijo=data["prefijo"],
                        numero_documento=data["numero_documento"],
                    ) from exc

            from ewoa.pos.utils.fecha_operativa import asignar_fecha_cierre_pos_si_falta

            documento = Documento.objects.select_related(
                "tipo_de_documento", "factura_origen"
            ).get(pk=documento.pk)
            DocumentoService._sincronizar_domicilio_en_total_creacion(documento)
            DocumentoService._validar_factura_origen_compatible(documento)
            asignar_fecha_cierre_pos_si_falta(documento, user=user)

            try:
                DocumentoService._asignar_resolucion(documento)
            except DocumentoNoResolucionError:
                # transaction.atomic revertirá automáticamente la creación del documento
                raise

            if requiere_incremento:
                try:
                    DocumentoService._incrementar_consecutivo(documento)
                except Exception as exc:
                    # transaction.atomic revertirá automáticamente la creación del documento
                    raise DocumentoCreateError(
                        mensaje=f"Error al asignar consecutivo: {str(exc)}",
                        solucion="Verificar configuración de consecutivos. Contactar al administrador.",
                    ) from exc

            # Registrar documento electrónico si aplica (no importación masiva)
            if (
                documento.es_documento_electronico()
                and documento.origen != OrigenChoices.IMPORTADO
            ):
                try:
                    DocumentoService._registrar_documento_electronico(
                        documento, info_electronica
                    )
                except (
                    TipoOperacionDianRequiredError,
                    MotivoNotaDianRequiredError,
                    DocumentoInvalidDataError,
                ):
                    # transaction.atomic revertirá automáticamente la creación del documento
                    raise

            serializer = DocumentoSerializer(documento)
            response_data = serializer.data

            return {"message": "Documento creado exitosamente", "data": response_data}

        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoAlreadyExistsError,
            DocumentoCreateError,
            DocumentoNoResolucionError,
            DocumentoPeriodoError,
            ConsecutivoNoExisteError,
            ConsecutivoFueraDeRangoError,
            ConsecutivoResolucionVencidaError,
            ConsecutivoCreateError,
            PeriodoClosedError,
            FormaPagoNotFoundError,
            FormaPagoInactiveError,
            VendedorNotFoundError,
            VendedorInactiveError,
            TerceroNotFoundError,
            TerceroInactiveError,
            TipoDocumentoInactiveError,
            TipoOperacionDianRequiredError,
            MotivoNotaDianRequiredError,
            TipoOperacionDianNotFoundError,
            MotivoNotaDianNotFoundError,
            DocumentoInvalidDataError,
            DocumentoPrefijoBodegaError,
        ):
            raise
        except Exception as e:
            from django.db.transaction import TransactionManagementError

            if isinstance(e, TransactionManagementError):
                raise DocumentoCreateError(
                    mensaje="No se pudo completar el registro del documento.",
                    solucion=(
                        "Reintente la operación. Si persiste, contacte a soporte."
                    ),
                ) from e
            raise DocumentoCreateError(
                mensaje=str(e),
                solucion="Verificar documento no se haya eliminado. Recargar datos.",
            ) from e

    @staticmethod
    @atomic_tenant
    def update_documento(
        user: "AbstractUser", documento_id: int, serializer
    ) -> Dict[str, Any]:
        try:
            DocumentoService.validate_permissions(user, "update")

            try:
                documento_existente = (
                    Documento.objects.select_for_update()
                    .select_related("tipo_de_documento")
                    .get(id=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            DocumentoService.validate_prefijo_bodega_usuario(
                user, documento_existente.prefijo, action="update"
            )

            DocumentoService._validar_documento_no_interfazado_cxc(
                documento_existente, "modificar"
            )

            if not documento_existente.en_estado_edicion():
                raise DocumentoUpdateError(
                    mensaje="El documento no está en estado de edición.",
                    solucion="Solo se pueden modificar documentos en estado de edición.",
                )

            from ewoa.pos.services.proceso_diario_operacion_service import (
                ProcesoDiarioOperacionService,
            )

            ProcesoDiarioOperacionService.validar_dia_abierto_si_proceso_diario(
                user, documento_existente.tipo_de_documento
            )

            data = serializer.initial_data.copy()

            # Si tipo_de_documento no está en el request, usar el del documento existente
            if "tipo_de_documento" not in data:
                data["tipo_de_documento"] = documento_existente.tipo_de_documento_id

            DocumentoService.validate_required_fields_update(data)
            validar_longitud_observaciones_cabecera_documento(data)

            if (
                DocumentoService._conversion_segura_entero(
                    data.get("tipo_de_documento", 0), "tipo_de_documento"
                )
                != documento_existente.tipo_de_documento_id
            ):
                raise DocumentoUpdateError(
                    mensaje="El tipo de documento no puede ser modificado.",
                    solucion="El tipo de documento debe permanecer igual.",
                )

            tipo_documento = DocumentoService.validate_tipo_documento(
                data["tipo_de_documento"]
            )
            DocumentoService.validate_prefijo(data["prefijo"], is_update=True)
            DocumentoService.validate_prefijo_bodega_usuario(
                user, data["prefijo"], action="update"
            )
            DocumentoService.validate_fecha_periodo(data["fecha"], is_update=True)

            fecha_nueva = DocumentoService._parsear_fecha(data["fecha"], is_update=True)
            if (
                fecha_nueva.month != documento_existente.fecha.month
                or fecha_nueva.year != documento_existente.fecha.year
            ):
                raise DocumentoPeriodoError()

            DocumentoService.validate_resolucion_fecha_change(
                documento_existente, fecha_nueva
            )

            tercero_id = data.get("tercero")
            DocumentoService.validate_tercero(tercero_id, tipo_documento)

            direccion_despacho_id = data.get("direccion_despacho")
            direccion_despacho = None
            if direccion_despacho_id:
                direccion_despacho = DocumentoService.validate_direccion_despacho(
                    direccion_despacho_id, tipo_documento
                )
            elif tipo_documento.cab_req_dir_despacho == 1:
                # Validar que direccion_despacho sea requerido según el tipo de documento
                raise DocumentoRequiredFieldError(campo="direccion_despacho")

            documento_externo = data.get("documento_externo")
            if tercero_id:
                DocumentoService.validate_documento_externo(
                    documento_externo,
                    tercero_id,
                    tipo_documento,
                    exclude_id=documento_id,
                )

            forma_pago_id = data.get("forma_de_pago")
            DocumentoService.validate_forma_pago(forma_pago_id, tipo_documento)

            vendedor_id = data.get("vendedor")
            DocumentoService.validate_vendedor(vendedor_id, tipo_documento)

            if tipo_documento.cab_req_operador_crediticio == 0:
                data.pop("operador_crediticio", None)
            operador_op_id = data.get("operador_crediticio")
            DocumentoService.validate_operador_crediticio(
                operador_op_id, tipo_documento
            )

            if (
                data.get("prefijo") != documento_existente.prefijo
                or data.get("numero_documento") != documento_existente.numero_documento
            ):
                existing_doc = (
                    Documento.objects.filter(
                        tipo_de_documento=data["tipo_de_documento"],
                        prefijo=data["prefijo"],
                        numero_documento=data["numero_documento"],
                    )
                    .exclude(id=documento_id)
                    .first()
                )

                if existing_doc:
                    raise DocumentoAlreadyExistsError(
                        prefijo=data["prefijo"],
                        numero_documento=data["numero_documento"],
                    )

            if data.get("numero_documento"):
                data["numero_documento"] = DocumentoService._conversion_segura_entero(
                    data["numero_documento"], "numero_documento"
                )

            # Extraer info_electronica antes de crear el serializer interno
            info_electronica = data.pop("info_electronica", None)

            if direccion_despacho:
                data["despacho_direccion"] = direccion_despacho.direccion
                data["despacho_ciudad"] = direccion_despacho.ciudad_id

            serializer = DocumentoSerializer(documento_existente, data=data)
            if not serializer.is_valid():
                # Capturar errores de validación del serializer
                errors_list = []
                for field, error_messages in serializer.errors.items():
                    for error_message in error_messages:
                        errors_list.append(
                            {
                                "code": "DOCINV_007",
                                "message": f"Error en el campo '{field}': {str(error_message)}",
                                "solution": "Verifique los datos proporcionados e intente nuevamente",
                                "field": field,
                            }
                        )

                raise DocumentoUpdateError(
                    mensaje="Error de validación en los datos del documento",
                    solucion="Verifique los campos indicados y corrija los errores",
                    detail={
                        "message": "Error al actualizar documento",
                        "errors": errors_list,
                    },
                )

            documento = serializer.save()
            documento = Documento.objects.select_related(
                "tipo_de_documento",
                "factura_origen",
                "factura_origen__tipo_de_documento",
            ).get(pk=documento.pk)
            DocumentoService._validar_factura_origen_compatible(documento)

            from ewoa.pos.utils.fecha_operativa import asignar_fecha_cierre_pos_si_falta

            asignar_fecha_cierre_pos_si_falta(documento, user=user)

            # Actualizar información electrónica si aplica
            if documento.es_documento_electronico():
                if info_electronica:
                    try:
                        DocumentoService._actualizar_documento_electronico(
                            documento, info_electronica
                        )
                    except (
                        TipoOperacionDianRequiredError,
                        MotivoNotaDianRequiredError,
                        DocumentoInvalidDataError,
                    ):
                        raise

            serializer = DocumentoSerializer(documento)
            response_data = serializer.data

            return {
                "message": "Documento modificado exitosamente",
                "data": response_data,
            }

        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoAlreadyExistsError,
            DocumentoUpdateError,
            DocumentoNotFoundError,
            DocumentoNoResolucionError,
            DocumentoInterfazCxcBloqueaMutacionError,
            DocumentoInterfazCxpBloqueaMutacionError,
            DocumentoInvalidDataError,
            DocumentoPeriodoError,
            PeriodoClosedError,
            FormaPagoNotFoundError,
            FormaPagoInactiveError,
            VendedorNotFoundError,
            VendedorInactiveError,
            TerceroNotFoundError,
            TerceroInactiveError,
            TipoDocumentoInactiveError,
            TipoOperacionDianRequiredError,
            MotivoNotaDianRequiredError,
            TipoOperacionDianNotFoundError,
            MotivoNotaDianNotFoundError,
            DocumentoCreateError,
            DocumentoNotEditableError,
            DocumentoAnuladoError,
        ):
            raise
        except DRFValidationError as e:
            # Capturar errores de validación de DRF
            errors_list = []
            if hasattr(e, "detail") and isinstance(e.detail, dict):
                for field, error_messages in e.detail.items():
                    if isinstance(error_messages, list):
                        for error_message in error_messages:
                            errors_list.append(
                                {
                                    "code": "DOCINV_007",
                                    "message": f"Error en el campo '{field}': {str(error_message)}",
                                    "solution": "Verifique los datos proporcionados e intente nuevamente",
                                    "field": field,
                                }
                            )
                    else:
                        errors_list.append(
                            {
                                "code": "DOCINV_007",
                                "message": f"Error en el campo '{field}': {str(error_messages)}",
                                "solution": "Verifique los datos proporcionados e intente nuevamente",
                                "field": field,
                            }
                        )
            else:
                errors_list.append(
                    {
                        "code": "DOCINV_007",
                        "message": str(e.detail) if hasattr(e, "detail") else str(e),
                        "solution": "Verifique los datos proporcionados e intente nuevamente",
                        "field": None,
                    }
                )

            raise DocumentoUpdateError(
                mensaje="Error de validación en los datos del documento",
                solucion="Verifique los campos indicados y corrija los errores",
                detail={
                    "message": "Error al actualizar documento",
                    "errors": errors_list,
                },
            )
        except ValidationError as e:
            # Capturar errores de validación de Django
            errors_list = []
            if hasattr(e, "error_dict"):
                for field, error_messages in e.error_dict.items():
                    for error_message in error_messages:
                        errors_list.append(
                            {
                                "code": "DOCINV_007",
                                "message": f"Error en el campo '{field}': {str(error_message)}",
                                "solution": "Verifique los datos proporcionados e intente nuevamente",
                                "field": field,
                            }
                        )
            else:
                errors_list.append(
                    {
                        "code": "DOCINV_007",
                        "message": str(e),
                        "solution": "Verifique los datos proporcionados e intente nuevamente",
                        "field": None,
                    }
                )

            raise DocumentoUpdateError(
                mensaje="Error de validación en los datos del documento",
                solucion="Verifique los campos indicados y corrija los errores",
                detail={
                    "message": "Error al actualizar documento",
                    "errors": errors_list,
                },
            )
        except Exception as e:
            import logging
            import traceback

            logger = logging.getLogger(__name__)
            error_trace = traceback.format_exc()
            error_type = type(e).__name__
            error_message = str(e)

            logger.error(
                f"[update_documento] Error inesperado al actualizar documento ID {documento_id}: "
                f"{error_type} - {error_message}\n{error_trace}"
            )

            DocumentoService._raise_update_error_desde_exc(e)

    @staticmethod
    def _limpiar_datos_restringidos_al_eliminar(documento: Documento) -> None:
        """
        Elimina registros con FK RESTRICT que impedirían borrar el documento.
        """
        DocumentoPago.objects.filter(documento=documento).delete()
        DocumentoElectronicoLogs.objects.filter(documento=documento).delete()
        from ewoa.pos_qr.models.qr_pago_wompi import QrPagoWompi

        QrPagoWompi.objects.filter(documento=documento).delete()

    @staticmethod
    @atomic_tenant
    def delete_documento(user: "AbstractUser", documento_id: int) -> Dict[str, Any]:
        try:
            DocumentoService.validate_permissions(user, "delete")

            try:
                documento = (
                    Documento.objects.select_for_update()
                    .select_related("tipo_de_documento")
                    .get(id=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            DocumentoService.validate_prefijo_bodega_usuario(
                user, documento.prefijo, action="delete"
            )

            DocumentoService._validar_documento_eliminable(
                documento, "eliminar", user=user
            )

            serializer = DocumentoSerializer(documento)
            response_data = [serializer.data]

            # Liberar cantidades en orígenes antes de borrar (RN-016)
            from ewoa.inventory.services.documento_generacion_service import (
                DocumentoGeneracionService,
            )

            DocumentoGeneracionService.validar_origen_sin_relaciones_activas(
                documento_id=documento.id
            )
            DocumentoGeneracionService.liberar_relaciones_de_documento_destino(
                documento.id
            )

            # Procesar eliminación relacionada con kits
            # Si es documento origen, eliminar items de consumo
            if documento.documento_consumo_kit:
                DocumentoKitService.eliminar_items_consumo_al_eliminar_documento_origen(
                    documento
                )

            # Si es documento de consumo, remover referencia en documento origen
            if documento.documento_origen:
                DocumentoKitService.remover_referencia_al_eliminar_documento_consumo(
                    documento
                )

            # Revertir inventario (mismo criterio que anular) antes del DELETE físico.
            DocumentoService._reversar_saldos_inventario_al_anular(documento)

            ReversionInterfazContabilidadService.revertir_inventario_al_eliminar(
                user,
                documento,
            )

            DocumentoService._limpiar_datos_restringidos_al_eliminar(documento)

            documento.delete()

            DocumentoService._disminuir_consecutivo_si_es_ultimo(documento)

            return {
                "message": "Documento eliminado exitosamente",
                "data": response_data,
            }

        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInUseError,
            DocumentoDeleteError,
            DocumentoInterfazCxcBloqueaMutacionError,
            DocumentoInterfazCxpBloqueaMutacionError,
            DocumentoPeriodoCerradoError,
            DocumentoTipoDocumentoInactivoError,
            DocumentoEstadoEdicionCerradaError,
            DocumentoAnuladoError,
            DocumentoEnviadoDianError,
            DocumentoGeneracionError,
        ):
            raise
        except Exception as e:
            raise DocumentoDeleteError(
                mensaje=str(e),
                solucion="Verificar documento no se haya eliminado. Recargar datos.",
            )

    @staticmethod
    def _eliminar_cartera_asociada_al_documento(documento: Documento) -> None:
        from ewoa.cxc.models.documento_saldo import DocumentoCxc, SaldoCxc
        from ewoa.cxp.models.documento_saldo import DocumentoCxp, SaldoCxp

        SaldoCxc.objects.filter(documento=documento).delete()
        DocumentoCxc.objects.filter(documento=documento).delete()
        SaldoCxp.objects.filter(documento=documento).delete()
        DocumentoCxp.objects.filter(documento=documento).delete()

    @staticmethod
    @atomic_tenant_from_context
    def delete_documento_en_limpieza(documento_id: int) -> None:
        """Eliminación física para limpieza de implementación (admin).

        Usa el alias tenant del contexto (no user.empresa_id). Omite permisos, período
        cerrado, interfaz CxC/CxP, ERP Pyme y prefijo de bodega.
        """
        try:
            documento = (
                Documento.objects.select_for_update()
                .select_related("tipo_de_documento")
                .get(id=documento_id)
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        from ewoa.inventory.services.documento_generacion_service import (
            DocumentoGeneracionService,
        )

        DocumentoGeneracionService.validar_origen_sin_relaciones_activas(
            documento_id=documento.id
        )
        DocumentoGeneracionService.liberar_relaciones_de_documento_destino(documento.id)

        if documento.documento_consumo_kit:
            DocumentoKitService.eliminar_items_consumo_al_eliminar_documento_origen(
                documento
            )
        if documento.documento_origen:
            DocumentoKitService.remover_referencia_al_eliminar_documento_consumo(
                documento
            )

        DocumentoService._eliminar_cartera_asociada_al_documento(documento)
        DocumentoService._reversar_saldos_inventario_al_anular(documento)
        DocumentoService._limpiar_datos_restringidos_al_eliminar(documento)
        documento.delete()
        DocumentoService._disminuir_consecutivo_si_es_ultimo(documento)

    @staticmethod
    def get_documento_by_id(user: "AbstractUser", documento_id: int) -> Dict[str, Any]:
        try:
            DocumentoService.validate_permissions(user, "read")

            try:
                documento = Documento.objects.select_related(
                    "tipo_de_documento",
                    "tercero",
                    "direccion_despacho",
                    "despacho_ciudad",
                    "forma_de_pago",
                    "vendedor",
                    "usuario",
                ).get(id=documento_id)
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            DocumentoService.validate_prefijo_bodega_usuario(
                user, documento.prefijo, action="read"
            )

            serializer = DocumentoReadSerializer(documento)
            return {
                "message": "Documento obtenido exitosamente",
                "data": serializer.data,
            }

        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoPrefijoBodegaError,
        ):
            raise
        except Exception as e:
            raise DocumentoInvalidDataError(
                mensaje=str(e),
                solucion="Verificar documento no se haya eliminado. Recargar datos.",
            )

    @staticmethod
    def delete_all(request):

        try:
            result = DeleteAllService.delete_all_safe(
                model_class=Documento,
                user=request.user,
                permission_name="inventory.delete_documento",
                model_name_plural="documentos",
                request=request,
            )

            return result
        except Exception as e:
            raise DocumentoDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya documentos en uso e intente nuevamente",
            )

    @staticmethod
    @atomic_tenant
    def duplicar_documento(
        user: "AbstractUser", documento_id: int, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        try:
            DocumentoService.validate_permissions(user, "create")

            try:
                documento_origen = (
                    Documento.objects.select_for_update()
                    .select_related("tipo_de_documento")
                    .prefetch_related("documentos_items__producto")
                    .get(id=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            DocumentoService._validar_documento_para_duplicar(documento_origen)

            DocumentoService._validar_datos_duplicacion(data, documento_origen)

            nuevo_documento_data = DocumentoService._preparar_datos_duplicacion(
                data, documento_origen
            )

            nuevo_documento = Documento.objects.create(**nuevo_documento_data)
            nuevo_documento = Documento.objects.select_related(
                "tipo_de_documento", "factura_origen"
            ).get(pk=nuevo_documento.pk)

            from ewoa.pos.utils.fecha_operativa import asignar_fecha_cierre_pos_si_falta

            asignar_fecha_cierre_pos_si_falta(nuevo_documento, user=user)

            DocumentoItemService.copy_document_items(documento_origen, nuevo_documento)

            serializer = DocumentoSerializer(nuevo_documento)

            return {
                "message": f"Documento duplicado exitosamente con el numero de documento {nuevo_documento.numero_documento}",
                "data": serializer.data,
            }

        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoNotEditableError,
            DocumentoAnuladoError,
            DocumentoAlreadyExistsError,
        ):
            raise
        except Exception as exc:
            raise DocumentoCreateError(
                mensaje=str(exc),
                solucion="Verificar datos del documento. Recargar datos.",
            ) from exc

    @staticmethod
    def _validar_documento_para_duplicar(documento: Documento) -> None:
        if not documento.tipo_de_documento.activo:
            raise DocumentoNotEditableError()

        if documento.esta_anulado():
            raise DocumentoAnuladoError()

        for item in documento.documentos_items.all():
            if not item.producto.activo:
                raise DocumentoCreateError(
                    mensaje=f"El producto {item.producto.descripcion} no está activo"
                )

    @staticmethod
    def _validar_datos_duplicacion(
        data: Dict[str, Any], documento_origen: Documento
    ) -> None:
        # Validar fecha y período
        fecha_a_validar = data.get("fecha", documento_origen.fecha)
        if isinstance(fecha_a_validar, str):
            fecha_a_validar = DocumentoService._parsear_fecha(fecha_a_validar)

        try:
            periodo = Periodo.objects.get(
                anio=fecha_a_validar.year, mes=fecha_a_validar.month
            )
            if periodo.estado != EstadoPeriodoChoices.ABIERTO:
                raise DocumentoPeriodoCerradoError(
                    anio=fecha_a_validar.year,
                    mes=fecha_a_validar.month,
                    accion="duplicar",
                )
        except Periodo.DoesNotExist:
            raise DocumentoPeriodoCerradoError(
                anio=fecha_a_validar.year, mes=fecha_a_validar.month, accion="duplicar"
            )

        # Validar tercero
        tercero_id = data.get("tercero")
        if tercero_id is None:
            tercero_id = (
                documento_origen.tercero_id if documento_origen.tercero else None
            )

        if tercero_id:
            try:
                tercero = Tercero.objects.get(id=tercero_id)
                if not tercero.activo:
                    raise TerceroInactiveError(tercero_id=tercero_id)
            except Tercero.DoesNotExist:
                raise TerceroNotFoundError(identificacion=str(tercero_id))

        # Validar forma_de_pago si se proporciona
        forma_pago_id = data.get("forma_de_pago")
        if forma_pago_id:
            try:
                forma_pago = FormaDePago.objects.get(id=forma_pago_id)
                if not forma_pago.activo:
                    raise FormaPagoInactiveError(forma_pago_id=forma_pago_id)
            except FormaDePago.DoesNotExist:
                raise FormaPagoNotFoundError(forma_pago_id=forma_pago_id)

        # Validar vendedor si se proporciona
        vendedor_id = data.get("vendedor")
        if vendedor_id:
            try:
                vendedor = Vendedores.objects.get(id=vendedor_id)
                if not vendedor.activo:
                    raise VendedorInactiveError(vendedor_id=vendedor_id)
            except Vendedores.DoesNotExist:
                raise VendedorNotFoundError(vendedor_id=vendedor_id)

        # Prefijo a usar: el enviado en data o el del documento origen
        prefijo_a_usar = data.get("prefijo")
        if prefijo_a_usar is not None and prefijo_a_usar != "":
            prefijo_a_usar = str(prefijo_a_usar).strip()
            DocumentoService.validate_prefijo(prefijo_a_usar)
        else:
            prefijo_a_usar = documento_origen.prefijo

        # Validar unicidad de prefijo + numero_documento
        if data.get("numero_documento"):
            numero_documento = data["numero_documento"]
            if Documento.objects.filter(
                tipo_de_documento=documento_origen.tipo_de_documento,
                prefijo=prefijo_a_usar,
                numero_documento=numero_documento,
            ).exists():
                raise DocumentoAlreadyExistsError(
                    prefijo=prefijo_a_usar, numero_documento=numero_documento
                )

        # Validar unicidad de documento_externo + tercero (para clases de compra)
        documento_externo = data.get(
            "documento_externo", documento_origen.documento_externo
        )
        tercero_final_id = tercero_id or documento_origen.tercero_id

        if documento_externo and tercero_final_id:
            clases_compra = TipoDocumentoConstants.get_clases_compra()
            if documento_origen.tipo_de_documento.clase_documento in clases_compra:
                if Documento.objects.filter(
                    tipo_de_documento=documento_origen.tipo_de_documento,
                    tercero_id=tercero_final_id,
                    documento_externo=documento_externo,
                ).exists():
                    raise DocumentoAlreadyExistsError(
                        tercero=Tercero.objects.get(id=tercero_final_id).nombre_1
                        or "Tercero",
                        documento_externo=documento_externo,
                    )

    @staticmethod
    def _preparar_datos_duplicacion(
        data: Dict[str, Any], documento_origen: Documento
    ) -> Dict[str, Any]:
        # Procesar fecha
        fecha = data.get("fecha", documento_origen.fecha)
        if isinstance(fecha, str):
            fecha = DocumentoService._parsear_fecha(fecha)

        prefijo_final = data.get("prefijo")
        if prefijo_final is not None and str(prefijo_final).strip():
            prefijo_final = str(prefijo_final).strip()
        else:
            prefijo_final = documento_origen.prefijo

        nuevo_data = {
            "tipo_de_documento": documento_origen.tipo_de_documento,
            "prefijo": prefijo_final,
            "fecha": fecha,
            "documento_externo": data.get(
                "documento_externo", documento_origen.documento_externo
            ),
            "tercero_id": data.get("tercero", documento_origen.tercero_id),
            "direccion_despacho": documento_origen.direccion_despacho,
            "forma_de_pago_id": data.get(
                "forma_de_pago", documento_origen.forma_de_pago_id
            ),
            "vendedor_id": data.get("vendedor", documento_origen.vendedor_id),
            "orden_de_compra": documento_origen.orden_de_compra,
            "observaciones": data.get("observaciones", documento_origen.observaciones),
            "estado_edicion": EstadoEdicion.EN_EDICION,
            "anulado": False,
            "origen": Origen.DIGITADO,
            "usuario": documento_origen.usuario,
        }

        if data.get("numero_documento"):
            nuevo_data["numero_documento"] = data["numero_documento"]
        else:
            fecha_num = DocumentoService._parsear_fecha(fecha)
            nuevo_data["numero_documento"] = DocumentoService.get_next_numero_documento(
                tipo_documento=documento_origen.tipo_de_documento,
                prefijo=prefijo_final,
                fecha_documento=fecha_num,
            )

        return nuevo_data

    @staticmethod
    @atomic_tenant
    def anular_documento(user: "AbstractUser", documento_id: int) -> Dict[str, Any]:

        try:
            DocumentoService.validate_permissions(user, "delete")

            try:
                documento = (
                    Documento.objects.select_for_update()
                    .select_related("tipo_de_documento")
                    .get(id=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            DocumentoService._validar_documento_para_anular(documento)

            # Liberar cantidades procesadas en documentos origen (RN-015)
            from ewoa.inventory.services.documento_generacion_service import (
                DocumentoGeneracionService,
            )

            DocumentoGeneracionService.validar_origen_sin_relaciones_activas(
                documento_id=documento.id
            )
            DocumentoGeneracionService.liberar_relaciones_de_documento_destino(
                documento.id
            )

            DocumentoService._reversar_saldos_inventario_al_anular(documento)

            from ewoa.inventory.services.separado_documento_service import (
                SeparadoDocumentoService,
            )

            SeparadoDocumentoService.marcar_cancelado_por_anulacion(documento)

            documento.anulado = True
            documento.save(update_fields=["anulado", "updated_at"])

            ReversionInterfazContabilidadService.encolar_si_aplica(
                user,
                origen=ORIGEN_INVENTORY,
                referencia_id=documento.id,
            )

            serializer = DocumentoReadSerializer(documento)
            return {
                "message": "Documento anulado exitosamente",
                "data": [serializer.data],
            }

        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            DocumentoElectronicoNoAnulableError,
            PeriodoClosedError,
            DocumentoInterfazCxcBloqueaMutacionError,
            DocumentoInterfazCxpBloqueaMutacionError,
            DocumentoGeneracionError,
            DocumentoUpdateError,
        ):
            raise
        except Exception as exc:
            DocumentoService._raise_update_error_desde_exc(exc)

    @staticmethod
    def _reversar_saldos_inventario_al_anular(documento: Documento) -> None:
        """
        Elimina los ítems del documento antes de marcarlo anulado para que el trigger
        ``trg_inm_documento_item_saldos`` revierta los movimientos de inventario.
        Debe ejecutarse mientras ``anulado`` sigue siendo False.
        """
        tipo = documento.tipo_de_documento
        if not tipo.afecta_inventario:
            return

        items = list(
            DocumentoItem.objects.filter(documento_id=documento.id)
            .select_related("producto")
            .order_by("-numero_item")
        )
        if not items:
            return

        for item in items:
            DocumentoKitService.procesar_consumo_kit_al_eliminar_item(item)
            SaldoProductoLog.objects.filter(documento_item_id=item.id).update(
                documento_item=None
            )
            item.delete()

        DocumentoItemService._actualizar_totales_documento(documento.id)

    @staticmethod
    def mensaje_bloqueo_anulacion(
        documento: Documento,
        user: "AbstractUser | None" = None,
        *,
        periodo_abierto_cache: Optional[Dict[Tuple[int, int], bool]] = None,
    ) -> Optional[str]:
        """Retorna el motivo por el que no se puede anular, o None si está permitido.

        Mismas reglas que ``_validar_documento_para_anular`` más permiso
        ``inventory.delete_documento`` (anular exige el mismo permiso que eliminar).
        """
        if user is not None and getattr(user, "is_authenticated", False):
            if not user.has_perm("inventory.delete_documento"):
                return "No tiene permiso para anular documentos."

        if documento.esta_anulado():
            return "El documento ya está anulado."

        if documento.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO:
            return "No se puede anular: está interfazado con cuentas por cobrar."

        if documento.estado_interfaz_cxp == EstadoInterfazCxpChoices.INTERFAZADO:
            return "No se puede anular: está interfazado con cuentas por pagar."

        if documento.es_documento_electronico():
            return "No se puede anular un documento electrónico."

        if not documento.tipo_de_documento.activo:
            return "El tipo de documento no está activo."

        anio = documento.fecha.year
        mes = documento.fecha.month
        if periodo_abierto_cache is not None:
            clave = (anio, mes)
            if clave not in periodo_abierto_cache:
                periodo_abierto_cache[clave] = periodo_esta_abierto(anio, mes)
            if not periodo_abierto_cache[clave]:
                return "El periodo contable del documento está cerrado."
        elif not periodo_esta_abierto(anio, mes):
            return "El periodo contable del documento está cerrado."

        return None

    @staticmethod
    def _validar_documento_para_anular(documento: Documento) -> None:
        if documento.esta_anulado():
            raise DocumentoAnuladoError()

        DocumentoService._validar_documento_no_interfazado_cxc(documento, "anular")
        DocumentoService._validar_documento_no_interfazado_cxp(documento, "anular")
        DocumentoService._validar_documento_no_enviado_erp_pyme(documento, "anular")

        if documento.es_documento_electronico():
            raise DocumentoElectronicoNoAnulableError()

        if not documento.tipo_de_documento.activo:
            raise DocumentoNotEditableError()

        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise PeriodoClosedError()

    @staticmethod
    def _requiere_resolucion(tipo_documento: TipoDocumento) -> bool:
        return ClasesDocumentoConResolucion.requiere_resolucion(tipo_documento)

    @staticmethod
    def _asignar_resolucion(documento: Documento) -> None:

        if not DocumentoService._requiere_resolucion(documento.tipo_de_documento):
            return

        try:
            bodega = Bodega.objects.get(prefijo=documento.prefijo, activo=True)
        except Bodega.DoesNotExist:
            raise DocumentoNoResolucionError()

        resoluciones = Resolucion.objects.filter(
            tipo_documento=documento.tipo_de_documento,
            bodega=bodega,
            factura_inicial__lte=documento.numero_documento,
            factura_final__gte=documento.numero_documento,
            fecha_expedicion__lte=documento.fecha,
        ).select_related("tipo_documento", "bodega")

        resolucion_valida = None
        for resolucion in resoluciones:
            # Verificar vigencia usando la propiedad del modelo
            if documento.fecha <= resolucion.fecha_fin_vigencia:
                resolucion_valida = resolucion
                break

        if not resolucion_valida:
            raise DocumentoNoResolucionError()

        DocumentoResoluciones.objects.get_or_create(
            documento=documento, resolucion=resolucion_valida
        )

    @staticmethod
    def asignar_resolucion_si_falta(documento: Documento) -> bool:
        """
        Asigna resolución DIAN si el tipo la exige y el documento no tiene fila en
        inm_documento_resolución.
        """
        if not DocumentoService._requiere_resolucion(documento.tipo_de_documento):
            return False
        if documento.documentos_resoluciones.exists():
            return False
        DocumentoService._asignar_resolucion(documento)
        return True

    @staticmethod
    def reparar_resoluciones_sin_asignar() -> int:
        """Repara documentos electrónicos con resolución pendiente (p.

        ej. división POS).
        """
        pendientes = (
            Documento.objects.filter(
                tipo_de_documento__es_documento_electronico=True,
            )
            .exclude(
                pk__in=DocumentoResoluciones.objects.values("documento_id"),
            )
            .select_related("tipo_de_documento")
        )
        reparados = 0
        for documento in pendientes:
            try:
                if DocumentoService.asignar_resolucion_si_falta(documento):
                    reparados += 1
            except DocumentoNoResolucionError:
                continue
        return reparados

    @staticmethod
    def _quitar_bolsas_del_total_documento(documento: Documento) -> None:
        """Invierte el efecto de registrar_bolsas en tot_gran_total (p.

        ej. revertir pago).
        """
        old_valor_bolsas = Decimal(str(documento.valor_total_bolsas or 0))
        if old_valor_bolsas > 0:
            documento.tot_gran_total = (
                Decimal(str(documento.tot_gran_total or 0)) - old_valor_bolsas
            )
        documento.cantidad_de_bolsas = 0
        documento.valor_unitario_bolsa = 0
        documento.valor_total_bolsas = 0

    @staticmethod
    def _quitar_flete_del_total_documento(documento: Documento) -> None:
        """
        Invierte el efecto de registrar_flete en tot_gran_total.
        """
        old_valor = Decimal(str(documento.valor_flete or 0))
        if old_valor > 0:
            documento.tot_gran_total = (
                Decimal(str(documento.tot_gran_total or 0)) - old_valor
            )
        documento.valor_flete = Decimal("0")

    @staticmethod
    def _es_pedido_qr(documento: Documento) -> bool:
        """
        Pedido iniciado por comensal (QR); no aplica reglas POS de flete/domicilio.
        """
        from ewoa.inventory.models.documentos import OrigenChoices

        return int(getattr(documento, "origen", 0) or 0) == OrigenChoices.QR

    @staticmethod
    def _validar_flete_cabecera(
        documento: Documento, monto: Decimal | None = None
    ) -> None:
        """
        Valida el cargo de flete según cab_req_flete del tipo de documento.
        """
        if DocumentoService._es_pedido_qr(documento):
            return
        req = documento.tipo_de_documento.cab_req_flete
        valor = monto if monto is not None else Decimal(str(documento.valor_flete or 0))

        if req == CabReqTipoDocumentoChoices.NO:
            if valor > 0:
                raise DocumentoDatosNoCuadranError(
                    mensaje="El tipo de documento no admite flete",
                    solucion="Configure cab_req_flete en el tipo de documento",
                )
            return

        if req == CabReqTipoDocumentoChoices.SI_REQUERIDO and valor <= 0:
            raise DocumentoDatosNoCuadranError(
                mensaje="El flete es obligatorio para este tipo de documento",
                solucion="Indique un valor de flete mayor a cero",
            )

    @staticmethod
    @atomic_tenant
    def registrar_bolsas(
        user: "AbstractUser", documento_id: int, cantidad_de_bolsas: Any
    ) -> Dict[str, Any]:

        try:
            DocumentoService.validate_permissions(user, "update")

            if cantidad_de_bolsas is None:
                raise DocumentoRequiredFieldError(campo="cantidad_de_bolsas")

            try:
                cantidad_de_bolsas = int(cantidad_de_bolsas)
                if cantidad_de_bolsas < 0:
                    raise ValueError()
            except (ValueError, TypeError):
                raise DocumentoCreateError(
                    mensaje="La cantidad de bolsas debe ser un número mayor o igual a cero"
                )
            if cantidad_de_bolsas > DocumentoService._SMALLINT_MAX:
                raise DocumentoUpdateError(
                    mensaje=(
                        "La cantidad de bolsas supera el máximo permitido "
                        f"({DocumentoService._SMALLINT_MAX})."
                    ),
                    solucion=(
                        f"Indique una cantidad entre 0 y {DocumentoService._SMALLINT_MAX}."
                    ),
                    detail={
                        "message": "Error al actualizar documento",
                        "errors": [
                            {
                                "code": "DOCINV_007",
                                "message": (
                                    "La cantidad de bolsas supera el máximo permitido "
                                    f"({DocumentoService._SMALLINT_MAX})."
                                ),
                                "solution": (
                                    "Indique una cantidad entre 0 y "
                                    f"{DocumentoService._SMALLINT_MAX}."
                                ),
                                "field": "cantidad_de_bolsas",
                            }
                        ],
                    },
                )

            try:
                documento = (
                    Documento.objects.select_for_update()
                    .select_related("tipo_de_documento")
                    .get(id=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            if documento.esta_anulado():
                raise DocumentoAnuladoError()

            if not documento.en_estado_edicion():
                raise DocumentoNotEditableError()

            if not documento.tipo_de_documento.activo:
                raise TipoDocumentoInactiveError()

            try:
                config_tarifa = ConfiguracionGeneral.objects.get(
                    configuracion="tarifa_bolsa"
                )
                if not config_tarifa.valor_numero:
                    raise DocumentoTarifaBolsaError()
                valor_unitario_bolsa = int(config_tarifa.valor_numero)
            except ConfiguracionGeneral.DoesNotExist:
                raise DocumentoTarifaBolsaError()

            if valor_unitario_bolsa > DocumentoService._SMALLINT_MAX:
                raise DocumentoUpdateError(
                    mensaje=(
                        "El valor unitario de la bolsa en configuración supera "
                        f"el máximo permitido ({DocumentoService._SMALLINT_MAX})."
                    ),
                    solucion=(
                        "Ajuste la tarifa de bolsa en configuración a un valor "
                        f"entre 1 y {DocumentoService._SMALLINT_MAX}."
                    ),
                    detail={
                        "message": "Error al actualizar documento",
                        "errors": [
                            {
                                "code": "DOCINV_007",
                                "message": (
                                    "El valor unitario de la bolsa en configuración "
                                    "supera el máximo permitido "
                                    f"({DocumentoService._SMALLINT_MAX})."
                                ),
                                "solution": (
                                    "Ajuste la tarifa de bolsa en configuración "
                                    "a un valor entre 1 y "
                                    f"{DocumentoService._SMALLINT_MAX}."
                                ),
                                "field": "valor_unitario_bolsa",
                            }
                        ],
                    },
                )

            valor_total_bolsas = cantidad_de_bolsas * valor_unitario_bolsa

            old_valor_bolsas = documento.valor_total_bolsas or 0

            documento.cantidad_de_bolsas = cantidad_de_bolsas
            documento.valor_unitario_bolsa = valor_unitario_bolsa
            documento.valor_total_bolsas = valor_total_bolsas
            documento.tot_gran_total = (
                documento.tot_gran_total - old_valor_bolsas + valor_total_bolsas
            )
            documento.save()

            serializer = DocumentoSerializer(documento)
            return {
                "message": "Datos de bolsas registrados exitosamente",
                "data": [serializer.data],
            }

        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            DocumentoCreateError,
            TipoDocumentoInactiveError,
            DocumentoTarifaBolsaError,
            DocumentoUpdateError,
        ):
            raise
        except Exception as exc:
            DocumentoService._raise_update_error_desde_exc(exc)

    @staticmethod
    def _es_domicilio_formato_datos(domicilio_data: Dict[str, Any] | None) -> bool:
        """
        True si el payload es el flujo nuevo (monto en documento), no el pago legacy.
        """
        if not domicilio_data:
            return False
        nuevos = (
            "activo",
            "monto",
            "nombre",
            "telefono",
            "direccion",
            "observacion",
            "domiciliario_id",
        )
        if any(k in domicilio_data for k in nuevos):
            return True
        return False

    @staticmethod
    def _sincronizar_domicilio_en_total_creacion(documento: Documento) -> None:
        """Si create persiste domicilio_activo + domicilio_monto, sumarlos a
        tot_gran_total.

        Evita que pagar/registrar con el mismo monto deje delta 0 y total corto.
        """
        monto = Decimal(str(getattr(documento, "domicilio_monto", 0) or 0))
        if not getattr(documento, "domicilio_activo", False) or monto <= 0:
            return
        documento.tot_gran_total = Decimal(str(documento.tot_gran_total or 0)) + monto
        documento.save(update_fields=["tot_gran_total", "updated_at"])

    @staticmethod
    def _aplicar_domicilio_a_documento(
        documento: Documento, datos: Dict[str, Any]
    ) -> None:
        """Persiste datos de domicilio en el documento y ajusta tot_gran_total (misma
        idea que bolsas).

        Requiere documento bloqueado con select_for_update.
        """
        from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices

        req = getattr(documento.tipo_de_documento, "cab_req_domicilio", 0) or 0
        activo = bool(datos.get("activo", False))
        monto = Decimal(str(datos.get("monto", 0) or 0))
        if not activo:
            monto = Decimal("0")

        if req == CabReqTipoDocumentoChoices.NO:
            if monto > 0 or activo:
                raise DocumentoDatosNoCuadranError(
                    mensaje="El tipo de documento no admite domicilio",
                    solucion="No envíe domicilio o configure cab_req_domicilio en el tipo",
                )
            activo = False
            monto = Decimal("0")

        if req == CabReqTipoDocumentoChoices.SI_REQUERIDO and (
            not activo or monto <= 0
        ):
            raise DocumentoDatosNoCuadranError(
                mensaje="El domicilio es obligatorio para este tipo de documento",
                solucion="Active el domicilio e indique un monto mayor a cero",
            )

        domiciliario_id = datos.get("domiciliario_id")
        domiciliario = None
        if activo and domiciliario_id is not None:
            try:
                domiciliario = Domiciliario.objects.get(id=int(domiciliario_id))
            except (Domiciliario.DoesNotExist, TypeError, ValueError) as exc:
                raise DomiciliarioNotFoundError(
                    domiciliario_id=domiciliario_id
                ) from exc
            if not domiciliario.activo:
                raise DomiciliarioInactiveError()

        old_monto = Decimal(str(documento.domicilio_monto or 0))
        documento.domicilio_activo = activo
        documento.domicilio_nombre = (
            (datos.get("nombre") or "").strip() or None if activo else None
        )
        documento.domicilio_telefono = (
            (datos.get("telefono") or "").strip() or None if activo else None
        )
        documento.domicilio_direccion = (
            (datos.get("direccion") or "").strip() or None if activo else None
        )
        documento.domicilio_observacion = (
            (datos.get("observacion") or "").strip() or None if activo else None
        )
        documento.domicilio_monto = monto if activo else Decimal("0")
        documento.domiciliario = domiciliario if activo else None
        documento.tot_gran_total = (
            Decimal(str(documento.tot_gran_total or 0))
            - old_monto
            + documento.domicilio_monto
        )
        documento.save(
            update_fields=[
                "domicilio_activo",
                "domicilio_nombre",
                "domicilio_telefono",
                "domicilio_direccion",
                "domicilio_observacion",
                "domicilio_monto",
                "domiciliario",
                "tot_gran_total",
                "updated_at",
            ]
        )

    @staticmethod
    @atomic_tenant
    def registrar_domicilio(
        user: "AbstractUser", documento_id: int, datos: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Registra / limpia domicilio en el documento (suma a tot_gran_total).
        """
        try:
            DocumentoService.validate_permissions(user, "update")
            try:
                documento = (
                    Documento.objects.select_for_update()
                    .select_related("tipo_de_documento")
                    .get(id=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            if documento.esta_anulado():
                raise DocumentoAnuladoError()
            if not documento.en_estado_edicion():
                raise DocumentoNotEditableError()
            if not documento.tipo_de_documento.activo:
                raise TipoDocumentoInactiveError()

            DocumentoService._aplicar_domicilio_a_documento(documento, datos or {})
            serializer = DocumentoSerializer(documento)
            return {
                "message": "Datos de domicilio registrados exitosamente",
                "data": [serializer.data],
            }
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            DocumentoDatosNoCuadranError,
            TipoDocumentoInactiveError,
            DomiciliarioNotFoundError,
            DomiciliarioInactiveError,
            DocumentoUpdateError,
        ):
            raise
        except Exception as exc:
            DocumentoService._raise_update_error_desde_exc(exc)

    @staticmethod
    @atomic_tenant
    def registrar_flete(
        user: "AbstractUser", documento_id: int, valor_flete: Any
    ) -> Dict[str, Any]:
        """Registra cargo de flete en cabecera (mismo modelo que bolsas):

        persiste valor_flete y ajusta tot_gran_total por delta.
        """
        try:
            DocumentoService.validate_permissions(user, "update")

            if valor_flete is None:
                raise DocumentoRequiredFieldError(campo="valor_flete")

            try:
                monto = Decimal(str(valor_flete))
                if monto < 0:
                    raise ValueError()
            except (ValueError, TypeError, ArithmeticError):
                raise DocumentoCreateError(
                    mensaje="El valor del flete debe ser un número mayor o igual a cero",
                    solucion="Indique un monto de flete válido",
                )

            try:
                documento = (
                    Documento.objects.select_for_update()
                    .select_related("tipo_de_documento")
                    .get(id=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            if documento.esta_anulado():
                raise DocumentoAnuladoError()

            if not documento.en_estado_edicion():
                raise DocumentoNotEditableError()

            if not documento.tipo_de_documento.activo:
                raise TipoDocumentoInactiveError()

            DocumentoService._validar_flete_cabecera(documento, monto)

            old_valor = Decimal(str(documento.valor_flete or 0))
            documento.valor_flete = monto
            documento.tot_gran_total = (
                Decimal(str(documento.tot_gran_total or 0)) - old_valor + monto
            )
            documento.save(
                update_fields=["valor_flete", "tot_gran_total", "updated_at"]
            )

            serializer = DocumentoSerializer(documento)
            return {
                "message": "Datos de flete registrados exitosamente",
                "data": [serializer.data],
            }

        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            DocumentoCreateError,
            TipoDocumentoInactiveError,
            DocumentoDatosNoCuadranError,
        ):
            raise
        except Exception as exc:
            raise DocumentoUpdateError(mensaje=str(exc)) from exc

    @staticmethod
    def _validar_info_electronica(
        documento: Documento, info_electronica: Dict[str, Any]
    ) -> None:
        """Validar información electrónica del documento (lógica común para crear y
        actualizar).

        Args:
            documento: Documento a validar
            info_electronica: Datos electrónicos del request

        Raises:
            TipoOperacionDianRequiredError: Si falta tipo_operacion_dian en facturas
            MotivoNotaDianRequiredError: Si falta motivo_nota_dian en notas
            DocumentoInvalidDataError: Si falta TRM en exportación
        """
        if not info_electronica:
            return

        # Validar campos requeridos según tipo de documento
        clase_documento = documento.tipo_de_documento.clase_documento

        # TODO: Descomentar cuando se implemente el tipo de operación Dian

        # Para facturas: requiere tipo_operacion_dian
        # if clase_documento in [1, 2, 3, 7]:  # Facturas y documento soporte
        #     tipo_operacion_dian_id = info_electronica.get("tipo_operacion_dian")
        #     if not tipo_operacion_dian_id:
        #         raise TipoOperacionDianRequiredError()

        #     # Validar que existe y obtener el objeto
        #     try:
        #         tipo_operacion_dian = DianTiposOperaciones.objects.get(
        #             id=tipo_operacion_dian_id
        #         )
        #     except DianTiposOperaciones.DoesNotExist:

        #         raise TipoOperacionDianNotFoundError()

        # Si es Exportación (código 04), validar y registrar TRM
        # if (
        #     tipo_operacion_dian.codigo
        #     == DianTiposOperacionConstants.CODIGO_EXPORTACION
        # ):
        trm = info_electronica.get("trm")
        if trm:
            DocumentoService._validar_y_registrar_trm_exportacion(
                documento, info_electronica
            )

        # NC venta y nota ajuste: motivo obligatorio. ND venta (3): opcional.
        if clase_documento in [
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,  # 2
            TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,  # 8
        ]:
            motivo_nota_dian_id = info_electronica.get("motivo_nota_dian")
            if not motivo_nota_dian_id:
                raise MotivoNotaDianRequiredError()

            # Validar que existe
            try:
                DianMotivosNotasDC.objects.get(id=motivo_nota_dian_id)
            except DianMotivosNotasDC.DoesNotExist:
                raise MotivoNotaDianNotFoundError()

    @staticmethod
    def _resolver_tipo_operacion_dian_id(
        documento: Documento, info_electronica: Dict[str, Any] | None
    ) -> int | None:
        """Resuelve tipo_operacion_dian para documentos electrónicos.

        Orden: valor del request → predeterminado del tipo de documento →
        código DIAN ``10`` (Estándar).

        Raises:
            TipoOperacionDianNotFoundError: Si no hay valor y tampoco existe
            el tipo Estándar (código ``10``) en el catálogo del tenant.
        """
        from ewoa.inventory.constants.documento_constants import (
            DianTiposOperacionConstants,
        )
        from ewoa.inventory.models.tasa_impuestos import DianTiposOperaciones

        raw = None
        if info_electronica:
            raw = info_electronica.get("tipo_operacion_dian")
            if raw is None:
                raw = info_electronica.get("tipo_de_operacion_dian")
        if raw is not None and raw != "":
            try:
                return int(getattr(raw, "id", raw))
            except (TypeError, ValueError):
                pass

        tipo_doc = getattr(documento, "tipo_de_documento", None)
        if tipo_doc is not None:
            tid = getattr(tipo_doc, "tipo_operacion_dian_id", None)
            if tid:
                return int(tid)

        op = (
            DianTiposOperaciones.objects.filter(
                codigo=DianTiposOperacionConstants.CODIGO_ESTANDAR
            )
            .order_by("id")
            .first()
        )
        if op is not None:
            return int(op.id)

        raise TipoOperacionDianNotFoundError(
            detail={
                "message": (
                    "No hay tipo de operación DIAN Estándar (código "
                    f"{DianTiposOperacionConstants.CODIGO_ESTANDAR}) en el catálogo."
                ),
                "errors": [
                    {
                        "code": "DOCELEC_004",
                        "message": (
                            "Falta el tipo de operación DIAN con código "
                            f"'{DianTiposOperacionConstants.CODIGO_ESTANDAR}' "
                            "(Estándar) para autoasignarlo."
                        ),
                        "solution": (
                            "Sincronice catálogos DIAN desde admin Oceanic "
                            "(o ejecute el seed de tipos de operación) e intente de nuevo."
                        ),
                        "field": "info_electronica",
                    }
                ],
            }
        )

    @staticmethod
    def _registrar_documento_electronico(
        documento: Documento, info_electronica: Dict[str, Any] | None
    ) -> None:
        """Registra información electrónica del documento.

        Si el cliente no envía ``info_electronica``, se autoasigna el tipo de
        operación DIAN (Estándar) sin exigir motivo de nota. El motivo solo se
        valida cuando el front envía el bloque electrónico.

        Args:
            documento: Documento creado
            info_electronica: Datos electrónicos del request (opcional)

        Raises:
            TipoOperacionDianRequiredError: Si falta tipo_operacion_dian en facturas
            MotivoNotaDianRequiredError: Si falta motivo_nota_dian en notas (con payload)
            DocumentoInvalidDataError: Si falta TRM en exportación
            TipoOperacionDianNotFoundError: Si no existe el tipo Estándar en catálogo
        """
        vino_payload = info_electronica is not None
        data_in = dict(info_electronica or {})
        tipo_op_id = DocumentoService._resolver_tipo_operacion_dian_id(
            documento, data_in
        )
        if tipo_op_id and not data_in.get("tipo_operacion_dian"):
            data_in["tipo_operacion_dian"] = tipo_op_id

        if not data_in:
            return

        # Validar motivo/TRM solo si el cliente envió bloque electrónico.
        if vino_payload:
            DocumentoService._validar_info_electronica(documento, data_in)

        # Extraer trm antes de procesar DocumentoElectronico (se guarda en DocumentoDato)
        data_electronico = data_in.copy()
        data_electronico.pop("trm", None)

        # Mapear tipo_operacion_dian (del request) -> tipo_de_operacion_dian (campo del modelo)
        if "tipo_operacion_dian" in data_electronico:
            data_electronico["tipo_de_operacion_dian"] = data_electronico.pop(
                "tipo_operacion_dian"
            )

        # Usar serializer para validar y crear
        # Agregar el documento a los datos
        data_electronico["documento"] = documento.id

        serializer = DocumentoElectronicoSerializer(data=data_electronico)
        serializer.is_valid(raise_exception=True)
        serializer.save(documento=documento)

    @staticmethod
    def _actualizar_documento_electronico(
        documento: Documento, info_electronica: Dict[str, Any]
    ) -> None:
        """Actualiza información electrónica del documento.

        Args:
            documento: Documento a actualizar
            info_electronica: Datos electrónicos del request

        Raises:
            TipoOperacionDianRequiredError: Si falta tipo_operacion_dian en facturas
            MotivoNotaDianRequiredError: Si falta motivo_nota_dian en notas
            DocumentoInvalidDataError: Si falta TRM en exportación
        """
        vino_payload = info_electronica is not None
        data_in = dict(info_electronica or {})
        tipo_op_id = DocumentoService._resolver_tipo_operacion_dian_id(
            documento, data_in
        )
        if tipo_op_id and not data_in.get("tipo_operacion_dian"):
            # Solo autoasignar si aún no hay registro electrónico con valor.
            existente = DocumentoElectronico.objects.filter(documento=documento).first()
            if not existente or not existente.tipo_de_operacion_dian_id:
                data_in["tipo_operacion_dian"] = tipo_op_id

        if not data_in:
            return

        if vino_payload:
            DocumentoService._validar_info_electronica(documento, data_in)

        # Preparar datos para DocumentoElectronico
        # Extraer trm (no es campo de DocumentoElectronico, ya se guardó en DocumentoDato)
        data_electronico = data_in.copy()
        data_electronico.pop("trm", None)

        # Mapear tipo_operacion_dian (del request) -> tipo_de_operacion_dian (campo del modelo)
        if "tipo_operacion_dian" in data_electronico:
            data_electronico["tipo_de_operacion_dian"] = data_electronico.pop(
                "tipo_operacion_dian"
            )

        # Usar serializer para validar y actualizar (igual que en _registrar_documento_electronico)
        # Obtener documento electrónico existente o crear uno nuevo
        documento_electronico, _ = DocumentoElectronico.objects.get_or_create(
            documento=documento
        )

        # Validar y actualizar usando el serializer
        serializer = DocumentoElectronicoSerializer(
            documento_electronico, data=data_electronico, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

    @staticmethod
    def _validar_y_registrar_trm_exportacion(
        documento: Documento, info_electronica: Dict[str, Any]
    ) -> None:
        """Validar y registrar TRM para documentos de exportación.

        Args:
            documento: Documento creado o actualizado
            info_electronica: Datos electrónicos del request

        Raises:
            DocumentoInvalidDataError: Si falta TRM o es inválida (código DOCINV_006)
        """
        trm = info_electronica.get("trm")

        # Validar que TRM esté presente
        if trm is None:
            raise DocumentoInvalidDataError(
                mensaje="Para documento exportación se requiere la TRM",
                solucion="Proporcione el valor de la TRM en info_electronica.trm",
                error_code="DOCINV_006",
            )

        # Convertir a Decimal si es necesario
        try:
            if isinstance(trm, str):
                trm = Decimal(trm)
            elif not isinstance(trm, Decimal):
                trm = Decimal(str(trm))
        except (ValueError, TypeError):
            raise DocumentoInvalidDataError(
                mensaje="Para documento exportación se requiere la TRM",
                solucion="El valor de TRM debe ser numérico",
                error_code="DOCINV_006",
            )

        # Validar que TRM sea mayor a cero
        if trm <= 0:
            raise DocumentoInvalidDataError(
                mensaje="Para documento exportación se requiere la TRM",
                solucion="El valor de TRM debe ser mayor a cero",
                error_code="DOCINV_006",
            )

        # Registrar o actualizar TRM en DocumentoDato
        DocumentoService._registrar_trm_documento_dato(documento, trm)

    @staticmethod
    def _registrar_trm_documento_dato(documento: Documento, trm: Decimal) -> None:
        """Registrar o actualizar TRM en DocumentoDato.

        Args:
            documento: Documento al que se asocia la TRM
            trm: Valor de la TRM
        """
        # Buscar si ya existe un registro de TRM para este documento
        DocumentoDato.objects.update_or_create(
            documento=documento,
            dato=DocumentoDatoTipoChoices.TRM,
            defaults={
                "valor_numerico": trm,
                "valor_texto": "",  # Campo requerido pero no usado para TRM
                "valor_fecha": documento.fecha,  # Usar fecha del documento
            },
        )

    @staticmethod
    def enviar_documento_por_email(
        user: "AbstractUser", documento_id: int, request, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Envía un documento por correo electrónico con PDF adjunto.

        Args:
            user: Usuario que realiza la acción
            documento_id: ID del documento a enviar
            request: Request de Django (para generar PDF)
            data: Datos del request con destinatarios, asunto y cuerpo

        Returns:
            Dict con mensaje y data según formato de respuesta

        Raises:
            DocumentoPermissionError: Si el usuario no tiene permisos
            DocumentoNotFoundError: Si el documento no existe
            DocumentoRequiredFieldError: Si faltan campos requeridos
        """
        # Validar permisos
        DocumentoService.validate_permissions(user, "read")

        # Validar que el documento exista
        if not Documento.objects.filter(id=documento_id).exists():
            raise DocumentoNotFoundError()

        destinatarios = data.get("destinatarios")
        if not destinatarios:
            raise DocumentoRequiredFieldError(campo="destinatarios")

        # Asegurar que sea una lista
        if not isinstance(destinatarios, list):
            destinatarios = [destinatarios]

        # Validar que todos los emails sean válidos
        correos_validos = []
        for correo in destinatarios:
            if isinstance(correo, str):
                try:
                    validate_email(correo)
                    correos_validos.append(correo)
                except ValidationError as exc:
                    raise DocumentoRequiredFieldError(campo="destinatarios") from exc
            else:
                raise DocumentoRequiredFieldError(campo="destinatarios")

        if not correos_validos:
            raise DocumentoRequiredFieldError(campo="destinatarios")

        empresa = getattr(user, "empresa", None)
        empresa_id = empresa.id if empresa else 0
        from ewoa.core.services.company_db_resolver import get_company_db_name

        db_alias = get_company_db_name(empresa.id) if empresa else None
        from ewoa.common.models.envio_correo_documento import (
            OrigenEnvioCorreoDocumentoChoices,
        )
        from ewoa.common.services.correo_documento_envio_cupo_service import (
            registrar_envio_correo_documento_exitoso,
            validar_cupo_antes_envio_correo_documento,
        )

        validar_cupo_antes_envio_correo_documento(
            empresa_id=empresa_id,
            using_db=db_alias,
            cantidad_destinatarios=len(correos_validos),
        )

        # Validar asunto (requerido)
        asunto = data.get("asunto", "")
        if not isinstance(asunto, str) or not asunto.strip():
            raise DocumentoRequiredFieldError(campo="asunto")

        # Validar cuerpo (requerido)
        cuerpo = data.get("cuerpo", "")
        if not isinstance(cuerpo, str) or not cuerpo.strip():
            raise DocumentoRequiredFieldError(campo="cuerpo")

        # Generar PDF y obtener bytes
        try:
            pdf_bytes, nombre_archivo = DocumentoImpresionService.obtener_pdf_bytes(
                documento_id=documento_id, request=request
            )
        except DocumentoNotFoundError:
            raise
        except ValueError as exc:
            # Error de formato de PDF (ej: tirilla_impresora)
            raise DocumentoGeneracionPdfError(
                mensaje=str(exc),
                solucion="Verifique el formato del documento e intente nuevamente",
            ) from exc
        except Exception as exc:
            # Otros errores en la generación del PDF
            raise DocumentoGeneracionPdfError(
                mensaje=f"Error al generar PDF: {str(exc)}",
                solucion="Verifique que el documento esté completo y tenga todos los datos necesarios",
            ) from exc

        # Enviar correo con PDF adjunto
        try:
            resultado = EnvioCorreo.enviar_correo_servidor_oceanic(
                correos=correos_validos,
                asunto=asunto,
                mensaje=cuerpo,
                pdf_bytes=pdf_bytes,
                nombre_archivo=nombre_archivo,
            )
        except Exception as exc:
            logging.getLogger(__name__).exception(
                "Error al enviar documento %s por correo", documento_id
            )
            raise DocumentoEnvioCorreoError(
                mensaje="No pudimos enviar el correo en este momento.",
                solucion="Inténtelo de nuevo más tarde o contacte al administrador.",
            ) from exc

        registrar_envio_correo_documento_exitoso(
            origen=OrigenEnvioCorreoDocumentoChoices.INVENTARIO,
            referencia_id=documento_id,
            cantidad_destinatarios=len(correos_validos),
            using_db=db_alias,
        )

        # Formato de respuesta siguiendo el esquema de errores (pero para éxito)
        respuesta_texto = resultado.get("respuesta", "Enviado correctamente")
        return {
            "message": "Procesamiento de envío de correos realizado",
            "data": {
                "respuesta": respuesta_texto,
            },
        }

    @staticmethod
    def obtener_datos_para_pagar_documento(
        user: "AbstractUser",
    ) -> Dict[str, Any]:
        DocumentoService.validate_permissions_pagar_documento(user, "read")

        # Obtener datos predeterminados primero
        datos_predeterminados = DocumentoService._obtener_datos_predeterminados(user)

        # Obtener formas de pago activas
        formas_de_pago = FormaDePago.objects.filter(activo=True).order_by("descripcion")

        # Pasar contexto al serializer con los IDs de predeterminada y efectivo
        serializer = FormaDePagoDisplaySerializerPagosDatos(
            formas_de_pago,
            many=True,
            context={
                "forma_pago_predeterminada_id": datos_predeterminados.get(
                    "forma_de_pago_predeterminada"
                ),
                "forma_pago_efectivo_id": datos_predeterminados.get(
                    "forma_de_pago_efectivo"
                ),
            },
        )

        return {
            "message": "Datos para pagar documento",
            "data": {
                "formas_de_pago": serializer.data,
                "forma_de_pago_predeterminada": datos_predeterminados.get(
                    "forma_de_pago_predeterminada"
                ),
                "forma_de_pago_efectivo": datos_predeterminados.get(
                    "forma_de_pago_efectivo"
                ),
                "usuario_imprimir_marcado": datos_predeterminados.get(
                    "usuario_imprimir_marcado", False
                ),
                "usuario_imprimir_marcado_fv": datos_predeterminados.get(
                    "usuario_imprimir_marcado_fv", False
                ),
                "usuario_imprimir_marcado_comprobante": datos_predeterminados.get(
                    "usuario_imprimir_marcado_comprobante", False
                ),
            },
        }

    @staticmethod
    def obtener_datos_formas_pago_por_tipo_operacion(
        user: "AbstractUser",
        tipo_operacion: str,
    ) -> Dict[str, Any]:
        """Obtener formas de pago activas filtradas por tipo de operación.

        Args:
            user: Usuario autenticado.
            tipo_operacion: "compra" o "venta".
        """
        DocumentoService.validate_permissions_pagar_documento(user, "read")

        tipo_normalizado = (tipo_operacion or "").strip().lower()
        if tipo_normalizado not in {"compra", "venta"}:
            raise DocumentoInvalidDataError(
                campo="tipo_operacion",
                mensaje="El parámetro 'tipo_operacion' debe ser 'compra' o 'venta'.",
                solucion="Envíe ?tipo_operacion=compra o ?tipo_operacion=venta.",
            )

        filtros = {"activo": True}
        if tipo_normalizado == "compra":
            filtros["para_compras"] = True
        else:
            filtros["para_ventas"] = True

        datos_predeterminados = DocumentoService._obtener_datos_predeterminados(user)
        formas_de_pago = FormaDePago.objects.filter(**filtros).order_by("descripcion")
        serializer = FormaDePagoDisplaySerializerPagosDatos(
            formas_de_pago,
            many=True,
            context={
                "forma_pago_predeterminada_id": datos_predeterminados.get(
                    "forma_de_pago_predeterminada"
                ),
                "forma_pago_efectivo_id": datos_predeterminados.get(
                    "forma_de_pago_efectivo"
                ),
            },
        )

        return {
            "message": "Datos para pagar documento",
            "data": {
                "tipo_operacion": tipo_normalizado,
                "formas_de_pago": serializer.data,
                "forma_de_pago_predeterminada": datos_predeterminados.get(
                    "forma_de_pago_predeterminada"
                ),
                "forma_de_pago_efectivo": datos_predeterminados.get(
                    "forma_de_pago_efectivo"
                ),
                "usuario_imprimir_marcado": datos_predeterminados.get(
                    "usuario_imprimir_marcado", False
                ),
                "usuario_imprimir_marcado_fv": datos_predeterminados.get(
                    "usuario_imprimir_marcado_fv", False
                ),
                "usuario_imprimir_marcado_comprobante": datos_predeterminados.get(
                    "usuario_imprimir_marcado_comprobante", False
                ),
            },
        }

    @staticmethod
    def _obtener_datos_predeterminados(user: "AbstractUser") -> Dict[str, Any]:
        """
        Obtener datos predeterminados de configuración y usuario.
        """
        # Obtener configuración de forma de pago predeterminada
        config_pago_doc_forma_pago_predeterminada = ConfiguracionGeneral.objects.filter(
            configuracion="pago_doc_forma_pago_predeterminada"
        ).first()
        forma_de_pago_predeterminada = (
            config_pago_doc_forma_pago_predeterminada.valor_numero
            if config_pago_doc_forma_pago_predeterminada
            and config_pago_doc_forma_pago_predeterminada.valor_numero
            else None
        )

        # Obtener configuración de forma de pago para efectivo
        config_pago_doc_forma_pago_efectivo = ConfiguracionGeneral.objects.filter(
            configuracion="pago_doc_forma_pago_efectivo"
        ).first()
        forma_de_pago_efectivo = (
            config_pago_doc_forma_pago_efectivo.valor_numero
            if config_pago_doc_forma_pago_efectivo
            and config_pago_doc_forma_pago_efectivo.valor_numero
            else None
        )

        # Obtener preferencia de impresión del usuario
        usuario_imprimir_marcado_obj = UsuarioImprimirMarcado.objects.filter(
            usuario=user,
            configuracion=UsuarioImprimirMarcadoConfiguracionChoices.IMPRIMIR_MARCADO,
        ).first()
        usuario_imprimir_marcado = (
            usuario_imprimir_marcado_obj.valor_booleano
            if usuario_imprimir_marcado_obj
            and usuario_imprimir_marcado_obj.valor_booleano is not None
            else False
        )

        fv_bool, comprobante_bool = (
            DocumentoService._leer_preferencias_imprimir_pago_documento(user)
        )

        return {
            "forma_de_pago_predeterminada": forma_de_pago_predeterminada,
            "forma_de_pago_efectivo": forma_de_pago_efectivo,
            "usuario_imprimir_marcado": usuario_imprimir_marcado,
            "usuario_imprimir_marcado_fv": fv_bool,
            "usuario_imprimir_marcado_comprobante": comprobante_bool,
        }

    @staticmethod
    def _max_dias_plazo_forma_pago(forma_pago_id: int) -> int:
        from ewoa.inventory.services.forma_pago_plazo_utils import (
            max_dias_plazo_forma_pago,
        )

        return max_dias_plazo_forma_pago(forma_pago_id)

    @staticmethod
    def _debe_interfazar_documento(documento: Documento) -> bool:
        tipo = documento.tipo_de_documento
        return (
            tipo.modo_interfaz_cxc == ModoInterfazCxcChoices.INTERFAZ_CXC
            or tipo.modo_interfaz_cxp == ModoInterfazCxpChoices.INTERFAZ_CXP
        )

    @staticmethod
    def _plazo_documento_mayor_a_cero(documento: Documento) -> bool:
        """True si hay forma a crédito (plazos > 0 o método/descripción Crédito).

        Tras pagar en Diseño B casi siempre hay ``documentos_pagos``; también se
        contempla ``forma_de_pago`` de cabecera (pago único / legacy).
        """
        for pago in documento.documentos_pagos.select_related("forma_pago").all():
            forma = pago.forma_pago
            if not forma or not forma.activo:
                continue
            if DocumentoService._max_dias_plazo_forma_pago(forma.id) > 0:
                return True

        if documento.forma_de_pago_id is None:
            return False
        return (
            DocumentoService._max_dias_plazo_forma_pago(documento.forma_de_pago_id) > 0
        )

    @staticmethod
    def _interfazar_cxc_cxp_si_aplica(
        user: "AbstractUser", documento: Documento
    ) -> Dict[str, Any]:
        tipo = documento.tipo_de_documento
        if not DocumentoService._debe_interfazar_documento(documento):
            return {"aplica": False}
        if not DocumentoService._plazo_documento_mayor_a_cero(documento):
            return {"aplica": False}

        data: Dict[str, Any] = {"aplica": True}
        if tipo.modo_interfaz_cxc == ModoInterfazCxcChoices.INTERFAZ_CXC:
            res = DocumentoInterfazCxcService().interfazar(user, documento.id)
            data["cxc"] = {"estado": "interfazado", "detalle": res.get("data")}
        if tipo.modo_interfaz_cxp == ModoInterfazCxpChoices.INTERFAZ_CXP:
            res = DocumentoInterfazCxpService().interfazar(user, documento.id)
            data["cxp"] = {"estado": "interfazado", "detalle": res.get("data")}
        return data

    @staticmethod
    @atomic_tenant
    def pagar_documento(
        user: "AbstractUser",
        documento_id: int,
        data: Dict[str, Any],
        request=None,
        *,
        omitir_validacion_dia_caja: bool = False,
        postergar_erp_pyme_hasta_vista: bool = False,
    ) -> Dict[str, Any]:
        """Pagar un documento de inventario.

        Args:
            user: Usuario autenticado
            documento_id: ID del documento a pagar
            data: Datos del request con pagos e imprimir
            request: Request HTTP (opcional, para log y impresión)

        Returns:
            Dict con los datos del pago realizado

        Raises:
            DocumentoPagarPermissionError: Si no tiene permisos
            DocumentoNotFoundError: Si el documento no existe
            DocumentoAnuladoError: Si el documento está anulado
            DocumentoPagadoError: Si el documento ya está pagado
            DocumentoItemSinItemsError: Si el documento no tiene ítems
            DocumentoInvalidDataError: Si los datos no cuadran
            FormaPagoInactiveError: Si alguna forma de pago está inactiva
        """
        try:
            # Validar permisos
            DocumentoService.validate_permissions_pagar_documento(user, "create")
            from ewoa.core.services.plan_validator import (
                ensure_document_payment_allowed,
            )

            ensure_document_payment_allowed(user)

            # Validar y obtener documento
            try:
                documento = (
                    Documento.objects.select_for_update()
                    .select_related("tipo_de_documento")
                    .get(id=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            # Validar reglas de negocio
            DocumentoService._validar_documento_para_pagar(documento)

            from ewoa.pos.services.proceso_diario_operacion_service import (
                ProcesoDiarioOperacionService,
            )

            if not omitir_validacion_dia_caja:
                ProcesoDiarioOperacionService.validar_dia_abierto_si_proceso_diario(
                    user, documento.tipo_de_documento
                )

            # Validar datos del request
            serializer = PagarDocumentoSerializer(data=data)
            serializer.is_valid(raise_exception=True)
            validated_data = serializer.validated_data

            # Validar pagos
            pagos_data = validated_data.get("pagos", [])
            domicilio_data = validated_data.get("domicilio")

            # Flujo nuevo: domicilio en documento (suma a tot_gran_total) antes de cuadrar pagos.
            # Flujo legacy: pago aparte con es_domicilio (no suma a tot_gran_total).
            domicilio_legacy = None
            if DocumentoService._es_domicilio_formato_datos(domicilio_data):
                DocumentoService._aplicar_domicilio_a_documento(
                    documento, domicilio_data
                )
                documento.refresh_from_db()
            else:
                domicilio_legacy = domicilio_data
                # Ya registrado vía registrar-domicilio: no exigir payload en pagar.
                ya_tiene_domicilio = (
                    bool(getattr(documento, "domicilio_activo", False))
                    and Decimal(str(getattr(documento, "domicilio_monto", 0) or 0)) > 0
                )
                if not (domicilio_legacy is None and ya_tiene_domicilio):
                    DocumentoService._validar_domicilio(documento, domicilio_legacy)

            pagos_data = DocumentoService._aplicar_propina_origen_en_pagos_nc_si_aplica(
                documento, pagos_data
            )
            DocumentoService._validar_pagos(documento, pagos_data)

            edicion_abierta_al_inicio = documento.en_estado_edicion()
            fecha_actualizada_envio = (
                DocumentoService._actualizar_fecha_para_envio_electronico_si_aplica(
                    documento, user=user
                )
            )

            # Cambiar estado de edición si está en edición
            if edicion_abierta_al_inicio:
                documento.estado_edicion = EstadoEdicionChoices.EDICION_CERRADA

            # Crear pagos
            pagos_creados = DocumentoService._crear_pagos(documento, pagos_data, user)
            pago_domicilio = DocumentoService._crear_pago_domicilio(
                documento, domicilio_legacy, user
            )
            if pago_domicilio is not None:
                pagos_creados.append(pago_domicilio)

            # Diseño B elige la forma al pagar (detalle). En forma única la cabecera
            # debe quedar igual; si no, CxC/DIAN/PDF usan el default del tipo.
            forma_cabecera_asignada = False
            if pagos_creados:
                tipo_pago = documento.tipo_de_documento
                forma_cabecera_id = None
                if tipo_pago.cab_req_forma_pago != CabReqFormaPagoChoices.SI_MULTIPLE:
                    forma_cabecera_id = pagos_creados[0].forma_pago_id
                elif documento.forma_de_pago_id is None:
                    for pago in pagos_creados:
                        if (
                            pago.forma_pago_id
                            and DocumentoService._max_dias_plazo_forma_pago(
                                pago.forma_pago_id
                            )
                            > 0
                        ):
                            forma_cabecera_id = pago.forma_pago_id
                            break
                    if forma_cabecera_id is None:
                        forma_cabecera_id = pagos_creados[0].forma_pago_id
                if (
                    forma_cabecera_id is not None
                    and documento.forma_de_pago_id != forma_cabecera_id
                ):
                    documento.forma_de_pago_id = forma_cabecera_id
                    forma_cabecera_asignada = True

            # Cambiar estado de pago a pagado
            documento.estado_pago = EstadoPagoChoices.PAGADO

            from ewoa.pos.utils.fecha_operativa import asignar_fecha_cierre_pos_si_falta

            update_fields = ["estado_edicion", "estado_pago"]
            if forma_cabecera_asignada:
                update_fields.append("forma_de_pago")
            if asignar_fecha_cierre_pos_si_falta(documento, user=user, save=False):
                update_fields.append("fecha_cierre")
            documento.save(update_fields=update_fields)

            try:
                from ewoa.inventory.services.retenciones import (
                    RetencionesAutomaticasService,
                )
                from ewoa.inventory.services.retenciones.orquestador import (
                    RetencionOrquestadorError,
                )

                RetencionesAutomaticasService.ejecutar_si_aplica(documento)
                documento.refresh_from_db(
                    fields=["tot_valor_retefuente", "tot_valor_reteica"]
                )
            except RetencionOrquestadorError as exc:
                logger.exception(
                    "Orquestador retenciones falló al pagar documento %s",
                    documento.id,
                )
                raise DocumentoInvalidDataError(
                    mensaje=(
                        "No se pudieron calcular las retenciones automáticas "
                        f"del documento: {getattr(exc, 'motivo', None) or exc}"
                    ),
                    solucion=(
                        "Revisar logs de retención del documento o capturar "
                        "RF/RI manualmente y reintentar el pago."
                    ),
                    error_code="DOCINV_RET_001",
                ) from exc
            except Exception as exc:
                logger.exception(
                    "Orquestador retenciones falló al pagar documento %s",
                    documento.id,
                )
                raise DocumentoInvalidDataError(
                    mensaje=(
                        "Error inesperado en retenciones automáticas al pagar: "
                        f"{exc}"
                    ),
                    solucion="Revisar logs del servidor y reintentar el pago.",
                    error_code="DOCINV_RET_001",
                ) from exc

            from ewoa.core.utils.plan_modulo import (
                empresa_tiene_modulo_contabilidad_para_usuario,
            )
            from ewoa.inventory.services.retenciones.notificacion_retenciones import (
                construir_payload_retenciones_documento,
            )

            payload_retenciones_pagar: Dict[str, Any] = {}
            if empresa_tiene_modulo_contabilidad_para_usuario(user):
                payload_retenciones_pagar = construir_payload_retenciones_documento(
                    documento.id
                )

            estado_interfaz = DocumentoService._interfazar_cxc_cxp_si_aplica(
                user, documento
            )
            contabilidad_pagar = DocumentoInterfazContabilidadService.encolar_si_aplica(
                user, documento, momento="pagar"
            )
            contabilidad_cerrar: Dict[str, Any] = {"aplica": False, "encolado": False}
            if edicion_abierta_al_inicio:
                contabilidad_cerrar = (
                    DocumentoInterfazContabilidadService.encolar_si_aplica(
                        user, documento, momento="cerrar"
                    )
                )
            documento.refresh_from_db()

            # Registrar log
            if request:
                DocumentoService._registrar_log_pago(request, documento, pagos_creados)

            DocumentoService._encolar_facturacion_electronica_tras_pago(user, documento)
            if not postergar_erp_pyme_hasta_vista:
                DocumentoService._esperar_dian_antes_erp_pyme_si_aplica(documento.id)
                documento.refresh_from_db()
                if getattr(documento, "_prefetched_objects_cache", None):
                    documento._prefetched_objects_cache.pop(
                        "documentos_electronicos", None
                    )

            # Serializar respuesta
            pagos_serializer = DocumentoPagoReadSerializer(pagos_creados, many=True)
            data_out: Dict[str, Any] = {
                "documento": documento.id,
                "pagos": pagos_serializer.data,
                "estado_edicion": int(documento.estado_edicion),
                "estado_interfaz_cxc": int(documento.estado_interfaz_cxc),
                "estado_interfaz_cxp": int(documento.estado_interfaz_cxp),
                "interfaz": estado_interfaz,
                "fecha_actualizada_envio_electronico": fecha_actualizada_envio,
            }
            if fecha_actualizada_envio:
                data_out["aviso_fecha_envio_electronico"] = (
                    MENSAJE_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO
                )
                data_out["fecha"] = (
                    documento.fecha.isoformat() if documento.fecha else None
                )
            data_out["estado_interfaz_contabilidad"] = int(
                documento.estado_interfaz_contabilidad
            )
            data_out["contabilidad"] = {
                "pagar": contabilidad_pagar,
                "cerrar": contabilidad_cerrar,
            }
            if payload_retenciones_pagar:
                data_out["retenciones_automaticas"] = payload_retenciones_pagar
            if not postergar_erp_pyme_hasta_vista:
                data_out["erp_pyme"] = (
                    DocumentoService.enviar_erp_pyme_inventario_tras_pago(
                        user, documento
                    )
                )

            try:
                from ewoa.users.services.logro_service import (
                    LogroSchemaNotReady,
                    procesar_logros_tras_venta_pagada,
                )

                logros_payload = procesar_logros_tras_venta_pagada(user, documento)
                if logros_payload.get("milestone"):
                    data_out["milestone"] = logros_payload["milestone"]
                if logros_payload.get("racha_ventas"):
                    data_out["racha_ventas"] = logros_payload["racha_ventas"]
            except LogroSchemaNotReady:
                pass

            return {
                "message": "Documento pagado exitosamente",
                "data": data_out,
            }

        except (
            DocumentoPagarPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoPagadoError,
            DocumentoEnviadoDianError,
            DocumentoItemSinItemsError,
            DocumentoDatosNoCuadranError,
            FormaPagoInactiveError,
            FormaPagoNotFoundError,
            CxpError,
            DocumentoInterfazCxcConMovimientosError,
        ):
            raise
        except DocumentoInterfazCxcError:
            raise
        except Exception as exc:
            raise DocumentoCreateError(mensaje=str(exc)) from exc

    @staticmethod
    def _documento_tiene_lineas_detalle(documento: Documento) -> bool:
        """
        Ítems de inventario, activos fijos o gastos en el detalle.
        """
        from ewoa.inventory.utils.interfaz_contabilidad import (
            documento_tiene_detalle_contabilizable,
        )

        return documento_tiene_detalle_contabilizable(documento)

    @staticmethod
    def _actualizar_fecha_para_envio_electronico_si_aplica(
        documento: Documento,
        *,
        user: "AbstractUser | None" = None,
    ) -> bool:
        """Si el documento electrónico tiene fecha anterior al día calendario actual
        (zona del proyecto, p. ej. America/Bogota), actualiza ``fecha`` para que DIAN
        acepte el envío.

        ``fecha_cierre`` no se alinea con la fecha DIAN: conserva el día operativo
        del turno POS abierto (``PosControlDiario`` vía
        ``resolver_fecha_cierre_para_documento_pos``). Si aún no tenía
        ``fecha_cierre``, se resuelve **antes** de mover ``fecha`` para DIAN.

        Valida el periodo contable de la fecha destino con
        ``validate_fecha_periodo``.

        Returns:
            True si se actualizó la fecha.
        """
        if not documento.es_documento_electronico():
            return False

        from django.utils import timezone

        # Fecha calendario local (Colombia), no el turno POS abierto.
        fecha_destino = timezone.localdate()
        fecha_actual = documento.fecha
        if fecha_actual is None or fecha_actual >= fecha_destino:
            return False

        enviado = DocumentoElectronico.objects.filter(
            documento=documento, estado_envio=EstadoEnvioChoices.ENVIADO
        ).exists()
        if enviado:
            return False

        DocumentoService.validate_fecha_periodo(fecha_destino)

        from ewoa.pos.utils.fecha_operativa import (
            resolver_fecha_cierre_para_documento_pos,
        )

        update_fields = ["fecha", "updated_at"]
        # Día operativo del turno abierto (prefijo/bodega), no la fecha DIAN.
        if documento.fecha_cierre is None:
            fecha_operativa = resolver_fecha_cierre_para_documento_pos(
                documento, user=user
            )
            if fecha_operativa is not None:
                documento.fecha_cierre = fecha_operativa
                update_fields.append("fecha_cierre")
        documento.fecha = fecha_destino
        documento.save(update_fields=update_fields)
        return True

    @staticmethod
    def _documento_electronico_es_recepcion_proveedor(documento: Documento) -> bool:
        """Facturas/NC/ND de compra recibidas (p.

        ej. XML del proveedor): el DocumentoElectronico con estado ENVIADO guarda el
        CUFE ajeno, no una emisión nuestra a la DIAN. No debe bloquear pagar/editar como
        FE de venta.
        """
        clase = getattr(documento.tipo_de_documento, "clase_documento", None)
        return clase in (
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
        )

    @staticmethod
    def _validar_documento_para_pagar(documento: Documento) -> None:
        """
        Validar que el documento puede ser pagado.
        """
        if documento.esta_anulado():
            raise DocumentoAnuladoError(accion="pagar")

        if documento.es_pagado():
            raise DocumentoPagadoError(
                tipo_documento=documento.tipo_de_documento.codigo,
                prefijo=documento.prefijo,
                numero_documento=documento.numero_documento,
            )

        # Validar que el documento tenga líneas (productos, AF o gastos)
        if not DocumentoService._documento_tiene_lineas_detalle(documento):
            raise DocumentoItemSinItemsError()

        DocumentoService._validar_flete_cabecera(documento)

        # Validar que el documento electrónico no esté enviado (emisión propia).
        # Compra por XML: ENVIADO = CUFE del proveedor; sí se puede pagar.
        if (
            documento.es_documento_electronico()
            and not DocumentoService._documento_electronico_es_recepcion_proveedor(
                documento
            )
        ):
            enviado = DocumentoElectronico.objects.filter(
                documento=documento, estado_envio=EstadoEnvioChoices.ENVIADO
            ).exists()
            if enviado:
                raise DocumentoEnviadoDianError()

    @staticmethod
    def _encolar_facturacion_electronica_tras_pago(
        user: "AbstractUser", documento: Documento
    ) -> None:
        """
        Encola envío DIAN/Faclatam tras pago exitoso; no propaga errores.
        """
        if not documento.es_documento_electronico():
            return
        if documento.origen == OrigenChoices.IMPORTADO:
            return
        if DocumentoService._documento_electronico_es_recepcion_proveedor(documento):
            return

        from ewoa.inventory.services.reenvio_facturacion_electronica_service import (
            ejecutar_envio_facturacion_electronica,
        )

        try:
            db_name = (
                get_company_db_name(getattr(user, "empresa_id", None)) or "default"
            )
            ejecutar_envio_facturacion_electronica(
                documento_id=documento.id,
                db_name=db_name,
                user=None,
                company_id_override=getattr(user, "empresa_id", None),
            )
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "Pago completado, pero no se encoló facturación electrónica "
                "para documento_id=%s: %s",
                documento.id,
                str(exc),
            )

    @staticmethod
    def _esperar_dian_antes_imprimir_factura_si_aplica(
        documento_id: int,
        modo_imprimir: str,
        *,
        using_db: str | None = None,
    ) -> bool:
        """Espera CUFE/QR (máx.

        settings). True si listo para tirilla con datos DIAN.
        """
        if modo_imprimir != "factura":
            return True
        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except Documento.DoesNotExist:
            return True
        if not documento.es_documento_electronico():
            return True
        if using_db is None:
            from django.db import connection

            tenant_alias = connection.alias
            using_db = None if tenant_alias == "default" else tenant_alias
        from ewoa.inventory.services.dian_respuesta_espera_service import (
            DianRespuestaEsperaService,
        )

        resultado = DianRespuestaEsperaService.esperar_respuesta_dian(
            documento_id, using_db=using_db
        )
        if not resultado.get("exito"):
            logging.getLogger(__name__).info(
                "Pago inventario: sin CUFE a tiempo (documento_id=%s): %s",
                documento_id,
                resultado.get("mensaje") or resultado.get("response_mensaje"),
            )
            return False
        return True

    @staticmethod
    def _esperar_dian_antes_erp_pyme_si_aplica(
        documento_id: int,
        *,
        using_db: str | None = None,
    ) -> bool:
        """
        Poll DIAN (como tirilla) antes de enviar a ERP Pyme con CUFE si aplica.
        """
        return DocumentoService._esperar_dian_antes_imprimir_factura_si_aplica(
            documento_id,
            "factura",
            using_db=using_db,
        )

    @staticmethod
    def esperar_dian_tras_pago_si_factura_electronica(documento_id: int) -> bool:
        """
        Espera DIAN tras encolar FE (mismo criterio que tirilla con CUFE).
        """
        return DocumentoService._esperar_dian_antes_erp_pyme_si_aplica(documento_id)

    @staticmethod
    def enviar_erp_pyme_inventario_tras_pago(
        user: "AbstractUser", documento: Documento
    ) -> Dict[str, Any]:
        from ewoa.contabilidad.services.erp_pyme_envio_service import (
            ErpPymeEnvioService,
        )

        if getattr(documento, "_prefetched_objects_cache", None):
            documento._prefetched_objects_cache.pop("documentos_electronicos", None)
        return ErpPymeEnvioService.enviar_documento_inventario_si_aplica(
            user, documento
        )

    @staticmethod
    def enviar_erp_pyme_inventario_tras_pago_por_id(
        user: "AbstractUser", documento_id: int
    ) -> Dict[str, Any]:
        documento = Documento.objects.select_related("tipo_de_documento").get(
            pk=documento_id
        )
        return DocumentoService.enviar_erp_pyme_inventario_tras_pago(user, documento)

    @staticmethod
    def _aplicar_propina_origen_en_pagos_nc_si_aplica(
        documento: Documento, pagos_data: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        NC total: propina de la FV en la primera línea de pago si no viene en UI.
        """
        from ewoa.inventory.services.documento_item_services import DocumentoItemService

        propina = DocumentoItemService.propina_factura_origen_para_nc_total(documento)
        if propina <= 0 or not pagos_data:
            return pagos_data
        if any(Decimal(str(p.get("propina", 0) or 0)) > 0 for p in pagos_data):
            return pagos_data
        out: List[Dict[str, Any]] = [dict(p) for p in pagos_data]
        if len(out) == 1:
            primera = dict(out[0])
            primera["propina"] = propina
            out[0] = primera
            return out
        base_pagos = sum(Decimal(str(p.get("valor_pago", 0) or 0)) for p in out)
        if base_pagos <= 0:
            out[0] = {**out[0], "propina": propina}
            return out
        restante = propina
        for idx, pago in enumerate(out):
            if idx == len(out) - 1:
                pago["propina"] = restante
                continue
            parte = Decimal(str(pago.get("valor_pago", 0) or 0)) / base_pagos * propina
            parte = parte.quantize(Decimal("0.01"))
            pago["propina"] = parte
            restante -= parte
        return out

    @staticmethod
    def _total_pagado_registrado(documento: Documento) -> Decimal:
        from django.db.models import Sum

        agregado = documento.documentos_pagos.aggregate(total=Sum("valor_pago"))
        total = agregado.get("total") or Decimal("0")
        return Decimal(str(total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @staticmethod
    def _saldo_pendiente_pago(documento: Documento) -> Decimal:
        total_doc = (documento.tot_gran_total or Decimal("0")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        pagado = DocumentoService._total_pagado_registrado(documento)
        saldo = (total_doc - pagado).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return saldo

    @staticmethod
    def _validar_pagos(documento: Documento, pagos_data: List[Dict[str, Any]]) -> None:
        """
        Validar los pagos antes de crearlos.
        """
        if not pagos_data:
            raise DocumentoDatosNoCuadranError(
                mensaje="Debe proporcionar al menos un pago",
                solucion="Agregar al menos una forma de pago con su valor",
            )

        # Validar que el tipo de documento permita pago múltiple si hay más de un pago
        if len(pagos_data) > 1:
            if (
                documento.tipo_de_documento.cab_req_forma_pago
                != CabReqFormaPagoChoices.SI_MULTIPLE
            ):
                raise DocumentoDatosNoCuadranError(
                    mensaje="El tipo de documento no requiere pago múltiple",
                    solucion="Usar una sola forma de pago o configurar el tipo de documento para pago múltiple",
                )

        # Validar formas de pago y valores
        formas_pago_ids = []
        total_pagado = Decimal("0")

        for pago in pagos_data:
            forma_pago_id = pago.get("forma_pago")
            valor_pago = Decimal(str(pago.get("valor_pago", 0)))
            valor_recibido = (
                Decimal(str(pago.get("valor_recibido", 0)))
                if pago.get("valor_recibido")
                else None
            )

            # Validar que no se repita la forma de pago
            if forma_pago_id in formas_pago_ids:
                raise DocumentoDatosNoCuadranError(
                    mensaje=f"La forma de pago {forma_pago_id} está duplicada",
                    solucion="Cada forma de pago solo puede aparecer una vez",
                )
            formas_pago_ids.append(forma_pago_id)

            # Validar forma de pago existe y está activa
            try:
                forma_pago = FormaDePago.objects.get(id=forma_pago_id)
            except FormaDePago.DoesNotExist:
                raise FormaPagoNotFoundError()

            if not forma_pago.activo:
                raise FormaPagoInactiveError()

            # Validar valor_pago > 0
            if valor_pago <= 0:
                raise DocumentoDatosNoCuadranError(
                    mensaje="El valor del pago debe ser mayor a cero",
                    solucion="Verificar el valor del pago",
                )

            # Validar valor_recibido si se proporciona (solo para efectivo)
            if valor_recibido is not None:
                propina = Decimal(str(pago.get("propina", 0) or 0))
                minimo_recibido = valor_pago + propina
                if valor_recibido < minimo_recibido:
                    raise DocumentoDatosNoCuadranError(
                        mensaje=(
                            "El valor recibido debe ser mayor o igual al valor "
                            "del pago más la propina"
                        ),
                        solucion="Verificar el valor recibido",
                    )

            total_pagado += valor_pago

        saldo = DocumentoService._saldo_pendiente_pago(documento)
        total_pagado = total_pagado.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if saldo <= 0:
            raise DocumentoDatosNoCuadranError(
                mensaje="El documento no tiene saldo pendiente de pago.",
                solucion="Verifique el estado de pago del documento.",
            )
        if total_pagado != saldo:
            raise DocumentoDatosNoCuadranError(
                mensaje=(
                    "El total a pagar no coincide con el saldo pendiente "
                    f"({saldo} vs {total_pagado})."
                ),
                solucion=(
                    "Cierre la ventana de pago, ábrala de nuevo y confirme. "
                    "Si el problema continúa, recargue el documento."
                ),
            )

    @staticmethod
    def _crear_pagos(
        documento: Documento, pagos_data: List[Dict[str, Any]], user: "AbstractUser"
    ) -> List[DocumentoPago]:
        """
        Crear los registros de pago.
        """
        pagos_creados = []
        for pago in pagos_data:
            valor_cambio = Decimal("0")
            valor_recibido = pago.get("valor_recibido")
            valor_pago = Decimal(str(pago.get("valor_pago", 0)))
            propina = Decimal(str(pago.get("propina", 0) or 0))
            if valor_recibido is not None:
                valor_recibido = Decimal(str(valor_recibido))
                valor_cambio = valor_recibido - valor_pago - propina

            documento_pago = DocumentoPago.objects.create(
                documento=documento,
                forma_pago_id=pago.get("forma_pago"),
                valor_pago=valor_pago,
                valor_cambio=valor_cambio if valor_cambio > 0 else None,
                valor_propina=propina,
                es_domicilio=bool(pago.get("es_domicilio", False)),
                usuario=user,
            )
            pagos_creados.append(documento_pago)

        return pagos_creados

    @staticmethod
    def _validar_domicilio(
        documento: Documento, domicilio_data: Dict[str, Any] | None
    ) -> None:
        """
        Validar el cargo de domicilio según configuración del tipo de documento.
        """
        if DocumentoService._es_pedido_qr(documento):
            return
        req = documento.tipo_de_documento.cab_req_domicilio
        valor = Decimal("0")
        forma_pago_id = None

        if domicilio_data:
            valor = Decimal(str(domicilio_data.get("valor", 0) or 0))
            forma_pago_id = domicilio_data.get("forma_pago")

        if req == CabReqTipoDocumentoChoices.NO:
            if valor > 0:
                raise DocumentoDatosNoCuadranError(
                    mensaje="El tipo de documento no admite cargo de domicilio",
                    solucion="No envíe domicilio o configure el tipo de documento",
                )
            return

        if req == CabReqTipoDocumentoChoices.SI_REQUERIDO and valor <= 0:
            # Domicilio ya persistido en cabecera (registrar-domicilio / create).
            monto_doc = Decimal(str(getattr(documento, "domicilio_monto", 0) or 0))
            if getattr(documento, "domicilio_activo", False) and monto_doc > 0:
                return
            raise DocumentoDatosNoCuadranError(
                mensaje="El domicilio es obligatorio para este tipo de documento",
                solucion="Indique un valor de domicilio mayor a cero",
            )

        if valor <= 0:
            return

        if not forma_pago_id:
            raise DocumentoDatosNoCuadranError(
                mensaje="Debe indicar la forma de pago del domicilio",
                solucion="Envíe forma_pago dentro del objeto domicilio",
            )

        try:
            forma_pago = FormaDePago.objects.get(id=forma_pago_id)
        except FormaDePago.DoesNotExist:
            raise FormaPagoNotFoundError()

        if not forma_pago.activo:
            raise FormaPagoInactiveError()

    @staticmethod
    def _crear_pago_domicilio(
        documento: Documento,
        domicilio_data: Dict[str, Any] | None,
        user: "AbstractUser",
    ) -> DocumentoPago | None:
        """
        Crear registro de pago exclusivo para domicilio.
        """
        if not domicilio_data:
            return None

        valor = Decimal(str(domicilio_data.get("valor", 0) or 0))
        if valor <= 0:
            return None

        forma_pago_id = domicilio_data.get("forma_pago")
        if not forma_pago_id:
            return None

        return DocumentoPago.objects.create(
            documento=documento,
            forma_pago_id=forma_pago_id,
            valor_pago=valor,
            valor_cambio=None,
            valor_propina=Decimal("0"),
            es_domicilio=True,
            usuario=user,
        )

    @staticmethod
    def _leer_preferencias_imprimir_pago_documento(
        user: "AbstractUser",
    ) -> tuple[bool, bool]:
        """Preferencias POS al pagar: factura (FV) vs comprobante de pago.

        Crea registros en ``False`` si no existen. Como máximo uno en ``True``; si ambos
        quedaran ``True`` en BD, se corrige dejando solo FV.
        """
        fv_row, _ = UsuarioImprimirMarcado.objects.get_or_create(
            usuario=user,
            configuracion=UsuarioImprimirMarcadoConfiguracionChoices.PAGO_DOC_IMPRIMIR_FACTURA,
            defaults={"valor_booleano": False},
        )
        cp_row, _ = UsuarioImprimirMarcado.objects.get_or_create(
            usuario=user,
            configuracion=UsuarioImprimirMarcadoConfiguracionChoices.PAGO_DOC_IMPRIMIR_COMPROBANTE,
            defaults={"valor_booleano": False},
        )
        fv_val = (
            bool(fv_row.valor_booleano) if fv_row.valor_booleano is not None else False
        )
        cp_val = (
            bool(cp_row.valor_booleano) if cp_row.valor_booleano is not None else False
        )
        if fv_val and cp_val:
            cp_row.valor_booleano = False
            cp_row.save(update_fields=["valor_booleano"])
            return fv_val, False
        return fv_val, cp_val

    @staticmethod
    def _persistir_preferencia_imprimir_modo_pago_pos(
        user: "AbstractUser", modo_imprimir: str
    ) -> None:
        """
        Tras pago POS con ``imprimir=factura`` o ``imprimir=comprobante-pago``, deja
        exactamente una preferencia en ``True`` (la elegida) y la otra en ``False``.
        """
        if not modo_imprimir:
            return
        fv_row, _ = UsuarioImprimirMarcado.objects.get_or_create(
            usuario=user,
            configuracion=UsuarioImprimirMarcadoConfiguracionChoices.PAGO_DOC_IMPRIMIR_FACTURA,
            defaults={"valor_booleano": False},
        )
        cp_row, _ = UsuarioImprimirMarcado.objects.get_or_create(
            usuario=user,
            configuracion=UsuarioImprimirMarcadoConfiguracionChoices.PAGO_DOC_IMPRIMIR_COMPROBANTE,
            defaults={"valor_booleano": False},
        )
        if modo_imprimir == "factura":
            fv_row.valor_booleano = True
            cp_row.valor_booleano = False
        elif modo_imprimir == "comprobante-pago":
            fv_row.valor_booleano = False
            cp_row.valor_booleano = True
        else:
            return
        fv_row.save(update_fields=["valor_booleano"])
        cp_row.save(update_fields=["valor_booleano"])

    @staticmethod
    def _guardar_preferencia_imprimir(user: "AbstractUser", imprimir: bool) -> None:
        """
        Guardar preferencia de impresión del usuario.
        """
        usuario_imprimir, created = UsuarioImprimirMarcado.objects.get_or_create(
            usuario=user,
            configuracion=UsuarioImprimirMarcadoConfiguracionChoices.IMPRIMIR_MARCADO,
            defaults={"valor_booleano": imprimir},
        )
        if not created:
            usuario_imprimir.valor_booleano = imprimir
            usuario_imprimir.save(update_fields=["valor_booleano"])

    @staticmethod
    def _registrar_log_pago(
        request, documento: Documento, pagos_creados: List[DocumentoPago]
    ) -> None:
        """
        Registrar log de auditoría del pago.
        """
        from ewoa.audit.utils import create_log_manual

        # Construir mensaje con los pagos
        pagos_desc = ", ".join(
            [
                f"{pago.forma_pago.descripcion}: ${pago.valor_pago}"
                for pago in pagos_creados
            ]
        )
        observacion = f"Paga el documento: Pagos: [{pagos_desc}]"

        create_log_manual(
            request=request,
            action_description=observacion,
            additional_data={
                "origen": "Documento Inventarios",
                "identificador": f"{documento.tipo_de_documento.codigo} - {documento.prefijo} - {documento.numero_documento}",
                "accion": "Pagar",
            },
        )

    @staticmethod
    def _revertir_interfaz_si_aplica(
        user: "AbstractUser", documento: Documento
    ) -> None:
        if documento.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO:
            try:
                DocumentoInterfazCxcService().revertir_interfaz(user, documento.id)
            except DocumentoInterfazCxcConMovimientosError as exc:
                raise DocumentoInvalidDataError(
                    mensaje="Documento tiene abonos realizados en CxC.",
                    solucion="Revierta o anule primero los movimientos CxC para reaperturar/revertir.",
                    error_code="DOCINV_030",
                ) from exc

        if documento.estado_interfaz_cxp == EstadoInterfazCxpChoices.INTERFAZADO:
            try:
                DocumentoInterfazCxpService().revertir_interfaz(user, documento.id)
            except CxpError as exc:
                code = (
                    exc.detail.get("errors", [{}])[0].get("code")
                    if isinstance(exc.detail, dict)
                    else None
                )
                if code == "CXPINT_022":
                    raise DocumentoInvalidDataError(
                        mensaje="Documento tiene pagos realizados en CxP.",
                        solucion="Revierta o anule primero los egresos CxP para reaperturar/revertir.",
                        error_code="DOCINV_040",
                    ) from exc
                raise

    @staticmethod
    @atomic_tenant
    def cerrar_edicion(user: "AbstractUser", documento_id: int) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "update")
        try:
            documento = (
                Documento.objects.select_for_update()
                .select_related("tipo_de_documento")
                .get(id=documento_id)
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        if documento.anulado:
            raise DocumentoAnuladoError(accion="cerrar edición")
        if documento.estado_edicion == EstadoEdicionChoices.EDICION_CERRADA:
            raise DocumentoDeleteError(
                mensaje="Documento Cerrado.",
                solucion="El documento ya se encuentra cerrado.",
            )
        if not DocumentoService._documento_tiene_lineas_detalle(documento):
            raise DocumentoItemSinItemsError()

        from ewoa.inventory.services.correo_factura_compra.guards import (
            validar_factura_correo_para_cierre_contable,
        )

        validar_factura_correo_para_cierre_contable(documento)

        documento.estado_edicion = EstadoEdicionChoices.EDICION_CERRADA
        documento.save(update_fields=["estado_edicion", "updated_at"])
        from ewoa.inventory.services.separado_documento_service import (
            SeparadoDocumentoService,
        )
        from ewoa.inventory.services.separado_inventario_service import (
            SeparadoInventarioService,
        )

        SeparadoDocumentoService.inicializar_estado_al_cerrar_edicion(documento)
        SeparadoInventarioService.comprometer_documento_cerrado(documento)
        try:
            from ewoa.inventory.services.retenciones import (
                RetencionesAutomaticasService,
            )
            from ewoa.inventory.services.retenciones.orquestador import (
                RetencionOrquestadorError,
            )

            RetencionesAutomaticasService.ejecutar_si_aplica(documento)
            documento.refresh_from_db(
                fields=["tot_valor_retefuente", "tot_valor_reteica"]
            )
        except RetencionOrquestadorError as exc:
            logger.exception(
                "Orquestador retenciones falló al cerrar documento %s",
                documento.id,
            )
            raise DocumentoInvalidDataError(
                mensaje=(
                    "No se pudieron calcular las retenciones automáticas "
                    f"al cerrar el documento: {getattr(exc, 'motivo', None) or exc}"
                ),
                solucion=(
                    "Revisar logs de retención del documento o capturar "
                    "RF/RI manualmente y reintentar el cierre."
                ),
                error_code="DOCINV_RET_001",
            ) from exc
        except Exception as exc:
            logger.exception(
                "Orquestador retenciones falló al cerrar documento %s",
                documento.id,
            )
            raise DocumentoInvalidDataError(
                mensaje=(
                    "Error inesperado en retenciones automáticas al cerrar: " f"{exc}"
                ),
                solucion="Revisar logs del servidor y reintentar el cierre.",
                error_code="DOCINV_RET_001",
            ) from exc
        interfaz = DocumentoService._interfazar_cxc_cxp_si_aplica(user, documento)
        contabilidad = DocumentoInterfazContabilidadService.encolar_si_aplica(
            user, documento, momento="cerrar"
        )
        from ewoa.contabilidad.services.erp_pyme_envio_service import (
            ErpPymeEnvioService,
        )

        erp_pyme = ErpPymeEnvioService.enviar_documento_inventario_si_aplica(
            user, documento
        )
        documento.refresh_from_db()
        return {
            "message": "Edición del documento cerrada exitosamente",
            "data": {
                "documento": documento.id,
                "estado_edicion": int(documento.estado_edicion),
                "estado_interfaz_cxc": int(documento.estado_interfaz_cxc),
                "estado_interfaz_cxp": int(documento.estado_interfaz_cxp),
                "estado_interfaz_contabilidad": int(
                    documento.estado_interfaz_contabilidad
                ),
                "interfaz": interfaz,
                "contabilidad": contabilidad,
                "erp_pyme": erp_pyme,
            },
        }

    @staticmethod
    @atomic_tenant
    def abrir_edicion(user: "AbstractUser", documento_id: int) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "update")
        try:
            documento = (
                Documento.objects.select_for_update()
                .select_related("tipo_de_documento")
                .get(id=documento_id)
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        if documento.estado_edicion == EstadoEdicionChoices.EN_EDICION:
            raise DocumentoDeleteError(
                mensaje="Documento ya está abierto.",
                solucion="El documento ya se encuentra en edición.",
            )

        DocumentoService._validar_documento_no_enviado_erp_pyme(
            documento, "abrir edición"
        )

        from ewoa.inventory.models.documentos import EstadoSeparadoChoices
        from ewoa.inventory.services.separado_documento_service import (
            SeparadoDocumentoService,
        )

        if (
            SeparadoDocumentoService.es_documento_separado(documento)
            and documento.estado_separado == EstadoSeparadoChoices.FACTURADO
        ):
            raise DocumentoDeleteError(
                mensaje="El separado ya fue facturado.",
                solucion="Anule la factura de venta vinculada antes de reabrir.",
            )

        DocumentoService._revertir_interfaz_si_aplica(user, documento)

        documento.estado_edicion = EstadoEdicionChoices.EN_EDICION
        if documento.es_pagado():
            DocumentoService.revertir_pago(user, documento.id)
        documento.save(update_fields=["estado_edicion", "updated_at"])
        return {
            "message": "Edición del documento abierta exitosamente",
            "data": {
                "documento": documento.id,
                "estado_edicion": int(documento.estado_edicion),
                "estado_interfaz_cxc": int(documento.estado_interfaz_cxc),
                "estado_interfaz_cxp": int(documento.estado_interfaz_cxp),
            },
        }

    @staticmethod
    @atomic_tenant
    def revertir_pago(
        user: "AbstractUser", documento_id: int, request=None
    ) -> Dict[str, Any]:
        """Revertir el pago de un documento.

        Args:
            user: Usuario autenticado
            documento_id: ID del documento a revertir pago
            request: Request HTTP (opcional, para log)

        Returns:
            Dict con confirmación de reversión

        Raises:
            DocumentoPagarPermissionError: Si no tiene permisos
            DocumentoNotFoundError: Si el documento no existe
            DocumentoAnuladoError: Si el documento está anulado
            DocumentoNoPagadoError: Si el documento no está pagado
        """
        try:
            # Validar permisos
            DocumentoService.validate_permissions_pagar_documento(user, "delete")

            # Validar y obtener documento
            try:
                documento = (
                    Documento.objects.select_for_update()
                    .select_related("tipo_de_documento")
                    .get(id=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            # Validar reglas de negocio
            if documento.esta_anulado():
                raise DocumentoAnuladoError(accion="revertir pago")

            if not documento.es_pagado():
                raise DocumentoNoPagadoError(
                    tipo_documento=documento.tipo_de_documento.codigo,
                    prefijo=documento.prefijo,
                    numero_documento=documento.numero_documento,
                )

            DocumentoService._revertir_interfaz_si_aplica(user, documento)

            # Eliminar pagos
            DocumentoPago.objects.filter(documento=documento).delete()

            # Quitar bolsas del total (quedaron al pagar la primera vez)
            DocumentoService._quitar_bolsas_del_total_documento(documento)
            DocumentoService._quitar_flete_del_total_documento(documento)

            # Cambiar estado de pago a sin pagar y habilitar edición
            documento.estado_pago = EstadoPagoChoices.SIN_PAGAR
            documento.estado_edicion = EstadoEdicionChoices.EN_EDICION
            documento.save(
                update_fields=[
                    "estado_pago",
                    "estado_edicion",
                    "updated_at",
                    "tot_gran_total",
                    "cantidad_de_bolsas",
                    "valor_unitario_bolsa",
                    "valor_total_bolsas",
                    "valor_flete",
                ]
            )

            # Registrar log
            if request:
                DocumentoService._registrar_log_revertir_pago(request, documento)

            return {
                "message": "Pago del documento revertido exitosamente",
                "data": {
                    "documento": documento.id,
                },
            }

        except (
            DocumentoPagarPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNoPagadoError,
            DocumentoInvalidDataError,
            CxpError,
        ):
            raise
        except Exception as exc:
            raise DocumentoDeleteError(mensaje=str(exc)) from exc

    @staticmethod
    def _registrar_log_revertir_pago(request, documento: Documento) -> None:
        """
        Registrar log de auditoría de reversión de pago.
        """
        from ewoa.audit.utils import create_log_manual

        observacion = "Revirtió el pago el documento"

        create_log_manual(
            request=request,
            action_description=observacion,
            additional_data={
                "origen": "Documento Inventarios",
                "identificador": f"{documento.tipo_de_documento.codigo} - {documento.prefijo} - {documento.numero_documento}",
                "accion": "Pagar",
            },
        )

    @staticmethod
    def verificar_recalcular_totales(
        user: "AbstractUser",
        data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Ejecutar el proceso de verificación y recálculo de totales de documentos.

        Args:
            user: Usuario que ejecuta el proceso
            data: Datos del request con:
                - anio: Año del período (requerido)
                - mes: Mes del período (requerido)
                - tipos_documento: Lista de IDs de tipos de documento (requerido)
                - modo_corregir: Boolean, True = Verifica y corrige, False = Solo verifica

        Returns:
            Dict con los resultados de la verificación
        """

        try:
            # Validar permisos
            DocumentoService.validate_permissions(user, "update")

            # Validar campos requeridos
            anio = data.get("anio")
            mes = data.get("mes")
            tipos_documento = data.get("tipos_documento")
            modo_corregir = data.get("modo_corregir", False)

            # Validar año
            if anio is None:
                raise DocumentoRequiredFieldError(campo="anio")
            try:
                anio = int(anio)
                if anio < 1900 or anio > 3000:
                    raise DocumentoInvalidDataError(
                        mensaje=f"Año debe estar entre 1900 y 3000. Valor recibido: {anio}",
                        error_code="VERIFTOT_004",
                    )
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="Año debe ser un número entero válido",
                    error_code="VERIFTOT_004",
                )

            # Validar mes
            if mes is None:
                raise DocumentoRequiredFieldError(campo="mes")
            try:
                mes = int(mes)
                if mes < 1 or mes > 12:
                    raise DocumentoInvalidDataError(
                        mensaje=f"Mes debe estar entre 1 y 12. Valor recibido: {mes}",
                        error_code="VERIFTOT_005",
                    )
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="Mes debe ser un número entero válido",
                    error_code="VERIFTOT_005",
                )

            # Validar tipos_documento
            if (
                not tipos_documento
                or not isinstance(tipos_documento, list)
                or len(tipos_documento) == 0
            ):
                raise DocumentoRequiredFieldError(campo="tipos_documento")
            try:
                tipos_documento = [int(td) for td in tipos_documento]
                if any(td <= 0 for td in tipos_documento):
                    raise DocumentoInvalidDataError(
                        mensaje="Los IDs de tipos de documento deben ser números enteros positivos",
                        error_code="VERIFTOT_006",
                    )
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="tipos_documento debe ser una lista de números enteros válidos",
                    error_code="VERIFTOT_006",
                )

            # Validar modo_corregir
            if not isinstance(modo_corregir, bool):
                try:
                    modo_corregir = bool(modo_corregir)
                except (ValueError, TypeError):
                    raise DocumentoInvalidDataError(
                        mensaje="modo_corregir debe ser un valor booleano",
                        error_code="VERIFTOT_007",
                    )

            # Ejecutar función SQL en la BD de la empresa del usuario
            empresa = getattr(user, "empresa", None)
            if not empresa:
                raise DocumentoInvalidDataError(
                    mensaje="Usuario sin empresa asignada",
                    error_code="VERIFTOT_008",
                )
            db_alias = get_company_db_name(empresa.id)
            if not db_alias or db_alias not in connections:
                raise DocumentoInvalidDataError(
                    mensaje="Base de datos de la empresa no disponible",
                    error_code="VERIFTOT_009",
                )
            with transaction.atomic(using=db_alias):
                with connections[db_alias].cursor() as cursor:
                    try:
                        # Siempre obtenemos el detalle de diferencias primero
                        detalle = []
                        cursor.execute(
                            """
                            SELECT * FROM fn_verificar_totales_documentos_detalle(
                                %s::INTEGER,
                                %s::INTEGER,
                                %s::BIGINT[]
                            )
                            """,
                            [anio, mes, tipos_documento],
                        )
                        rows = cursor.fetchall()
                        for row in rows:
                            detalle.append(
                                {
                                    "tipo_documento": row[0] or "",
                                    "prefijo": row[1] or "",
                                    "numero": row[2],
                                    "campo": row[3],
                                    "valor_actual": float(row[4]) if row[4] else 0,
                                    "valor_calculado": float(row[5]) if row[5] else 0,
                                }
                            )
                        # Ejecutar la función almacenada con tipos explícitos
                        cursor.execute(
                            """
                            SELECT * FROM fn_verificar_recalcular_totales_documentos(
                                %s::INTEGER,
                                %s::INTEGER,
                                %s::BIGINT[],
                                %s::BOOLEAN,
                                %s::BIGINT
                            )
                            """,
                            [
                                anio,
                                mes,
                                tipos_documento,
                                modo_corregir,
                                user.id,
                            ],
                        )

                        # Obtener resultados
                        result = cursor.fetchone()
                        documentos_revisados = result[0] if result else 0
                        documentos_corregidos = result[1] if result else 0

                        # Contar documentos únicos con diferencias del detalle
                        docs_con_diferencias = len(
                            set(
                                (d["tipo_documento"], d["prefijo"], d["numero"])
                                for d in detalle
                            )
                        )

                        # Si solo verificamos, documentos_corregidos representa docs con diferencias
                        if not modo_corregir:
                            documentos_corregidos = docs_con_diferencias

                    except DatabaseError as e:
                        # Capturar errores específicos de la función SQL
                        error_msg = str(e)

                        # Verificar si es un error de período no existe
                        if (
                            "no existe" in error_msg.lower()
                            or "does not exist" in error_msg.lower()
                        ):
                            if (
                                "período" in error_msg.lower()
                                or "periodo" in error_msg.lower()
                            ):
                                raise VerificacionTotalesPeriodoNoExisteError(
                                    anio=anio, mes=mes
                                )
                            # Función SQL no existe = triggers no instalados en esta empresa
                            if "function" in error_msg.lower():
                                empresa_id = getattr(
                                    getattr(user, "empresa", None), "id", None
                                )
                                solucion = (
                                    f"Los procedimientos de verificación no están instalados en esta empresa. "
                                    f"Ejecute en el servidor (contenedor ERP): python manage.py instalar_triggers_empresa {empresa_id}"
                                    if empresa_id
                                    else "Los procedimientos no están instalados. Contacte al administrador para ejecutar instalar_triggers_empresa con el ID de la empresa."
                                )
                                raise VerificacionTotalesErrorInesperadoError(
                                    mensaje=f"Error al ejecutar verificación de totales: {error_msg}",
                                    solucion=solucion,
                                )

                        # Verificar si es un error de período cerrado
                        if (
                            "período" in error_msg.lower()
                            or "periodo" in error_msg.lower()
                        ) and (
                            "está cerrado" in error_msg.lower()
                            or "cerrado" in error_msg.lower()
                        ):
                            raise VerificacionTotalesPeriodoCerradoError(
                                anio=anio, mes=mes
                            )

                        # Error inesperado
                        raise VerificacionTotalesErrorInesperadoError(
                            mensaje=f"Error al ejecutar verificación de totales: {error_msg}"
                        )

            return {
                "message": "Verificación de totales realizada",
                "data": [
                    {
                        "documentos_revisados": documentos_revisados,
                        "documentos_corregidos": documentos_corregidos,
                        "detalle": detalle,
                    }
                ],
            }

        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoInvalidDataError,
            VerificacionTotalesPeriodoNoExisteError,
            VerificacionTotalesPeriodoCerradoError,
            VerificacionTotalesErrorInesperadoError,
        ):
            raise
        except Exception as e:
            raise VerificacionTotalesErrorInesperadoError(
                mensaje=f"Error inesperado: {str(e)}"
            )
