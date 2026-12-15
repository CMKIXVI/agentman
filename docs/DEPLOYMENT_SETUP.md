# AgentMan deployment setup

## Supabase

1. Create a Supabase project.
2. Apply the SQL migrations in order:
   - `supabase/migrations/0001_company_foundation.sql`
   - `supabase/migrations/0002_execution_privacy_and_activation_gates.sql`
3. Enable Email authentication in Supabase Auth.
4. Configure the Auth redirect allow-list for:
   - `http://localhost:3000/auth/callback`
   - Your Vercel deployment origin followed by `/auth/callback`.

The migrations create the company, membership, department, agent, capability, action, workflow, dashboard, integration, execution and audit foundation. They have not yet been applied to a live customer project; validate them in a development Supabase project before production use.

## Vercel

Add these environment variables to Development, Preview and Production as appropriate:

- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_ANON_KEY` (or the Supabase publishable key)

Use the public/anon key only in the browser-facing application. Never expose a Supabase service-role key through a `NEXT_PUBLIC_*` variable or commit secrets to Git.

Redeploy after setting environment variables.

## First company setup

1. Sign in using the email link.
2. Enter the company name, workspace slug, industry and size.
3. Select one or more departments.
4. AgentMan creates the organization and owner membership, then records the selected departments.
5. The workspace displays the saved company and department selection.

Department status is initially `provisioning`. The automatic workforce generator and activation worker are the next implementation milestone; the UI does not claim that agents are already deployed.
