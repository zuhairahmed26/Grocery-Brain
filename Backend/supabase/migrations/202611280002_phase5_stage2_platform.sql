-- Phase 5 Stage 2 platform foundation. Apply after the Phase 3 migration.
-- All workflow and business access remains scoped to the authenticated store user.

create table if not exists public.agent_workflows (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.profiles(id) on delete restrict,
    workflow_type text not null default 'replenishment',
    status text not null default 'queued'
        check (status in ('queued','running','succeeded','blocked','failed','interrupted')),
    request jsonb not null default '{}'::jsonb,
    last_completed_task text,
    result jsonb,
    failure jsonb,
    created_at timestamptz not null default now(),
    started_at timestamptz,
    completed_at timestamptz,
    updated_at timestamptz not null default now()
);
create index if not exists idx_agent_workflows_owner_created
    on public.agent_workflows(user_id, created_at desc);
create index if not exists idx_agent_workflows_status on public.agent_workflows(status);

create table if not exists public.agent_workflow_tasks (
    id uuid primary key default gen_random_uuid(),
    workflow_id uuid not null references public.agent_workflows(id) on delete cascade,
    task_key text not null,
    agent_name text not null,
    sequence_number smallint not null check (sequence_number between 1 and 6),
    status text not null default 'queued'
        check (status in ('queued','running','succeeded','blocked','failed','interrupted','skipped')),
    output jsonb,
    failure jsonb,
    started_at timestamptz,
    completed_at timestamptz,
    updated_at timestamptz not null default now(),
    unique(workflow_id, task_key),
    unique(workflow_id, sequence_number)
);
create index if not exists idx_agent_workflow_tasks_parent on public.agent_workflow_tasks(workflow_id, sequence_number);

create table if not exists public.audit_events (
    id uuid primary key default gen_random_uuid(),
    user_id uuid references public.profiles(id) on delete set null,
    event_type text not null,
    entity_type text not null,
    entity_id text,
    description text not null,
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);
create index if not exists idx_audit_events_created on public.audit_events(created_at desc);
create index if not exists idx_audit_events_entity on public.audit_events(entity_type, entity_id, created_at desc);

create table if not exists public.notifications (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.profiles(id) on delete cascade,
    event_type text not null,
    title text not null,
    body text not null,
    entity_type text,
    entity_id text,
    metadata jsonb not null default '{}'::jsonb,
    read_at timestamptz,
    created_at timestamptz not null default now()
);
create index if not exists idx_notifications_user_created on public.notifications(user_id, created_at desc);
create index if not exists idx_notifications_unread on public.notifications(user_id, created_at desc) where read_at is null;

create table if not exists public.store_settings (
    id boolean primary key default true check (id),
    store_name text,
    currency_code text check (currency_code is null or currency_code ~ '^[A-Z]{3}$'),
    timezone_name text,
    critical_stock_threshold integer check (critical_stock_threshold is null or critical_stock_threshold >= 0),
    expiry_warning_days integer check (expiry_warning_days is null or expiry_warning_days >= 0),
    safety_stock_units integer check (safety_stock_units is null or safety_stock_units >= 0),
    minimum_order_quantity integer check (minimum_order_quantity is null or minimum_order_quantity >= 1),
    approval_cost_threshold numeric(12,2) check (approval_cost_threshold is null or approval_cost_threshold > 0),
    updated_by uuid references public.profiles(id) on delete set null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

alter table public.agent_workflows enable row level security;
alter table public.agent_workflow_tasks enable row level security;
alter table public.audit_events enable row level security;
alter table public.notifications enable row level security;
alter table public.store_settings enable row level security;

drop policy if exists agent_workflows_owner_select on public.agent_workflows;
create policy agent_workflows_owner_select on public.agent_workflows for select to authenticated
using (user_id = (select auth.uid()) or public.current_user_is_admin());
drop policy if exists agent_workflows_owner_insert on public.agent_workflows;
drop policy if exists agent_workflows_owner_update on public.agent_workflows;
-- Workflow state is written only by the authenticated backend service after
-- authorization. The owner JWT remains the only source for status/history reads.

drop policy if exists workflow_tasks_owner_access on public.agent_workflow_tasks;
drop policy if exists workflow_tasks_owner_select on public.agent_workflow_tasks;
create policy workflow_tasks_owner_select on public.agent_workflow_tasks for select to authenticated
using (exists (select 1 from public.agent_workflows w where w.id = workflow_id
  and (w.user_id = (select auth.uid()) or public.current_user_is_admin())));

drop policy if exists audit_events_owner_select on public.audit_events;
create policy audit_events_owner_select on public.audit_events for select to authenticated
using (user_id = (select auth.uid()) or exists (
  select 1 from public.profiles p where p.id = (select auth.uid()) and p.role in ('admin','manager')
));
drop policy if exists audit_events_service_insert on public.audit_events;
create policy audit_events_service_insert on public.audit_events for insert to service_role with check (true);

drop policy if exists notifications_owner_access on public.notifications;
drop policy if exists notifications_owner_read on public.notifications;
create policy notifications_owner_read on public.notifications for select to authenticated
using (user_id = (select auth.uid()));
drop policy if exists notifications_owner_update on public.notifications;
create policy notifications_owner_update on public.notifications for update to authenticated
using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
drop policy if exists notifications_service_insert on public.notifications;
create policy notifications_service_insert on public.notifications for insert to service_role with check (true);

drop policy if exists store_settings_read on public.store_settings;
create policy store_settings_read on public.store_settings for select to authenticated using (true);
drop policy if exists store_settings_manager_write on public.store_settings;
create policy store_settings_manager_write on public.store_settings for all to authenticated
using (public.current_user_is_admin() or exists (
  select 1 from public.profiles p where p.id = (select auth.uid()) and p.role = 'manager'
))
with check (public.current_user_is_admin() or exists (
  select 1 from public.profiles p where p.id = (select auth.uid()) and p.role = 'manager'
));

grant select on public.agent_workflows, public.agent_workflow_tasks to authenticated;
grant select on public.audit_events to authenticated;
grant insert on public.audit_events to service_role;
grant select on public.notifications to authenticated;
grant update(read_at) on public.notifications to authenticated;
grant insert on public.notifications to service_role;
grant select, insert, update on public.store_settings to authenticated;
grant all on public.agent_workflows, public.agent_workflow_tasks, public.audit_events,
  public.notifications, public.store_settings to service_role;

-- Business-table audit is emitted transactionally by triggers, including writes
-- performed by trusted RPCs. Metadata includes field names, never raw row values.
create or replace function public.write_grocerybrain_audit_event()
returns trigger language plpgsql security definer set search_path = '' as $$
declare
  row_json jsonb;
  event_actor uuid;
  entity_key text;
  action_name text;
  changed_fields text[];
begin
  row_json := case when tg_op = 'DELETE' then to_jsonb(old) else to_jsonb(new) end;
  if tg_table_name = 'products' and tg_op = 'UPDATE' then
    select coalesce(array_agg(n.key),array[]::text[]) into changed_fields
      from jsonb_each(row_json) n where n.value is distinct from to_jsonb(old)->n.key;
    if changed_fields <@ array['stock_quantity','updated_at']::text[] then
      return new;
    end if;
  end if;
  event_actor := coalesce(
    nullif(row_json->>'created_by','')::uuid,
    nullif(row_json->>'updated_by','')::uuid,
    nullif(row_json->>'decided_by','')::uuid,
    nullif(row_json->>'approved_by','')::uuid,
    nullif(row_json->>'executed_by','')::uuid,
    nullif(row_json->>'user_id','')::uuid,
    case when nullif(current_setting('grocerybrain.actor_id', true),'') is null then null
      else current_setting('grocerybrain.actor_id', true)::uuid end,
    (select auth.uid())
  );
  if event_actor is null and tg_table_name in ('agent_workflow_tasks','agent_workflows') then
    select w.user_id into event_actor from public.agent_workflows w
      where w.id = coalesce(nullif(row_json->>'workflow_id','')::uuid,
        nullif(row_json->>'id','')::uuid);
  end if;
  entity_key := coalesce(row_json->>'id', row_json->>'product_id', row_json->>'user_id');
  action_name := lower(tg_op) || ' ' || replace(tg_table_name, '_', ' ');
  insert into public.audit_events(user_id,event_type,entity_type,entity_id,description,metadata)
    values (event_actor, lower(tg_table_name)||'.'||lower(tg_op), tg_table_name,
      entity_key, action_name, jsonb_build_object('operation',tg_op,'changed_fields',
        case when tg_op = 'UPDATE' then to_jsonb(changed_fields)
        else (select coalesce(jsonb_agg(k),'[]'::jsonb) from jsonb_object_keys(row_json) as x(k)) end));
  if tg_op = 'DELETE' then return old; end if;
  return new;
end;
$$;

-- Preserve the Phase 3 decision transitions while making the trusted actor
-- available to audit triggers during service-role RPC updates.
create or replace function public.decide_purchase_order(
  p_order_id uuid,p_decision text,p_actor_id uuid,p_reason text default null
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare po public.purchase_orders%rowtype;
begin
  perform set_config('grocerybrain.actor_id',p_actor_id::text,true);
  select * into po from public.purchase_orders where id=p_order_id for update;
  if not found then raise exception 'purchase order not found'; end if;
  if p_decision in ('approved','rejected') then
    if po.status <> 'pending_approval' then raise exception 'purchase order is not pending approval'; end if;
    update public.purchase_orders set status=p_decision,
      approved_by=case when p_decision='approved' then p_actor_id else approved_by end,
      approved_at=case when p_decision='approved' then now() else approved_at end,
      updated_at=now() where id=po.id returning * into po;
    update public.replenishment_recommendations set status=p_decision,
      decided_by=p_actor_id,decision_reason=p_reason,decided_at=now()
      where id=po.recommendation_id;
  elsif p_decision='executed' then
    if po.status <> 'approved' or po.approved_by is null then raise exception 'approved purchase order required before execution'; end if;
    update public.purchase_orders set status='executed',executed_by=p_actor_id,
      executed_at=now(),updated_at=now() where id=po.id returning * into po;
    update public.replenishment_recommendations set status='ordered' where id=po.recommendation_id;
  else
    raise exception 'invalid decision';
  end if;
  insert into public.approval_history(recommendation_id,purchase_order_id,decision,reason,decided_by)
  values(po.recommendation_id,po.id,p_decision,p_reason,p_actor_id);
  return to_jsonb(po);
end;
$$;
revoke all on function public.decide_purchase_order(uuid,text,uuid,text) from public, anon, authenticated;
grant execute on function public.decide_purchase_order(uuid,text,uuid,text) to service_role;

do $$ declare t text; begin
  foreach t in array array['products','inventory_movements','sales_transactions',
    'demand_forecasts','replenishment_recommendations','purchase_orders','approval_history',
    'agent_workflows','agent_workflow_tasks','store_settings'] loop
    execute format('drop trigger if exists audit_%I on public.%I',t,t);
    execute format('create trigger audit_%I after insert or update or delete on public.%I for each row execute function public.write_grocerybrain_audit_event()',t,t);
  end loop;
end $$;

create or replace function public.checkpoint_agent_workflow_task(
  p_workflow_id uuid,p_task_key text,p_status text,p_started_at timestamptz default null,p_output jsonb default null,
  p_failure jsonb default null,p_partial_result jsonb default null
) returns void language plpgsql security definer set search_path = '' as $$
declare current_status text; updated_count integer;
begin
  if p_status not in ('running','succeeded','blocked','failed','interrupted','skipped') then
    raise exception 'invalid workflow task status';
  end if;
  select status into current_status from public.agent_workflow_tasks
    where workflow_id=p_workflow_id and task_key=p_task_key for update;
  if not found then raise exception 'workflow task not found'; end if;
  if p_status='running' and current_status in ('succeeded','failed','blocked') then
    update public.agent_workflow_tasks set started_at=coalesce(started_at,p_started_at),updated_at=now()
      where workflow_id=p_workflow_id and task_key=p_task_key;
    return;
  end if;
  if not ((p_status='running' and current_status in ('queued','running'))
       or (p_status='succeeded' and current_status in ('queued','running'))
       or (p_status in ('blocked','failed','interrupted') and current_status in ('queued','running'))
       or (p_status='skipped' and current_status='queued')) then
    raise exception 'invalid workflow task status transition';
  end if;
  if p_status='running' and exists(select 1 from public.agent_workflow_tasks later
    join public.agent_workflow_tasks current_task on current_task.workflow_id=later.workflow_id
    where current_task.workflow_id=p_workflow_id and current_task.task_key=p_task_key
      and later.sequence_number < current_task.sequence_number and later.status <> 'succeeded') then
    raise exception 'prior sequential workflow task is incomplete';
  end if;
  update public.agent_workflow_tasks set status=p_status,
    started_at=case when p_status='running' then coalesce(started_at,p_started_at,now())
      when p_status='succeeded' then coalesce(started_at,p_started_at) else started_at end,
    completed_at=case when p_status in ('succeeded','blocked','failed','interrupted','skipped') then now() else null end,
    output=coalesce(p_output,output),failure=p_failure,updated_at=now()
    where workflow_id=p_workflow_id and task_key=p_task_key;
  get diagnostics updated_count = row_count;
  if updated_count <> 1 then raise exception 'workflow task checkpoint failed'; end if;
  if p_status='succeeded' then
    update public.agent_workflows set last_completed_task=p_task_key,
      result=coalesce(p_partial_result,result),updated_at=now()
      where id=p_workflow_id and status='running';
    if not found then raise exception 'workflow is not running'; end if;
  end if;
end;
$$;
revoke all on function public.checkpoint_agent_workflow_task(uuid,text,text,timestamptz,jsonb,jsonb,jsonb) from public, anon, authenticated;
grant execute on function public.checkpoint_agent_workflow_task(uuid,text,text,timestamptz,jsonb,jsonb,jsonb) to service_role;

create or replace function public.notify_grocerybrain_business_event()
returns trigger language plpgsql security definer set search_path = '' as $$
declare
  row_json jsonb;
  target_user uuid;
  origin_user uuid;
  old_status text;
  new_status text;
  p_name text;
begin
  row_json := to_jsonb(new);
  if tg_table_name = 'replenishment_recommendations' and tg_op = 'INSERT' then
    origin_user := nullif(row_json->>'created_by','')::uuid;
    for target_user in select id from public.profiles
      where id=origin_user or role in ('admin','manager') loop
      insert into public.notifications(user_id,event_type,title,body,entity_type,entity_id)
        values(target_user,'recommendation.created','Replenishment recommendation created',
          'A replenishment recommendation is available for review.','recommendation',row_json->>'id');
    end loop;
  elsif tg_table_name = 'purchase_orders' and tg_op in ('INSERT','UPDATE') then
    old_status := case when tg_op='UPDATE' then to_jsonb(old)->>'status' else null end;
    new_status := row_json->>'status';
    if tg_op='INSERT' or old_status is distinct from new_status then
      target_user := nullif(row_json->>'created_by','')::uuid;
      if new_status='pending_approval' then
        insert into public.notifications(user_id,event_type,title,body,entity_type,entity_id)
          select id,'purchase_order.pending_approval','Purchase order awaiting approval',
            'A purchase order is ready for manager review.','purchase_order',row_json->>'id'
          from public.profiles where role in ('admin','manager');
      elsif target_user is not null then
        insert into public.notifications(user_id,event_type,title,body,entity_type,entity_id)
          values(target_user,'purchase_order.status_changed','Purchase order status changed',
            'A purchase order changed to '||new_status||'.','purchase_order',row_json->>'id');
      end if;
    end if;
  elsif tg_table_name = 'replenishment_recommendations' and tg_op = 'UPDATE' then
    old_status := to_jsonb(old)->>'status'; new_status := row_json->>'status';
    if old_status is distinct from new_status and new_status in ('approved','rejected','ordered') then
      target_user := nullif(row_json->>'created_by','')::uuid;
      if target_user is not null then
        insert into public.notifications(user_id,event_type,title,body,entity_type,entity_id)
          values(target_user,'recommendation.status_changed','Recommendation status changed',
            'A replenishment recommendation changed to '||new_status||'.','recommendation',row_json->>'id');
      end if;
    end if;
  elsif tg_table_name = 'agent_workflows' and tg_op in ('INSERT','UPDATE') then
    old_status := case when tg_op='UPDATE' then to_jsonb(old)->>'status' else null end;
    new_status := row_json->>'status';
    if tg_op='UPDATE' and old_status is distinct from new_status
       and new_status in ('succeeded','blocked','failed','interrupted') then
      target_user := nullif(row_json->>'user_id','')::uuid;
      if target_user is not null then
        insert into public.notifications(user_id,event_type,title,body,entity_type,entity_id)
          values(target_user,'workflow.'||new_status,'Agent workflow '||new_status,
            'Your replenishment workflow is '||new_status||'.','workflow',row_json->>'id');
      end if;
    end if;
  elsif tg_table_name = 'products' and tg_op = 'UPDATE' then
    if (old.stock_quantity > old.reorder_level and new.stock_quantity <= new.reorder_level)
      or (old.stock_quantity > 0 and new.stock_quantity = 0) then
      p_name := new.product_name;
      for target_user in select id from public.profiles loop
        insert into public.notifications(user_id,event_type,title,body,entity_type,entity_id)
          values(target_user,'inventory.low_stock','Low stock alert',
            p_name||' has reached its reorder level.','product',new.product_id);
      end loop;
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists notification_recommendation_insert on public.replenishment_recommendations;
create trigger notification_recommendation_insert after insert on public.replenishment_recommendations
for each row execute function public.notify_grocerybrain_business_event();
drop trigger if exists notification_purchase_order_update on public.purchase_orders;
create trigger notification_purchase_order_update after insert or update on public.purchase_orders
for each row execute function public.notify_grocerybrain_business_event();
drop trigger if exists notification_recommendation_update on public.replenishment_recommendations;
create trigger notification_recommendation_update after update on public.replenishment_recommendations
for each row execute function public.notify_grocerybrain_business_event();
drop trigger if exists notification_workflow_status on public.agent_workflows;
create trigger notification_workflow_status after insert or update on public.agent_workflows
for each row execute function public.notify_grocerybrain_business_event();
drop trigger if exists notification_product_stock on public.products;
create trigger notification_product_stock after update of stock_quantity on public.products
for each row execute function public.notify_grocerybrain_business_event();

-- Authenticated, invoker-rights analytics preserve underlying RLS visibility.
create or replace function public.grocerybrain_dashboard_metrics(
  p_expiry_days integer default null,p_start timestamptz default null,p_end timestamptz default null
)
returns jsonb language sql stable security invoker set search_path = '' as $$
  select jsonb_build_object(
    'total_products',(select count(*) from public.products where status <> 'Discontinued'),
    'inventory_value',(select coalesce(sum(stock_quantity*unit_price),0) from public.products where status <> 'Discontinued'),
    'low_stock_products',(select count(*) from public.products where status <> 'Discontinued' and stock_quantity <= reorder_level),
    'out_of_stock_products',(select count(*) from public.products where status <> 'Discontinued' and stock_quantity = 0),
    'in_stock_products',(select count(*) from public.products where status <> 'Discontinued' and stock_quantity > 0),
    'stock_availability_percent',case when (select count(*) from public.products where status <> 'Discontinued')=0 then null
      else round(100.0*(select count(*) from public.products where status <> 'Discontinued' and stock_quantity>0)
        /(select count(*) from public.products where status <> 'Discontinued'),2) end,
    'critical_stock_products',case when (select critical_stock_threshold from public.store_settings where id=true) is null then null
      else (select count(*) from public.products where status <> 'Discontinued' and stock_quantity <= (select critical_stock_threshold from public.store_settings where id=true)) end,
    'expiry_risk_products',case when coalesce(p_expiry_days,(select expiry_warning_days from public.store_settings where id=true)) is null then null else
      (select count(*) from public.products where expiration_date is not null and expiration_date <= current_date+
        coalesce(p_expiry_days,(select expiry_warning_days from public.store_settings where id=true))) end,
    'expiry_risk_days',coalesce(p_expiry_days,(select expiry_warning_days from public.store_settings where id=true)),
    'pending_recommendations',(select count(*) from public.replenishment_recommendations where status='pending_approval'),
    'purchase_orders_by_status',(select coalesce(jsonb_object_agg(status,total),'{}'::jsonb) from
      (select status,count(*) total from public.purchase_orders group by status) q),
    'sales_metrics',(select jsonb_build_object(
      'transactions',(select count(*) from public.sales_transactions t where (p_start is null or t.sold_at>=p_start)
        and (p_end is null or t.sold_at<=p_end) and exists(select 1 from public.sales_lines l where l.transaction_id=t.id)),
      'units_sold',(select coalesce(sum(l.quantity),0) from public.sales_transactions t join public.sales_lines l on l.transaction_id=t.id
        where (p_start is null or t.sold_at>=p_start) and (p_end is null or t.sold_at<=p_end)),
      'revenue',(select coalesce(sum(l.quantity*l.unit_price),0) from public.sales_transactions t join public.sales_lines l on l.transaction_id=t.id
        where (p_start is null or t.sold_at>=p_start) and (p_end is null or t.sold_at<=p_end)))),
    'comparison_available',case when p_start is null or p_end is null then false else
      exists(select 1 from public.sales_transactions t where t.sold_at between p_start and p_end)
      and exists(select 1 from public.sales_transactions t where t.sold_at between
        p_start-(p_end-p_start)-interval '1 microsecond' and p_start-interval '1 microsecond') end,
    'previous_period_sales_metrics',
      case
        when p_start is null
          or p_end is null
          or not exists (
            select 1
            from public.sales_transactions t
            where t.sold_at between
              p_start - (p_end - p_start) - interval '1 microsecond'
              and p_start - interval '1 microsecond'
          )
        then null
        else jsonb_build_object(
            'transactions', (
              select count(*)
              from public.sales_transactions t
              where t.sold_at between
                p_start - (p_end - p_start) - interval '1 microsecond'
                and p_start - interval '1 microsecond'
                and exists (
                  select 1
                  from public.sales_lines l
                  where l.transaction_id = t.id
                )
            ),
            'units_sold', (
              select coalesce(sum(l.quantity), 0)
              from public.sales_transactions t
              join public.sales_lines l on l.transaction_id = t.id
              where t.sold_at between
                p_start - (p_end - p_start) - interval '1 microsecond'
                and p_start - interval '1 microsecond'
            ),
            'revenue', (
              select coalesce(sum(l.quantity * l.unit_price), 0)
              from public.sales_transactions t
              join public.sales_lines l on l.transaction_id = t.id
              where t.sold_at between
                p_start - (p_end - p_start) - interval '1 microsecond'
                and p_start - interval '1 microsecond'
            )
          )
      end,
    'historical_comparison_limitation',case when p_start is null or p_end is null
      then 'A date range is required to calculate a comparable prior period.'
      when not exists(select 1 from public.sales_transactions t where t.sold_at between p_start and p_end)
        or not exists(select 1 from public.sales_transactions t where t.sold_at between
          p_start-(p_end-p_start)-interval '1 microsecond' and p_start-interval '1 microsecond')
      then 'Recorded transactions do not cover both periods; comparison is unavailable.' else null end
  );
$$;
create or replace function public.grocerybrain_sales_transactions(
  p_start timestamptz default null,p_end timestamptz default null,p_product_id uuid default null,
  p_category_id uuid default null,p_limit integer default 100,p_offset integer default 0
) returns setof jsonb language sql stable security invoker set search_path = '' as $$
  select jsonb_build_object('transaction_id',t.id,'external_id',t.external_id,'sold_at',t.sold_at,
    'lines',coalesce(jsonb_agg(jsonb_build_object('product_id',p.product_id,
    'product_name',p.product_name,'category',c.name,'quantity',l.quantity,'unit_price',l.unit_price,
    'revenue',l.quantity*l.unit_price)) filter(where l.id is not null),'[]'::jsonb),
    'units_sold',coalesce(sum(l.quantity),0),'revenue',coalesce(sum(l.quantity*l.unit_price),0))
  from public.sales_transactions t
  left join public.sales_lines l on l.transaction_id=t.id
  left join public.products p on p.id=l.product_id
  left join public.categories c on c.id=p.category_id
  where (p_start is null or t.sold_at >= p_start) and (p_end is null or t.sold_at <= p_end)
    and (p_product_id is null or l.product_id=p_product_id)
    and (p_category_id is null or p.category_id=p_category_id)
  group by t.id order by t.sold_at desc limit greatest(1,least(p_limit,500)) offset greatest(0,p_offset);
$$;
create or replace function public.grocerybrain_sales_analytics(p_start timestamptz default null,p_end timestamptz default null)
returns jsonb language sql stable security invoker set search_path = '' as $$
  select jsonb_build_object(
    'units_sold',(select coalesce(sum(l.quantity),0) from public.sales_transactions t
      join public.sales_lines l on l.transaction_id=t.id where (p_start is null or t.sold_at>=p_start) and (p_end is null or t.sold_at<=p_end)),
    'revenue',(select coalesce(sum(l.quantity*l.unit_price),0) from public.sales_transactions t
      join public.sales_lines l on l.transaction_id=t.id where (p_start is null or t.sold_at>=p_start) and (p_end is null or t.sold_at<=p_end)),
    'transactions',(select count(*) from public.sales_transactions t
      where (p_start is null or t.sold_at>=p_start) and (p_end is null or t.sold_at<=p_end) and exists
        (select 1 from public.sales_lines l where l.transaction_id=t.id)),
    'daily_series',coalesce((select jsonb_agg(jsonb_build_object('date',d.sales_date,'units_sold',d.units,'revenue',d.revenue) order by d.sales_date)
      from (select date_trunc('day',tx.sold_at)::date as sales_date,sum(sl.quantity) as units,sum(sl.quantity*sl.unit_price) as revenue
        from public.sales_transactions tx join public.sales_lines sl on sl.transaction_id=tx.id
        where (p_start is null or tx.sold_at>=p_start) and (p_end is null or tx.sold_at<=p_end)
        group by 1) d),'[]'::jsonb),
    'product_summaries',coalesce((select jsonb_agg(jsonb_build_object('product_id',p.product_id,'product_name',p.product_name,
      'units_sold',x.units,'revenue',x.revenue)) from (select sl.product_id,sum(sl.quantity) units,sum(sl.quantity*sl.unit_price) revenue
        from public.sales_transactions tx join public.sales_lines sl on sl.transaction_id=tx.id
        where (p_start is null or tx.sold_at>=p_start) and (p_end is null or tx.sold_at<=p_end) group by sl.product_id) x
      join public.products p on p.id=x.product_id),'[]'::jsonb),
    'category_summaries',coalesce((select jsonb_agg(jsonb_build_object('category',coalesce(c.name,'Uncategorized'),'units_sold',x.units,'revenue',x.revenue))
      from (select p.category_id,sum(sl.quantity) units,sum(sl.quantity*sl.unit_price) revenue from public.sales_transactions tx
        join public.sales_lines sl on sl.transaction_id=tx.id join public.products p on p.id=sl.product_id
        where (p_start is null or tx.sold_at>=p_start) and (p_end is null or tx.sold_at<=p_end) group by p.category_id) x
      left join public.categories c on c.id=x.category_id),'[]'::jsonb)
  );
$$;
revoke all on function public.write_grocerybrain_audit_event() from public, anon, authenticated;
revoke all on function public.notify_grocerybrain_business_event() from public, anon, authenticated;
revoke all on function public.grocerybrain_dashboard_metrics(integer,timestamptz,timestamptz) from public, anon;
revoke all on function public.grocerybrain_sales_transactions(timestamptz,timestamptz,uuid,uuid,integer,integer) from public, anon;
revoke all on function public.grocerybrain_sales_analytics(timestamptz,timestamptz) from public, anon;
grant execute on function public.grocerybrain_dashboard_metrics(integer,timestamptz,timestamptz) to authenticated;
grant execute on function public.grocerybrain_sales_transactions(timestamptz,timestamptz,uuid,uuid,integer,integer) to authenticated;
grant execute on function public.grocerybrain_sales_analytics(timestamptz,timestamptz) to authenticated;
