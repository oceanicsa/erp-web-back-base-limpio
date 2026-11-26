# Paridad MCP Oceanic IA ↔ OceanicIA (chat ERP)

## Resumen

| Capacidad | OceanicIA (chat `/api/ia/`) | MCP (`/mcp-oceanic/`) |
|-----------|----------------------------|------------------------|
| SQL seguro | Sí (Nefer propone, ERP ejecuta) | `ejecutar_consulta_sql` |
| Dashboard KPIs | `dashboard_summary` | No expuesto como tool (solo IA catálogo interno) |
| Informes datos | Nefer + acciones PDF limitadas | `generar_informe` (37 códigos) |
| Informes PDF | Acciones `*_pdf` en `report_catalog.yaml` | `generar_informe` + rutas `pdf_mcp` |
| PDF enlace | `report_delivery` → `/api/ia/pdf/<token>/` | `entrega_pdf.url_descarga` |
| Crear tercero/producto | `crear_*` + confirmación chat | `crear_tercero` / `crear_producto` + token MCP |
| Crear factura | `crear_factura_*` + confirmación | `crear_documento` + confirmación |
| Anular documento | No en catálogo Nefer | `anular_documento` |
| **Modificar** producto/tercero/doc | **No** (ni chat ni catálogo) | **No** |
| **Eliminar** producto/tercero | **No** | **No** |
| Consultar catálogo | Solo vía SQL/Nefer | Tools lectura + analíticas |
| Cupo IA / Nefer | Sí | No (solo OAuth + permisos Django) |
| Análisis informe pantalla | `/api/ia/informes/analisis/` | `generar_informe` (datos tabulares) |

La **lógica de negocio** de escritura MCP reutiliza `IaEntidadCreacionService` y
`report_catalog.yaml` — la misma que OceanicIA.

## Escritura — mismo flujo

1. Vista previa (`confirmado=false` / `requires_confirmation`).
2. Confirmación explícita del usuario.
3. Ejecución con `erp_confirmed=true` / token MCP.

Acciones catálogo IA soportadas en ambos canales:

- `crear_tercero`, `crear_producto`, `crear_factura_venta`, `crear_factura_compra`
- Informes PDF del catálogo (`inventario_resumen_ventas_pdf`, `pos_cuadre_caja_pdf`, …)

## PDF — enlace compartido

Servicio común: `ewoa.ia.services.pdf_enlace_service`.

- Chat ERP: `mode: public_link` → botón **Abrir PDF** (`/api/ia/pdf/<token>/`).
- Tras crear factura: PDF de impresión del documento nuevo.
- MCP: bloques `resource` + `url_descarga` (`/mcp-oceanic/pdf/<token>/`).

Vigencia cache: 15 minutos.

## Campos amigables (crear / anular — sin ids al usuario)

Lógica compartida en `ewoa.ia.services.*_ia_resolver` y `fk_resolver_service`:

| Operación | Campo | Acepta (ejemplos) |
|-----------|-------|-------------------|
| crear_tercero | identificación | NIT, cédula, nombre; infiere `docType` |
| crear_producto | tarifa_iva | `19%`, descripción catálogo |
| crear_producto | tipo_inventario | `Mercancía`, `Servicio` |
| crear_producto | unidad_medida, grupo, subgrupo | nombre / código catálogo |
| crear_documento | tercero, vendedor | NIT, nombre |
| crear_documento | items.producto | nombre, código, referencia |
| crear_documento | items.bodega | nombre, prefijo |
| crear_documento | forma_de_pago | `Contado`, descripción |
| crear_documento | tipo_de_documento | código FV o texto |
| anular_documento | referencia | `PRE-1523` o prefijo + número |

**Editar** maestros/documentos: no hay tool MCP hoy (solo crear + anular doc).

## Brechas conocidas (no son bugs de MCP)

1. **Nefer / microservicio** — MCP no llama a Nefer; el cliente (Claude) razona
   localmente con datos de tools.
2. **Cupo mensual OceanicIA** — no aplica a MCP.
3. **Todos los informes en chat** — el chat Nefer solo conoce acciones del
   `report_catalog.yaml`; MCP conoce los 37 `informe_codigo`.
4. **Actualizar / eliminar** maestros — no existe en catálogo IA; habría que
   ampliar `report_catalog.yaml` + tools MCP de forma coordinada.

## Recomendación operativa

Para **paridad percibida** en informes POS (cuadre, etc.) en el chat ERP:

- Añadir acciones al `report_catalog.yaml` que ya tiene MCP en
  `informe_pdf_rutas.py`, o pedir al usuario que use la pantalla de informe
  (PDF nativo del front).

EOF
