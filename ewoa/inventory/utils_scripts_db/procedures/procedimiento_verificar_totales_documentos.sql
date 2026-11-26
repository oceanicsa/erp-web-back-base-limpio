-- -----------------------------------------------------------------------------
-- Procedimiento de VERIFICACIÓN y RECALCULO de totales de documentos de inventario
-- Verifica y recalcula los totales de los documentos basándose en los items
-- -----------------------------------------------------------------------------

-- -----------------------------------------------------------------------------
-- Función: fn_validar_periodo_abierto
-- Descripción: Valida que el período exista y esté abierto
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_validar_periodo_abierto(
    p_anio INTEGER,
    p_mes INTEGER
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    CONSTANT_ESTADO_CERRADO SMALLINT := 0;
    v_periodo RECORD;
    v_periodo_encontrado BOOLEAN := FALSE;
BEGIN
    -- Validar que el período esté abierto
    FOR v_periodo IN
        SELECT tp.anio, tp.mes, tp.estado
        FROM ttp_periodo tp
        WHERE tp.anio = p_anio::SMALLINT AND tp.mes = p_mes::SMALLINT
    LOOP
        v_periodo_encontrado := TRUE;

        IF v_periodo.estado = CONSTANT_ESTADO_CERRADO THEN
            RAISE EXCEPTION 'El período %-% está cerrado. Debe estar abierto para verificar totales',
                p_anio, p_mes;
        END IF;

        EXIT; -- Solo necesitamos el primer (y único) resultado
    END LOOP;

    IF NOT v_periodo_encontrado THEN
        RAISE EXCEPTION 'El período %-% no existe. Verifique que el período exista en el sistema antes de ejecutar la verificación',
            p_anio, p_mes;
    END IF;
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_verificar_recalcular_totales_documentos
-- Descripción: Verifica y recalcula los totales de documentos de inventario
-- Parámetros:
--   p_anio: Año del período
--   p_mes: Mes del período
--   p_tipos_documento: Array de IDs de tipos de documento
--   p_modo_corregir: TRUE = Verifica y corrige, FALSE = Solo verifica
--   p_usuario_id: ID del usuario que ejecuta
-- Retorna: documentos_revisados, documentos_corregidos
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_verificar_recalcular_totales_documentos(
    p_anio INTEGER,
    p_mes INTEGER,
    p_tipos_documento BIGINT[],
    p_modo_corregir BOOLEAN,
    p_usuario_id BIGINT
)
RETURNS TABLE(
    documentos_revisados BIGINT,
    documentos_corregidos BIGINT
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_documento RECORD;
    v_totales RECORD;
    v_documentos_revisados BIGINT := 0;
    v_documentos_corregidos BIGINT := 0;
    v_tiene_diferencias BOOLEAN;
    v_tot_gran_total_calculado NUMERIC(20, 6);
BEGIN
    -- Validar que se proporcionen tipos de documento
    IF p_tipos_documento IS NULL OR array_length(p_tipos_documento, 1) IS NULL THEN
        RAISE EXCEPTION 'Debe proporcionar al menos un tipo de documento';
    END IF;

    -- Validar período
    PERFORM fn_validar_periodo_abierto(p_anio, p_mes);

    -- Recorrer todos los documentos del período y tipos especificados
    FOR v_documento IN
        SELECT
            d.id,
            d.tot_descuento,
            d.tot_valor_iva,
            d.tot_valor_inc,
            d.tot_valor_ibua,
            d.tot_valor_icui,
            d.tot_valor_licor,
            d.tot_valor_cigarrillo,
            d.tot_gran_total,
            d.valor_total_bolsas,
            d.valor_flete
        FROM inm_documento d
        WHERE d.anio = p_anio::INTEGER
          AND d.mes = p_mes::INTEGER
          AND d.tipo_de_documento_id = ANY(p_tipos_documento)
          AND NOT d.anulado
        ORDER BY d.id
    LOOP
        v_documentos_revisados := v_documentos_revisados + 1;

        -- Calcular totales sumando los items del documento
        SELECT
            COALESCE(SUM(di.tot_descuento), 0) AS tot_descuento,
            COALESCE(SUM(di.tot_valor_iva), 0) AS tot_valor_iva,
            COALESCE(SUM(di.tot_valor_inc), 0) AS tot_valor_inc,
            COALESCE(SUM(di.ibua_valor), 0) AS tot_valor_ibua,
            COALESCE(SUM(di.icui_valor), 0) AS tot_valor_icui,
            COALESCE(SUM(di.licor_valor), 0) AS tot_valor_licor,
            COALESCE(SUM(di.cigarrillo_valor), 0) AS tot_valor_cigarrillo,
            COALESCE(SUM(di.impuesto_icl_valor), 0) AS tot_valor_icl,
            COALESCE(SUM(di.tot_gran_total), 0) AS tot_gran_total_items
        INTO v_totales
        FROM inm_documento_item di
        WHERE di.documento_id = v_documento.id;

        -- Calcular tot_gran_total = suma de items + bolsas + flete
        v_tot_gran_total_calculado := v_totales.tot_gran_total_items
            + COALESCE(v_documento.valor_total_bolsas, 0)
            + COALESCE(v_documento.valor_flete, 0);

        -- Verificar si hay diferencias
        v_tiene_diferencias := FALSE;

        IF ABS(COALESCE(v_documento.tot_descuento, 0) - v_totales.tot_descuento) > 0.000001 THEN
            v_tiene_diferencias := TRUE;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_iva, 0) - v_totales.tot_valor_iva) > 0.000001 THEN
            v_tiene_diferencias := TRUE;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_inc, 0) - v_totales.tot_valor_inc) > 0.000001 THEN
            v_tiene_diferencias := TRUE;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_ibua, 0) - v_totales.tot_valor_ibua) > 0.000001 THEN
            v_tiene_diferencias := TRUE;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_icui, 0) - v_totales.tot_valor_icui) > 0.000001 THEN
            v_tiene_diferencias := TRUE;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_licor, 0) - v_totales.tot_valor_licor) > 0.000001 THEN
            v_tiene_diferencias := TRUE;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_cigarrillo, 0) - v_totales.tot_valor_cigarrillo) > 0.000001 THEN
            v_tiene_diferencias := TRUE;
        END IF;

        -- Nota: tot_valor_icl no existe en inm_documento, solo se calcula de items pero no se guarda en documento

        IF ABS(COALESCE(v_documento.tot_gran_total, 0) - v_tot_gran_total_calculado) > 0.000001 THEN
            v_tiene_diferencias := TRUE;
        END IF;

        -- Si hay diferencias y modo_corregir es TRUE, actualizar el documento
        IF v_tiene_diferencias AND p_modo_corregir THEN
            UPDATE inm_documento
            SET
                tot_descuento = v_totales.tot_descuento,
                tot_valor_iva = v_totales.tot_valor_iva,
                tot_valor_inc = v_totales.tot_valor_inc,
                tot_valor_ibua = v_totales.tot_valor_ibua,
                tot_valor_icui = v_totales.tot_valor_icui,
                tot_valor_licor = v_totales.tot_valor_licor,
                tot_valor_cigarrillo = v_totales.tot_valor_cigarrillo,
                tot_gran_total = v_tot_gran_total_calculado,
                updated_at = NOW()
            WHERE id = v_documento.id;

            -- Nota: tot_valor_icl no existe en inm_documento, solo se calcula de items pero no se guarda en documento

            v_documentos_corregidos := v_documentos_corregidos + 1;
        END IF;
    END LOOP;

    -- Retornar resultados
    documentos_revisados := v_documentos_revisados;
    documentos_corregidos := v_documentos_corregidos;
    RETURN NEXT;
    RETURN;
END;
$$;


-- -----------------------------------------------------------------------------
-- Función: fn_verificar_totales_documentos_detalle
-- Descripción: Retorna el detalle de documentos con diferencias en totales
-- Retorna: tipo_doc_codigo, prefijo, numero, campo, valor_actual, valor_calculado
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_verificar_totales_documentos_detalle(
    p_anio INTEGER,
    p_mes INTEGER,
    p_tipos_documento BIGINT[]
)
RETURNS TABLE(
    tipo_doc_codigo VARCHAR(10),
    prefijo VARCHAR(10),
    numero_documento BIGINT,
    campo VARCHAR(50),
    valor_actual NUMERIC(20, 6),
    valor_calculado NUMERIC(20, 6)
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_documento RECORD;
    v_totales RECORD;
    v_tot_gran_total_calculado NUMERIC(20, 6);
BEGIN
    -- Validar que se proporcionen tipos de documento
    IF p_tipos_documento IS NULL OR array_length(p_tipos_documento, 1) IS NULL THEN
        RAISE EXCEPTION 'Debe proporcionar al menos un tipo de documento';
    END IF;

    -- Validar período
    PERFORM fn_validar_periodo_abierto(p_anio, p_mes);

    -- Recorrer todos los documentos del período y tipos especificados
    FOR v_documento IN
        SELECT
            d.id,
            td.codigo AS tipo_doc_codigo,
            d.prefijo,
            d.numero_documento,
            d.tot_descuento,
            d.tot_valor_iva,
            d.tot_valor_inc,
            d.tot_valor_ibua,
            d.tot_valor_icui,
            d.tot_valor_licor,
            d.tot_valor_cigarrillo,
            d.tot_gran_total,
            d.valor_total_bolsas,
            d.valor_flete
        FROM inm_documento d
        INNER JOIN inp_tipo_documento td ON td.id = d.tipo_de_documento_id
        WHERE d.anio = p_anio::INTEGER
          AND d.mes = p_mes::INTEGER
          AND d.tipo_de_documento_id = ANY(p_tipos_documento)
          AND NOT d.anulado
        ORDER BY td.codigo, d.prefijo, d.numero_documento
    LOOP
        -- Calcular totales sumando los items del documento
        SELECT
            COALESCE(SUM(di.tot_descuento), 0) AS tot_descuento,
            COALESCE(SUM(di.tot_valor_iva), 0) AS tot_valor_iva,
            COALESCE(SUM(di.tot_valor_inc), 0) AS tot_valor_inc,
            COALESCE(SUM(di.ibua_valor), 0) AS tot_valor_ibua,
            COALESCE(SUM(di.icui_valor), 0) AS tot_valor_icui,
            COALESCE(SUM(di.licor_valor), 0) AS tot_valor_licor,
            COALESCE(SUM(di.cigarrillo_valor), 0) AS tot_valor_cigarrillo,
            COALESCE(SUM(di.tot_gran_total), 0) AS tot_gran_total_items
        INTO v_totales
        FROM inm_documento_item di
        WHERE di.documento_id = v_documento.id;

        v_tot_gran_total_calculado := v_totales.tot_gran_total_items
            + COALESCE(v_documento.valor_total_bolsas, 0)
            + COALESCE(v_documento.valor_flete, 0);

        -- Verificar cada campo y retornar si hay diferencia
        IF ABS(COALESCE(v_documento.tot_descuento, 0) - v_totales.tot_descuento) > 0.000001 THEN
            tipo_doc_codigo := v_documento.tipo_doc_codigo;
            prefijo := v_documento.prefijo;
            numero_documento := v_documento.numero_documento;
            campo := 'tot_descuento';
            valor_actual := COALESCE(v_documento.tot_descuento, 0);
            valor_calculado := v_totales.tot_descuento;
            RETURN NEXT;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_iva, 0) - v_totales.tot_valor_iva) > 0.000001 THEN
            tipo_doc_codigo := v_documento.tipo_doc_codigo;
            prefijo := v_documento.prefijo;
            numero_documento := v_documento.numero_documento;
            campo := 'tot_valor_iva';
            valor_actual := COALESCE(v_documento.tot_valor_iva, 0);
            valor_calculado := v_totales.tot_valor_iva;
            RETURN NEXT;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_inc, 0) - v_totales.tot_valor_inc) > 0.000001 THEN
            tipo_doc_codigo := v_documento.tipo_doc_codigo;
            prefijo := v_documento.prefijo;
            numero_documento := v_documento.numero_documento;
            campo := 'tot_valor_inc';
            valor_actual := COALESCE(v_documento.tot_valor_inc, 0);
            valor_calculado := v_totales.tot_valor_inc;
            RETURN NEXT;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_ibua, 0) - v_totales.tot_valor_ibua) > 0.000001 THEN
            tipo_doc_codigo := v_documento.tipo_doc_codigo;
            prefijo := v_documento.prefijo;
            numero_documento := v_documento.numero_documento;
            campo := 'tot_valor_ibua';
            valor_actual := COALESCE(v_documento.tot_valor_ibua, 0);
            valor_calculado := v_totales.tot_valor_ibua;
            RETURN NEXT;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_icui, 0) - v_totales.tot_valor_icui) > 0.000001 THEN
            tipo_doc_codigo := v_documento.tipo_doc_codigo;
            prefijo := v_documento.prefijo;
            numero_documento := v_documento.numero_documento;
            campo := 'tot_valor_icui';
            valor_actual := COALESCE(v_documento.tot_valor_icui, 0);
            valor_calculado := v_totales.tot_valor_icui;
            RETURN NEXT;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_licor, 0) - v_totales.tot_valor_licor) > 0.000001 THEN
            tipo_doc_codigo := v_documento.tipo_doc_codigo;
            prefijo := v_documento.prefijo;
            numero_documento := v_documento.numero_documento;
            campo := 'tot_valor_licor';
            valor_actual := COALESCE(v_documento.tot_valor_licor, 0);
            valor_calculado := v_totales.tot_valor_licor;
            RETURN NEXT;
        END IF;

        IF ABS(COALESCE(v_documento.tot_valor_cigarrillo, 0) - v_totales.tot_valor_cigarrillo) > 0.000001 THEN
            tipo_doc_codigo := v_documento.tipo_doc_codigo;
            prefijo := v_documento.prefijo;
            numero_documento := v_documento.numero_documento;
            campo := 'tot_valor_cigarrillo';
            valor_actual := COALESCE(v_documento.tot_valor_cigarrillo, 0);
            valor_calculado := v_totales.tot_valor_cigarrillo;
            RETURN NEXT;
        END IF;

        IF ABS(COALESCE(v_documento.tot_gran_total, 0) - v_tot_gran_total_calculado) > 0.000001 THEN
            tipo_doc_codigo := v_documento.tipo_doc_codigo;
            prefijo := v_documento.prefijo;
            numero_documento := v_documento.numero_documento;
            campo := 'tot_gran_total';
            valor_actual := COALESCE(v_documento.tot_gran_total, 0);
            valor_calculado := v_tot_gran_total_calculado;
            RETURN NEXT;
        END IF;
    END LOOP;

    RETURN;
END;
$$;
