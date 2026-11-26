-- -----------------------------------------------------------------------------
-- Verificación y organización de saldos contables (cte_saldo_contable)
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION public.fn_limpiar_tmp_saldo_contabilidad_verificacion()
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
    DELETE FROM tmp_saldo_contabilidad_verificacion
    WHERE created_at < (NOW() - INTERVAL '7 days');
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_ct_limpiar_saldos_contables_invalidos(
    p_anio INTEGER,
    p_mes INTEGER,
    p_cuenta_contable_id BIGINT DEFAULT NULL
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
    DELETE FROM cte_saldo_contable s
    USING ctp_plan_de_cuentas p
    WHERE s.cuenta_contable_id = p.id
      AND s.anio = p_anio
      AND s.mes = p_mes
      AND p.tipo_cuenta = 'M'
      AND (p_cuenta_contable_id IS NULL OR s.cuenta_contable_id = p_cuenta_contable_id);

    DELETE FROM cte_saldo_contable s
    USING ctp_plan_de_cuentas p
    WHERE s.cuenta_contable_id = p.id
      AND s.anio = p_anio
      AND s.mes = p_mes
      AND NOT COALESCE(p.requiere_nit, FALSE)
      AND s.tercero_id IS NOT NULL
      AND (p_cuenta_contable_id IS NULL OR s.cuenta_contable_id = p_cuenta_contable_id);

    DELETE FROM cte_saldo_contable s
    USING ctp_plan_de_cuentas p
    WHERE s.cuenta_contable_id = p.id
      AND s.anio = p_anio
      AND s.mes = p_mes
      AND NOT COALESCE(p.requiere_centro_costo, FALSE)
      AND s.centro_costo_id IS NOT NULL
      AND (p_cuenta_contable_id IS NULL OR s.cuenta_contable_id = p_cuenta_contable_id);
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_ct_recascade_saldos_posteriores(
    p_anio INTEGER,
    p_mes INTEGER,
    p_cuenta_contable_id BIGINT,
    p_tercero_id BIGINT,
    p_centro_costo_id BIGINT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_rec RECORD;
    v_prev_final NUMERIC(21, 6);
BEGIN
    SELECT fn_ct_saldo_final_periodo(
        COALESCE(s.saldo_anterior, 0),
        COALESCE(s.total_debitos, 0),
        COALESCE(s.total_creditos, 0)
    )
    INTO v_prev_final
    FROM cte_saldo_contable s
    WHERE s.anio = p_anio
      AND s.mes = p_mes
      AND s.cuenta_contable_id = p_cuenta_contable_id
      AND s.tercero_id IS NOT DISTINCT FROM p_tercero_id
      AND s.centro_costo_id IS NOT DISTINCT FROM p_centro_costo_id;

    IF NOT FOUND THEN
        RETURN;
    END IF;

    FOR v_rec IN
        SELECT s.id, s.total_debitos, s.total_creditos
        FROM cte_saldo_contable s
        WHERE s.cuenta_contable_id = p_cuenta_contable_id
          AND s.tercero_id IS NOT DISTINCT FROM p_tercero_id
          AND s.centro_costo_id IS NOT DISTINCT FROM p_centro_costo_id
          AND (s.anio > p_anio OR (s.anio = p_anio AND s.mes > p_mes))
        ORDER BY s.anio, s.mes
    LOOP
        UPDATE cte_saldo_contable
        SET saldo_anterior = COALESCE(v_prev_final, 0),
            updated_at = NOW()
        WHERE id = v_rec.id;

        v_prev_final := fn_ct_saldo_final_periodo(
            COALESCE(v_prev_final, 0),
            COALESCE(v_rec.total_debitos, 0),
            COALESCE(v_rec.total_creditos, 0)
        );
    END LOOP;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_verificar_organizar_saldos_contables(
    p_anio INTEGER,
    p_mes INTEGER,
    p_cuenta_contable_id BIGINT DEFAULT NULL,
    p_modo TEXT DEFAULT 'Verificar',
    p_identificador TEXT DEFAULT NULL,
    p_usuario_id BIGINT DEFAULT NULL
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_modo_organizar BOOLEAN;
    v_tolerancia NUMERIC(21, 6) := 0.000001;
    v_clave RECORD;
    v_prev_anio INTEGER;
    v_prev_mes INTEGER;
    v_req_nit BOOLEAN;
    v_req_cc BOOLEAN;
    v_sys_sa NUMERIC(21, 6);
    v_sys_deb NUMERIC(21, 6);
    v_sys_cred NUMERIC(21, 6);
    v_calc_sa NUMERIC(21, 6);
    v_calc_deb NUMERIC(21, 6);
    v_calc_cred NUMERIC(21, 6);
    v_adj_sa NUMERIC(21, 6);
    v_adj_deb NUMERIC(21, 6);
    v_adj_cred NUMERIC(21, 6);
    v_final_sys NUMERIC(21, 6);
    v_final_calc NUMERIC(21, 6);
    v_final_adj NUMERIC(21, 6);
    v_row_id BIGINT;
BEGIN
    v_modo_organizar := LOWER(TRIM(COALESCE(p_modo, ''))) = 'verificar y organizar';

    IF v_modo_organizar THEN
        PERFORM fn_ct_limpiar_saldos_contables_invalidos(
            p_anio,
            p_mes,
            p_cuenta_contable_id
        );
    END IF;

    FOR v_clave IN
        WITH mov_keys AS (
            SELECT
                i.cuenta_contable_id,
                CASE
                    WHEN COALESCE(p.requiere_nit, FALSE) THEN i.tercero_id
                    ELSE NULL
                END AS tercero_id,
                CASE
                    WHEN COALESCE(p.requiere_centro_costo, FALSE) THEN i.centro_costo_id
                    ELSE NULL
                END AS centro_costo_id
            FROM ctm_documento_item i
            INNER JOIN ctm_documento d ON d.id = i.documento_id
            INNER JOIN ctp_plan_de_cuentas p ON p.id = i.cuenta_contable_id
            WHERE d.anio = p_anio
              AND d.mes = p_mes
              AND NOT COALESCE(d.anulado, FALSE)
              AND p.tipo_cuenta = 'D'
              AND (
                  p_cuenta_contable_id IS NULL
                  OR i.cuenta_contable_id = p_cuenta_contable_id
              )
        ),
        movimientos AS (
            SELECT DISTINCT
                cuenta_contable_id,
                tercero_id,
                centro_costo_id
            FROM mov_keys
        ),
        saldos AS (
            SELECT DISTINCT
                s.cuenta_contable_id,
                CASE
                    WHEN COALESCE(p.requiere_nit, FALSE) THEN s.tercero_id
                    ELSE NULL
                END AS tercero_id,
                CASE
                    WHEN COALESCE(p.requiere_centro_costo, FALSE) THEN s.centro_costo_id
                    ELSE NULL
                END AS centro_costo_id
            FROM cte_saldo_contable s
            INNER JOIN ctp_plan_de_cuentas p ON p.id = s.cuenta_contable_id
            WHERE s.anio = p_anio
              AND s.mes = p_mes
              AND p.tipo_cuenta = 'D'
              AND (
                  p_cuenta_contable_id IS NULL
                  OR s.cuenta_contable_id = p_cuenta_contable_id
              )
        )
        SELECT cuenta_contable_id, tercero_id, centro_costo_id
        FROM movimientos
        UNION
        SELECT cuenta_contable_id, tercero_id, centro_costo_id
        FROM saldos
    LOOP
        SELECT
            COALESCE(p.requiere_nit, FALSE),
            COALESCE(p.requiere_centro_costo, FALSE)
        INTO v_req_nit, v_req_cc
        FROM ctp_plan_de_cuentas p
        WHERE p.id = v_clave.cuenta_contable_id;

        SELECT pa.anio, pa.mes
        INTO v_prev_anio, v_prev_mes
        FROM fn_ct_periodo_anterior(p_anio, p_mes) pa;

        v_calc_sa := 0;
        SELECT fn_ct_saldo_final_periodo(
            COALESCE(SUM(s.saldo_anterior), 0),
            COALESCE(SUM(s.total_debitos), 0),
            COALESCE(SUM(s.total_creditos), 0)
        )
        INTO v_calc_sa
        FROM cte_saldo_contable s
        WHERE s.anio = v_prev_anio
          AND s.mes = v_prev_mes
          AND s.cuenta_contable_id = v_clave.cuenta_contable_id
          AND (
              (v_req_nit AND s.tercero_id IS NOT DISTINCT FROM v_clave.tercero_id)
              OR NOT v_req_nit
          )
          AND (
              (v_req_cc AND s.centro_costo_id IS NOT DISTINCT FROM v_clave.centro_costo_id)
              OR NOT v_req_cc
          );

        IF NOT FOUND THEN
            v_calc_sa := 0;
        END IF;

        SELECT
            COALESCE(SUM(
                CASE WHEN i.debito_credito = 'D' THEN i.valor_movimiento ELSE 0 END
            ), 0),
            COALESCE(SUM(
                CASE WHEN i.debito_credito = 'C' THEN i.valor_movimiento ELSE 0 END
            ), 0)
        INTO v_calc_deb, v_calc_cred
        FROM ctm_documento_item i
        INNER JOIN ctm_documento d ON d.id = i.documento_id
        WHERE d.anio = p_anio
          AND d.mes = p_mes
          AND NOT COALESCE(d.anulado, FALSE)
          AND i.cuenta_contable_id = v_clave.cuenta_contable_id
          AND (
              (v_req_nit AND i.tercero_id IS NOT DISTINCT FROM v_clave.tercero_id)
              OR NOT v_req_nit
          )
          AND (
              (v_req_cc AND i.centro_costo_id IS NOT DISTINCT FROM v_clave.centro_costo_id)
              OR NOT v_req_cc
          );

        v_sys_sa := 0;
        v_sys_deb := 0;
        v_sys_cred := 0;
        SELECT
            COALESCE(SUM(s.saldo_anterior), 0),
            COALESCE(SUM(s.total_debitos), 0),
            COALESCE(SUM(s.total_creditos), 0)
        INTO v_sys_sa, v_sys_deb, v_sys_cred
        FROM cte_saldo_contable s
        WHERE s.anio = p_anio
          AND s.mes = p_mes
          AND s.cuenta_contable_id = v_clave.cuenta_contable_id
          AND (
              (v_req_nit AND s.tercero_id IS NOT DISTINCT FROM v_clave.tercero_id)
              OR NOT v_req_nit
          )
          AND (
              (v_req_cc AND s.centro_costo_id IS NOT DISTINCT FROM v_clave.centro_costo_id)
              OR NOT v_req_cc
          );

        IF NOT FOUND THEN
            v_sys_sa := 0;
            v_sys_deb := 0;
            v_sys_cred := 0;
        END IF;

        v_adj_sa := v_calc_sa - v_sys_sa;
        v_adj_deb := v_calc_deb - v_sys_deb;
        v_adj_cred := v_calc_cred - v_sys_cred;

        v_final_sys := fn_ct_saldo_final_periodo(v_sys_sa, v_sys_deb, v_sys_cred);
        v_final_calc := fn_ct_saldo_final_periodo(v_calc_sa, v_calc_deb, v_calc_cred);
        v_final_adj := v_final_calc - v_final_sys;

        IF ABS(v_final_adj) > v_tolerancia
           OR ABS(v_adj_sa) > v_tolerancia
           OR ABS(v_adj_deb) > v_tolerancia
           OR ABS(v_adj_cred) > v_tolerancia THEN
            INSERT INTO tmp_saldo_contabilidad_verificacion (
                usuario_id,
                identificador,
                anio,
                mes,
                cuenta_contable_id,
                tercero_id,
                centro_costo_id,
                saldo_anterior_sistema,
                total_debitos_sistema,
                total_creditos_sistema,
                saldo_anterior_calculado,
                total_debitos_calculado,
                total_creditos_calculado,
                saldo_anterior_ajuste,
                total_debitos_ajuste,
                total_creditos_ajuste,
                created_at
            ) VALUES (
                p_usuario_id,
                p_identificador,
                p_anio,
                p_mes,
                v_clave.cuenta_contable_id,
                v_clave.tercero_id,
                v_clave.centro_costo_id,
                v_sys_sa,
                v_sys_deb,
                v_sys_cred,
                v_calc_sa,
                v_calc_deb,
                v_calc_cred,
                v_adj_sa,
                v_adj_deb,
                v_adj_cred,
                NOW()
            );
        END IF;

        IF v_modo_organizar
           AND (
               ABS(v_final_adj) > v_tolerancia
               OR ABS(v_adj_sa) > v_tolerancia
               OR ABS(v_adj_deb) > v_tolerancia
               OR ABS(v_adj_cred) > v_tolerancia
           ) THEN
            v_row_id := fn_ct_ensure_saldo_contable_row(
                p_anio,
                p_mes,
                v_clave.cuenta_contable_id,
                v_clave.tercero_id,
                v_clave.centro_costo_id
            );

            UPDATE cte_saldo_contable
            SET saldo_anterior = v_calc_sa,
                total_debitos = v_calc_deb,
                total_creditos = v_calc_cred,
                updated_at = NOW()
            WHERE id = v_row_id;

            PERFORM fn_ct_recascade_saldos_posteriores(
                p_anio,
                p_mes,
                v_clave.cuenta_contable_id,
                v_clave.tercero_id,
                v_clave.centro_costo_id
            );
        END IF;
    END LOOP;
END;
$$;
