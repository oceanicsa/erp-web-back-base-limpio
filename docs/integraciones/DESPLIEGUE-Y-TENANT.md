# Pasarela integraciones — multi-tenant y admin SaaS

## ¿Hace falta `erp-web-admin-back`?

**No** para esta fase. La pasarela vive en **`erp-web-back`**:

| Dato | Base de datos |
|------|----------------|
| `integracion_cliente` (credenciales) | **default** (catálogo central, como índices Wompi/MCP OAuth) |
| `integracion_mensaje`, `integracion_evento`, `integracion_conexion` | **BD de cada empresa** (tenant) |

El admin SaaS ya provisiona la BD empresa y lanza `migrate` / `migrate_empresa` en el
contenedor ERP (`database_service`). Al añadir la app `integraciones`, las tablas tenant
entran con el **mismo flujo** que `woocommerce`, `inventory`, etc.

No hay sync de catálogos maestros ni API en admin-back para Conexiones en esta entrega.

## Despliegue ERP tenant

1. **Default (una vez por entorno ERP):**
   ```bash
   python manage_prod.py migrate integraciones --noinput
   ```
   Crea `integracion_cliente` en la BD principal.

2. **Cada empresa (existente o nueva tras provisionar):**
   ```bash
   python manage_prod.py migrate_empresa <empresa_id> --noinput
   ```
   Crea `integracion_mensaje`, `integracion_evento` e `integracion_conexion` en el tenant.

3. **Worker** (mismo Redis que eventos contabilidad):
   ```bash
   python manage_prod.py consume_integraciones --loop
   ```

## Cómo se elige la BD en runtime

- **Usuario logueado en el ERP:** `DynamicDatabaseRouter` + middleware (`user.empresa_id`).
- **API pública / worker:** `alias_bd_empresa(empresa_id)` → `CompanyDbResolver` +
  `bind_tenant_context_for_empresa` (mismo patrón que webhooks QR/Wompi).
- **Credencial:** `IntegracionCliente.empresa_id` enlaza con `SuscriptorEmpresa` en default
  antes de abrir el tenant.

## Configuración por empresa (tenant)

En **configuración general** del tenant (opcional):

- `integracion_usuario_servicio` = ID de usuario activo con bodega y permisos de inventario.

O al crear credencial vía API admin: `usuario_integracion_id` en el POST.
