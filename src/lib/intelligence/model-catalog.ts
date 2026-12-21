// Curated model registry (registry.json equivalent). Ollama has no public browse API,
// so this lists well-known library models. Sizes are approximate download sizes.
export type CatalogEntry = {
  key: string; // runtime pull name, e.g. "qwen2.5:3b"
  name: string;
  provider: string;
  parameterBillions: number;
  approxSizeGb: number;
  contextLength: number;
  languages: string[] | "multilingual";
  capabilities: Array<"intent" | "reasoning" | "summarization" | "multilingual" | "json">;
  notes: string;
};

const INDIC_AND_GLOBAL = "multilingual" as const;

export const MODEL_CATALOG: CatalogEntry[] = [
  { key: "qwen2.5:0.5b", name: "Qwen 2.5 0.5B", provider: "Alibaba", parameterBillions: 0.5, approxSizeGb: 0.4, contextLength: 32768, languages: INDIC_AND_GLOBAL, capabilities: ["intent", "json"], notes: "Smallest; fast intent parsing on any device." },
  { key: "qwen2.5:1.5b", name: "Qwen 2.5 1.5B", provider: "Alibaba", parameterBillions: 1.5, approxSizeGb: 1.0, contextLength: 32768, languages: INDIC_AND_GLOBAL, capabilities: ["intent", "json", "multilingual"], notes: "Good edge default." },
  { key: "qwen2.5:3b", name: "Qwen 2.5 3B", provider: "Alibaba", parameterBillions: 3, approxSizeGb: 1.9, contextLength: 32768, languages: INDIC_AND_GLOBAL, capabilities: ["intent", "json", "multilingual", "summarization"], notes: "Balanced structured output." },
  { key: "qwen2.5:7b", name: "Qwen 2.5 7B", provider: "Alibaba", parameterBillions: 7, approxSizeGb: 4.7, contextLength: 32768, languages: INDIC_AND_GLOBAL, capabilities: ["intent", "json", "multilingual", "summarization", "reasoning"], notes: "Strong local reasoning, 29+ languages." },
  { key: "llama3.2:1b", name: "Llama 3.2 1B", provider: "Meta", parameterBillions: 1.2, approxSizeGb: 1.3, contextLength: 131072, languages: ["en", "de", "fr", "it", "pt", "hi", "es", "th"], capabilities: ["intent", "summarization"], notes: "Tiny, long context." },
  { key: "llama3.2:3b", name: "Llama 3.2 3B", provider: "Meta", parameterBillions: 3.2, approxSizeGb: 2.0, contextLength: 131072, languages: ["en", "de", "fr", "it", "pt", "hi", "es", "th"], capabilities: ["intent", "json", "summarization"], notes: "General purpose." },
  { key: "llama3.1:8b", name: "Llama 3.1 8B", provider: "Meta", parameterBillions: 8, approxSizeGb: 4.9, contextLength: 131072, languages: ["en", "de", "fr", "it", "pt", "hi", "es", "th"], capabilities: ["intent", "json", "summarization", "reasoning"], notes: "Max-intelligence class." },
  { key: "gemma2:2b", name: "Gemma 2 2B", provider: "Google", parameterBillions: 2.6, approxSizeGb: 1.6, contextLength: 8192, languages: ["en"], capabilities: ["intent", "summarization"], notes: "Efficient English model." },
  { key: "gemma3:4b", name: "Gemma 3 4B", provider: "Google", parameterBillions: 4, approxSizeGb: 3.3, contextLength: 131072, languages: INDIC_AND_GLOBAL, capabilities: ["intent", "json", "multilingual", "summarization", "reasoning"], notes: "140+ languages." },
  { key: "aya-expanse:8b", name: "Aya Expanse 8B", provider: "Cohere", parameterBillions: 8, approxSizeGb: 5.1, contextLength: 8192, languages: ["en", "ar", "zh", "cs", "nl", "fr", "de", "el", "he", "hi", "id", "it", "ja", "ko", "fa", "pl", "pt", "ro", "ru", "es", "tr", "uk", "vi"], capabilities: ["multilingual", "summarization", "reasoning"], notes: "Multilingual specialist (23 languages)." },
  { key: "mistral:7b", name: "Mistral 7B", provider: "Mistral AI", parameterBillions: 7.2, approxSizeGb: 4.1, contextLength: 32768, languages: ["en", "fr", "de", "es", "it"], capabilities: ["intent", "json", "summarization", "reasoning"], notes: "European languages." },
];

export function catalogFor(key: string): CatalogEntry | undefined {
  return MODEL_CATALOG.find((m) => m.key === key || m.key === key.replace(/:latest$/, ""));
}

export function supportsLanguage(entry: CatalogEntry | undefined, lang: string): boolean | null {
  if (!entry) return null; // unknown model: cannot claim support
  return entry.languages === "multilingual" || entry.languages.includes(lang);
}
