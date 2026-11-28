-- GroceryBrain Phase 3 core schema for one business and multiple user profiles.
-- Apply using Supabase SQL Editor or the Supabase CLI. No external action is run here.

create extension if not exists pgcrypto;

create table if not exists public.profiles (
    id uuid primary key references auth.users(id) on delete cascade,
    email text,
    display_name text,
    role text not null default 'staff' check (role in ('admin', 'manager', 'staff')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create or replace function public.create_profile_for_auth_user()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles (id, email, display_name)
  values (new.id, new.email, coalesce(new.raw_user_meta_data ->> 'display_name', ''))
  on conflict (id) do nothing;
  return new;
end;
$$;
drop trigger if exists on_auth_user_created_grocerybrain on auth.users;
create trigger on_auth_user_created_grocerybrain after insert on auth.users
for each row execute procedure public.create_profile_for_auth_user();
insert into public.profiles (id, email, display_name)
select id, email, coalesce(raw_user_meta_data ->> 'display_name', '') from auth.users
on conflict (id) do nothing;

create table if not exists public.categories (
    id uuid primary key default gen_random_uuid(),
    name text not null unique,
    created_at timestamptz not null default now()
);

create table if not exists public.products (
    id uuid primary key default gen_random_uuid(),
    product_id text not null unique,
    product_name text not null,
    category_id uuid references public.categories(id) on delete set null,
    supplier_id text,
    supplier_name text,
    warehouse_location text,
    stock_quantity integer not null default 0 check (stock_quantity >= 0),
    reorder_level integer not null default 0 check (reorder_level >= 0),
    reorder_quantity integer not null default 0 check (reorder_quantity >= 0),
    unit_price numeric(12,2) not null default 0 check (unit_price >= 0),
    date_received date,
    last_order_date date,
    expiration_date date,
    sales_volume integer not null default 0 check (sales_volume >= 0),
    inventory_turnover_rate numeric(12,3) not null default 0 check (inventory_turnover_rate >= 0),
    status text not null check (status in ('Active', 'Backordered', 'Discontinued')),
    created_by uuid references public.profiles(id) on delete set null,
    updated_by uuid references public.profiles(id) on delete set null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists idx_products_category on public.products(category_id);
create index if not exists idx_products_status_stock on public.products(status, stock_quantity);
create index if not exists idx_products_expiration on public.products(expiration_date) where expiration_date is not null;

create table if not exists public.inventory_movements (
    id uuid primary key default gen_random_uuid(),
    product_id uuid not null references public.products(id) on delete restrict,
    movement_type text not null check (movement_type in ('receipt', 'sale', 'adjustment', 'return', 'write_off')),
    quantity_delta integer not null check (quantity_delta <> 0),
    reference text,
    created_by uuid references public.profiles(id) on delete set null,
    created_at timestamptz not null default now()
);
create index if not exists idx_inventory_movements_product_time on public.inventory_movements(product_id, created_at desc);

create table if not exists public.sales_transactions (
    id uuid primary key default gen_random_uuid(),
    external_id text unique,
    sold_at timestamptz not null,
    created_by uuid references public.profiles(id) on delete set null,
    created_at timestamptz not null default now()
);
create index if not exists idx_sales_transactions_sold_at on public.sales_transactions(sold_at desc);

create table if not exists public.sales_lines (
    id uuid primary key default gen_random_uuid(),
    transaction_id uuid not null references public.sales_transactions(id) on delete cascade,
    product_id uuid not null references public.products(id) on delete restrict,
    quantity numeric(12,3) not null check (quantity > 0),
    unit_price numeric(12,2) not null check (unit_price >= 0),
    created_at timestamptz not null default now()
);
create index if not exists idx_sales_lines_product on public.sales_lines(product_id);
create index if not exists idx_sales_lines_transaction on public.sales_lines(transaction_id);

create table if not exists public.demand_forecasts (
    id uuid primary key default gen_random_uuid(),
    product_id uuid not null references public.products(id) on delete cascade,
    predicted_demand numeric(12,3) not null check (predicted_demand >= 0),
    horizon text not null,
    model_name text not null,
    metrics jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    created_by uuid references public.profiles(id) on delete set null
);
create index if not exists idx_forecasts_product_time on public.demand_forecasts(product_id, created_at desc);

create table if not exists public.replenishment_recommendations (
    id uuid primary key default gen_random_uuid(),
    product_id uuid not null references public.products(id) on delete restrict,
    recommended_quantity integer not null check (recommended_quantity > 0),
    estimated_cost numeric(12,2) not null check (estimated_cost >= 0),
    reasoning jsonb not null,
    predicted_demand numeric(12,3) check (predicted_demand is null or predicted_demand >= 0),
    safety_stock integer not null default 0 check (safety_stock >= 0),
    calculation_inputs jsonb not null default '{}'::jsonb,
    status text not null default 'pending_approval' check (status in ('pending_approval', 'approved', 'rejected', 'ordered')),
    requires_approval boolean not null default true check (requires_approval),
    created_by uuid references public.profiles(id) on delete set null,
    decided_by uuid references public.profiles(id) on delete set null,
    decision_reason text,
    created_at timestamptz not null default now(),
    decided_at timestamptz
);
create index if not exists idx_recommendations_status_time on public.replenishment_recommendations(status, created_at desc);
create index if not exists idx_recommendations_product on public.replenishment_recommendations(product_id, created_at desc);

create table if not exists public.purchase_orders (
    id uuid primary key default gen_random_uuid(),
    recommendation_id uuid not null unique references public.replenishment_recommendations(id) on delete restrict,
    status text not null default 'pending_approval' check (status in ('pending_approval', 'approved', 'rejected', 'executed')),
    created_by uuid not null references public.profiles(id) on delete restrict,
    approved_by uuid references public.profiles(id) on delete restrict,
    executed_by uuid references public.profiles(id) on delete restrict,
    approved_at timestamptz,
    executed_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    check (status <> 'executed' or (approved_by is not null and approved_at is not null and executed_by is not null and executed_at is not null))
);
create index if not exists idx_purchase_orders_status_time on public.purchase_orders(status, created_at desc);

create table if not exists public.purchase_order_items (
    id uuid primary key default gen_random_uuid(),
    purchase_order_id uuid not null references public.purchase_orders(id) on delete cascade,
    product_id uuid not null references public.products(id) on delete restrict,
    quantity integer not null check (quantity > 0),
    unit_price numeric(12,2) not null check (unit_price >= 0),
    unique (purchase_order_id, product_id)
);

create table if not exists public.approval_history (
    id uuid primary key default gen_random_uuid(),
    recommendation_id uuid references public.replenishment_recommendations(id) on delete restrict,
    purchase_order_id uuid references public.purchase_orders(id) on delete restrict,
    decision text not null check (decision in ('approved', 'rejected', 'executed')),
    reason text,
    decided_by uuid not null references public.profiles(id) on delete restrict,
    created_at timestamptz not null default now(),
    check (recommendation_id is not null or purchase_order_id is not null)
);
create index if not exists idx_approval_history_recommendation on public.approval_history(recommendation_id, created_at desc);
create index if not exists idx_approval_history_order on public.approval_history(purchase_order_id, created_at desc);

create or replace function public.apply_stock_movement(
  p_product_id uuid, p_quantity_delta integer, p_movement_type text,
  p_actor_id uuid, p_reference text default null
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare updated_product public.products%rowtype; movement public.inventory_movements%rowtype;
begin
  update public.products set stock_quantity = stock_quantity + p_quantity_delta, updated_at = now()
  where id = p_product_id and stock_quantity + p_quantity_delta >= 0 returning * into updated_product;
  if not found then raise exception 'product not found or stock would become negative'; end if;
  insert into public.inventory_movements(product_id, movement_type, quantity_delta, reference, created_by)
  values (p_product_id, p_movement_type, p_quantity_delta, p_reference, p_actor_id) returning * into movement;
  return jsonb_build_object('product', to_jsonb(updated_product), 'movement', to_jsonb(movement));
end;
$$;

create or replace function public.record_sales_transaction(
  p_sold_at timestamptz, p_external_id text, p_actor_id uuid, p_lines jsonb
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare tx public.sales_transactions%rowtype; line jsonb; product public.products%rowtype; qty integer; sale_line public.sales_lines%rowtype; result_lines jsonb := '[]'::jsonb;
begin
  if jsonb_typeof(p_lines) <> 'array' or jsonb_array_length(p_lines) < 1 then raise exception 'at least one line is required'; end if;
  insert into public.sales_transactions(external_id, sold_at, created_by) values (p_external_id, p_sold_at, p_actor_id) returning * into tx;
  for line in select * from jsonb_array_elements(p_lines) loop
    select * into product from public.products where product_id = line->>'product_id' for update;
    if not found then raise exception 'product not found: %', line->>'product_id'; end if;
    qty := (line->>'quantity')::integer;
    if qty <= 0 or (line->>'quantity')::numeric <> qty then raise exception 'sales quantity must be a positive whole number'; end if;
    update public.products set stock_quantity = stock_quantity - qty, updated_at = now()
      where id = product.id and stock_quantity >= qty;
    if not found then raise exception 'insufficient stock for product %', product.product_id; end if;
    insert into public.sales_lines(transaction_id, product_id, quantity, unit_price)
      values (tx.id, product.id, qty, (line->>'unit_price')::numeric) returning * into sale_line;
    insert into public.inventory_movements(product_id, movement_type, quantity_delta, reference, created_by)
      values (product.id, 'sale', -qty, 'sales_transaction:' || tx.id::text, p_actor_id);
    result_lines := result_lines || jsonb_build_array(to_jsonb(sale_line));
  end loop;
  return jsonb_build_object('transaction', to_jsonb(tx), 'lines', result_lines);
end;
$$;

create or replace function public.create_purchase_order_from_pending_recommendation(
  p_recommendation_id uuid, p_actor_id uuid
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare rec public.replenishment_recommendations%rowtype; po public.purchase_orders%rowtype; product public.products%rowtype;
begin
  select * into rec from public.replenishment_recommendations where id = p_recommendation_id for update;
  if not found or rec.status <> 'pending_approval' then raise exception 'pending recommendation required'; end if;
  select * into product from public.products where id = rec.product_id;
  insert into public.purchase_orders(recommendation_id, status, created_by)
  values (rec.id, 'pending_approval', p_actor_id) returning * into po;
  insert into public.purchase_order_items(purchase_order_id, product_id, quantity, unit_price)
  values (po.id, product.id, rec.recommended_quantity, product.unit_price);
  return jsonb_build_object('purchase_order', to_jsonb(po));
end;
$$;

create or replace function public.decide_purchase_order(
  p_order_id uuid, p_decision text, p_actor_id uuid, p_reason text default null
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare po public.purchase_orders%rowtype;
begin
  select * into po from public.purchase_orders where id = p_order_id for update;
  if not found then raise exception 'purchase order not found'; end if;
  if p_decision in ('approved', 'rejected') then
    if po.status <> 'pending_approval' then raise exception 'purchase order is not pending approval'; end if;
    update public.purchase_orders set status = p_decision,
      approved_by = case when p_decision = 'approved' then p_actor_id else approved_by end,
      approved_at = case when p_decision = 'approved' then now() else approved_at end,
      updated_at = now() where id = po.id returning * into po;
    update public.replenishment_recommendations set status = p_decision,
      decided_by = p_actor_id, decision_reason = p_reason, decided_at = now()
      where id = po.recommendation_id;
  elsif p_decision = 'executed' then
    if po.status <> 'approved' or po.approved_by is null then raise exception 'approved purchase order required before execution'; end if;
    update public.purchase_orders set status = 'executed', executed_by = p_actor_id,
      executed_at = now(), updated_at = now() where id = po.id returning * into po;
    update public.replenishment_recommendations set status = 'ordered' where id = po.recommendation_id;
  else raise exception 'invalid decision'; end if;
  insert into public.approval_history(recommendation_id, purchase_order_id, decision, reason, decided_by)
  values (po.recommendation_id, po.id, p_decision, p_reason, p_actor_id);
  return to_jsonb(po);
end;
$$;

-- SECURITY DEFINER RPCs are server-only. API verifies Supabase tokens and role checks.
revoke all on function public.apply_stock_movement(uuid, integer, text, uuid, text) from public, anon, authenticated;
revoke all on function public.record_sales_transaction(timestamptz, text, uuid, jsonb) from public, anon, authenticated;
revoke all on function public.create_purchase_order_from_pending_recommendation(uuid, uuid) from public, anon, authenticated;
revoke all on function public.decide_purchase_order(uuid, text, uuid, text) from public, anon, authenticated;
grant execute on function public.apply_stock_movement(uuid, integer, text, uuid, text) to service_role;
grant execute on function public.record_sales_transaction(timestamptz, text, uuid, jsonb) to service_role;
grant execute on function public.create_purchase_order_from_pending_recommendation(uuid, uuid) to service_role;
grant execute on function public.decide_purchase_order(uuid, text, uuid, text) to service_role;

alter table public.profiles enable row level security;
alter table public.categories enable row level security;
alter table public.products enable row level security;
alter table public.inventory_movements enable row level security;
alter table public.sales_transactions enable row level security;
alter table public.sales_lines enable row level security;
alter table public.demand_forecasts enable row level security;
alter table public.replenishment_recommendations enable row level security;
alter table public.purchase_orders enable row level security;
alter table public.purchase_order_items enable row level security;
alter table public.approval_history enable row level security;

create or replace function public.current_user_is_admin()
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.profiles where id = (select auth.uid()) and role = 'admin')
$$;

drop policy if exists profile_self_or_admin_read on public.profiles;
create policy profile_self_or_admin_read on public.profiles for select to authenticated
using (id = (select auth.uid()) or public.current_user_is_admin());
drop policy if exists profile_admin_update on public.profiles;
create policy profile_admin_update on public.profiles for update to authenticated
using (public.current_user_is_admin())
with check (public.current_user_is_admin());

-- Authenticated users may read business data; writes are mediated by role-checked API.
do $$ declare t text; begin
  foreach t in array array['categories','products','inventory_movements','sales_transactions','sales_lines','demand_forecasts','replenishment_recommendations','purchase_orders','purchase_order_items','approval_history'] loop
    execute format('drop policy if exists authenticated_read on public.%I', t);
    execute format('create policy authenticated_read on public.%I for select to authenticated using (true)', t);
    execute format('drop policy if exists service_role_all on public.%I', t);
    execute format('create policy service_role_all on public.%I for all to service_role using (true) with check (true)', t);
  end loop;
end $$;
drop policy if exists profile_service_role_all on public.profiles;
create policy profile_service_role_all on public.profiles for all to service_role using (true) with check (true);

grant usage on schema public to authenticated, service_role;
grant select on public.profiles, public.categories, public.products, public.inventory_movements,
  public.sales_transactions, public.sales_lines, public.demand_forecasts,
  public.replenishment_recommendations, public.purchase_orders, public.purchase_order_items,
  public.approval_history to authenticated;
grant all on public.profiles, public.categories, public.products, public.inventory_movements,
  public.sales_transactions, public.sales_lines, public.demand_forecasts,
  public.replenishment_recommendations, public.purchase_orders, public.purchase_order_items,
  public.approval_history to service_role;
