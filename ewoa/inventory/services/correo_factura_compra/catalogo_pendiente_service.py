"""Catálogo placeholder para ítems sin homologar en facturas por correo."""

from __future__ import annotations

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.services.factura_lectura_ia_service import FacturaLecturaError
from ewoa.inventory.services.producto_services import ProductoService

CODIGO_CATALOGO_PENDIENTE_CORREO = "CORREO-PEND"
_NOMBRE_PRODUCTO_PENDIENTE = "Ítem pendiente homologación (correo)"
_NOMBRE_GASTO_PENDIENTE = "Gasto pendiente homologación (correo)"


class CorreoFacturaCatalogoPendienteService:
    @staticmethod
    def resolver_producto_pendiente() -> Producto:
        existente = Producto.objects.filter(
            codigo=CODIGO_CATALOGO_PENDIENTE_CORREO,
            activo=True,
        ).first()
        if existente:
            return existente

        tarifa_iva_id = ConfiguracionGeneral.producto_default_tarifa_iva_id()
        if not tarifa_iva_id:
            tarifa = DianTarifaIva.objects.filter(activo=True).order_by("id").first()
            if not tarifa:
                raise FacturaLecturaError(
                    "No hay tarifa IVA configurada para registrar ítems pendientes."
                )
            tarifa_iva_id = tarifa.id

        unidad = ProductoService.resolver_unidad_medida_por_defecto()
        return Producto.objects.create(
            codigo=CODIGO_CATALOGO_PENDIENTE_CORREO,
            descripcion=_NOMBRE_PRODUCTO_PENDIENTE,
            unidad_medida=unidad,
            tarifa_iva_id=tarifa_iva_id,
            maneja_existencias=False,
            activo=True,
        )

    @staticmethod
    def resolver_gasto_pendiente() -> Gasto:
        existente = Gasto.objects.filter(
            codigo=CODIGO_CATALOGO_PENDIENTE_CORREO,
            activo=True,
        ).first()
        if existente:
            return existente
        return Gasto.objects.create(
            codigo=CODIGO_CATALOGO_PENDIENTE_CORREO,
            nombre=_NOMBRE_GASTO_PENDIENTE,
            activo=True,
        )
