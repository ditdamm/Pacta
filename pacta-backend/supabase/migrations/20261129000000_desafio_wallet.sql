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

create index if not exists idx_desafio_wallet_expira
    on desafio_wallet (expira_en);

alter table desafio_wallet enable row level security;
