# Tareas programadas (cron)

Este documento describe la configuración de tareas programadas **en el servidor**, donde el proyecto está en:

- **Ruta del proyecto:** `~/apps/erp-web-back` → `/home/ubuntu/apps/erp-web-back`
- **Usuario:** `ubuntu`

---

## Reenvío de facturación electrónica en error

El script `cron-reenviar-facturacion-electronica-errores.sh` ejecuta el comando Django que reenvía la facturación electrónica de documentos con `estado_envio=ERROR` y fecha del día.

### Requisitos

- Docker y Docker Compose instalados en el host.
- Stack en ejecución (desde `~/apps/erp-web-back`): `docker compose -f testing.yml -p erp-web-back-dev up -d`.

### Configurar ejecución diaria a una hora fija

1. **Conectarse al servidor** y editar crontab con el usuario que ejecuta el stack (p. ej. `ubuntu`):

   ```bash
   ssh ubuntu@<IP-DEL-SERVIDOR>
   cd ~/apps/erp-web-back
   crontab -e
   ```

2. **Añadir una línea** con la hora deseada. La hora es la del **sistema** (configura `TZ=America/Bogota` en el contenedor o en el servidor si necesitas zona Colombia).

   Ejemplos (rutas del servidor):
   - Todos los días a las **06:00** (hora del servidor):

     ```cron
     0 6 * * * /home/ubuntu/apps/erp-web-back/scripts/cron-reenviar-facturacion-electronica-errores.sh >> /var/log/erp-reenvio-facturacion.log 2>&1
     ```

   - Todos los días a las **23:30**:
     ```cron
     30 23 * * * /home/ubuntu/apps/erp-web-back/scripts/cron-reenviar-facturacion-electronica-errores.sh >> /var/log/erp-reenvio-facturacion.log 2>&1
     ```

3. **Ruta absoluta al script en el servidor:** `/home/ubuntu/apps/erp-web-back/scripts/cron-reenviar-facturacion-electronica-errores.sh`  
   Para comprobarla en el servidor:

   ```bash
   realpath ~/apps/erp-web-back/scripts/cron-reenviar-facturacion-electronica-errores.sh
   ```

4. **Log en `/var/log`** (opcional): crear el archivo y dar permisos al usuario `ubuntu`:

   ```bash
   sudo touch /var/log/erp-reenvio-facturacion.log
   sudo chown ubuntu:ubuntu /var/log/erp-reenvio-facturacion.log
   ```

   **Alternativa:** guardar el log dentro del proyecto (crear la carpeta `logs` si no existe):

   ```cron
   0 6 * * * /home/ubuntu/apps/erp-web-back/scripts/cron-reenviar-facturacion-electronica-errores.sh >> /home/ubuntu/apps/erp-web-back/logs/reenvio-facturacion.log 2>&1
   ```

   ```bash
   mkdir -p ~/apps/erp-web-back/logs
   ```

### Variables de entorno opcionales

Desde el host puedes sobrescribir compose file y nombre del proyecto:

```bash
cd ~/apps/erp-web-back
COMPOSE_FILE=testing.yml COMPOSE_PROJECT=erp-web-back-dev docker compose ...
```

En cron, si en el servidor usas otro archivo o nombre de proyecto:

```cron
0 6 * * * COMPOSE_FILE=testing.yml COMPOSE_PROJECT=erp-web-back-dev /home/ubuntu/apps/erp-web-back/scripts/cron-reenviar-facturacion-electronica-errores.sh >> /var/log/erp-reenvio.log 2>&1
```

### Ejecución manual en el servidor

Desde el servidor, dentro de `~/apps/erp-web-back`:

```bash
cd ~/apps/erp-web-back
./scripts/cron-reenviar-facturacion-electronica-errores.sh
```

O directamente con Docker (sin `.py` al final del nombre del comando):

```bash
cd ~/apps/erp-web-back
docker compose -f testing.yml -p erp-web-back-dev exec django python manage.py reenviar_facturacion_electronica_errores
```

El script de cron usa `exec -T` para evitar asignar TTY (necesario en entorno no interactivo).

---

## Campañas de Servicio al Cliente

El script `cron-ejecutar-campanias-marketing.sh` recorre las empresas activas, fija la conexión tenant de cada una y ejecuta `ejecutar_campanias_marketing`. Cada empresa tiene su propia `hora_envio` (0–23); el comando solo despacha si la hora local coincide, salvo `--ignorar-hora`.

### Configurar ejecución diaria

Ejemplo: todos los días a las **09:00** (hora del servidor / Colombia):

```cron
0 9 * * * /home/ubuntu/apps/erp-web-back/scripts/cron-ejecutar-campanias-marketing.sh >> /var/log/erp-campanias-marketing.log 2>&1
```

Ejecución manual:

```bash
cd ~/apps/erp-web-back
./scripts/cron-ejecutar-campanias-marketing.sh
```

O una sola empresa, sin validar hora:

```bash
docker compose -f testing.yml -p erp-web-back-dev exec -T django \
  python manage.py ejecutar_campanias_marketing --empresa-id 12 --ignorar-hora
```
