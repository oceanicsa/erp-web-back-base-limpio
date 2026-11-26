from django.apps import AppConfig


class McpOceanicConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ewoa.mcp_oceanic"
    verbose_name = "Servidor MCP Oceanic IA"

    def ready(self) -> None:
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
            ObtenerProducto,
            ObtenerTercero,
        )
        from ewoa.mcp_oceanic.tools.documentos import ObtenerFacturaConPdf
        from ewoa.mcp.tools.movimientos import ConsultarFacturas
        from ewoa.mcp.tools.productos import BuscarProductos
        from ewoa.mcp.tools.terceros import BuscarTerceros
        from ewoa.mcp_oceanic.registry import tools as registro
        from ewoa.mcp_oceanic.tools.escritura import (
            AnularDocumento,
            CrearDocumento,
            CrearProducto,
            CrearTercero,
        )
        from ewoa.mcp_oceanic.tools.informes import (
            EjecutarAccionInforme,
            GenerarInforme,
            ObtenerDocumentoPdf,
        )
        from ewoa.mcp_oceanic.tools.lectura import (
            ConsultarDocumentosAlias,
            EjecutarConsultaSql,
            ListarBodegas,
            ListarCapacidades,
            ListarInformesDisponibles,
        )

        for tool in (
            BuscarProductos(),
            BuscarTerceros(),
            ConsultarFacturas(),
            ConsultarCartera(),
            ListarFormasPago(),
            ListarVendedores(),
            AnalizarDocumentos(),
            AnalizarProductos(),
            AnalizarCartera(),
            ObtenerProducto(),
            ObtenerFacturaConPdf(),
            ObtenerTercero(),
            ConsultarExistencias(),
            AnalizarTerceros(),
            AnalizarVendedores(),
            AnalizarFormasPago(),
            ConsultarDocumentosAlias(),
            EjecutarConsultaSql(),
            ListarInformesDisponibles(),
            ListarBodegas(),
            ListarCapacidades(),
            CrearTercero(),
            CrearProducto(),
            CrearDocumento(),
            AnularDocumento(),
            ObtenerDocumentoPdf(),
            EjecutarAccionInforme(),
            GenerarInforme(),
        ):
            registro.registrar(tool)
