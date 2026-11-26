# MCP Oceanic IA (`ewoa.mcp_oceanic`)

Servidor **Model Context Protocol** con paridad operativa a OceanicIA: consultas,
escritura con confirmación, informes y PDF. Ver
`docs/mcp-oceanic-paridad-oceanic-ia.md`.

## URL del recurso

- Desarrollo: `http://localhost:8085/mcp-oceanic`
- Variable: `MCP_OCEANIC_RESOURCE_URL`
- Endpoint JSON-RPC: `POST /mcp-oceanic/`

OAuth reutiliza los mismos endpoints que el MCP lectura (`/oauth/authorize`, `/oauth/token`).
El access token lleva `aud` = `MCP_OCEANIC_RESOURCE_URL` cuando se conceden scopes de
escritura o exclusivos de Oceanic IA.

## Variables de entorno

| Variable | Descripción |
|----------|-------------|
| `MCP_OCEANIC_RESOURCE_URL` | URL del recurso (aud JWT, metadata) |
| `MCP_OCEANIC_ISSUER_URL` | Emisor (default: `MCP_ISSUER_URL`) |
| `MCP_OCEANIC_PERMITIR_ANONIMO` | Solo local (`False` en producción) |
| `MCP_OCEANIC_PDF_MAX_BYTES` | Límite PDF en respuesta (default 12 MB) |
| `MCP_JWT_*`, `MCP_ISSUER_URL`, `MCP_OAUTH_LOGIN_URL` | Compartidas con MCP lectura |

## Scopes

- Lectura: `erp:productos:read`, `erp:terceros:read`, `erp:documentos:read`,
  `erp:movimientos:read`, `erp:cartera:read`
- Escritura: `erp:productos:write`, `erp:terceros:write`, `erp:documentos:write`
- Informes: `erp:informes:execute`
- SQL: `erp:consultas:sql` (permiso Django `ia.use_agente_ia`)

## Tools principales

| Tool | Scope |
|------|-------|
| `buscar_productos`, `obtener_producto`, … | lectura (reuso MCP) |
| `consultar_documentos` | `erp:documentos:read` |
| `ejecutar_consulta_sql` | `erp:consultas:sql` |
| `listar_informes_disponibles`, `generar_informe` | `erp:informes:execute` |

**PDF en Claude / ChatGPT:** las respuestas MCP usan bloques `resource` (PDF
embebido), `resource_link` (URL ~15 min) y texto sin base64 truncado. Informes:
`generar_informe` (`formato` `datos_y_pdf` por defecto si hay ruta). Documentos:
`obtener_factura` con `documento_id` adjunta PDF por defecto; o
`obtener_documento_pdf` solo binario.
| `ejecutar_accion_informe` | `erp:informes:execute` |
| `obtener_documento_pdf` | `erp:documentos:read` |
| `crear_tercero`, `crear_producto`, `crear_documento` | write + confirmación |
| `anular_documento` | `erp:documentos:write` |

### Escritura (dos pasos)

1. Llamar con `confirmado: false` → recibe `token_confirmacion` y `vista_previa`.
2. Llamar con `confirmado: true` y `token_confirmacion`.

### PDF en respuesta

```json
{
  "entrega_pdf": {
    "filename": "documento.pdf",
    "content_type": "application/pdf",
    "pdf_base64": "...",
    "sha256": "..."
  }
}
```

## Docker (testing)

Servicio `mcp-oceanic` en `testing.yml`, puerto **8087**.

## Pruebas

```bash
pytest ewoa/mcp_oceanic/tests -q --tb=short
```

## Registro en cliente MCP

Usar `MCP_OCEANIC_RESOURCE_URL` en el descubrimiento OAuth (RFC 8707) y conectar
el cliente a `POST /mcp-oceanic/`.
