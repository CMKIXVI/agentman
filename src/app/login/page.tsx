"use client";

import { useState, type FormEvent } from "react";
import { ArrowRight, CheckCircle2, Mail, Sparkles } from "lucide-react";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function sendLink(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setMessage("");
    setLoading(true);

    try {
      const supabase = createSupabaseBrowserClient();
      const { error: authError } = await supabase.auth.signInWithOtp({
        email: email.trim(),
        options: {
          emailRedirectTo: `${window.location.origin}/auth/callback?next=/`
        }
      });
      if (authError) throw authError;
      setMessage("Check your inbox. We sent you a secure sign-in link.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to send the sign-in link.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="account-shell">
      <section className="account-card">
        <div className="account-brand"><span><Sparkles size={18} /></span><strong>AgentMan</strong></div>
        <p className="account-eyebrow">YOUR COMPANY'S AI WORKFORCE</p>
        <h1>Welcome back.</h1>
        <p className="account-copy">Sign in to set up and manage your company's AgentMan workspace.</p>
        <form className="account-form" onSubmit={sendLink}>
          <label htmlFor="email">Work email</label>
          <div className="account-input-wrap"><Mail size={17} /><input id="email" type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@company.com" /></div>
          <button className="account-submit" type="submit" disabled={loading || !email.trim()}>
            {loading ? "Sending link..." : "Continue with email"} <ArrowRight size={16} />
          </button>
        </form>
        {message && <p className="account-success"><CheckCircle2 size={16} />{message}</p>}
        {error && <p className="account-error">{error}</p>}
        <p className="account-footnote">We'll email you a one-time secure sign-in link. No password required.</p>
      </section>
    </main>
  );
}
