begin;

grant select, insert, update on table
    public.usuario,
    public.desafio_wallet,
    public.meta,
    public.meta_usuario,
    public.pago,
    public.extraccion,
    public.deposito,
    public.cuorum,
    public.auditoria_escudo
to service_role;

commit;
