-- Atomic, idempotent hosted-credit usage debit.
-- Apply after docs/supabase-billing.sql. Keep this function service-role only.

create table if not exists usage_charge_requests (
  team_id uuid not null references teams(id) on delete cascade,
  idempotency_key text not null,
  usage_type text not null,
  quantity integer not null check (quantity > 0),
  delta_cents integer not null check (delta_cents < 0),
  balance_cents integer,
  status text not null default 'processing' check (status in ('processing', 'completed', 'blocked')),
  created_at timestamptz not null default now(),
  completed_at timestamptz,
  primary key (team_id, idempotency_key)
);

alter table usage_charge_requests enable row level security;
revoke all on usage_charge_requests from anon, authenticated;
grant select, insert, update, delete on usage_charge_requests to service_role;

create or replace function public.apply_hosted_usage_charge(
  p_team_id uuid,
  p_idempotency_key text,
  p_usage_type text,
  p_quantity integer,
  p_delta_cents integer
) returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_request usage_charge_requests%rowtype;
  v_balance integer;
  v_rows integer;
begin
  if p_team_id is null
    or p_idempotency_key is null
    or length(btrim(p_idempotency_key)) < 8
    or length(p_idempotency_key) > 200
    or p_usage_type is null
    or p_quantity is null or p_quantity < 1
    or p_delta_cents is null or p_delta_cents >= 0 then
    raise exception 'Invalid usage charge arguments' using errcode = '22023';
  end if;

  insert into usage_charge_requests (
    team_id, idempotency_key, usage_type, quantity, delta_cents
  ) values (
    p_team_id, p_idempotency_key, p_usage_type, p_quantity, p_delta_cents
  ) on conflict (team_id, idempotency_key) do nothing;

  select * into v_request
  from usage_charge_requests
  where team_id = p_team_id and idempotency_key = p_idempotency_key
  for update;

  if v_request.usage_type <> p_usage_type
    or v_request.quantity <> p_quantity
    or v_request.delta_cents <> p_delta_cents then
    raise exception 'Idempotency key reused with different charge parameters'
      using errcode = '22023';
  end if;

  if v_request.status = 'completed' then
    return jsonb_build_object(
      'ok', true, 'billed', true, 'replayed', true,
      'deltaCents', v_request.delta_cents,
      'balanceCents', v_request.balance_cents
    );
  end if;

  if v_request.status = 'blocked' then
    return jsonb_build_object(
      'ok', false, 'billed', false, 'blocked', true, 'replayed', true,
      'message', 'Insufficient credits',
      'balanceCents', v_request.balance_cents
    );
  end if;

  update team_billing
  set credit_balance_cents = coalesce(credit_balance_cents, 0) + p_delta_cents,
      last_usage_at = now(),
      updated_at = now()
  where team_id = p_team_id
    and mode in ('hosted_lite', 'hosted_plan')
    and coalesce(credit_balance_cents, 0) + p_delta_cents >= 0
  returning credit_balance_cents into v_balance;

  get diagnostics v_rows = row_count;
  if v_rows = 0 then
    select coalesce(credit_balance_cents, 0) into v_balance
    from team_billing
    where team_id = p_team_id
    for update;

    update usage_charge_requests
    set status = 'blocked',
        balance_cents = v_balance,
        completed_at = now()
    where team_id = p_team_id and idempotency_key = p_idempotency_key;

    return jsonb_build_object(
      'ok', false, 'billed', false, 'blocked', true, 'replayed', false,
      'message', 'Insufficient credits', 'balanceCents', v_balance
    );
  end if;

  insert into usage_events (team_id, type, quantity, created_at)
  values (p_team_id, p_usage_type, p_quantity, now());

  insert into credit_ledger (team_id, delta_cents, reason, source, created_at)
  values (p_team_id, p_delta_cents, 'usage', 'app', now());

  update usage_charge_requests
  set status = 'completed', balance_cents = v_balance, completed_at = now()
  where team_id = p_team_id and idempotency_key = p_idempotency_key;

  return jsonb_build_object(
    'ok', true, 'billed', true, 'replayed', false,
    'deltaCents', p_delta_cents, 'balanceCents', v_balance
  );
end;
$$;

revoke all on function public.apply_hosted_usage_charge(uuid, text, text, integer, integer) from public, anon, authenticated;
grant execute on function public.apply_hosted_usage_charge(uuid, text, text, integer, integer) to service_role;
