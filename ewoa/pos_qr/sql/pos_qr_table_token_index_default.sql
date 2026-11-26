-- Índice global de tokens QR en BD admin (default / ewoa).
-- Solo se necesita pos_qr_table_token_index; pos_qr_table_token vive en cada BD empresa.
-- Uso si migrate --database=default falla por historial de otras apps:
--   python manage.py apply_pos_qr_admin_index
--   psql -U ... -d ewoa -f ewoa/pos_qr/sql/pos_qr_table_token_index_default.sql

CREATE TABLE IF NOT EXISTS pos_qr_table_token_index (
    id serial PRIMARY KEY,
    mesa_id bigint NOT NULL CHECK (mesa_id >= 0),
    token varchar(64) NOT NULL UNIQUE,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    regenerated_at timestamptz NULL,
    empresa_id integer NOT NULL REFERENCES core_suscriptorempresa(id) ON DELETE CASCADE,
    CONSTRAINT pos_qr_token_index_empresa_mesa_unique UNIQUE (empresa_id, mesa_id)
);

CREATE INDEX IF NOT EXISTS pos_qr_tabl_is_acti_2_idx ON pos_qr_table_token_index (is_active);

INSERT INTO django_migrations (app, name, applied)
SELECT 'pos_qr', '0001_initial', NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM django_migrations WHERE app = 'pos_qr' AND name = '0001_initial'
);
