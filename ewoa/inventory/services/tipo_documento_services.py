from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple, Union

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError, RestrictedError

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_tipo_documento import (
    TipoDocumentoAlreadyExistsError,
    TipoDocumentoCreateError,
    TipoDocumentoDeleteError,
    TipoDocumentoDuplicateError,
    TipoDocumentoInUseError,
    TipoDocumentoNotFoundError,
    TipoDocumentoPermissionError,
    TipoDocumentoRequiredFieldError,
    TipoDocumentoUpdateError,
    TipoDocumentoValidationError,
)
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.tipo_documento import (
    TipoDocumento,
    TipoDocumentoConfiguracion,
    TipoDocumentoValorPredeterminado,
)
from ewoa.inventory.serializers.tipo_documento import TipoDocumentoSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class TipoDocumentoService:
    """
    Servicio para manejar la lógica de negocio de TipoDocumento.
    """

    _FK_TIPO_DOCUMENTO_FIELDS = (
        "tipo_operacion_dian",
        "motivo_nota_dian",
        "kit_tipo_documento",
    )

    _CAMPOS_CAB_REQ_CONFIGURABLES = (
        "cab_req_forma_pago",
        "cab_req_tercero",
        "cab_req_dir_despacho",
        "cab_req_documento_externo",
        "cab_req_vendedor",
        "cab_req_inc_bolsa",
        "cab_req_domicilio",
        "cab_req_propina",
        "cab_req_flete",
        "cab_req_orden_de_compra",
        "cab_req_contrato",
        "cab_req_operador_crediticio",
    )

    @staticmethod
    def _procesar_valor_configuracion(
        config_value: Any,
    ) -> Tuple[Optional[str], Optional[int], Optional[bool]]:
        """Procesar valor de configuración y retornar valor_texto, valor_numerico y
        valor_booleano.

        Convierte strings que representan booleanos ("true", "false", "1", "0") a booleanos reales
        para mantener consistencia en el almacenamiento.

        Args:
            config_value: Valor de configuración (bool, int, str, etc.)

        Returns:
            Tupla con (valor_texto, valor_numerico, valor_booleano)
        """
        # Si ya es booleano, retornar directamente
        if isinstance(config_value, bool):
            return None, None, config_value

        # Si es string que representa booleano, convertir a booleano
        if isinstance(config_value, str):
            config_value_lower = config_value.strip().lower()
            if config_value_lower in ("true", "1", "yes", "si", "sí"):
                return None, None, True
            if config_value_lower in ("false", "0", "no"):
                return None, None, False

        # Si es entero, retornar como numérico
        if isinstance(config_value, int):
            return None, config_value, None

        # Para cualquier otro tipo, convertir a string
        return str(config_value), None, None

    @staticmethod
    def _procesar_configuracion_desde_db(config) -> Optional[Union[bool, int, str]]:
        """Procesar configuración desde la base de datos para respuesta.

        Regla de negocio - Prioridad de valores:
        Una configuración puede tener múltiples tipos de valores (booleano, numérico, texto),
        pero solo se retorna uno siguiendo este orden de prioridad:

        1. **Booleano** (mayor prioridad): Si `valor_booleano` tiene un valor (True/False),
           se retorna ese valor directamente, ignorando numérico y texto.

        2. **Numérico** (prioridad media): Si `valor_booleano` es None pero `valor_numerico`
           tiene un valor, se retorna ese número, ignorando texto.

        3. **Texto** (menor prioridad): Si ambos `valor_booleano` y `valor_numerico` son None,
           se procesa `valor_texto`. Si el texto es "true" o "false" (case-insensitive),
           se convierte a booleano, de lo contrario se retorna el texto tal cual.

        Args:
            config: Instancia de TipoDocumentoConfiguracion con los valores a procesar.

        Returns:
            El valor procesado según la prioridad, o None si no hay ningún valor configurado.
        """
        # Prioridad: booleano > numérico > texto
        if config.valor_booleano is not None:
            return config.valor_booleano

        if config.valor_numerico is not None:
            return config.valor_numerico

        if config.valor_texto is not None and config.valor_texto != "":
            # Intentar convertir strings "true"/"false" a booleanos
            if config.valor_texto.lower() in ["true", "false"]:
                return config.valor_texto.lower() == "true"
            return config.valor_texto

        return None

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        if not user.is_authenticated:
            raise TipoDocumentoPermissionError()

        permission_map = {
            "create": "inventory.add_tipodocumento",
            "read": "inventory.view_tipodocumento",
            "update": "inventory.change_tipodocumento",
            "delete": "inventory.delete_tipodocumento",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TipoDocumentoPermissionError()

    @staticmethod
    def get_required_fields_for_create() -> List[str]:
        """
        Obtener campos requeridos para CREATE.
        """
        return [
            "descripcion",
            "naturaleza",
            "clase_documento",
            "afecta_inventario",
            "requiere_cantidad",
            "toma_costo_promedio",
            "control_precio_venta",
            "cab_req_forma_pago",
            "cab_req_tercero",
            "cab_req_dir_despacho",
            "cab_req_patron_contable",
            "cab_req_documento_externo",
            "cab_req_vendedor",
            "cab_req_inc_bolsa",
            "cab_req_propina",
            "cab_req_domicilio",
            "cab_req_flete",
            "cab_req_orden_de_compra",
            "cab_req_contrato",
            "cab_req_observacion",
            "cab_req_operador_crediticio",
            "det_req_tarifa_iva",
            "det_req_tarifa_impoconsumo",
            "det_req_descuento_porcentaje",
            "det_req_descuento_dinero",
            "det_req_vendedor",
            "det_req_centro_de_costo",
            "det_req_tercero01",
            "det_req_observacion",
        ]

    @staticmethod
    def get_required_fields_for_update() -> List[str]:
        """
        Obtener campos requeridos para UPDATE (incluye activo)
        """
        fields = TipoDocumentoService.get_required_fields_for_create()
        fields.append("activo")
        return fields

    @staticmethod
    def validate_required_fields(
        data: Dict[str, Any], operation: str = "create"
    ) -> None:
        """
        Validar campos requeridos según la operación.
        """
        if operation == "update":
            required_fields = TipoDocumentoService.get_required_fields_for_update()
        else:
            required_fields = TipoDocumentoService.get_required_fields_for_create()

        for field in required_fields:
            if not data.get(field) and data.get(field) != 0:
                raise TipoDocumentoRequiredFieldError(campo=field)

    @staticmethod
    def validate_unique_fields(data: Dict[str, Any], exclude_id: int = None) -> None:
        """Validar campos únicos.

        Valida primero código (más crítico), luego descripción.
        """
        # Validar código primero (más crítico)
        if data.get("codigo"):
            queryset = TipoDocumento.objects.filter(codigo__iexact=data["codigo"])
            if exclude_id:
                queryset = queryset.exclude(id=exclude_id)

            if queryset.exists():
                raise TipoDocumentoAlreadyExistsError(campo="codigo")

        # Validar descripción después
        if data.get("descripcion"):
            queryset = TipoDocumento.objects.filter(
                descripcion__iexact=data["descripcion"]
            )
            if exclude_id:
                queryset = queryset.exclude(id=exclude_id)

            if queryset.exists():
                raise TipoDocumentoAlreadyExistsError(campo="descripcion")

    @staticmethod
    def validate_business_rules(
        data: Dict[str, Any], *, exclude_id: Optional[int] = None
    ) -> None:
        """
        Validar reglas de negocio específicas.
        """
        TipoDocumentoService._convertir_tipos_datos(data)
        TipoDocumentoService._normalizar_parametros_por_clase(data)
        TipoDocumentoService._normalizar_produccion_kit_toma_costo(
            data, exclude_id=exclude_id
        )
        TipoDocumentoService._validar_naturaleza(data)
        TipoDocumentoService._validar_clase_documento_naturaleza(data)
        TipoDocumentoService._validar_clase_documento_ventas(data)
        TipoDocumentoService._validar_clase_documento_compras(data)
        TipoDocumentoService._validar_modo_interfaz_cxc(data)
        TipoDocumentoService._validar_modo_interfaz_cxp(data)
        TipoDocumentoService._validar_modo_interfaz_contabilidad(data)
        TipoDocumentoService._validar_control_precio_venta(data)
        TipoDocumentoService._validar_toma_costo_promedio(data)
        TipoDocumentoService._validar_kit_generar_consumo(data, exclude_id=exclude_id)
        TipoDocumentoService._validar_cab_req_operador_crediticio(data)
        TipoDocumentoService._validar_simplificacion_parametros(data)

    @staticmethod
    def _validar_cab_req_operador_crediticio(data: Dict[str, Any]) -> None:
        """
        Solo 0 (No) u 2 (Si opcional); el valor 1 (requerido) no aplica.
        """
        val = data.get("cab_req_operador_crediticio")
        if val is None:
            return
        try:
            v = int(val)
        except (TypeError, ValueError):
            raise TipoDocumentoValidationError(
                campo="cab_req_operador_crediticio",
                mensaje="Valor numérico inválido",
                solucion="Use 0 (No) o 2 (Si opcional)",
            )
        if v not in (0, 2):
            raise TipoDocumentoValidationError(
                campo="cab_req_operador_crediticio",
                mensaje="Solo se permiten 0 (No) u 2 (Si opcional)",
                solucion="No use 1 (requerido) para operador crediticio",
            )
        data["cab_req_operador_crediticio"] = v

    @staticmethod
    def _aplicar_naturaleza_y_costo_por_clase(
        data: Dict[str, Any], clase_documento: int
    ) -> None:
        C = TipoDocumentoConstants
        reglas_naturaleza = C.get_clase_naturaleza_rules()
        if clase_documento in reglas_naturaleza:
            data["naturaleza"] = reglas_naturaleza[clase_documento]
        if clase_documento in C.get_clases_con_costo_y_precio_venta():
            data["toma_costo_promedio"] = True
            data["control_precio_venta"] = True
        if clase_documento == C.CLASE_COTIZACION_VENTA:
            data["afecta_inventario"] = False
        if clase_documento == C.CLASE_SEPARADO_VENTA:
            data["afecta_inventario"] = False
            data["compromete_inventario"] = True
            data["toma_costo_promedio"] = False
            data["control_precio_venta"] = True
            data["cab_req_forma_pago"] = C.CAB_REQ_SI_MULTIPLE
            data["cab_req_tercero"] = C.CAB_REQ_SI_REQUERIDO
            data["cab_req_vendedor"] = C.CAB_REQ_SI_REQUERIDO
        if clase_documento in (
            C.CLASE_FACTURA_COMPRA,
            C.CLASE_NC_FACTURA_COMPRA,
            C.CLASE_ND_FACTURA_COMPRA,
            C.CLASE_DOC_SOPORTE,
            C.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        ):
            data["toma_costo_promedio"] = False
            data["control_precio_venta"] = False
        if clase_documento in C.get_clases_sin_documento_electronico():
            data["es_documento_electronico"] = False
        if clase_documento == C.CLASE_ORDEN_COMPRA:
            data["control_precio_venta"] = False

    @staticmethod
    def _aplicar_cab_req_por_clase(data: Dict[str, Any], clase_documento: int) -> None:
        C = TipoDocumentoConstants
        if clase_documento == C.CLASE_FACTURA_VENTA:
            data["cab_req_tercero"] = C.CAB_REQ_SI_REQUERIDO
            if data.get("cab_req_forma_pago") not in (
                C.CAB_REQ_SI_UNICO,
                C.CAB_REQ_SI_MULTIPLE,
            ):
                data["cab_req_forma_pago"] = C.CAB_REQ_SI_UNICO
        if clase_documento in C.get_clases_venta():
            data["cab_req_tercero"] = C.CAB_REQ_SI_REQUERIDO
        if clase_documento in (
            C.CLASE_FACTURA_COMPRA,
            C.CLASE_NC_FACTURA_COMPRA,
            C.CLASE_ND_FACTURA_COMPRA,
        ):
            data["cab_req_tercero"] = C.CAB_REQ_SI_REQUERIDO
        if clase_documento in C.get_clases_compra_doc_externo_requerido():
            data["cab_req_documento_externo"] = C.CAB_REQ_SI_REQUERIDO
        if clase_documento in (
            C.CLASE_DOC_SOPORTE,
            C.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        ):
            data["cab_req_tercero"] = C.CAB_REQ_SI_REQUERIDO
        if clase_documento in C.get_clases_con_observacion_simplificada():
            if int(data.get("cab_req_observacion") or 0) == 0:
                data["cab_req_observacion"] = C.CAB_REQ_SI_REQUERIDO

    @staticmethod
    def _limpiar_campos_cabecera_ocultos_por_clase(
        data: Dict[str, Any], clase_documento: int
    ) -> None:
        cab_req_tercero = int(data.get("cab_req_tercero") or 0)
        for campo in TipoDocumentoService._CAMPOS_CAB_REQ_CONFIGURABLES:
            if TipoDocumentoService._campo_cabecera_debe_estar_oculto(
                clase_documento, campo, cab_req_tercero
            ):
                data[campo] = 0
        if cab_req_tercero == 0:
            data["cab_req_dir_despacho"] = 0
        if TipoDocumentoService._campo_cabecera_debe_estar_oculto(
            clase_documento, "cab_req_inc_bolsa", cab_req_tercero
        ):
            data["inc_bolsa_cantidad_sugerir"] = 0

    @staticmethod
    def _normalizar_parametros_por_clase(data: Dict[str, Any]) -> None:
        """
        Aplica valores fijos por clase (misma lógica que el front al cambiar clase).
        """
        clase_documento = data.get("clase_documento")
        if clase_documento is None:
            return
        clase_documento = int(clase_documento)
        TipoDocumentoService._aplicar_naturaleza_y_costo_por_clase(
            data, clase_documento
        )
        TipoDocumentoService._aplicar_cab_req_por_clase(data, clase_documento)
        TipoDocumentoService._limpiar_campos_cabecera_ocultos_por_clase(
            data, clase_documento
        )

    @staticmethod
    def _campo_oculto_flujo_ventas(clase_documento: int, campo: str) -> bool:
        if campo == "cab_req_orden_de_compra":
            return True
        if (
            clase_documento
            in (
                TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
                TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
            )
            and campo == "cab_req_contrato"
        ):
            return True
        if clase_documento in (
            TipoDocumentoConstants.CLASE_COTIZACION_VENTA,
            TipoDocumentoConstants.CLASE_PEDIDO_VENTA,
        ) and campo in (
            "cab_req_inc_bolsa",
            "cab_req_domicilio",
            "cab_req_propina",
            "cab_req_flete",
            "cab_req_contrato",
            "cab_req_operador_crediticio",
        ):
            return True
        return False

    @staticmethod
    def _campo_oculto_flujo_compras(clase_documento: int, campo: str) -> bool:
        if campo in (
            "cab_req_inc_bolsa",
            "cab_req_domicilio",
            "cab_req_propina",
            "cab_req_contrato",
            "cab_req_operador_crediticio",
        ):
            return True
        if (
            clase_documento
            in (
                TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
                TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
                TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
            )
            and campo == "cab_req_orden_de_compra"
        ):
            return True
        if (
            clase_documento == TipoDocumentoConstants.CLASE_ORDEN_COMPRA
            and campo == "cab_req_flete"
        ):
            return True
        return False

    @staticmethod
    def _es_tipo_documento_produccion_kit(
        data: Dict[str, Any], *, exclude_id: Optional[int] = None
    ) -> bool:
        """
        Producción de kits: entrada que genera documento de consumo.
        """
        kit = data.get("kit_generar_consumo")
        if kit is None and exclude_id is not None:
            kit = (
                TipoDocumento.objects.filter(id=exclude_id)
                .values_list("kit_generar_consumo", flat=True)
                .first()
            )
        if not kit:
            return False
        naturaleza = data.get("naturaleza")
        if naturaleza is None and exclude_id is not None:
            naturaleza = (
                TipoDocumento.objects.filter(id=exclude_id)
                .values_list("naturaleza", flat=True)
                .first()
            )
        return naturaleza == TipoDocumentoConstants.NATURALEZA_ENTRADA

    @staticmethod
    def _normalizar_produccion_kit_toma_costo(
        data: Dict[str, Any], *, exclude_id: Optional[int] = None
    ) -> None:
        if TipoDocumentoService._es_tipo_documento_produccion_kit(
            data, exclude_id=exclude_id
        ):
            data["toma_costo_promedio"] = False

    @staticmethod
    def _campo_cabecera_debe_estar_oculto(
        clase_documento: int, campo: str, cab_req_tercero: int
    ) -> bool:
        if campo == "cab_req_observacion":
            return True
        if campo == "cab_req_dir_despacho" and cab_req_tercero == 0:
            return True
        if clase_documento in TipoDocumentoConstants.get_clases_flujo_ventas():
            return TipoDocumentoService._campo_oculto_flujo_ventas(
                clase_documento, campo
            )
        if clase_documento in TipoDocumentoConstants.get_clases_flujo_compras():
            return TipoDocumentoService._campo_oculto_flujo_compras(
                clase_documento, campo
            )
        if clase_documento == TipoDocumentoConstants.CLASE_MOVIMIENTO:
            return campo in (
                "cab_req_inc_bolsa",
                "cab_req_domicilio",
                "cab_req_propina",
                "cab_req_flete",
                "cab_req_orden_de_compra",
                "cab_req_contrato",
                "cab_req_operador_crediticio",
            )
        return False

    @staticmethod
    def _validar_electronico_cotizacion_simplificacion(
        data: Dict[str, Any], clase_documento: int, clase_display: str
    ) -> None:
        if data.get("es_documento_electronico") and clase_documento in (
            TipoDocumentoConstants.get_clases_sin_documento_electronico()
        ):
            raise TipoDocumentoValidationError(
                campo="es_documento_electronico",
                mensaje=f"{clase_display} no permite documento electrónico",
                solucion="Desactive 'Es Documento Electrónico' para esta clase",
            )
        if clase_documento == TipoDocumentoConstants.CLASE_COTIZACION_VENTA:
            if data.get("afecta_inventario"):
                raise TipoDocumentoValidationError(
                    campo="afecta_inventario",
                    mensaje=f"{clase_display} no debe afectar inventario",
                    solucion="Desactive 'Afecta Inventario' para cotización de venta",
                )
        if clase_documento == TipoDocumentoConstants.CLASE_SEPARADO_VENTA:
            if data.get("afecta_inventario"):
                raise TipoDocumentoValidationError(
                    campo="afecta_inventario",
                    mensaje=f"{clase_display} no descuenta stock físico",
                    solucion="Desactive 'Afecta Inventario' para separado",
                )
            if not data.get("compromete_inventario"):
                raise TipoDocumentoValidationError(
                    campo="compromete_inventario",
                    mensaje=f"{clase_display} debe comprometer inventario",
                    solucion="Active 'Compromete inventario' para separado",
                )

    @staticmethod
    def _validar_cab_req_obligatorios_simplificacion(
        data: Dict[str, Any], clase_documento: int, clase_display: str
    ) -> None:
        if clase_documento == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            cab_req_forma_pago = data.get("cab_req_forma_pago")
            if cab_req_forma_pago not in (
                TipoDocumentoConstants.CAB_REQ_SI_UNICO,
                TipoDocumentoConstants.CAB_REQ_SI_MULTIPLE,
            ):
                raise TipoDocumentoValidationError(
                    campo="cab_req_forma_pago",
                    mensaje=(
                        f"{clase_display} debe requerir forma de pago "
                        "única o múltiple"
                    ),
                    solucion="Seleccione 'Si único' o 'Si múltiple' en forma de pago",
                )
        clases_tercero_requerido = TipoDocumentoConstants.get_clases_venta() + [
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_DOC_SOPORTE,
            TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        ]
        if (
            clase_documento in clases_tercero_requerido
            and data.get("cab_req_tercero")
            != TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
        ):
            raise TipoDocumentoValidationError(
                campo="cab_req_tercero",
                mensaje=f"{clase_display} debe requerir tercero en la cabecera",
                solucion="Marque 'Requerir Tercero' como Si requerido",
            )
        if (
            clase_documento
            in TipoDocumentoConstants.get_clases_compra_doc_externo_requerido()
            and data.get("cab_req_documento_externo")
            != TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
        ):
            raise TipoDocumentoValidationError(
                campo="cab_req_documento_externo",
                mensaje=f"{clase_display} debe requerir documento externo",
                solucion="Marque 'Requiere Documento Externo' como Si requerido",
            )
        if clase_documento in (
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_DOC_SOPORTE,
            TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        ) and data.get("toma_costo_promedio"):
            raise TipoDocumentoValidationError(
                campo="toma_costo_promedio",
                mensaje=f"{clase_display} no debe tomar costo promedio",
                solucion="Desactive 'Tomar Costo Promedio' para esta clase",
            )

    @staticmethod
    def _validar_campos_cabecera_visibles_simplificacion(
        data: Dict[str, Any],
        clase_documento: int,
        clase_display: str,
        cab_req_tercero: int,
    ) -> None:
        if cab_req_tercero == 0 and int(data.get("cab_req_dir_despacho") or 0) != 0:
            raise TipoDocumentoValidationError(
                campo="cab_req_dir_despacho",
                mensaje="Si no requiere tercero, no debe solicitar dirección de despacho",
                solucion="Marque dirección de despacho en No o requiera tercero",
            )
        if (
            clase_documento
            in TipoDocumentoConstants.get_clases_con_observacion_simplificada()
            and int(data.get("cab_req_observacion") or 0) == 0
        ):
            raise TipoDocumentoValidationError(
                campo="cab_req_observacion",
                mensaje="La observación de cabecera siempre debe solicitarse",
                solucion="Marque 'Requiere Observación' como Si requerido u opcional",
            )
        for campo in TipoDocumentoService._CAMPOS_CAB_REQ_CONFIGURABLES:
            if (
                TipoDocumentoService._campo_cabecera_debe_estar_oculto(
                    clase_documento, campo, cab_req_tercero
                )
                and int(data.get(campo) or 0) != 0
            ):
                raise TipoDocumentoValidationError(
                    campo=campo,
                    mensaje=f"El campo {campo} no aplica para {clase_display}",
                    solucion="Deje el campo en No para esta clase de documento",
                )

    @staticmethod
    def _validar_simplificacion_parametros(data: Dict[str, Any]) -> None:
        clase_documento = data.get("clase_documento")
        if clase_documento is None:
            return
        clase_documento = int(clase_documento)
        clase_display = TipoDocumentoConstants.get_clase_documento_display(
            clase_documento
        )
        TipoDocumentoService._validar_electronico_cotizacion_simplificacion(
            data, clase_documento, clase_display
        )
        TipoDocumentoService._validar_cab_req_obligatorios_simplificacion(
            data, clase_documento, clase_display
        )
        cab_req_tercero = int(data.get("cab_req_tercero") or 0)
        TipoDocumentoService._validar_campos_cabecera_visibles_simplificacion(
            data, clase_documento, clase_display, cab_req_tercero
        )

    @staticmethod
    def _convertir_tipos_datos(data: Dict[str, Any]) -> None:
        """
        Convertir tipos de datos de strings a tipos correctos.
        """
        try:
            if isinstance(data.get("clase_documento"), str):
                data["clase_documento"] = int(data["clase_documento"])
            if isinstance(data.get("control_precio_venta"), str):
                data["control_precio_venta"] = (
                    data["control_precio_venta"].lower() == "true"
                )
            if isinstance(data.get("toma_costo_promedio"), str):
                data["toma_costo_promedio"] = (
                    data["toma_costo_promedio"].lower() == "true"
                )
            if isinstance(data.get("cab_req_tercero"), str):
                data["cab_req_tercero"] = int(data["cab_req_tercero"])
            if isinstance(data.get("cab_req_operador_crediticio"), str):
                data["cab_req_operador_crediticio"] = int(
                    data["cab_req_operador_crediticio"]
                )
            if isinstance(data.get("cab_req_forma_pago"), str):
                data["cab_req_forma_pago"] = int(data["cab_req_forma_pago"])
        except (ValueError, TypeError):
            raise TipoDocumentoValidationError(
                mensaje="Error en conversión de tipos de datos",
                solucion="Verificar que los datos numéricos sean válidos",
            )

    @staticmethod
    def _validar_naturaleza(data: Dict[str, Any]) -> None:
        """
        Validar que la naturaleza sea válida.
        """
        naturaleza = data.get("naturaleza")
        naturaleza_validas = [
            TipoDocumentoConstants.NATURALEZA_ENTRADA,
            TipoDocumentoConstants.NATURALEZA_SALIDA,
            TipoDocumentoConstants.NATURALEZA_TRASLADO,
        ]

        if naturaleza not in naturaleza_validas:
            naturaleza_display = TipoDocumentoConstants.get_naturaleza_display(
                naturaleza
            )

            raise TipoDocumentoValidationError(
                campo="naturaleza",
                mensaje=f"Naturaleza '{naturaleza_display}' no válida. Debe ser Entrada, Salida o Traslado",
                solucion="Proporcione una naturaleza válida: Entrada, Salida o Traslado",
            )

    @staticmethod
    def _validar_clase_documento_naturaleza(data: Dict[str, Any]) -> None:
        """
        Validar que la clase documento sea compatible con la naturaleza.
        """
        naturaleza = data.get("naturaleza")
        clase_documento = data.get("clase_documento")

        clase_naturaleza_rules = TipoDocumentoConstants.get_clase_naturaleza_rules()

        if clase_documento in clase_naturaleza_rules:
            expected_naturaleza = clase_naturaleza_rules[clase_documento]
            if naturaleza != expected_naturaleza:
                expected_display = TipoDocumentoConstants.get_naturaleza_display(
                    expected_naturaleza
                )
                received_display = TipoDocumentoConstants.get_naturaleza_display(
                    naturaleza
                )

                clase_documento_display = (
                    TipoDocumentoConstants.get_clase_documento_display(clase_documento)
                )
                raise TipoDocumentoValidationError(
                    campo="naturaleza",
                    mensaje=f"{clase_documento_display} requiere naturaleza {expected_display}, recibió {received_display}",
                    solucion=f"Para {clase_documento_display}, la naturaleza debe ser {expected_display}",
                )

    @staticmethod
    def _validar_clase_documento_ventas(data: Dict[str, Any]) -> None:
        """
        Validar reglas específicas para clases de venta (1,2,3)
        """
        clase_documento = data.get("clase_documento")
        toma_costo_promedio = data.get("toma_costo_promedio")
        control_precio_venta = data.get("control_precio_venta")
        cab_req_tercero = data.get("cab_req_tercero")

        clases_venta = TipoDocumentoConstants.get_clases_venta()
        clases_costo_precio = (
            TipoDocumentoConstants.get_clases_con_costo_y_precio_venta()
        )

        if clase_documento in clases_costo_precio:
            clase_documento_display = (
                TipoDocumentoConstants.get_clase_documento_display(clase_documento)
            )
            if not toma_costo_promedio:
                raise TipoDocumentoValidationError(
                    campo="toma costo promedio",
                    mensaje=f"{clase_documento_display} debe tomar costo promedio, pero está desactivado",
                    solucion=f"Para {clase_documento_display} debe activar 'Tomar Costo Promedio'",
                )
            if not control_precio_venta:
                raise TipoDocumentoValidationError(
                    campo="control de precio de venta",
                    mensaje=f"{clase_documento_display} debe controlar precio de venta, pero está desactivado",
                    solucion=f"Para {clase_documento_display} debe activar 'Control de Precio de Venta'",
                )

        if clase_documento in clases_venta:
            clase_documento_display = (
                TipoDocumentoConstants.get_clase_documento_display(clase_documento)
            )

            if cab_req_tercero != TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO:
                raise TipoDocumentoValidationError(
                    campo="cab_req_tercero",
                    mensaje=f"{clase_documento_display} debe requerir tercero en la cabecera",
                    solucion=f"Para {clase_documento_display} debe marcar 'Requerir Tercero' como obligatorio",
                )

    @staticmethod
    def _validar_clase_documento_compras(data: Dict[str, Any]) -> None:
        """
        Validar reglas específicas para clases de compra (4,5,6,7,8)
        """
        clase_documento = data.get("clase_documento")
        control_precio_venta = data.get("control_precio_venta")

        clases_compra = TipoDocumentoConstants.get_clases_compra()

        if clase_documento in clases_compra:
            clase_documento_display = (
                TipoDocumentoConstants.get_clase_documento_display(clase_documento)
            )

            if control_precio_venta:
                raise TipoDocumentoValidationError(
                    campo="control de precio de venta",
                    mensaje=f"{clase_documento_display} no puede controlar precio de venta",
                    solucion=f"Para {clase_documento_display} debe desactivar 'Control de Precio de Venta'",
                )

    @staticmethod
    def _validar_modo_interfaz_cxp(data: Dict[str, Any]) -> None:
        """
        modo_interfaz_cxp solo permitido para clases 4, 5 y 6.
        """
        modo_interfaz_cxp = data.get("modo_interfaz_cxp")
        clase_documento = data.get("clase_documento")

        if modo_interfaz_cxp in (None, "", 0):
            return

        try:
            modo_interfaz_cxp_int = int(modo_interfaz_cxp)
        except (TypeError, ValueError):
            raise TipoDocumentoValidationError(
                detail={
                    "message": "Datos no válidos",
                    "errors": [
                        {
                            "code": "TIPDINV_023",
                            "message": "El valor de modo_interfaz_cxp no es válido.",
                            "solution": "Use 0 (Sin interfaz) o 1 (Interfaz a CxP).",
                            "field": "modo_interfaz_cxp",
                        }
                    ],
                }
            ) from None

        if modo_interfaz_cxp_int not in (0, 1):
            raise TipoDocumentoValidationError(
                detail={
                    "message": "Datos no válidos",
                    "errors": [
                        {
                            "code": "TIPDINV_023",
                            "message": "El valor de modo_interfaz_cxp no es válido.",
                            "solution": "Use 0 (Sin interfaz) o 1 (Interfaz a CxP).",
                            "field": "modo_interfaz_cxp",
                        }
                    ],
                }
            )

        if modo_interfaz_cxp_int == 1 and clase_documento not in (
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
        ):
            raise TipoDocumentoValidationError(
                detail={
                    "message": "No es posible activar interfaz CxP para este tipo de documento.",
                    "errors": [
                        {
                            "code": "TIPDINV_023",
                            "message": (
                                "La interfaz CxP solo se puede activar en tipos de documento "
                                "de compra: Factura compra, Nota crédito compra o Nota débito compra."
                            ),
                            "solution": (
                                "Para guardar este tipo de documento, seleccione 'Sin interfaz' "
                                "en el campo 'Modo interfaz CxP'. "
                                "Si necesita enviarlo a CxP, cambie primero la clase del documento "
                                "a una de compra permitida."
                            ),
                            "field": "modo_interfaz_cxp",
                        }
                    ],
                }
            )

    @staticmethod
    def _validar_modo_interfaz_contabilidad(data: Dict[str, Any]) -> None:
        """
        modo_interfaz_contabilidad: 0 sin interfaz, 1 interfaz a contabilidad.
        """
        modo = data.get("modo_interfaz_contabilidad")
        if modo in (None, "", 0):
            return
        try:
            modo_int = int(modo)
        except (TypeError, ValueError):
            raise TipoDocumentoValidationError(
                detail={
                    "message": "No es posible guardar el modo de interfaz contabilidad.",
                    "errors": [
                        {
                            "code": "TIPDINV_024",
                            "message": "El valor de modo_interfaz_contabilidad no es válido.",
                            "solution": (
                                "Use 0 (Sin interfaz) o 1 (Interfaz a Contabilidad)."
                            ),
                            "field": "modo_interfaz_contabilidad",
                        }
                    ],
                }
            ) from None
        validos = {0, 1}
        if modo_int not in validos:
            raise TipoDocumentoValidationError(
                detail={
                    "message": "No es posible guardar el modo de interfaz contabilidad.",
                    "errors": [
                        {
                            "code": "TIPDINV_024",
                            "message": "El valor de modo_interfaz_contabilidad no es válido.",
                            "solution": (
                                "Use 0 (Sin interfaz) o 1 (Interfaz a Contabilidad)."
                            ),
                            "field": "modo_interfaz_contabilidad",
                        }
                    ],
                }
            )

    @staticmethod
    def _validar_modo_interfaz_cxc(data: Dict[str, Any]) -> None:
        """
        modo_interfaz_cxc solo se puede activar cuando:
        - clase_documento es 1, 2 o 3
        - cab_req_tercero es requerido
        - cab_req_forma_pago es único o múltiple
        """
        modo_interfaz_cxc = data.get("modo_interfaz_cxc")
        clase_documento = data.get("clase_documento")
        cab_req_tercero = data.get("cab_req_tercero")
        cab_req_forma_pago = data.get("cab_req_forma_pago")

        if modo_interfaz_cxc in (None, "", 0):
            return

        try:
            modo_interfaz_cxc_int = int(modo_interfaz_cxc)
        except (TypeError, ValueError):
            raise TipoDocumentoValidationError(
                detail={
                    "message": "No es posible guardar el modo de interfaz CxC.",
                    "errors": [
                        {
                            "code": "TIPDINV_020",
                            "message": "El valor de modo_interfaz_cxc no es válido.",
                            "solution": "Use 0 (Sin interfaz) o 1 (Interfaz a CxC).",
                            "field": "modo_interfaz_cxc",
                        }
                    ],
                }
            ) from None

        if modo_interfaz_cxc_int not in (0, 1):
            raise TipoDocumentoValidationError(
                detail={
                    "message": "No es posible guardar el modo de interfaz CxC.",
                    "errors": [
                        {
                            "code": "TIPDINV_020",
                            "message": "El valor de modo_interfaz_cxc no es válido.",
                            "solution": "Use 0 (Sin interfaz) o 1 (Interfaz a CxC).",
                            "field": "modo_interfaz_cxc",
                        }
                    ],
                }
            )

        if modo_interfaz_cxc_int != 1:
            return

        clases_permitidas = (
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        )
        if clase_documento not in clases_permitidas:
            raise TipoDocumentoValidationError(
                detail={
                    "message": "No es posible activar interfaz CxC para este tipo de documento.",
                    "errors": [
                        {
                            "code": "TIPDINV_020",
                            "message": (
                                "La interfaz CxC solo se puede activar en tipos de documento "
                                "de venta: Factura venta, Nota crédito venta o Nota débito venta."
                            ),
                            "solution": (
                                "Para guardar este tipo de documento, seleccione 'Sin interfaz' "
                                "en 'Modo interfaz CxC'. Si necesita enviarlo a CxC, cambie "
                                "primero la clase del documento a una de venta permitida."
                            ),
                            "field": "modo_interfaz_cxc",
                        }
                    ],
                }
            )

        if cab_req_tercero != TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO:
            raise TipoDocumentoValidationError(
                detail={
                    "message": "No es posible activar interfaz CxC con la configuración actual.",
                    "errors": [
                        {
                            "code": "TIPDINV_020",
                            "message": (
                                "Para activar interfaz CxC, este tipo de documento debe requerir tercero."
                            ),
                            "solution": (
                                "Marque 'Cabecera requiere tercero' como 'Si requerido' "
                                "y guarde nuevamente."
                            ),
                            "field": "cab_req_tercero",
                        }
                    ],
                }
            )

        if cab_req_forma_pago not in (
            TipoDocumentoConstants.CAB_REQ_SI_UNICO,
            TipoDocumentoConstants.CAB_REQ_SI_MULTIPLE,
        ):
            raise TipoDocumentoValidationError(
                detail={
                    "message": "No es posible activar interfaz CxC con la configuración actual.",
                    "errors": [
                        {
                            "code": "TIPDINV_020",
                            "message": (
                                "Para activar interfaz CxC, el tipo de documento debe requerir "
                                "forma de pago única o múltiple."
                            ),
                            "solution": (
                                "En 'Cabecera requiere forma de pago' seleccione "
                                "'Si único' o 'Si múltiple' y guarde nuevamente."
                            ),
                            "field": "cab_req_forma_pago",
                        }
                    ],
                }
            )

    @staticmethod
    def _validar_control_precio_venta(data: Dict[str, Any]) -> None:
        """
        Validar reglas de control de precio de venta.
        """
        control_precio_venta = data.get("control_precio_venta")
        naturaleza = data.get("naturaleza")
        clase_documento = data.get("clase_documento")

        # Las notas crédito/débito de factura de venta sí pueden controlar
        # precio de venta aunque su naturaleza sea Entrada (NC) o Salida (ND).
        if clase_documento in (
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        ):
            return

        if (
            control_precio_venta
            and naturaleza != TipoDocumentoConstants.NATURALEZA_SALIDA
        ):
            naturaleza_display = TipoDocumentoConstants.get_naturaleza_display(
                naturaleza
            )

            raise TipoDocumentoValidationError(
                campo="naturaleza",
                mensaje=f"Control de precio de venta solo está permitido para documentos de Salida, pero seleccionó {naturaleza_display}",
                solucion="Para controlar precio de venta, la naturaleza debe ser Salida",
            )

    @staticmethod
    def _validar_toma_costo_promedio(data: Dict[str, Any]) -> None:
        """
        Validar reglas de toma costo promedio.
        """
        toma_costo_promedio = data.get("toma_costo_promedio")
        control_precio_venta = data.get("control_precio_venta")
        clase_documento = data.get("clase_documento")

        clases_costo_precio = (
            TipoDocumentoConstants.get_clases_con_costo_y_precio_venta()
        )

        if (
            toma_costo_promedio
            and control_precio_venta
            and clase_documento not in clases_costo_precio
        ):
            clase_documento_display = (
                TipoDocumentoConstants.get_clase_documento_display(clase_documento)
            )
            raise TipoDocumentoValidationError(
                mensaje=f"Para {clase_documento_display} no se pueden activar simultáneamente 'Tomar Costo Promedio' y 'Control de Precio de Venta'",
                solucion=f"Para {clase_documento_display} solo puede activar una opción: 'Tomar Costo Promedio' O 'Control de Precio de Venta', no ambas",
            )

    @staticmethod
    def _validar_kit_generar_consumo(
        data: Dict[str, Any], *, exclude_id: Optional[int] = None
    ) -> None:
        """Validar reglas de negocio para kit_generar_consumo según funcional KIT.

        Reglas:
        - Si kit_generar_consumo es True, el tipo de documento debe ser entrada o salida
        - Si kit_generar_consumo es True, debe indicarse kit_tipo_documento_id
        - El tipo de documento para consumo debe existir, estar activo, ser entrada o salida,
          afectar inventario, requerir cantidad, y ser de clase 'Movimiento'
        - Varios documentos de venta (p. ej. FEP y REM) pueden compartir el mismo
          tipo de consumo (CONK); no hay unicidad sobre kit_tipo_documento.
        """
        kit_generar_consumo = data.get("kit_generar_consumo", False)
        if not kit_generar_consumo:
            return

        if TipoDocumentoService._es_tipo_documento_produccion_kit(
            data, exclude_id=exclude_id
        ) and data.get("toma_costo_promedio"):
            raise TipoDocumentoValidationError(
                campo="toma_costo_promedio",
                mensaje=(
                    "Los documentos de producción de kits no pueden tomar "
                    "costo promedio"
                ),
                solucion=(
                    "Desactive 'Tomar costo promedio' en el tipo de documento "
                    "de producción"
                ),
            )

        naturalezas_kit_consumo = (
            TipoDocumentoConstants.NATURALEZA_ENTRADA,
            TipoDocumentoConstants.NATURALEZA_SALIDA,
        )

        naturaleza = data.get("naturaleza")
        if naturaleza not in naturalezas_kit_consumo:
            raise TipoDocumentoValidationError(
                campo="kit_generar_consumo",
                mensaje=(
                    "Solo se permite asignar generar consumos para tipos de documentos "
                    "de entrada o salida"
                ),
                solucion=(
                    "Los tipos de documento de entrada o salida pueden generar consumo de kits"
                ),
            )

        kit_tipo_documento_id = data.get("kit_tipo_documento") or data.get(
            "kit_tipo_documento_id"
        )
        if not kit_tipo_documento_id:
            raise TipoDocumentoValidationError(
                campo="kit_tipo_documento",
                mensaje="No se indicó el tipo de documento para generar el consumo",
                solucion="Debe indicar el tipo de documento que se usará para generar el consumo de kits",
            )

        try:
            tipo_documento_consumo = TipoDocumento.objects.get(id=kit_tipo_documento_id)
        except TipoDocumento.DoesNotExist:
            raise TipoDocumentoNotFoundError()

        if not tipo_documento_consumo.activo:
            raise TipoDocumentoValidationError(
                campo="kit_tipo_documento",
                mensaje="El tipo de documento seleccionado para consumo está inactivo",
                solucion="Seleccione un tipo de documento activo para generar el consumo",
            )

        if tipo_documento_consumo.naturaleza not in naturalezas_kit_consumo:
            raise TipoDocumentoValidationError(
                campo="kit_tipo_documento",
                mensaje=(
                    "El tipo de documento seleccionado para consumo no es de entrada o salida"
                ),
                solucion=(
                    "El tipo de documento para consumo debe ser de naturaleza Entrada o Salida"
                ),
            )

        if not tipo_documento_consumo.afecta_inventario:
            raise TipoDocumentoValidationError(
                campo="kit_tipo_documento",
                mensaje="El tipo de documento seleccionado para consumo no afecta inventario",
                solucion="El tipo de documento para consumo debe afectar inventario",
            )

        if not tipo_documento_consumo.requiere_cantidad:
            raise TipoDocumentoValidationError(
                campo="kit_tipo_documento",
                mensaje="El tipo de documento seleccionado para consumo debe requerir cantidad",
                solucion="El tipo de documento para consumo debe requerir cantidad",
            )

        if (
            tipo_documento_consumo.clase_documento
            != TipoDocumentoConstants.CLASE_MOVIMIENTO
        ):
            raise TipoDocumentoValidationError(
                campo="kit_tipo_documento",
                mensaje="El tipo de documento seleccionado para consumo no es solo para movimiento",
                solucion="El tipo de documento para consumo debe ser de clase 'Movimiento' (clase_documento = 10)",
            )

        # exclude_id: compat con update (autovalidaciones futuras).
        _ = exclude_id

    @staticmethod
    def _generar_codigo_automatico() -> str:
        """
        Generar código automáticamente para tipo documento.
        """
        last_tipo = TipoDocumento.objects.order_by("-id").first()
        if last_tipo and last_tipo.codigo:
            try:
                last_number = int(last_tipo.codigo)
                return str(last_number + 1).zfill(3)
            except ValueError:
                pass
        return "001"

    @staticmethod
    def _validar_claves_foraneas(data: Dict[str, Any]) -> None:
        """
        Validar existencia de claves foráneas.
        """
        valores_predeterminados = data.get("valores_predeterminados", {})

        if valores_predeterminados.get("tercero"):
            if not Tercero.objects.filter(
                id=valores_predeterminados["tercero"]
            ).exists():
                raise TipoDocumentoValidationError()

        if valores_predeterminados.get("vendedor"):
            if not Vendedores.objects.filter(
                id=valores_predeterminados["vendedor"]
            ).exists():
                raise TipoDocumentoValidationError()

        if valores_predeterminados.get("forma_de_pago"):
            if not FormaDePago.objects.filter(
                id=valores_predeterminados["forma_de_pago"]
            ).exists():
                raise TipoDocumentoValidationError()

    @staticmethod
    @transaction.atomic
    def create_tipo_documento(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """
        Crear nuevo tipo documento.
        """
        try:
            TipoDocumentoService.validate_permissions(user, "create")
            data = serializer.initial_data

            # Validaciones previas
            TipoDocumentoService._validar_campos_requeridos(data, "create")
            TipoDocumentoService._normalizar_datos_entrada(data)
            TipoDocumentoService._aplicar_defaults_consumo_kits(data)
            TipoDocumentoService._asignar_codigo_si_no_existe(data)
            TipoDocumentoService.validate_unique_fields(data)
            TipoDocumentoService.validate_business_rules(data)
            TipoDocumentoService._validar_claves_foraneas(data)

            # Crear tipo documento principal
            tipo_documento = TipoDocumentoService._crear_tipo_documento_principal(
                data, serializer
            )

            # Crear valores predeterminados y configuraciones
            TipoDocumentoService._crear_valores_predeterminados(tipo_documento, data)
            TipoDocumentoService._crear_configuraciones(tipo_documento, data)

            from ewoa.contabilidad.services.tipo_comprobante_service import (
                TipoComprobanteService,
            )

            comprobante_hermano = TipoComprobanteService.crear_desde_tipo_documento(
                user=user,
                tipo_documento=tipo_documento,
            )

            # Preparar respuesta
            response_data = TipoDocumentoService._preparar_respuesta_creacion(
                tipo_documento, data
            )
            TipoDocumentoService._agregar_documento_contable_hermano_a_respuesta(
                response_data, comprobante_hermano
            )

            return {
                "message": "Tipo Documento INV creado exitosamente",
                "data": response_data,
            }

        except (
            TipoDocumentoPermissionError,
            TipoDocumentoRequiredFieldError,
            TipoDocumentoAlreadyExistsError,
            TipoDocumentoValidationError,
            TipoDocumentoCreateError,
        ):
            raise
        except Exception as e:
            raise TipoDocumentoCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def _validar_campos_requeridos(data: Dict[str, Any], operacion: str) -> None:
        """
        Validar campos requeridos según la operación.
        """
        TipoDocumentoService.validate_required_fields(data, operacion)

    @staticmethod
    def _aplicar_defaults_consumo_kits(data: Dict[str, Any]) -> None:
        """
        Preset consumo kits en FV/Remisión solo al crear (no en update).
        """
        if "kit_generar_consumo" in data:
            return
        try:
            clase = int(data.get("clase_documento"))
        except (TypeError, ValueError):
            return
        if clase not in (
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_REMISION_VENTA,
        ):
            return
        conk = TipoDocumento.objects.filter(
            codigo=TipoDocumentoConstants.CODIGO_CONSUMO_KITS, activo=True
        ).first()
        if conk is None:
            return
        data["kit_generar_consumo"] = True
        if not data.get("kit_tipo_documento") and not data.get("kit_tipo_documento_id"):
            data["kit_tipo_documento"] = conk.id

    @staticmethod
    def _normalizar_datos_entrada(data: Dict[str, Any]) -> None:
        """
        Normalizar datos de entrada (truncar campos largos)
        """
        if data.get("descripcion") and len(data["descripcion"]) > 250:
            data["descripcion"] = data["descripcion"][:250]

        if data.get("codigo") and len(data["codigo"]) > 20:
            data["codigo"] = data["codigo"][:20]

        if data.get("cab_req_operador_crediticio") is None:
            data["cab_req_operador_crediticio"] = 0

    @staticmethod
    def _asignar_codigo_si_no_existe(data: Dict[str, Any]) -> None:
        """
        Asignar código automático si no se proporciona uno.
        """
        if not data.get("codigo"):
            data["codigo"] = TipoDocumentoService._generar_codigo_automatico()

    @staticmethod
    def _crear_tipo_documento_principal(
        data: Dict[str, Any], serializer
    ) -> TipoDocumento:
        """Crear el tipo documento principal en la base de datos.

        Se instancia un nuevo serializer con los datos ya procesados por el service (p.
        ej. `codigo` auto-asignado). Reutilizar el serializer original no es seguro
        porque DRF cachea `validated_data` tras el primer `is_valid()` ejecutado en la
        vista, y `save()` usa ese cache en vez de los datos actualizados.
        """
        tipo_documento_data = {
            k: v
            for k, v in data.items()
            if k not in ["valores_predeterminados", "configuraciones"]
        }
        tipo_documento_data["activo"] = True
        TipoDocumentoService._normalizar_campos_fk_tipo_documento(tipo_documento_data)
        for field in TipoDocumentoService._FK_TIPO_DOCUMENTO_FIELDS:
            id_field = f"{field}_id"
            if id_field in tipo_documento_data:
                tipo_documento_data[field] = tipo_documento_data.pop(id_field)

        new_serializer = TipoDocumentoSerializer(data=tipo_documento_data)
        new_serializer.is_valid(raise_exception=True)
        return new_serializer.save()

    @staticmethod
    def _crear_valores_predeterminados(
        tipo_documento: TipoDocumento, data: Dict[str, Any]
    ) -> None:
        """
        Crear valores predeterminados para el tipo documento.
        """
        valores_predeterminados = data.get("valores_predeterminados", {})
        if any(valores_predeterminados.values()):
            TipoDocumentoValorPredeterminado.objects.create(
                tipo_documento=tipo_documento,
                tercero_id=valores_predeterminados.get("tercero"),
                vendedor_id=valores_predeterminados.get("vendedor"),
                forma_de_pago_id=valores_predeterminados.get("forma_de_pago"),
            )

    @staticmethod
    def _crear_configuraciones(
        tipo_documento: TipoDocumento, data: Dict[str, Any]
    ) -> None:
        """
        Crear configuraciones para el tipo documento.
        """
        configuraciones = data.get("configuraciones", {})
        for config_key, config_value in configuraciones.items():
            if config_value is not None:
                valor_texto, valor_numerico, valor_booleano = (
                    TipoDocumentoService._procesar_valor_configuracion(config_value)
                )

                TipoDocumentoConfiguracion.objects.create(
                    tipo_documento=tipo_documento,
                    configuracion=config_key,
                    valor_texto=valor_texto,
                    valor_numerico=valor_numerico,
                    valor_booleano=valor_booleano,
                )

    @staticmethod
    def _serializar_documento_contable_hermano(
        comprobante: Any,
    ) -> Optional[Dict[str, Any]]:
        if comprobante is None:
            return None
        return {
            "id": comprobante.id,
            "codigo": comprobante.codigo,
            "descripcion": comprobante.descripcion,
            "clase_documento": comprobante.clase_documento,
        }

    @staticmethod
    def _agregar_documento_contable_hermano_a_respuesta(
        response_data: Dict[str, Any],
        comprobante: Any,
    ) -> Dict[str, Any]:
        hermano = TipoDocumentoService._serializar_documento_contable_hermano(
            comprobante
        )
        if hermano is not None:
            response_data["documento_contable_hermano"] = hermano
        return response_data

    @staticmethod
    def _preparar_respuesta_creacion(
        tipo_documento: TipoDocumento, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Preparar respuesta de creación con datos completos.
        """
        response_serializer = TipoDocumentoSerializer(tipo_documento)
        response_data = response_serializer.data

        valores_predeterminados = data.get("valores_predeterminados", {})
        configuraciones = data.get("configuraciones", {})

        response_data["valores_predeterminados"] = (
            valores_predeterminados if valores_predeterminados else {}
        )
        response_data["configuraciones"] = configuraciones if configuraciones else {}

        return response_data

    @staticmethod
    @transaction.atomic
    def update_tipo_documento(
        user: "AbstractUser", tipo_documento: int, serializer
    ) -> Dict[str, Any]:
        """
        Actualizar tipo documento existente.
        """
        try:
            TipoDocumentoService.validate_permissions(user, "update")
            data = serializer.initial_data

            # Validaciones previas
            TipoDocumentoService._validar_campos_requeridos(data, "update")
            tipo_documento = TipoDocumentoService._obtener_tipo_documento_por_id(
                tipo_documento
            )
            TipoDocumentoService._normalizar_datos_entrada(data)
            TipoDocumentoService.validate_unique_fields(
                data, exclude_id=tipo_documento.id
            )
            TipoDocumentoService.validate_business_rules(
                data, exclude_id=tipo_documento.id
            )
            TipoDocumentoService._validar_claves_foraneas(data)

            # Actualizar tipo documento principal
            tipo_documento = TipoDocumentoService._actualizar_tipo_documento_principal(
                data, serializer, tipo_documento
            )

            # Actualizar valores predeterminados y configuraciones
            TipoDocumentoService._actualizar_valores_predeterminados(
                tipo_documento, data
            )
            TipoDocumentoService._actualizar_configuraciones(tipo_documento, data)

            from ewoa.contabilidad.services.tipo_comprobante_service import (
                TipoComprobanteService,
            )

            TipoComprobanteService.sincronizar_desde_tipo_documento(
                tipo_documento, user=user
            )

            # Preparar respuesta
            response_data = TipoDocumentoService._preparar_respuesta_actualizacion(
                tipo_documento, data
            )

            return {
                "message": "Tipo Documento INV modificado exitosamente",
                "data": response_data,
            }

        except (
            TipoDocumentoPermissionError,
            TipoDocumentoRequiredFieldError,
            TipoDocumentoAlreadyExistsError,
            TipoDocumentoValidationError,
            TipoDocumentoUpdateError,
            TipoDocumentoNotFoundError,
        ):
            raise
        except Exception as e:
            raise TipoDocumentoUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def _obtener_tipo_documento_por_id(tipo_documento: int) -> TipoDocumento:
        """
        Obtener tipo documento por ID o lanzar excepción si no existe.
        """
        try:
            return TipoDocumento.objects.get(id=tipo_documento)
        except TipoDocumento.DoesNotExist:
            raise TipoDocumentoNotFoundError()

    @staticmethod
    def _normalizar_campos_fk_tipo_documento(data: Dict[str, Any]) -> None:
        """
        Convierte PKs del request en *_id (setattr no acepta str/int en FK directo).
        """
        for field in TipoDocumentoService._FK_TIPO_DOCUMENTO_FIELDS:
            id_field = f"{field}_id"
            if field in data:
                value = data.pop(field)
            elif id_field in data:
                value = data.pop(id_field)
            else:
                continue
            if value in (None, "", 0, "0"):
                data[id_field] = None
            else:
                data[id_field] = int(value)

    @staticmethod
    def _actualizar_tipo_documento_principal(
        data: Dict[str, Any], serializer, tipo_documento: TipoDocumento
    ) -> TipoDocumento:
        """
        Actualizar el tipo documento principal en la base de datos.
        """
        # Persistir el mismo dict que validó/normalizó validate_business_rules (data),
        # no serializer.validated_data (valores originales del request).
        tipo_documento_data = {
            k: v
            for k, v in data.items()
            if k not in ["valores_predeterminados", "configuraciones"]
        }

        TipoDocumentoService._normalizar_campos_fk_tipo_documento(tipo_documento_data)

        # Si en la actualización llega `codigo` vacío, descartarlo para no
        # sobrescribir el código existente con una cadena vacía.
        if "codigo" in tipo_documento_data and not tipo_documento_data["codigo"]:
            tipo_documento_data.pop("codigo")

        fk_sin_id = set(TipoDocumentoService._FK_TIPO_DOCUMENTO_FIELDS)
        # Actualizar instancia directamente (solo *_id para FKs, no el descriptor)
        for attr, value in tipo_documento_data.items():
            if attr in fk_sin_id:
                continue
            if hasattr(tipo_documento, attr):
                setattr(tipo_documento, attr, value)

        tipo_documento.save()
        return tipo_documento

    @staticmethod
    def _actualizar_valores_predeterminados(
        tipo_documento: TipoDocumento, data: Dict[str, Any]
    ) -> None:
        """
        Actualizar valores predeterminados para el tipo documento.
        """
        valores_predeterminados = data.get("valores_predeterminados", {})
        if valores_predeterminados:
            TipoDocumentoValorPredeterminado.objects.filter(
                tipo_documento=tipo_documento
            ).delete()

            if any(valores_predeterminados.values()):
                TipoDocumentoValorPredeterminado.objects.create(
                    tipo_documento=tipo_documento,
                    tercero_id=valores_predeterminados.get("tercero"),
                    vendedor_id=valores_predeterminados.get("vendedor"),
                    forma_de_pago_id=valores_predeterminados.get("forma_de_pago"),
                )

    @staticmethod
    def _actualizar_configuraciones(
        tipo_documento: TipoDocumento, data: Dict[str, Any]
    ) -> None:
        """
        Actualizar configuraciones para el tipo documento.
        """
        configuraciones = data.get("configuraciones", {})
        if configuraciones:
            TipoDocumentoConfiguracion.objects.filter(
                tipo_documento=tipo_documento
            ).delete()

            for config_key, config_value in configuraciones.items():
                if config_value is not None:
                    valor_texto, valor_numerico, valor_booleano = (
                        TipoDocumentoService._procesar_valor_configuracion(config_value)
                    )

                    TipoDocumentoConfiguracion.objects.create(
                        tipo_documento=tipo_documento,
                        configuracion=config_key,
                        valor_texto=valor_texto,
                        valor_numerico=valor_numerico,
                        valor_booleano=valor_booleano,
                    )

    @staticmethod
    def _preparar_respuesta_actualizacion(
        tipo_documento: TipoDocumento, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Preparar respuesta de actualización con datos completos.
        """
        response_serializer = TipoDocumentoSerializer(tipo_documento)
        response_data = response_serializer.data

        valores_predeterminados = data.get("valores_predeterminados", {})
        configuraciones = data.get("configuraciones", {})

        response_data["valores_predeterminados"] = (
            valores_predeterminados if valores_predeterminados else {}
        )
        response_data["configuraciones"] = configuraciones if configuraciones else {}

        return response_data

    @staticmethod
    @transaction.atomic
    def delete_tipo_documento(
        user: "AbstractUser", tipo_documento: int
    ) -> Dict[str, Any]:
        """
        Eliminar tipo documento.
        """
        try:
            TipoDocumentoService.validate_permissions(user, "delete")
            tipo_documento = TipoDocumentoService._obtener_tipo_documento_por_id(
                tipo_documento
            )

            # Preparar datos para respuesta antes de eliminar
            tipo_documento_data = TipoDocumentoService._preparar_datos_eliminacion(
                tipo_documento
            )

            from ewoa.contabilidad.services.tipo_comprobante_service import (
                TipoComprobanteService,
            )

            TipoComprobanteService.procesar_eliminacion_vinculo_tipo_documento(
                tipo_documento
            )

            # Eliminar registros relacionados
            TipoDocumentoService._eliminar_valores_predeterminados(tipo_documento)
            TipoDocumentoService._eliminar_configuraciones(tipo_documento)

            # Eliminar tipo documento principal
            tipo_documento.delete()

            return {
                "message": "Tipo Documento INV eliminado exitosamente",
                "data": tipo_documento_data,
            }

        except (
            TipoDocumentoPermissionError,
            TipoDocumentoNotFoundError,
            TipoDocumentoInUseError,
        ):
            raise
        except (ProtectedError, RestrictedError) as e:
            TipoDocumentoService._lanzar_error_tipo_documento_en_uso_por_relacion(e)
        except IntegrityError as e:
            # Manejar IntegrityError directamente
            error_str = str(e)
            mensaje = TipoDocumentoService._extraer_mensaje_error_legible(error_str)
            raise TipoDocumentoDeleteError(
                mensaje=mensaje,
                solucion="Verifique que el tipo de documento no esté siendo utilizado en documentos de inventario. Debe eliminar o modificar estos registros antes de eliminar el tipo de documento.",
            )
        except Exception as e:
            error_str = str(e)
            mensaje = TipoDocumentoService._extraer_mensaje_error_legible(error_str)
            raise TipoDocumentoDeleteError(
                mensaje=mensaje,
                solucion="Verifique los datos e intente nuevamente. Si el problema persiste, contacte al administrador del sistema.",
            )

    @staticmethod
    def _mensaje_tipo_documento_en_uso(objetos_relacionados: List[str]) -> str:
        mensaje = (
            "No se puede eliminar el tipo de documento porque está siendo utilizado"
        )
        if not objetos_relacionados:
            return mensaje
        if len(objetos_relacionados) == 1:
            return f"{mensaje}: {objetos_relacionados[0]}"
        texto = f". Registros relacionados: {', '.join(objetos_relacionados[:3])}"
        if len(objetos_relacionados) > 3:
            texto += f" y {len(objetos_relacionados) - 3} más"
        return mensaje + texto

    @staticmethod
    def _detail_error_tipo_documento_en_uso(mensaje: str) -> Dict[str, Any]:
        return {
            "message": "Tipo Documento INV está siendo usado, no se permite eliminar",
            "errors": [
                {
                    "code": "TIPDINV_005",
                    "message": mensaje,
                    "solution": (
                        "Consulte los documentos de inventario asociados al tipo de "
                        "documento. Debe eliminar o modificar estos registros antes de "
                        "eliminar el tipo de documento."
                    ),
                    "field": "tipo_documento",
                }
            ],
        }

    @staticmethod
    def _lanzar_error_tipo_documento_en_uso_por_relacion(
        error: Exception,
    ) -> None:
        objetos_relacionados = TipoDocumentoService._extraer_info_objetos_relacionados(
            error
        )
        mensaje = TipoDocumentoService._mensaje_tipo_documento_en_uso(
            objetos_relacionados
        )
        detail = TipoDocumentoService._detail_error_tipo_documento_en_uso(mensaje)
        raise TipoDocumentoInUseError(detail=detail)

    @staticmethod
    def _preparar_datos_eliminacion(tipo_documento: TipoDocumento) -> Dict[str, Any]:
        """
        Preparar datos del tipo documento antes de eliminarlo.
        """
        return {
            "id": tipo_documento.id,
            "codigo": tipo_documento.codigo,
            "descripcion": tipo_documento.descripcion,
        }

    @staticmethod
    def _eliminar_valores_predeterminados(tipo_documento: TipoDocumento) -> None:
        """
        Eliminar valores predeterminados del tipo documento.
        """
        TipoDocumentoValorPredeterminado.objects.filter(
            tipo_documento=tipo_documento
        ).delete()

    @staticmethod
    def _eliminar_configuraciones(tipo_documento: TipoDocumento) -> None:
        """
        Eliminar configuraciones del tipo documento.
        """
        TipoDocumentoConfiguracion.objects.filter(
            tipo_documento=tipo_documento
        ).delete()

    @staticmethod
    def get_tipo_documento_by_id(
        user: "AbstractUser", tipo_documento: int
    ) -> Dict[str, Any]:
        """
        Obtener tipo documento por ID con validación de permisos.
        """
        try:
            TipoDocumentoService.validate_permissions(user, "read")
            tipo_documento = TipoDocumentoService._obtener_tipo_documento_por_id(
                tipo_documento
            )
            return TipoDocumentoService.get_response_for_tipo_documento(tipo_documento)
        except (TipoDocumentoPermissionError, TipoDocumentoNotFoundError):
            raise
        except Exception:
            raise TipoDocumentoNotFoundError()

    @staticmethod
    def get_response_for_tipo_documento(
        tipo_documento: TipoDocumento,
    ) -> Dict[str, Any]:
        """Construir respuesta estándar para un tipo de documento ya obtenido.

        Útil cuando la instancia viene del ViewSet (mismo queryset/BD que el list).
        """
        response_data = TipoDocumentoService._preparar_datos_consulta(tipo_documento)
        return {
            "message": "Información de Tipo Documento INV",
            "data": response_data,
        }

    @staticmethod
    def _preparar_datos_consulta(tipo_documento: TipoDocumento) -> Dict[str, Any]:
        """
        Preparar datos completos para consulta de tipo documento.
        """
        serializer = TipoDocumentoSerializer(tipo_documento)
        response_data = serializer.data

        # Obtener valores predeterminados
        valores_predeterminados = TipoDocumentoService._obtener_valores_predeterminados(
            tipo_documento
        )

        # Obtener configuraciones
        configuraciones = TipoDocumentoService._obtener_configuraciones(tipo_documento)

        response_data["valores_predeterminados"] = valores_predeterminados
        response_data["configuraciones"] = configuraciones

        return response_data

    @staticmethod
    def _obtener_valores_predeterminados(
        tipo_documento: TipoDocumento,
    ) -> Dict[str, Any]:
        """
        Obtener valores predeterminados del tipo documento.
        """
        try:
            valor_pred = TipoDocumentoValorPredeterminado.objects.select_related(
                "tercero", "vendedor", "forma_de_pago"
            ).get(tipo_documento=tipo_documento)
            return {
                "tercero": valor_pred.tercero_id,
                "tercero_desc": (
                    getattr(
                        valor_pred.tercero,
                        "nombre_persona_o_empresa",
                        (
                            valor_pred.tercero.identificacion
                            if valor_pred.tercero
                            else None
                        ),
                    )
                    if valor_pred.tercero
                    else None
                ),
                "vendedor": valor_pred.vendedor_id,
                "vendedor_desc": (
                    valor_pred.vendedor.nombre if valor_pred.vendedor else None
                ),
                "forma_de_pago": valor_pred.forma_de_pago_id,
                "forma_de_pago_desc": (
                    valor_pred.forma_de_pago.descripcion
                    if valor_pred.forma_de_pago
                    else None
                ),
            }
        except TipoDocumentoValorPredeterminado.DoesNotExist:
            return {
                "tercero": None,
                "tercero_desc": None,
                "vendedor": None,
                "vendedor_desc": None,
                "forma_de_pago": None,
                "forma_de_pago_desc": None,
            }

    @staticmethod
    def _obtener_configuraciones(tipo_documento: TipoDocumento) -> Dict[str, Any]:
        """
        Obtener configuraciones del tipo documento.
        """
        configuraciones = {}
        configs = TipoDocumentoConfiguracion.objects.filter(
            tipo_documento=tipo_documento
        )

        for config in configs:
            configuraciones[config.configuracion] = (
                TipoDocumentoService._procesar_configuracion_desde_db(config)
            )

        # Asegurar que todas las configuraciones esperadas estén presentes
        for config_key in TipoDocumentoConstants.CONFIGURACIONES_ESPERADAS:
            if config_key not in configuraciones:
                configuraciones[config_key] = None

        return configuraciones

    @staticmethod
    def _generar_descripcion_duplicado(original_descripcion: str) -> str:
        """
        Generar descripción única para duplicado.
        """
        base_descripcion = f"{original_descripcion} (Copia)"

        # Verificar si ya existe
        counter = 1
        descripcion_final = base_descripcion

        while TipoDocumento.objects.filter(
            descripcion__iexact=descripcion_final
        ).exists():
            descripcion_final = f"{original_descripcion} (Copia {counter})"
            counter += 1

        return descripcion_final

    @staticmethod
    @transaction.atomic
    def duplicate_tipo_documento(
        user: "AbstractUser", tipo_documento: int
    ) -> Dict[str, Any]:
        """
        Duplicar tipo documento existente.
        """
        try:
            TipoDocumentoService.validate_permissions(user, "create")
            tipo_documento_origen = (
                TipoDocumentoService._obtener_tipo_documento_para_duplicar(
                    tipo_documento
                )
            )

            # Preparar datos para duplicación
            tipo_documento_data = TipoDocumentoService._preparar_datos_duplicacion(
                tipo_documento_origen
            )

            # Asignar código automático si no se proporciona uno
            TipoDocumentoService._asignar_codigo_si_no_existe(tipo_documento_data)

            # Crear nuevo tipo documento
            nuevo_tipo_documento = TipoDocumentoService._crear_tipo_documento_duplicado(
                tipo_documento_data
            )

            # Copiar configuraciones y valores predeterminados
            configuraciones_data = TipoDocumentoService._copiar_configuraciones(
                tipo_documento_origen, nuevo_tipo_documento
            )
            valores_predeterminados_data = (
                TipoDocumentoService._copiar_valores_predeterminados(
                    tipo_documento_origen, nuevo_tipo_documento
                )
            )

            from ewoa.contabilidad.services.tipo_comprobante_service import (
                TipoComprobanteService,
            )

            comprobante_hermano = TipoComprobanteService.crear_desde_tipo_documento(
                user=user,
                tipo_documento=nuevo_tipo_documento,
            )

            # Preparar respuesta
            response_data = TipoDocumentoService._preparar_respuesta_duplicacion(
                nuevo_tipo_documento, valores_predeterminados_data, configuraciones_data
            )
            TipoDocumentoService._agregar_documento_contable_hermano_a_respuesta(
                response_data, comprobante_hermano
            )

            return {
                "message": "Tipo de documento duplicado",
                "data": response_data,
            }

        except (
            TipoDocumentoPermissionError,
            TipoDocumentoNotFoundError,
        ):
            raise
        except Exception as e:
            raise TipoDocumentoDuplicateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def _obtener_tipo_documento_para_duplicar(tipo_documento: int) -> TipoDocumento:
        """
        Obtener tipo documento para duplicar con validación específica.
        """
        try:
            return TipoDocumento.objects.get(id=tipo_documento)
        except TipoDocumento.DoesNotExist:
            raise TipoDocumentoNotFoundError()

    @staticmethod
    def _preparar_datos_duplicacion(
        tipo_documento_origen: TipoDocumento,
    ) -> Dict[str, Any]:
        """
        Preparar datos para duplicación del tipo documento.
        """
        nueva_descripcion = TipoDocumentoService._generar_descripcion_duplicado(
            tipo_documento_origen.descripcion
        )

        serializer = TipoDocumentoSerializer(tipo_documento_origen)
        data = serializer.data.copy()

        data.update(
            {
                "codigo": None,
                "descripcion": nueva_descripcion,
                "activo": True,
            }
        )

        data.pop("id", None)
        data.pop("created_at", None)
        data.pop("updated_at", None)
        data.pop("valores_predeterminados", None)
        data.pop("configuraciones", None)

        return data

    @staticmethod
    def _crear_tipo_documento_duplicado(
        tipo_documento_data: Dict[str, Any],
    ) -> TipoDocumento:
        """
        Crear el nuevo tipo documento duplicado.
        """
        serializer = TipoDocumentoSerializer(data=tipo_documento_data)
        serializer.is_valid(raise_exception=True)
        return serializer.save()

    @staticmethod
    def _copiar_configuraciones(
        tipo_documento_origen: TipoDocumento, nuevo_tipo_documento: TipoDocumento
    ) -> Dict[str, Any]:
        """
        Copiar configuraciones del tipo documento origen al nuevo.
        """
        configuraciones_data = {}
        configuraciones_origen = TipoDocumentoConfiguracion.objects.filter(
            tipo_documento=tipo_documento_origen
        )

        for config in configuraciones_origen:
            TipoDocumentoConfiguracion.objects.create(
                tipo_documento=nuevo_tipo_documento,
                configuracion=config.configuracion,
                valor_texto=config.valor_texto,
                valor_numerico=config.valor_numerico,
                valor_booleano=config.valor_booleano,
            )

            # Preparar para respuesta
            configuraciones_data[config.configuracion] = (
                TipoDocumentoService._procesar_configuracion_desde_db(config)
            )

        # Asegurar que todas las configuraciones esperadas estén presentes
        for config_key in TipoDocumentoConstants.CONFIGURACIONES_ESPERADAS:
            if config_key not in configuraciones_data:
                configuraciones_data[config_key] = None

        return configuraciones_data

    @staticmethod
    def _copiar_valores_predeterminados(
        tipo_documento_origen: TipoDocumento, nuevo_tipo_documento: TipoDocumento
    ) -> Dict[str, Any]:
        """
        Copiar valores predeterminados del tipo documento origen al nuevo.
        """
        try:
            valor_pred_origen = TipoDocumentoValorPredeterminado.objects.get(
                tipo_documento=tipo_documento_origen
            )

            TipoDocumentoValorPredeterminado.objects.create(
                tipo_documento=nuevo_tipo_documento,
                tercero_id=valor_pred_origen.tercero_id,
                vendedor_id=valor_pred_origen.vendedor_id,
                forma_de_pago_id=valor_pred_origen.forma_de_pago_id,
            )

            return {
                "tercero": valor_pred_origen.tercero_id,
                "vendedor": valor_pred_origen.vendedor_id,
                "forma_de_pago": valor_pred_origen.forma_de_pago_id,
            }
        except TipoDocumentoValorPredeterminado.DoesNotExist:
            return {
                "tercero": None,
                "vendedor": None,
                "forma_de_pago": None,
            }

    @staticmethod
    def _preparar_respuesta_duplicacion(
        nuevo_tipo_documento: TipoDocumento,
        valores_predeterminados_data: Dict[str, Any],
        configuraciones_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Preparar respuesta de duplicación con datos completos.
        """
        response_serializer = TipoDocumentoSerializer(nuevo_tipo_documento)
        response_data = response_serializer.data
        response_data["valores_predeterminados"] = valores_predeterminados_data
        response_data["configuraciones"] = configuraciones_data
        return response_data

    @staticmethod
    def delete_all(request):
        """
        Eliminar todos los tipos de documentos usando el servicio genérico.
        """
        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=TipoDocumento,
                user=request.user,
                permission_name="inventory.delete_tipodocumento",
                model_name_plural="tipos de documentos",
                request=request,
            )

            return result

        except Exception as e:
            raise TipoDocumentoDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tipos de documentos en uso e intente nuevamente",
            )

    @staticmethod
    def _extraer_info_objetos_relacionados(error: Exception) -> List[str]:
        """Extrae información legible de los objetos relacionados que impiden la
        eliminación.

        Args:
            error: Excepción RestrictedError o ProtectedError

        Returns:
            Lista de strings con información legible de los objetos relacionados
        """
        objetos_info = []
        # Obtener el conjunto de objetos restringidos/protegidos
        objetos_set = None
        if hasattr(error, "args") and len(error.args) > 1:
            objetos_set = error.args[1]
        elif hasattr(error, "restricted_objects"):
            objetos_set = error.restricted_objects
        elif hasattr(error, "protected_objects"):
            objetos_set = error.protected_objects

        if not objetos_set:
            return objetos_info

        # Convertir a lista si es necesario
        if isinstance(objetos_set, (set, list, tuple)):
            objetos_lista = list(objetos_set)[:5]  # Limitar a 5 objetos
        else:
            objetos_lista = [objetos_set]
        # Extraer información de cada objeto
        for obj in objetos_lista:
            try:
                # Obtener el nombre del modelo
                modelo_nombre = obj.__class__.__name__

                # Intentar obtener identificadores descriptivos según el tipo de modelo
                identificador = None

                # Para Documento, mostrar tipo, prefijo y número
                if modelo_nombre == "Documento":
                    if hasattr(obj, "tipo_de_documento") and obj.tipo_de_documento:
                        tipo_doc = obj.tipo_de_documento
                        tipo_codigo = (
                            tipo_doc.codigo if hasattr(tipo_doc, "codigo") else ""
                        )
                    else:
                        tipo_codigo = ""

                    if hasattr(obj, "prefijo") and hasattr(obj, "numero_documento"):
                        identificador = (
                            f"{tipo_codigo} - {obj.prefijo} - {obj.numero_documento}"
                        )
                    elif hasattr(obj, "numero_documento"):
                        identificador = f"Documento {obj.numero_documento}"
                    elif hasattr(obj, "id"):
                        identificador = f"Documento #{obj.id}"
                # Para DocumentoResoluciones, mostrar el documento relacionado
                elif modelo_nombre == "DocumentoResoluciones":
                    if hasattr(obj, "documento") and obj.documento:
                        doc = obj.documento
                        if hasattr(doc, "prefijo") and hasattr(doc, "numero_documento"):
                            identificador = f"{doc.prefijo} - {doc.numero_documento}"
                        elif hasattr(doc, "numero_documento"):
                            identificador = f"Documento {doc.numero_documento}"
                    if not identificador and hasattr(obj, "id"):
                        identificador = f"Resolución #{obj.id}"
                # Para otros modelos, intentar obtener código, descripción o ID
                else:
                    if hasattr(obj, "codigo") and obj.codigo:
                        identificador = f"Código: {obj.codigo}"
                    elif hasattr(obj, "descripcion") and obj.descripcion:
                        identificador = f"{obj.descripcion}"
                    elif hasattr(obj, "numero_documento") and obj.numero_documento:
                        identificador = f"Documento {obj.numero_documento}"
                    elif hasattr(obj, "id"):
                        identificador = f"#{obj.id}"
                # Construir el mensaje final
                if identificador:
                    objetos_info.append(f"{modelo_nombre} {identificador}")
                else:
                    objetos_info.append(f"{modelo_nombre} {obj}")

            except Exception:
                # Si falla la extracción, usar la representación del objeto
                objetos_info.append(str(obj))

        return objetos_info

    @staticmethod
    def _extraer_mensaje_error_legible(error_message: str) -> str:
        """Extrae un mensaje de error legible de un mensaje técnico.

        Args:
            error_message: Mensaje de error técnico

        Returns:
            Mensaje de error legible para el usuario
        """
        import re

        # Detectar errores de relaciones restringidas
        pattern = r"Cannot delete some instances of model '(\w+)' because they are referenced through restricted foreign keys: '([^']+)'"
        match = re.search(pattern, error_message)

        if match:
            modelo_nombre = match.group(1)
            relaciones = match.group(2)

            # Extraer nombres de relaciones más legibles
            relaciones_legibles = []
            for rel in relaciones.split(", "):
                # Formatear nombres de relaciones (ej: "Documento.tipo_de_documento" -> "Documentos")
                if "." in rel:
                    modelo_rel = rel.split(".")[0]
                    relaciones_legibles.append(modelo_rel)
                else:
                    relaciones_legibles.append(rel)
            if relaciones_legibles:
                relaciones_str = ", ".join(relaciones_legibles[:3])
                if len(relaciones_legibles) > 3:
                    relaciones_str += f" y {len(relaciones_legibles) - 3} más"
                return f"No se puede eliminar el tipo de documento porque está siendo utilizado en {relaciones_str}"
        # Si no se puede parsear, devolver un mensaje genérico
        return "No se puede eliminar el tipo de documento porque está siendo utilizado en otros registros"
