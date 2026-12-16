-- Tech Launch Radar: run once in the Supabase SQL editor (or `supabase db query < supabase/schema.sql`).
-- Only the Vercel API talks to this database, with the secret (service role) key.
-- Row level security is on with no policies, and anon/authenticated get no grants, so the
-- public anon key can read or write nothing here.

create table if not exists public.alerts (
  mint        text primary key,
  ts          bigint not null,
  data        jsonb  not null,
  received_at timestamptz not null default now()
);
create index if not exists alerts_ts_idx on public.alerts (ts desc);

create table if not exists public.heartbeat (
  id         int primary key default 1 check (id = 1),
  data       jsonb not null,
  updated_at timestamptz not null default now()
);

create table if not exists public.login_attempts (
  ip           text primary key,
  tries        int not null,
  window_start timestamptz not null
);

alter table public.alerts         enable row level security;
alter table public.heartbeat      enable row level security;
alter table public.login_attempts enable row level security;
revoke all on public.alerts, public.heartbeat, public.login_attempts from anon, authenticated;

-- Store one alert and keep only the newest 300.
create or replace function public.ingest_alert(p jsonb) returns void
language plpgsql set search_path = public as $$
begin
  insert into alerts (mint, ts, data) values (p->>'mint', (p->>'ts')::bigint, p)
  on conflict (mint) do update set ts = excluded.ts, data = excluded.data, received_at = now();
  delete from alerts where mint in (select mint from alerts order by ts desc offset 300);
end $$;

create or replace function public.set_heartbeat(p jsonb) returns void
language sql set search_path = public as $$
  insert into heartbeat (id, data, updated_at) values (1, p, now())
  on conflict (id) do update set data = excluded.data, updated_at = now();
$$;

-- Count a login attempt for this IP in a 15 minute window; returns the count so far.
create or replace function public.login_hit(p_ip text) returns int
language sql set search_path = public as $$
  insert into login_attempts as l (ip, tries, window_start) values (p_ip, 1, now())
  on conflict (ip) do update set
    tries        = case when l.window_start < now() - interval '15 minutes' then 1 else l.tries + 1 end,
    window_start = case when l.window_start < now() - interval '15 minutes' then now() else l.window_start end
  returning tries;
$$;

revoke all on function public.ingest_alert(jsonb), public.set_heartbeat(jsonb), public.login_hit(text)
  from public, anon, authenticated;
grant execute on function public.ingest_alert(jsonb), public.set_heartbeat(jsonb), public.login_hit(text)
  to service_role;
