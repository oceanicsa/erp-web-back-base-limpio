-- -----------------------------------------------------------------------------
-- Procedimiento de VERIFICACIÓN de saldos de inventario
-- Verifica que los saldos calculados en ine_saldo_producto sean correctos
-- comparándolos con los movimientos reales en inm_documento_item
-- -----------------------------------------------------------------------------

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


-- -----------------------------------------------------------------------------
-- Función: fn_es_periodo_posterior
-- Descripción: Determina si un período es posterior a otro
-- Parámetros:
--   p_anio_periodo: Año del período a evaluar
--   p_mes_periodo: Mes del período a evaluar
--   p_anio_referencia: Año del período de referencia
--   p_mes_referencia: Mes del período de referencia
-- Retorna: TRUE si el período es posterior al de referencia, FALSE en caso contrario
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_es_periodo_posterior(
    p_anio_periodo SMALLINT,
    p_mes_periodo SMALLINT,
    p_anio_referencia INTEGER,
    p_mes_referencia INTEGER
)
RETURNS BOOLEAN
LANGUAGE SQL
IMMUTABLE
RETURNS NULL ON NULL INPUT
AS $$
    SELECT (p_anio_periodo > p_anio_referencia) 
        OR (p_anio_periodo = p_anio_referencia AND p_mes_periodo > p_mes_referencia);
$$;


-- -----------------------------------------------------------------------------
-- Funciones de constantes centralizadas para inventario
-- Estas funciones inmutables centralizan los valores constantes usados en todo el sistema
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.constantes_inv_tolerancia_cero() 
RETURNS NUMERIC(21, 6)
LANGUAGE SQL 
IMMUTABLE 
RETURNS NULL ON NULL INPUT 
AS $$ 
SELECT 0.000001::NUMERIC(21, 6); 
$$;

CREATE OR REPLACE FUNCTION public.constantes_inv_naturaleza_entrada() 
RETURNS CHAR(1)
LANGUAGE SQL 
IMMUTABLE 
RETURNS NULL ON NULL INPUT 
AS $$ 
SELECT 'E'::CHAR(1); 
$$;

CREATE OR REPLACE FUNCTION public.constantes_inv_naturaleza_salida() 
RETURNS CHAR(1)
LANGUAGE SQL 
IMMUTABLE 
RETURNS NULL ON NULL INPUT 
AS $$ 
SELECT 'S'::CHAR(1); 
$$;

CREATE OR REPLACE FUNCTION public.constantes_inv_naturaleza_traslado() 
RETURNS CHAR(1)
LANGUAGE SQL 
IMMUTABLE 
RETURNS NULL ON NULL INPUT 
AS $$ 
SELECT 'T'::CHAR(1); 
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_calcular_saldo_esperado
-- Descripción: Calcula el saldo esperado basado en los movimientos reales
--              del período, aplicando las mismas reglas que el trigger principal
-- Parámetros:
--   p_anio: Año del período a calcular
--   p_mes: Mes del período a calcular
--   p_bodega_id: ID de la bodega
--   p_producto_id: ID del producto
-- Retorna: Tabla con saldo_total_esperado, costo_total_esperado, ultimo_costo_esperado
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_calcular_saldo_esperado(
    p_anio INTEGER,
    p_mes INTEGER,
    p_bodega_id BIGINT,
    p_producto_id BIGINT
)
RETURNS TABLE (
    saldo_total_esperado NUMERIC(21, 6),
    costo_total_esperado NUMERIC(21, 6),
    ultimo_costo_esperado NUMERIC(21, 6)
)
LANGUAGE plpgsql
STABLE  -- Función estable: no modifica datos y retorna resultados consistentes
AS $$
DECLARE
    -- Constantes
    CONSTANT_TOLERANCIA_CERO NUMERIC(21, 6);
    CONSTANT_NATURALEZA_ENTRADA CHAR(1);
    CONSTANT_NATURALEZA_SALIDA CHAR(1);
    CONSTANT_NATURALEZA_TRASLADO CHAR(1);
    
    -- Variables de saldo anterior
    v_saldo_anterior NUMERIC(21, 6);
    v_costo_anterior NUMERIC(21, 6);
    v_ultimo_costo_anterior NUMERIC(21, 6);
    
    -- Variables acumuladas
    v_saldo_acumulado NUMERIC(21, 6);
    v_costo_acumulado NUMERIC(21, 6);
    v_ultimo_costo NUMERIC(21, 6);
    
    -- Variables de cálculo
    v_signo INTEGER;
    v_delta_cantidad NUMERIC(21, 6);
    v_delta_costo NUMERIC(21, 6);
    v_costo_unitario NUMERIC(21, 6);
    
    -- Record para iteración
    v_rec RECORD;
BEGIN
    -- Validación de parámetros de entrada
    IF p_anio IS NULL OR p_anio < 1900 OR p_anio > 3000 THEN
        RAISE EXCEPTION 'Parámetro p_anio inválido: % (debe estar entre 1900 y 3000)', p_anio;
    END IF;
    
    IF p_mes IS NULL OR p_mes < 1 OR p_mes > 12 THEN
        RAISE EXCEPTION 'Parámetro p_mes inválido: % (debe estar entre 1 y 12)', p_mes;
    END IF;
    
    IF p_bodega_id IS NULL OR p_bodega_id <= 0 THEN
        RAISE EXCEPTION 'Parámetro p_bodega_id inválido: % (debe ser mayor que 0)', p_bodega_id;
    END IF;
    
    IF p_producto_id IS NULL OR p_producto_id <= 0 THEN
        RAISE EXCEPTION 'Parámetro p_producto_id inválido: % (debe ser mayor que 0)', p_producto_id;
    END IF;
    
    -- Inicializar constantes
    CONSTANT_TOLERANCIA_CERO := constantes_inv_tolerancia_cero();
    CONSTANT_NATURALEZA_ENTRADA := constantes_inv_naturaleza_entrada();
    CONSTANT_NATURALEZA_SALIDA := constantes_inv_naturaleza_salida();
    CONSTANT_NATURALEZA_TRASLADO := constantes_inv_naturaleza_traslado();
    
    -- Obtener saldo del período anterior
    SELECT COALESCE(saldo_total, 0),
           COALESCE(costo_total, 0),
           COALESCE(ultimo_costo, 0)
    INTO v_saldo_anterior, v_costo_anterior, v_ultimo_costo_anterior
    FROM ine_saldo_producto sp
    WHERE sp.bodega_id = p_bodega_id
      AND sp.producto_id = p_producto_id
      AND (sp.anio, sp.mes) = (SELECT anio, mes FROM fn_periodo_anterior(p_anio, p_mes));

    -- Inicializar valores acumulados (si no hay saldo anterior, empezar en cero)
    v_saldo_acumulado := COALESCE(v_saldo_anterior, 0);
    v_costo_acumulado := COALESCE(v_costo_anterior, 0);
    v_ultimo_costo := COALESCE(v_ultimo_costo_anterior, 0);

    -- Calcular saldo esperado sumando todos los movimientos del período
    -- - Bodega origen: como SALIDA (naturaleza 'S')
    -- - Bodega destino: como ENTRADA (naturaleza 'E')
    FOR v_rec IN
        SELECT di.id,
               di.cantidad,
               di.costo_unitario,
               di.bodega_destino_id,
               d.fecha,
               di.created_at,
               td.naturaleza,
               td.toma_costo_promedio,
               d.anulado
        FROM inm_documento_item di
        JOIN inm_documento d ON d.id = di.documento_id
        JOIN inp_tipo_documento td ON td.id = d.tipo_de_documento_id
        WHERE d.anio = p_anio
          AND d.mes = p_mes
          AND di.producto_id = p_producto_id
          AND NOT d.anulado
          AND td.afecta_inventario
          AND (
                  di.bodega_id = p_bodega_id OR di.bodega_destino_id = p_bodega_id
          )
        -- Ordenar por: fecha documento + fecha hora creación mvto (según especificación)
        ORDER BY d.fecha, di.created_at, di.id
    LOOP
        -- Determinar signo según naturaleza
        -- Para traslados: bodega origen = salida (-1), bodega destino = entrada (+1)
        -- Usar comparaciones directas ya que estamos en un contexto de cálculo, no de trigger
        IF v_rec.naturaleza = CONSTANT_NATURALEZA_ENTRADA THEN
            v_signo := 1;  -- Entrada aumenta saldo
        ELSIF v_rec.naturaleza = CONSTANT_NATURALEZA_SALIDA THEN
            v_signo := -1;  -- Salida disminuye saldo
        ELSIF v_rec.naturaleza = CONSTANT_NATURALEZA_TRASLADO THEN
            -- Traslado: procesar igual que el trigger principal
            IF v_rec.bodega_destino_id = p_bodega_id THEN
                v_signo := 1;  -- Bodega destino: entrada
            ELSE
                v_signo := -1;  -- Bodega origen: salida
            END IF;
        ELSE
            CONTINUE;  -- Naturaleza no soportada
        END IF;

        -- Calcular delta de cantidad
        v_delta_cantidad := v_rec.cantidad * v_signo;

        -- Calcular costo unitario según reglas
        -- Si el saldo o costo ANTES de aplicar este movimiento es negativo, recalcular costo_total
        -- (según especificación: "Si saldo_total o costo_total antes de actualizar es negativo")
        IF v_saldo_acumulado < 0 OR v_costo_acumulado < 0 THEN
            -- Recalcular costo unitario según reglas del documento cuando hay negativos
            -- Si no toma_costo_promedio y tiene costo_unitario > 0 y cantidad > 0
            IF NOT v_rec.toma_costo_promedio AND v_rec.costo_unitario > 0 AND v_rec.cantidad > 0 THEN
                v_costo_unitario := v_rec.costo_unitario;
            ELSE
                -- Buscar el costo de la última compra o costo último en el producto
                SELECT COALESCE(costo_ultimo, 0)
                INTO v_costo_unitario
                FROM inp_producto
                WHERE id = p_producto_id;
                
                -- Si no se halla un costo, tomar como costo unitario la división del actual costo_total / saldo_total
                IF v_costo_unitario = 0 AND v_saldo_acumulado <> 0 THEN
                    v_costo_unitario := v_costo_acumulado / v_saldo_acumulado;
                END IF;
                
                -- Si aún no hay costo, usar el del item
                IF v_costo_unitario = 0 THEN
                    v_costo_unitario := v_rec.costo_unitario;
                END IF;
            END IF;
        ELSE
            -- Calcular costo unitario según reglas normales (igual que fn_aplicar_movimiento_saldo)
            -- Si toma_costo_promedio = FALSE (Afecta Costo=NO), usar costo unitario actual del saldo
            -- Si toma_costo_promedio = TRUE (Afecta Costo=SI), calcular según reglas (promedio o costo del item)
            IF NOT v_rec.toma_costo_promedio THEN
                -- Cuando NO toma costo promedio (Afecta Costo=NO), usar costo unitario actual del saldo
                -- Esto asegura que el costo unitario del saldo NO cambie
                IF v_saldo_acumulado <> 0 THEN
                    v_costo_unitario := v_costo_acumulado / v_saldo_acumulado;
                ELSE
                    -- Si no hay saldo acumulado, usar costo último del producto
                    SELECT COALESCE(costo_ultimo, 0)
                    INTO v_costo_unitario
                    FROM inp_producto
                    WHERE id = p_producto_id;
                    
                    -- Si no hay costo último, usar costo del item
                    IF v_costo_unitario = 0 THEN
                        v_costo_unitario := v_rec.costo_unitario;
                    END IF;
                END IF;
            ELSE
                -- Cuando toma costo promedio (Afecta Costo=SI), calcular según reglas
                IF v_rec.costo_unitario > 0 THEN
                    -- Si es entrada, usar costo del item para promediar
                    -- Si es salida, usar costo promedio actual del saldo
                    IF v_rec.naturaleza = CONSTANT_NATURALEZA_ENTRADA OR (v_rec.naturaleza = CONSTANT_NATURALEZA_TRASLADO AND v_rec.bodega_destino_id = p_bodega_id) THEN
                        -- Entrada: usar costo del item para calcular promedio ponderado
                        v_costo_unitario := v_rec.costo_unitario;
                    ELSE
                        -- Salida: usar costo promedio actual del saldo
                        IF v_saldo_acumulado <> 0 THEN
                            v_costo_unitario := v_costo_acumulado / v_saldo_acumulado;
                        ELSE
                            SELECT COALESCE(costo_ultimo, 0)
                            INTO v_costo_unitario
                            FROM inp_producto
                            WHERE id = p_producto_id;
                            
                            IF v_costo_unitario = 0 THEN
                                v_costo_unitario := v_rec.costo_unitario;
                            END IF;
                        END IF;
                    END IF;
                ELSE
                    -- Si no tiene costo_unitario, usar costo último o promedio actual
                    SELECT COALESCE(costo_ultimo, 0)
                    INTO v_costo_unitario
                    FROM inp_producto
                    WHERE id = p_producto_id;

                    IF v_costo_unitario = 0 THEN
                        IF v_saldo_acumulado <> 0 THEN
                            v_costo_unitario := v_costo_acumulado / v_saldo_acumulado;
                        ELSE
                            v_costo_unitario := v_rec.costo_unitario;
                        END IF;
                    END IF;
                END IF;
            END IF;
        END IF;
        
        -- Calcular delta de costo: cantidad * costo unitario determinado
        v_delta_costo := v_delta_cantidad * v_costo_unitario;

        -- Acumular saldos
        v_saldo_acumulado := v_saldo_acumulado + v_delta_cantidad;
        v_costo_acumulado := v_costo_acumulado + v_delta_costo;

        -- Actualizar último costo si es entrada o traslado a bodega destino
        -- (igual que en fn_aplicar_movimiento_traslado: actualiza_ultimo_costo=TRUE para destino)
        -- Nota: Usamos comparación directa de naturaleza porque estamos en contexto de cálculo
        IF v_rec.naturaleza = CONSTANT_NATURALEZA_ENTRADA OR (v_rec.naturaleza = CONSTANT_NATURALEZA_TRASLADO AND v_rec.bodega_destino_id = p_bodega_id) THEN
            v_ultimo_costo := v_costo_unitario;
        END IF;

        -- Si el saldo queda en cero, el costo también debe ser cero
        IF v_saldo_acumulado = 0 THEN
            v_costo_acumulado := 0;
        END IF;
        
        -- Ajuste para valores pequeños (según especificación)
        -- Si el costo es muy pequeño y los signos quedan cambiados:
        -- Cuando costo_total está entre -1 y 1 (sin incluirlos),
        -- y costo_total y saldo_total tienen signos diferentes:
        -- Invertir el signo de costo_total para que quede igual al de saldo_total
        IF v_costo_acumulado > -1 AND v_costo_acumulado < 1 AND v_costo_acumulado <> 0
           AND v_saldo_acumulado <> 0
           AND SIGN(v_costo_acumulado) <> SIGN(v_saldo_acumulado) THEN
            v_costo_acumulado := -1 * v_costo_acumulado;
        END IF;
    END LOOP;

    -- Retornar resultados
    RETURN QUERY SELECT
        v_saldo_acumulado,
        v_costo_acumulado,
        v_ultimo_costo;
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_verificar_saldo
-- Descripción: Verifica un saldo específico comparándolo con el esperado
--              calculado desde los movimientos reales
-- Parámetros:
--   p_saldo_id: ID del registro de saldo a verificar
-- Retorna: Tabla con resultado de verificación (es_correcto, mensaje, diferencias)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_verificar_saldo(
    p_saldo_id BIGINT
)
RETURNS TABLE (
    es_correcto BOOLEAN,
    mensaje TEXT,
    saldo_total_actual NUMERIC(21, 6),
    saldo_total_esperado NUMERIC(21, 6),
    costo_total_actual NUMERIC(21, 6),
    costo_total_esperado NUMERIC(21, 6),
    diferencia_saldo NUMERIC(21, 6),
    diferencia_costo NUMERIC(21, 6)
)
LANGUAGE plpgsql
STABLE  -- Función estable: no modifica datos
AS $$
DECLARE
    -- Constantes
    CONSTANT_TOLERANCIA NUMERIC(21, 6);  -- Tolerancia para errores de redondeo
    
    -- Records para datos
    v_saldo RECORD;
    v_esperado RECORD;
    
    -- Variables de cálculo
    v_diferencia_saldo NUMERIC(21, 6);
    v_diferencia_costo NUMERIC(21, 6);
    v_es_correcto BOOLEAN;
    v_mensaje TEXT;
BEGIN
    -- Validación de parámetros de entrada
    IF p_saldo_id IS NULL OR p_saldo_id <= 0 THEN
        RAISE EXCEPTION 'Parámetro p_saldo_id inválido: % (debe ser mayor que 0)', p_saldo_id;
    END IF;
    
    -- Inicializar constantes
    CONSTANT_TOLERANCIA := constantes_inv_tolerancia_cero();
    
    -- Obtener saldo actual
    SELECT id, anio, mes, bodega_id, producto_id,
           saldo_total, costo_total, ultimo_costo
    INTO v_saldo
    FROM ine_saldo_producto
    WHERE id = p_saldo_id;

    IF v_saldo IS NULL THEN
        RETURN QUERY SELECT
            FALSE,
            'Saldo no encontrado'::TEXT,
            NULL::NUMERIC(21, 6),
            NULL::NUMERIC(21, 6),
            NULL::NUMERIC(21, 6),
            NULL::NUMERIC(21, 6),
            NULL::NUMERIC(21, 6),
            NULL::NUMERIC(21, 6);
        RETURN;
    END IF;

    -- Calcular saldo esperado
    SELECT *
    INTO v_esperado
    FROM fn_calcular_saldo_esperado(
        v_saldo.anio,
        v_saldo.mes,
        v_saldo.bodega_id,
        v_saldo.producto_id
    );

    -- Calcular diferencias
    v_diferencia_saldo := ABS(v_saldo.saldo_total - v_esperado.saldo_total_esperado);
    v_diferencia_costo := ABS(v_saldo.costo_total - v_esperado.costo_total_esperado);

    -- Verificar si es correcto (con tolerancia para errores de redondeo)
    v_es_correcto := (v_diferencia_saldo <= CONSTANT_TOLERANCIA) 
                     AND (v_diferencia_costo <= CONSTANT_TOLERANCIA);

    -- Construir mensaje
    IF v_es_correcto THEN
        v_mensaje := format(
            'Saldo verificado correctamente. Saldo: %s, Costo: %s',
            v_saldo.saldo_total,
            v_saldo.costo_total
        );
    ELSE
        v_mensaje := format(
            'INCONSISTENCIA DETECTADA: Saldo actual=%s esperado=%s (diff=%s), Costo actual=%s esperado=%s (diff=%s)',
            v_saldo.saldo_total,
            v_esperado.saldo_total_esperado,
            v_diferencia_saldo,
            v_saldo.costo_total,
            v_esperado.costo_total_esperado,
            v_diferencia_costo
        );
    END IF;

    RETURN QUERY SELECT
        v_es_correcto,
        v_mensaje,
        v_saldo.saldo_total,
        v_esperado.saldo_total_esperado,
        v_saldo.costo_total,
        v_esperado.costo_total_esperado,
        v_diferencia_saldo,
        v_diferencia_costo;
END;
$$;


-- -----------------------------------------------------------------------------
-- Trigger: trg_verificar_saldo_producto
-- Descripción: Verifica automáticamente los saldos después de cada INSERT/UPDATE
--              en ine_saldo_producto. Solo se ejecuta si está habilitado en configuración.
-- Nota: No lanza excepciones para no bloquear operaciones, solo registra inconsistencias
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.trg_verificar_saldo_producto()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    -- Constantes
    CONSTANT_CONFIG_VERIFICAR TEXT := 'empresa_saldos_inv_verificar_automaticamente';
    
    -- Variables
    v_verificacion RECORD;
    v_config_verificar TEXT;
    v_config_normalizado TEXT;
BEGIN
    -- Verificar si la verificación está habilitada (opcional, para no afectar rendimiento)
    SELECT valor_texto
    INTO v_config_verificar
    FROM configuracion
    WHERE configuracion = CONSTANT_CONFIG_VERIFICAR
    LIMIT 1;

    -- Normalizar valor de configuración para comparación
    v_config_normalizado := lower(trim(COALESCE(v_config_verificar, '')));

    -- Si la verificación no está habilitada, salir sin hacer nada
    -- Valores aceptados: 'true', 't', '1', 'si', 'sí', 'y', 'yes'
    IF v_config_verificar IS NULL 
       OR v_config_normalizado NOT IN ('true', 't', '1', 'si', 'sí', 'y', 'yes') THEN
        RETURN NEW;
    END IF;

    -- Verificar el saldo actualizado
    SELECT *
    INTO v_verificacion
    FROM fn_verificar_saldo(NEW.id);

    -- Si hay inconsistencia, registrar en log (no lanzar excepción para no bloquear)
    IF NOT v_verificacion.es_correcto THEN
        -- Registrar en tabla específica de logs de saldos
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
        ) VALUES (
            NULL,  -- No hay documento_item asociado a verificación automática
            NULL,  -- No hay documento asociado a verificación automática
            NEW.producto_id,
            NEW.bodega_id,
            NULL,  -- No aplica para verificación
            'VERIFICACION_SALDO_INCONSISTENCIA',
            format('Verificación automática Período %s-%s', NEW.anio, NEW.mes),
            v_verificacion.diferencia_saldo,
            v_verificacion.diferencia_costo,
            v_verificacion.saldo_total_esperado,
            v_verificacion.costo_total_esperado,
            format(
                'INCONSISTENCIA: %s | Saldo: actual=%s esperado=%s diff=%s | Costo: actual=%s esperado=%s diff=%s',
                v_verificacion.mensaje,
                v_verificacion.saldo_total_actual,
                v_verificacion.saldo_total_esperado,
                v_verificacion.diferencia_saldo,
                v_verificacion.costo_total_actual,
                v_verificacion.costo_total_esperado,
                v_verificacion.diferencia_costo
            ),
            NOW()
        );
    END IF;

    RETURN NEW;
END;
$$;


-- Crear el trigger (solo si no existe)
DROP TRIGGER IF EXISTS trg_verificar_saldo_producto ON ine_saldo_producto;

CREATE TRIGGER trg_verificar_saldo_producto
AFTER INSERT OR UPDATE
ON ine_saldo_producto
FOR EACH ROW
EXECUTE FUNCTION public.trg_verificar_saldo_producto();


-- -----------------------------------------------------------------------------
-- Función: fn_verificar_saldos_periodo
-- Descripción: Verifica todos los saldos de un período específico
-- Parámetros:
--   p_anio: Año del período (requerido)
--   p_mes: Mes del período (opcional, NULL = todo el año)
-- Retorna: Tabla con resultados de verificación para cada saldo del período
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_verificar_saldos_periodo(
    p_anio INTEGER,
    p_mes INTEGER DEFAULT NULL
)
RETURNS TABLE (
    saldo_id BIGINT,
    bodega_id BIGINT,
    producto_id BIGINT,
    es_correcto BOOLEAN,
    mensaje TEXT,
    saldo_total_actual NUMERIC(21, 6),
    saldo_total_esperado NUMERIC(21, 6),
    costo_total_actual NUMERIC(21, 6),
    costo_total_esperado NUMERIC(21, 6),
    diferencia_saldo NUMERIC(21, 6),
    diferencia_costo NUMERIC(21, 6)
)
LANGUAGE plpgsql
STABLE  -- Función estable: no modifica datos
AS $$
DECLARE
    v_rec RECORD;
BEGIN
    -- Validación de parámetros de entrada
    IF p_anio IS NULL OR p_anio < 1900 OR p_anio > 3000 THEN
        RAISE EXCEPTION 'Parámetro p_anio inválido: % (debe estar entre 1900 y 3000)', p_anio;
    END IF;
    
    IF p_mes IS NOT NULL AND (p_mes < 1 OR p_mes > 12) THEN
        RAISE EXCEPTION 'Parámetro p_mes inválido: % (debe estar entre 1 y 12)', p_mes;
    END IF;
    FOR v_rec IN
        SELECT id
        FROM ine_saldo_producto sp
        WHERE sp.anio = p_anio
          AND (p_mes IS NULL OR sp.mes = p_mes)
        ORDER BY sp.bodega_id, sp.producto_id, sp.mes
    LOOP
        RETURN QUERY
        SELECT
            v_rec.id::BIGINT,
            sp.bodega_id::BIGINT,
            sp.producto_id::BIGINT,
            v.es_correcto,
            v.mensaje,
            v.saldo_total_actual,
            v.saldo_total_esperado,
            v.costo_total_actual,
            v.costo_total_esperado,
            v.diferencia_saldo,
            v.diferencia_costo
        FROM fn_verificar_saldo(v_rec.id) v
        JOIN ine_saldo_producto sp ON sp.id = v_rec.id;
    END LOOP;
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_verificar_saldos_producto
-- Descripción: Verifica todos los saldos de un producto específico
-- Parámetros:
--   p_producto_id: ID del producto (requerido)
--   p_bodega_id: ID de la bodega (opcional, NULL = todas las bodegas)
-- Retorna: Tabla con resultados de verificación para cada saldo del producto
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_verificar_saldos_producto(
    p_producto_id BIGINT,
    p_bodega_id BIGINT DEFAULT NULL
)
RETURNS TABLE (
    saldo_id BIGINT,
    anio SMALLINT,
    mes SMALLINT,
    bodega_id BIGINT,
    es_correcto BOOLEAN,
    mensaje TEXT,
    saldo_total_actual NUMERIC(21, 6),
    saldo_total_esperado NUMERIC(21, 6),
    costo_total_actual NUMERIC(21, 6),
    costo_total_esperado NUMERIC(21, 6),
    diferencia_saldo NUMERIC(21, 6),
    diferencia_costo NUMERIC(21, 6)
)
LANGUAGE plpgsql
STABLE  -- Función estable: no modifica datos
AS $$
DECLARE
    v_rec RECORD;
BEGIN
    -- Validación de parámetros de entrada
    IF p_producto_id IS NULL OR p_producto_id <= 0 THEN
        RAISE EXCEPTION 'Parámetro p_producto_id inválido: % (debe ser mayor que 0)', p_producto_id;
    END IF;
    
    IF p_bodega_id IS NOT NULL AND p_bodega_id <= 0 THEN
        RAISE EXCEPTION 'Parámetro p_bodega_id inválido: % (debe ser mayor que 0)', p_bodega_id;
    END IF;
    FOR v_rec IN
        SELECT id
        FROM ine_saldo_producto sp
        WHERE sp.producto_id = p_producto_id
          AND (p_bodega_id IS NULL OR sp.bodega_id = p_bodega_id)
        ORDER BY sp.anio, sp.mes, sp.bodega_id
    LOOP
        RETURN QUERY
        SELECT
            v_rec.id::BIGINT,
            sp.anio,
            sp.mes,
            sp.bodega_id::BIGINT,
            v.es_correcto,
            v.mensaje,
            v.saldo_total_actual,
            v.saldo_total_esperado,
            v.costo_total_actual,
            v.costo_total_esperado,
            v.diferencia_saldo,
            v.diferencia_costo
        FROM fn_verificar_saldo(v_rec.id) v
        JOIN ine_saldo_producto sp ON sp.id = v_rec.id;
    END LOOP;
END;
$$;


-- -----------------------------------------------------------------------------
-- FUNCIONES AUXILIARES PARA VERIFICACIÓN DE SALDOS
-- -----------------------------------------------------------------------------

-- -----------------------------------------------------------------------------
-- Función: fn_validar_parametros_verificacion_saldos
-- Descripción: Valida todos los parámetros de entrada para verificación de saldos
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_validar_parametros_verificacion_saldos(
    p_anio INTEGER,
    p_mes INTEGER,
    p_bodega_ids BIGINT[],
    p_producto_id BIGINT,
    p_modo TEXT,
    p_identificador TEXT,
    p_usuario_id BIGINT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
    IF p_anio IS NULL OR p_anio < 1900 OR p_anio > 3000 THEN
        RAISE EXCEPTION 'Parámetro p_anio inválido: % (debe estar entre 1900 y 3000)', p_anio;
    END IF;
    
    IF p_mes IS NULL OR p_mes < 1 OR p_mes > 12 THEN
        RAISE EXCEPTION 'Parámetro p_mes inválido: % (debe estar entre 1 y 12)', p_mes;
    END IF;
    
    IF p_bodega_ids IS NULL OR array_length(p_bodega_ids, 1) = 0 THEN
        RAISE EXCEPTION 'Parámetro p_bodega_ids es requerido y no puede estar vacío';
    END IF;
    
    IF p_producto_id IS NOT NULL AND p_producto_id <= 0 THEN
        RAISE EXCEPTION 'Parámetro p_producto_id inválido: % (debe ser mayor que 0)', p_producto_id;
    END IF;
    
    IF p_modo IS NULL OR trim(p_modo) = '' THEN
        RAISE EXCEPTION 'Parámetro p_modo no puede estar vacío';
    END IF;
    
    IF p_identificador IS NULL OR trim(p_identificador) = '' THEN
        RAISE EXCEPTION 'Parámetro p_identificador es requerido';
    END IF;
    
    IF p_usuario_id IS NULL OR p_usuario_id <= 0 THEN
        RAISE EXCEPTION 'Parámetro p_usuario_id es requerido y debe ser mayor que 0';
    END IF;
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_validar_periodos_abiertos
-- Descripción: Valida que el período y períodos posteriores estén abiertos
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_validar_periodos_abiertos(
    p_anio INTEGER,
    p_mes INTEGER
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    CONSTANT_ESTADO_CERRADO SMALLINT := 0;
    v_periodo RECORD;
    v_periodo_posterior RECORD;
    v_periodo_encontrado BOOLEAN := FALSE;
BEGIN
    -- Validar que el período exista y esté abierto (cast explícito para evitar diferencias de tipo)
    SELECT tp.anio, tp.mes, tp.estado INTO v_periodo
    FROM public.ttp_periodo tp
    WHERE (tp.anio::INTEGER = p_anio::INTEGER AND tp.mes::INTEGER = p_mes::INTEGER)
    LIMIT 1;
    v_periodo_encontrado := FOUND;

    IF v_periodo_encontrado THEN
        IF v_periodo.estado = CONSTANT_ESTADO_CERRADO THEN
            RAISE EXCEPTION 'El período %-% está cerrado. Debe estar abierto para verificar saldos', 
                p_anio, p_mes;
        END IF;
    ELSE
        RAISE EXCEPTION 'El período %-% no existe', p_anio, p_mes;
    END IF;
    
    -- Validar que períodos posteriores estén abiertos (si existen)
    FOR v_periodo_posterior IN
        SELECT tp.anio, tp.mes, tp.estado
        FROM public.ttp_periodo tp
        WHERE fn_es_periodo_posterior(tp.anio::SMALLINT, tp.mes::SMALLINT, p_anio::SMALLINT, p_mes::SMALLINT)
        ORDER BY tp.anio, tp.mes
    LOOP
        IF v_periodo_posterior.estado = CONSTANT_ESTADO_CERRADO THEN
            RAISE EXCEPTION 'El período posterior %-% está cerrado. Debe estar abierto para verificar saldos', 
                v_periodo_posterior.anio, v_periodo_posterior.mes;
        END IF;
    END LOOP;
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_calcular_costo_unitario_movimiento
-- Descripción: Calcula el costo unitario para un movimiento según las reglas de negocio
--              Esta función centraliza la lógica de cálculo de costo unitario
-- Parámetros:
--   p_movimiento: Record con datos del movimiento
--   p_producto_id: ID del producto
--   p_bodega_id: ID de la bodega
--   p_saldo_acumulado: Saldo acumulado antes del movimiento
--   p_costo_acumulado: Costo acumulado antes del movimiento
-- Retorna: Costo unitario calculado
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_calcular_costo_unitario_movimiento(
    p_movimiento RECORD,
    p_producto_id BIGINT,
    p_bodega_id BIGINT,
    p_saldo_acumulado NUMERIC(21, 6),
    p_costo_acumulado NUMERIC(21, 6)
)
RETURNS NUMERIC(21, 6)
LANGUAGE plpgsql
AS $$
DECLARE
    CONSTANT_NATURALEZA_ENTRADA CHAR(1);
    CONSTANT_NATURALEZA_TRASLADO CHAR(1);
    v_costo_unitario NUMERIC(21, 6);
BEGIN
    -- Inicializar constantes
    CONSTANT_NATURALEZA_ENTRADA := constantes_inv_naturaleza_entrada();
    CONSTANT_NATURALEZA_TRASLADO := constantes_inv_naturaleza_traslado();
    
    -- Calcular costo unitario según reglas
    -- Si el saldo o costo ANTES de aplicar este movimiento es negativo, recalcular costo_total
    IF p_saldo_acumulado < 0 OR p_costo_acumulado < 0 THEN
        -- Si el saldo o costo ANTES de aplicar este movimiento es negativo, recalcular
        IF NOT p_movimiento.toma_costo_promedio AND p_movimiento.costo_unitario > 0 AND p_movimiento.cantidad > 0 THEN
            v_costo_unitario := p_movimiento.costo_unitario;
        ELSE
            SELECT COALESCE(costo_ultimo, 0)
            INTO v_costo_unitario
            FROM inp_producto
            WHERE id = p_producto_id;
            
            IF v_costo_unitario = 0 AND p_saldo_acumulado <> 0 THEN
                v_costo_unitario := p_costo_acumulado / p_saldo_acumulado;
            END IF;
            
            IF v_costo_unitario = 0 THEN
                v_costo_unitario := p_movimiento.costo_unitario;
            END IF;
        END IF;
    ELSE
        -- Calcular costo unitario según reglas normales
        IF NOT p_movimiento.toma_costo_promedio THEN
            IF p_saldo_acumulado <> 0 THEN
                v_costo_unitario := p_costo_acumulado / p_saldo_acumulado;
            ELSE
                SELECT COALESCE(costo_ultimo, 0)
                INTO v_costo_unitario
                FROM inp_producto
                WHERE id = p_producto_id;
                
                IF v_costo_unitario = 0 THEN
                    v_costo_unitario := p_movimiento.costo_unitario;
                END IF;
            END IF;
        ELSE
            IF p_movimiento.costo_unitario > 0 THEN
                IF p_movimiento.naturaleza = CONSTANT_NATURALEZA_ENTRADA OR (p_movimiento.naturaleza = CONSTANT_NATURALEZA_TRASLADO AND p_movimiento.bodega_destino_id = p_bodega_id) THEN
                    v_costo_unitario := p_movimiento.costo_unitario;
                ELSE
                    IF p_saldo_acumulado <> 0 THEN
                        v_costo_unitario := p_costo_acumulado / p_saldo_acumulado;
                    ELSE
                        SELECT COALESCE(costo_ultimo, 0)
                        INTO v_costo_unitario
                        FROM inp_producto
                        WHERE id = p_producto_id;
                        
                        IF v_costo_unitario = 0 THEN
                            v_costo_unitario := p_movimiento.costo_unitario;
                        END IF;
                    END IF;
                END IF;
            ELSE
                SELECT COALESCE(costo_ultimo, 0)
                INTO v_costo_unitario
                FROM inp_producto
                WHERE id = p_producto_id;
                
                IF v_costo_unitario = 0 THEN
                    IF p_saldo_acumulado <> 0 THEN
                        v_costo_unitario := p_costo_acumulado / p_saldo_acumulado;
                    ELSE
                        v_costo_unitario := p_movimiento.costo_unitario;
                    END IF;
                END IF;
            END IF;
        END IF;
    END IF;
    
    RETURN COALESCE(v_costo_unitario, 0);
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_procesar_movimientos_para_saldo
-- Descripción: Procesa todos los movimientos de un período y calcula el saldo final
-- Parámetros:
--   p_anio: Año del período
--   p_mes: Mes del período
--   p_bodega_id: ID de la bodega
--   p_producto_id: ID del producto
--   p_saldo_inicial: Saldo inicial del período
--   p_costo_inicial: Costo inicial del período
--   p_ultimo_costo_inicial: Último costo inicial
-- Retorna: Record con saldo_acumulado, costo_acumulado, ultimo_costo
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_procesar_movimientos_para_saldo(
    p_anio INTEGER,
    p_mes INTEGER,
    p_bodega_id BIGINT,
    p_producto_id BIGINT,
    p_saldo_inicial NUMERIC(21, 6),
    p_costo_inicial NUMERIC(21, 6),
    p_ultimo_costo_inicial NUMERIC(21, 6)
)
RETURNS TABLE(
    saldo_acumulado NUMERIC(21, 6),
    costo_acumulado NUMERIC(21, 6),
    ultimo_costo NUMERIC(21, 6)
)
LANGUAGE plpgsql
AS $$
DECLARE
    CONSTANT_NATURALEZA_ENTRADA CHAR(1);
    CONSTANT_NATURALEZA_SALIDA CHAR(1);
    CONSTANT_NATURALEZA_TRASLADO CHAR(1);
    
    v_saldo_acumulado NUMERIC(21, 6);
    v_costo_acumulado NUMERIC(21, 6);
    v_ultimo_costo NUMERIC(21, 6);
    v_signo INTEGER;
    v_delta_cantidad NUMERIC(21, 6);
    v_delta_costo NUMERIC(21, 6);
    v_costo_unitario NUMERIC(21, 6);
    v_movimiento RECORD;
BEGIN
    -- Inicializar constantes
    CONSTANT_NATURALEZA_ENTRADA := constantes_inv_naturaleza_entrada();
    CONSTANT_NATURALEZA_SALIDA := constantes_inv_naturaleza_salida();
    CONSTANT_NATURALEZA_TRASLADO := constantes_inv_naturaleza_traslado();
    
    -- Inicializar valores acumulados
    v_saldo_acumulado := COALESCE(p_saldo_inicial, 0);
    v_costo_acumulado := COALESCE(p_costo_inicial, 0);
    v_ultimo_costo := COALESCE(p_ultimo_costo_inicial, 0);
    
    -- Obtener movimientos del período, filtrar por producto y bodega
    -- Ordenar por: fecha documento + fecha hora creación mvto
    FOR v_movimiento IN
        SELECT di.id,
               di.cantidad,
               di.costo_unitario,
               di.bodega_destino_id,
               d.fecha,
               di.created_at,
               td.naturaleza,
               td.toma_costo_promedio,
               d.anulado
        FROM inm_documento_item di
        JOIN inm_documento d ON d.id = di.documento_id
        JOIN inp_tipo_documento td ON td.id = d.tipo_de_documento_id
        WHERE d.anio = p_anio
          AND d.mes = p_mes
          AND di.producto_id = p_producto_id
          AND NOT d.anulado
          AND td.afecta_inventario
          AND (
              di.bodega_id = p_bodega_id OR di.bodega_destino_id = p_bodega_id
          )
        ORDER BY d.fecha, di.created_at, di.id
    LOOP
        -- Determinar signo según naturaleza
        IF v_movimiento.naturaleza = CONSTANT_NATURALEZA_ENTRADA THEN
            v_signo := 1;
        ELSIF v_movimiento.naturaleza = CONSTANT_NATURALEZA_SALIDA THEN
            v_signo := -1;
        ELSIF v_movimiento.naturaleza = CONSTANT_NATURALEZA_TRASLADO THEN
            IF v_movimiento.bodega_destino_id = p_bodega_id THEN
                v_signo := 1;  -- Bodega destino: entrada
            ELSE
                v_signo := -1;  -- Bodega origen: salida
            END IF;
        ELSE
            CONTINUE;
        END IF;
        
        -- Calcular delta de cantidad
        v_delta_cantidad := v_movimiento.cantidad * v_signo;
        
        -- Calcular costo unitario usando función auxiliar
        v_costo_unitario := fn_calcular_costo_unitario_movimiento(
            v_movimiento,
            p_producto_id,
            p_bodega_id,
            v_saldo_acumulado,
            v_costo_acumulado
        );
        
        -- Calcular delta de costo
        v_delta_costo := v_delta_cantidad * v_costo_unitario;
        
        -- Acumular saldos
        v_saldo_acumulado := v_saldo_acumulado + v_delta_cantidad;
        v_costo_acumulado := v_costo_acumulado + v_delta_costo;
        
        -- Actualizar último costo si es entrada o traslado a bodega destino
        IF v_movimiento.naturaleza = CONSTANT_NATURALEZA_ENTRADA OR (v_movimiento.naturaleza = CONSTANT_NATURALEZA_TRASLADO AND v_movimiento.bodega_destino_id = p_bodega_id) THEN
            v_ultimo_costo := v_costo_unitario;
        END IF;
        
        -- Si el saldo queda en cero, el costo también debe ser cero
        IF v_saldo_acumulado = 0 THEN
            v_costo_acumulado := 0;
        END IF;
        
        -- Ajuste para valores pequeños
        IF v_costo_acumulado > -1 AND v_costo_acumulado < 1 AND v_costo_acumulado <> 0
           AND v_saldo_acumulado <> 0
           AND SIGN(v_costo_acumulado) <> SIGN(v_saldo_acumulado) THEN
            v_costo_acumulado := -1 * v_costo_acumulado;
        END IF;
    END LOOP;
    
    RETURN QUERY SELECT v_saldo_acumulado, v_costo_acumulado, v_ultimo_costo;
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_actualizar_periodos_posteriores
-- Descripción: Actualiza los saldos de períodos posteriores cuando se ajusta un período
--              Recalcula cada período posterior desde su período anterior
-- Parámetros:
--   p_periodo_anio: Año del período que se acaba de ajustar
--   p_periodo_mes: Mes del período que se acaba de ajustar
--   p_bodega_id: ID de la bodega
--   p_producto_id: ID del producto
--   p_modo_organizar: Si es TRUE, actualiza los saldos; si es FALSE, solo verifica
--   p_usuario_id: ID del usuario que ejecuta la verificación
--   p_identificador: Identificador de la verificación
--   p_tolerancia: Tolerancia para considerar diferencias
--   p_configs: Record con configuraciones del sistema
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_actualizar_periodos_posteriores(
    p_periodo_anio INTEGER,
    p_periodo_mes INTEGER,
    p_bodega_id BIGINT,
    p_producto_id BIGINT,
    p_modo_organizar BOOLEAN,
    p_usuario_id BIGINT,
    p_identificador TEXT,
    p_tolerancia NUMERIC(21, 6),
    p_configs RECORD
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_periodo_posterior RECORD;
    v_saldo_anterior NUMERIC(21, 6);
    v_costo_anterior NUMERIC(21, 6);
    v_ultimo_costo_anterior NUMERIC(21, 6);
    v_saldo_calculado NUMERIC(21, 6);
    v_costo_calculado NUMERIC(21, 6);
    v_ultimo_costo_calculado NUMERIC(21, 6);
    v_saldo_sistema NUMERIC(21, 6);
    v_costo_sistema NUMERIC(21, 6);
    v_saldo_ajuste NUMERIC(21, 6);
    v_costo_ajuste NUMERIC(21, 6);
    v_saldo_id BIGINT;
BEGIN
    -- Buscar todos los períodos posteriores que tienen movimientos para este producto/bodega
    FOR v_periodo_posterior IN
        SELECT DISTINCT 
            d.anio::SMALLINT AS anio,
            d.mes::SMALLINT AS mes
        FROM inm_documento_item di
        JOIN inm_documento d ON d.id = di.documento_id
        JOIN inp_tipo_documento td ON td.id = d.tipo_de_documento_id
        WHERE di.producto_id = p_producto_id
          AND NOT d.anulado
          AND td.afecta_inventario
          AND (
              di.bodega_id = p_bodega_id OR di.bodega_destino_id = p_bodega_id
          )
          AND fn_es_periodo_posterior(
              d.anio::SMALLINT,
              d.mes::SMALLINT,
              p_periodo_anio,
              p_periodo_mes
          )
        ORDER BY anio, mes
    LOOP
        -- Obtener saldo del período anterior (que puede ser el período ajustado o un período intermedio)
        SELECT COALESCE(sp.saldo_total, 0),
               COALESCE(sp.costo_total, 0),
               COALESCE(sp.ultimo_costo, 0),
               sp.id
        INTO v_saldo_anterior, v_costo_anterior, v_ultimo_costo_anterior, v_saldo_id
        FROM ine_saldo_producto sp
        CROSS JOIN LATERAL (
            SELECT pa.anio AS periodo_anio, pa.mes AS periodo_mes 
            FROM fn_periodo_anterior(v_periodo_posterior.anio, v_periodo_posterior.mes) pa
        ) periodo_ant
        WHERE sp.bodega_id = p_bodega_id
          AND sp.producto_id = p_producto_id
          AND sp.anio = periodo_ant.periodo_anio
          AND sp.mes = periodo_ant.periodo_mes;
        
        -- Si no hay saldo anterior, inicializar en cero
        IF v_saldo_anterior IS NULL THEN
            v_saldo_anterior := 0;
            v_costo_anterior := 0;
            v_ultimo_costo_anterior := 0;
        END IF;
        
        -- Recalcular saldo del período posterior usando la misma lógica
        SELECT saldo_acumulado, costo_acumulado, ultimo_costo
        INTO v_saldo_calculado, v_costo_calculado, v_ultimo_costo_calculado
        FROM fn_procesar_movimientos_para_saldo(
            v_periodo_posterior.anio,
            v_periodo_posterior.mes,
            p_bodega_id,
            p_producto_id,
            v_saldo_anterior,
            v_costo_anterior,
            v_ultimo_costo_anterior
        );
        
        -- Obtener saldo actual del sistema para este período
        SELECT COALESCE(sp.saldo_total, 0),
               COALESCE(sp.costo_total, 0),
               sp.id
        INTO v_saldo_sistema, v_costo_sistema, v_saldo_id
        FROM ine_saldo_producto sp
        WHERE sp.bodega_id = p_bodega_id
          AND sp.producto_id = p_producto_id
          AND sp.anio = v_periodo_posterior.anio
          AND sp.mes = v_periodo_posterior.mes;
        
        -- Si no existe el registro, crear uno con valores calculados
        IF v_saldo_id IS NULL THEN
            INSERT INTO ine_saldo_producto (
                anio, mes, bodega_id, producto_id,
                saldo_total, costo_total, ultimo_costo,
                activo, created_at, updated_at
            ) VALUES (
                v_periodo_posterior.anio,
                v_periodo_posterior.mes,
                p_bodega_id,
                p_producto_id,
                v_saldo_calculado,
                v_costo_calculado,
                v_ultimo_costo_calculado,
                TRUE,
                NOW(),
                NOW()
            ) RETURNING id INTO v_saldo_id;
            
            v_saldo_sistema := v_saldo_calculado;
            v_costo_sistema := v_costo_calculado;
        END IF;
        
        -- Calcular ajustes
        v_saldo_ajuste := v_saldo_calculado - v_saldo_sistema;
        v_costo_ajuste := v_costo_calculado - v_costo_sistema;
        
        -- Actualizar si hay diferencias y el modo es organizar
        IF p_modo_organizar AND (ABS(v_saldo_ajuste) > p_tolerancia OR ABS(v_costo_ajuste) > p_tolerancia) THEN
            -- Validar saldos negativos antes de actualizar
            IF NOT p_configs.maneja_existencia_negativa AND v_saldo_calculado < 0 THEN
                -- No actualizar, pero registrar el error
                NULL;
            ELSIF NOT p_configs.maneja_costo_negativo AND v_costo_calculado < 0 THEN
                -- No actualizar, pero registrar el error
                NULL;
            ELSE
                -- Actualizar saldo del período posterior
                UPDATE ine_saldo_producto
                SET saldo_total = v_saldo_calculado,
                    costo_total = v_costo_calculado,
                    ultimo_costo = v_ultimo_costo_calculado,
                    updated_at = NOW()
                WHERE id = v_saldo_id;
                
                -- Actualizar valores del sistema con los nuevos valores
                v_saldo_sistema := v_saldo_calculado;
                v_costo_sistema := v_costo_calculado;
            END IF;
        END IF;
        
        -- Guardar resultado de verificación para este período posterior
        PERFORM fn_guardar_resultado_verificacion(
            p_usuario_id,
            p_identificador,
            v_periodo_posterior.anio,
            v_periodo_posterior.mes,
            p_bodega_id,
            p_producto_id,
            v_saldo_sistema,
            v_costo_sistema,
            v_saldo_calculado,
            v_costo_calculado,
            v_saldo_ajuste,
            v_costo_ajuste,
            p_modo_organizar,
            p_tolerancia
        );
        
        -- Llamar recursivamente para actualizar períodos posteriores a este
        -- (esto asegura que todos los períodos posteriores se actualicen en cascada)
        PERFORM fn_actualizar_periodos_posteriores(
            v_periodo_posterior.anio,
            v_periodo_posterior.mes,
            p_bodega_id,
            p_producto_id,
            p_modo_organizar,
            p_usuario_id,
            p_identificador,
            p_tolerancia,
            p_configs
        );
    END LOOP;
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_guardar_resultado_verificacion
-- Descripción: Guarda el resultado de verificación en tablas temporales y logs
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_guardar_resultado_verificacion(
    p_usuario_id BIGINT,
    p_identificador TEXT,
    p_anio INTEGER,
    p_mes INTEGER,
    p_bodega_id BIGINT,
    p_producto_id BIGINT,
    p_saldo_sistema NUMERIC(21, 6),
    p_costo_sistema NUMERIC(21, 6),
    p_saldo_calculado NUMERIC(21, 6),
    p_costo_calculado NUMERIC(21, 6),
    p_saldo_ajuste NUMERIC(21, 6),
    p_costo_ajuste NUMERIC(21, 6),
    p_modo_organizar BOOLEAN,
    p_tolerancia NUMERIC(21, 6)
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
    -- Guardar en temporal tmp_saldo_verificacion
    INSERT INTO tmp_saldo_verificacion (
        usuario_id,
        identificador,
        anio,
        mes,
        bodega_id,
        producto_id,
        saldo_sistema,
        costo_sistema,
        saldo_calculado,
        costo_calculado,
        saldo_ajuste,
        costo_ajuste,
        created_at
    ) VALUES (
        p_usuario_id,
        p_identificador,
        p_anio,
        p_mes,
        p_bodega_id,
        p_producto_id,
        p_saldo_sistema,
        p_costo_sistema,
        p_saldo_calculado,
        p_costo_calculado,
        p_saldo_ajuste,
        p_costo_ajuste,
        NOW()
    );
    
    -- Generar log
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
    ) VALUES (
        NULL,
        NULL,
        p_producto_id,
        p_bodega_id,
        NULL,
        CASE 
            WHEN p_modo_organizar AND (ABS(p_saldo_ajuste) > p_tolerancia OR ABS(p_costo_ajuste) > p_tolerancia) THEN 'VERIFICAR_ORGANIZAR_ACTUALIZADO'
            WHEN ABS(p_saldo_ajuste) <= p_tolerancia AND ABS(p_costo_ajuste) <= p_tolerancia THEN 'VERIFICAR_CORRECTO'
            ELSE 'VERIFICAR_INCONSISTENCIA'
        END,
        format('Verificación Período %s-%s, Identificador: %s', p_anio, p_mes, p_identificador),
        p_saldo_ajuste,
        p_costo_ajuste,
        p_saldo_calculado,
        p_costo_calculado,
        format(
            'Verificación saldo: Período=%s-%s, Identificador=%s, Saldo Sistema=%s Calculado=%s Ajuste=%s, Costo Sistema=%s Calculado=%s Ajuste=%s',
            p_anio,
            p_mes,
            p_identificador,
            p_saldo_sistema,
            p_saldo_calculado,
            p_saldo_ajuste,
            p_costo_sistema,
            p_costo_calculado,
            p_costo_ajuste
        ),
        NOW()
    );
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_limpiar_tmp_saldo_verificacion
-- Descripción: Limpia los registros antiguos de la tabla temporal tmp_saldo_verificacion
--              Elimina registros con más de 7 días de antigüedad
-- Parámetros: Ninguno
-- Retorna: VOID
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_limpiar_tmp_saldo_verificacion()
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
    -- Eliminar registros con más de 7 días de antigüedad
    DELETE FROM tmp_saldo_verificacion
    WHERE created_at < (NOW() - INTERVAL '7 days');
END;
$$;


-- -----------------------------------------------------------------------------
-- PROCEDIMIENTO PRINCIPAL: Verificar y Organizar Saldos
-- Descripción: Implementa la funcionalidad completa según especificación FUNCIONAL SALDOS
--              Verifica y opcionalmente corrige los saldos de productos
-- Parámetros:
--   p_anio: Año del período (requerido)
--   p_mes: Mes del período (requerido)
--   p_bodega_ids: Array de IDs de bodegas (requerido)
--   p_producto_id: ID del producto (opcional, NULL = todos los productos)
--   p_modo: Modo de operación - 'Verificar' o 'Verificar y organizar' (requerido)
--   p_identificador: Identificador único del proceso (requerido, formato YYYYMMDDHHMMSS)
--   p_usuario_id: ID del usuario que ejecuta el proceso (requerido)
-- Retorna: Tabla con resultados de verificación desde tmp_saldo_verificacion
--          Solo retorna registros donde saldo_ajuste != 0
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_verificar_organizar_saldos(
    p_anio INTEGER,
    p_mes INTEGER,
    p_bodega_ids BIGINT[],  -- Requerido: lista de IDs de bodegas
    p_producto_id BIGINT DEFAULT NULL,   -- Opcional: NULL = todos los productos
    p_modo TEXT DEFAULT 'Verificar',      -- 'Verificar' o 'Verificar y organizar'
    p_identificador TEXT DEFAULT NULL,    -- Identificador único (YYYYMMDDHHMMSS)
    p_usuario_id BIGINT DEFAULT NULL     -- ID del usuario
)
RETURNS TABLE (
    anio SMALLINT,
    mes SMALLINT,
    bodega BIGINT,
    bodega_desc TEXT,
    producto BIGINT,
    producto_desc TEXT,
    saldo_sistema NUMERIC(21, 6),
    costo_sistema NUMERIC(21, 6),
    saldo_calculado NUMERIC(21, 6),
    costo_calculado NUMERIC(21, 6),
    saldo_ajuste NUMERIC(21, 6),
    costo_ajuste NUMERIC(21, 6)
)
LANGUAGE plpgsql
AS $$
DECLARE
    -- Constantes
    CONSTANT_ESTADO_CERRADO SMALLINT := 0;
    CONSTANT_ESTADO_ABIERTO SMALLINT := 1;
    CONSTANT_MODO_ORGANIZAR TEXT := 'verificar y organizar';
    CONSTANT_NATURALEZA_ENTRADA CHAR(1);
    CONSTANT_NATURALEZA_SALIDA CHAR(1);
    CONSTANT_NATURALEZA_TRASLADO CHAR(1);
    CONSTANT_TOLERANCIA NUMERIC(21, 6);
    
    -- Records para datos
    v_rec RECORD;
    v_configs RECORD;
    
    -- Variables de control
    v_modo_organizar BOOLEAN;
    v_saldo_sistema NUMERIC(21, 6);
    v_costo_sistema NUMERIC(21, 6);
    v_saldo_calculado NUMERIC(21, 6);
    v_costo_calculado NUMERIC(21, 6);
    v_saldo_ajuste NUMERIC(21, 6);
    v_costo_ajuste NUMERIC(21, 6);
    
    -- Variables de cálculo temporal
    v_saldo_acumulado NUMERIC(21, 6);
    v_costo_acumulado NUMERIC(21, 6);
    v_ultimo_costo NUMERIC(21, 6);
BEGIN
    -- Validar parámetros de entrada
    PERFORM fn_validar_parametros_verificacion_saldos(
        p_anio,
        p_mes,
        p_bodega_ids,
        p_producto_id,
        p_modo,
        p_identificador,
        p_usuario_id
    );
    
    -- Inicializar constantes
    CONSTANT_NATURALEZA_ENTRADA := constantes_inv_naturaleza_entrada();
    CONSTANT_NATURALEZA_SALIDA := constantes_inv_naturaleza_salida();
    CONSTANT_NATURALEZA_TRASLADO := constantes_inv_naturaleza_traslado();
    CONSTANT_TOLERANCIA := constantes_inv_tolerancia_cero();
    
    -- Validar modo de operación
    v_modo_organizar := (lower(trim(p_modo)) = CONSTANT_MODO_ORGANIZAR);
    
    -- Validar períodos abiertos
    PERFORM fn_validar_periodos_abiertos(p_anio, p_mes);
    
    -- Obtener configuraciones
    SELECT * INTO v_configs FROM fn_obtener_config_saldos();
    
    -- 1. Limpiar temporal tmp_saldo_verificacion: Eliminar todos los registros anteriores a la fecha del sistema menos 7 días
    PERFORM fn_limpiar_tmp_saldo_verificacion();
    
    -- 2. Eliminar saldos de productos o bodegas que no manejen existencias
    DELETE FROM ine_saldo_producto sp
    WHERE sp.anio = p_anio
      AND sp.mes = p_mes
      AND (
          EXISTS (
              SELECT 1 FROM inp_producto p
              WHERE p.id = sp.producto_id
                AND (NOT p.maneja_existencias OR NOT p.activo)
          )
          OR
          EXISTS (
              SELECT 1 FROM inp_bodega b
              WHERE b.id = sp.bodega_id
                AND (NOT b.maneja_existencias OR NOT b.activo)
          )
      );
    
    -- 3. Proceso por cada bodega+producto
    FOR v_rec IN
        SELECT DISTINCT 
            sp.id AS saldo_id,
            sp.bodega_id,
            sp.producto_id,
            sp.anio,
            sp.mes,
            sp.saldo_total,
            sp.costo_total,
            b.descripcion AS bodega_desc,
            p.descripcion AS producto_desc,
            p.codigo AS producto_codigo
        FROM ine_saldo_producto sp
        JOIN inp_producto p ON p.id = sp.producto_id
        JOIN inp_bodega b ON b.id = sp.bodega_id
        WHERE sp.anio = p_anio
          AND sp.mes = p_mes
          AND p.maneja_existencias = TRUE
          AND p.activo = TRUE
          AND b.maneja_existencias = TRUE
          AND b.activo = TRUE
          AND sp.bodega_id = ANY(p_bodega_ids)
          AND (p_producto_id IS NULL OR sp.producto_id = p_producto_id)
        ORDER BY sp.bodega_id, sp.producto_id
    LOOP
        -- Inicializar valores del sistema
        v_saldo_sistema := COALESCE(v_rec.saldo_total, 0);
        v_costo_sistema := COALESCE(v_rec.costo_total, 0);
        
        -- 3.1. Tomar saldos del período inmediatamente anterior (solo los que sean diferentes de cero)
        SELECT COALESCE(sp.saldo_total, 0),
               COALESCE(sp.costo_total, 0),
               COALESCE(sp.ultimo_costo, 0)
        INTO v_saldo_acumulado, v_costo_acumulado, v_ultimo_costo
        FROM ine_saldo_producto sp
        CROSS JOIN LATERAL (
            SELECT pa.anio AS periodo_anio, pa.mes AS periodo_mes 
            FROM fn_periodo_anterior(p_anio, p_mes) pa
        ) periodo_ant
        WHERE sp.bodega_id = v_rec.bodega_id
          AND sp.producto_id = v_rec.producto_id
          AND sp.anio = periodo_ant.periodo_anio
          AND sp.mes = periodo_ant.periodo_mes
          AND sp.saldo_total != 0;  -- Solo saldos diferentes de cero
        
        -- Si no hay saldo anterior, inicializar en cero
        IF v_saldo_acumulado IS NULL THEN
            v_saldo_acumulado := 0;
            v_costo_acumulado := 0;
            v_ultimo_costo := 0;
        END IF;
        
        -- 3.2. Procesar movimientos del período usando función auxiliar
        SELECT saldo_acumulado, costo_acumulado, ultimo_costo
        INTO v_saldo_acumulado, v_costo_acumulado, v_ultimo_costo
        FROM fn_procesar_movimientos_para_saldo(
            p_anio,
            p_mes,
            v_rec.bodega_id,
            v_rec.producto_id,
            v_saldo_acumulado,
            v_costo_acumulado,
            v_ultimo_costo
        );
        
        -- 3.3. Comparar saldo calculado vs el del sistema
        v_saldo_calculado := v_saldo_acumulado;
        v_costo_calculado := v_costo_acumulado;
        
        -- Calcular ajustes
        v_saldo_ajuste := v_saldo_calculado - v_saldo_sistema;
        v_costo_ajuste := v_costo_calculado - v_costo_sistema;
        
        -- 3.4. Actualizar saldo del sistema si el modo es actualizar
        IF v_modo_organizar AND (ABS(v_saldo_ajuste) > CONSTANT_TOLERANCIA OR ABS(v_costo_ajuste) > CONSTANT_TOLERANCIA) THEN
            -- Validar saldos negativos antes de actualizar
            IF NOT v_configs.maneja_existencia_negativa AND v_saldo_calculado < 0 THEN
                -- No actualizar, pero registrar el error
                NULL;
            ELSIF NOT v_configs.maneja_costo_negativo AND v_costo_calculado < 0 THEN
                -- No actualizar, pero registrar el error
                NULL;
            ELSE
                -- Actualizar saldo
                UPDATE ine_saldo_producto
                SET saldo_total = v_saldo_calculado,
                    costo_total = v_costo_calculado,
                    ultimo_costo = v_ultimo_costo,
                    updated_at = NOW()
                WHERE id = v_rec.saldo_id;
                
                -- Actualizar valores del sistema con los nuevos valores
                v_saldo_sistema := v_saldo_calculado;
                v_costo_sistema := v_costo_calculado;
                
                -- 3.4.1. Actualizar períodos posteriores (según especificación)
                -- "Actualiza saldos del periodo del documento y los posteriores"
                PERFORM fn_actualizar_periodos_posteriores(
                    p_anio,
                    p_mes,
                    v_rec.bodega_id,
                    v_rec.producto_id,
                    v_modo_organizar,
                    p_usuario_id,
                    p_identificador,
                    CONSTANT_TOLERANCIA,
                    v_configs
                );
            END IF;
        END IF;
        
        -- 3.5. Guardar resultado de verificación usando función auxiliar
        PERFORM fn_guardar_resultado_verificacion(
            p_usuario_id,
            p_identificador,
            v_rec.anio,
            v_rec.mes,
            v_rec.bodega_id,
            v_rec.producto_id,
            v_saldo_sistema,
            v_costo_sistema,
            v_saldo_calculado,
            v_costo_calculado,
            v_saldo_ajuste,
            v_costo_ajuste,
            v_modo_organizar,
            CONSTANT_TOLERANCIA
        );
    END LOOP;
    
    -- 4. Retornar datos procesados: Del temporal, que saldo_ajuste sea diferente de cero
    RETURN QUERY
    SELECT 
        tsv.anio,
        tsv.mes,
        tsv.bodega_id::BIGINT AS bodega,
        b.descripcion::TEXT AS bodega_desc,
        tsv.producto_id::BIGINT AS producto,
        p.descripcion::TEXT AS producto_desc,
        tsv.saldo_sistema,
        tsv.costo_sistema,
        tsv.saldo_calculado,
        tsv.costo_calculado,
        tsv.saldo_ajuste,
        tsv.costo_ajuste
    FROM tmp_saldo_verificacion tsv
    JOIN inp_bodega b ON b.id = tsv.bodega_id
    JOIN inp_producto p ON p.id = tsv.producto_id
    WHERE tsv.identificador = p_identificador
      AND tsv.usuario_id = p_usuario_id
      AND (
          -- Incluir el período solicitado
          (tsv.anio = p_anio AND tsv.mes = p_mes)
          OR
          -- Incluir períodos posteriores que fueron actualizados
          fn_es_periodo_posterior(tsv.anio, tsv.mes, p_anio, p_mes)
      )
      AND ABS(tsv.saldo_ajuste) > CONSTANT_TOLERANCIA  -- Solo retornar donde saldo_ajuste != 0
    ORDER BY tsv.anio, tsv.mes, tsv.bodega_id, tsv.producto_id;
END;
$$;

