begin;

drop function if exists public.acreditar_pago(uuid, bigint, numeric);
create or replace function public.acreditar_pago(
    p_id_pago uuid,
    p_monto bigint,
    p_precio_sol_aporte numeric,
    p_monto_usdc bigint default 0
) returns public.meta
language plpgsql as $$
declare
    v_pago public.pago;
    v_meta public.meta;
begin
    if p_monto is null or p_monto <= 0 then
        raise exception 'monto_invalido';
    end if;
    select * into v_pago
    from public.pago
    where id_pago = p_id_pago
    for update;
    if not found then raise exception 'pago_no_encontrado'; end if;
    if v_pago.estado <> 'procesando' then raise exception 'pago_ya_procesado'; end if;

    select * into v_meta
    from public.meta
    where id_meta = v_pago.id_meta
    for update;
    if v_meta.estado <> 'activo' then raise exception 'meta_no_activa'; end if;

    update public.pago
    set estado = 'completada',
        monto = p_monto,
        precio_sol_aporte = p_precio_sol_aporte,
        detalle_error = null
    where id_pago = p_id_pago;
    if v_meta.activo_actual = 'USDC' then
        if p_monto_usdc is null or p_monto_usdc <= 0 then
            raise exception 'monto_usdc_invalido';
        end if;
        update public.meta
        set abonado = abonado + p_monto,
            saldo_usdc = saldo_usdc + p_monto_usdc
        where id_meta = v_pago.id_meta
        returning * into v_meta;
    else
        update public.meta
        set abonado = abonado + p_monto,
            saldo_lamports = saldo_lamports + p_monto,
            precio_referencia = case
                when precio_referencia is null or saldo_lamports = 0 then p_precio_sol_aporte
                else round(
                    (saldo_lamports * precio_referencia + p_monto * p_precio_sol_aporte)
                    / (saldo_lamports + p_monto),
                    8
                )
            end
        where id_meta = v_pago.id_meta
        returning * into v_meta;
    end if;
    return v_meta;
end $$;

drop function if exists public.registrar_conversion_escudo(
    uuid, public.evento_escudo, numeric, public.origen_precio, bigint
);
create or replace function public.registrar_conversion_escudo(
    p_id_meta uuid,
    p_tipo_evento evento_escudo,
    p_precio numeric,
    p_origen origen_precio,
    p_monto_entrada bigint,
    p_monto_salida bigint
) returns public.meta
language plpgsql as $$
declare
    v_meta public.meta;
    v_entrada bigint;
begin
    if p_precio is null or p_precio <= 0 then
        raise exception 'precio_invalido';
    end if;
    if p_monto_entrada is null or p_monto_entrada <= 0 then
        raise exception 'monto_entrada_invalido';
    end if;
    if p_monto_salida is null or p_monto_salida < 0 then
        raise exception 'monto_invalido';
    end if;
    select * into v_meta
    from public.meta
    where id_meta = p_id_meta
    for update;
    if not found then raise exception 'meta_no_encontrada'; end if;
    if v_meta.estado <> 'activo' then raise exception 'meta_no_activa'; end if;
    if exists (
        select 1 from public.extraccion
        where id_meta = p_id_meta and estado = 'aprobada'
    ) or exists (
        select 1
        from public.deposito d
        join public.extraccion e on e.id_extraccion = d.id_extraccion
        where e.id_meta = p_id_meta and d.estado <> 'completado'
    ) then
        raise exception 'extraccion_en_proceso';
    end if;

    if p_tipo_evento = 'SOL_A_USDC' then
        v_entrada := v_meta.saldo_lamports;
        if v_entrada = 0 then raise exception 'sin_saldo_sol'; end if;
        if v_entrada <> p_monto_entrada then raise exception 'saldo_cambio'; end if;
        update public.meta
        set saldo_lamports = 0,
            saldo_usdc = saldo_usdc + p_monto_salida,
            activo_actual = 'USDC',
            precio_referencia = p_precio
        where id_meta = p_id_meta
        returning * into v_meta;
    else
        v_entrada := v_meta.saldo_usdc;
        if v_entrada = 0 then raise exception 'sin_saldo_usdc'; end if;
        if v_entrada <> p_monto_entrada then raise exception 'saldo_cambio'; end if;
        update public.meta
        set saldo_usdc = 0,
            saldo_lamports = saldo_lamports + p_monto_salida,
            activo_actual = 'SOL',
            precio_referencia = p_precio
        where id_meta = p_id_meta
        returning * into v_meta;
    end if;

    insert into public.auditoria_escudo (
        id_meta, tipo_evento, monto_original_sol, precio_sol_aporte,
        precio_conversion, origen_precio, estado_actual, monto_entrada,
        saldo_resultante
    ) values (
        p_id_meta, p_tipo_evento, v_meta.abonado,
        (
            select round(sum(monto * precio_sol_aporte) / nullif(sum(monto), 0), 8)
            from public.pago
            where id_meta = p_id_meta and estado = 'completada'
        ),
        p_precio, p_origen, v_meta.activo_actual, v_entrada, p_monto_salida
    );
    return v_meta;
end $$;

create or replace function public.registrar_voto(
    p_id_extraccion uuid,
    p_id_usuario uuid,
    p_estado voto_cuorum,
    p_mensaje text,
    p_firma text
) returns extraccion
language plpgsql as $$
declare
    v_ext extraccion;
begin
    select * into v_ext
    from public.extraccion
    where id_extraccion = p_id_extraccion
    for update;
    if not found then raise exception 'extraccion_no_encontrada'; end if;
    if v_ext.estado <> 'pendiente' then raise exception 'extraccion_cerrada'; end if;
    if p_estado not in ('aprobado', 'abstencion', 'negativo') then
        raise exception 'voto_invalido';
    end if;
    if p_firma is null or btrim(p_firma) = ''
       or p_mensaje is null or btrim(p_mensaje) = '' then
        raise exception 'no_repudio_obligatorio';
    end if;
    if not exists (
        select 1 from public.meta_usuario
        where id_meta = v_ext.id_meta
          and id_usuario = p_id_usuario
          and estado = 'activo'
    ) then
        raise exception 'usuario_no_es_miembro_activo';
    end if;

    insert into public.cuorum (
        id_meta, id_extraccion, id_usuario, motivo, estado,
        no_repudio, mensaje_firmado
    ) values (
        v_ext.id_meta, p_id_extraccion, p_id_usuario, v_ext.motivo,
        p_estado, p_firma, p_mensaje
    );

    update public.extraccion
    set cuorum_actual = cuorum_actual + case when p_estado = 'aprobado' then 1 else 0 end,
        estado = case
            when p_estado = 'negativo' then 'rechazada'::estado_extraccion
            when p_estado = 'aprobado' and cuorum_actual + 1 >= cuorum_necesario
                then 'aprobada'::estado_extraccion
            else estado
        end
    where id_extraccion = p_id_extraccion
    returning * into v_ext;

    return v_ext;
end $$;

create or replace function public.crear_depositos(
    p_id_extraccion uuid,
    p_depositos jsonb
) returns jsonb
language plpgsql as $$
declare
    v_extraccion public.extraccion;
    v_meta public.meta;
    v_item jsonb;
    v_deposito public.deposito;
    v_resultado jsonb := '[]'::jsonb;
    v_id_usuario uuid;
    v_activo activo_resguardo;
    v_monto bigint;
    v_destino text;
    v_suma_sol bigint;
    v_suma_usdc bigint;
begin
    if jsonb_typeof(p_depositos) is distinct from 'array' then
        raise exception 'depositos_deben_ser_lista';
    end if;
    select * into v_extraccion
    from public.extraccion
    where id_extraccion = p_id_extraccion;
    if not found then raise exception 'extraccion_no_encontrada'; end if;
    select * into v_meta
    from public.meta
    where id_meta = v_extraccion.id_meta
    for update;
    if not found then raise exception 'meta_no_encontrada'; end if;
    select * into v_extraccion
    from public.extraccion
    where id_extraccion = p_id_extraccion
    for update;
    if v_extraccion.estado <> 'aprobada' then
        raise exception 'extraccion_no_aprobada';
    end if;
    if exists (
        select 1 from public.deposito where id_extraccion = p_id_extraccion
    ) then
        raise exception 'depositos_ya_registrados';
    end if;
    if exists (
        select 1
        from public.extraccion e
        join public.deposito d on d.id_extraccion = e.id_extraccion
        where e.id_meta = v_extraccion.id_meta
          and e.id_extraccion <> p_id_extraccion
          and d.estado <> 'completado'
    ) then
        raise exception 'otra_extraccion_tiene_depositos_pendientes';
    end if;
    if exists (
        select 1
        from public.extraccion e
        where e.id_meta = v_extraccion.id_meta
          and e.estado = 'aprobada'
          and e.id_extraccion <> p_id_extraccion
          and (
              e.creada_en < v_extraccion.creada_en
              or (
                  e.creada_en = v_extraccion.creada_en
                  and e.id_extraccion < p_id_extraccion
              )
          )
    ) then
        raise exception 'otra_extraccion_aprobada_tiene_prioridad';
    end if;
    select
        coalesce(sum((item->>'monto')::bigint) filter (where item->>'activo' = 'SOL'), 0),
        coalesce(sum((item->>'monto')::bigint) filter (where item->>'activo' = 'USDC'), 0)
    into v_suma_sol, v_suma_usdc
    from jsonb_array_elements(p_depositos) as elements(item);
    if v_suma_sol > v_meta.saldo_lamports or v_suma_usdc > v_meta.saldo_usdc then
        raise exception 'depositos_superan_saldo_disponible';
    end if;

    for v_item in select value from jsonb_array_elements(p_depositos)
    loop
        v_id_usuario := (v_item->>'id_usuario')::uuid;
        v_activo := (v_item->>'activo')::activo_resguardo;
        v_monto := (v_item->>'monto')::bigint;
        v_destino := v_item->>'cuenta_destino';
        if v_id_usuario is null or v_monto is null or v_monto <= 0
           or v_destino is null or btrim(v_destino) = '' then
            raise exception 'datos_deposito_invalidos';
        end if;
        if not exists (
            select 1 from public.meta_usuario
            where id_meta = v_extraccion.id_meta
              and id_usuario = v_id_usuario
              and estado = 'activo'
        ) then
            raise exception 'beneficiario_no_es_miembro_activo';
        end if;
        insert into public.deposito (
            id_extraccion, id_usuario, cuenta_destino, activo, monto
        ) values (
            p_id_extraccion, v_id_usuario, v_destino, v_activo, v_monto
        )
        returning * into v_deposito;
        v_resultado := v_resultado || jsonb_build_array(to_jsonb(v_deposito));
    end loop;
    return v_resultado;
end $$;

create or replace function public.finalizar_deposito(
    p_id_deposito uuid,
    p_hash_transaccion text
) returns public.deposito
language plpgsql as $$
declare
    v_deposito public.deposito;
    v_meta public.meta;
begin
    if p_hash_transaccion is null or btrim(p_hash_transaccion) = '' then
        raise exception 'hash_transaccion_obligatorio';
    end if;
    select * into v_deposito
    from public.deposito
    where id_deposito = p_id_deposito
    for update;
    if not found then raise exception 'deposito_no_encontrado'; end if;
    if v_deposito.estado <> 'procesando' then
        raise exception 'deposito_no_esta_procesando';
    end if;

    select m.* into v_meta
    from public.meta m
    join public.extraccion e on e.id_meta = m.id_meta
    where e.id_extraccion = v_deposito.id_extraccion
    for update of m;
    if not found then raise exception 'meta_no_encontrada'; end if;

    if v_deposito.activo = 'SOL' then
        if v_meta.saldo_lamports < v_deposito.monto then
            raise exception 'saldo_sol_insuficiente_en_ledger';
        end if;
        update public.meta
        set saldo_lamports = saldo_lamports - v_deposito.monto
        where id_meta = v_meta.id_meta;
    else
        if v_meta.saldo_usdc < v_deposito.monto then
            raise exception 'saldo_usdc_insuficiente_en_ledger';
        end if;
        update public.meta
        set saldo_usdc = saldo_usdc - v_deposito.monto
        where id_meta = v_meta.id_meta;
    end if;

    update public.deposito
    set estado = 'completado',
        hash_transaccion = p_hash_transaccion,
        detalle_error = null,
        hora_fecha_deposito = now()
    where id_deposito = p_id_deposito
    returning * into v_deposito;

    if not exists (
        select 1 from public.deposito
        where id_extraccion = v_deposito.id_extraccion
          and estado <> 'completado'
    ) then
        update public.extraccion
        set estado = 'ejecutada'
        where id_extraccion = v_deposito.id_extraccion;
    end if;
    return v_deposito;
end $$;

create or replace function public.registrar_salida_miembro(
    p_id_meta uuid,
    p_id_usuario uuid,
    p_id_extraccion_salida uuid
) returns jsonb
language plpgsql as $$
declare
    v_miembro public.meta_usuario;
    v_extraccion record;
    v_miembros_activos integer;
    v_aprobados integer;
    v_aprobadas uuid[] := array[]::uuid[];
begin
    perform 1 from public.meta where id_meta = p_id_meta for update;
    if not found then raise exception 'meta_no_encontrada'; end if;
    if not exists (
        select 1 from public.extraccion
        where id_extraccion = p_id_extraccion_salida
          and id_meta = p_id_meta
          and id_solicitante = p_id_usuario
          and motivo = 'retiro de un miembro'
          and estado = 'aprobada'
    ) then
        raise exception 'extraccion_salida_invalida';
    end if;
    update public.meta_usuario
    set estado = 'salio', hora_fecha_salida = now()
    where id_meta = p_id_meta
      and id_usuario = p_id_usuario
      and estado = 'activo'
    returning * into v_miembro;
    if not found then raise exception 'miembro_no_activo'; end if;

    select count(*) into v_miembros_activos
    from public.meta_usuario
    where id_meta = p_id_meta and estado = 'activo';
    if v_miembros_activos = 0 then
        update public.meta set estado = 'cancelado' where id_meta = p_id_meta;
    end if;

    for v_extraccion in
        select id_extraccion
        from public.extraccion
        where id_meta = p_id_meta
          and id_extraccion <> p_id_extraccion_salida
          and estado = 'pendiente'
        for update
    loop
        select count(*) into v_aprobados
        from public.cuorum c
        join public.meta_usuario mu
          on mu.id_meta = c.id_meta and mu.id_usuario = c.id_usuario
        where c.id_extraccion = v_extraccion.id_extraccion
          and c.estado = 'aprobado'
          and mu.estado = 'activo';
        update public.extraccion
        set cuorum_necesario = v_miembros_activos,
            cuorum_actual = v_aprobados,
            estado = case
                when v_miembros_activos > 0 and v_aprobados >= v_miembros_activos
                    then 'aprobada'::estado_extraccion
                when v_miembros_activos = 0 then 'rechazada'::estado_extraccion
                else 'pendiente'::estado_extraccion
            end
        where id_extraccion = v_extraccion.id_extraccion;
        if v_miembros_activos > 0 and v_aprobados >= v_miembros_activos then
            v_aprobadas := array_append(v_aprobadas, v_extraccion.id_extraccion);
        end if;
    end loop;
    return jsonb_build_object(
        'miembro', to_jsonb(v_miembro),
        'id_extracciones_aprobadas', to_jsonb(v_aprobadas)
    );
end $$;

commit;
