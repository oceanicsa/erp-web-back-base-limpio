-- -----------------------------------------------------------------------------
-- Procedimiento de mantenimiento de saldos de inventario
-- Mantiene la tabla ine_saldo_producto en sincronía con inm_documento_item
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION public.fn_parse_boolean_config(p_value TEXT, p_default BOOLEAN)
RETURNS BOOLEAN
LANGUAGE plpgsql
AS $$
DECLARE
    v_value TEXT;
BEGIN
    IF p_value IS NULL THEN
        RETURN p_default;
    END IF;

    v_value := lower(trim(p_value));

    IF v_value IN ('true', 't', '1', 'si', 'sí', 'y', 'yes') THEN
        RETURN TRUE;
    ELSIF v_value IN ('false', 'f', '0', 'no', 'n') THEN
        RETURN FALSE;
    ELSE
        RETURN p_default;
    END IF;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_log_saldos_inv(
    p_accion TEXT,
    p_documento_item_id BIGINT,
    p_documento_id BIGINT,
    p_producto_id BIGINT,
    p_bodega_id BIGINT,
    p_bodega_destino_id BIGINT,
    p_delta_cantidad NUMERIC,
    p_delta_costo NUMERIC,
    p_contexto TEXT,
    p_saldo_final NUMERIC,
    p_costo_final NUMERIC,
    p_mensaje TEXT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
    -- Insertar en la tabla específica de logs de saldos (más compacta y dinámica)
    -- Manejo de excepciones para evitar que errores de logging rompan el trigger principal
    BEGIN
        -- Verificar que los IDs existan antes de insertar (para evitar errores de foreign key)
        -- Solo insertar si al menos el documento_id existe (los demás pueden ser NULL)
        IF p_documento_id IS NOT NULL AND EXISTS (SELECT 1 FROM inm_documento WHERE id = p_documento_id) THEN
            INSERT INTO ine_saldo_producto_log (
                documento_item_id,
                documento_id,
                producto_id,
                bodega_id,
                bodega_destino_id,
                accion,
                contexto,
                delta_cantidad,
                delta_costo,
                saldo_final,
                costo_final,
                mensaje,
                timestamp
            )
            VALUES (
                NULLIF(p_documento_item_id, 0),  -- NULL si es 0
                p_documento_id,
                NULLIF(p_producto_id, 0),  -- NULL si es 0
                NULLIF(p_bodega_id, 0),  -- NULL si es 0
                NULLIF(p_bodega_destino_id, 0),  -- NULL si es 0 o NULL
                p_accion,
                COALESCE(p_contexto, ''),
                p_delta_cantidad,
                p_delta_costo,
                p_saldo_final,
                p_costo_final,
                COALESCE(p_mensaje, 'Actualización de saldos de inventario'),
                NOW()
            );
        ELSE
            -- Si el documento no existe, registrar un warning pero no fallar
            RAISE WARNING 'No se pudo insertar log: documento_id % no existe', p_documento_id;
        END IF;
    EXCEPTION
        WHEN OTHERS THEN
            -- Si hay un error al insertar el log, registrarlo pero no fallar el trigger
            -- Esto evita que problemas con la tabla de logs rompan el proceso de saldos
            RAISE WARNING 'Error al insertar log de saldos: % - % (documento_id: %, item_id: %)', 
                SQLSTATE, SQLERRM, p_documento_id, p_documento_item_id;
    END;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_obtener_config_saldos()
RETURNS TABLE(
    maneja_existencia_negativa BOOLEAN,
    maneja_costo_negativo BOOLEAN
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_ex_neg_booleano BOOLEAN;
    v_ex_neg_texto TEXT;
    v_costo_neg_booleano BOOLEAN;
    v_costo_neg_texto TEXT;
BEGIN
    -- Leer configuración de existencia negativa: primero intentar valor_booleano, luego valor_texto
    SELECT valor_booleano, valor_texto
    INTO v_ex_neg_booleano, v_ex_neg_texto
    FROM configuracion
    WHERE configuracion = 'empresa_saldos_inv_maneja_existencia_negativa'
    LIMIT 1;

    -- Leer configuración de costo negativo: primero intentar valor_booleano, luego valor_texto
    SELECT valor_booleano, valor_texto
    INTO v_costo_neg_booleano, v_costo_neg_texto
    FROM configuracion
    WHERE configuracion = 'empresa_saldos_inv_maneja_costo_negativo'
    LIMIT 1;

    -- Priorizar valor_booleano, si es NULL usar valor_texto, si ambos son NULL usar default TRUE
    IF v_ex_neg_booleano IS NOT NULL THEN
        maneja_existencia_negativa := v_ex_neg_booleano;
    ELSIF v_ex_neg_texto IS NOT NULL THEN
        maneja_existencia_negativa := fn_parse_boolean_config(v_ex_neg_texto, TRUE);
    ELSE
        maneja_existencia_negativa := TRUE; -- Default
    END IF;

    IF v_costo_neg_booleano IS NOT NULL THEN
        maneja_costo_negativo := v_costo_neg_booleano;
    ELSIF v_costo_neg_texto IS NOT NULL THEN
        maneja_costo_negativo := fn_parse_boolean_config(v_costo_neg_texto, TRUE);
    ELSE
        maneja_costo_negativo := TRUE; -- Default
    END IF;

    -- RETURN NEXT emite una fila en el resultado de la función TABLE
    RETURN NEXT;
    -- RETURN finaliza la función (aunque técnicamente redundante, es buena práctica)
    RETURN;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_periodo_anterior(
    p_anio INTEGER,
    p_mes INTEGER
)
RETURNS TABLE(
    anio SMALLINT,
    mes SMALLINT
)
LANGUAGE plpgsql
AS $$
BEGIN
    IF p_mes = 1 THEN
        anio := p_anio - 1;
        mes := 12;
    ELSE
        anio := p_anio;
        mes := p_mes - 1;
    END IF;
    RETURN NEXT;
    RETURN;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_ensure_saldo_producto_row(
    p_anio INTEGER,
    p_mes INTEGER,
    p_bodega_id BIGINT,
    p_producto_id BIGINT
)
RETURNS BIGINT
LANGUAGE plpgsql
AS $$
DECLARE
    v_row_id BIGINT;
    v_prev_saldo NUMERIC(21, 6) := 0;
    v_prev_costo NUMERIC(21, 6) := 0;
    v_prev_ultimo NUMERIC(21, 6) := 0;
BEGIN
    -- Intentar obtener el ID del registro existente (con bloqueo para evitar race conditions)
    -- FOR UPDATE bloquea la fila hasta el final de la transacción, previniendo actualizaciones simultáneas
    SELECT id
    INTO v_row_id
    FROM ine_saldo_producto
    WHERE anio = p_anio
      AND mes = p_mes
      AND bodega_id = p_bodega_id
      AND producto_id = p_producto_id
    FOR UPDATE;

    IF FOUND THEN
        -- Registro existe: solo corregir NULLs si los hay (optimización: evita escrituras innecesarias)
        UPDATE ine_saldo_producto
        SET saldo_total = COALESCE(saldo_total, 0),
            costo_total = COALESCE(costo_total, 0),
            ultimo_costo = COALESCE(ultimo_costo, 0),
            updated_at = CASE 
                WHEN saldo_total IS NULL OR costo_total IS NULL OR ultimo_costo IS NULL 
                THEN NOW() 
                ELSE updated_at 
            END
        WHERE id = v_row_id
          AND (saldo_total IS NULL OR costo_total IS NULL OR ultimo_costo IS NULL);
        RETURN v_row_id;
    END IF;

    -- Registro no existe: buscar el saldo inmediatamente anterior para copiar valores base
    SELECT COALESCE(saldo_total, 0),
           COALESCE(costo_total, 0),
           COALESCE(ultimo_costo, 0)
    INTO v_prev_saldo,
         v_prev_costo,
         v_prev_ultimo
    FROM ine_saldo_producto
    WHERE bodega_id = p_bodega_id
      AND producto_id = p_producto_id
      AND anio = (SELECT anio FROM fn_periodo_anterior(p_anio, p_mes))
      AND mes = (SELECT mes FROM fn_periodo_anterior(p_anio, p_mes));

    -- Insertar nuevo registro con valores del período anterior (o ceros si no hay período anterior)
    INSERT INTO ine_saldo_producto (
        anio,
        mes,
        bodega_id,
        producto_id,
        saldo_total,
        costo_total,
        ultimo_costo,
        activo,
        created_at,
        updated_at
    )
    VALUES (
        p_anio,
        p_mes,
        p_bodega_id,
        p_producto_id,
        COALESCE(v_prev_saldo, 0),
        COALESCE(v_prev_costo, 0),
        COALESCE(v_prev_ultimo, 0),
        TRUE,
        NOW(),
        NOW()
    )
    RETURNING id INTO v_row_id;

    RETURN v_row_id;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_aplicar_movimiento_saldo(
    p_item RECORD,
    p_documento RECORD,
    p_configs RECORD,
    p_bodega_id BIGINT,
    p_es_entrada BOOLEAN,
    p_es_salida BOOLEAN,
    p_actualiza_ultimo_costo BOOLEAN,
    p_accion TEXT,
    p_contexto TEXT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_anio SMALLINT;
    v_mes SMALLINT;
    v_signo INTEGER;
    v_delta_cantidad NUMERIC(21, 6);
    v_delta_costo NUMERIC(21, 6);
    v_row_id BIGINT;
    v_saldo_antes NUMERIC(21, 6);
    v_costo_antes NUMERIC(21, 6);
    v_saldo_despues NUMERIC(21, 6);
    v_costo_despues NUMERIC(21, 6);
    v_costo_unitario NUMERIC(21, 6);
    v_mensaje TEXT;
    -- ToDo: Se debe agregar el array de ids actualizados para luego verificar los saldos posteriores
    -- v_ids_actualizados BIGINT[];
BEGIN
    IF p_item.cantidad = 0 THEN
        RETURN;
    END IF;

    -- Calcular año y mes desde fecha si no están disponibles
    IF p_documento.anio IS NOT NULL AND p_documento.mes IS NOT NULL THEN
        v_anio := p_documento.anio::SMALLINT;
        v_mes := p_documento.mes::SMALLINT;
    ELSE
    v_anio := EXTRACT(YEAR FROM p_documento.fecha)::SMALLINT;
    v_mes := EXTRACT(MONTH FROM p_documento.fecha)::SMALLINT;
    END IF;

    -- Usar variables booleanas en lugar de comparar naturaleza directamente
    IF p_es_entrada THEN
        v_signo := 1;
    ELSIF p_es_salida THEN
        v_signo := -1;
    ELSE
        RAISE EXCEPTION 'Naturaleza de documento no soportada: %', p_documento.naturaleza
            USING ERRCODE = 'P0001';
    END IF;

    v_delta_cantidad := p_item.cantidad * v_signo;

    -- Calcular costo unitario según reglas.
    -- Si toma_costo_promedio = FALSE: usar el costo_unitario del item directamente
    -- Si toma_costo_promedio = TRUE:
    --   - Para ENTRADAS: usar el costo_unitario del item (costo de compra/ingreso)
    --   - Para SALIDAS: usar el costo promedio actual del saldo
    IF NOT p_documento.toma_costo_promedio AND p_item.costo_unitario > 0 THEN
        v_costo_unitario := p_item.costo_unitario;
    ELSIF p_es_entrada AND p_item.costo_unitario > 0 THEN
        -- Para entradas que afectan costo, usar el costo del item (costo de compra)
        v_costo_unitario := p_item.costo_unitario;
    ELSE
        -- Para salidas o cuando no hay costo en el item, usar el costo promedio del saldo
        SELECT COALESCE(costo_total / NULLIF(saldo_total, 0), 0)
        INTO v_costo_unitario
        FROM ine_saldo_producto
        WHERE anio = v_anio
          AND mes = v_mes
          AND bodega_id = p_bodega_id
          AND producto_id = p_item.producto_id;

        -- Si no hay saldo, intentar con el costo último del producto
        IF v_costo_unitario = 0 THEN
            SELECT COALESCE(costo_ultimo, 0)
            INTO v_costo_unitario
            FROM inp_producto
            WHERE id = p_item.producto_id;
        END IF;

        -- Si aún es 0, usar el costo del item como último recurso
        IF v_costo_unitario = 0 THEN
            v_costo_unitario := p_item.costo_unitario;
        END IF;
    END IF;

    v_delta_costo := COALESCE(v_delta_cantidad, 0) * COALESCE(v_costo_unitario, 0);

    v_row_id := fn_ensure_saldo_producto_row(
        v_anio,
        v_mes,
        p_bodega_id,
        p_item.producto_id
    );

    SELECT COALESCE(saldo_total, 0), COALESCE(costo_total, 0)
    INTO v_saldo_antes, v_costo_antes
    FROM ine_saldo_producto
    WHERE id = v_row_id
    FOR UPDATE;

    -- Actualizar el saldo del período en proceso (el período de la fecha del documento)
    -- Usar RETURNING para obtener los valores finales directamente, evitando consulta adicional
    UPDATE ine_saldo_producto
    SET saldo_total = COALESCE(saldo_total, 0) + COALESCE(v_delta_cantidad, 0),
        costo_total = COALESCE(costo_total, 0) + COALESCE(v_delta_costo, 0),
        ultimo_costo = CASE
            WHEN p_actualiza_ultimo_costo THEN GREATEST(COALESCE(v_costo_unitario, 0), 0)
            ELSE COALESCE(ultimo_costo, 0)
        END,
        updated_at = NOW()
    WHERE id = v_row_id
    RETURNING saldo_total, costo_total INTO v_saldo_despues, v_costo_despues;

    IF v_saldo_despues = 0 THEN
        UPDATE ine_saldo_producto
        SET costo_total = 0,
            updated_at = NOW()
        WHERE id = v_row_id;
        v_costo_despues := 0;
    END IF;
    
    -- Ajuste para valores pequeños
    -- Nota: No se requiere FOR UPDATE aquí porque el registro ya está bloqueado desde el SELECT anterior
    -- y estamos en la misma transacción
    IF v_costo_despues BETWEEN -0.999999 AND 0.999999
       AND v_costo_despues <> 0
       AND v_saldo_despues <> 0
       AND SIGN(v_costo_despues) <> SIGN(v_saldo_despues) THEN
        UPDATE ine_saldo_producto
        SET costo_total = -1 * costo_total,
            updated_at = NOW()
        WHERE id = v_row_id;

        v_costo_despues := -1 * v_costo_despues;
    END IF;
    
    -- Actualizar los saldos de todos los períodos posteriores (cascada)
    -- Esto asegura que los saldos acumulados se mantengan correctos
    UPDATE ine_saldo_producto
    SET saldo_total = COALESCE(saldo_total, 0) + COALESCE(v_delta_cantidad, 0),
        costo_total = COALESCE(costo_total, 0) + COALESCE(v_delta_costo, 0),
        updated_at = NOW()
    WHERE bodega_id = p_bodega_id
      AND producto_id = p_item.producto_id
      AND (anio > v_anio OR (anio = v_anio AND mes > v_mes));

    --ToDo: Se deben verificar los saldos posteriores actualizados para que en caso de:
    -- * Actualizar costo a 0 si saldo es 0
    -- * Actualizar costo a 0 si costo es negativo
    -- * Actualizar costo a 0 si costo esta entre -0.999999 y 0.999999
    -- WITH updated_rows AS (
    --     UPDATE ine_saldo_producto
    --     SET saldo_total = COALESCE(saldo_total, 0) + COALESCE(v_delta_cantidad, 0),
    --         costo_total = COALESCE(costo_total, 0) + COALESCE(v_delta_costo, 0),
    --         updated_at = NOW()
    --     WHERE bodega_id = p_bodega_id
    --       AND producto_id = p_item.producto_id
    --       AND (anio > v_anio OR (anio = v_anio AND mes > v_mes))
    --     RETURNING id
    -- )
    -- SELECT COALESCE(array_agg(id), ARRAY[]::BIGINT[]) INTO v_ids_actualizados
    -- FROM updated_rows;



    IF NOT p_configs.maneja_existencia_negativa AND v_saldo_despues < 0 THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = format(
                'No se permite saldo negativo. La configuración del sistema no permite existencias negativas|%s|%s|%s|%s',
                p_item.id,
                p_documento.documento_id,
                p_bodega_id,
                p_item.producto_id
            );
    END IF;

    IF NOT p_configs.maneja_costo_negativo AND v_costo_despues < 0 THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = format(
                'No se permite costo negativo. La configuración del sistema no permite costos negativos|%s|%s|%s|%s',
                p_item.id,
                p_documento.documento_id,
                p_bodega_id,
                p_item.producto_id
            );
    END IF;

    v_mensaje := format(
        '%s %s saldo: Δcant=%s Δcosto=%s (saldo=%s, costo=%s) %s',
        p_contexto,
        p_accion,
        v_delta_cantidad,
        v_delta_costo,
        v_saldo_despues,
        v_costo_despues,
        CASE WHEN p_actualiza_ultimo_costo THEN '(actualiza último costo)' ELSE '' END
    );

    PERFORM fn_log_saldos_inv(
        p_accion,
        p_item.id,
        p_documento.documento_id,
        p_item.producto_id,
        p_bodega_id,
        NULL,  -- bodega_destino_id (solo para traslados)
        v_delta_cantidad,
        v_delta_costo,
        p_contexto,
        v_saldo_despues,
        v_costo_despues,
        v_mensaje
    );

    RETURN;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_aplicar_movimiento_traslado(
    p_item RECORD,
    p_documento RECORD,
    p_configs RECORD,
    p_accion TEXT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
    -- Traslado desde bodega origen (salida)
    PERFORM fn_aplicar_movimiento_saldo(
        p_item,
        p_documento,
        p_configs,
        p_item.bodega_id,
        FALSE,  -- es_entrada
        TRUE,   -- es_salida
        FALSE,  -- actualiza_ultimo_costo
        p_accion,
        'Traslado-origen'
    );

    -- Traslado hacia bodega destino (entrada)
    PERFORM fn_aplicar_movimiento_saldo(
        p_item,
        p_documento,
        p_configs,
        p_item.bodega_destino_id,
        TRUE,   -- es_entrada
        FALSE,  -- es_salida
        TRUE,   -- actualiza_ultimo_costo
        p_accion,
        'Traslado-destino'
    );
END;
$$;


CREATE OR REPLACE FUNCTION public.trg_inm_documento_item_saldos()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_configs RECORD;
    v_documento RECORD;
    v_producto RECORD;
    v_bodega RECORD;
    v_bodega_destino RECORD;
    v_nuevo RECORD;
    v_viejo RECORD;
    v_viejo_reverso RECORD;  -- Record temporal para reversos (con cantidad negativa)
    v_cambio_relevante BOOLEAN;
    v_accion TEXT;
    -- Variables de legibilidad para simplificar comparaciones
    -- TG_OP: Variable especial de PostgreSQL que contiene la operación del trigger ('INSERT', 'UPDATE', 'DELETE')
    -- NEW: Variable especial que contiene la nueva fila (disponible en INSERT y UPDATE)
    -- OLD: Variable especial que contiene la fila antigua (disponible en UPDATE y DELETE)
    is_insert BOOLEAN;
    is_update BOOLEAN;
    is_delete BOOLEAN;
    v_documento_id BIGINT;
    es_traslado BOOLEAN;
    es_entrada BOOLEAN;
    es_salida BOOLEAN;
BEGIN
    -- Determinar el tipo de operación para mejorar legibilidad
    is_insert := (TG_OP = 'INSERT');
    is_update := (TG_OP = 'UPDATE');
    is_delete := (TG_OP = 'DELETE');

    IF is_insert THEN
        v_nuevo := NEW;
        v_accion := 'ADICIONAR';
    ELSIF is_update THEN
        v_nuevo := NEW;
        v_viejo := OLD;
        v_accion := 'MODIFICAR';
    ELSIF is_delete THEN
        v_viejo := OLD;
        v_accion := 'ELIMINAR';
    ELSE
        RETURN NULL;
    END IF;

    -- Simplificar: obtener el documento_id una sola vez
    IF is_insert OR is_update THEN
        v_documento_id := v_nuevo.documento_id;
    ELSE
        v_documento_id := v_viejo.documento_id;
    END IF;

    -- Realizar una sola consulta para obtener el documento (evita duplicación)
    SELECT d.id   AS documento_id,
           d.fecha,
           d.anio,
           d.mes,
           d.anulado,
           td.naturaleza,
           td.afecta_inventario,
           td.requiere_cantidad,
           td.toma_costo_promedio
    INTO v_documento
    FROM inm_documento d
    JOIN inp_tipo_documento td ON td.id = d.tipo_de_documento_id
    WHERE d.id = v_documento_id;

    IF v_documento.anulado THEN
        RETURN CASE WHEN is_delete THEN OLD ELSE NEW END;
    END IF;

    IF NOT v_documento.afecta_inventario THEN
        RETURN CASE WHEN is_delete THEN OLD ELSE NEW END;
    END IF;

    IF NOT v_documento.requiere_cantidad THEN
        RETURN CASE WHEN is_delete THEN OLD ELSE NEW END;
    END IF;

    -- Variables de legibilidad para el tipo de documento
    es_traslado := (v_documento.naturaleza = 'T');
    es_entrada := (v_documento.naturaleza = 'E');
    es_salida := (v_documento.naturaleza = 'S');

    -- Validar producto y bodega antes de obtener configuraciones (optimización)
    IF is_insert OR is_update THEN
        SELECT maneja_existencias, activo
        INTO v_producto
        FROM inp_producto
        WHERE id = v_nuevo.producto_id;

        IF NOT v_producto.maneja_existencias OR NOT v_producto.activo THEN
            RETURN NEW;
        END IF;

        SELECT maneja_existencias, activo
        INTO v_bodega
        FROM inp_bodega
        WHERE id = v_nuevo.bodega_id;

        IF NOT v_bodega.maneja_existencias OR NOT v_bodega.activo THEN
            RETURN NEW;
        END IF;

        IF es_traslado THEN
            SELECT maneja_existencias, activo
            INTO v_bodega_destino
            FROM inp_bodega
            WHERE id = v_nuevo.bodega_destino_id;

            IF v_bodega_destino.maneja_existencias IS DISTINCT FROM TRUE
               OR v_bodega_destino.activo IS DISTINCT FROM TRUE THEN
                RETURN NEW;
            END IF;
        END IF;
    END IF;

    -- Obtener configuraciones después de validar producto y bodega (optimización)
    -- Solo se obtienen si pasaron todas las validaciones anteriores
    SELECT *
    INTO v_configs
    FROM fn_obtener_config_saldos();

    IF is_insert THEN
        IF es_traslado THEN
            PERFORM fn_aplicar_movimiento_traslado(
                v_nuevo,
                v_documento,
                v_configs,
                v_accion
            );
        ELSE
            PERFORM fn_aplicar_movimiento_saldo(
                v_nuevo,
                v_documento,
                v_configs,
                v_nuevo.bodega_id,
                es_entrada,
                es_salida,
                es_entrada,
                v_accion,
                'Insert'
            );
        END IF;
        RETURN NEW;
    ELSIF is_delete THEN
        SELECT maneja_existencias, activo
        INTO v_producto
        FROM inp_producto
        WHERE id = v_viejo.producto_id;

        IF NOT v_producto.maneja_existencias OR NOT v_producto.activo THEN
            RETURN OLD;
        END IF;

        SELECT maneja_existencias, activo
        INTO v_bodega
        FROM inp_bodega
        WHERE id = v_viejo.bodega_id;

        IF NOT v_bodega.maneja_existencias OR NOT v_bodega.activo THEN
            RETURN OLD;
        END IF;

        IF es_traslado THEN
            SELECT maneja_existencias, activo
            INTO v_bodega_destino
            FROM inp_bodega
            WHERE id = v_viejo.bodega_destino_id;

            IF v_bodega_destino.maneja_existencias IS DISTINCT FROM TRUE
               OR v_bodega_destino.activo IS DISTINCT FROM TRUE THEN
                RETURN OLD;
            END IF;

            -- Crear record temporal con cantidad negativa para revertir el movimiento
            v_viejo_reverso := v_viejo;
            v_viejo_reverso.cantidad := v_viejo.cantidad * -1;
            PERFORM fn_aplicar_movimiento_traslado(
                v_viejo_reverso,
                v_documento,
                v_configs,
                v_accion
            );
        ELSE
            -- Revertir invirtiendo la naturaleza (E↔S) con cantidad positiva.
            -- No negar cantidad aquí: cantidad negativa + flags invertidos anulan el reverso.
            PERFORM fn_aplicar_movimiento_saldo(
                v_viejo,
                v_documento,
                v_configs,
                v_viejo.bodega_id,
                es_salida,  -- Al revertir, entrada se convierte en salida y viceversa
                es_entrada, -- Al revertir, salida se convierte en entrada
                FALSE,
                v_accion,
                'Delete'
            );
        END IF;
        RETURN OLD;
    ELSE
        -- UPDATE
        v_cambio_relevante := (
            COALESCE(v_viejo.producto_id, 0) <> COALESCE(v_nuevo.producto_id, 0)
            OR COALESCE(v_viejo.bodega_id, 0) <> COALESCE(v_nuevo.bodega_id, 0)
            OR COALESCE(v_viejo.bodega_destino_id, 0) <> COALESCE(v_nuevo.bodega_destino_id, 0)
            OR COALESCE(v_viejo.cantidad, 0) <> COALESCE(v_nuevo.cantidad, 0)
            OR COALESCE(v_viejo.costo_unitario, 0) <> COALESCE(v_nuevo.costo_unitario, 0)
        );

        IF NOT v_cambio_relevante THEN
            RETURN NEW;
        END IF;

        -- Revertir estado anterior
        IF es_traslado THEN
            -- Crear record temporal con cantidad negativa para revertir el movimiento anterior
            v_viejo_reverso := v_viejo;
            v_viejo_reverso.cantidad := v_viejo.cantidad * -1;
            PERFORM fn_aplicar_movimiento_traslado(
                v_viejo_reverso,
                v_documento,
                v_configs,
                'REVERSO_MODIFICACION'
            );

            PERFORM fn_aplicar_movimiento_traslado(
                v_nuevo,
                v_documento,
                v_configs,
                v_accion
            );
        ELSE
            -- Revertir invirtiendo la naturaleza (E↔S) con cantidad positiva.
            -- No negar cantidad: con flags invertidos, (-qty) produce delta positivo erróneo.
            PERFORM fn_aplicar_movimiento_saldo(
                v_viejo,
                v_documento,
                v_configs,
                v_viejo.bodega_id,
                es_salida,  -- Al revertir, entrada se convierte en salida y viceversa
                es_entrada, -- Al revertir, salida se convierte en entrada
                FALSE,
                'REVERSO_MODIFICACION',
                'Update-old'
            );

            PERFORM fn_aplicar_movimiento_saldo(
                v_nuevo,
                v_documento,
                v_configs,
                v_nuevo.bodega_id,
                es_entrada,
                es_salida,
                es_entrada,
                v_accion,
                'Update-new'
            );
        END IF;

        RETURN NEW;
    END IF;
END;
$$;


DROP TRIGGER IF EXISTS trg_inm_documento_item_saldos ON inm_documento_item;

CREATE TRIGGER trg_inm_documento_item_saldos
AFTER INSERT OR UPDATE OR DELETE
ON inm_documento_item
FOR EACH ROW
EXECUTE FUNCTION public.trg_inm_documento_item_saldos();