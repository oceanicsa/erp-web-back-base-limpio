BEGIN;

-- 0014_oceaniclogro
CREATE TABLE IF NOT EXISTS oceanic_logro (
    id BIGSERIAL PRIMARY KEY,
    codigo VARCHAR(64) NOT NULL UNIQUE,
    fecha_obtenido TIMESTAMP WITH TIME ZONE NOT NULL,
    documento_id INTEGER NULL,
    modal_visto BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    usuario_disparador_id BIGINT NULL REFERENCES users_user(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
);

-- 0015_oceanicrachaventas
CREATE TABLE IF NOT EXISTS oceanic_racha_ventas (
    id BIGSERIAL PRIMARY KEY,
    contador_actual SMALLINT NOT NULL DEFAULT 0 CHECK (contador_actual >= 0),
    ultima_venta_en TIMESTAMP WITH TIME ZONE NULL,
    rachas_completadas INTEGER NOT NULL DEFAULT 0 CHECK (rachas_completadas >= 0),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- 0016_oceaniclogro_aniversario
ALTER TABLE oceanic_logro
    ADD COLUMN IF NOT EXISTS datos_extra JSONB NOT NULL DEFAULT '{}'::jsonb;

-- 0017_oceanic_proposito_semanal
CREATE TABLE IF NOT EXISTS oceanic_proposito_ciclo (
    id BIGSERIAL PRIMARY KEY,
    tips_pendientes JSONB NOT NULL DEFAULT '[]'::jsonb,
    preguntas_pendientes JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS oceanic_proposito_entrega (
    id BIGSERIAL PRIMARY KEY,
    tipo VARCHAR(16) NOT NULL,
    contenido_id SMALLINT NOT NULL CHECK (contenido_id >= 0),
    semana_key VARCHAR(12) NOT NULL,
    texto TEXT NOT NULL,
    entregado_en TIMESTAMP WITH TIME ZONE NOT NULL,
    push_enviado BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT uniq_oceanic_proposito_entrega_tipo_semana UNIQUE (tipo, semana_key)
);

CREATE TABLE IF NOT EXISTS oceanic_proposito_visto (
    id BIGSERIAL PRIMARY KEY,
    visto_en TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    entrega_id BIGINT NOT NULL REFERENCES oceanic_proposito_entrega(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    usuario_id BIGINT NOT NULL REFERENCES users_user(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    UNIQUE (usuario_id, entrega_id)
);

CREATE TABLE IF NOT EXISTS oceanic_pregunta_respuesta_privada (
    id BIGSERIAL PRIMARY KEY,
    respuesta TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    entrega_id BIGINT NOT NULL REFERENCES oceanic_proposito_entrega(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    usuario_id BIGINT NOT NULL REFERENCES users_user(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    UNIQUE (usuario_id, entrega_id)
);

-- 0018_oceanic_wrapped_mensual
CREATE TABLE IF NOT EXISTS oceanic_wrapped_entrega (
    id BIGSERIAL PRIMARY KEY,
    mes_key VARCHAR(7) NOT NULL UNIQUE,
    mes_nombre VARCHAR(32) NOT NULL,
    mes_siguiente_nombre VARCHAR(32) NOT NULL,
    datos JSONB NOT NULL DEFAULT '{}'::jsonb,
    entregado_en TIMESTAMP WITH TIME ZONE NOT NULL,
    movimientos_mes INTEGER NOT NULL DEFAULT 0 CHECK (movimientos_mes >= 0)
);

CREATE TABLE IF NOT EXISTS oceanic_wrapped_visto (
    id BIGSERIAL PRIMARY KEY,
    visto_en TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    entrega_id BIGINT NOT NULL REFERENCES oceanic_wrapped_entrega(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    usuario_id BIGINT NOT NULL REFERENCES users_user(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    UNIQUE (usuario_id, entrega_id)
);

-- 0019_oceanic_diploma_primer_mes
CREATE TABLE IF NOT EXISTS oceanic_diploma_primer_mes (
    id BIGSERIAL PRIMARY KEY,
    estado VARCHAR(16) NOT NULL,
    nombre_negocio VARCHAR(255) NOT NULL,
    fecha_inicio DATE NOT NULL,
    movimientos_periodo INTEGER NOT NULL DEFAULT 0 CHECK (movimientos_periodo >= 0),
    procesado_en TIMESTAMP WITH TIME ZONE NOT NULL,
    datos_extra JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS oceanic_diploma_notificacion_visto (
    id BIGSERIAL PRIMARY KEY,
    visto_en TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    diploma_id BIGINT NOT NULL REFERENCES oceanic_diploma_primer_mes(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    usuario_id BIGINT NOT NULL REFERENCES users_user(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    UNIQUE (usuario_id, diploma_id)
);

INSERT INTO django_migrations (app, name, applied)
SELECT 'users', v.name, NOW()
FROM (
    VALUES
        ('0014_oceaniclogro'),
        ('0015_oceanicrachaventas'),
        ('0016_oceaniclogro_aniversario'),
        ('0017_oceanic_proposito_semanal'),
        ('0018_oceanic_wrapped_mensual'),
        ('0019_oceanic_diploma_primer_mes')
) AS v(name)
WHERE NOT EXISTS (
    SELECT 1 FROM django_migrations dm
    WHERE dm.app = 'users' AND dm.name = v.name
);

COMMIT;

-- Ownership + permisos: migrate exige OWNER para ALTER/DROP (GRANT no alcanza).
-- Usar el mismo owner que users_user (usuario de aplicación del tenant).
DO $$
DECLARE
    app_user TEXT;
    tbl TEXT;
    seq TEXT;
    oceanic_tables TEXT[] := ARRAY[
        'oceanic_logro',
        'oceanic_racha_ventas',
        'oceanic_proposito_ciclo',
        'oceanic_proposito_entrega',
        'oceanic_proposito_visto',
        'oceanic_pregunta_respuesta_privada',
        'oceanic_wrapped_entrega',
        'oceanic_wrapped_visto',
        'oceanic_diploma_primer_mes',
        'oceanic_diploma_notificacion_visto'
    ];
BEGIN
    SELECT tableowner INTO app_user
    FROM pg_tables
    WHERE schemaname = 'public' AND tablename = 'users_user'
    LIMIT 1;

    IF app_user IS NULL THEN
        RAISE NOTICE 'No se encontró owner de users_user; omitiendo ownership oceanic_*';
        RETURN;
    END IF;

    FOREACH tbl IN ARRAY oceanic_tables LOOP
        IF EXISTS (
            SELECT 1
            FROM pg_tables
            WHERE schemaname = 'public' AND tablename = tbl
        ) THEN
            EXECUTE format('ALTER TABLE public.%I OWNER TO %I', tbl, app_user);
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.%I TO %I',
                tbl,
                app_user
            );
        END IF;
    END LOOP;

    FOR seq IN
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relkind = 'S'
          AND c.relname LIKE 'oceanic_%'
    LOOP
        EXECUTE format('ALTER SEQUENCE public.%I OWNER TO %I', seq, app_user);
        EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE public.%I TO %I', seq, app_user);
    END LOOP;
END $$;
