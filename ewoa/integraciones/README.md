# Módulo `ewoa.integraciones`

## Documentación (ubicación)

| Qué | Dónde |
|-----|--------|
| Proceso (HTML + PDF) | `Oceanic/docs/pasarela-conexiones-erp-oceanic.html` · `.pdf` |
| **Front Vue — fase 2 conexiones (pull/envío)** | `erp-web-back/docs/integraciones/FASE-2-CONEXIONES-TENANT-API.md` |
| Integradores externos | `erp-web-back/docs/integraciones/API-SISTEMA-EXTERNO.md` |
| Despliegue tenant | `erp-web-back/docs/integraciones/DESPLIEGUE-Y-TENANT.md` |

Los `.md` de `docs/integraciones/` no se incluyen en el deploy del back (`.gitignore`).

## Worker

```bash
python manage_prod.py consume_integraciones --loop
```
