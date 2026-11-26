-- -----------------------------------------------------------------------------
-- Verificación y corrección de saldos CxC (inm_documento_cxc / cce_saldo_cxc)
-- Reglas alineadas con fn_cxc_aplicar_movimiento_documento y valores iniciales
-- por clase de documento (interfaz CxC).
-- FV (clase 1): saldo_base = valor_factura + ND - NC (notas aplicadas en la factura origen).
-- NC (clase 2) / ND (clase 3) propias: solo su valor de nota (fila stub de interfaz = 0).
-- Requiere en la misma BD: public.fn_validar_periodo_abierto (script de inventario)
-- y funciones de procedimiento_saldo_cxc.sql (fn_cxc_sync_saldo_periodos, etc.).
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION public.fn_verificar_saldos_cxc_detalle(
    p_anio INTEGER,
    p_mes INTEGER,
    p_documento_ids BIGINT[]
)
RETURNS TABLE(
    tipo_linea TEXT,
    documento_id BIGINT,
    clase_documento INTEGER,
    prefijo VARCHAR(10),
    numero_documento INTEGER,
    saldo_registrado NUMERIC(20, 6),
    saldo_calculado NUMERIC(20, 6),
    diferencia NUMERIC(20, 6),
    anio_periodo SMALLINT,
    mes_periodo SMALLINT
)
LANGUAGE sql
AS $$
    WITH base_docs AS (
        SELECT
            c.documento_id,
            c.saldo AS saldo_cxc_registrado,
            t.clase_documento,
            d.prefijo,
            d.numero_documento,
            d.fecha,
            CASE t.clase_documento
                WHEN 2 THEN COALESCE(c.valor_notas_credito, 0)
                WHEN 3 THEN COALESCE(c.valor_notas_debito, 0)
                ELSE
                    COALESCE(c.valor_factura, 0)
                    + COALESCE(c.valor_notas_debito, 0)
                    - COALESCE(c.valor_notas_credito, 0)
            END AS saldo_base,
            d.anulado
        FROM inm_documento_cxc c
        INNER JOIN inm_documento d ON d.id = c.documento_id
        INNER JOIN inp_tipo_documento t ON t.id = d.tipo_de_documento_id
        WHERE COALESCE(d.anulado, FALSE) = FALSE
          AND d.anio = p_anio::INTEGER
          AND d.mes = p_mes::INTEGER
          AND (
              p_documento_ids IS NULL
              OR COALESCE(cardinality(p_documento_ids), 0) = 0
              OR c.documento_id = ANY(p_documento_ids)
          )
    ),
    deltas AS (
        SELECT
            rfp.documento_id,
            COALESCE(
                SUM(
                    COALESCE(rfp.valor_pagado, 0)
                    * public.fn_cxc_factor_por_clase(t.clase_documento)
                ),
                0
            ) AS delta_aplicaciones
        FROM ccm_recibo_factura_pagada rfp
        INNER JOIN ccm_recibo_caja r ON r.id = rfp.recibo_caja_id
        INNER JOIN inm_documento d ON d.id = rfp.documento_id
        INNER JOIN inp_tipo_documento t ON t.id = d.tipo_de_documento_id
        WHERE COALESCE(r.anulado, FALSE) = FALSE
          AND rfp.documento_id IN (SELECT documento_id FROM base_docs)
        GROUP BY rfp.documento_id
    ),
    esperados AS (
        SELECT
            b.documento_id,
            b.clase_documento,
            b.prefijo,
            b.numero_documento,
            b.saldo_cxc_registrado,
            GREATEST(
                COALESCE(b.saldo_base, 0) + COALESCE(d.delta_aplicaciones, 0),
                0::NUMERIC
            ) AS saldo_calculado
        FROM base_docs b
        LEFT JOIN deltas d ON d.documento_id = b.documento_id
    )
    SELECT
        'documento_cxc'::TEXT AS tipo_linea,
        e.documento_id,
        e.clase_documento,
        e.prefijo::VARCHAR(10),
        e.numero_documento,
        e.saldo_cxc_registrado AS saldo_registrado,
        e.saldo_calculado AS saldo_calculado,
        (e.saldo_cxc_registrado - e.saldo_calculado) AS diferencia,
        NULL::SMALLINT AS anio_periodo,
        NULL::SMALLINT AS mes_periodo
    FROM esperados e
    WHERE e.saldo_cxc_registrado IS DISTINCT FROM e.saldo_calculado

    UNION ALL

    SELECT
        'saldo_cxc_mensual'::TEXT,
        s.documento_id,
        t.clase_documento,
        d.prefijo::VARCHAR(10),
        d.numero_documento,
        s.saldo AS saldo_registrado,
        c.saldo AS saldo_calculado,
        (s.saldo - c.saldo) AS diferencia,
        s.anio::SMALLINT,
        s.mes::SMALLINT
    FROM cce_saldo_cxc s
    INNER JOIN inm_documento_cxc c ON c.documento_id = s.documento_id
    INNER JOIN inm_documento d ON d.id = s.documento_id
    INNER JOIN inp_tipo_documento t ON t.id = d.tipo_de_documento_id
    WHERE COALESCE(d.anulado, FALSE) = FALSE
      AND d.anio = p_anio::INTEGER
      AND d.mes = p_mes::INTEGER
      AND (
          p_documento_ids IS NULL
          OR COALESCE(cardinality(p_documento_ids), 0) = 0
          OR s.documento_id = ANY(p_documento_ids)
      )
      AND s.saldo IS DISTINCT FROM c.saldo;
$$;


CREATE OR REPLACE FUNCTION public.fn_verificar_recalcular_saldos_cxc(
    p_anio INTEGER,
    p_mes INTEGER,
    p_documento_ids BIGINT[],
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
    v_revisados BIGINT := 0;
    v_corregidos BIGINT := 0;
    v_doc RECORD;
    v_saldo_base NUMERIC(20, 6);
    v_delta NUMERIC(20, 6);
    v_calc NUMERIC(20, 6);
    v_calc_raw NUMERIC(20, 6);
    v_fecha DATE;
BEGIN
    -- p_usuario_id: firma alineada con la API Python; sin uso en esta versión (reservado p. ej. para trazas en BD).
    PERFORM public.fn_validar_periodo_abierto(p_anio, p_mes);

    -- Total de documentos con diferencia detectada al inicio del proceso.
    -- Evita sub-reportar documentos_corregidos cuando solo se corrige cce_saldo_cxc.
    SELECT COUNT(DISTINCT x.documento_id)::BIGINT
    INTO v_corregidos
    FROM public.fn_verificar_saldos_cxc_detalle(
        p_anio,
        p_mes,
        p_documento_ids
    ) x;

    -- Deltas de aplicaciones (recibos) por documento, una sola agregación (evita N consultas en el bucle).
    DROP TABLE IF EXISTS pg_temp._tmp_cxc_recibo_deltas;
    CREATE TEMP TABLE _tmp_cxc_recibo_deltas
    ON COMMIT DROP
    AS
    SELECT
        rfp.documento_id,
        COALESCE(
            SUM(
                COALESCE(rfp.valor_pagado, 0)
                * public.fn_cxc_factor_por_clase(t.clase_documento)
            ),
            0
        )::NUMERIC(20, 6) AS delta
    FROM ccm_recibo_factura_pagada rfp
    INNER JOIN ccm_recibo_caja r ON r.id = rfp.recibo_caja_id
    INNER JOIN inm_documento d ON d.id = rfp.documento_id
    INNER JOIN inp_tipo_documento t ON t.id = d.tipo_de_documento_id
    WHERE COALESCE(r.anulado, FALSE) = FALSE
      AND rfp.documento_id IN (
          SELECT c.documento_id
          FROM inm_documento_cxc c
          INNER JOIN inm_documento d2 ON d2.id = c.documento_id
          INNER JOIN inp_tipo_documento t2 ON t2.id = d2.tipo_de_documento_id
          WHERE COALESCE(d2.anulado, FALSE) = FALSE
            AND d2.anio = p_anio::INTEGER
            AND d2.mes = p_mes::INTEGER
            AND (
                p_documento_ids IS NULL
                OR COALESCE(cardinality(p_documento_ids), 0) = 0
                OR c.documento_id = ANY(p_documento_ids)
            )
      )
    GROUP BY rfp.documento_id;
    CREATE INDEX _tmp_cxc_recibo_deltas_doc
        ON _tmp_cxc_recibo_deltas (documento_id);

    FOR v_doc IN
        SELECT
            c.documento_id,
            c.saldo AS saldo_actual,
            t.clase_documento,
            d.fecha,
            CASE t.clase_documento
                WHEN 2 THEN COALESCE(c.valor_notas_credito, 0)
                WHEN 3 THEN COALESCE(c.valor_notas_debito, 0)
                ELSE
                    COALESCE(c.valor_factura, 0)
                    + COALESCE(c.valor_notas_debito, 0)
                    - COALESCE(c.valor_notas_credito, 0)
            END AS saldo_base
        FROM inm_documento_cxc c
        INNER JOIN inm_documento d ON d.id = c.documento_id
        INNER JOIN inp_tipo_documento t ON t.id = d.tipo_de_documento_id
        WHERE COALESCE(d.anulado, FALSE) = FALSE
          AND d.anio = p_anio::INTEGER
          AND d.mes = p_mes::INTEGER
          AND (
              p_documento_ids IS NULL
              OR COALESCE(cardinality(p_documento_ids), 0) = 0
              OR c.documento_id = ANY(p_documento_ids)
          )
        ORDER BY c.documento_id
    LOOP
        v_revisados := v_revisados + 1;
        v_saldo_base := v_doc.saldo_base;
        v_fecha := v_doc.fecha;

        SELECT COALESCE(
            (
                SELECT t.delta
                FROM _tmp_cxc_recibo_deltas t
                WHERE t.documento_id = v_doc.documento_id
            ),
            0
        ) INTO v_delta;

        v_calc_raw := COALESCE(v_saldo_base, 0) + COALESCE(v_delta, 0);
        IF v_calc_raw < 0 THEN
            RAISE EXCEPTION
                'Saldo recalculado negativo no permitido para documento_id=%: %',
                v_doc.documento_id,
                v_calc_raw
                USING ERRCODE = '22003';
        END IF;
        v_calc := v_calc_raw;

        IF v_doc.saldo_actual IS DISTINCT FROM v_calc THEN
            IF COALESCE(p_modo_corregir, FALSE) THEN
                UPDATE inm_documento_cxc
                SET saldo = v_calc,
                    updated_at = NOW()
                WHERE documento_id = v_doc.documento_id;

                PERFORM public.fn_cxc_sync_saldo_periodos(
                    v_doc.documento_id,
                    v_fecha,
                    v_calc
                );

            END IF;
        END IF;
    END LOOP;

    IF COALESCE(p_modo_corregir, FALSE) THEN
        UPDATE cce_saldo_cxc s
        SET saldo = c.saldo,
            updated_at = NOW()
        FROM inm_documento_cxc c
        INNER JOIN inm_documento d ON d.id = c.documento_id
        WHERE s.documento_id = c.documento_id
          AND COALESCE(d.anulado, FALSE) = FALSE
          AND d.anio = p_anio::INTEGER
          AND d.mes = p_mes::INTEGER
          AND (
              p_documento_ids IS NULL
              OR COALESCE(cardinality(p_documento_ids), 0) = 0
              OR s.documento_id = ANY(p_documento_ids)
          )
          AND s.saldo IS DISTINCT FROM c.saldo;
    END IF;

    RETURN QUERY
    SELECT v_revisados, v_corregidos;
END;
$$;
