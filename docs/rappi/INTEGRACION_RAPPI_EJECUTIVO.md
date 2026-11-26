# Integración Rappi × Oceanic ERP/POS — Resumen ejecutivo

> **Audiencia:** dirección, gerencia comercial y operaciones.  
> **Objetivo:** explicar qué hay que hacer para integrar Rappi con Oceanic, qué tipo de integración conviene, tiempos, costos y riesgos — sin detalle técnico.  
> **Fuentes:** [Portal desarrolladores Rappi](https://dev-portal.rappi.com/es/), [Guía POS + delivery Colombia](https://merchants.rappi.com/es-co/integrar-pos-plataformas-delivery).

---

## 1. Resumen en una frase

**Sí es posible conectar Rappi con el módulo POS de Oceanic en Colombia**, pero hoy **no existe esa conexión lista**: hay que acordar un partnership tecnológico con Rappi, desarrollar la integración en Oceanic y certificarla. El resultado esperado es que los pedidos de Rappi entren solos al POS, descuenten inventario y queden registrados en caja — sin depender de la app RappiAliados.

---

## 2. Situación actual vs. situación deseada

| Aspecto | Hoy (RappiAliados) | Objetivo (integración Oceanic) |
|---------|-------------------|--------------------------------|
| Dónde se ven los pedidos | App/tablet aparte | Directo en Touch POS y cocina (KDS) |
| Inventario | No se descuenta en ERP | Descuento automático |
| Facturación / caja | Manual | Automática con medio de pago "Rappi" |
| Menú y precios | Se manejan en Rappi por separado | Sincronizados desde Oceanic |
| Productos agotados | Hay que pausarlos manual en Rappi | Se apagan solos cuando no hay stock |
| Comisiones Rappi | Igual | Igual (no cambia el % por usar API) |

---

## 3. Aclaración importante: dos tipos de "partner" en Rappi

Mucha confusión viene de que Rappi usa la palabra "partner" para cosas distintas:

### A) Restaurante partner (lo que muestra la web pública)

- Es el **dueño del bar o restaurante** que quiere vender en Rappi.
- Se registra en el formulario de [merchants.rappi.com](https://merchants.rappi.com/es-co/) con nombre del local, menú, WhatsApp, etc.
- **Cada cliente nuestro que venda en Rappi debe hacer esto** (o ya lo hizo).

### B) Partner integrador de software (lo que necesitamos nosotros)

- Es **Oceanic como proveedor de POS/ERP**.
- Rappi nos da acceso a su API para conectar nuestro sistema con las tiendas de nuestros clientes.
- **No se hace con el formulario de restaurante.** Se gestiona con el **equipo de integraciones de Rappi** (contacto comercial + técnico asignado, llamado TAM).

**Analogía:** el restaurante abre un local en el centro comercial (Rappi). Oceanic construye el cable que lleva los pedidos del local directo a la caja del restaurante.

---

## 4. Qué dice Rappi sobre tipos de integración POS

La [guía oficial para Colombia](https://merchants.rappi.com/es-co/integrar-pos-plataformas-delivery) describe cuatro caminos:

| Tipo | Para quién | Tiempo | Control | Errores |
|------|------------|--------|---------|---------|
| Tablet + conciliación manual | Negocios muy pequeños, sin tech | Muy bajo | Medio | Alto |
| **Conector nativo del POS** | POS con integración certificada | Bajo | Alto | Bajo |
| Integrador middleware (Deliverect, etc.) | Cadenas 5–50 locales, multi-plataforma | Medio | Alto | Bajo |
| API personalizada | Cadenas grandes con equipo técnico propio | Alto | Muy alto | Bajo (con QA) |

### ¿Cuál conviene a Oceanic?

**Conector nativo del POS — construido por nosotros.**

Razones:

1. **Somos el POS.** No necesitamos pagar un intermediario (middleware) que cobra USD 100–300/mes por sede.
2. **Ya tenemos la base técnica.** Oceanic recibe pedidos externos por webhooks (ej. WooCommerce) y los convierte en documentos con inventario. Rappi sería el mismo patrón.
3. **Multi-restaurante.** Rappi documenta un proceso llamado **Self-Onboarding** pensado para integradores POS: un solo acuerdo con Rappi, muchas tiendas de clientes conectadas desde Oceanic.
4. **Control total.** Menú, stock, estados de pedido y conciliación quedan en nuestro ERP.

**No recomendado para nosotros:**

- **Seguir solo con RappiAliados** — resuelve ventas pero no inventario ni caja.
- **Middleware externo** — costo recurrente alto y Oceanic no aparece hoy en su catálogo; habría que construir adaptador igualmente.

---

## 5. Proceso para ganar el partnership con Rappi

No hay botón "registrarse como integrador" en la web. El proceso oficial del [portal de desarrolladores](https://dev-portal.rappi.com/es/api-reference/) es:

### Paso 1 — Contacto inicial (semana 1–2)

- Contactar a Rappi Integrations / gerente de cuenta de un restaurante piloto.
- Presentar Oceanic como **proveedor POS/ERP multi-restaurante en Colombia**.
- Pedir alta como **integrador certificado** (no como restaurante).

### Paso 2 — Aprobación y credenciales (semana 2–4)

- Rappi aprueba la solicitud.
- Asignan un **TAM** (Technical Account Manager).
- Entregan credenciales de **ambiente de pruebas** (`client_id`, `client_secret`).
- Crean la integración en sus sistemas (Auth0).

### Paso 3 — Desarrollo en Oceanic (mes 2–4)

- Equipo Oceanic construye el módulo de integración (webhooks, pedidos, menú, stock).
- Pruebas con 1 restaurante piloto en sandbox.
- Validación del flujo completo: pedido → cocina → listo → caja.

### Paso 4 — Certificación Rappi (mes 4–5)

- Rappi revisa que cumplimos estándares (tiempos de respuesta, calidad de datos, flujo de órdenes).
- Activación en **producción** por tienda.
- Capacitación al restaurante piloto.

### Paso 5 — Rollout a clientes (mes 5+)

- Cada restaurante cliente que ya sea aliado Rappi conecta su tienda desde Oceanic (login OAuth en Portal Partners).
- Oceanic aprovisiona la sede sin intervención manual de Rappi por cada local.

**Tiempo total estimado:** 4 a 5 meses hasta producción estable.

---

## 6. Cómo funciona en la práctica (para el cliente restaurante)

1. El restaurante **ya vende en Rappi** (registro normal de aliado).
2. En Oceanic, entra a **Configuración → Integraciones → Rappi**.
3. Inicia sesión con su cuenta de Portal Partners Rappi (autoriza a Oceanic).
4. Selecciona qué sedes conectar.
5. A partir de ahí:
   - Llega un pedido Rappi → aparece en Touch POS y en cocina (KDS).
   - Se descuenta inventario.
   - Al cerrar, queda en caja como venta Rappi.
   - Si un producto se agota en Oceanic, se pausa solo en Rappi.

**El restaurante deja de depender de la tablet RappiAliados** una vez la integración esté activa y probada.

---

## 7. Beneficios de negocio

Según Rappi y la guía de integración POS:

- **Menos errores humanos** — no transcribir pedidos de una app a otra.
- **Menos cancelaciones** — stock sincronizado; no vender lo que no hay.
- **Cierre de caja confiable** — ventas Rappi cuadran con el POS.
- **Operación unificada** — un solo sistema para salón, domicilios propios y Rappi.
- **Diferenciador comercial** — "Oceanic integrado con Rappi" como argumento de venta frente a POS que no lo tienen.
- **Escalable** — una integración sirve a todos los clientes; no renegociar por cada restaurante.

Señales de éxito que Rappi recomienda monitorear ([checklist oficial](https://merchants.rappi.com/es-co/integrar-pos-plataformas-delivery)):

- Menú uniforme entre POS y Rappi.
- Menos cancelaciones por falta de stock.
- Tickets de cocina sin ítems agregados a mano.
- Cierre de caja que cuadra con reportes Rappi.

---

## 8. Costos estimados

| Concepto | Estimación |
|----------|------------|
| Comisión Rappi al restaurante | **No cambia** — sigue el contrato actual (típ. 12–30 % según plan) |
| Fee extra por usar API | **No documentado** — no hay cargo público por integración API |
| Desarrollo interno Oceanic | **USD 15.000 – 35.000** (3–5 meses equipo) |
| Infraestructura adicional | Marginal (webhooks sobre hosting actual) |
| Middleware externo (alternativa descartada) | USD 100–300/mes **por sede** |
| Mantenimiento anual | ~0,5–1 mes dev/año (cambios API Rappi) |

**ROI:** el ahorro está en horas de cajero/administración, errores de inventario y valor comercial del producto — no en reducir comisión Rappi.

---

## 9. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| Rappi tarda en aprobar partnership | Retraso proyecto | Iniciar contacto ya; usar restaurante piloto con relación comercial Rappi |
| Pedido no aceptado a tiempo (~4:30 min) | Tienda se desconecta de Rappi | Aceptación automática al recibir pedido |
| Caída API Rappi | Pedidos no entran | Plan B: RappiAliados temporal + alertas |
| Menú rechazado por Rappi | No publica catálogo | Imágenes obligatorias; revisión previa |
| Cambios en API Rappi | Mantenimiento | Monitorear portal; QA continuo |
| Complejidad modificadores/combos | Errores cocina | Fase 1 con productos simples; fase 2 combos |

---

## 10. Qué necesita decidir la gerencia

1. **¿Avanzamos con partnership Rappi?** — Requiere compromiso comercial (contacto) + desarrollo 4–5 meses.
2. **¿Restaurante piloto?** — Ideal: cliente actual en RappiAliados, volumen medio, relación con gerente cuenta Rappi.
3. **¿Prioridad vs. otras integraciones?** — Módulo similar a WooCommerce ya existente; equipo backend + frontend POS.
4. **¿Modelo comercial?** — ¿Add-on Rappi incluido en plan POS o cobro aparte? (Referencia mercado: Loggro ~USD 10/mes add-on).
5. **¿Mantener RappiAliados como respaldo?** — Recomendado durante certificación y primeras semanas producción.

---

## 11. Próximos pasos concretos

| # | Acción | Responsable | Plazo |
|---|--------|-------------|-------|
| 1 | Redactar y enviar solicitud integrador a Rappi Integrations | Comercial / Dirección | Esta semana |
| 2 | Identificar restaurante piloto en Colombia | Operaciones | Esta semana |
| 3 | Kick-off técnico: diseño módulo `ewoa/rappi` | Desarrollo | Tras credenciales sandbox |
| 4 | Acordar pricing add-on Rappi para clientes | Comercial | Paralelo |
| 5 | Plan de pruebas pre-go-live (checklist Rappi) | QA + Operaciones | Mes 4 |

---

## 12. Texto sugerido para contactar a Rappi

> Hola, somos **Oceanic**, proveedor de ERP y POS Touch para restaurantes, bares y cafeterías en Colombia. Atendemos múltiples clientes multi-sede y queremos integrarnos como **partner tecnológico POS** vía API y Self-Onboarding documentado en su Developer Portal.
>
> Buscamos credenciales de sandbox, asignación de TAM y path de certificación. Tenemos un restaurante piloto aliado Rappi disponible.
>
> Objetivo: recibir pedidos por webhook, sincronizar menú/stock y reflejar ventas en nuestro POS con descuento de inventario automático.

---

## 13. Conclusión

La integración Rappi–Oceanic **es viable, alineada con el producto y estratégicamente conveniente**. No compite con el registro de restaurantes en Rappi: **complementa** ese canal llevando los pedidos al corazón operativo del negocio (Oceanic).

El camino correcto no es middleware ni seguir con tablet manual: es **convertir Oceanic en un conector nativo certificado por Rappi**, apoyándonos en la documentación oficial y en la experiencia ya ganada con integraciones e-commerce.

**Recomendación:** aprobar contacto con Rappi Integrations y asignar restaurante piloto mientras se estima capacidad de desarrollo para los próximos 4–5 meses.

---

*Documento preparado: agosto 2026. Complemento técnico: [INTEGRACION_RAPPI_TECNICO.md](./INTEGRACION_RAPPI_TECNICO.md).*
