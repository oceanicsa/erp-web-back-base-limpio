# Trigger de Verificación de Saldos de Inventario

## 📋 Descripción General

El trigger de verificación de saldos es un sistema de validación que **verifica automáticamente** que los saldos calculados en la tabla `ine_saldo_producto` sean correctos, comparándolos con los movimientos reales registrados en `inm_documento_item`.

Este sistema actúa como un **mecanismo de auditoría y validación** que detecta inconsistencias en los cálculos de saldos, sin bloquear las operaciones normales del sistema.

---

## 🎯 Objetivo

Garantizar la **integridad de los datos** de inventario verificando que:

1. ✅ El `saldo_total` (cantidad) sea correcto
2. ✅ El `costo_total` (valor) sea correcto
3. ✅ El `ultimo_costo` sea correcto cuando corresponde

---

## 🏗️ Arquitectura del Sistema

### Componentes Principales

```
┌─────────────────────────────────────────────────────────┐
│  inm_documento_item (Movimientos de inventario)         │
│  - INSERT, UPDATE, DELETE                                │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────────┐
│  trg_inm_documento_item_saldos (Trigger principal)      │
│  - Calcula y actualiza saldos automáticamente          │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────────┐
│  ine_saldo_producto (Saldos calculados)                 │
│  - saldo_total, costo_total, ultimo_costo               │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────────┐
│  trg_verificar_saldo_producto (Trigger de verificación) │
│  - Verifica que los saldos sean correctos               │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────────┐
│  fn_calcular_saldo_esperado (Función de cálculo)        │
│  - Calcula el saldo esperado desde movimientos          │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────────┐
│  fn_verificar_saldo (Función de verificación)          │
│  - Compara saldo actual vs esperado                     │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────────┐
│  audit_logentry (Registro de inconsistencias)          │
│  - Log de errores detectados                            │
└─────────────────────────────────────────────────────────┘
```

---

## 🔧 Funciones Principales

### 1. `fn_calcular_saldo_esperado`

**Propósito:** Calcula el saldo esperado basándose en los movimientos reales de documentos.

**Parámetros:**
- `p_anio`: Año del período
- `p_mes`: Mes del período
- `p_bodega_id`: ID de la bodega
- `p_producto_id`: ID del producto

**Lógica de Cálculo:**

```sql
1. Obtener saldo del período anterior
   └─> Busca el último saldo antes del período actual

2. Para cada movimiento en el período:
   ├─> Si es ENTRADA (E): signo = +1
   ├─> Si es SALIDA (S): signo = -1
   └─> Si es TRASLADO (T): se procesa por bodega

3. Calcular delta de cantidad:
   └─> delta_cantidad = cantidad × signo

4. Calcular costo unitario:
   ├─> Si NO toma costo promedio Y tiene costo_unitario > 0
   │   └─> Usa costo_unitario del ítem
   ├─> Si toma costo promedio O no tiene costo_unitario
   │   ├─> Intenta usar costo_ultimo del producto
   │   ├─> Si no, calcula costo promedio del saldo actual
   │   └─> Si no, usa costo_unitario del ítem
   └─> delta_costo = delta_cantidad × costo_unitario

5. Acumular saldos:
   ├─> saldo_total = saldo_anterior + delta_cantidad
   ├─> costo_total = costo_anterior + delta_costo
   └─> ultimo_costo = costo_unitario (solo si es entrada)

6. Si saldo_total = 0:
   └─> costo_total = 0 (ajuste automático)
```

**Retorna:**
- `saldo_total_esperado`: Cantidad esperada
- `costo_total_esperado`: Costo total esperado
- `ultimo_costo_esperado`: Último costo esperado

---

### 2. `fn_verificar_saldo`

**Propósito:** Verifica un saldo específico comparándolo con el esperado.

**Parámetros:**
- `p_saldo_id`: ID del registro de saldo a verificar

**Lógica de Verificación:**

```sql
1. Obtener saldo actual de la base de datos
   └─> Lee saldo_total, costo_total, ultimo_costo

2. Calcular saldo esperado
   └─> Llama a fn_calcular_saldo_esperado()

3. Calcular diferencias:
   ├─> diferencia_saldo = |saldo_actual - saldo_esperado|
   └─> diferencia_costo = |costo_actual - costo_esperado|

4. Verificar si es correcto:
   └─> Tolerancia: 0.000001 (para errores de redondeo)
   └─> es_correcto = (diferencia_saldo ≤ tolerancia) AND 
                      (diferencia_costo ≤ tolerancia)

5. Generar mensaje:
   ├─> Si es correcto: mensaje de confirmación
   └─> Si hay error: mensaje detallado con diferencias
```

**Retorna:**
- `es_correcto`: BOOLEAN indicando si el saldo es correcto
- `mensaje`: TEXT con descripción del resultado
- `saldo_total_actual`: Valor actual en la BD
- `saldo_total_esperado`: Valor esperado calculado
- `costo_total_actual`: Costo actual en la BD
- `costo_total_esperado`: Costo esperado calculado
- `diferencia_saldo`: Diferencia en cantidad
- `diferencia_costo`: Diferencia en costo

---

### 3. `trg_verificar_saldo_producto` (Trigger)

**Propósito:** Se ejecuta automáticamente después de cada INSERT/UPDATE en `ine_saldo_producto`.

**Cuándo se ejecuta:**
- ✅ Después de INSERT (cuando se crea un nuevo saldo)
- ✅ Después de UPDATE (cuando se actualiza un saldo existente)
- ❌ NO se ejecuta en DELETE

**Lógica del Trigger:**

```sql
1. Verificar si la verificación está habilitada:
   └─> Lee configuración: empresa_saldos_inv_verificar_automaticamente
   └─> Si no está habilitada → RETORNA (no hace nada)

2. Si está habilitada:
   ├─> Llama a fn_verificar_saldo(NEW.id)
   └─> Obtiene resultado de verificación

3. Si hay inconsistencia (es_correcto = FALSE):
   └─> Registra en audit_logentry:
       ├─> action: 'VERIFICACION_SALDO'
       ├─> changes: Mensaje detallado con diferencias
       ├─> object_id: ID del saldo verificado
       ├─> table_name: 'ine_saldo_producto'
       └─> timestamp: Fecha/hora de la verificación

4. NO lanza excepción:
   └─> Permite que la operación continúe
   └─> Solo registra la inconsistencia para revisión posterior
```

**Características importantes:**
- ⚡ **No bloquea operaciones**: No lanza excepciones, solo registra
- 🔧 **Configurable**: Se puede habilitar/deshabilitar desde configuración
- 📊 **Auditable**: Todas las inconsistencias quedan registradas

---

## 📊 Funciones de Verificación Masiva

### 4. `fn_verificar_saldos_periodo`

**Propósito:** Verifica todos los saldos de un período específico.

**Parámetros:**
- `p_anio`: Año del período
- `p_mes`: Mes del período (opcional, NULL = todo el año)

**Uso:**
```sql
-- Verificar todos los saldos de enero 2025
SELECT * FROM fn_verificar_saldos_periodo(2025, 1);

-- Verificar todos los saldos de 2025
SELECT * FROM fn_verificar_saldos_periodo(2025, NULL);
```

**Retorna:** Tabla con todos los saldos del período y sus resultados de verificación.

---

### 5. `fn_verificar_saldos_producto`

**Propósito:** Verifica todos los saldos de un producto específico.

**Parámetros:**
- `p_producto_id`: ID del producto
- `p_bodega_id`: ID de la bodega (opcional, NULL = todas las bodegas)

**Uso:**
```sql
-- Verificar todos los saldos de un producto en todas las bodegas
SELECT * FROM fn_verificar_saldos_producto(123, NULL);

-- Verificar saldos de un producto en una bodega específica
SELECT * FROM fn_verificar_saldos_producto(123, 456);
```

**Retorna:** Tabla con todos los saldos del producto y sus resultados de verificación.

---

## 🔄 Flujo de Ejecución Completo

### Escenario: Adición de un ítem de entrada

```
1. Usuario crea DocumentoItem (INSERT)
   └─> cantidad: 10, costo_unitario: 15

2. Trigger trg_inm_documento_item_saldos se ejecuta
   ├─> Detecta que es INSERT
   ├─> Verifica que el documento afecta inventario
   ├─> Calcula: delta_cantidad = +10, delta_costo = +150
   └─> Actualiza ine_saldo_producto:
       ├─> saldo_total = saldo_anterior + 10
       ├─> costo_total = costo_anterior + 150
       └─> ultimo_costo = 15

3. Trigger trg_verificar_saldo_producto se ejecuta
   ├─> Verifica si está habilitado (configuración)
   ├─> Si está habilitado:
   │   ├─> Llama fn_verificar_saldo()
   │   ├─> fn_verificar_saldo() llama fn_calcular_saldo_esperado()
   │   ├─> fn_calcular_saldo_esperado() suma todos los movimientos
   │   ├─> Compara: saldo_actual vs saldo_esperado
   │   └─> Si hay diferencia:
   │       └─> Registra en audit_logentry
   └─> Si no está habilitado:
       └─> No hace nada (RETURN NEW)
```

---

## ⚙️ Configuración

### Habilitar/Deshabilitar Verificación Automática

La verificación automática se controla mediante la configuración:

```sql
-- Habilitar verificación automática
INSERT INTO configuracion (configuracion, valor_texto)
VALUES ('empresa_saldos_inv_verificar_automaticamente', 'true')
ON CONFLICT (configuracion) 
DO UPDATE SET valor_texto = 'true';

-- Deshabilitar verificación automática
UPDATE configuracion
SET valor_texto = 'false'
WHERE configuracion = 'empresa_saldos_inv_verificar_automaticamente';
```

**Valores aceptados para habilitar:**
- `'true'`, `'t'`, `'1'`, `'si'`, `'sí'`, `'y'`, `'yes'`

**Por defecto:** La verificación está **deshabilitada** para no afectar el rendimiento.

---

## 📝 Ejemplos de Uso

### Ejemplo 1: Verificar un saldo específico

```sql
-- Verificar el saldo con ID 123
SELECT 
    es_correcto,
    mensaje,
    saldo_total_actual,
    saldo_total_esperado,
    diferencia_saldo,
    costo_total_actual,
    costo_total_esperado,
    diferencia_costo
FROM fn_verificar_saldo(123);
```

**Resultado esperado si es correcto:**
```
es_correcto: true
mensaje: "Saldo verificado correctamente. Saldo: 10, Costo: 150"
diferencia_saldo: 0
diferencia_costo: 0
```

**Resultado esperado si hay error:**
```
es_correcto: false
mensaje: "INCONSISTENCIA DETECTADA: Saldo actual=10 esperado=8 (diff=2), Costo actual=150 esperado=120 (diff=30)"
diferencia_saldo: 2
diferencia_costo: 30
```

---

### Ejemplo 2: Verificar todos los saldos de un período

```sql
-- Verificar todos los saldos de enero 2025
SELECT 
    saldo_id,
    bodega_id,
    producto_id,
    es_correcto,
    mensaje,
    diferencia_saldo,
    diferencia_costo
FROM fn_verificar_saldos_periodo(2025, 1)
WHERE es_correcto = false;  -- Solo mostrar los que tienen errores
```

---

### Ejemplo 3: Verificar saldos de un producto

```sql
-- Verificar todos los saldos del producto 123
SELECT 
    anio,
    mes,
    bodega_id,
    es_correcto,
    mensaje,
    saldo_total_actual,
    saldo_total_esperado
FROM fn_verificar_saldos_producto(123, NULL)
ORDER BY anio DESC, mes DESC, bodega_id;
```

---

## 🔍 Consultar Inconsistencias Registradas

### Ver todas las inconsistencias detectadas

```sql
SELECT 
    id,
    timestamp,
    changes,
    object_id,
    object_repr
FROM audit_logentry
WHERE action = 'VERIFICACION_SALDO'
  AND timestamp >= NOW() - INTERVAL '7 days'  -- Últimos 7 días
ORDER BY timestamp DESC;
```

---

## ⚠️ Consideraciones Importantes

### 1. Rendimiento

- ⚡ La verificación automática puede afectar el rendimiento si hay muchos movimientos
- 💡 Se recomienda habilitarla solo en:
  - Entornos de desarrollo/testing
  - Períodos de auditoría
  - Cuando se detecten inconsistencias

### 2. Tolerancia de Errores

- 🔢 Se usa una tolerancia de `0.000001` para diferencias de redondeo
- 📊 Esto permite que pequeñas diferencias por redondeo no se consideren errores

### 3. Traslados

- 🔄 Los traslados se procesan por bodega (origen y destino)
- 📍 La función `fn_calcular_saldo_esperado` solo procesa la bodega origen
- ⚠️ Para traslados, se debe verificar ambas bodegas por separado

### 4. Documentos Anulados

- ✅ Los documentos anulados NO se incluyen en el cálculo del saldo esperado
- 🔍 La función filtra automáticamente: `WHERE NOT d.anulado`

---

## 🚀 Instalación

### Instalar el trigger manualmente

```bash
python manage.py instalar_trigger_verificacion_saldos
```

### Instalación automática

El trigger se instala automáticamente al iniciar el contenedor Django (en todos los entornos: local, testing, production).

---

## 📚 Resumen

El trigger de verificación de saldos es un sistema de **validación y auditoría** que:

1. ✅ **Verifica automáticamente** que los saldos calculados sean correctos
2. ✅ **Compara** saldos actuales con saldos esperados calculados desde movimientos
3. ✅ **Registra inconsistencias** en el log de auditoría sin bloquear operaciones
4. ✅ **Es configurable** para habilitar/deshabilitar según necesidad
5. ✅ **Proporciona funciones** para verificación masiva por período o producto

Este sistema garantiza la **integridad de los datos** de inventario y facilita la detección temprana de inconsistencias en los cálculos de saldos.

