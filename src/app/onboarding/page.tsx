import { redirect } from "next/navigation";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import CompanySetupForm from "./company-setup-form";

export default async function OnboardingPage() {
  if (!process.env.NEXT_PUBLIC_SUPABASE_URL || !process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY) {
    return <main className="account-shell"><section className="account-card"><h1>Connect Supabase</h1><p className="account-copy">Add NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY to your Vercel environment, then redeploy.</p></section></main>;
  }

  const supabase = await createSupabaseServerClient();
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) redirect("/login");

  const { data: membership } = await supabase
    .from("organization_memberships")
    .select("organization_id")
    .eq("user_id", user.id)
    .eq("status", "active")
    .limit(1)
    .maybeSingle();

  if (membership) redirect("/workspace");

  const { data: departments, error } = await supabase
    .from("department_catalog")
    .select("key,name,description")
    .order("sort_order");

  if (error) {
    return <main className="account-shell"><section className="account-card"><h1>Company setup is unavailable</h1><p className="account-copy">{error.message}. Apply the AgentMan Supabase migrations and try again.</p></section></main>;
  }

  return <CompanySetupForm departments={departments ?? []} />;
}
