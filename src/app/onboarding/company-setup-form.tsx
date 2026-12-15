"use client";

import { useMemo, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Building2, Check, ChevronRight, LoaderCircle, Sparkles } from "lucide-react";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";

type DepartmentOption = { key: string; name: string; description: string };

const INDUSTRIES = ["Technology / Software", "Manufacturing", "Professional Services", "Retail / E-commerce", "Healthcare", "Education", "Financial Services", "Logistics / Supply Chain", "Other"];
const EMPLOYEE_BANDS = ["Just me", "2–10", "11–50", "51–200", "201–1,000", "1,001+"];

function toSlug(value: string) {
  return value.toLowerCase().trim().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 64);
}

export default function CompanySetupForm({ departments }: { departments: DepartmentOption[] }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [industry, setIndustry] = useState(INDUSTRIES[0]);
  const [employeeBand, setEmployeeBand] = useState(EMPLOYEE_BANDS[2]);
  const [selected, setSelected] = useState<string[]>(["sales", "project_management"]);
  const [organizationId, setOrganizationId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [stepMessage, setStepMessage] = useState("");

  const valid = useMemo(() => name.trim().length >= 2 && slug.length >= 2 && selected.length > 0, [name, slug, selected]);

  function toggleDepartment(key: string) {
    setSelected((current) => current.includes(key) ? current.filter((item) => item !== key) : [...current, key]);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError("");
    setStepMessage("");

    try {
      const supabase = createSupabaseBrowserClient();
      let currentOrganizationId = organizationId;

      if (!currentOrganizationId) {
        const { data, error: companyError } = await supabase.rpc("create_company", {
          p_name: name.trim(),
          p_slug: slug,
          p_industry: industry,
          p_employee_band: employeeBand
        });
        if (companyError) throw companyError;
        if (typeof data !== "string") throw new Error("Company creation returned an unexpected response.");
        currentOrganizationId = data;
        setOrganizationId(data);
        setStepMessage("Company created. Setting up your departments...");
      }

      const { error: departmentError } = await supabase.rpc("configure_company_departments", {
        p_organization_id: currentOrganizationId,
        p_department_keys: selected
      });
      if (departmentError) throw departmentError;

      router.push("/workspace");
      router.refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Company setup could not be completed.");
      if (organizationId) setStepMessage("Your company exists. You can retry department setup without creating it again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="account-shell account-shell-wide">
      <section className="setup-card">
        <div className="account-brand"><span><Sparkles size={18} /></span><strong>AgentMan</strong><small>COMPANY SETUP</small></div>
        <p className="account-eyebrow">FIRST, TELL US ABOUT YOUR BUSINESS</p>
        <h1>Let's set up your company.</h1>
        <p className="account-copy">AgentMan will use your company profile and selected departments to design a workforce for your business.</p>

        <form onSubmit={submit}>
          <div className="setup-section">
            <h2><Building2 size={17} /> Company profile</h2>
            <div className="setup-fields">
              <label className="setup-field setup-field-full">Company name
                <input value={name} onChange={(event) => { setName(event.target.value); if (!slugTouched) setSlug(toSlug(event.target.value)); }} placeholder="Acme Technologies" required minLength={2} maxLength={160} />
              </label>
              <label className="setup-field">Workspace URL
                <div className="slug-input"><span>agentman.app/</span><input value={slug} onChange={(event) => { setSlugTouched(true); setSlug(toSlug(event.target.value)); }} placeholder="acme" required /></div>
              </label>
              <label className="setup-field">Industry
                <select value={industry} onChange={(event) => setIndustry(event.target.value)}>{INDUSTRIES.map((item) => <option key={item}>{item}</option>)}</select>
              </label>
              <label className="setup-field setup-field-full">Company size
                <select value={employeeBand} onChange={(event) => setEmployeeBand(event.target.value)}>{EMPLOYEE_BANDS.map((item) => <option key={item}>{item}</option>)}</select>
              </label>
            </div>
          </div>

          <div className="setup-section">
            <div className="setup-section-heading"><div><h2>Which departments do you need?</h2><p>Select the business functions you want AgentMan to configure.</p></div><span>{selected.length} selected</span></div>
            <div className="department-grid">
              {departments.map((department) => {
                const checked = selected.includes(department.key);
                return <button type="button" key={department.key} className={`department-choice ${checked ? "selected" : ""}`} onClick={() => toggleDepartment(department.key)} aria-pressed={checked}>
                  <span className="department-check">{checked ? <Check size={14} /> : <span />}</span>
                  <strong>{department.name}</strong><small>{department.description}</small>
                </button>;
              })}
            </div>
          </div>

          {stepMessage && <p className="account-success">{stepMessage}</p>}
          {error && <p className="account-error">{error}</p>}
          <div className="setup-footer"><p>You can add or change departments later.</p><button className="account-submit" type="submit" disabled={!valid || busy}>{busy ? <><LoaderCircle className="spin" size={16} /> Setting up...</> : <>Create company workspace <ChevronRight size={16} /></>}</button></div>
        </form>
      </section>
    </main>
  );
}
