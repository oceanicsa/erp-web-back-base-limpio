# Consultas en lenguaje natural — MCP Oceanic IA

Copia y pega en **Claude web** o **ChatGPT** (con el conector Oceanic IA conectado).
Ajusta fechas, nombres de bodega e IDs según tu empresa de pruebas.

> **Importante:** No pidas SQL ni `information_schema`. Para bodegas usa
> `listar_bodegas`; para informes usa `generar_informe` o `obtener_factura`.

---

## Conexión y catálogo

- Lista las herramientas del ERP que tienes disponibles y qué permisos usan.
- ¿Qué informes puedo generar con código y cuáles tienen PDF?
- Muéstrame el ejemplo de filtros para el cuadre de caja POS.
- Lista las bodegas activas que contengan «Norte» en el nombre.

---

## Productos y existencias

- Busca productos cuya descripción contenga «arroz».
- Dame la ficha del producto con id 100 (o el primero que encuentres).
- ¿Qué existencias tiene el producto 100 por bodega?

---

## Terceros y cartera

- Busca clientes con «ACME» en el nombre o identificación.
- Ficha del tercero con id 50.
- Resumen de cartera por edades (lo que permita tu scope de cartera).

---

## Documentos (ventas, compras, notas)

- Lista las últimas 10 facturas de venta de octubre de 2026.
- Busca documentos del 26/10/2026 y dime el id de una factura de venta.
- **Obtén el detalle y el PDF de impresión** del documento id _____ (factura de venta).
- Genera solo el PDF del documento id _____ sin volver a listar todo.

---

## Cuadre de caja (el caso que probamos)

- Genera el **cuadre de caja** del **26/10/2026** para **Sucursal Norte** con
  datos y PDF (código `pos_cuadre_caja`).
- Mismo cuadre pero solo PDF, misma fecha y bodega.
- Si no sabes el id de bodega: primero lista bodegas «Norte», luego cuadre con
  `bodega_id` que te devuelva.
- Explícame el desglose por forma de pago del cuadre (debe coincidir con el PDF).

---

## Otros informes POS (con PDF si el catálogo lo marca)

- Resumen de ventas POS del 26/10/2026 en Sucursal Norte, con PDF.
- Ventas por forma de pago ese día en la misma bodega, con PDF.
- Tirilla de cierre del 26/10/2026 en Sucursal Norte, con PDF.

---

## Informes de inventario (ejemplos)

- Resumen de ventas de inventario del 01/10/2026 al 31/10/2026, con PDF.
- Informe de gastos del mismo mes, con PDF (si aplica en tu empresa).

---

## Análisis rápidos (sin informe formal)

- Total de ventas por forma de pago el **26/10/2026** (todas las bodegas).
- Compara ese total con el cuadre de caja de Sucursal Norte ese día y dime si
  cuadra el cierre neto.

---

## Escritura (solo si concediste scopes write — requiere confirmación)

- Crea un tercero de prueba: primero vista previa sin confirmar, luego confirma
  con el token que te devuelva el conector.
- **No ejecutes escritura en producción** sin estar seguro.

---

## Comprobaciones de PDF en el chat

Después de cada informe o factura, pide explícitamente:

- «Abre el PDF adjunto o el enlace `url_descarga` y confirma que se ve el
  documento.»
- «Si no hay adjunto, dime qué bloques devolvió el MCP (`resource`,
  `resource_link`, texto).»

---

## Errores frecuentes (qué pedir si falla)

| Síntoma | Qué decirle al asistente |
|---------|-------------------------|
| «No se encontraron datos» en cuadre | Revisa que `filtros.fecha` sea `2026-10-26` (no solo texto suelto). |
| Bodega | Usa `listar_bodegas` o `bodega_nombre: "Sucursal Norte"`. |
| Sin PDF | Usa `formato: "datos_y_pdf"` en `generar_informe` o `obtener_factura` con `incluir_pdf: true`. |
| SQL bloqueado | No uses consultas SQL; usa tools de informes o listados. |
| Día sin control diario | El cuadre exige control POS ese día en esa caja; prueba otra fecha o bodega del usuario OAuth. |

---

## Usuario OAuth

El cuadre de caja solo permite la **bodega asignada al usuario** del token.
Si pruebas «Sucursal Norte», conéctate con un usuario cuya caja sea esa sucursal
(p. ej. `admin5` si así está en operaciones).
