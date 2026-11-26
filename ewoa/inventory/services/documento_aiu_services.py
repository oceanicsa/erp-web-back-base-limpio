"""
Servicios para el manejo de AIU en documentos de inventario
"""

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum

from ewoa.audit.utils import create_log_manual
from ewoa.common.errors.errores_periodo import PeriodoClosedError
from ewoa.common.errors.errores_tercero import (
    TerceroContratoInactiveError,
    TerceroContratoInvalidDataError,
    TerceroContratoNotFoundError,
)
from ewoa.common.models.tercero import TerceroContrato
from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.inventory.errors.errores_documento import (
    DocumentoAnuladoError,
    DocumentoEstadoEdicionCerradaError,
    DocumentoNotFoundError,
    DocumentoPermissionError,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemAiuError
from ewoa.inventory.models.documentos import Documento, DocumentoItem
from ewoa.inventory.models.productos import AIUComponenteChoices, Producto
from ewoa.inventory.serializers.documentos import DocumentoItemSerializer
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class DocumentoAiuService:
    """Servicio para manejar la lógica de negocio de AIU en documentos"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise DocumentoPermissionError()

        # Para registrar/eliminar AIU se requiere permiso de modificar documento
        permission_map = {
            "registrar": "inventory.change_documento",
            "eliminar": "inventory.change_documento",
        }

        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise DocumentoPermissionError(action="update")

    @staticmethod
    def _validar_documento(documento_id: int) -> Documento:
        """Validar que el documento existe y está en estado válido"""
        try:
            documento = Documento.objects.select_related(
                "tipo_de_documento", "tercero"
            ).get(id=documento_id)
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        if documento.esta_anulado():
            raise DocumentoAnuladoError()

        if not documento.en_estado_edicion():
            raise DocumentoEstadoEdicionCerradaError()

        # Validar que el periodo esté abierto
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise PeriodoClosedError()

        return documento

    @staticmethod
    def _validar_contrato(contrato_id: int, documento: Documento) -> TerceroContrato:
        """Validar que el contrato existe y cumple las reglas de negocio"""
        try:
            contrato = TerceroContrato.objects.get(id=contrato_id)
        except TerceroContrato.DoesNotExist:
            raise TerceroContratoNotFoundError()

        if not contrato.activo:
            raise TerceroContratoInactiveError()

        # Validar que la fecha del contrato sea menor o igual a la fecha del documento
        if contrato.fecha > documento.fecha:
            raise TerceroContratoInvalidDataError(
                mensaje="La fecha del contrato es posterior a la fecha del documento",
                solucion="Verifique que la fecha del contrato sea anterior o igual a la fecha del documento",
            )

        # Validar que el tercero del contrato sea el mismo del documento
        if contrato.tercero_id != documento.tercero_id:
            raise TerceroContratoInvalidDataError(
                mensaje="El tercero del contrato y del documento no coinciden",
                solucion="Verifique que el contrato pertenezca al mismo tercero del documento",
            )

        # Validar que el contrato esté marcado como pactado con AIU
        if not contrato.pactado_con_aiu:
            raise TerceroContratoInvalidDataError(
                mensaje="Contrato no definido para AIU",
                solucion="Verifique que el contrato esté marcado como pactado con AIU",
            )

        # Validar que el contrato tenga al menos un porcentaje de AIU
        if (
            contrato.porcentaje_administracion == Decimal("0")
            and contrato.porcentaje_imprevistos == Decimal("0")
            and contrato.porcentaje_utilidad == Decimal("0")
        ):
            raise TerceroContratoInvalidDataError(
                mensaje="Contrato sin porcentajes de AIU",
                solucion="Verifique que el contrato tenga al menos un porcentaje de AIU configurado",
            )

        return contrato

    @staticmethod
    def _calcular_total_para_aiu(documento: Documento) -> Decimal:
        """
        Calcular el total para AIU sumando el gran total de los items
        cuyos productos estén marcados que suman para AIU.
        """
        total_para_aiu = DocumentoItem.objects.filter(
            documento=documento, producto__aiu_suma=True
        ).aggregate(total=Sum("tot_gran_total"))["total"] or Decimal("0")

        if total_para_aiu == Decimal("0"):
            raise DocumentoItemAiuError(
                mensaje="No hay productos que sumen para calcular el valor de AIU",
                solucion="Verifique que existan productos en el documento marcados para sumar en AIU",
            )

        return total_para_aiu

    @staticmethod
    def _obtener_producto_aiu(componente: str) -> Producto:
        """
        Obtener el producto que corresponde al componente AIU especificado.

        Args:
            componente: "A" para Administración, "I" para Imprevistos, "U" para Utilidad

        Returns:
            Producto con aiu_componente igual al componente especificado

        Raises:
            DocumentoItemAiuError: Si no existe un producto definido para el componente o si hay múltiples productos
        """
        nombres_componente = {
            "A": "Administración",
            "I": "Imprevistos",
            "U": "Utilidad",
        }
        nombre = nombres_componente.get(componente, componente)

        productos = Producto.objects.filter(aiu_componente=componente, activo=True)

        count = productos.count()
        if count == 0:
            raise DocumentoItemAiuError(
                mensaje=f"No existe un producto definido como componente de AIU {nombre}",
                solucion=f"Configure un producto activo con aiu_componente={componente}",
            )
        elif count > 1:
            raise DocumentoItemAiuError(
                mensaje=f"Existen múltiples productos activos definidos como componente de AIU {nombre}",
                solucion=f"Solo debe existir un producto activo con aiu_componente={componente}. Revise la configuración de productos.",
            )

        return productos.first()

    @staticmethod
    def _validar_bodega_usuario(user: "AbstractUser") -> None:
        """Validar que el usuario tenga una bodega asignada"""
        if not user.bodega:
            raise DocumentoItemAiuError(
                mensaje="El usuario no tiene bodega asignada",
                solucion="Asigne una bodega al usuario",
            )

    @staticmethod
    def _obtener_o_crear_item_aiu(
        documento: Documento,
        producto: Producto,
        valor: Decimal,
        porcentaje: Decimal,
        componente: str,
        user: "AbstractUser",
    ) -> DocumentoItem:
        """
        Obtener o crear un item AIU para el documento.
        Si existe, lo actualiza; si no, lo crea.
        """
        # Validar bodega del usuario
        DocumentoAiuService._validar_bodega_usuario(user)

        # Buscar si ya existe un item con este producto AIU
        item_existente = DocumentoItem.objects.filter(
            documento=documento, producto=producto
        ).first()

        nombres_componente = {
            "A": "Administración",
            "I": "Imprevistos",
            "U": "Utilidad",
        }
        nombre = nombres_componente.get(componente, componente)
        observacion = f"Componente AIU ({componente}) {nombre} {porcentaje}%"

        if item_existente:
            # Actualizar item existente
            item_existente.cantidad = Decimal("1")
            item_existente.precio_unitario = valor
            item_existente.observaciones = observacion
            item_existente.bodega = user.bodega
            # Recalcular totales del item
            data = {
                "cantidad": item_existente.cantidad,
                "precio_unitario": item_existente.precio_unitario,
            }
            data = DocumentoItemService._calcular_totales(data, documento, producto)
            # Actualizar campos calculados
            for key, value in data.items():
                if hasattr(item_existente, key):
                    setattr(item_existente, key, value)
            item_existente.save()
            return item_existente

        # Crear nuevo item
        numero_item = DocumentoItemService._obtener_siguiente_numero_item(documento.id)
        data = {
            "documento": documento.id,
            "numero_item": numero_item,
            "bodega": user.bodega.id,
            "producto": producto.id,
            "cantidad": Decimal("1"),
            "precio_unitario": valor,
            "observaciones": observacion,
        }

        # Calcular totales
        data = DocumentoItemService._calcular_totales(data, documento, producto)

        serializer = DocumentoItemSerializer(data=data, partial=True)
        if not serializer.is_valid():
            raise DocumentoItemAiuError(
                mensaje=f"Error al crear producto AIU: {serializer.errors}",
                solucion="Verifique los datos del producto",
            )

        item = serializer.save()
        return item

    @staticmethod
    @transaction.atomic
    def registrar_aiu(
        user: "AbstractUser", documento_id: int, contrato_id: int, request=None
    ) -> Dict[str, Any]:
        """
        Registrar AIU a un documento de inventario.

        Args:
            user: Usuario que realiza la operación
            documento_id: ID del documento
            contrato_id: ID del contrato del tercero

        Returns:
            Dict con los datos del documento actualizado
        """
        # Validar permisos
        DocumentoAiuService.validate_permissions(user, "registrar")

        # Validar documento
        documento = DocumentoAiuService._validar_documento(documento_id)

        # Validar contrato
        contrato = DocumentoAiuService._validar_contrato(contrato_id, documento)

        # Calcular total para AIU
        total_para_aiu = DocumentoAiuService._calcular_total_para_aiu(documento)

        # Calcular valores de cada componente AIU
        valores_aiu = {}
        componentes = {
            "A": ("Administración", contrato.porcentaje_administracion),
            "I": ("Imprevistos", contrato.porcentaje_imprevistos),
            "U": ("Utilidad", contrato.porcentaje_utilidad),
        }

        for componente, (nombre, porcentaje) in componentes.items():
            if porcentaje > Decimal("0"):
                valor = total_para_aiu * (porcentaje / Decimal("100"))
                # Redondear a 6 decimales para cumplir con max_decimal_places del modelo
                valor = valor.quantize(Decimal("0.000001"))
                valores_aiu[componente] = {
                    "valor": valor,
                    "porcentaje": porcentaje,
                    "nombre": nombre,
                }

        # Crear o actualizar items AIU
        items_creados = []
        for componente, datos in valores_aiu.items():
            producto = DocumentoAiuService._obtener_producto_aiu(componente)
            item = DocumentoAiuService._obtener_o_crear_item_aiu(
                documento,
                producto,
                datos["valor"],
                datos["porcentaje"],
                componente,
                user,
            )
            items_creados.append(item)

        # Actualizar referencia al contrato en el documento
        documento.contrato = contrato
        documento.save(update_fields=["contrato"])

        # Actualizar totales del documento
        DocumentoItemService._actualizar_totales_documento(documento.id)

        # Registrar log según funcional
        if request:

            create_log_manual(
                request=request,
                action_description="Registra AIU",
                additional_data={
                    "origen": "Documento Inventarios",
                    "identificador": f"{documento.tipo_de_documento.codigo} - {documento.prefijo} - {documento.numero_documento}",
                    "accion": "Modificar",
                    "observacion": "Registra AIU",
                },
            )

        # Retornar datos del documento actualizado (usando el mismo método que "ver")
        return DocumentoService.get_documento_by_id(user, documento.id)

    @staticmethod
    @transaction.atomic
    def eliminar_aiu(
        user: "AbstractUser", documento_id: int, request=None
    ) -> Dict[str, Any]:
        """
        Eliminar AIU de un documento de inventario.

        Args:
            user: Usuario que realiza la operación
            documento_id: ID del documento

        Returns:
            Dict con los datos del documento actualizado
        """
        # Validar permisos
        DocumentoAiuService.validate_permissions(user, "eliminar")

        # Validar documento
        documento = DocumentoAiuService._validar_documento(documento_id)

        # Identificar items AIU (productos con aiu_componente en A, I, U)
        items_aiu = DocumentoItem.objects.filter(
            documento=documento,
            producto__aiu_componente__in=[
                AIUComponenteChoices.Administracion,
                AIUComponenteChoices.Imprevisto,
                AIUComponenteChoices.Utilidad,
            ],
        )

        if not items_aiu.exists():
            raise DocumentoItemAiuError(
                mensaje="No hay productos de AIU en el documento",
                solucion="El documento no tiene productos de AIU para eliminar",
            )

        # Eliminar items AIU
        items_aiu.delete()

        # Remover referencia al contrato en el documento
        documento.contrato = None
        documento.save(update_fields=["contrato"])

        # Actualizar totales del documento
        DocumentoItemService._actualizar_totales_documento(documento.id)

        # Registrar log según funcional
        if request:

            create_log_manual(
                request=request,
                action_description="Remueve componentes AIU",
                additional_data={
                    "origen": "Documento Inventarios",
                    "identificador": f"{documento.tipo_de_documento.codigo} - {documento.prefijo} - {documento.numero_documento}",
                    "accion": "Modificar",
                    "observacion": "Remueve componentes AIU",
                },
            )

        # Retornar datos del documento actualizado (usando el mismo método que "ver")
        return DocumentoService.get_documento_by_id(user, documento.id)
