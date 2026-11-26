"""
Servicios para manejar el consumo de kits en documentos de inventario.
"""

import logging
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError
from ewoa.inventory.models.documentos import Documento, DocumentoItem, OrigenChoices
from ewoa.inventory.models.productos import KitComponente, Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.consecutivo_services import ConsecutivoService
from ewoa.inventory.services.kit_costo_services import KitCostoService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()

logger = logging.getLogger(__name__)
_LOG_PREFIX = "[items-documento-inv-kit]"


class DocumentoKitService:
    """
    Servicio para manejar la lógica de consumo de kits en documentos.
    """

    @staticmethod
    def _es_produccion_entrada_kit(tipo: TipoDocumento) -> bool:
        """
        Movimiento entrada con consumo de kits (documento de producción).
        """
        return bool(
            tipo.kit_generar_consumo
            and int(tipo.clase_documento) == TipoDocumentoConstants.CLASE_MOVIMIENTO
            and tipo.naturaleza == TipoDocumentoConstants.NATURALEZA_ENTRADA
        )

    @staticmethod
    def _sincronizar_costo_entrada_produccion(  # pylint: disable=protected-access
        item_origen: DocumentoItem,
    ) -> None:
        """
        Costo del producto producido = suma costo_total consumos del ítem
        + costo_adicional del kit × cantidad; actualiza costo_ultimo del kit.
        """
        from ewoa.inventory.services.documento_item_services import DocumentoItemService

        documento = item_origen.documento
        tipo = documento.tipo_de_documento
        if not DocumentoKitService._es_produccion_entrada_kit(tipo):
            return
        if not documento.documento_consumo_kit_id:
            return

        consumos = DocumentoItem.objects.filter(
            documento_id=documento.documento_consumo_kit_id,
            item_origen_id=item_origen.id,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
        )
        if not consumos.exists():
            return

        total_consumo = sum(
            Decimal(str(c.costo_total or 0)) for c in consumos.only("costo_total")
        )
        cantidad = Decimal(str(item_origen.cantidad))
        if cantidad <= 0:
            return

        producto = item_origen.producto
        adicional = Decimal(str(producto.costo_adicional or 0)) * cantidad
        costo_total = total_consumo + adicional
        costo_unitario = costo_total / cantidad

        costo_unitario_lim = DocumentoItemService._limitar_decimal(
            costo_unitario, max_digits=18, decimal_places=6
        )
        costo_total_lim = DocumentoItemService._limitar_decimal(
            costo_total, max_digits=20, decimal_places=6
        )
        tot_lim = DocumentoItemService._limitar_decimal(
            costo_total, max_digits=20, decimal_places=6
        )

        item_origen.costo_unitario = costo_unitario_lim
        item_origen.costo_total = costo_total_lim
        item_origen.traslado_costo_unitario = costo_unitario_lim
        item_origen.traslado_costo_total = costo_total_lim
        item_origen.tot_base = tot_lim
        item_origen.tot_valor_total = tot_lim
        item_origen.tot_gran_total = tot_lim
        item_origen.save(
            update_fields=[
                "costo_unitario",
                "costo_total",
                "traslado_costo_unitario",
                "traslado_costo_total",
                "tot_base",
                "tot_valor_total",
                "tot_gran_total",
            ]
        )

        if producto.es_kit:
            nuevo_ultimo = costo_unitario_lim.quantize(Decimal("0.0001"))
            if producto.costo_ultimo != nuevo_ultimo:
                Producto.objects.filter(pk=producto.pk).update(
                    costo_ultimo=nuevo_ultimo
                )
                KitCostoService.propagar_costo_a_kits_padre(producto.pk)

        DocumentoItemService._actualizar_totales_documento(documento.id)

        logger.info(
            "%s produccion.costo_sincronizado | item_id=%s costo_unitario=%s "
            "costo_total=%s total_consumo=%s adicional=%s",
            _LOG_PREFIX,
            item_origen.id,
            costo_unitario_lim,
            costo_total_lim,
            total_consumo,
            adicional,
        )

    @staticmethod
    def _limitar_cantidad_decimales(cantidad: Decimal) -> Decimal:
        """Limitar cantidad a 6 decimales según el modelo DocumentoItem.cantidad.

        Args:
            cantidad: Cantidad a limitar

        Returns:
            Cantidad limitada a 6 decimales
        """
        # Redondear a 6 decimales
        return cantidad.quantize(Decimal("0.000001"))

    @staticmethod
    @transaction.atomic
    def procesar_consumo_kit_al_adicionar_item(
        item: DocumentoItem, user: "AbstractUser"
    ) -> Optional[Documento]:
        """Procesar consumo de kits al adicionar un item.

        Args:
            item: Item del documento que puede ser un kit
            user: Usuario autenticado

        Returns:
            Documento de consumo creado o None si no aplica
        """
        # Verificar si el producto es un kit
        if not item.producto.es_kit:
            return None

        # Verificar si el tipo de documento genera consumo
        tipo_documento = item.documento.tipo_de_documento
        if not tipo_documento.kit_generar_consumo:
            return None

        # Validar que existe tipo de documento para consumo
        tipo_documento_consumo = tipo_documento.kit_tipo_documento
        if not tipo_documento_consumo:
            raise DocumentoItemCreateError(
                mensaje="Tipo de documento para consumo de kits no existe"
            )

        # Validar que el tipo de documento para consumo está activo
        if not tipo_documento_consumo.activo:
            raise DocumentoItemCreateError(
                mensaje="Tipo de documento para consumo de kits está inactivo"
            )

        # Obtener componentes activos del kit
        componentes = KitComponente.objects.filter(
            producto_kit=item.producto, activo=True
        ).select_related("producto_componente")

        # Inicializar documento_consumo como None
        # Se creará solo si hay componentes válidos para procesar
        documento_consumo = None

        logger.info(
            "%s adicionar_item.inicio | item_id=%s documento_id=%s producto_kit_id=%s "
            "cantidad_item=%s componentes=%s",
            _LOG_PREFIX,
            item.id,
            item.documento_id,
            item.producto_id,
            item.cantidad,
            componentes.count(),
        )

        # Procesar cada componente
        for componente in componentes:
            # Calcular cantidad para el componente
            cantidad_componente_raw = item.cantidad * componente.cantidad

            # Limitar a 6 decimales (según el modelo DocumentoItem.cantidad)
            cantidad_componente = DocumentoKitService._limitar_cantidad_decimales(
                cantidad_componente_raw
            )

            logger.info(
                "%s adicionar_item.componente | item_id=%s componente_id=%s "
                "cantidad_kit_por_unidad=%s cantidad_item=%s cantidad_raw=%s "
                "cantidad_final=%s",
                _LOG_PREFIX,
                item.id,
                componente.producto_componente_id,
                componente.cantidad,
                item.cantidad,
                cantidad_componente_raw,
                cantidad_componente,
            )

            # Si la cantidad resultante es cero, no se registra
            if cantidad_componente == 0:
                continue

            # Sub-kit: descarga el kit (bolsa); MP solo en producción.
            # Obtener o crear documento de consumo solo cuando hay que adicionar un item
            # Controlar que solo se cree uno (se crea solo la primera vez)
            if documento_consumo is None:
                documento_consumo = (
                    DocumentoKitService._obtener_o_crear_documento_consumo(
                        documento_origen=item.documento,
                        tipo_documento_consumo=tipo_documento_consumo,
                        user=user,
                    )
                )

            # Crear item de consumo
            DocumentoKitService._crear_item_consumo(
                documento_consumo=documento_consumo,
                item_origen=item,
                componente=componente,
                cantidad_componente=cantidad_componente,
                user=user,
            )

        # Actualizar referencia en documento origen solo si se creó documento de consumo
        if documento_consumo is not None:
            item.documento.documento_consumo_kit = documento_consumo
            item.documento.save(update_fields=["documento_consumo_kit"])
            DocumentoKitService._sincronizar_costo_entrada_produccion(item)

        return documento_consumo

    @staticmethod
    @transaction.atomic
    def procesar_consumo_kit_al_eliminar_item(item: DocumentoItem) -> None:
        """Procesar consumo de kits al eliminar un item.

        Args:
            item: Item del documento que puede ser un kit
        """
        # Verificar si el producto es un kit
        if not item.producto.es_kit:
            return

        # Verificar si el documento tiene documento de consumo
        documento = item.documento
        if not documento.documento_consumo_kit:
            return

        documento_consumo = documento.documento_consumo_kit

        # Eliminar items de consumo y limpiar documento si queda vacío
        DocumentoKitService._eliminar_items_consumo_y_limpiar_documento(
            documento_consumo=documento_consumo,
            item_origen=item,
            documento_origen=documento,
        )

    @staticmethod
    @transaction.atomic
    def procesar_consumo_kit_al_modificar_item(
        item: DocumentoItem,
        producto_anterior: Optional[Producto],
        user: "AbstractUser",
    ) -> None:
        """Procesar consumo de kits al modificar un item.

        Args:
            item: Item del documento modificado
            producto_anterior: Producto anterior del item (None si no cambió)
            user: Usuario autenticado
        """
        # Determinar si se debe procesar kit
        producto_es_kit = item.producto.es_kit
        producto_anterior_era_kit = (
            producto_anterior.es_kit if producto_anterior else False
        )

        logger.info(
            "%s modificar_item.inicio | item_id=%s documento_id=%s cantidad_item=%s "
            "producto_es_kit=%s producto_anterior_era_kit=%s producto_anterior_id=%s",
            _LOG_PREFIX,
            item.id,
            item.documento_id,
            item.cantidad,
            producto_es_kit,
            producto_anterior_era_kit,
            producto_anterior.id if producto_anterior else None,
        )

        # Si el producto cambió de kit a no kit, eliminar consumos directamente
        if producto_anterior_era_kit and not producto_es_kit:
            # Eliminar consumos directamente sin verificar el producto actual
            documento = item.documento
            if documento.documento_consumo_kit:
                documento_consumo = documento.documento_consumo_kit
                # Eliminar items de consumo y limpiar documento si queda vacío
                DocumentoKitService._eliminar_items_consumo_y_limpiar_documento(
                    documento_consumo=documento_consumo,
                    item_origen=item,
                    documento_origen=documento,
                )
            return

        # Si el producto no es kit, no hay nada que procesar
        if not producto_es_kit:
            return

        # Kit: quitar consumos viejos y volver a generar.
        if item.documento.documento_consumo_kit:
            items_consumo_anteriores = DocumentoItem.objects.filter(
                documento=item.documento.documento_consumo_kit,
                origen_movimiento=OrigenChoices.EXPLOSION_KIT,
                item_origen=item,
            )
            eliminados = list(
                items_consumo_anteriores.values_list("id", "producto_id", "cantidad")
            )
            logger.info(
                "%s modificar_item.elimina_consumos_anteriores | item_id=%s "
                "consumos=%s",
                _LOG_PREFIX,
                item.id,
                eliminados,
            )
            items_consumo_anteriores.delete()

        # Luego crear nuevos consumos si aplica
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

    @staticmethod
    @transaction.atomic
    def _eliminar_items_consumo_y_limpiar_documento(
        documento_consumo: Documento,
        item_origen: DocumentoItem,
        documento_origen: Documento,
    ) -> None:
        """Eliminar items de consumo que se originaron de un item y limpiar documento si
        queda vacío.

        Args:
            documento_consumo: Documento de consumo
            item_origen: Item origen del kit
            documento_origen: Documento origen
        """
        # Obtener todos los items de consumo que se originaron de este item
        items_consumo = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item_origen,
        )

        # Eliminar items de consumo
        items_consumo.delete()

        # Si el documento de consumo queda sin items, eliminarlo
        if not DocumentoItem.objects.filter(documento=documento_consumo).exists():
            documento_consumo.delete()
            # Limpiar referencia en documento origen
            documento_origen.documento_consumo_kit = None
            documento_origen.save(update_fields=["documento_consumo_kit"])

    @staticmethod
    def _obtener_o_crear_documento_consumo(
        documento_origen: Documento,
        tipo_documento_consumo: TipoDocumento,
        user: "AbstractUser",
    ) -> Documento:
        """Obtener o crear documento de consumo para el documento origen.

        Args:
            documento_origen: Documento que genera el consumo
            tipo_documento_consumo: Tipo de documento para el consumo
            user: Usuario autenticado

        Returns:
            Documento de consumo
        """
        # Si ya existe documento de consumo, retornarlo
        if documento_origen.documento_consumo_kit:
            return documento_origen.documento_consumo_kit

        # Validar bodega del usuario
        if not user.bodega:
            raise DocumentoItemCreateError(
                mensaje="El usuario no tiene bodega asignada",
                solucion="Asigne una bodega al usuario",
            )

        # Obtener prefijo de la bodega del usuario
        prefijo = user.bodega.prefijo

        # Obtener siguiente número de documento
        # Nota: Se requiere pasar explícitamente los parámetros porque:
        # - tipo_documento_consumo puede ser diferente al tipo del documento origen
        # - prefijo viene de la bodega del usuario, no del documento origen
        # - fecha_documento se toma del documento origen para mantener consistencia
        numero_documento = ConsecutivoService.obtener_siguiente_consecutivo_documento(
            tipo_documento=tipo_documento_consumo,
            prefijo=prefijo,
            fecha_documento=documento_origen.fecha,
            incrementar=True,
        )

        # Preparar datos del documento de consumo
        observaciones = (
            f"Consumo del dcto: [{documento_origen.tipo_de_documento.descripcion}] "
            f"{documento_origen.prefijo}:{documento_origen.numero_documento}"
        )

        # Crear documento de consumo
        documento_consumo = Documento.objects.create(
            tipo_de_documento=tipo_documento_consumo,
            prefijo=prefijo,
            numero_documento=numero_documento,
            fecha=documento_origen.fecha,
            documento_origen=documento_origen,
            origen=OrigenChoices.EXPLOSION_KIT,
            estado_edicion=0,  # En edición
            anulado=False,
            usuario=user,
            observaciones=observaciones,
        )

        # Copiar campos del documento origen si el tipo de documento lo requiere
        DocumentoKitService._copiar_campos_documento_origen(
            documento_origen, documento_consumo, tipo_documento_consumo
        )

        return documento_consumo

    @staticmethod
    def _copiar_campos_documento_origen(
        documento_origen: Documento,
        documento_consumo: Documento,
        tipo_documento_consumo: TipoDocumento,
    ) -> None:
        """Copiar campos del documento origen al documento de consumo según
        configuración.

        Args:
            documento_origen: Documento origen
            documento_consumo: Documento de consumo
            tipo_documento_consumo: Tipo de documento para consumo
        """
        # Copiar tercero si el tipo de documento lo requiere y el origen lo tiene
        if (
            tipo_documento_consumo.cab_req_tercero
            >= TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
            and documento_origen.tercero
            and not documento_consumo.tercero
        ):
            documento_consumo.tercero = documento_origen.tercero

        # Copiar vendedor si el tipo de documento lo requiere y el origen lo tiene
        if (
            tipo_documento_consumo.cab_req_vendedor
            >= TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
            and documento_origen.vendedor
            and not documento_consumo.vendedor
        ):
            documento_consumo.vendedor = documento_origen.vendedor

        # Copiar forma de pago si el tipo de documento lo requiere y el origen lo tiene
        if (
            tipo_documento_consumo.cab_req_forma_pago
            >= TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
            and documento_origen.forma_de_pago
            and not documento_consumo.forma_de_pago
        ):
            documento_consumo.forma_de_pago = documento_origen.forma_de_pago

        # Guardar cambios
        campos_actualizar = []
        if documento_consumo.tercero:
            campos_actualizar.append("tercero")
        if documento_consumo.vendedor:
            campos_actualizar.append("vendedor")
        if documento_consumo.forma_de_pago:
            campos_actualizar.append("forma_de_pago")

        if campos_actualizar:
            documento_consumo.save(update_fields=campos_actualizar)

    @staticmethod
    def _crear_item_consumo(  # pylint: disable=protected-access
        documento_consumo: Documento,
        item_origen: DocumentoItem,
        componente: KitComponente,
        cantidad_componente: Decimal,
        user: "AbstractUser",
    ) -> DocumentoItem:
        """Crear item de consumo en el documento de consumo.

        Args:
            documento_consumo: Documento de consumo
            item_origen: Item origen del kit
            componente: Componente del kit
            cantidad_componente: Cantidad calculada para el componente
            user: Usuario autenticado

        Returns:
            Item de consumo creado
        """
        # Importaciones locales para evitar importación circular
        from ewoa.inventory.serializers.documentos import DocumentoItemSerializer
        from ewoa.inventory.services.documento_item_services import DocumentoItemService

        # Obtener siguiente número de item
        numero_item = DocumentoItemService._obtener_siguiente_numero_item(
            documento_consumo.id
        )

        # Preparar observaciones
        observaciones = (
            f"Viene del kit {item_origen.producto.codigo}, "
            f"item {item_origen.numero_item} x {item_origen.cantidad} uds"
        )

        # Asegurar que la cantidad esté limitada a 6 decimales
        cantidad_limite = DocumentoKitService._limitar_cantidad_decimales(
            cantidad_componente
        )

        # Preparar datos del item de consumo
        data_item = {
            "documento": documento_consumo.id,
            "numero_item": numero_item,
            "bodega": item_origen.bodega.id,
            "producto": componente.producto_componente.id,
            "cantidad": cantidad_limite,
            "origen_movimiento": OrigenChoices.EXPLOSION_KIT,
            "item_origen": item_origen.id,
            "observaciones": observaciones,
        }

        producto_componente = componente.producto_componente

        costo_promedio = DocumentoItemService._obtener_costo_producto_para_venta(
            producto_id=producto_componente.id,
            bodega_id=item_origen.bodega_id,
            fecha=documento_consumo.fecha,
        )
        if costo_promedio > 0:
            data_item["costo_unitario"] = DocumentoItemService._limitar_decimal(
                costo_promedio, max_digits=18, decimal_places=6
            )
            data_item["costo_total"] = DocumentoItemService._limitar_decimal(
                costo_promedio * cantidad_limite, max_digits=20, decimal_places=6
            )

        # Calcular totales del item
        data_item = DocumentoItemService._calcular_totales(
            data_item, documento_consumo, producto_componente
        )

        # Crear item de consumo
        serializer = DocumentoItemSerializer(data=data_item, partial=True)
        serializer.is_valid(raise_exception=True)
        item_consumo = serializer.save()

        return item_consumo

    @staticmethod
    @transaction.atomic
    def eliminar_items_consumo_al_eliminar_documento_origen(
        documento_origen: Documento,
    ) -> None:
        """Eliminar items de consumo al eliminar documento origen.

        Args:
            documento_origen: Documento origen que se está eliminando
        """
        # Verificar si tiene documento de consumo
        if not documento_origen.documento_consumo_kit:
            return

        documento_consumo = documento_origen.documento_consumo_kit

        # Obtener todos los items del documento origen
        items_origen = DocumentoItem.objects.filter(documento=documento_origen)

        # Obtener IDs de items origen
        items_origen_ids = list(items_origen.values_list("id", flat=True))

        # Eliminar items de consumo que se originaron de estos items
        items_consumo = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen_id__in=items_origen_ids,
        )

        items_consumo.delete()

        # Si el documento de consumo queda sin items, eliminarlo
        if not DocumentoItem.objects.filter(documento=documento_consumo).exists():
            documento_consumo.delete()

    @staticmethod
    @transaction.atomic
    def remover_referencia_al_eliminar_documento_consumo(
        documento_consumo: Documento,
    ) -> None:
        """Remover referencia en documento origen al eliminar documento de consumo.

        Args:
            documento_consumo: Documento de consumo que se está eliminando
        """
        # Obtener documento origen
        documento_origen = documento_consumo.documento_origen
        if not documento_origen:
            return

        # Remover referencia
        documento_origen.documento_consumo_kit = None
        documento_origen.save(update_fields=["documento_consumo_kit"])
