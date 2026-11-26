# UVTs API Specification

## Información General

### Módulo

UVTs

### Tabla

`ttp_uvt`

### URL Base

`/api/contabilidad/uvts`

### Descripción

Administración de UVTs (Unidad de Valor Tributario).

Cada UVT debe estar asociada a una fecha única y un valor monetario mayor a cero.

### Arquitectura (maestro admin → tenants ERP)

| Rol | Proyecto | Responsabilidad |
| --- | --- | --- |
| Maestro | `erp-web-admin-back` | CRUD en `/api/uvts/`, tabla `ttp_uvt` en BD admin |
| Réplica | `erp-web-back` | Solo consulta en `/api/contabilidad/uvts/` (listar, ver, exportar, imprimir) |
| Sincronización | Worker catálogos admin | Eventos `uvt.upsert` / `uvt.delete` y siembra al crear empresa |

Patrón similar a catálogos maestros (p. ej. tarifa ICUI, denominaciones): el valor se define una vez en admin y se propaga a todas las BD empresa. No es un parámetro único en `configuracion` como `tarifa_bolsa`, sino un catálogo por **fecha + valor**.

---

# Estructura de Base de Datos

## Tabla: ttp_uvt

| Campo      | Tipo          | Restricciones             |
| ---------- | ------------- | ------------------------- |
| id         | bigint        | PK                        |
| fecha      | date          | requerido, único, índice  |
| valor      | decimal(20,6) | requerido, mayor que cero |
| created_at | timestamptz   | asignado por sistema      |
| updated_at | timestamptz   | asignado por sistema      |

---

# Códigos de Error

| Código  | Mensaje          |
| ------- | ---------------- |
| UVT_001 | No tiene permiso |
| UVT_002 | UVT existente    |
| UVT_003 | UVT no existe    |
| UVT_004 | Dato requerido   |
| UVT_005 | UVT en uso       |
| UVT_006 | Datos no válidos |

---

# Permisos

| Acción    | Permiso                 |
| --------- | ----------------------- |
| Crear     | contabilidad.uvt.add    |
| Modificar | contabilidad.uvt.change |
| Eliminar  | contabilidad.uvt.delete |
| Consultar | contabilidad.uvt.view   |
| Exportar  | contabilidad.uvt.export |
| Imprimir  | contabilidad.uvt.print  |

---

# Endpoint: Crear UVT

## POST /

### Request

```json
{
  "fecha": "2026-01-01",
  "valor": 52000
}
```

### Validaciones

#### Permisos

El usuario debe tener permiso para adicionar UVTs.

Error:

```json
{
  "code": "UVT_001",
  "message": "No tiene permiso"
}
```

#### Datos requeridos

Campos obligatorios:

- fecha
- valor

Error:

```json
{
  "code": "UVT_004",
  "message": "Dato requerido"
}
```

#### Fecha válida

El campo fecha debe tener formato de fecha válido.

Error:

```json
{
  "code": "UVT_006",
  "message": "Datos no válidos"
}
```

#### Valor numérico

El campo valor debe ser numérico.

Error:

```json
{
  "code": "UVT_006",
  "message": "Datos no válidos"
}
```

#### Valor mayor a cero

El valor debe ser estrictamente mayor que cero.

Error:

```json
{
  "code": "UVT_006",
  "message": "Datos no válidos"
}
```

#### Fecha única

No puede existir otro UVT con la misma fecha.

Error:

```json
{
  "code": "UVT_002",
  "message": "UVT existente"
}
```

### Procesamiento

1. Validar permiso.
2. Validar datos requeridos.
3. Validar tipos de datos.
4. Validar reglas de negocio.
5. Crear registro en ttp_uvt.
6. Registrar log.
7. Retornar respuesta.

### Response 201

```json
{
  "message": "UVTs registrado exitosamente",
  "data": {
    "id": 1,
    "fecha": "2026-01-01",
    "valor": "52000.000000",
    "created_at": "2026-01-01T10:00:00Z",
    "updated_at": "2026-01-01T10:00:00Z"
  }
}
```

---

# Endpoint: Modificar UVT

## PUT /{id}

### Request

```json
{
  "fecha": "2026-01-01",
  "valor": 53000
}
```

### Validaciones

#### Permisos

Error:

```json
{
  "code": "UVT_001",
  "message": "No tiene permiso"
}
```

#### Existencia

Debe existir el UVT.

Error:

```json
{
  "code": "UVT_003",
  "message": "UVT no existe"
}
```

#### Datos requeridos

Campos obligatorios:

- fecha
- valor

Error:

```json
{
  "code": "UVT_004",
  "message": "Dato requerido"
}
```

#### Fecha única

Si la fecha cambia, no puede existir otro UVT con esa fecha.

No se considera duplicidad si la fecha pertenece al mismo registro.

Error:

```json
{
  "code": "UVT_002",
  "message": "UVT existente"
}
```

#### Valor mayor a cero

Error:

```json
{
  "code": "UVT_006",
  "message": "Datos no válidos"
}
```

#### Formato de datos

Fecha inválida o valor no numérico:

```json
{
  "code": "UVT_006",
  "message": "Datos no válidos"
}
```

### Procesamiento

1. Validar permiso.
2. Buscar registro.
3. Validar existencia.
4. Validar datos requeridos.
5. Validar reglas de negocio.
6. Actualizar registro.
7. Registrar log.
8. Retornar respuesta.

### Response 200

```json
{
  "message": "UVTs actualizado exitosamente",
  "data": {
    "id": 1,
    "fecha": "2026-01-01",
    "valor": "53000.000000",
    "created_at": "2026-01-01T10:00:00Z",
    "updated_at": "2026-01-10T08:00:00Z"
  }
}
```

---

# Endpoint: Eliminar UVT

## DELETE /{id}

### Validaciones

#### Permisos

Error UVT_001

#### Existencia

Error UVT_003

#### Registro en uso

Si existe relación con otras entidades del sistema.

Error:

```json
{
  "code": "UVT_005",
  "message": "UVT en uso"
}
```

### Procesamiento

1. Validar permiso.
2. Buscar registro.
3. Validar existencia.
4. Validar dependencias.
5. Eliminar registro.
6. Registrar log.
7. Retornar respuesta.

### Response 200

```json
{
  "message": "UVTs eliminado exitosamente"
}
```

---

# Endpoint: Eliminación Masiva

## POST /delete-all

### Request

```json
{
  "ids": [1, 2, 3]
}
```

### Reglas

Aplicar individualmente las mismas validaciones del endpoint de eliminación.

### Response 200

```json
{
  "message": "UVTs eliminados exitosamente",
  "data": {
    "eliminados": 2,
    "no_eliminados": 1
  }
}
```

---

# Endpoint: Listar UVTs

## GET /

### Response 200

```json
{
  "message": "UVTs",
  "data": [
    {
      "id": 1,
      "fecha": "2026-01-01",
      "valor": "52000.000000",
      "created_at": "2026-01-01T10:00:00Z",
      "updated_at": "2026-01-01T10:00:00Z"
    }
  ]
}
```

### Reglas

Retornar listado completo de UVTs.

---

# Endpoint: Ver UVT

## GET /{id}

### Validaciones

Debe existir el UVT.

Error:

```json
{
  "code": "UVT_003",
  "message": "UVT no existe"
}
```

### Response 200

```json
{
  "message": "UVT",
  "data": {
    "id": 1,
    "fecha": "2026-01-01",
    "valor": "52000.000000",
    "created_at": "2026-01-01T10:00:00Z",
    "updated_at": "2026-01-01T10:00:00Z"
  }
}
```

---

# Endpoint: Exportar

## GET /export

### Resultado

Archivo Excel.

### Columnas

- ID
- Fecha
- Valor
- Fecha creación
- Fecha actualización

---

# Endpoint: Imprimir

## GET /print

### Resultado

Archivo PDF.

### Columnas

- ID
- Fecha
- Valor
- Fecha creación
- Fecha actualización

---

# Registro de Logs

## Origen

UVTs

## Eventos

### Crear UVT

Guardar:

- usuario
- fecha
- id_uvt
- valores creados

### Modificar UVT

Guardar:

- usuario
- fecha
- id_uvt
- valores anteriores
- valores nuevos

### Eliminar UVT

Guardar:

- usuario
- fecha
- id_uvt
- valores eliminados

---

# Casos de Prueba Unitarios

## Crear

- Crear UVT exitosamente.
- Usuario sin permiso.
- Fecha requerida.
- Valor requerido.
- Fecha y valor requeridos.
- Fecha duplicada.
- Valor igual a cero.
- Valor menor que cero.
- Fecha inválida.
- Valor no numérico.

## Modificar

- Modificación exitosa.
- Modificar solo valor.
- Modificar manteniendo misma fecha.
- Usuario sin permiso.
- Registro inexistente.
- Fecha requerida.
- Valor requerido.
- Fecha y valor requeridos.
- Fecha duplicada en otro registro.
- Valor igual a cero.
- Valor menor que cero.
- Fecha inválida.
- Valor no numérico.

## Eliminar

- Eliminación exitosa.
- Usuario sin permiso.
- Registro inexistente.
- Registro en uso.

## Eliminación Masiva

- Todos eliminados.
- Algunos eliminados.
- Ninguno eliminado.

## Listar

- Lista con registros.
- Lista vacía.

## Ver Detalle

- Consulta exitosa.
- Registro inexistente.

---

# Requerimiento para Cursor

Generar:

- Modelo Django
- Migraciones
- Serializer
- ViewSet DRF
- URLs
- Permisos
- Validaciones de negocio
- Servicio de logs
- Exportación Excel
- Generación PDF
- Pruebas unitarias con pytest
- Cobertura mínima del 90%
- Uso de transacciones atómicas en operaciones de escritura
- Respuestas estandarizadas según esta especificación
- Manejo centralizado de errores usando los códigos UVT_001 a UVT_006
- Documentación OpenAPI/Swagger

```

```
