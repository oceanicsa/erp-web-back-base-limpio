# Módulo `ewoa.ia` — Consultas IA (OceanicIA)

Orquestación en **erp-web-back**: chat, SQL seguro, acciones/reportes, auditoría y cupos.  
La IA no se resuelve aquí; el ERP solo manda contexto, valida, ejecuta y responde según el contrato del microservicio.

Documentación general: `/home/braulio07/Oceanic/docs/AGENTE_IA_OCEANIC.md`

## API (`/api/ia/`)

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `cupo/` | Consumo y límite mensual |
| GET/PATCH | `configuracion/` | Contexto de negocio y usuarios habilitados (`ia.manage_configuracion`) |
| GET | `sugerencias/?modulo_activo=pos` | Preguntas frecuentes |
| GET | `sesiones/` | Historial de conversaciones |
| POST | `sesiones/` | Nueva conversación (`modulo_activo`, `titulo`) |
| GET | `sesiones/{id}/` | Detalle con mensajes |
| DELETE | `sesiones/{id}/` | Borrar conversación |
| POST | `sesiones/{id}/mensajes/` | Enviar pregunta |
| POST | `informes/analisis/` | Análisis IA sobre informe ya generado (consume cupo) |
| GET | `informes/cupo/` | Cupo mensual análisis informes (independiente OceanicIA) |
| GET | `informes/insights/` | Historial últimos 10 insights (no consume cupo) |

### Body `mensajes`

```json
{
  "pregunta": "¿Cuáles son mis ventas hoy?",
  "confirmar_sql": false,
  "sql_propuesto": ""
}
```

Por defecto las consultas SQL válidas se ejecutan sin confirmación (`IA_SQL_REQUIRES_USER_CONFIRMATION=false`). El front puede enviar siempre `confirmar_sql: false`.

Confirmación manual (solo si el servidor tiene `IA_SQL_REQUIRES_USER_CONFIRMATION=true`):

```json
{
  "pregunta": "",
  "confirmar_sql": true,
  "sql_propuesto": "SELECT ..."
}
```

## Contrato con el microservicio

En la primera llamada el ERP envía:

```json
{
  "pregunta": "¿Cómo van las ventas de hoy?",
  "session_id": 123,
  "empresa_id": 45,
  "contexto_negocio": "Distribuidora mayorista de tecnologia",
  "modulo_activo": "inventario",
  "historial": [
    { "rol": "assistant", "contenido": "Hola, soy OceanicIA..." },
    { "rol": "user", "contenido": "¿Cómo van las ventas de hoy?" }
  ],
  "depth": 0,
  "max_depth": 2,
  "round": 1
}
```

El ERP espera que la respuesta del microservicio incluya `type`:

```json
{
  "type": "text",
  "message": "Tus ventas de hoy son 1250000"
}
```

```json
{
  "type": "query",
  "sql": "SELECT ...",
  "requires_confirmation": true
}
```

Ejemplo para pedir dashboard como `action`:

```json
{
  "type": "action",
  "action_name": "dashboard_summary",
  "params": {
    "indicadores": ["ventas_kpi", "inventario_kpi"]
  }
}
```

Ejemplo real para el informe de inventario:

```json
{
  "type": "action",
  "action_name": "inventario_resumen_ventas_pdf",
  "params": {
    "fecha_desde": "2026-05-01",
    "fecha_hasta": "2026-05-25",
    "bodegas": "1",
    "tipos_documento": "12,10,9,8,7,6,5,4,3,2,1",
    "incluir_impuestos": true,
    "agrupado_por": "producto"
  }
}
```

Hoy el catálogo quedó enfocado en estos actions:

- `dashboard_summary`
- `inventario_resumen_ventas_pdf`
- `crear_factura_venta` / `crear_factura_compra`
- `crear_tercero`
- `crear_producto`

Contrato Nefer (payload = JSON HTTP de serializers): [`docs/NEFER_CREACION_FACTURAS.md`](docs/NEFER_CREACION_FACTURAS.md).

Confirmación de creación (después del resumen del ERP):

```json
{
  "pregunta": "",
  "confirmar_accion": true,
  "accion_propuesta": {
    "action_name": "crear_factura_venta",
    "params": {
      "tercero_id": 12,
      "items": [
        {
          "producto_id": 55,
          "cantidad": "2",
          "precio_unitario": "15000",
          "bodega_id": 1
        }
      ]
    }
  }
}
```

Y `agrupado_por` acepta estos valores:

- `almacen_producto`
- `producto`
- `grupo`
- `medios_publicitarios`
- `bodega_grupo`
- `vendedor_producto`
- `producto_fecha`
- `tarifa_iva_producto`
- `tipo_bodega_um`
- `proveedor`
- `tipo_documento`
- `cliente_producto`
- `informe_fiscal`

### Flujo backend

- `text`: el ERP entrega el mensaje al usuario.
- `query`: el ERP valida SQL, ejecuta en la BD tenant y hace una segunda llamada al microservicio con los resultados.
- `action`: el ERP resuelve la acción contra su catálogo local, valida parámetros obligatorios y ejecuta el handler/endpoint interno si ya están completos.

Si la acción tiene `continue_with_microservice=true` en el catálogo, el ERP ejecuta la acción y hace una segunda llamada al microservicio con el resultado. Hoy esto aplica a `dashboard_summary` y `inventario_resumen_ventas_pdf`; en reportes el ERP envía un resultado resumido como `Reporte generado y entregado.` sin adjuntar el binario, y espera de vuelta un `type=text` corto como `Reporte enviado al usuario`.

## Permisos y cupo (2.1.2)

- **Admin** (`SuscriptorEmpresa`): `ia_consultas_activo`, `ia_limite_consultas_mensual`, `ia_consultas_vigencia_hasta`
- API interna admin: `GET/PATCH /api/internal/empresas/{id}/consultas-ia/`
- **ERP** lee cupo vía `ADMIN_DATABASE_URL` o `ADMIN_API_BASE_URL`
- Tenant: `usuarios_habilitados_ids` + opcional `habilitado_empresa` si admin no está enlazado
- Django: `ia.use_agente_ia`

## Esquema Nefer (2.1.1)

Referencia en `ewoa/ia/data/schema_metadata_nefer.json` (**v1.2**, columnas completas por tabla) para **entregar manualmente a Nefer**. Incluye tablas físicas alineadas con `sql_safety_service.py` y ejemplos `resolucion_nombre_a_id` para filtros del reporte. El ERP no lo envía en cada petición.

### Creación (factura / tercero / producto)

Referencia estática de **llaves del payload HTTP**: `ewoa/ia/data/creacion_payloads_nefer.json`.  
Contrato narrativo: `ewoa/ia/docs/NEFER_CREACION_FACTURAS.md`.  
Tampoco se envían en cada `/interpret`: Nefer los carga en entrenamiento / system prompt. En runtime solo resuelve FKs con `type=query` y emite `type=action`.

## Desarrollo local

1. Migrar BD empresa: `python manage.py migrate_empresa <empresa_id>`
2. Habilitar en shell o admin Django:

```python
from ewoa.ia.models import IaConfiguracionEmpresa
c, _ = IaConfiguracionEmpresa.objects.get_or_create(pk=1)
c.habilitado_empresa = True
c.usuarios_habilitados_ids = [<USER_ID>]
c.save()
```

3. Variables en `.env` (microservicio Nefer):

```env
# Solo la URL base (sin /v1/interpret; el cliente la agrega)
IA_MICROSERVICE_URL=https://consultasiaerp.oceanicsa.com
IA_MICROSERVICE_TOKEN=tu-token-secreto
IA_MICROSERVICE_TIMEOUT=60
```

Header enviado si hay token: `x-api-token: <IA_MICROSERVICE_TOKEN>`.

Cupo análisis informes: admin `informe_ia_activo` / `informe_ia_limite_mensual` (default **10**), API admin `informe-ia-estado` e internal `informe-ia-cupo/`. **No** usa cupo OceanicIA (`/api/ia/cupo/`).

Análisis IA sobre informes: misma **`IA_MICROSERVICE_URL`** + **`IA_MICROSERVICE_TOKEN`** que el chat Nefer; el cliente llama `POST /informe/analisis` en ese host (**consultasia-erpweb**).

### Tono de `acciones` (informes)

El back envía directrices para que **`acciones`** sean pasos estratégicos de negocio
(metas, mix, promociones), no checklist operativo del ERP (cierre de día,
consignaciones, soportes). Implementación: `informe_ia_directrices.py`.

Campos extra en el JSON hacia el micro:

| Campo | Dónde | Uso |
|-------|--------|-----|
| `datos.texto_resumen` | Prefijo | Bloque `=== INSTRUCCIONES PARA EL MODELO ===` + datos |
| `directrices_analisis` | Raíz | Mismo bloque (hasta 2000 chars) para lectura explícita |

Detalle front: `ewoa/ia/docs/FRONT_IA_INFORMES.md`.

4. Opcional: `IA_LIMITE_MENSUAL_DEFAULT`

## Estructura

```
ewoa/ia/
  models/          # conversación, mensajes, auditoría, configuración
  views/           # ViewSet + APIView
  serializers/
  services/        # orquestador, SQL, cupo, cliente microservicio
  errors/          # IaError (formato estándar ERP)
  migrations/
  data/report_catalog.yaml
```
