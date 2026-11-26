-- ============================================================================
-- SCRIPT DE PRUEBA PARA VERIFICACIÓN DE SALDOS
-- Este script inserta datos de prueba y ejecuta la verificación
-- ============================================================================

-- Limpiar datos de prueba anteriores (opcional, comentar si no se quiere limpiar)
-- DELETE FROM inm_documento_item WHERE documento_id IN (SELECT id FROM inm_documento WHERE prefijo = 'TEST');
-- DELETE FROM inm_documento WHERE prefijo = 'TEST';
-- DELETE FROM ine_saldo_producto WHERE anio = 2024 AND mes = 1;

-- ============================================================================
-- 1. CREAR/OBTENER DATOS MAESTROS
-- ============================================================================

-- Obtener o crear producto de prueba
DO $$
DECLARE
    -- Variables para limpieza
    v_doc_ids BIGINT[];
    v_item_ids BIGINT[];
    v_rows_deleted INTEGER;
    v_producto_id BIGINT;
    v_bodega_1_id BIGINT;
    v_bodega_2_id BIGINT;
    v_tipo_entrada_id BIGINT;
    v_tipo_salida_id BIGINT;
    v_tipo_traslado_id BIGINT;
    v_periodo_id BIGINT;
    v_usuario_id BIGINT;
    v_anio SMALLINT := 2024;
    v_mes SMALLINT := 1;
    v_identificador TEXT;
    v_documento_id BIGINT;
BEGIN
    RAISE NOTICE '========================================';
    RAISE NOTICE 'INICIANDO TEST DE VERIFICACIÓN DE SALDOS';
    RAISE NOTICE '========================================';
    
    -- Limpiar datos de pruebas anteriores
    RAISE NOTICE 'Limpiando datos de pruebas anteriores...';
    
    -- Eliminar en orden correcto respetando foreign keys
    -- Usar variables para almacenar IDs y evitar problemas de subconsultas
    
    -- 1. Limpiar tmp_saldo_verificacion primero (referencia producto)
    DELETE FROM tmp_saldo_verificacion 
    WHERE producto_id IN (
        SELECT id FROM inp_producto WHERE codigo = 'PROD-TEST-VERIF'
    );
    GET DIAGNOSTICS v_rows_deleted = ROW_COUNT;
    IF v_rows_deleted > 0 THEN
        RAISE NOTICE 'tmp_saldo_verificacion limpiado: %', v_rows_deleted;
    END IF;
    
    -- 2. Obtener IDs de documentos de prueba
    SELECT ARRAY_AGG(id) INTO v_doc_ids
    FROM inm_documento 
    WHERE prefijo = 'TEST';
    
    -- 3. Eliminar logs de saldos primero (referencian documento_item)
    -- Usar DELETE directo con subconsulta para asegurar que se eliminen todos
    DELETE FROM ine_saldo_producto_log 
    WHERE EXISTS (
        SELECT 1 
        FROM inm_documento_item di
        INNER JOIN inm_documento d ON d.id = di.documento_id
        WHERE di.id = ine_saldo_producto_log.documento_item_id
          AND d.prefijo = 'TEST'
    );
    GET DIAGNOSTICS v_rows_deleted = ROW_COUNT;
    IF v_rows_deleted > 0 THEN
        RAISE NOTICE 'Eliminados logs de saldos: %', v_rows_deleted;
    END IF;
    
    -- 4. Eliminar items de documentos
    IF v_doc_ids IS NOT NULL AND array_length(v_doc_ids, 1) > 0 THEN
        DELETE FROM inm_documento_item 
        WHERE documento_id = ANY(v_doc_ids);
        GET DIAGNOSTICS v_rows_deleted = ROW_COUNT;
        RAISE NOTICE 'Eliminados items de documentos: %', v_rows_deleted;
    END IF;
    
    -- 5. Eliminar documentos
    DELETE FROM inm_documento WHERE prefijo = 'TEST';
    RAISE NOTICE 'Eliminados documentos';
    
    -- 6. Eliminar saldos de producto (referencian producto y bodega)
    DELETE FROM ine_saldo_producto 
    WHERE producto_id IN (
        SELECT id FROM inp_producto WHERE codigo = 'PROD-TEST-VERIF'
    )
    OR bodega_id IN (
        SELECT id FROM inp_bodega WHERE descripcion IN ('Bodega Test 1', 'Bodega Test 2')
    );
    RAISE NOTICE 'Eliminados saldos de producto';
    
    -- 7. Eliminar producto de prueba (ahora que tmp_saldo_verificacion está limpio)
    DELETE FROM inp_producto WHERE codigo = 'PROD-TEST-VERIF';
    RAISE NOTICE 'Eliminado producto de prueba';
    
    -- 8. Eliminar bodegas de prueba (solo si no tienen referencias)
    DELETE FROM inp_bodega 
    WHERE descripcion IN ('Bodega Test 1', 'Bodega Test 2')
    AND id NOT IN (
        SELECT DISTINCT bodega_id FROM ine_saldo_producto WHERE bodega_id IS NOT NULL
        UNION
        SELECT DISTINCT bodega_id FROM inm_documento_item WHERE bodega_id IS NOT NULL
        UNION
        SELECT DISTINCT bodega_destino_id FROM inm_documento_item WHERE bodega_destino_id IS NOT NULL
    );
    RAISE NOTICE 'Eliminadas bodegas de prueba';
    
    -- 9. Eliminar tipos de documento de prueba (solo si no tienen referencias)
    DELETE FROM inp_tipo_documento 
    WHERE codigo LIKE 'TEST-%'
    AND id NOT IN (
        SELECT DISTINCT tipo_de_documento_id FROM inm_documento WHERE tipo_de_documento_id IS NOT NULL
    );
    RAISE NOTICE 'Eliminados tipos de documento de prueba';
    
    RAISE NOTICE 'Limpieza completada';
    RAISE NOTICE '';
    
    -- Obtener o crear producto
    SELECT id INTO v_producto_id
    FROM inp_producto
    WHERE codigo = 'PROD-TEST-VERIF'
    LIMIT 1;
    
    IF v_producto_id IS NULL THEN
        INSERT INTO inp_producto (
            codigo, descripcion, maneja_existencias, activo, costo_ultimo,
            usar_en_facturacion, icui_aplica, aiu_suma, es_kit,
            created_at, updated_at
        ) VALUES (
            'PROD-TEST-VERIF', 'Producto Test Verificación', TRUE, TRUE, 100,
            TRUE, FALSE, FALSE, FALSE,
            NOW(), NOW()
        ) RETURNING id INTO v_producto_id;
        RAISE NOTICE 'Producto creado con ID: %', v_producto_id;
    ELSE
        RAISE NOTICE 'Producto existente con ID: %', v_producto_id;
    END IF;
    
    -- Obtener o crear bodega 1
    SELECT id INTO v_bodega_1_id
    FROM inp_bodega
    WHERE descripcion = 'Bodega Test 1'
    LIMIT 1;
    
    IF v_bodega_1_id IS NULL THEN
        INSERT INTO inp_bodega (
            descripcion, prefijo, maneja_existencias, activo,
            created_at, updated_at
        ) VALUES (
            'Bodega Test 1', 'BT1', TRUE, TRUE,
            NOW(), NOW()
        ) RETURNING id INTO v_bodega_1_id;
        RAISE NOTICE 'Bodega 1 creada con ID: %', v_bodega_1_id;
    ELSE
        RAISE NOTICE 'Bodega 1 existente con ID: %', v_bodega_1_id;
    END IF;
    
    -- Obtener o crear bodega 2
    SELECT id INTO v_bodega_2_id
    FROM inp_bodega
    WHERE descripcion = 'Bodega Test 2'
    LIMIT 1;
    
    IF v_bodega_2_id IS NULL THEN
        INSERT INTO inp_bodega (
            descripcion, prefijo, maneja_existencias, activo,
            created_at, updated_at
        ) VALUES (
            'Bodega Test 2', 'BT2', TRUE, TRUE,
            NOW(), NOW()
        ) RETURNING id INTO v_bodega_2_id;
        RAISE NOTICE 'Bodega 2 creada con ID: %', v_bodega_2_id;
    ELSE
        RAISE NOTICE 'Bodega 2 existente con ID: %', v_bodega_2_id;
    END IF;
    
    -- Obtener tipos de documento
    SELECT id INTO v_tipo_entrada_id
    FROM inp_tipo_documento
    WHERE naturaleza = 'E' AND afecta_inventario = TRUE
    LIMIT 1;
    
    SELECT id INTO v_tipo_salida_id
    FROM inp_tipo_documento
    WHERE naturaleza = 'S' AND afecta_inventario = TRUE
    LIMIT 1;
    
    SELECT id INTO v_tipo_traslado_id
    FROM inp_tipo_documento
    WHERE naturaleza = 'T' AND afecta_inventario = TRUE
    LIMIT 1;
    
    IF v_tipo_entrada_id IS NULL OR v_tipo_salida_id IS NULL OR v_tipo_traslado_id IS NULL THEN
        RAISE EXCEPTION 'No se encontraron los tipos de documento necesarios (Entrada, Salida, Traslado)';
    END IF;
    
    -- Obtener o crear período
    SELECT id INTO v_periodo_id
    FROM ttp_periodo
    WHERE anio = v_anio AND mes = v_mes;
    
    IF v_periodo_id IS NULL THEN
        INSERT INTO ttp_periodo (anio, mes, estado, activo, created_at, updated_at)
        VALUES (v_anio, v_mes, 1, TRUE, NOW(), NOW())
        RETURNING id INTO v_periodo_id;
        RAISE NOTICE 'Período creado: %-%', v_anio, v_mes;
    ELSE
        -- Asegurar que el período esté abierto
        UPDATE ttp_periodo SET estado = 1, activo = TRUE WHERE id = v_periodo_id;
        RAISE NOTICE 'Período existente: %-%', v_anio, v_mes;
    END IF;
    
    -- Obtener usuario (usar el primero disponible)
    -- Intentar con users_user (modelo personalizado) o auth_user (modelo estándar)
    SELECT id INTO v_usuario_id
    FROM users_user
    LIMIT 1;
    
    -- Si no existe en users_user, intentar con auth_user
    IF v_usuario_id IS NULL THEN
        SELECT id INTO v_usuario_id
        FROM auth_user
        LIMIT 1;
    END IF;
    
    IF v_usuario_id IS NULL THEN
        RAISE EXCEPTION 'No hay usuarios en el sistema. Debe crear al menos un usuario.';
    END IF;
    
    -- Generar identificador único
    -- Identificador corto (máximo 14 caracteres para tmp_saldo_verificacion.identificador)
    v_identificador := 'TEST-' || TO_CHAR(NOW(), 'HH24MISS');
    
    RAISE NOTICE '========================================';
    RAISE NOTICE 'DATOS DE PRUEBA CONFIGURADOS:';
    RAISE NOTICE 'Producto ID: %', v_producto_id;
    RAISE NOTICE 'Bodega 1 ID: %', v_bodega_1_id;
    RAISE NOTICE 'Bodega 2 ID: %', v_bodega_2_id;
    RAISE NOTICE 'Período: %-%', v_anio, v_mes;
    RAISE NOTICE 'Identificador: %', v_identificador;
    RAISE NOTICE '========================================';
    
    -- Guardar IDs en variables temporales para uso posterior
    -- (En PostgreSQL podemos usar una tabla temporal o continuar en el mismo bloque)
    
    -- ============================================================================
    -- 2. CREAR SALDO INICIAL (BODEGA 1) - PERÍODO ANTERIOR (Diciembre 2023)
    -- ============================================================================
    
    -- Asegurar que existe el período anterior
    INSERT INTO ttp_periodo (anio, mes, estado, activo, created_at, updated_at)
    VALUES (2023, 12, 1, TRUE, NOW(), NOW())
    ON CONFLICT DO NOTHING;
    
    -- Saldo inicial: 1,000 unidades, costo total 100,000, costo unitario 100
    -- Este saldo debe estar en el período anterior (diciembre 2023)
    -- Eliminar si existe para recrearlo
    DELETE FROM ine_saldo_producto
    WHERE anio = 2023 AND mes = 12 
      AND bodega_id = v_bodega_1_id 
      AND producto_id = v_producto_id;
    
    INSERT INTO ine_saldo_producto (
        anio, mes, bodega_id, producto_id,
        saldo_total, costo_total, ultimo_costo,
        activo, created_at, updated_at
    ) VALUES (
        2023, 12, v_bodega_1_id, v_producto_id,
        1000, 100000, 100,
        TRUE, NOW(), NOW()
    );
    
    RAISE NOTICE 'Saldo inicial Bodega 1 creado (Dic 2023): 1,000 unidades, costo 100,000';
    
    -- ============================================================================
    -- 3. CREAR MOVIMIENTOS - BODEGA 1
    -- ============================================================================
    
    -- Movimiento 1: Entrada - 100 unidades, costo 12,000 (120 c/u), Afecta Costo SI
    -- Saldo esperado: 1,100 unidades, costo 112,000, costo unit 101.82
    INSERT INTO inm_documento (
        tipo_de_documento_id, prefijo, numero_documento, fecha,
        anulado, activo, estado_edicion,
        tot_descuento, tot_valor_iva, tot_valor_inc, tot_valor_ibua, tot_valor_icui, tot_gran_total,
        usuario_id, created_at, updated_at
    ) VALUES (
        v_tipo_entrada_id, 'TEST', 1, DATE '2024-01-02',
        FALSE, TRUE, 0,
        0, 0, 0, 0, 0, 0,
        v_usuario_id, NOW(), NOW()
    ) RETURNING id INTO v_documento_id;
    
    INSERT INTO inm_documento_item (
        documento_id, numero_item, bodega_id, producto_id,
        cantidad, costo_unitario, costo_total,
        precio_unitario, precio_total, activo,
        traslado_costo_unitario, traslado_costo_total,
        tot_valor_total, tot_base, tot_valor_iva,
        tot_base_inc, tot_valor_inc, tot_descuento, tot_gran_total,
        created_at, updated_at
    ) VALUES (
        v_documento_id, 1, v_bodega_1_id, v_producto_id,
        100, 120.00, 12000,
        0, 0, TRUE,
        0, 0,
        0, 0, 0,
        0, 0, 0, 0,
        NOW(), NOW()
    );
    
    -- Movimiento 2: Salida - 50 unidades, NO afecta costo (usa promedio 101.82)
    -- Saldo esperado: 1,150 unidades, costo 117,091, costo unit 101.82
    INSERT INTO inm_documento (
        tipo_de_documento_id, prefijo, numero_documento, fecha,
        anulado, activo, estado_edicion,
        tot_descuento, tot_valor_iva, tot_valor_inc, tot_valor_ibua, tot_valor_icui, tot_gran_total,
        usuario_id, created_at, updated_at
    ) VALUES (
        v_tipo_salida_id, 'TEST', 1, DATE '2024-01-03',
        FALSE, TRUE, 0,
        0, 0, 0, 0, 0, 0,
        v_usuario_id, NOW(), NOW()
    ) RETURNING id INTO v_documento_id;
    
    INSERT INTO inm_documento_item (
        documento_id, numero_item, bodega_id, producto_id,
        cantidad, costo_unitario, costo_total,
        precio_unitario, precio_total, activo,
        traslado_costo_unitario, traslado_costo_total,
        tot_valor_total, tot_base, tot_valor_iva,
        tot_base_inc, tot_valor_inc, tot_descuento, tot_gran_total,
        created_at, updated_at
    ) VALUES (
        v_documento_id, 1, v_bodega_1_id, v_producto_id,
        50, 101.82, 5091,
        0, 0, TRUE,
        0, 0,
        0, 0, 0,
        0, 0, 0, 0,
        NOW(), NOW()
    );
    
    -- Movimiento 3: Salida - 20 unidades, costo 2,036 (102 c/u)
    -- Saldo esperado: 1,130 unidades, costo 115,055, costo unit 101.82
    INSERT INTO inm_documento (
        tipo_de_documento_id, prefijo, numero_documento, fecha,
        anulado, activo, estado_edicion,
        tot_descuento, tot_valor_iva, tot_valor_inc, tot_valor_ibua, tot_valor_icui, tot_gran_total,
        usuario_id, created_at, updated_at
    ) VALUES (
        v_tipo_salida_id, 'TEST', 2, DATE '2024-01-04',
        FALSE, TRUE, 0,
        0, 0, 0, 0, 0, 0,
        v_usuario_id, NOW(), NOW()
    ) RETURNING id INTO v_documento_id;
    
    INSERT INTO inm_documento_item (
        documento_id, numero_item, bodega_id, producto_id,
        cantidad, costo_unitario, costo_total,
        precio_unitario, precio_total, activo,
        traslado_costo_unitario, traslado_costo_total,
        tot_valor_total, tot_base, tot_valor_iva,
        tot_base_inc, tot_valor_inc, tot_descuento, tot_gran_total,
        created_at, updated_at
    ) VALUES (
        v_documento_id, 1, v_bodega_1_id, v_producto_id,
        20, 102.00, 2040,
        0, 0, TRUE,
        0, 0,
        0, 0, 0,
        0, 0, 0, 0,
        NOW(), NOW()
    );
    
    -- Movimiento 4: Salida - 10 unidades, Afecta Costo SI, costo 1,018 (102 c/u)
    -- Saldo esperado: 1,120 unidades, costo 114,036, costo unit 101.82
    INSERT INTO inm_documento (
        tipo_de_documento_id, prefijo, numero_documento, fecha,
        anulado, activo, estado_edicion,
        tot_descuento, tot_valor_iva, tot_valor_inc, tot_valor_ibua, tot_valor_icui, tot_gran_total,
        usuario_id, created_at, updated_at
    ) VALUES (
        v_tipo_salida_id, 'TEST', 3, DATE '2024-01-05',
        FALSE, TRUE, 0,
        0, 0, 0, 0, 0, 0,
        v_usuario_id, NOW(), NOW()
    ) RETURNING id INTO v_documento_id;
    
    INSERT INTO inm_documento_item (
        documento_id, numero_item, bodega_id, producto_id,
        cantidad, costo_unitario, costo_total,
        precio_unitario, precio_total, activo,
        traslado_costo_unitario, traslado_costo_total,
        tot_valor_total, tot_base, tot_valor_iva,
        tot_base_inc, tot_valor_inc, tot_descuento, tot_gran_total,
        created_at, updated_at
    ) VALUES (
        v_documento_id, 1, v_bodega_1_id, v_producto_id,
        10, 102.00, 1020,
        0, 0, TRUE,
        0, 0,
        0, 0, 0,
        0, 0, 0, 0,
        NOW(), NOW()
    );
    
    -- ============================================================================
    -- 4. CREAR MOVIMIENTOS - BODEGA 2
    -- ============================================================================
    
    -- Movimiento 5: Entrada - 10 unidades, costo 1,600 (160 c/u), Afecta Costo SI
    -- Saldo esperado: 10 unidades, costo 1,600, costo unit 160
    INSERT INTO inm_documento (
        tipo_de_documento_id, prefijo, numero_documento, fecha,
        anulado, activo, estado_edicion,
        tot_descuento, tot_valor_iva, tot_valor_inc, tot_valor_ibua, tot_valor_icui, tot_gran_total,
        usuario_id, created_at, updated_at
    ) VALUES (
        v_tipo_entrada_id, 'TEST', 2, DATE '2024-01-06',
        FALSE, TRUE, 0,
        0, 0, 0, 0, 0, 0,
        v_usuario_id, NOW(), NOW()
    ) RETURNING id INTO v_documento_id;
    
    INSERT INTO inm_documento_item (
        documento_id, numero_item, bodega_id, producto_id,
        cantidad, costo_unitario, costo_total,
        precio_unitario, precio_total, activo,
        traslado_costo_unitario, traslado_costo_total,
        tot_valor_total, tot_base, tot_valor_iva,
        tot_base_inc, tot_valor_inc, tot_descuento, tot_gran_total,
        created_at, updated_at
    ) VALUES (
        v_documento_id, 1, v_bodega_2_id, v_producto_id,
        10, 160.00, 1600,
        0, 0, TRUE,
        0, 0,
        0, 0, 0,
        0, 0, 0, 0,
        NOW(), NOW()
    );
    
    -- Movimiento 6: Traslado desde Bodega 1 a Bodega 2 - 10 unidades
    -- Bodega 1: Salida de 10 unidades con costo 1,018 (101.82 c/u)
    -- Bodega 2: Entrada de 10 unidades con costo 1,018 (101.82 c/u)
    -- Saldo Bodega 1 esperado: 1,110 unidades, costo 113,018, costo unit 101.82
    -- Saldo Bodega 2 esperado: 20 unidades, costo 2,618, costo unit 130.90
    INSERT INTO inm_documento (
        tipo_de_documento_id, prefijo, numero_documento, fecha,
        anulado, activo, estado_edicion,
        tot_descuento, tot_valor_iva, tot_valor_inc, tot_valor_ibua, tot_valor_icui, tot_gran_total,
        usuario_id, created_at, updated_at
    ) VALUES (
        v_tipo_traslado_id, 'TEST', 1, DATE '2024-01-07',
        FALSE, TRUE, 0,
        0, 0, 0, 0, 0, 0,
        v_usuario_id, NOW(), NOW()
    ) RETURNING id INTO v_documento_id;
    
    INSERT INTO inm_documento_item (
        documento_id, numero_item, bodega_id, bodega_destino_id, producto_id,
        cantidad, costo_unitario, costo_total,
        precio_unitario, precio_total, activo,
        traslado_costo_unitario, traslado_costo_total,
        tot_valor_total, tot_base, tot_valor_iva,
        tot_base_inc, tot_valor_inc, tot_descuento, tot_gran_total,
        created_at, updated_at
    ) VALUES (
        v_documento_id, 1, v_bodega_1_id, v_bodega_2_id, v_producto_id,
        10, 101.82, 1018.20,
        0, 0, TRUE,
        101.82, 1018.20,
        0, 0, 0,
        0, 0, 0, 0,
        NOW(), NOW()
    );
    
    -- Movimiento 7: Traslado desde Bodega 1 a Bodega 2 - 15 unidades
    -- Bodega 1: Salida de 15 unidades
    -- Bodega 2: Entrada de 15 unidades
    INSERT INTO inm_documento (
        tipo_de_documento_id, prefijo, numero_documento, fecha,
        anulado, activo, estado_edicion,
        tot_descuento, tot_valor_iva, tot_valor_inc, tot_valor_ibua, tot_valor_icui, tot_gran_total,
        usuario_id, created_at, updated_at
    ) VALUES (
        v_tipo_traslado_id, 'TEST', 2, DATE '2024-01-08',
        FALSE, TRUE, 0,
        0, 0, 0, 0, 0, 0,
        v_usuario_id, NOW(), NOW()
    ) RETURNING id INTO v_documento_id;
    
    INSERT INTO inm_documento_item (
        documento_id, numero_item, bodega_id, bodega_destino_id, producto_id,
        cantidad, costo_unitario, costo_total,
        precio_unitario, precio_total, activo,
        traslado_costo_unitario, traslado_costo_total,
        tot_valor_total, tot_base, tot_valor_iva,
        tot_base_inc, tot_valor_inc, tot_descuento, tot_gran_total,
        created_at, updated_at
    ) VALUES (
        v_documento_id, 1, v_bodega_1_id, v_bodega_2_id, v_producto_id,
        15, 121.21, 1818.15,
        0, 0, TRUE,
        121.21, 1818.15,
        0, 0, 0,
        0, 0, 0, 0,
        NOW(), NOW()
    );
    
    -- Movimiento 8: Salida Bodega 2 - 15 unidades
    -- Saldo esperado: 0 unidades, costo 0
    INSERT INTO inm_documento (
        tipo_de_documento_id, prefijo, numero_documento, fecha,
        anulado, activo, estado_edicion,
        tot_descuento, tot_valor_iva, tot_valor_inc, tot_valor_ibua, tot_valor_icui, tot_gran_total,
        usuario_id, created_at, updated_at
    ) VALUES (
        v_tipo_salida_id, 'TEST', 4, DATE '2024-01-09',
        FALSE, TRUE, 0,
        0, 0, 0, 0, 0, 0,
        v_usuario_id, NOW(), NOW()
    ) RETURNING id INTO v_documento_id;
    
    INSERT INTO inm_documento_item (
        documento_id, numero_item, bodega_id, producto_id,
        cantidad, costo_unitario, costo_total,
        precio_unitario, precio_total, activo,
        traslado_costo_unitario, traslado_costo_total,
        tot_valor_total, tot_base, tot_valor_iva,
        tot_base_inc, tot_valor_inc, tot_descuento, tot_gran_total,
        created_at, updated_at
    ) VALUES (
        v_documento_id, 1, v_bodega_2_id, v_producto_id,
        15, 121.21, 1818.15,
        0, 0, TRUE,
        0, 0,
        0, 0, 0,
        0, 0, 0, 0,
        NOW(), NOW()
    );
    
    RAISE NOTICE '========================================';
    RAISE NOTICE 'MOVIMIENTOS CREADOS EXITOSAMENTE';
    RAISE NOTICE '========================================';
    
    -- ============================================================================
    -- 5. EJECUTAR VERIFICACIÓN
    -- ============================================================================
    
    RAISE NOTICE '========================================';
    RAISE NOTICE 'CORROMPIENDO SALDOS INTENCIONALMENTE...';
    RAISE NOTICE '========================================';
    
    -- Corromper saldos para probar la detección de inconsistencias
    -- Bodega 1: Cambiar saldo de 995 a 1000 (diferencia de 5 unidades)
    UPDATE ine_saldo_producto 
    SET saldo_total = 1000.00,
        costo_total = 102000.00  -- También cambiar el costo
    WHERE anio = v_anio
      AND mes = v_mes
      AND bodega_id = v_bodega_1_id
      AND producto_id = v_producto_id;
    RAISE NOTICE 'Bodega 1: Saldo corrompido a 1000 (debería ser 995)';
    
    -- Bodega 2: Cambiar saldo de 20 a 15 (diferencia de 5 unidades)
    UPDATE ine_saldo_producto 
    SET saldo_total = 15.00,
        costo_total = 2000.00  -- También cambiar el costo
    WHERE anio = v_anio
      AND mes = v_mes
      AND bodega_id = v_bodega_2_id
      AND producto_id = v_producto_id;
    RAISE NOTICE 'Bodega 2: Saldo corrompido a 15 (debería ser 20)';
    
    RAISE NOTICE '';
    RAISE NOTICE '========================================';
    RAISE NOTICE 'EJECUTANDO VERIFICACIÓN (MODO: Verificar)';
    RAISE NOTICE '========================================';
    
    -- Ejecutar verificación en modo "Verificar" (solo detecta, no corrige)
    PERFORM fn_verificar_organizar_saldos(
        v_anio,
        v_mes,
        ARRAY[v_bodega_1_id, v_bodega_2_id]::BIGINT[],
        v_producto_id,
        'Verificar',
        SUBSTRING(v_identificador FROM 1 FOR 8) || '-V',
        v_usuario_id
    );
    
    RAISE NOTICE 'Verificación (solo detectar) completada';
    RAISE NOTICE 'Identificador: %', SUBSTRING(v_identificador FROM 1 FOR 8) || '-V';
    RAISE NOTICE '';
    
    RAISE NOTICE '========================================';
    RAISE NOTICE 'EJECUTANDO VERIFICACIÓN Y ORGANIZACIÓN';
    RAISE NOTICE '========================================';
    
    -- Ejecutar verificación en modo "Verificar y organizar" (detecta y corrige)
    PERFORM fn_verificar_organizar_saldos(
        v_anio,
        v_mes,
        ARRAY[v_bodega_1_id, v_bodega_2_id]::BIGINT[],
        v_producto_id,
        'Verificar y organizar',
        SUBSTRING(v_identificador FROM 1 FOR 8) || '-O',
        v_usuario_id
    );
    
    RAISE NOTICE 'Verificación y organización completada';
    RAISE NOTICE 'Identificador: %', SUBSTRING(v_identificador FROM 1 FOR 8) || '-O';
    RAISE NOTICE 'Los saldos deberían estar corregidos ahora';
    
END $$;

-- ============================================================================
-- 6. CONSULTAR RESULTADOS
-- ============================================================================

-- Mostrar saldos actuales
SELECT 
    sp.anio,
    sp.mes,
    b.prefijo AS bodega_prefijo,
    b.descripcion AS bodega_desc,
    p.codigo AS producto_codigo,
    sp.saldo_total,
    sp.costo_total,
    CASE 
        WHEN sp.saldo_total <> 0 THEN sp.costo_total / sp.saldo_total 
        ELSE 0 
    END AS costo_unitario_calculado,
    sp.ultimo_costo
FROM ine_saldo_producto sp
JOIN inp_bodega b ON b.id = sp.bodega_id
JOIN inp_producto p ON p.id = sp.producto_id
WHERE p.codigo = 'PROD-TEST-VERIF'
  AND sp.anio = 2024
  AND sp.mes = 1
ORDER BY b.prefijo;

-- Mostrar resultados de verificación
SELECT 
    tsv.anio,
    tsv.mes,
    b.descripcion AS bodega,
    p.descripcion AS producto,
    tsv.saldo_sistema,
    tsv.saldo_calculado,
    tsv.saldo_ajuste,
    tsv.costo_sistema,
    tsv.costo_calculado,
    tsv.costo_ajuste,
    CASE 
        WHEN ABS(tsv.saldo_ajuste) <= 0.000001 AND ABS(tsv.costo_ajuste) <= 0.000001 
        THEN 'CORRECTO' 
        ELSE 'INCONSISTENCIA' 
    END AS estado
FROM tmp_saldo_verificacion tsv
JOIN inp_bodega b ON b.id = tsv.bodega_id
JOIN inp_producto p ON p.id = tsv.producto_id
WHERE p.codigo = 'PROD-TEST-VERIF'
  AND tsv.anio = 2024
  AND tsv.mes = 1
ORDER BY tsv.created_at DESC
LIMIT 20;

