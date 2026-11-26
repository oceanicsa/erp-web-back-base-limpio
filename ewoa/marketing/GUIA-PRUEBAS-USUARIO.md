# Guía de pruebas — Servicio al Cliente

Resumen para probar el módulo como usuario final (tenant ERP + admin SaaS).

---

## ¿Para qué sirve cada pantalla?

### ERP tenant (`erp-web-front`)

| Pantalla | Ruta | Para qué sirve |
|---|---|---|
| **Configuración** | `/servicio-cliente/configuracion` | Remitente, hora de envío, tope diario propio, activar tipos de campaña y ver consumo/cupo. |
| **Plantillas** | `/servicio-cliente/plantillas` | Textos de correo por tipo de campaña (variables `{{cliente}}`, `{{empresa}}`, etc.). |
| **Reglas** | `/servicio-cliente/reglas` | Define cuándo se envía, qué plantilla usa y qué cupón emite (descuento + vigencia). |
| **Cupones** | `/servicio-cliente/cupones` | Ver cupones emitidos por el motor; validar o redimir manualmente. |
| **Visitas** | `/servicio-cliente/visitas` | Ver visitas del cliente; registrar visita manual (las de factura las crea el back al cerrar). |
| **Reportes** | `/servicio-cliente/reportes` | Métricas del mes + historial de envíos de correo. |
| **Bajas** *(sin menú)* | `/servicio-cliente/bajas` | Gestionar clientes que no quieren correos comerciales (opt-out). |

**Fuera del menú marketing pero relacionado:**

| Dónde | Para qué |
|---|---|
| **Terceros → Contacto** | Fechas de nacimiento/aniversario + switch «Acepta comunicaciones comerciales» por correo. |
| **Factura de venta** | Botón «Cupón» junto al tercero: validar y aplicar; al cerrar edición se redime. |

### Admin SaaS (`erp-web-admin-front`)

| Pantalla | Para qué |
|---|---|
| **Planes → Servicio al cliente** | Solo **tope diario de correos** del plan (freno de seguridad). |
| **Empresas → Servicio al cliente** | Activar/desactivar módulo, límite mensual opcional y ver consumo del mes. |

### Qué controla cada capa

| Qué | Dónde se define |
|---|---|
| Tope diario del plan | Admin → **Planes → Servicio al cliente** |
| Módulo activo / límite mensual | Admin → **Empresas → Servicio al cliente** |
| Tipos de campaña (fechas, inactividad, visitas) | Tenant → **Configuración** (switches; todas las empresas) |
| Remitente, hora envío, tope diario propio | Tenant → **Configuración** |

---

## Permisos mínimos (tenant)

Sin estos permisos no verás la pantalla o la acción:

| Acción | Permiso |
|---|---|
| Ver configuración | `view_configuracionmarketing` |
| Guardar configuración | `change_configuracionmarketing` |
| Plantillas / reglas CRUD | `view/add/change/delete` de cada modelo |
| Ver cupones / visitas / reportes | `view_cupon`, `view_visitacliente`, `view_enviomarketing` |
| Redimir cupón | `change_cupon` |
| Ejecutar campañas | `marketing_enviar` |

---

## Orden recomendado de prueba (tenant)

### 0. Preparación

1. Usuario con permisos de marketing y al menos un **tercero cliente** con:
   - Correo válido
   - Switch **«Acepta comunicaciones comerciales»** activo
   - `fechaNacimiento` o `fechaAniversario` si probarás fecha especial
2. Empresa con módulo activo y cupo disponible (admin → **Servicio al cliente** en la empresa, o banner en configuración con `puede_enviar: true`).

**Nota:** Fechas especiales, te extrañamos y cupones por visitas están disponibles para **todas** las empresas. No dependen del plan; solo del switch en configuración tenant.

---

### 1. Configuración — `/servicio-cliente/configuracion`

**Probar:**

- [ ] Entra por menú **Servicio al cliente → Configuración**
- [ ] Revisa banner de cupo: límite mensual (si admin lo definió), consumo, disponibles, tope diario del plan, aviso si módulo inactivo o cupo agotado
- [ ] Completa remitente (email + nombre), hora de envío (0–23), tope diario propio (opcional; vacío = solo aplica tope del plan)
- [ ] Activa/desactiva switches: fechas especiales, te extrañamos, cupones por visitas (siempre editables; no bloqueados por plan)
- [ ] Guarda y recarga: datos persisten
- [ ] Si tienes `marketing_enviar`: botón **Ejecutar** (todas las campañas) — solo si cupo lo permite
- [ ] Enlace a **Reportes** funciona

---

### 2. Plantillas — `/servicio-cliente/plantillas`

**Probar:**

- [ ] Crear plantilla: nombre, tipo de campaña, asunto y cuerpo con variables (`{{cliente}}`, `{{empresa}}`, etc.). Sin descuento ni cupón.
- [ ] Editar y eliminar plantilla
- [ ] Buscar por nombre/código/asunto
- [ ] Seleccionar fila → **Vista previa**: modal con HTML del correo (no envía nada, sin tarjeta de cupón)

---

### 3. Reglas — `/servicio-cliente/reglas`

**Probar:**

- [ ] Crear regla **Fecha especial**: plantilla del mismo tipo, descuento, vigencia cupón
- [ ] Crear regla **Te extrañamos**: debe pedir **días de inactividad**
- [ ] Crear regla **Visitas**: debe pedir **visitas requeridas**
- [ ] Campos del otro tipo no deben mostrarse al cambiar tipo
- [ ] Editar / eliminar regla
- [ ] Con `marketing_enviar`: seleccionar una regla → **Ejecutar ahora** → mensaje con envíos/omitidos

---

### 4. Cupones — `/servicio-cliente/cupones`

**Probar:**

- [ ] Tras ejecutar campaña o regla, aparecen cupones en listado (estado EMITIDO)
- [ ] Filtros y búsqueda por código/cliente
- [ ] **Validar**: código + tercero opcional → muestra vigencia y descuento sin consumir
- [ ] **Redimir** (con `change_cupon`): marca cupón REDIMIDO
- [ ] Cupón ya redimido / vencido / de otro cliente → error claro (MKT_004, etc.)
- [ ] No existe alta manual de cupón (solo lectura + acciones)

---

### 5. Visitas — `/servicio-cliente/visitas`

**Probar:**

- [ ] Listado de visitas (origen DOCUMENTO o MANUAL)
- [ ] Alta manual: tercero + documento opcional
- [ ] Visita duplicada misma factura → error MKT_008
- [ ] Cerrar una **factura de venta** con cliente: el back registra visita DOCUMENTO (front no debe hacerlo al guardar)

---

### 6. Reportes — `/servicio-cliente/reportes`

**Probar:**

- [ ] Tarjetas del mes: envíos, exitosos, fallidos, cupones emitidos/redimidos/vigentes, tasa redención
- [ ] Tabla de envíos debajo (email, cliente, regla, éxito/error)
- [ ] Búsqueda y filtros de fecha en historial
- [ ] **Actualizar** recarga resumen + tabla

---

### 7. Bajas (opt-out) — `/servicio-cliente/bajas`

*Ruta directa; no está en menú principal.*

**Probar:**

- [ ] Listar / crear / editar baja por email (tercero y motivo opcionales)
- [ ] Cliente en baja no debe recibir campañas (opt-out en `/servicio-cliente/bajas` o enlace del correo)

---

### 8. Terceros (datos para campañas)

**Ruta:** Facturación → Terceros → editar cliente

**Probar:**

- [ ] **Fecha de nacimiento** (personas naturales)
- [ ] **Fecha de aniversario** (todos)
- [ ] Cliente dado de baja en marketing no debe recibir envíos

---

### 9. Cupón en factura de venta

**Ruta:** Documento factura venta (clase FV), modo edición

**Probar:**

- [ ] Con tercero seleccionado: botón **Cupón** visible
- [ ] Validar código vigente → muestra descuento y vigencia
- [ ] Aplicar → alerta con cupón activo en formulario
- [ ] **Cerrar edición** del documento → cupón pasa a REDIMIDO (con `documento` + `tercero`)
- [ ] Si validación falló, no redimir
- [ ] Quitar cupón (cerrar alerta) antes de cerrar venta

---

## Pruebas admin SaaS (opcional)

### Plan

1. Planes → ícono **Servicio al cliente** en un plan
2. Definir solo **tope diario de correos** (vacío = sin tope diario del plan)
3. Guardar y reabrir: valor persiste

**No configurar aquí:** activación del módulo, correos/mes ni tipos de campaña (eso es por empresa o en tenant).

### Empresa

1. Empresas suscriptor → menú acciones → **Servicio al cliente**
2. Ver consumo del mes, disponibles, tope diario del plan, bloqueos
3. **Servicio al cliente activo** y **límite mensual** (`null` = sin límite mensual para esa empresa)
4. Si `consumo_error`: aviso de que no se leyó BD tenant

---

## Redirects (rutas viejas)

| Vieja | Redirige a |
|---|---|
| `/servicio-cliente` | Configuración |
| `/servicio-cliente/campanias` | Reglas |
| `/servicio-cliente/envios` | Reportes |

---

## Checklist rápido «¿funciona el flujo completo?»

1. Admin: empresa con módulo activo (y límite mensual si aplica); plan con tope diario si quieres probar freno diario  
2. Tenant: configuración + cupo OK (`puede_enviar: true`)  
3. Plantilla + regla activa (tipo acorde)  
4. Tercero con correo + `acepta_marketing` + fecha si aplica  
5. Ejecutar regla o «Ejecutar todas»  
6. Reportes: envío exitoso + cupón emitido  
7. Cupones: validar → redimir (o en FV al cerrar)  
8. Visitas: manual o por cierre de FV  

---

## Qué NO probar (fuera de alcance fase 1)

- SMS, Push, GPS / geofencing  
- Crear cupones a mano por API  
- Registrar visita al guardar factura (solo al **cerrar edición**)  
- Enviar si cupo dice `puede_enviar: false`
