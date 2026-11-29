BEGIN;

ALTER TABLE public.meta
    ADD COLUMN IF NOT EXISTS moneda text NOT NULL DEFAULT 'SOL';
ALTER TABLE public.pago
    ADD COLUMN IF NOT EXISTS moneda text NOT NULL DEFAULT 'SOL';
ALTER TABLE public.extraccion
    ADD COLUMN IF NOT EXISTS moneda text NOT NULL DEFAULT 'SOL';
ALTER TABLE public.deposito
    ADD COLUMN IF NOT EXISTS moneda text NOT NULL DEFAULT 'SOL';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.meta'::regclass AND conname = 'ck_meta_moneda'
    ) THEN
        ALTER TABLE public.meta
            ADD CONSTRAINT ck_meta_moneda CHECK (moneda IN ('SOL', 'USDC'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.pago'::regclass AND conname = 'ck_pago_moneda'
    ) THEN
        ALTER TABLE public.pago
            ADD CONSTRAINT ck_pago_moneda CHECK (moneda IN ('SOL', 'USDC'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.extraccion'::regclass AND conname = 'ck_extraccion_moneda'
    ) THEN
        ALTER TABLE public.extraccion
            ADD CONSTRAINT ck_extraccion_moneda CHECK (moneda IN ('SOL', 'USDC'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.deposito'::regclass AND conname = 'ck_deposito_moneda'
    ) THEN
        ALTER TABLE public.deposito
            ADD CONSTRAINT ck_deposito_moneda CHECK (moneda IN ('SOL', 'USDC'));
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION public.pacta_crear_meta(
    p_datos_meta jsonb,
    p_id_creador text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_input public.meta%ROWTYPE;
    v_created public.meta%ROWTYPE;
    v_membership public.meta_usuario%ROWTYPE;
    v_currency text;
BEGIN
    IF jsonb_typeof(p_datos_meta) IS DISTINCT FROM 'object' THEN
        RAISE EXCEPTION 'datos_meta debe ser un objeto JSON';
    END IF;
    IF p_id_creador IS NULL OR btrim(p_id_creador) = '' THEN
        RAISE EXCEPTION 'id_creador es obligatorio';
    END IF;

    v_currency := upper(coalesce(nullif(p_datos_meta->>'moneda', ''), 'SOL'));
    IF v_currency NOT IN ('SOL', 'USDC') THEN
        RAISE EXCEPTION 'moneda de meta no permitida';
    END IF;
    v_input := jsonb_populate_record(
        NULL::public.meta,
        p_datos_meta || jsonb_build_object(
            'moneda', v_currency,
            'abonado', 0,
            'estado', 'activo'
        )
    );
    IF v_input.nombre_meta IS NULL OR btrim(v_input.nombre_meta) = ''
       OR v_input.tipo IS NULL
       OR v_input.tipo NOT IN ('personal', 'grupal')
       OR v_input.monto IS NULL OR v_input.monto <= 0
       OR v_input.fecha_inicio IS NULL OR v_input.fecha_fin IS NULL THEN
        RAISE EXCEPTION 'datos_meta incompletos o inválidos';
    END IF;

    INSERT INTO public.meta (
        nombre_meta, descripcion, tipo, monto, abonado, estado,
        fecha_inicio, fecha_fin, moneda
    ) VALUES (
        v_input.nombre_meta, v_input.descripcion, v_input.tipo, v_input.monto,
        0, 'activo', v_input.fecha_inicio, v_input.fecha_fin, v_currency
    )
    RETURNING * INTO v_created;

    v_membership := jsonb_populate_record(
        NULL::public.meta_usuario,
        jsonb_build_object(
            'id_meta', v_created.id_meta,
            'id_usuario', p_id_creador
        )
    );
    INSERT INTO public.meta_usuario (id_meta, id_usuario, hora_fecha_ingreso, estado)
    VALUES (v_membership.id_meta, v_membership.id_usuario, now(), 'activo');

    RETURN to_jsonb(v_created);
END;
$$;

CREATE OR REPLACE FUNCTION public.pacta_sumar_abonado(
    p_id_meta text,
    p_monto numeric
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_lookup public.meta%ROWTYPE;
    v_updated public.meta%ROWTYPE;
BEGIN
    IF p_monto IS NULL OR p_monto <= 0 THEN
        RAISE EXCEPTION 'monto debe ser mayor que cero';
    END IF;
    v_lookup := jsonb_populate_record(
        NULL::public.meta,
        jsonb_build_object('id_meta', p_id_meta)
    );

    UPDATE public.meta
    SET abonado = coalesce(abonado, 0) + p_monto
    WHERE id_meta = v_lookup.id_meta
    RETURNING * INTO v_updated;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'meta no encontrada';
    END IF;
    RETURN to_jsonb(v_updated);
END;
$$;

CREATE OR REPLACE FUNCTION public.pacta_crear_pago(
    p_datos_pago jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_meta_lookup public.meta%ROWTYPE;
    v_meta public.meta%ROWTYPE;
    v_input public.pago%ROWTYPE;
    v_created public.pago%ROWTYPE;
    v_updated_meta public.meta%ROWTYPE;
    v_currency text;
BEGIN
    IF jsonb_typeof(p_datos_pago) IS DISTINCT FROM 'object' THEN
        RAISE EXCEPTION 'datos_pago debe ser un objeto JSON';
    END IF;
    v_meta_lookup := jsonb_populate_record(
        NULL::public.meta,
        jsonb_build_object('id_meta', p_datos_pago->'id_meta')
    );
    SELECT * INTO v_meta
    FROM public.meta
    WHERE id_meta = v_meta_lookup.id_meta
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'meta del pago no encontrada';
    END IF;

    v_currency := upper(coalesce(nullif(p_datos_pago->>'moneda', ''), v_meta.moneda));
    IF v_currency NOT IN ('SOL', 'USDC') OR v_currency <> v_meta.moneda THEN
        RAISE EXCEPTION 'la moneda del pago debe coincidir con la moneda de la meta';
    END IF;
    v_input := jsonb_populate_record(
        NULL::public.pago,
        p_datos_pago || jsonb_build_object(
            'moneda', v_currency,
            'estado', coalesce(nullif(p_datos_pago->>'estado', ''), 'procesando')
        )
    );
    IF v_input.id_usuario IS NULL OR v_input.monto IS NULL OR v_input.monto <= 0
       OR v_input.hash_transaccion IS NULL OR btrim(v_input.hash_transaccion) = ''
       OR v_input.estado NOT IN ('completada', 'error', 'procesando') THEN
        RAISE EXCEPTION 'datos_pago incompletos o inválidos';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.pago WHERE hash_transaccion = v_input.hash_transaccion
    ) THEN
        RAISE EXCEPTION 'hash_transaccion ya registrado' USING ERRCODE = '23505';
    END IF;

    INSERT INTO public.pago (
        id_meta, id_usuario, monto, hash_transaccion, hora_fecha, estado, moneda
    ) VALUES (
        v_meta.id_meta, v_input.id_usuario, v_input.monto, v_input.hash_transaccion,
        coalesce(v_input.hora_fecha, now()), v_input.estado, v_currency
    )
    RETURNING * INTO v_created;
    IF v_input.estado = 'completada' THEN
        UPDATE public.meta
        SET abonado = coalesce(abonado, 0) + v_input.monto
        WHERE id_meta = v_meta.id_meta
        RETURNING * INTO v_updated_meta;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'no se pudo actualizar el monto abonado de la meta';
        END IF;
    END IF;
    RETURN to_jsonb(v_created);
END;
$$;

CREATE OR REPLACE FUNCTION public.pacta_crear_extraccion(
    p_datos_extraccion jsonb,
    p_ids_miembros jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_meta_lookup public.meta%ROWTYPE;
    v_meta public.meta%ROWTYPE;
    v_input public.extraccion%ROWTYPE;
    v_created public.extraccion%ROWTYPE;
    v_membership public.meta_usuario%ROWTYPE;
    v_vote public.cuorum%ROWTYPE;
    v_member_id text;
    v_active_count bigint;
    v_valid_count bigint := 0;
BEGIN
    IF jsonb_typeof(p_datos_extraccion) IS DISTINCT FROM 'object'
       OR jsonb_typeof(p_ids_miembros) IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'datos de extracción o lista de miembros inválidos';
    END IF;
    IF jsonb_array_length(p_ids_miembros) = 0 THEN
        RAISE EXCEPTION 'la lista de miembros no puede estar vacía';
    END IF;
    IF (
        SELECT count(*) <> count(DISTINCT member_id)
        FROM jsonb_array_elements_text(p_ids_miembros) AS item(member_id)
    ) THEN
        RAISE EXCEPTION 'ids_miembros contiene integrantes duplicados';
    END IF;

    v_meta_lookup := jsonb_populate_record(
        NULL::public.meta,
        jsonb_build_object('id_meta', p_datos_extraccion->'id_meta')
    );
    SELECT * INTO v_meta
    FROM public.meta
    WHERE id_meta = v_meta_lookup.id_meta
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'meta de la extracción no encontrada';
    END IF;
    PERFORM 1
    FROM public.meta_usuario
    WHERE id_meta = v_meta.id_meta AND estado = 'activo'
    FOR UPDATE;
    SELECT count(*) INTO v_active_count
    FROM public.meta_usuario
    WHERE id_meta = v_meta.id_meta AND estado = 'activo';
    IF v_active_count <> jsonb_array_length(p_ids_miembros) THEN
        RAISE EXCEPTION 'ids_miembros debe incluir exactamente a los integrantes activos';
    END IF;

    FOR v_member_id IN
        SELECT member_id
        FROM jsonb_array_elements_text(p_ids_miembros) AS item(member_id)
    LOOP
        v_membership := jsonb_populate_record(
            NULL::public.meta_usuario,
            jsonb_build_object('id_meta', v_meta.id_meta, 'id_usuario', v_member_id)
        );
        IF NOT EXISTS (
            SELECT 1 FROM public.meta_usuario
            WHERE id_meta = v_meta.id_meta
              AND id_usuario = v_membership.id_usuario
              AND estado = 'activo'
        ) THEN
            RAISE EXCEPTION 'todos los integrantes deben estar activos en la meta';
        END IF;
        v_valid_count := v_valid_count + 1;
    END LOOP;
    IF v_valid_count <> v_active_count THEN
        RAISE EXCEPTION 'la lista de integrantes no coincide con la meta';
    END IF;

    IF p_datos_extraccion->>'motivo' IS NULL
       OR p_datos_extraccion->>'motivo' NOT IN (
        'meta completa', 'cancelacion', 'retiro de un miembro'
    ) THEN
        RAISE EXCEPTION 'motivo de extracción no permitido';
    END IF;
    v_input := jsonb_populate_record(
        NULL::public.extraccion,
        p_datos_extraccion || jsonb_build_object(
            'moneda', v_meta.moneda,
            'cuorum_necesario', v_active_count,
            'cuorum_actual', 0
        )
    );
    IF v_input.total IS NULL OR v_input.total <= 0
       OR v_input.estado IS NULL OR btrim(v_input.estado) = '' THEN
        RAISE EXCEPTION 'total y estado son obligatorios para la extracción';
    END IF;

    INSERT INTO public.extraccion (
        id_meta, motivo, descripcion, total, hash_transaccion,
        cuorum_necesario, cuorum_actual, estado, moneda
    ) VALUES (
        v_meta.id_meta, v_input.motivo, v_input.descripcion, v_input.total,
        v_input.hash_transaccion, v_active_count, 0, v_input.estado, v_meta.moneda
    )
    RETURNING * INTO v_created;

    FOR v_member_id IN
        SELECT member_id
        FROM jsonb_array_elements_text(p_ids_miembros) AS item(member_id)
    LOOP
        v_membership := jsonb_populate_record(
            NULL::public.meta_usuario,
            jsonb_build_object('id_meta', v_meta.id_meta, 'id_usuario', v_member_id)
        );
        v_vote := jsonb_populate_record(
            NULL::public.cuorum,
            jsonb_build_object(
                'id_extraccion', v_created.id_extraccion,
                'id_meta', v_meta.id_meta,
                'id_usuario', v_membership.id_usuario,
                'motivo', v_created.motivo,
                'estado', 'no voto'
            )
        );
        INSERT INTO public.cuorum (
            id_extraccion, id_meta, id_usuario, motivo, estado, no_repudio, hora_fecha
        ) VALUES (
            v_vote.id_extraccion, v_vote.id_meta, v_vote.id_usuario,
            v_vote.motivo, 'no voto', NULL, now()
        );
    END LOOP;

    RETURN to_jsonb(v_created);
END;
$$;

CREATE OR REPLACE FUNCTION public.pacta_registrar_voto_cuorum(
    p_id_extraccion text,
    p_id_usuario text,
    p_estado text,
    p_no_repudio text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_extraction_lookup public.extraccion%ROWTYPE;
    v_extraction public.extraccion%ROWTYPE;
    v_vote_lookup public.cuorum%ROWTYPE;
    v_vote public.cuorum%ROWTYPE;
    v_approved_count bigint;
BEGIN
    IF p_estado IS NULL
       OR p_estado NOT IN ('aprobado', 'abstencion', 'no voto', 'negativo') THEN
        RAISE EXCEPTION 'estado de voto no permitido';
    END IF;
    IF p_estado = 'aprobado' AND (p_no_repudio IS NULL OR btrim(p_no_repudio) = '') THEN
        RAISE EXCEPTION 'no_repudio es obligatorio para un voto aprobado';
    END IF;

    v_extraction_lookup := jsonb_populate_record(
        NULL::public.extraccion,
        jsonb_build_object('id_extraccion', p_id_extraccion)
    );
    SELECT * INTO v_extraction
    FROM public.extraccion
    WHERE id_extraccion = v_extraction_lookup.id_extraccion
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'extracción no encontrada';
    END IF;

    v_vote_lookup := jsonb_populate_record(
        NULL::public.cuorum,
        jsonb_build_object(
            'id_extraccion', v_extraction.id_extraccion,
            'id_usuario', p_id_usuario
        )
    );
    UPDATE public.cuorum
    SET estado = p_estado,
        no_repudio = nullif(p_no_repudio, ''),
        hora_fecha = now()
    WHERE id_extraccion = v_vote_lookup.id_extraccion
      AND id_usuario = v_vote_lookup.id_usuario
      AND estado = 'no voto'
    RETURNING * INTO v_vote;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'voto inexistente o ya registrado';
    END IF;

    SELECT count(*) INTO v_approved_count
    FROM public.cuorum
    WHERE id_extraccion = v_extraction.id_extraccion AND estado = 'aprobado';
    UPDATE public.extraccion
    SET cuorum_actual = v_approved_count
    WHERE id_extraccion = v_extraction.id_extraccion;

    RETURN to_jsonb(v_vote);
END;
$$;

CREATE OR REPLACE FUNCTION public.pacta_crear_deposito(
    p_datos_deposito jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_extraction_lookup public.extraccion%ROWTYPE;
    v_extraction public.extraccion%ROWTYPE;
    v_input public.deposito%ROWTYPE;
    v_created public.deposito%ROWTYPE;
    v_meta public.meta%ROWTYPE;
    v_currency text;
BEGIN
    IF jsonb_typeof(p_datos_deposito) IS DISTINCT FROM 'object' THEN
        RAISE EXCEPTION 'datos_deposito debe ser un objeto JSON';
    END IF;
    v_extraction_lookup := jsonb_populate_record(
        NULL::public.extraccion,
        jsonb_build_object('id_extraccion', p_datos_deposito->'id_extraccion')
    );
    SELECT * INTO v_extraction
    FROM public.extraccion
    WHERE id_extraccion = v_extraction_lookup.id_extraccion
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'extracción del depósito no encontrada';
    END IF;
    SELECT * INTO v_meta
    FROM public.meta
    WHERE id_meta = v_extraction.id_meta;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'meta del depósito no encontrada';
    END IF;
    IF v_meta.tipo = 'grupal' AND (
        v_extraction.cuorum_actual IS DISTINCT FROM v_extraction.cuorum_necesario
        OR EXISTS (
            SELECT 1 FROM public.cuorum
            WHERE id_extraccion = v_extraction.id_extraccion
              AND estado = 'aprobado'
              AND (no_repudio IS NULL OR btrim(no_repudio) = '')
        )
    ) THEN
        RAISE EXCEPTION 'la extracción grupal requiere aprobación unánime y no repudio';
    END IF;

    v_currency := upper(coalesce(nullif(p_datos_deposito->>'moneda', ''), v_extraction.moneda));
    IF v_currency <> v_extraction.moneda THEN
        RAISE EXCEPTION 'la moneda del depósito debe coincidir con la extracción';
    END IF;
    v_input := jsonb_populate_record(
        NULL::public.deposito,
        p_datos_deposito || jsonb_build_object('moneda', v_currency)
    );
    IF v_input.id_usuario IS NULL
       OR v_input.cuenta_destino IS NULL OR btrim(v_input.cuenta_destino) = ''
       OR v_input.monto IS NULL OR v_input.monto <= 0
       OR v_input.estado IS NULL OR btrim(v_input.estado) = '' THEN
        RAISE EXCEPTION 'datos_deposito incompletos o inválidos';
    END IF;

    INSERT INTO public.deposito (
        id_extraccion, id_usuario, cuenta_destino, monto, estado,
        hora_fecha_deposito, moneda
    ) VALUES (
        v_extraction.id_extraccion, v_input.id_usuario, v_input.cuenta_destino,
        v_input.monto, v_input.estado, coalesce(v_input.hora_fecha_deposito, now()),
        v_currency
    )
    RETURNING * INTO v_created;
    RETURN to_jsonb(v_created);
END;
$$;

COMMIT;
