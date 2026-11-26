# Estrategia de ramas y despliegue — ERP Web Back

Documento de referencia para el equipo. Define **qué ramas existen**, **cómo se promueven los cambios** entre entornos y **qué hace el pipeline de Azure** en cada caso.

> **Estado:** acordado a nivel de proceso. Los cambios en `azure-pipelines.yml` y en las políticas de Azure DevOps se harán en una fase posterior.

---

## 1. Resumen ejecutivo

| Rama | Propósito | Despliegue automático (pipeline) |
|------|-----------|----------------------------------|
| **`dev`** | Integración diaria del equipo | **No** |
| **`qa`** | Validación funcional y de regresión | **Sí** → entorno QA |
| **`release`** | Cola controlada antes de producción | **No** |
| **`production`** | Código en producción | **Sí** → entorno producción |

**Regla de oro:** nadie desarrolla directamente en `qa`, `release` ni `production`. Solo entran cambios por **merge** (flujo normal) o **cherry-pick** (hotfixes).

**Responsable de producción:** una persona designada (release manager) es la única que puede llevar cambios de `release` a `production`. Así no se despliega a producción sin su conocimiento explícito.

---

## 2. Ramas y responsabilidades

### 2.1 `dev` — desarrollo

- Rama base para el trabajo diario.
- Los features se integran aquí mediante **Pull Request** desde ramas `feature/*`, `fix/*`, etc.
- **No dispara el pipeline de despliegue** a servidores compartidos.
- Cada desarrollador valida en local (`testing.local.yml`, pytest, etc.) antes de abrir PR.

### 2.2 `qa` — control de calidad

- Recibe cambios **solo** desde `dev` vía PR.
- Al mergear en `qa`, el **pipeline despliega automáticamente** al entorno QA.
- QA y el equipo validan funcionalidad, regresiones y, si aplica, migraciones en un entorno representativo.
- No se aceptan commits directos ni PRs desde ramas de feature salvo excepciones documentadas (hotfix).

### 2.3 `release` — rama intermedia (compuerta a producción)

- Recibe cambios **solo** cuando QA ha aprobado el contenido actual de `qa`.
- Flujo: **merge `qa` → `release`** (no PR) tras el visto bueno de QA, ejecutado por el release manager o la persona designada.
- **No dispara despliegue.** Su función es ser el “buffer” entre lo aprobado en QA y lo que finalmente irá a producción.
- Permite que el release manager revise el diff final, coordine ventana de despliegue y alinee backend con front u otros repos antes del merge a `production`.
- Puede acumular uno o varios ciclos de QA aprobados; el release manager decide cuándo promover el lote completo a `production`.

### 2.4 `production` — producción

- Recibe cambios **solo** desde `release`, mediante PR aprobada por el **release manager**.
- Al mergear en `production`, el **pipeline despliega automáticamente** al entorno de producción.
- Representa siempre el estado desplegado (o el último commit aprobado para desplegar).

---

## 3. Flujo de promoción de cambios

### Mecanismo por transición

| De → A | Mecanismo | Quién |
|--------|-----------|-------|
| `feature/*` → `dev` | **PR** | Desarrollador + reviewer |
| `dev` → `qa` | **PR** | Equipo de desarrollo |
| `qa` → `release` | **Merge** (sin PR) | Release manager o persona designada |
| `release` → `production` | **PR** | Release manager |

```mermaid
flowchart TD
  feature["feature/* o fix/*"] -->|PR + review| dev
  dev -->|PR + review| qa
  qa -->|Pipeline Azure| envQA["Servidor QA"]
  qa -->|merge tras aprobación QA| release
  release -->|PR solo release manager| production
  production -->|Pipeline Azure| envProd["Servidor producción"]

  hotfix["hotfix/* desde production"] -->|PR urgente| production
  hotfix -->|Retorno obligatorio| qa
  hotfix -->|Retorno obligatorio| dev
  hotfix -->|Retorno obligatorio| release
```

### 3.1 Flujo normal (feature)

1. Crear rama desde `dev`: `feature/nombre-corto`.
2. Desarrollar y probar en local.
3. **PR → `dev`** (al menos un reviewer del equipo).
4. Cuando el lote esté listo para QA: **PR `dev` → `qa`**.
5. Merge en `qa` → pipeline despliega QA.
6. QA prueba y **aprueba** (criterios en §6).
7. Tras la aprobación de QA, el release manager (o persona designada) hace **merge `qa` → `release`**, dejando constancia del ticket o informe de aprobación (comentario en el commit, Teams, ticket, etc.).
8. Release manager revisa `release` y, en la ventana acordada: **PR `release` → `production`**.
9. Merge en `production` → pipeline despliega producción.

### 3.2 Hotfix (incidente en producción)

1. Crear `hotfix/descripcion` **desde `production`** (o desde el tag/commit en prod).
2. Corregir, probar en local o en QA si el tiempo lo permite.
3. **PR → `production`** con aprobación del release manager (y segundo reviewer si la política lo exige).
4. Tras el deploy, **obligatorio** sincronizar el fix hacia arriba:
   - PR o merge `production` → `release`
   - PR o merge `production` → `qa`
   - PR o merge `production` → `dev`  
   Así ninguna rama queda sin el parche.

### 3.3 Qué no hacer

| Acción | Motivo |
|--------|--------|
| Push directo a `qa`, `release` o `production` | Rompe trazabilidad y puede desplegar sin revisión |
| PR de `feature/*` directo a `qa` o `production` | Salta integración en `dev` y revisión de lote |
| Merge `dev` → `production` sin pasar por `qa` y `release` | Riesgo alto en producción |
| Dejar un hotfix solo en `production` | Las demás ramas divergen y el bug reaparece |

---

## 4. Pipeline de Azure DevOps

### 4.1 Alcance actual (objetivo)

El pipeline definido en `azure-pipelines.yml`:

- **Se ejecuta** en push/merge a: `qa`, `production`.
- **No se ejecuta** en: `dev`, `release`, ramas `feature/*`, `fix/*`, `hotfix/*`.

Etapas típicas del pipeline (sin cambiar la lógica existente):

1. Checkout del commit.
2. Pruebas unitarias (pytest), salvo que se desactive por variable.
3. Build de imagen Docker y push a DigitalOcean Container Registry (DOCR).
4. Despliegue por SSH al servidor correspondiente al entorno.
5. Notificación por correo con resumen del build.

### 4.2 Configuración por entorno (pendiente de implementar)

Cada entorno debe tener **variables propias** en Azure (idealmente **Variable Groups**):

| Variable | QA | Producción |
|----------|-----|------------|
| `DEPLOY_SSH_HOST` | Host QA | Host producción |
| `DEPLOY_SSH_USER` | Usuario SSH | Usuario SSH |
| `DEPLOY_PATH` | Ruta en servidor QA | Ruta en servidor prod |
| `DEPLOY_COMPOSE_FILE` | `testing.yml:compose/deploy/testing.registry.override.yml` | `production.yml:compose/deploy/production.registry.override.yml` |
| `RUN_DB_MIGRATIONS` | Según política | Según política (con precaución) |
| `DOCR_TOKEN` | Secreto compartido o por entorno | Secreto |

El pipeline debe resolver el entorno según `Build.SourceBranch` (rama `qa` vs `production`), no según una única rama fija como `deploy-pipeline`.

### 4.3 Imágenes Docker

- Usar tags **por build** (`Build.BuildId` o `qa-<BuildId>` / `prod-<BuildId>`).
- Evitar que todos los entornos sobrescriban el mismo tag `:stable` desde QA; reservar tags estables solo para producción si se necesitan.
- En cada servidor, `DEPLOY_PATH/.env` debe definir `DJANGO_REGISTRY_IMAGE`; el tag lo fija el pipeline en cada despliegue.

### 4.4 Rama legada `deploy-pipeline`

- Dejar de usarla como rama de despliegue una vez `qa` y `production` estén operativas.
- Documentar en el equipo la fecha de corte y archivar o eliminar la rama cuando no haya dependencias.

---

## 5. Políticas en Azure Repos (recomendadas)

Configurar en **Project Settings → Repositories → Branches**:

| Rama | Políticas sugeridas |
|------|---------------------|
| `dev` | PR obligatorio; mínimo 1 reviewer; build de validación opcional |
| `qa` | PR obligatorio; solo desde `dev` (por convención); mínimo 1 reviewer |
| `release` | Sin PR desde `qa`: promoción por **merge** `qa` → `release` (solo release manager o rol designado); restringir push directo al resto del equipo |
| `production` | PR obligatorio; **solo desde `release`** (o `hotfix/*` en emergencia); **aprobación obligatoria del release manager**; sin bypass para la mayoría del equipo |

Opcional: **limitar quién puede completar el merge** a `production` al release manager mediante permisos de grupo en Azure DevOps.

---

## 6. Criterios de aprobación de QA

Antes del **merge `qa` → `release`**, QA (o quien haga la validación) debe dejar constancia de:

- [ ] Funcionalidad nueva probada según criterios de aceptación del ticket/historia.
- [ ] Regresión básica en módulos afectados y flujos críticos (login, documentos, POS, etc.).
- [ ] Sin errores bloqueantes en logs del entorno QA tras el deploy.
- [ ] Migraciones de BD probadas en QA si el release las incluye.
- [ ] Coordinación con front u otros servicios si el cambio es transversal (misma ventana de release).

Formato sugerido: ticket en el gestor de trabajo, mensaje en el canal del equipo o nota en el commit de merge con el checklist completado.

---

## 7. Rol del release manager

Persona designada (una o rotación documentada) responsable de:

1. Ejecutar el **merge `qa` → `release`** una vez QA haya aprobado.
2. Revisar el PR `release` → `production` (diff, migraciones, dependencias).
3. Coordinar **ventana de despliegue** con el negocio (horario de bajo tráfico si aplica).
4. Ejecutar o supervisar el merge/PR a `production` (único punto que dispara deploy a prod).
5. Verificar post-deploy: health check, logs, smoke test mínimo.
6. Comunicar al equipo el resultado (canal acordado: correo del pipeline, Teams, etc.).
7. En hotfixes, asegurar la **sincronización** del parche hacia `release`, `qa` y `dev`.

---

## 8. Otros puntos importantes

### 8.1 Repositorios relacionados

- **`erp-web-front`** tiene su propio pipeline (hoy ligado a `deploy-cdn`). Conviene **alinear** la misma estrategia de ramas (`dev`, `qa`, `release`, `production`) y que front y back se promuevan juntos cuando el cambio sea full-stack.
- **`erp-web-admin-back`** / **`erp-web-admin-front`**: definir si siguen el mismo flujo o tienen ciclo independiente; documentar excepciones.

### 8.2 Migraciones de base de datos

- Acordar si `RUN_DB_MIGRATIONS` y `RUN_TENANT_MIGRATIONS` se activan en QA, en producción o en ambos.
- Releases con migraciones destructivas o lentas requieren ventana y plan de rollback documentado.
- En multi-tenant, validar migraciones en al menos un tenant de prueba en QA antes de prod.

### 8.3 Rollback

- **Rápido:** redeploy de la imagen Docker del build anterior (tag conocido en DOCR o historial de Azure Pipelines).
- **Código:** revert del merge en `production` vía PR (nuevo commit de revert), pasando idealmente por el mismo flujo `release` si no es emergencia.
- Mantener anotado en cada release el **BuildId** o tag desplegado para poder volver atrás.

### 8.4 Secretos y configuración

- Tokens (`DOCR_TOKEN`, claves SSH, API de notificaciones) **solo en variables de Azure**, marcadas como secretos; no en el YAML versionado.
- Cada servidor mantiene su `.env` en `DEPLOY_PATH`; no commitear secretos de producción al repositorio.

### 8.5 Comunicación y trazabilidad

- PRs con título claro y enlace al ticket (Jira, Azure Boards, etc.).
- El correo del pipeline ya resume rama, commit y resultado; incluir en asunto o cuerpo el **entorno** (QA vs producción) cuando se implementen variables por rama.
- Changelog breve o release notes al promover `release` → `production` para soporte y usuarios internos.

### 8.6 Frecuencia de releases

- **QA:** tan a menudo como el equipo integre lotes desde `dev` (diario o varias veces por semana).
- **Producción:** según acuerdo con negocio (semanal, quincenal o bajo demanda), siempre vía `release` y release manager.

### 8.7 Onboarding

- Nuevos integrantes: leer este documento, clonar `dev`, nunca trabajar sobre `qa`/`production`.
- Release manager suplente: documentar quién asume el rol en ausencias.

---

## 9. Diagrama de responsabilidades

```
┌─────────────┐     PR      ┌─────┐   Pipeline    ┌──────────┐
│  Desarrollo │ ──────────► │ qa  │ ────────────► │ Entorno  │
│  (dev)      │             └─────┘               │ QA       │
└─────────────┘                  │                 └──────────┘
                                 │ QA aprueba
                                 │ merge (no PR)
                                 ▼
                            ┌─────────┐
                            │ release │  (sin deploy)
                            └─────────┘
                                 │
                                 │ PR (solo release manager)
                                 ▼
                            ┌────────────┐   Pipeline    ┌──────────┐
                            │ production │ ────────────► │ Entorno  │
                            └────────────┘               │ PROD     │
                                                         └──────────┘
```

---

## 10. Próximos pasos (implementación técnica)

Cuando el equipo dé el visto bueno a este proceso:

1. Crear/renombrar ramas `dev`, `qa`, `release`, `production` en el remoto.
2. Actualizar `trigger` en `azure-pipelines.yml` (`qa` y `production` únicamente).
3. Crear Variable Groups en Azure DevOps por entorno.
4. Configurar branch policies según §5.
5. Designar release manager y comunicar al equipo.
6. Retirar `deploy-pipeline` como rama de despliegue.
7. Replicar documento y ajustes equivalentes en `erp-web-front` si aplica.

---

## 11. Glosario

| Término | Significado |
|---------|-------------|
| **PR** | Pull Request (solicitud de incorporación de cambios); se usa en `dev`, `qa` y `release` → `production` |
| **Merge** | Incorporación directa de una rama en otra; se usa en **`qa` → `release`** (sin PR) |
| **Release manager** | Persona autorizada para merge `qa` → `release` y PR/merge `release` → `production` |
| **Promoción** | Mover cambios de una rama a otra superior en el flujo (dev→qa→release→production) |
| **Hotfix** | Corrección urgente aplicada directamente sobre producción |
| **DOCR** | DigitalOcean Container Registry |
| **Pipeline** | `azure-pipelines.yml` en Azure DevOps |

---

*Última actualización: junio 2026 — ERP Web Back / Oceanic*
