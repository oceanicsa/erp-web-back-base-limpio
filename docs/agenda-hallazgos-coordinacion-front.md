# Hallazgos agenda — coordinación back / front

Documento de referencia para `erp-web-front` tras ajustes en `erp-web-back` (branch `dev`).

Leyenda: **B** = back listo · **F** = front debe hacer · **B+F** = ambos.

| # | Hallazgo | Back | Front |
|---|----------|------|-------|
| 1 | Varios profesionales en Cobro y cupos | **B** `PUT /agenda/config/` acepta `vendedores_por_bodega[]` con varios `vendedor_ids`. Valida AGD_020 si `pedir_profesional` y falta profesional por bodega. | **F** Enviar **todos** los ids seleccionados (no solo el último). Clic en fila o checkbox: mismo id en el array. Mostrar error en pestaña `cobro_cupos` (`errors[].tab`). |
| 2 | Editar dirección del punto | **B** `PATCH /agenda/bodegas/{id}/` con `{ "direccion": "..." }` actualiza `inventory.Bodega.direccion`. GET lista incluye `direccion`. | **F** Campo editable en Puntos y horario; guardar con PATCH bodega. |
| 3 | Mockups vs HU | — | **F** Solo diseño/UX (Tomás). |
| 4 | Ocultar días sin disponibilidad | **B** `GET .../disponibilidad/fechas/?bodega_id&producto_id&fecha_desde&fecha_hasta[&vendedor_id]` → `{ "fechas": ["YYYY-MM-DD", ...] }` (público: `/api/public/agenda/{token}/disponibilidad/fechas/`). | **F** En link público e interno, barra de días solo con fechas del endpoint (no pintar días vacíos). |
| 5 | Agregar al calendario | Sin `.ics` en servidor. | **F** Generar/descargar `.ics` en cliente desde datos de confirmación o enlace estándar; mensajes post-reserva en UI. |
| 6 | “Revisa los campos” sin detalle | **B** Errores con `field`, `tab`, `code` (p. ej. AGD_020 cobro, AGD_021 horario `dia_semana`). | **F** Toast genérico → mapear `errors[].tab` a pestaña y `field` al control; foco en domingo/horario si `dia_semana`. |
| 7 | Bodega por defecto del usuario | **B** `GET /agenda/config/` incluye `bodega_defecto_usuario_id`. | **F** Al abrir agenda, sede = ese id si está en bodegas activas; si no, primera activa. |
| 8 | Filtro “Todos” | **B** Filtros por query (`bodega_id`, `vendedor_id`, estado en listados). | **F** Etiquetar combos (p. ej. “Todos los profesionales”, “Todos los estados”). |
| 9 | Franjas 15 min con servicio 30 min | **B** Paso de slots = **duración del servicio** (agenda servicio), no 15 fijo. | **F** Mostrar solo slots `disponible: true`; no asumir 15 min en UI. |
| 10 | Precargar cliente por documento | **B** `GET /agenda/clientes/por-documento/?documento=` y público `.../clientes/por-documento/`. Crear cita sigue con `resolver_desde_formulario`. | **F** Al blur/documento, GET y rellenar formulario; si `encontrado: false`, dejar alta manual. |
| 11 | Nombres incorrectos en cita | **B** `cliente_nombre` en `CitaSerializer` (tercero). Crear cita exige nombre/primer_nombre. | **F** Lista/detalle: usar `cliente_nombre` o tercero; no buscar otro tercero al azar. |
| 12 | Total 1.500.000 vs línea 150.000 | **B** `payload-pos` envía `precio_unitario` string decimal. | **F** Al facturar desde cita, aplicar `vendedor_id`, `tercero_id`, items y **recalcular totales** documento (no dejar total stale). |
| 13 | Factura: tercero y vendedor de la cita | **B** `GET /agenda/citas/{id}/payload-pos/` incluye `vendedor_id`, `tercero_id`, `tercero`, `metadata`. | **F** Cabecera documento: `tercero_id` y `vendedor_id` del payload (no usuario/sesión por defecto). |
| 14 | — | — | No en documento. |
| 15 | Calendario para elegir día | Slots/fechas por API. | **F** Date picker en agenda interna (ya hay fecha en toolbar). |
| 16 | No llega WhatsApp | **B** Envío si empresa/config WA activos; recordatorio cron ~1 h (flag catálogo). | **F** Mostrar en UI confirmación/recordatorio enviado o motivo (`recordatorio_enviado_at`, mensajes negocio). |
| 17 | Crear cliente si no existe | **B** En crear cita (link/agenda) `resolver_desde_formulario` / QR tercero. | **F** Enviar siempre campos obligatorios del checkout; no bloquear si no hay precarga. |
| 18 | Error “desconocido” al agendar | **B** Errores agenda AGD_* en JSON; horario inválido AGD_021. | **F** Mapear `response.data.errors[]` (nunca “desconocido” si hay body). |

## Endpoints nuevos / cambiados

- `GET /api/agenda/disponibilidad/fechas/`
- `GET /api/public/agenda/{token}/disponibilidad/fechas/`
- `GET /api/public/agenda/{token}/clientes/por-documento/?documento=`
- `GET /api/agenda/config/` → `bodega_defecto_usuario_id`
- `PATCH /api/agenda/bodegas/{id}/` → `direccion`
- `GET /api/agenda/citas/{id}/payload-pos/` → `vendedor_id`, `tercero_id`
- Citas serializadas → `cliente_nombre`

Detalle API: `docs/agenda-citas-api.md`.

## Checklist front (resumen)

1. Config: multi-select profesionales + errores por pestaña.
2. Bodega defecto en vista agenda.
3. Fechas disponibles en reserva pública/interna.
4. payload-pos → tercero/vendedor/totales.
5. Errores API en toasts.
6. Mockups y date picker (ítems 3 y 15).