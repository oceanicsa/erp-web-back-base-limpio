# Estructura de carpetas — `erp-web-back`

---

## Raíz del repositorio

```
erp-web-back/
├── config/                 # Settings Django, urls, api_router, ASGI/WSGI
├── ewoa/                   # Apps de negocio (código principal)
├── compose/                # Dockerfiles y scripts por entorno
├── docs/                   # Documentación del proyecto
├── infrastructure/         # IaC AWS (ALB, Lambdas Faclatam, etc.)
├── requirements/           # requirements/*.txt
├── scripts/                # Deploy, Azure, utilidades shell
├── locale/                 # Traducciones i18n
├── .envs/                  # Plantillas env por entorno (.local, .testing)
├── .github/workflows/      # CI (Azure / GitHub Actions)
│
├── manage.py               # CLI Django
├── pytest.ini
├── local.yml               # Compose desarrollo local
├── testing.yml             # Compose testing / servidor típico
├── testing_2.yml           # Segundo stack testing (otro puerto/proyecto)
├── production.yml          # Compose producción
├── azure-pipelines.yml     # Pipeline CI/CD
└── …                       # Otros .md y scripts sueltos en raíz
```

---

## `config/` — Arranque y enrutamiento

```
config/
├── settings/
│   ├── base.py             # Apps, middleware, DB router, DRF, Channels
│   ├── local.py            # Desarrollo
│   ├── production.py       # Producción
│   └── test.py             # Tests / CI
├── urls.py                 # URLs raíz (admin, api/, users/, core/)
├── api_router.py           # Router DRF central (/api/...)
├── asgi.py                 # HTTP + WebSockets (Channels)
├── wsgi.py
├── websocket_urls.py       # Rutas WS (notificaciones)
├── aws_credentials.py
└── google-credentials/     # Credenciales Google (no commitear secretos reales)
```

---

## `compose/` — Contenedores

```
compose/
├── local/
│   └── django/             # Dev local
├── testing/
│   ├── django/             # start, entrypoint testing
│   ├── traefik/
│   ├── nginx/
│   ├── postgres/
│   └── pgbouncer/
├── production/
│   ├── django/
│   ├── traefik/
│   ├── postgres/
│   └── aws/
└── deploy/
```

---

## `ewoa/` — Apps Django (negocio)

Cada app suele seguir este **patrón** (no todas tienen todas las carpetas):

```
ewoa/<app>/
├── models/                 # Modelos ORM
├── migrations/             # Migraciones Django
├── views/                  # APIViews / vistas HTTP
├── api/                    # (opcional) views DRF agrupadas
├── serializers/            # DRF serializers
├── services/               # Lógica de negocio
├── errors/                 # Excepciones APIException + códigos
├── tests/                  # pytest + factories
├── management/commands/    # Comandos manage.py propios
├── urls.py                 # Rutas /api/<dominio>/...
├── apps.py
├── admin.py                # (si aplica)
├── filters/                # django-filter (opcional)
├── sql/                    # Scripts SQL (opcional)
└── utils/                  # Helpers del dominio (opcional)
```

### Listado de apps y carpetas destacadas

```
ewoa/
├── audit/
│   ├── api/
│   ├── management/
│   └── migrations/
│
├── common/                 # Catálogos transversales, terceros, versión API
│   ├── models/
│   ├── views/
│   ├── services/
│   ├── serializers/
│   ├── errors/
│   ├── sql/
│   └── tests/
│
├── contrib/
│   └── sites/              # Migraciones sites (Django)
│
├── core/                   # Tenant, planes, DIAN, WS, internal API
│   ├── models/
│   ├── views/              # provisioning, habilitacion_dian, internal, planes
│   ├── services/           # company_db_resolver, admin_api_client, plan_validator
│   ├── middleware.py       # (en raíz app) DynamicDatabaseMiddleware, etc.
│   ├── routers.py          # DynamicDatabaseRouter
│   ├── management/commands/  # migrate_empresa, ws_notificaciones_carga, …
│   ├── permissions/
│   ├── consumers.py        # WebSocket NotificationConsumer
│   └── tests/
│
├── customers/
│   ├── migrations/
│   └── tests/
│
├── cxc/                    # Cuentas por cobrar
│   ├── models/
│   ├── views/
│   ├── services/
│   ├── errors/
│   ├── filters/
│   └── utils_scripts_db/
│
├── cxp/                    # Cuentas por pagar
│   ├── models/
│   ├── views/
│   ├── services/
│   └── errors/
│
├── ia/                     # Agente / chat / SQL seguro
│   ├── models/
│   ├── services/
│   ├── data/               # Catálogos YAML, prompts
│   ├── views/
│   └── tests/
│
├── importer/               # Importación Excel
│   ├── api/
│   ├── models/
│   └── utils/
│
├── inventory/              # Inventario, documentos, Faclatam, dashboard
│   ├── models/
│   ├── views/
│   ├── services/
│   ├── errors/
│   ├── api/
│   ├── aws/
│   ├── sql/
│   ├── management/
│   └── tests/
│
├── pdf_templates/
│   ├── templates/
│   └── templatetags/
│
├── pos/                    # Punto de venta, KDS, mesas
│   ├── models/
│   ├── views/
│   ├── services/
│   ├── errors/
│   └── tests/
│
├── pos_qr/                 # Pedidos QR públicos
│   ├── models/
│   ├── views/
│   ├── services/
│   ├── middleware.py
│   ├── sql/
│   └── management/commands/
│
├── users/                  # Login, permisos, usuarios ERP
│   ├── api/                # views.py: Login, AllUsers, SwitchCompany, …
│   ├── models.py           # User (en raíz o models/)
│   ├── services/
│   ├── management/
│   └── tests/
│
├── utils/                  # Transversal: subdominios, XSS, exception_handler
│   └── tests/
│
├── woocommerce/            # E-commerce
│   ├── models/
│   ├── views/
│   ├── services/
│   │   └── adapters/
│   ├── middleware.py
│   └── management/commands/
│
├── templates/              # Templates Django (account, admin, users)
│   ├── account/
│   ├── admin/
│   └── users/
│
└── static/                 # Assets estáticos (admin, grappelli, etc.) — omitido en detalle
```

---

## `docs/`

```
docs/
├── ARQUITECTURA_ERP_BACK.md
├── ESTRUCTURA_CARPETAS.md      # Este archivo
├── TESTING_LOCAL.md
├── WOOCOMMERCE_INTEGRACION.md
├── whatsapp_microservicio_payload.md
├── guia_pruebas_unitarias_dinamicas.md
└── …
```

---

## `infrastructure/aws/`

```
infrastructure/aws/
├── balanceador-alb-asg-cpu.yaml    # CloudFormation ALB + ASG
├── lambda_faclatam_request_processor/
├── lambda_faclatam_callback_to_erp/
├── lambda_faclatam_metrics/
└── scripts/
```

---

## `requirements/`

```
requirements/
├── base.txt
├── local.txt
├── production.txt
└── …
```

---

## `scripts/`

Scripts operativos (deploy, Azure, PgBouncer, etc.), por ejemplo:

- `azure-pipelines-deploy-remote.sh`
- `fix-pgbouncer-connections.sh`
- Otros helpers de despliegue y mantenimiento

---

## Qué carpetas se omiten a propósito

| Carpeta / patrón | Motivo |
|------------------|--------|
| `ewoa/static/` | Miles de archivos vendor (TinyMCE, Plotly, …) |
| `staticfiles/` | Collectstatic generado |
| `__pycache__/`, `*.pyc` | Bytecode Python |
| `venv/`, `pyviz_env/` | Entornos virtuales locales |
| `media/` | Subidas de usuario en runtime |
| `.git/`, `.pytest_cache/`, `htmlcov/` | Herramientas / CI |

---

## Relación rápida: ¿dónde va cada cosa?

| Necesito… | Carpeta |
|-----------|---------|
| Nuevo modelo de factura / inventario | `ewoa/inventory/models/` + `migrations/` |
| Endpoint REST nuevo | `ewoa/<app>/views/` o `api/` + `urls.py` |
| Regla de negocio | `ewoa/<app>/services/` |
| Error con código para el front | `ewoa/<app>/errors/` |
| Comando `manage.py` | `ewoa/<app>/management/commands/` |
| Cambiar CORS / middleware tenant | `config/settings/`, `ewoa/core/middleware.py` |
| Variable de entorno nueva | `.env`, `.envs/.testing/`, `testing.yml` |
| Documentación | `docs/` |
