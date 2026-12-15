import { catalogFor, supportsLanguage } from "./model-catalog";

export const WORKLOADS = ["global", "intent", "semantic", "entity", "reasoning", "summarization", "multilingual"] as const;
export type Workload = (typeof WORKLOADS)[number];
export type Profile = "EDGE" | "BALANCED" | "MAX";

export type RouterModel = {
  key: string;
  status: string;
  sizeBytes: number;
  parameterBillions: number | null;
  benchmark: { intentAccuracy: number; jsonCompliance: number; multilingualAccuracy: number; avgLatencyMs: number } | null;
  health: { calls: number; failures: number };
};

export type RouteDecision = {
  model: string | null;
  reasons: string[];
  rejected: Array<{ key: string; reason: string }>;
};

const ROUTABLE = new Set(["INSTALLED", "VALIDATED", "UPDATE_AVAILABLE", "ROLLED_BACK"]);
const PROFILE_TARGET_B: Record<Profile, number> = { EDGE: 1, BALANCED: 3.5, MAX: 9 };

export type Compatibility = "compatible" | "high_memory" | "insufficient" | "unknown";

export function compatibility(sizeBytes: number, memoryGb: number | null): Compatibility {
  if (!memoryGb) return "unknown";
  const gb = sizeBytes / 1e9;
  // Model weights plus KV cache need roughly 1.2x the file size in RAM/VRAM.
  if (gb * 1.2 <= memoryGb * 0.6) return "compatible";
  if (gb * 1.2 <= memoryGb) return "high_memory";
  return "insufficient";
}

export function routeModel(input: {
  workload: Workload;
  language: string;
  models: RouterModel[];
  assignments: Partial<Record<Workload, string>>;
  profile: Profile;
  memoryGb: number | null;
}): RouteDecision {
  const { workload, language, models, assignments, profile, memoryGb } = input;
  const reasons: string[] = [];
  const rejected: RouteDecision["rejected"] = [];

  const usable = models.filter((m) => {
    if (!ROUTABLE.has(m.status)) { rejected.push({ key: m.key, reason: `status ${m.status}` }); return false; }
    if (compatibility(m.sizeBytes, memoryGb) === "insufficient") { rejected.push({ key: m.key, reason: "insufficient memory" }); return false; }
    return true;
  });

  // Explicit user assignment wins (workload first, then global).
  for (const w of [workload, "global"] as const) {
    const pinned = assignments[w];
    if (pinned && pinned !== "auto") {
      const m = usable.find((x) => x.key === pinned);
      if (m) {
        reasons.push(`User assigned ${pinned} to ${w === workload ? workload : "global"}.`);
        if (language !== "en" && supportsLanguage(catalogFor(m.key), language) === false) reasons.push(`Warning: ${pinned} may not support "${language}".`);
        return { model: m.key, reasons, rejected };
      }
      reasons.push(`Assigned model ${pinned} is unavailable; falling back to AUTO.`);
    }
  }

  if (usable.length === 0) return { model: null, reasons: [...reasons, "No healthy, compatible local model installed."], rejected };

  let pool = usable;
  if (language !== "en") {
    const lang = usable.filter((m) => supportsLanguage(catalogFor(m.key), language) === true);
    if (lang.length) { pool = lang; reasons.push(`${lang.length} model(s) declare support for "${language}".`); }
    else reasons.push(`No installed model declares "${language}" support; using best available.`);
  }

  const target = PROFILE_TARGET_B[profile];
  const scored = pool.map((m) => {
    const params = m.parameterBillions ?? m.sizeBytes / 0.6e9;
    const sizeFit = 1 - Math.min(1, Math.abs(Math.log2(params / target)) / 4);
    const bench = m.benchmark ? (m.benchmark.intentAccuracy + m.benchmark.jsonCompliance + (language !== "en" ? m.benchmark.multilingualAccuracy : 0)) / (language !== "en" ? 3 : 2) : 0.5;
    const health = m.health.calls ? 1 - m.health.failures / m.health.calls : 1;
    const workloadBonus = workload === "reasoning" ? Math.min(params / 10, 0.3) : 0;
    return { m, score: sizeFit * 0.35 + bench * 0.45 + health * 0.2 + workloadBonus };
  }).sort((a, b) => b.score - a.score);

  const best = scored[0];
  reasons.push(`AUTO (${profile}) picked ${best.m.key}, score ${best.score.toFixed(2)}${best.m.benchmark ? "" : " (not yet benchmarked)"}.`);
  return { model: best.m.key, reasons, rejected };
}
