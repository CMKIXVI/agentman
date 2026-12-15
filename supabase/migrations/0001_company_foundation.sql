-- AgentMan company and workforce foundation.
-- Supabase PostgreSQL is the business-data authority for the cloud control plane.
-- On-premises nodes may hold private operational data; they synchronize only
-- explicitly permitted metadata and execution events.

create table if not exists public.organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null check (length(trim(name)) between 2 and 160),
  slug text not null unique check (slug ~ '^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$'),
  industry text,
  employee_band text,
  created_by uuid not null references auth.users(id),
  created_at timestamptz not null default now()
);

create table if not exists public.organization_memberships (
  organization_id uuid not null references public.organizations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null check (role in ('owner', 'admin', 'manager', 'member', 'viewer')),
  status text not null default 'active' check (status in ('invited', 'active', 'suspended')),
  created_at timestamptz not null default now(),
  primary key (organization_id, user_id)
);

create or replace function public.is_org_member(p_organization_id uuid)
returns boolean language sql stable security definer set search_path = public
as $$
  select exists (
    select 1 from public.organization_memberships m
    where m.organization_id = p_organization_id
      and m.user_id = auth.uid() and m.status = 'active'
  );
$$;

create or replace function public.has_org_role(p_organization_id uuid, p_roles text[])
returns boolean language sql stable security definer set search_path = public
as $$
  select exists (
    select 1 from public.organization_memberships m
    where m.organization_id = p_organization_id
      and m.user_id = auth.uid() and m.status = 'active'
      and m.role = any(p_roles)
  );
$$;

create or replace function public.create_company(
  p_name text, p_slug text, p_industry text default null, p_employee_band text default null
)
returns uuid language plpgsql security definer set search_path = public
as $$
declare
  v_user_id uuid := auth.uid();
  v_organization_id uuid;
  v_slug text := lower(trim(p_slug));
begin
  if v_user_id is null then
    raise exception 'Authentication required' using errcode = '28000';
  end if;
  if length(trim(p_name)) < 2 or length(trim(p_name)) > 160 then
    raise exception 'Company name must be between 2 and 160 characters';
  end if;
  if v_slug !~ '^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$' then
    raise exception 'Company slug is invalid';
  end if;
  insert into public.organizations(name, slug, industry, employee_band, created_by)
  values (trim(p_name), v_slug, nullif(trim(p_industry), ''), nullif(trim(p_employee_band), ''), v_user_id)
  returning id into v_organization_id;
  insert into public.organization_memberships(organization_id, user_id, role, status)
  values (v_organization_id, v_user_id, 'owner', 'active');
  return v_organization_id;
end;
$$;

create table if not exists public.department_catalog (
  key text primary key, name text not null, description text not null,
  sort_order integer not null default 100, default_config jsonb not null default '{}'::jsonb
);

insert into public.department_catalog(key, name, description, sort_order) values
  ('sales', 'Sales', 'Leads, customers, opportunities, quotations and revenue.', 10),
  ('marketing', 'Marketing', 'Campaigns, content, audiences and market research.', 20),
  ('project_management', 'Project Management', 'Projects, tasks, milestones, resources and delivery.', 30),
  ('human_resources', 'Human Resources', 'Recruitment, onboarding, people operations and policies.', 40),
  ('finance', 'Finance', 'Invoices, expenses, payments, budgets and reporting.', 50),
  ('customer_support', 'Customer Support', 'Customer requests, cases, service levels and escalations.', 60),
  ('operations', 'Operations', 'Internal processes, service delivery and operational coordination.', 70),
  ('procurement', 'Procurement', 'Suppliers, sourcing, purchase requests and purchase orders.', 80),
  ('inventory', 'Inventory', 'Products, stock levels, warehouses and replenishment.', 90),
  ('it', 'IT', 'Internal technology, access requests and service management.', 100),
  ('legal_compliance', 'Legal & Compliance', 'Policies, obligations, reviews and compliance workflows.', 110),
  ('product', 'Product', 'Product planning, feedback, releases and roadmaps.', 120),
  ('manufacturing', 'Manufacturing', 'Production planning, quality and shop-floor operations.', 130)
on conflict (key) do nothing;

create table if not exists public.organization_departments (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  department_key text not null references public.department_catalog(key),
  status text not null default 'provisioning' check (status in ('provisioning', 'active', 'paused', 'failed')),
  configuration jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (organization_id, department_key), unique (id, organization_id)
);

create or replace function public.configure_company_departments(
  p_organization_id uuid, p_department_keys text[]
)
returns setof public.organization_departments
language plpgsql security definer set search_path = public
as $$
begin
  if not public.has_org_role(p_organization_id, array['owner', 'admin']) then
    raise exception 'Organization administrator access required' using errcode = '42501';
  end if;
  if coalesce(array_length(p_department_keys, 1), 0) < 1
     or array_length(p_department_keys, 1) > 20 then
    raise exception 'Select between 1 and 20 departments';
  end if;
  if exists (
    select 1 from unnest(p_department_keys) as keys(key)
    left join public.department_catalog c on c.key = keys.key where c.key is null
  ) then raise exception 'Unknown department key'; end if;
  insert into public.organization_departments(organization_id, department_key, status)
  select p_organization_id, keys.key, 'provisioning'
  from (select distinct unnest(p_department_keys) as key) keys
  on conflict (organization_id, department_key) do nothing;
  return query select d.* from public.organization_departments d
  where d.organization_id = p_organization_id and d.department_key = any(p_department_keys)
  order by d.department_key;
end;
$$;

create table if not exists public.agents (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  department_id uuid not null, parent_agent_id uuid,
  agent_kind text not null check (agent_kind in ('agent', 'sub_agent', 'atomic_agent')),
  key text not null, name text not null, description text not null default '',
  status text not null default 'draft' check (status in ('draft', 'provisioning', 'active', 'paused', 'failed', 'archived')),
  created_at timestamptz not null default now(),
  unique (id, organization_id), unique (organization_id, key),
  foreign key (department_id, organization_id)
    references public.organization_departments(id, organization_id) on delete cascade,
  foreign key (parent_agent_id, organization_id)
    references public.agents(id, organization_id) on delete restrict
);

create table if not exists public.agent_versions (
  id uuid primary key default gen_random_uuid(), organization_id uuid not null,
  agent_id uuid not null, version text not null, manifest jsonb not null, content_hash text not null,
  lifecycle_state text not null default 'draft' check (lifecycle_state in ('draft', 'candidate', 'validated', 'active', 'rejected', 'retired')),
  created_by uuid references auth.users(id), created_at timestamptz not null default now(),
  unique (agent_id, version), unique (id, organization_id),
  foreign key (agent_id, organization_id) references public.agents(id, organization_id) on delete cascade
);

create table if not exists public.capability_definitions (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid references public.organizations(id) on delete cascade,
  capability_key text not null, version text not null,
  capability_kind text not null check (capability_kind in ('capability', 'micro_capability')),
  contract jsonb not null, content_hash text not null, created_at timestamptz not null default now()
);
create unique index if not exists capability_definitions_scope_key_version
  on public.capability_definitions (coalesce(organization_id, '00000000-0000-0000-0000-000000000000'::uuid), capability_key, version);

create table if not exists public.agent_capability_bindings (
  organization_id uuid not null references public.organizations(id) on delete cascade,
  agent_version_id uuid not null,
  capability_id uuid not null references public.capability_definitions(id) on delete restrict,
  required boolean not null default true, configuration jsonb not null default '{}'::jsonb,
  primary key (agent_version_id, capability_id),
  foreign key (agent_version_id, organization_id)
    references public.agent_versions(id, organization_id) on delete cascade
);

create or replace function public.validate_agent_capability_scope()
returns trigger language plpgsql security definer set search_path = public
as $$
declare v_capability_organization_id uuid;
begin
  select organization_id into v_capability_organization_id
  from public.capability_definitions where id = new.capability_id;
  if not found then raise exception 'Capability not found'; end if;
  if v_capability_organization_id is not null and v_capability_organization_id <> new.organization_id then
    raise exception 'Capability belongs to another organization' using errcode = '42501';
  end if;
  return new;
end;
$$;
drop trigger if exists agent_capability_scope_check on public.agent_capability_bindings;
create trigger agent_capability_scope_check before insert or update on public.agent_capability_bindings
for each row execute function public.validate_agent_capability_scope();

create table if not exists public.business_actions (
  id uuid primary key default gen_random_uuid(), organization_id uuid not null references public.organizations(id) on delete cascade,
  department_id uuid, action_key text not null, display_name text not null,
  risk_level text not null default 'low' check (risk_level in ('low', 'medium', 'high', 'critical')),
  input_schema jsonb not null default '{}'::jsonb, output_schema jsonb not null default '{}'::jsonb,
  approval_required boolean not null default false, enabled boolean not null default true,
  created_at timestamptz not null default now(), unique (organization_id, action_key),
  foreign key (department_id, organization_id)
    references public.organization_departments(id, organization_id) on delete restrict
);

create table if not exists public.workflows (
  id uuid primary key default gen_random_uuid(), organization_id uuid not null references public.organizations(id) on delete cascade,
  department_id uuid, workflow_key text not null, name text not null, version text not null,
  definition jsonb not null, status text not null default 'draft' check (status in ('draft', 'active', 'paused', 'retired')),
  created_at timestamptz not null default now(), unique (organization_id, workflow_key, version),
  foreign key (department_id, organization_id)
    references public.organization_departments(id, organization_id) on delete restrict
);

create table if not exists public.dashboard_definitions (
  id uuid primary key default gen_random_uuid(), organization_id uuid not null references public.organizations(id) on delete cascade,
  department_id uuid, dashboard_key text not null, title text not null, specification jsonb not null,
  created_at timestamptz not null default now(), unique (organization_id, dashboard_key),
  foreign key (department_id, organization_id)
    references public.organization_departments(id, organization_id) on delete restrict
);

create table if not exists public.integration_connections (
  id uuid primary key default gen_random_uuid(), organization_id uuid not null references public.organizations(id) on delete cascade,
  provider_key text not null, display_name text not null,
  connection_mode text not null default 'cloud' check (connection_mode in ('cloud', 'on_prem', 'hybrid')),
  credential_ref text, public_configuration jsonb not null default '{}'::jsonb,
  status text not null default 'pending' check (status in ('pending', 'connected', 'degraded', 'disabled', 'failed')),
  created_at timestamptz not null default now(), unique (organization_id, provider_key, display_name)
);

create table if not exists public.execution_runs (
  id uuid primary key default gen_random_uuid(), organization_id uuid not null references public.organizations(id) on delete cascade,
  requested_by uuid references auth.users(id), agent_id uuid, agent_version_id uuid,
  status text not null default 'queued' check (status in ('queued', 'running', 'waiting_approval', 'completed', 'failed', 'cancelled')),
  input jsonb not null default '{}'::jsonb, result jsonb, error_summary text, idempotency_key text,
  created_at timestamptz not null default now(), started_at timestamptz, completed_at timestamptz,
  foreign key (agent_id, organization_id) references public.agents(id, organization_id) on delete restrict,
  foreign key (agent_version_id, organization_id) references public.agent_versions(id, organization_id) on delete restrict,
  unique (organization_id, idempotency_key)
);

create table if not exists public.audit_events (
  id bigint generated always as identity primary key,
  organization_id uuid not null references public.organizations(id) on delete cascade,
  actor_id uuid references auth.users(id), event_key text not null, target_type text, target_id text,
  metadata jsonb not null default '{}'::jsonb, created_at timestamptz not null default now()
);
create or replace function public.prevent_audit_event_mutation()
returns trigger language plpgsql as $$ begin raise exception 'Audit events are append-only'; end; $$;
drop trigger if exists audit_events_no_update on public.audit_events;
create trigger audit_events_no_update before update or delete on public.audit_events
for each row execute function public.prevent_audit_event_mutation();

create index if not exists organization_memberships_user_idx on public.organization_memberships(user_id, status);
create index if not exists organization_departments_org_idx on public.organization_departments(organization_id);
create index if not exists agents_org_department_idx on public.agents(organization_id, department_id);
create index if not exists agent_versions_org_agent_idx on public.agent_versions(organization_id, agent_id);
create index if not exists execution_runs_org_created_idx on public.execution_runs(organization_id, created_at desc);
create index if not exists audit_events_org_created_idx on public.audit_events(organization_id, created_at desc);

alter table public.organizations enable row level security;
alter table public.organization_memberships enable row level security;
alter table public.department_catalog enable row level security;
alter table public.organization_departments enable row level security;
alter table public.agents enable row level security;
alter table public.agent_versions enable row level security;
alter table public.capability_definitions enable row level security;
alter table public.agent_capability_bindings enable row level security;
alter table public.business_actions enable row level security;
alter table public.workflows enable row level security;
alter table public.dashboard_definitions enable row level security;
alter table public.integration_connections enable row level security;
alter table public.execution_runs enable row level security;
alter table public.audit_events enable row level security;

create policy "organization members can read their organizations" on public.organizations
for select to authenticated using (public.is_org_member(id));
create policy "organization admins can update company profile" on public.organizations
for update to authenticated using (public.has_org_role(id, array['owner', 'admin']))
with check (public.has_org_role(id, array['owner', 'admin']));
create policy "members can read organization memberships" on public.organization_memberships
for select to authenticated using (user_id = auth.uid() or public.has_org_role(organization_id, array['owner', 'admin']));
create policy "authenticated users can read department catalog" on public.department_catalog
for select to authenticated using (true);
create policy "members can read departments" on public.organization_departments
for select to authenticated using (public.is_org_member(organization_id));
create policy "admins can configure departments" on public.organization_departments
for all to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']))
with check (public.has_org_role(organization_id, array['owner', 'admin']));
create policy "members can read agents" on public.agents
for select to authenticated using (public.is_org_member(organization_id));
create policy "admins and managers can manage agents" on public.agents
for all to authenticated using (public.has_org_role(organization_id, array['owner', 'admin', 'manager']))
with check (public.has_org_role(organization_id, array['owner', 'admin', 'manager']));
create policy "members can read agent versions" on public.agent_versions
for select to authenticated using (public.is_org_member(organization_id));
create policy "authorized users can create agent versions" on public.agent_versions
for insert to authenticated with check (public.has_org_role(organization_id, array['owner', 'admin', 'manager']) and created_by = auth.uid());
create policy "members can read shared or tenant capabilities" on public.capability_definitions
for select to authenticated using (organization_id is null or public.is_org_member(organization_id));
create policy "admins can create tenant capabilities" on public.capability_definitions
for insert to authenticated with check (organization_id is not null and public.has_org_role(organization_id, array['owner', 'admin']));
create policy "members can read agent capability bindings" on public.agent_capability_bindings
for select to authenticated using (public.is_org_member(organization_id));
create policy "admins can manage agent capability bindings" on public.agent_capability_bindings
for all to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']))
with check (public.has_org_role(organization_id, array['owner', 'admin']));
create policy "members can read business actions" on public.business_actions
for select to authenticated using (public.is_org_member(organization_id));
create policy "admins can manage business actions" on public.business_actions
for all to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']))
with check (public.has_org_role(organization_id, array['owner', 'admin']));
create policy "members can read workflows" on public.workflows
for select to authenticated using (public.is_org_member(organization_id));
create policy "managers can manage workflows" on public.workflows
for all to authenticated using (public.has_org_role(organization_id, array['owner', 'admin', 'manager']))
with check (public.has_org_role(organization_id, array['owner', 'admin', 'manager']));
create policy "members can read dashboards" on public.dashboard_definitions
for select to authenticated using (public.is_org_member(organization_id));
create policy "managers can manage dashboards" on public.dashboard_definitions
for all to authenticated using (public.has_org_role(organization_id, array['owner', 'admin', 'manager']))
with check (public.has_org_role(organization_id, array['owner', 'admin', 'manager']));
create policy "admins can read integration metadata" on public.integration_connections
for select to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));
create policy "admins can manage integration metadata" on public.integration_connections
for all to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']))
with check (public.has_org_role(organization_id, array['owner', 'admin']));
create policy "members can read executions" on public.execution_runs
for select to authenticated using (public.is_org_member(organization_id));
create policy "members can request executions" on public.execution_runs
for insert to authenticated with check (public.is_org_member(organization_id) and requested_by = auth.uid());
create policy "admins can read audit history" on public.audit_events
for select to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));

revoke all on function public.is_org_member(uuid) from public;
grant execute on function public.is_org_member(uuid) to authenticated;
revoke all on function public.has_org_role(uuid, text[]) from public;
grant execute on function public.has_org_role(uuid, text[]) to authenticated;
revoke all on function public.create_company(text, text, text, text) from public;
grant execute on function public.create_company(text, text, text, text) to authenticated;
revoke all on function public.configure_company_departments(uuid, text[]) from public;
grant execute on function public.configure_company_departments(uuid, text[]) to authenticated;
