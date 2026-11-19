-- Run in Supabase SQL editor. All tables use RLS: users see only their own rows.
create table if not exists public.emission_records (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  kind text not null check (kind in ('prediction','fraud','risk')),
  input jsonb not null,
  result jsonb not null,
  created_at timestamptz not null default now()
);
create table if not exists public.credit_transactions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  tx_type text not null check (tx_type in ('reward','penalty','grace_start','grace_cancel','certificate','purchase','sale','retire','transfer_out')),
  amount numeric not null default 0,
  band text,
  tx_hash text,
  network text,
  contract_address text,
  tx_status text default 'confirmed',
  note text,
  created_at timestamptz not null default now()
);
create table if not exists public.wallets (
  user_id uuid primary key references auth.users(id) on delete cascade,
  address text not null,
  updated_at timestamptz not null default now()
);
create table if not exists public.grace_periods (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  penalty numeric not null,
  deadline timestamptz not null,
  status text not null default 'active' check (status in ('active','cancelled','enforced')),
  created_at timestamptz not null default now()
);
create table if not exists public.challenges (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null,
  description text,
  status text not null default 'open' check (status in ('open','done')),
  created_at timestamptz not null default now()
);
create table if not exists public.marketplace_listings (
  id uuid primary key default gen_random_uuid(),
  seller_id uuid not null references auth.users(id) on delete cascade,
  amount numeric not null check (amount > 0),
  price_per_credit numeric not null check (price_per_credit >= 0),
  status text not null default 'open' check (status in ('open','sold','cancelled')),
  tx_hash text,
  network text,
  contract_address text,
  created_at timestamptz not null default now()
);

-- Idempotency guard for the reward/penalty engine: one outcome per user+band+day.
create unique index if not exists credit_outcome_once
  on public.credit_transactions (user_id, band, (date_trunc('day', created_at)))
  where tx_type in ('reward','penalty','grace_start');

do $$ declare t text; begin
  foreach t in array array['emission_records','credit_transactions','wallets','grace_periods','challenges'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists own_rows on public.%I', t);
    execute format('create policy own_rows on public.%I for all using (auth.uid() = user_id) with check (auth.uid() = user_id)', t);
  end loop;
end $$;

alter table public.marketplace_listings enable row level security;
drop policy if exists listings_read on public.marketplace_listings;
create policy listings_read on public.marketplace_listings for select using (true);
drop policy if exists listings_write on public.marketplace_listings;
create policy listings_write on public.marketplace_listings for all using (auth.uid() = seller_id) with check (auth.uid() = seller_id);
