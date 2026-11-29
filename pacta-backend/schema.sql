-- =============================================================================
-- Pactá · Capa 2 · Libro Mayor en Supabase (PostgreSQL)
--
-- Ejecutar una vez en el SQL Editor de Supabase sobre un proyecto nuevo.
--
-- Convenciones:
--   * Nombres de tablas, columnas y estados según pacta-backend/agents.md.
--   * SOL en lamports (1 SOL = 1_000_000_000): monto, abonado, total, saldo_lamports.
--   * USDC en micro-USDC (1 USDC = 1_000_000): saldo_usdc, total_usdc.
--   * Precios de SOL en USD con numeric(20, 8). Nunca float.
--   * RLS activado sin políticas: solo el backend (service_role) lee y escribe.
-- =============================================================================

create extension if not exists pgcrypto;

-- -----------------------------------------------------------------------------
-- Tipos
-- -----------------------------------------------------------------------------
do $$ begin create type tipo_meta         as enum ('personal', 'grupal');                                    exception when duplicate_object then null; end $$;
do $$ begin create type estado_meta       as enum ('activo', 'suspendido', 'completado', 'cancelado');       exception when duplicate_object then null; end $$;
do $$ begin create type estado_miembro    as enum ('activo', 'salio', 'expulsado');                          exception when duplicate_object then null; end $$;
do $$ begin create type estado_pago       as enum ('procesando', 'completada', 'error');                     exception when duplicate_object then null; end $$;
do $$ begin create type motivo_extraccion as enum ('meta completa', 'cancelacion', 'retiro de un miembro');exception when duplicate_object then null; end $$;
do $$ begin create type estado_extraccion as enum ('pendiente', 'aprobada', 'rechazada', 'ejecutada', 'error'); exception when duplicate_object then null; end $$;
do $$ begin create type estado_deposito   as enum ('pendiente', 'procesando', 'completado', 'error');        exception when duplicate_object then null; end $$;
do $$ begin create type voto_cuorum       as enum ('aprobado', 'abstencion', 'no voto', 'negativo');         exception when duplicate_object then null; end $$;
do $$ begin create type activo_resguardo  as enum ('SOL', 'USDC');                                           exception when duplicate_object then null; end $$;
do $$ begin create type evento_escudo     as enum ('SOL_A_USDC', 'USDC_A_SOL');                              exception when duplicate_object then null; end $$;
do $$ begin create type origen_precio     as enum ('pyth', 'coingecko', 'manual');                           exception when duplicate_object then null; end $$;

-- -----------------------------------------------------------------------------
-- usuario: identidad vinculada a una wallet única (Art. 1.1).
--   contraseña              solo el hash (bcrypt/argon2); nunca texto plano.
--   wallet_verificada_en    cuándo firmó la prueba de propiedad de la wallet.
--   terminos_aceptados_en   aceptación de Bases y Condiciones en el alta (Art. 2.1).
-- -----------------------------------------------------------------------------
create table if not exists usuario (
    id_usuario             uuid primary key default gen_random_uuid(),
    nombre_usuario         text not null unique,
    contraseña             text not null,
    wallet                 text not null unique check (char_length(wallet) between 32 and 44),
    wallet_verificada_en   timestamptz,
    terminos_aceptados_en  timestamptz,
    hora_fecha_registro    timestamptz not null default now()
);

-- Desafíos de un solo uso para verificar la propiedad de una wallet antes del alta.
create table if not exists desafio_wallet (
    id_reto       uuid primary key default gen_random_uuid(),
    id_usuario    uuid not null,
    wallet        text not null check (char_length(wallet) between 32 and 44),
    nonce         text not null unique,
    creado_en     timestamptz not null default now(),
    expira_en     timestamptz not null,
    consumido_en  timestamptz,
    check (expira_en > creado_en)
);
create index if not exists idx_desafio_wallet_expira on desafio_wallet (expira_en);

-- -----------------------------------------------------------------------------
-- meta: objetivo de ahorro personal o grupal + estado del Escudo.
--   monto               objetivo de ahorro.
--   abonado             total histórico aportado (no baja con conversiones).
--   saldo_lamports      SOL resguardado hoy para la meta.
--   saldo_usdc          USDC resguardado hoy para la meta.
--   activo_actual       moneda en la que está el resguardo.
--   precio_referencia   si activo_actual = SOL: promedio ponderado de los aportes
--                       (o precio de reingreso); se protege al caer 10%.
--                       si activo_actual = USDC: precio_conversion; se reingresa al subir 5%.
-- -----------------------------------------------------------------------------
create table if not exists meta (
    id_meta                  uuid primary key default gen_random_uuid(),
    id_creador               uuid not null references usuario (id_usuario),
    nombre_meta              text not null,
    descripcion              text,
    tipo                     tipo_meta not null,
    monto                    bigint not null check (monto > 0),
    abonado                  bigint not null default 0 check (abonado >= 0),
    saldo_lamports           bigint not null default 0 check (saldo_lamports >= 0),
    saldo_usdc               bigint not null default 0 check (saldo_usdc >= 0),
    activo_actual            activo_resguardo not null default 'SOL',
    precio_referencia        numeric(20, 8) check (precio_referencia > 0),
    estado                   estado_meta not null default 'activo',
    fecha_inicio             timestamptz not null default now(),
    fecha_fin                timestamptz not null,
    creada_en                timestamptz not null default now(),
    check (fecha_fin > fecha_inicio)
);

-- -----------------------------------------------------------------------------
-- meta_usuario: participantes de cada meta.
-- -----------------------------------------------------------------------------
create table if not exists meta_usuario (
    id_meta              uuid not null references meta (id_meta) on delete cascade,
    id_usuario           uuid not null references usuario (id_usuario),
    hora_fecha_ingreso   timestamptz not null default now(),
    hora_fecha_salida    timestamptz,
    estado               estado_miembro not null default 'activo',
    primary key (id_meta, id_usuario)
);

-- -----------------------------------------------------------------------------
-- pago: aporte individual hacia la Cuenta Maestra.
-- hash_transaccion es único: un mismo hash nunca se acredita dos veces.
-- -----------------------------------------------------------------------------
create table if not exists pago (
    id_pago             uuid primary key default gen_random_uuid(),
    id_meta             uuid not null,
    id_usuario          uuid not null,
    monto               bigint not null check (monto > 0),
    precio_sol_aporte   numeric(20, 8) check (precio_sol_aporte > 0),
    hash_transaccion    text not null unique,
    hora_fecha          timestamptz not null default now(),
    estado              estado_pago not null default 'procesando',
    detalle_error       text,
    foreign key (id_meta, id_usuario) references meta_usuario (id_meta, id_usuario)
);

-- -----------------------------------------------------------------------------
-- extraccion: solicitud de salida de dinero, sujeta a cuórum (Art. 1.3)
-- salvo el retiro voluntario de un miembro (Art. 1.4), que lleva comisión.
-- -----------------------------------------------------------------------------
create table if not exists extraccion (
    id_extraccion       uuid primary key default gen_random_uuid(),
    id_meta             uuid not null references meta (id_meta),
    id_solicitante      uuid not null references usuario (id_usuario),
    motivo              motivo_extraccion not null,
    descripcion         text,
    total               bigint not null default 0 check (total >= 0),
    total_usdc          bigint not null default 0 check (total_usdc >= 0),
    comision_lamports   bigint not null default 0 check (comision_lamports >= 0),
    comision_usdc       bigint not null default 0 check (comision_usdc >= 0),
    hash_transaccion    text,
    cuorum_necesario    integer not null check (cuorum_necesario >= 0),
    cuorum_actual       integer not null default 0 check (cuorum_actual >= 0),
    estado              estado_extraccion not null default 'pendiente',
    creada_en           timestamptz not null default now()
);

-- -----------------------------------------------------------------------------
-- deposito: transferencia final desde la Cuenta Maestra a cada beneficiario.
-- -----------------------------------------------------------------------------
create table if not exists deposito (
    id_deposito          uuid primary key default gen_random_uuid(),
    id_extraccion        uuid not null references extraccion (id_extraccion),
    id_usuario           uuid not null references usuario (id_usuario),
    cuenta_destino       text not null,
    activo               activo_resguardo not null,
    monto                bigint not null check (monto > 0),
    hash_transaccion     text unique,
    estado               estado_deposito not null default 'pendiente',
    detalle_error        text,
    hora_fecha_deposito  timestamptz,
    unique (id_extraccion, id_usuario, activo)
);

-- -----------------------------------------------------------------------------
-- cuorum: voto de cada miembro con su comprobante de no repudio (Art. 2.2).
--   no_repudio       firma ed25519 de la wallet del usuario.
--   mensaje_firmado  texto exacto que se firmó (necesario para volver a verificarla).
-- -----------------------------------------------------------------------------
create table if not exists cuorum (
    id_cuorum            uuid primary key default gen_random_uuid(),
    id_meta              uuid not null references meta (id_meta),
    id_extraccion        uuid not null references extraccion (id_extraccion),
    id_usuario           uuid not null references usuario (id_usuario),
    motivo               motivo_extraccion not null,
    estado               voto_cuorum not null,
    no_repudio           text,
    mensaje_firmado      text,
    hora_fecha           timestamptz not null default now(),
    unique (id_extraccion, id_usuario),
    check (estado = 'no voto' or (no_repudio is not null and mensaje_firmado is not null))
);

-- -----------------------------------------------------------------------------
-- auditoria_escudo: cada conversión SOL <-> USDC de una meta. Uso interno.
-- -----------------------------------------------------------------------------
create table if not exists auditoria_escudo (
    id_evento            uuid primary key default gen_random_uuid(),
    id_meta              uuid not null references meta (id_meta),
    tipo_evento          evento_escudo not null,
    monto_original_sol   bigint not null,
    precio_sol_aporte    numeric(20, 8),
    precio_conversion    numeric(20, 8) not null check (precio_conversion > 0),
    origen_precio        origen_precio not null,
    estado_actual        activo_resguardo not null,
    monto_entrada        bigint not null check (monto_entrada > 0),
    saldo_resultante     bigint not null check (saldo_resultante >= 0),
    timestamp_evento     timestamptz not null default now()
);

-- -----------------------------------------------------------------------------
-- Índices
-- -----------------------------------------------------------------------------
create index if not exists idx_meta_estado            on meta (estado);
create index if not exists idx_meta_usuario_usuario   on meta_usuario (id_usuario);
create index if not exists idx_pago_meta              on pago (id_meta);
create index if not exists idx_pago_estado            on pago (estado);
create index if not exists idx_extraccion_meta        on extraccion (id_meta);
create index if not exists idx_deposito_extraccion    on deposito (id_extraccion);
create index if not exists idx_cuorum_extraccion      on cuorum (id_extraccion);
create index if not exists idx_auditoria_escudo_meta  on auditoria_escudo (id_meta, timestamp_evento);

-- -----------------------------------------------------------------------------
-- RLS: sin políticas, ni anon ni authenticated ven nada; service_role lo omite.
-- -----------------------------------------------------------------------------
alter table usuario          enable row level security;
alter table desafio_wallet   enable row level security;
alter table meta             enable row level security;
alter table meta_usuario     enable row level security;
alter table pago             enable row level security;
alter table extraccion       enable row level security;
alter table deposito         enable row level security;
alter table cuorum           enable row level security;
alter table auditoria_escudo enable row level security;

-- service_role omite RLS, pero necesita privilegios SQL explícitos en estas tablas.
grant select, insert, update on table
    usuario,
    desafio_wallet,
    meta,
    meta_usuario,
    pago,
    extraccion,
    deposito,
    cuorum,
    auditoria_escudo
to service_role;

-- -----------------------------------------------------------------------------
-- El creador de una meta queda como primer miembro activo.
-- -----------------------------------------------------------------------------
create or replace function agregar_creador_como_miembro() returns trigger
language plpgsql as $$
begin
    insert into meta_usuario (id_meta, id_usuario) values (new.id_meta, new.id_creador);
    return new;
end $$;

drop trigger if exists trg_meta_creador on meta;
create trigger trg_meta_creador after insert on meta
    for each row execute function agregar_creador_como_miembro();

-- -----------------------------------------------------------------------------
-- acreditar_pago: marca el pago como completado y actualiza el libro mayor en
-- una sola transacción. Si la meta está en SOL, recalcula precio_referencia
-- como promedio ponderado por lamports.
-- -----------------------------------------------------------------------------
create or replace function acreditar_pago(
    p_id_pago            uuid,
    p_monto              bigint,
    p_precio_sol_aporte  numeric,
    p_monto_usdc         bigint default 0
) returns meta
language plpgsql as $$
declare
    v_pago  pago;
    v_meta  meta;
begin
    if p_monto is null or p_monto <= 0 then
        raise exception 'monto_invalido';
    end if;

    select * into v_pago from pago where id_pago = p_id_pago for update;
    if not found then raise exception 'pago_no_encontrado'; end if;
    if v_pago.estado <> 'procesando' then raise exception 'pago_ya_procesado'; end if;

    select * into v_meta from meta where id_meta = v_pago.id_meta for update;
    if v_meta.estado <> 'activo' then raise exception 'meta_no_activa'; end if;

    update pago
       set estado = 'completada', monto = p_monto,
           precio_sol_aporte = p_precio_sol_aporte, detalle_error = null
     where id_pago = p_id_pago;

    if v_meta.activo_actual = 'USDC' then
        if p_monto_usdc is null or p_monto_usdc <= 0 then
            raise exception 'monto_usdc_invalido';
        end if;
        update meta
        set abonado = abonado + p_monto,
            saldo_usdc = saldo_usdc + p_monto_usdc
        where id_meta = v_pago.id_meta
        returning * into v_meta;
    else
        update meta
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

-- -----------------------------------------------------------------------------
-- registrar_conversion_escudo: aplica en el libro mayor una conversión
-- SOL <-> USDC de toda la meta y deja el evento en auditoria_escudo.
-- p_monto_salida lo calcula el backend con el precio usado (swap simulado).
-- -----------------------------------------------------------------------------
create or replace function registrar_conversion_escudo(
    p_id_meta       uuid,
    p_tipo_evento   evento_escudo,
    p_precio        numeric,
    p_origen        origen_precio,
    p_monto_entrada bigint,
    p_monto_salida  bigint
) returns meta
language plpgsql as $$
declare
    v_meta     meta;
    v_entrada  bigint;
begin
    if p_precio is null or p_precio <= 0 then raise exception 'precio_invalido'; end if;
    if p_monto_entrada is null or p_monto_entrada <= 0 then
        raise exception 'monto_entrada_invalido';
    end if;
    if p_monto_salida is null or p_monto_salida < 0 then raise exception 'monto_invalido'; end if;

    select * into v_meta from meta where id_meta = p_id_meta for update;
    if not found then raise exception 'meta_no_encontrada'; end if;
    if v_meta.estado <> 'activo' then raise exception 'meta_no_activa'; end if;
    if exists (
        select 1 from extraccion
        where id_meta = p_id_meta and estado = 'aprobada'
    ) or exists (
        select 1
        from deposito d
        join extraccion e on e.id_extraccion = d.id_extraccion
        where e.id_meta = p_id_meta and d.estado <> 'completado'
    ) then
        raise exception 'extraccion_en_proceso';
    end if;

    if p_tipo_evento = 'SOL_A_USDC' then
        v_entrada := v_meta.saldo_lamports;
        if v_entrada = 0 then raise exception 'sin_saldo_sol'; end if;
        if v_entrada <> p_monto_entrada then raise exception 'saldo_cambio'; end if;
        update meta
           set saldo_lamports = 0, saldo_usdc = saldo_usdc + p_monto_salida,
               activo_actual = 'USDC', precio_referencia = p_precio
         where id_meta = p_id_meta
        returning * into v_meta;
    else
        v_entrada := v_meta.saldo_usdc;
        if v_entrada = 0 then raise exception 'sin_saldo_usdc'; end if;
        if v_entrada <> p_monto_entrada then raise exception 'saldo_cambio'; end if;
        update meta
           set saldo_usdc = 0, saldo_lamports = saldo_lamports + p_monto_salida,
               activo_actual = 'SOL', precio_referencia = p_precio
         where id_meta = p_id_meta
        returning * into v_meta;
    end if;

    insert into auditoria_escudo (
        id_meta, tipo_evento, monto_original_sol, precio_sol_aporte, precio_conversion,
        origen_precio, estado_actual, monto_entrada, saldo_resultante
    ) values (
        p_id_meta, p_tipo_evento, v_meta.abonado,
        (select round(sum(monto * precio_sol_aporte) / nullif(sum(monto), 0), 8)
           from pago where id_meta = p_id_meta and estado = 'completada'),
        p_precio, p_origen, v_meta.activo_actual, v_entrada, p_monto_salida
    );

    return v_meta;
end $$;

-- -----------------------------------------------------------------------------
-- registrar_voto: guarda el voto firmado de un miembro activo y, si se alcanza
-- el cuórum, pasa la extracción a 'aprobada'. Un voto negativo la rechaza,
-- porque se exige unanimidad (Art. 1.3).
-- -----------------------------------------------------------------------------
create or replace function registrar_voto(
    p_id_extraccion  uuid,
    p_id_usuario     uuid,
    p_estado         voto_cuorum,
    p_mensaje        text,
    p_firma          text
) returns extraccion
language plpgsql as $$
declare
    v_ext  extraccion;
begin
    select * into v_ext from extraccion where id_extraccion = p_id_extraccion for update;
    if not found then raise exception 'extraccion_no_encontrada'; end if;
    if v_ext.estado <> 'pendiente' then raise exception 'extraccion_cerrada'; end if;

    if not exists (
        select 1 from meta_usuario
         where id_meta = v_ext.id_meta and id_usuario = p_id_usuario and estado = 'activo'
    ) then
        raise exception 'usuario_no_es_miembro_activo';
    end if;

    insert into cuorum (id_meta, id_extraccion, id_usuario, motivo, estado, no_repudio, mensaje_firmado)
    values (v_ext.id_meta, p_id_extraccion, p_id_usuario, v_ext.motivo, p_estado, p_firma, p_mensaje);

    update extraccion
       set cuorum_actual = cuorum_actual + (case when p_estado = 'aprobado' then 1 else 0 end),
           estado = case
               when p_estado = 'negativo' then 'rechazada'::estado_extraccion
               when p_estado = 'aprobado' and cuorum_actual + 1 >= cuorum_necesario then 'aprobada'::estado_extraccion
               else estado
           end
     where id_extraccion = p_id_extraccion
    returning * into v_ext;

    return v_ext;
end $$;

-- ---------------------------------------------------------------------------
-- crear_depositos: registra de forma atómica todos los pagos de una extracción
-- ya aprobada, antes de enviar fondos a Solana.
-- ---------------------------------------------------------------------------
create or replace function crear_depositos(
    p_id_extraccion uuid,
    p_depositos jsonb
) returns jsonb
language plpgsql as $$
declare
    v_extraccion extraccion;
    v_meta meta;
    v_item jsonb;
    v_deposito deposito;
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
    from extraccion
    where id_extraccion = p_id_extraccion;
    if not found then raise exception 'extraccion_no_encontrada'; end if;
    select * into v_meta
    from meta
    where id_meta = v_extraccion.id_meta
    for update;
    if not found then raise exception 'meta_no_encontrada'; end if;
    select * into v_extraccion
    from extraccion
    where id_extraccion = p_id_extraccion
    for update;
    if v_extraccion.estado <> 'aprobada' then
        raise exception 'extraccion_no_aprobada';
    end if;
    if exists (select 1 from deposito where id_extraccion = p_id_extraccion) then
        raise exception 'depositos_ya_registrados';
    end if;
    if exists (
        select 1
        from extraccion e
        join deposito d on d.id_extraccion = e.id_extraccion
        where e.id_meta = v_extraccion.id_meta
          and e.id_extraccion <> p_id_extraccion
          and d.estado <> 'completado'
    ) then
        raise exception 'otra_extraccion_tiene_depositos_pendientes';
    end if;
    if exists (
        select 1
        from extraccion e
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
            select 1 from meta_usuario
            where id_meta = v_extraccion.id_meta
              and id_usuario = v_id_usuario
              and estado = 'activo'
        ) then
            raise exception 'beneficiario_no_es_miembro_activo';
        end if;
        if v_activo <> 'SOL' and v_activo <> 'USDC' then
            raise exception 'activo_deposito_invalido';
        end if;

        insert into deposito (
            id_extraccion, id_usuario, cuenta_destino, activo, monto
        ) values (
            p_id_extraccion, v_id_usuario, v_destino, v_activo, v_monto
        )
        returning * into v_deposito;
        v_resultado := v_resultado || jsonb_build_array(to_jsonb(v_deposito));
    end loop;

    return v_resultado;
end $$;

-- ---------------------------------------------------------------------------
-- finalizar_deposito: descuenta el ledger y confirma el depósito en una
-- transacción, después de que Solana haya confirmado el envío.
-- ---------------------------------------------------------------------------
create or replace function finalizar_deposito(
    p_id_deposito uuid,
    p_hash_transaccion text
) returns deposito
language plpgsql as $$
declare
    v_deposito deposito;
    v_meta meta;
begin
    if p_hash_transaccion is null or btrim(p_hash_transaccion) = '' then
        raise exception 'hash_transaccion_obligatorio';
    end if;

    select * into v_deposito
    from deposito
    where id_deposito = p_id_deposito
    for update;
    if not found then raise exception 'deposito_no_encontrado'; end if;
    if v_deposito.estado <> 'procesando' then
        raise exception 'deposito_no_esta_procesando';
    end if;

    select * into v_meta
    from meta
    where id_meta = (select id_meta from extraccion where id_extraccion = v_deposito.id_extraccion)
    for update;
    if not found then raise exception 'meta_no_encontrada'; end if;

    if v_deposito.activo = 'SOL' then
        if v_meta.saldo_lamports < v_deposito.monto then
            raise exception 'saldo_sol_insuficiente_en_ledger';
        end if;
        update meta
        set saldo_lamports = saldo_lamports - v_deposito.monto
        where id_meta = v_meta.id_meta;
    else
        if v_meta.saldo_usdc < v_deposito.monto then
            raise exception 'saldo_usdc_insuficiente_en_ledger';
        end if;
        update meta
        set saldo_usdc = saldo_usdc - v_deposito.monto
        where id_meta = v_meta.id_meta;
    end if;

    update deposito
    set estado = 'completado',
        hash_transaccion = p_hash_transaccion,
        detalle_error = null,
        hora_fecha_deposito = now()
    where id_deposito = p_id_deposito
    returning * into v_deposito;

    if not exists (
        select 1 from deposito
        where id_extraccion = v_deposito.id_extraccion
          and estado <> 'completado'
    ) then
        update extraccion
        set estado = 'ejecutada'
        where id_extraccion = v_deposito.id_extraccion;
    end if;

    return v_deposito;
end $$;

-- ---------------------------------------------------------------------------
-- registrar_salida_miembro: marca la salida y recalcula cuórums pendientes en
-- una transacción. Si sale el último miembro, la meta queda cancelada.
-- ---------------------------------------------------------------------------
create or replace function registrar_salida_miembro(
    p_id_meta uuid,
    p_id_usuario uuid,
    p_id_extraccion_salida uuid
) returns jsonb
language plpgsql as $$
declare
    v_miembro meta_usuario;
    v_extraccion record;
    v_miembros_activos integer;
    v_aprobados integer;
    v_aprobadas uuid[] := array[]::uuid[];
begin
    perform 1 from meta where id_meta = p_id_meta for update;
    if not found then raise exception 'meta_no_encontrada'; end if;
    if not exists (
        select 1 from extraccion
        where id_extraccion = p_id_extraccion_salida
          and id_meta = p_id_meta
          and id_solicitante = p_id_usuario
          and motivo = 'retiro de un miembro'
          and estado = 'aprobada'
    ) then
        raise exception 'extraccion_salida_invalida';
    end if;

    update meta_usuario
    set estado = 'salio', hora_fecha_salida = now()
    where id_meta = p_id_meta
      and id_usuario = p_id_usuario
      and estado = 'activo'
    returning * into v_miembro;
    if not found then raise exception 'miembro_no_activo'; end if;

    select count(*) into v_miembros_activos
    from meta_usuario
    where id_meta = p_id_meta and estado = 'activo';

    if v_miembros_activos = 0 then
        update meta set estado = 'cancelado' where id_meta = p_id_meta;
    end if;

    for v_extraccion in
        select id_extraccion
        from extraccion
        where id_meta = p_id_meta
          and id_extraccion <> p_id_extraccion_salida
          and estado = 'pendiente'
        for update
    loop
        select count(*) into v_aprobados
        from cuorum c
        join meta_usuario mu
          on mu.id_meta = c.id_meta and mu.id_usuario = c.id_usuario
        where c.id_extraccion = v_extraccion.id_extraccion
          and c.estado = 'aprobado'
          and mu.estado = 'activo';

        update extraccion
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
