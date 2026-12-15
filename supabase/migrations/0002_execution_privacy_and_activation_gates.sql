-- Keep private execution payloads at the execution location by default.
-- Cloud records retain only minimized summaries and opaque local payload references.
alter table public.execution_runs
  add column if not exists execution_location text not null default 'cloud'
    check (execution_location in ('cloud', 'on_prem', 'hybrid')),
  add column if not exists input_summary jsonb not null default '{}'::jsonb,
  add column if not exists payload_ref text,
  add column if not exists result_summary jsonb,
  add column if not exists result_ref text;

-- This foundation is not deployed yet. Remove the prototype raw-payload columns
-- so future application code cannot accidentally persist private on-prem data.
alter table public.execution_runs drop column if exists input;
alter table public.execution_runs drop column if exists result;

drop policy if exists "members can request executions" on public.execution_runs;
create policy "members can request executions" on public.execution_runs
for insert to authenticated
with check (
  public.is_org_member(organization_id)
  and requested_by = auth.uid()
  and status = 'queued'
  and result_summary is null
  and result_ref is null
  and error_summary is null
  and started_at is null
  and completed_at is null
);

drop policy if exists "authorized users can create agent versions" on public.agent_versions;
create policy "authorized users can create agent versions" on public.agent_versions
for insert to authenticated
with check (
  public.has_org_role(organization_id, array['owner', 'admin', 'manager'])
  and created_by = auth.uid()
  and lifecycle_state = 'draft'
);

alter table public.business_actions
  add constraint business_actions_high_risk_requires_approval
  check (risk_level not in ('high', 'critical') or approval_required);

create or replace function public.validate_execution_agent_version()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  v_version_agent_id uuid;
begin
  if new.agent_version_id is null then
    return new;
  end if;

  select agent_id into v_version_agent_id
  from public.agent_versions
  where id = new.agent_version_id
    and organization_id = new.organization_id;

  if not found then
    raise exception 'Agent version not found in this organization';
  end if;

  if new.agent_id is null then
    new.agent_id := v_version_agent_id;
  elsif new.agent_id <> v_version_agent_id then
    raise exception 'Agent and agent version do not match';
  end if;

  return new;
end;
$$;

drop trigger if exists execution_agent_version_check on public.execution_runs;
create trigger execution_agent_version_check
before insert or update on public.execution_runs
for each row execute function public.validate_execution_agent_version();
