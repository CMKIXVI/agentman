import Link from "next/link";
import { redirect } from "next/navigation";
import { Activity, ArrowUpRight, Bot, Building2, ChartNoAxesCombined, CircleCheck, Plug, Sparkles, Users } from "lucide-react";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export default async function WorkspacePage() {
  if (!process.env.NEXT_PUBLIC_SUPABASE_URL || !process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY) redirect("/onboarding");

  const supabase = await createSupabaseServerClient();
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) redirect("/login");

  const { data: membership } = await supabase
    .from("organization_memberships")
    .select("organization_id,role")
    .eq("user_id", user.id)
    .eq("status", "active")
    .limit(1)
    .maybeSingle();

  if (!membership) redirect("/onboarding");

  const [{ data: company }, { data: selectedDepartments }] = await Promise.all([
    supabase.from("organizations").select("id,name,industry,employee_band").eq("id", membership.organization_id).single(),
    supabase.from("organization_departments").select("id,department_key,status").eq("organization_id", membership.organization_id).order("created_at")
  ]);

  if (!company) redirect("/onboarding");

  const keys = (selectedDepartments ?? []).map((department) => department.department_key);
  const { data: catalog } = keys.length
    ? await supabase.from("department_catalog").select("key,name,description").in("key", keys)
    : { data: [] as { key: string; name: string; description: string }[] };
  const catalogByKey = new Map((catalog ?? []).map((item) => [item.key, item]));

  return (
    <main className="company-shell">
      <header className="company-topbar">
        <Link className="company-logo" href="/workspace"><span><Sparkles size={17} /></span>AgentMan</Link>
        <div className="company-top-actions"><span>{company.name}</span><span className="company-role">{membership.role}</span></div>
      </header>
      <div className="company-content">
        <div className="company-welcome">
          <div><p className="account-eyebrow">COMPANY WORKSPACE</p><h1>{company.name}</h1><p>{company.industry || "Industry not set"} · {company.employee_band || "Company size not set"}</p></div>
          <Link className="company-assistant-link" href="/workspace/chat">Open AgentMan assistant <ArrowUpRight size={16} /></Link>
        </div>

        <div className="company-metrics">
          <article><span><Building2 size={17} /></span><small>Departments selected</small><strong>{selectedDepartments?.length ?? 0}</strong></article>
          <article><span><Bot size={17} /></span><small>Agents provisioned</small><strong>0</strong></article>
          <article><span><Activity size={17} /></span><small>Active workflows</small><strong>0</strong></article>
          <article><span><Plug size={17} /></span><small>Connected integrations</small><strong>0</strong></article>
        </div>

        <section className="company-section">
          <div className="company-section-title"><div><h2>Your departments</h2><p>These are the business functions selected for your company.</p></div><span>{selectedDepartments?.length ?? 0} departments</span></div>
          <div className="company-department-grid">
            {(selectedDepartments ?? []).map((department) => {
              const item = catalogByKey.get(department.department_key);
              return <article className="company-department" key={department.id}>
                <div className="company-department-icon"><Users size={19} /></div>
                <div><h3>{item?.name ?? department.department_key}</h3><p>{item?.description ?? "Company department"}</p></div>
                <span className="company-status"><CircleCheck size={13} /> Selected</span>
              </article>;
            })}
          </div>
        </section>

        <section className="company-next-step">
          <div className="next-step-icon"><ChartNoAxesCombined size={20} /></div>
          <div><h2>Your company foundation is saved.</h2><p>Next, AgentMan will design the agent hierarchy, data structures, dashboards, actions and workflows for these departments. Workforce provisioning is not active yet.</p></div>
          <Sparkles size={20} />
        </section>
      </div>
    </main>
  );
}
