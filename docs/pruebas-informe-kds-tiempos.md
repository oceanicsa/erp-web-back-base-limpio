# Pruebas manuales — Informe KDS (tiempos de preparación)

Rutas bajo el prefijo global de la API (`/api/` en `config/urls.py`).

| Recurso | Método | Ruta completa |
|--------|--------|----------------|
| Informe JSON | `GET` | `/api/pos/informe/kds-informe/` |
| Informe PDF | `GET` | `/api/pos/informe/kds-informe/pdf/` |

Ambos endpoints comparten **los mismos query params** y los mismos permisos:

- `inventory.view_documento`
- `pos.view_poskdsseccion`

---

## Variables útiles

Sustituye según tu entorno:

- `BASE`: por ejemplo `http://localhost:8000` o la URL de tu despliegue.
- Cabeceras de autenticación que use tu proyecto (token Bearer, sesión con cookie, etc.).

Ejemplo con `curl` (ajusta auth):

```bash
BASE="http://localhost:8000"
# Añade -H "Authorization: Bearer <token>" si aplica
```

---

## Parámetros (query string)

| Parámetro | Obligatorio | Descripción |
|-----------|-------------|-------------|
| `fecha_inicial` **o** `fecha_desde` | Sí (uno de los alias) | Inicio del rango, formato `YYYY-MM-DD`. |
| `fecha_final` **o** `fecha_hasta` | Sí (uno de los alias) | Fin del rango, formato `YYYY-MM-DD`. |
| `kds_secciones` | Sí | IDs de sección KDS separados por coma (ej. `1` o `1,2,3`). |
| `estados_orden` | No | Valores numéricos de `KdsEstadoItemsDocumentoChoices` separados por coma. Si **no** se envía, el informe filtra solo documentos con `kds_pedido_completado=True`. |
| `productos` | No | Lista de IDs de producto separados por coma. |
| `producto` | No | Un solo ID de producto (se puede combinar con `productos`). |

**Valores de `estados_orden`** (modelo `inventory.models.documentos`):

| Valor | Significado |
|------|-------------|
| `0` | Pendiente |
| `1` | En proceso |
| `2` | Listos |

---

## Respuestas esperadas (resumen)

| Situación | HTTP | Código en cuerpo (si aplica) |
|-----------|------|------------------------------|
| Éxito JSON | `200` | — (cuerpo con `message` y `data`) |
| Éxito PDF | `200` | `Content-Type: application/pdf` |
| Error de validación / negocio | `400` | `KDSINF_006` en `detail.errors[].code` |
| Sin permisos | `403` | — |

---

## Casos de prueba por URL

En todos los ejemplos, cambia `BASE`, fechas, `kds_secciones` y productos por datos reales de tu base de datos.

### 1. JSON — caso feliz mínimo (fechas “normales” + una sección)

**Objetivo:** respuesta `200` con `data.filtros`, `data.resumen_ordenes`, `data.por_grupo`, `data.totales_generales`.

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-01-01&fecha_final=2026-01-31&kds_secciones=1
```

### 2. JSON — alias de fechas (`fecha_desde` / `fecha_hasta`)

Debe comportarse igual que con `fecha_inicial` / `fecha_final`.

```http
GET BASE/api/pos/informe/kds-informe/?fecha_desde=2026-01-01&fecha_hasta=2026-01-31&kds_secciones=1
```

### 3. JSON — varias secciones KDS

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-01-01&fecha_final=2026-01-31&kds_secciones=1,2,3
```

### 4. JSON — filtro explícito por estados de orden

Ejemplo: pendiente y en proceso.

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-01-01&fecha_final=2026-01-31&kds_secciones=1&estados_orden=0,1
```

### 5. JSON — filtro por varios productos

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-01-01&fecha_final=2026-01-31&kds_secciones=1&productos=10,20,30
```

### 6. JSON — filtro por un solo producto (`producto`)

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-01-01&fecha_final=2026-01-31&kds_secciones=1&producto=10
```

### 7. JSON — `producto` + `productos` (no debe duplicar el ID)

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-01-01&fecha_final=2026-01-31&kds_secciones=1&productos=10,20&producto=10
```

### 8. PDF — mismo caso feliz que el JSON

Debe devolver PDF (`Content-Type: application/pdf`) y nombre sugerido tipo `informe_kds_tiempos_YYYYMMDD_YYYYMMDD.pdf`.

```http
GET BASE/api/pos/informe/kds-informe/pdf/?fecha_inicial=2026-01-01&fecha_final=2026-01-31&kds_secciones=1
```

### 9. PDF — con alias de fechas y filtros extra

```http
GET BASE/api/pos/informe/kds-informe/pdf/?fecha_desde=2026-01-01&fecha_hasta=2026-01-15&kds_secciones=1,2&estados_orden=2&productos=5
```

---

## Casos de error (400, código `KDSINF_006`)

### E10. Sin fechas (ni alias)

Falta `fecha_inicial`/`fecha_desde` o `fecha_final`/`fecha_hasta`.

```http
GET BASE/api/pos/informe/kds-informe/?kds_secciones=1
```

Mensaje típico: *"fecha_inicial y fecha_final son obligatorias."*

### E11. Solo una fecha

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-01-01&kds_secciones=1
```

### E12. Formato de fecha inválido

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=01-01-2026&fecha_final=2026-01-31&kds_secciones=1
```

Mensaje relacionado con *"Formato de fecha inválido"* (según `validar_rango_fechas`).

### E13. Fecha final anterior a la inicial

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-02-01&fecha_final=2026-01-01&kds_secciones=1
```

Mensaje: *"La fecha final debe ser mayor o igual a la fecha inicial"*.

### E14. Fecha final en el futuro

La fecha final no puede ser posterior al día actual (zona horaria del servidor).

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-01-01&fecha_final=2099-12-31&kds_secciones=1
```

Mensaje: *"La fecha final no puede ser futura."*

### E15. Sin `kds_secciones` (vacío u omitido)

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-01-01&fecha_final=2026-01-31
```

Mensaje: *"Debe indicar al menos una sección KDS (kds_secciones)."*

### E16. Secciones sin grupos de producto asociados

Usa IDs de sección que existan en BD pero **sin** filas en `PosKdsGrupoSeccion` (o escenario equivalente en tu datos de prueba).

Mensaje: *"Las secciones indicadas no tienen grupos de producto asociados."*

### E17–E18. Mismos errores vía PDF

Las mismas URLs con prefijo `.../kds-informe/pdf/` deben devolver `400` con la misma estructura de error, no un PDF.

Ejemplo:

```http
GET BASE/api/pos/informe/kds-informe/pdf/?fecha_inicial=2026-01-01&fecha_final=2099-12-31&kds_secciones=1
```

---

## Casos límite “válidos” (200, datos posiblemente vacíos)

### L1. Rango sin movimientos KDS

Fechas válidas y `kds_secciones` válido, pero sin ítems que cumplan filtros: JSON con `resumen_ordenes` / listas en cero o vacías; PDF generado con textos tipo “sin datos” según plantilla.

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2020-01-01&fecha_final=2020-01-02&kds_secciones=1
```

### L2. Mismo día (`fecha_inicial` = `fecha_final`)

```http
GET BASE/api/pos/informe/kds-informe/?fecha_inicial=2026-04-01&fecha_final=2026-04-01&kds_secciones=1
```

---

## Comprobaciones rápidas en la respuesta JSON

Tras un **200**, revisa al menos:

- `data.filtros.fecha_inicial` / `fecha_final` en ISO.
- `data.filtros.estado_documento_default_completada` es `true` cuando **no** enviaste `estados_orden`.
- `data.resumen_ordenes`: `total_ordenes`, tiempos en segundos (o `null` en mín/máx si no hay datos).
- `data.por_grupo[]`: cada grupo con `productos[]` y `totales_grupo`; en productos, flags `destacado_min` / `destacado_max` dentro del grupo.
- `data.totales_generales`.

---

## Permisos (403)

Usuario **sin** `inventory.view_documento` o **sin** `pos.view_poskdsseccion`: las mismas URLs deben responder **403** (no 400 por parámetros).

---

## Nota sobre codificación en URL

En la barra del navegador o en `curl`, los espacios no deben ir literales en la query; los ejemplos anteriores no requieren espacios. Si usas herramientas que escapen automáticamente, no suele hacer falta codificar los guiones de fechas `YYYY-MM-DD`.



