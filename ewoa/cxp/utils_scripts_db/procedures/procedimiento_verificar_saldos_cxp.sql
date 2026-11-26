-- -----------------------------------------------------------------------------
-- Verificación y corrección de saldos CxP (inm_documento_cxp / cpe_saldo_cxp)
-- FC (clase 4): saldo_base = valor_obligacion + ND - NC (notas aplicadas en la factura origen).
-- NC (clase 5) / ND (clase 6) propias: solo su valor de nota (fila stub de interfaz = 0).
-- Requiere en la misma BD:
--   - public.fn_validar_periodo_abierto
--   - funciones de procedimiento_saldo_cxp.sql
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION public.fn_verificar_recalcular_saldos_cxp(
    p_anio INTEGER,
    p_mes INTEGER,
    p_bodega_id BIGINT,
    p_corregir_saldos BOOLEAN,
    p_identificador TEXT,
    p_usuario_id BIGINT
)
RETURNS TABLE(
    anio INTEGER,
    mes INTEGER,
    bodega BIGINT,
    bodega_desc TEXT,
    obligacion BIGINT,
    obligacion_prefijo VARCHAR(10),
    obligacion_numero INTEGER,
    saldo_sistema NUMERIC(20, 6),
    saldo_calculado NUMERIC(20, 6),
    saldo_ajuste NUMERIC(20, 6)
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_doc RECORD;
    v_delta NUMERIC(20, 6);
    v_saldo_base NUMERIC(20, 6);
    v_calc_raw NUMERIC(20, 6);
    v_calc NUMERIC(20, 6);
    v_idf TEXT;
BEGIN
    -- p_usuario_id reservado para trazabilidad futura en BD.
    PERFORM public.fn_validar_periodo_abierto(p_anio, p_mes);
    v_idf := NULLIF(TRIM(COALESCE(p_identificador, '')), '');

    DROP TABLE IF EXISTS pg_temp._tmp_cxp_deltas;
    CREATE TEMP TABLE _tmp_cxp_deltas
    ON COMMIT DROP
    AS
    SELECT
        op.documento_id,
        COALESCE(
            SUM(
                COALESCE(op.valor_pagado, 0)
                * public.fn_cxp_factor_por_clase(td.clase_documento)
            ),
            0
        )::NUMERIC(20, 6) AS delta_aplicaciones
    FROM cpm_egreso_obligacion_pagada op
    INNER JOIN cpm_egreso_pago ep ON ep.id = op.egreso_pago_id
    INNER JOIN inm_documento d ON d.id = op.documento_id
    INNER JOIN inp_tipo_documento td ON td.id = d.tipo_de_documento_id
    WHERE COALESCE(ep.anulado, FALSE) = FALSE
      AND (p_bodega_id IS NULL OR ep.bodega_id = p_bodega_id)
      AND EXISTS (
          SELECT 1
          FROM inm_documento_cxp c2
          INNER JOIN inm_documento d2 ON d2.id = c2.documento_id
          WHERE c2.documento_id = op.documento_id
            AND COALESCE(d2.anulado, FALSE) = FALSE
            AND d2.anio = p_anio::INTEGER
            AND d2.mes = p_mes::INTEGER
            AND (
                p_bodega_id IS NULL
                OR EXISTS (
                    SELECT 1
                    FROM cpm_egreso_obligacion_pagada opf
                    INNER JOIN cpm_egreso_pago epf ON epf.id = opf.egreso_pago_id
                    WHERE opf.documento_id = c2.documento_id
                      AND COALESCE(epf.anulado, FALSE) = FALSE
                      AND epf.bodega_id = p_bodega_id
                )
            )
      )
    GROUP BY op.documento_id;
    CREATE INDEX _tmp_cxp_deltas_doc ON _tmp_cxp_deltas (documento_id);

    DROP TABLE IF EXISTS pg_temp._tmp_cxp_diff;
    CREATE TEMP TABLE _tmp_cxp_diff (
        anio INTEGER,
        mes INTEGER,
        bodega BIGINT,
        bodega_desc TEXT,
        obligacion BIGINT,
        obligacion_prefijo VARCHAR(10),
        obligacion_numero INTEGER,
        saldo_sistema NUMERIC(20, 6),
        saldo_calculado NUMERIC(20, 6),
        saldo_ajuste NUMERIC(20, 6),
        fecha_doc DATE
    ) ON COMMIT DROP;

    FOR v_doc IN
        SELECT
            c.documento_id,
            c.saldo AS saldo_actual,
            d.prefijo,
            d.numero_documento,
            d.fecha,
            eg.bodega_id,
            eg.bodega_desc,
            CASE td.clase_documento
                WHEN 5 THEN COALESCE(c.valor_notas_credito, 0)
                WHEN 6 THEN COALESCE(c.valor_notas_debito, 0)
                ELSE
                    COALESCE(c.valor_obligacion, 0)
                    + COALESCE(c.valor_notas_debito, 0)
                    - COALESCE(c.valor_notas_credito, 0)
            END AS saldo_base
        FROM inm_documento_cxp c
        INNER JOIN inm_documento d ON d.id = c.documento_id
        INNER JOIN inp_tipo_documento td ON td.id = d.tipo_de_documento_id
        LEFT JOIN LATERAL (
            SELECT
                ep.bodega_id,
                COALESCE(b.descripcion, '') AS bodega_desc
            FROM cpm_egreso_obligacion_pagada op
            INNER JOIN cpm_egreso_pago ep ON ep.id = op.egreso_pago_id
            LEFT JOIN inp_bodega b ON b.id = ep.bodega_id
            WHERE op.documento_id = c.documento_id
              AND COALESCE(ep.anulado, FALSE) = FALSE
              AND (p_bodega_id IS NULL OR ep.bodega_id = p_bodega_id)
            ORDER BY ep.fecha DESC, ep.id DESC
            LIMIT 1
        ) eg ON TRUE
        WHERE COALESCE(d.anulado, FALSE) = FALSE
          AND d.anio = p_anio::INTEGER
          AND d.mes = p_mes::INTEGER
          AND (
              p_bodega_id IS NULL
              OR EXISTS (
                  SELECT 1
                  FROM cpm_egreso_obligacion_pagada opf
                  INNER JOIN cpm_egreso_pago epf ON epf.id = opf.egreso_pago_id
                  WHERE opf.documento_id = c.documento_id
                    AND COALESCE(epf.anulado, FALSE) = FALSE
                    AND epf.bodega_id = p_bodega_id
              )
          )
        ORDER BY c.documento_id
    LOOP
        SELECT COALESCE(
            (
                SELECT t.delta_aplicaciones
                FROM _tmp_cxp_deltas t
                WHERE t.documento_id = v_doc.documento_id
            ),
            0
        ) INTO v_delta;

        v_saldo_base := COALESCE(v_doc.saldo_base, 0);
        v_calc_raw := v_saldo_base + COALESCE(v_delta, 0);
        IF v_calc_raw < 0 THEN
            RAISE EXCEPTION
                'Saldo recalculado negativo no permitido para documento_id=%: %',
                v_doc.documento_id,
                v_calc_raw
                USING ERRCODE = '22003';
        END IF;
        v_calc := v_calc_raw;

        IF v_doc.saldo_actual IS DISTINCT FROM v_calc THEN
            INSERT INTO _tmp_cxp_diff (
                anio,
                mes,
                bodega,
                bodega_desc,
                obligacion,
                obligacion_prefijo,
                obligacion_numero,
                saldo_sistema,
                saldo_calculado,
                saldo_ajuste,
                fecha_doc
            )
            VALUES (
                p_anio,
                p_mes,
                v_doc.bodega_id,
                COALESCE(v_doc.bodega_desc, ''),
                v_doc.documento_id,
                v_doc.prefijo,
                v_doc.numero_documento,
                v_doc.saldo_actual,
                v_calc,
                (v_calc - v_doc.saldo_actual),
                v_doc.fecha
            );

            IF COALESCE(p_corregir_saldos, FALSE) THEN
                UPDATE inm_documento_cxp
                SET saldo = v_calc,
                    updated_at = NOW()
                WHERE documento_id = v_doc.documento_id;

                PERFORM public.fn_cxp_sync_saldo_periodos(
                    v_doc.documento_id,
                    v_doc.fecha,
                    v_calc
                );
            END IF;
        END IF;
    END LOOP;

    -- Incluir desfase mensual (cpe_saldo_cxp vs inm_documento_cxp) cuando el saldo del
    -- documento ya coincide con el recálculo por aplicaciones.
    FOR v_doc IN
        SELECT
            c.documento_id,
            c.saldo AS saldo_actual,
            s.saldo AS saldo_cpe_mes,
            d.prefijo,
            d.numero_documento,
            d.fecha,
            eg.bodega_id,
            eg.bodega_desc,
            CASE td.clase_documento
                WHEN 5 THEN COALESCE(c.valor_notas_credito, 0)
                WHEN 6 THEN COALESCE(c.valor_notas_debito, 0)
                ELSE
                    COALESCE(c.valor_obligacion, 0)
                    + COALESCE(c.valor_notas_debito, 0)
                    - COALESCE(c.valor_notas_credito, 0)
            END AS saldo_base
        FROM cpe_saldo_cxp s
        INNER JOIN inm_documento_cxp c ON c.documento_id = s.documento_id
        INNER JOIN inm_documento d ON d.id = c.documento_id
        INNER JOIN inp_tipo_documento td ON td.id = d.tipo_de_documento_id
        LEFT JOIN LATERAL (
            SELECT
                ep.bodega_id,
                COALESCE(b.descripcion, '') AS bodega_desc
            FROM cpm_egreso_obligacion_pagada op
            INNER JOIN cpm_egreso_pago ep ON ep.id = op.egreso_pago_id
            LEFT JOIN inp_bodega b ON b.id = ep.bodega_id
            WHERE op.documento_id = c.documento_id
              AND COALESCE(ep.anulado, FALSE) = FALSE
              AND (p_bodega_id IS NULL OR ep.bodega_id = p_bodega_id)
            ORDER BY ep.fecha DESC, ep.id DESC
            LIMIT 1
        ) eg ON TRUE
        WHERE s.anio = p_anio::INTEGER
          AND s.mes = p_mes::INTEGER
          AND COALESCE(d.anulado, FALSE) = FALSE
          AND d.anio = p_anio::INTEGER
          AND d.mes = p_mes::INTEGER
          AND s.saldo IS DISTINCT FROM c.saldo
          AND (
              p_bodega_id IS NULL
              OR EXISTS (
                  SELECT 1
                  FROM cpm_egreso_obligacion_pagada opf
                  INNER JOIN cpm_egreso_pago epf ON epf.id = opf.egreso_pago_id
                  WHERE opf.documento_id = c.documento_id
                    AND COALESCE(epf.anulado, FALSE) = FALSE
                    AND epf.bodega_id = p_bodega_id
              )
          )
          AND NOT EXISTS (
              SELECT 1
              FROM _tmp_cxp_diff t
              WHERE t.obligacion = c.documento_id
          )
        ORDER BY c.documento_id
    LOOP
        SELECT COALESCE(
            (
                SELECT t.delta_aplicaciones
                FROM _tmp_cxp_deltas t
                WHERE t.documento_id = v_doc.documento_id
            ),
            0
        ) INTO v_delta;

        v_saldo_base := COALESCE(v_doc.saldo_base, 0);
        v_calc_raw := v_saldo_base + COALESCE(v_delta, 0);
        IF v_calc_raw < 0 THEN
            RAISE EXCEPTION
                'Saldo recalculado negativo no permitido para documento_id=%: %',
                v_doc.documento_id,
                v_calc_raw
                USING ERRCODE = '22003';
        END IF;
        v_calc := v_calc_raw;

        IF v_doc.saldo_actual IS NOT DISTINCT FROM v_calc THEN
            INSERT INTO _tmp_cxp_diff (
                anio,
                mes,
                bodega,
                bodega_desc,
                obligacion,
                obligacion_prefijo,
                obligacion_numero,
                saldo_sistema,
                saldo_calculado,
                saldo_ajuste,
                fecha_doc
            )
            VALUES (
                p_anio,
                p_mes,
                v_doc.bodega_id,
                COALESCE(v_doc.bodega_desc, ''),
                v_doc.documento_id,
                v_doc.prefijo,
                v_doc.numero_documento,
                v_doc.saldo_cpe_mes,
                v_doc.saldo_actual,
                (v_doc.saldo_actual - v_doc.saldo_cpe_mes),
                v_doc.fecha
            );
        END IF;
    END LOOP;

    IF COALESCE(p_corregir_saldos, FALSE) THEN
        UPDATE cpe_saldo_cxp s
        SET saldo = c.saldo,
            updated_at = NOW()
        FROM inm_documento_cxp c
        INNER JOIN inm_documento d ON d.id = c.documento_id
        WHERE s.documento_id = c.documento_id
          AND COALESCE(d.anulado, FALSE) = FALSE
          AND d.anio = p_anio::INTEGER
          AND d.mes = p_mes::INTEGER
          AND (
              p_bodega_id IS NULL
              OR EXISTS (
                  SELECT 1
                  FROM cpm_egreso_obligacion_pagada op
                  INNER JOIN cpm_egreso_pago ep ON ep.id = op.egreso_pago_id
                  WHERE op.documento_id = s.documento_id
                    AND COALESCE(ep.anulado, FALSE) = FALSE
                    AND ep.bodega_id = p_bodega_id
              )
          )
          AND s.saldo IS DISTINCT FROM c.saldo;
    END IF;

    RETURN QUERY
    SELECT
        t.anio,
        t.mes,
        t.bodega,
        t.bodega_desc,
        t.obligacion,
        t.obligacion_prefijo,
        t.obligacion_numero,
        t.saldo_sistema,
        t.saldo_calculado,
        t.saldo_ajuste
    FROM _tmp_cxp_diff t
    ORDER BY t.bodega_desc, t.obligacion_prefijo, t.obligacion_numero;
END;
$$;
