ERP Web Back
============

API Django del **ERP Oceanic / Pymesoftware** (Colombia): inventario, POS, CxC/CxP,
contabilidad, facturación electrónica DIAN, WebSockets y multi-tenant por base de datos.

Stack principal: **Django + DRF + Channels + PostgreSQL + Redis + Docker**.

.. note::

   Este README es la puerta de entrada. **Antes de tocar código o migraciones**, lee la
   documentación de arquitectura y de carpetas (PDF). Evitarás rutas incorrectas y
   convenciones rotas.


Lectura obligatoria (empezar aquí)
----------------------------------

Hay dos PDFs pensados para onboarding del backend. Ábrelos y léelos completos:

1. **Arquitectura del back** — módulos, multi-tenant, flujos y convenciones::

     docs/pdf/ARQUITECTURA_ERP_BACK.pdf

   Versión Markdown (misma info, editable)::

     docs/ARQUITECTURA_ERP_BACK.md

2. **Estructura de carpetas** — dónde vive cada cosa (``config/``, ``ewoa/``, compose, etc.)::

     docs/pdf/ESTRUCTURA_CARPETAS.pdf

   Versión Markdown::

     docs/ESTRUCTURA_CARPETAS.md

Documentación complementaria (cuando toque el tema)::

  docs/ESTRATEGIA_RAMAS_Y_DESPLIEGUE.md   # ramas dev → qa → release → production
  docs/TESTING_LOCAL.md                  # stack local / troubleshooting migraciones
  docs/cola-eventos-redis-guia.md        # contabilización async / Redis
  docs/notificaciones-websocket-usuario.md
  DESPLIEGUE_WEBSOCKET_PRODUCCION.md     # WebSockets en producción


Arquitectura en una frase
-------------------------

Cada empresa (suscriptor) tiene **su propia BD PostgreSQL**. La BD ``default`` concentra
login y metadatos; el día a día de una empresa se opera con comandos
``migrate_empresa`` / ``makemigrations_erp`` apuntando al tenant correcto.


Correr el proyecto en local
---------------------------

Desde la raíz de ``erp-web-back``::

  docker compose -f testing.yml -p erp-web-back-dev up --build

API típica: ``http://localhost:8085/api/``.

.. tip::

   Según el compose que uses, el contenedor Django puede llamarse
   ``ewoa_testing_django`` o ``ewoa_testing_local_django``. Comprueba con
   ``docker ps`` antes de ejecutar ``docker exec``.


Migraciones
-----------

Ejecutar migraciones en **una empresa** (ejemplo: empresa ``15``)::

  docker exec -it ewoa_testing_django python manage.py migrate_empresa 15 --noinput
  docker exec -it ewoa_testing_local_django python manage.py migrate_empresa 15 --noinput

Ejecutar migraciones en **todas las empresas**::

  docker exec -it ewoa_testing_django python manage.py migrate_empresa --noinput
  docker exec -it ewoa_testing2_django python manage.py migrate_empresa --noinput

Crear / fusionar migraciones ERP (makemigrations multi-tenant)::

  docker exec -it ewoa_testing_django python manage.py makemigrations_erp --merge --noinput
  docker exec -it ewoa_testing_local_django python manage.py makemigrations_erp --merge --noinput

.. warning::

   No uses solo ``manage.py migrate`` pensando que actualiza todos los tenants.
   Eso afecta la BD ``default``. Las empresas se migran con ``migrate_empresa``.


Comandos útiles adicionales
---------------------------

Tests::

  docker compose -f testing.local.yml -p erp-web-back-dev exec -T django pytest 
Convenciones rápidas del código
-------------------------------

* Apps de negocio en ``ewoa/<dominio>/`` con capas: ``models/`` → ``services/`` → ``errors/`` → ``views/``.
* Rutas REST en ``config/api_router.py``.
* No mezclar lógica de negocio tenant en el admin SaaS (``erp-web-admin-back``); ese repo es otro servicio.


¿Qué más leer según tu tarea?
-----------------------------

=============================== ===============================================
Si vas a…                       Lee primero
=============================== ===============================================
Entender el sistema             ``docs/pdf/ARQUITECTURA_ERP_BACK.pdf``
Saber dónde crear un archivo    ``docs/pdf/ESTRUCTURA_CARPETAS.pdf``
Correr / depurar en local       Este README + ``docs/TESTING_LOCAL.md``
Migrar un tenant                Sección **Migraciones** de este README
Contabilización async           ``docs/cola-eventos-redis-guia.md``
WebSockets                      ``docs/notificaciones-websocket-usuario.md``
=============================== ===============================================