-- Retry-safe Stripe webhook processing and atomic credit grants.
-- Apply after 202612200001_atomic_usage_charges.sql and docs/supabase-billing.sql.

alter table public.billing_events
  add column if not exists status text not null default 'processed'
    check (status in ('processing', 'processed', 'failed')),
  add column if not exists attempts integer not null default 1,
  add column if not exists processing_started_at timestamptz,
  add column if not exists processed_at timestamptz,
  add column if not exists last_error text;

create table if not exists public.stripe_credit_grants (
  stripe_event_id text primary key,
  team_id uuid not null references public.teams(id) on delete cascade,
  delta_cents integer not null check (delta_cents > 0),
  reason text not null,
  created_at timestamptz not null default now()
);

alter table public.stripe_credit_grants enable row level security;
revoke all on public.stripe_credit_grants from public, anon, authenticated;
grant select, insert, update, delete on public.stripe_credit_grants to service_role;

create or replace function public.claim_stripe_webhook_event(
  p_event_id text,
  p_event_type text,
  p_payload jsonb,
  p_lease_seconds integer default 300
) returns text
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_status text;
  v_lease integer := greatest(30, least(coalesce(p_lease_seconds, 300), 3600));
begin
  if p_event_id is null or length(btrim(p_event_id)) < 8
    or p_event_type is null or p_payload is null then
    raise exception 'Invalid Stripe event claim' using errcode = '22023';
  end if;

  insert into public.billing_events (
    stripe_event_id, type, payload, status, attempts, processing_started_at, created_at
  ) values (
    p_event_id, p_event_type, p_payload, 'processing', 1, now(), now()
  )
  on conflict (stripe_event_id) do update
    set type = excluded.type,
        payload = excluded.payload,
        status = 'processing',
        attempts = public.billing_events.attempts + 1,
        processing_started_at = now(),
        last_error = null
    where public.billing_events.status = 'failed'
       or (
         public.billing_events.status = 'processing'
         and public.billing_events.processing_started_at
             < now() - make_interval(secs => v_lease)
       )
  returning status into v_status;

  if v_status = 'processing' then
    return 'claimed';
  end if;

  select status into v_status
  from public.billing_events
  where stripe_event_id = p_event_id;

  if v_status = 'processed' then
    return 'processed';
  end if;
  return 'busy';
end;
$$;

create or replace function public.complete_stripe_webhook_event(
  p_event_id text
) returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_rows integer;
begin
  update public.billing_events
  set status = 'processed',
      processed_at = now(),
      last_error = null
  where stripe_event_id = p_event_id and status = 'processing';
  get diagnostics v_rows = row_count;
  return v_rows = 1;
end;
$$;

create or replace function public.fail_stripe_webhook_event(
  p_event_id text,
  p_error text
) returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_rows integer;
begin
  update public.billing_events
  set status = 'failed',
      last_error = left(coalesce(p_error, 'Unknown webhook error'), 2000)
  where stripe_event_id = p_event_id and status = 'processing';
  get diagnostics v_rows = row_count;
  return v_rows = 1;
end;
$$;

create or replace function public.apply_stripe_credit_grant(
  p_team_id uuid,
  p_stripe_event_id text,
  p_delta_cents integer,
  p_reason text,
  p_source text default 'stripe'
) returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_grant public.stripe_credit_grants%rowtype;
  v_balance integer;
begin
  if p_team_id is null
    or p_stripe_event_id is null or length(btrim(p_stripe_event_id)) < 8
    or p_delta_cents is null or p_delta_cents <= 0
    or p_reason is null or length(btrim(p_reason)) = 0 then
    raise exception 'Invalid Stripe credit grant' using errcode = '22023';
  end if;

  insert into public.stripe_credit_grants (
    stripe_event_id, team_id, delta_cents, reason
  ) values (
    p_stripe_event_id, p_team_id, p_delta_cents, p_reason
  )
  on conflict (stripe_event_id) do nothing
  returning * into v_grant;

  if not found then
    select * into v_grant
    from public.stripe_credit_grants
    where stripe_event_id = p_stripe_event_id
    for update;

    if v_grant.team_id <> p_team_id
      or v_grant.delta_cents <> p_delta_cents
      or v_grant.reason <> p_reason then
      raise exception 'Stripe event reused with different credit grant parameters'
        using errcode = '22023';
    end if;

    select coalesce(credit_balance_cents, 0) into v_balance
    from public.team_billing
    where team_id = p_team_id;

    return jsonb_build_object(
      'ok', true, 'replayed', true,
      'deltaCents', v_grant.delta_cents,
      'balanceCents', coalesce(v_balance, 0)
    );
  end if;

  update public.team_billing
  set credit_balance_cents = coalesce(credit_balance_cents, 0) + p_delta_cents,
      updated_at = now()
  where team_id = p_team_id
  returning credit_balance_cents into v_balance;

  if not found then
    raise exception 'Team billing record does not exist for Stripe credit grant';
  end if;

  insert into public.credit_ledger (
    team_id, delta_cents, reason, source, stripe_event_id, created_at
  ) values (
    p_team_id, p_delta_cents, p_reason, coalesce(p_source, 'stripe'), p_stripe_event_id, now()
  );

  return jsonb_build_object(
    'ok', true, 'replayed', false,
    'deltaCents', p_delta_cents,
    'balanceCents', v_balance
  );
end;
$$;

revoke all on function public.claim_stripe_webhook_event(text, text, jsonb, integer) from public, anon, authenticated;
revoke all on function public.complete_stripe_webhook_event(text) from public, anon, authenticated;
revoke all on function public.fail_stripe_webhook_event(text, text) from public, anon, authenticated;
revoke all on function public.apply_stripe_credit_grant(uuid, text, integer, text, text) from public, anon, authenticated;

grant execute on function public.claim_stripe_webhook_event(text, text, jsonb, integer) to service_role;
grant execute on function public.complete_stripe_webhook_event(text) to service_role;
grant execute on function public.fail_stripe_webhook_event(text, text) to service_role;
grant execute on function public.apply_stripe_credit_grant(uuid, text, integer, text, text) to service_role;
