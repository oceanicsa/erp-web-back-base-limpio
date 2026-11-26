-- Tercero genérico "Consumidor Final" (identificación DIAN 222222222222).
-- Requiere que exista TipoDeIdentificacion con codigo_dian = '13' (sincronizado desde admin).
-- Idempotente: no inserta si ya existe el tercero con esa identificación.

DO $$
DECLARE
    v_tipo_identificacion_id BIGINT;
BEGIN
    SELECT id
    INTO v_tipo_identificacion_id
    FROM ttp_dian_tipo_identificacion
    WHERE TRIM(BOTH FROM COALESCE(codigo_dian::text, '')) = '13'
      AND activo = TRUE
    ORDER BY id
    LIMIT 1;

    IF v_tipo_identificacion_id IS NULL THEN
        -- Fallback: cualquier registro con codigo 13 aunque esté inactivo.
        SELECT id
        INTO v_tipo_identificacion_id
        FROM ttp_dian_tipo_identificacion
        WHERE TRIM(BOTH FROM COALESCE(codigo_dian::text, '')) = '13'
        ORDER BY id
        LIMIT 1;
    END IF;

    IF v_tipo_identificacion_id IS NULL THEN
        RAISE EXCEPTION
            'No existe TipoDeIdentificacion con codigo_dian 13. '
            'Ejecute primero la sincronización de catálogos desde admin.';
    END IF;

    INSERT INTO common_tercero (
        identificacion,
        nombre_1,
        apellido_1,
        descripcion,
        tipo_identificacion_id,
        naturaleza_juridica,
        es_cliente,
        es_proveedor,
        es_declarante,
        autorretenedor_en_compra,
        agente_retenedor_en_venta,
        observaciones,
        responsable_de_iva,
        activo,
        created_at,
        updated_at
    )
    SELECT
        '222222222222',
        'Consumidor',
        'Final',
        'Consumidor Final',
        v_tipo_identificacion_id,
        'N',
        TRUE,
        FALSE,
        FALSE,
        'N',
        'N',
        '',
        FALSE,
        TRUE,
        NOW(),
        NOW()
    WHERE NOT EXISTS (
        SELECT 1
        FROM common_tercero
        WHERE identificacion = '222222222222'
    );
END $$;
