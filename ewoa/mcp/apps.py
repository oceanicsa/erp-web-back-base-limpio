from django.apps import AppConfig


class McpConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ewoa.mcp"
    verbose_name = "Servidor MCP"

    def ready(self) -> None:
        from ewoa.mcp.registry import resources as registro_resources
        from ewoa.mcp.registry import tools as registro_tools
        from ewoa.mcp.resources.cartera import ResourceCarteraCxc, ResourceCarteraCxp
        from ewoa.mcp.resources.existencias import ResourceExistencias
        from ewoa.mcp.resources.facturas import (
            ResourceFacturasCompra,
            ResourceFacturasVenta,
        )
        from ewoa.mcp.resources.formas_pago import ResourceFormasPago
        from ewoa.mcp.resources.productos import ResourceProductos
        from ewoa.mcp.resources.terceros import ResourceTerceros
        from ewoa.mcp.resources.vendedores import ResourceVendedores
        from ewoa.mcp.tools.analisis import (
            AnalizarCartera,
            AnalizarDocumentos,
            AnalizarFormasPago,
            AnalizarProductos,
            AnalizarTerceros,
            AnalizarVendedores,
        )
        from ewoa.mcp.tools.cartera import ConsultarCartera
        from ewoa.mcp.tools.catalogos import ListarFormasPago, ListarVendedores
        from ewoa.mcp.tools.detalle import (
            ConsultarExistencias,
            ObtenerFactura,
            ObtenerProducto,
            ObtenerTercero,
        )
        from ewoa.mcp.tools.movimientos import ConsultarFacturas
        from ewoa.mcp.tools.productos import BuscarProductos
        from ewoa.mcp.tools.terceros import BuscarTerceros

        registro_tools.registrar(BuscarProductos())
        registro_tools.registrar(BuscarTerceros())
        registro_tools.registrar(ConsultarFacturas())
        registro_tools.registrar(ConsultarCartera())
        registro_tools.registrar(ListarFormasPago())
        registro_tools.registrar(ListarVendedores())
        registro_tools.registrar(AnalizarDocumentos())
        registro_tools.registrar(AnalizarProductos())
        registro_tools.registrar(AnalizarCartera())
        registro_tools.registrar(ObtenerProducto())
        registro_tools.registrar(ObtenerFactura())
        registro_tools.registrar(ObtenerTercero())
        registro_tools.registrar(ConsultarExistencias())
        registro_tools.registrar(AnalizarTerceros())
        registro_tools.registrar(AnalizarVendedores())
        registro_tools.registrar(AnalizarFormasPago())

        registro_resources.registrar(ResourceProductos())
        registro_resources.registrar(ResourceTerceros())
        registro_resources.registrar(ResourceVendedores())
        registro_resources.registrar(ResourceFormasPago())
        registro_resources.registrar(ResourceFacturasVenta())
        registro_resources.registrar(ResourceFacturasCompra())
        registro_resources.registrar(ResourceCarteraCxc())
        registro_resources.registrar(ResourceCarteraCxp())
        registro_resources.registrar(ResourceExistencias())
