"""Deterministic local-model inventory and workload routing."""
from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Any

WORKLOADS = frozenset({"global", "intent", "semantic", "entity", "reasoning", "summarization", "multilingual"})
PROFILES = {"EDGE": 1.0, "BALANCED": 3.5, "MAX": 9.0}
ROUTABLE_STATUSES = frozenset({"INSTALLED", "VALIDATED", "UPDATE_AVAILABLE", "ROLLED_BACK"})

@dataclass(frozen=True)
class CatalogEntry:
    key: str
    name: str
    provider: str
    parameter_billions: float
    approx_size_gb: float
    context_length: int
    languages: tuple[str, ...] | None
    capabilities: frozenset[str]
    notes: str

CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry("qwen2.5:0.5b", "Qwen 2.5 0.5B", "Alibaba", .5, .4, 32768, None, frozenset({"intent", "json"}), "Small edge intent model."),
    CatalogEntry("qwen2.5:1.5b", "Qwen 2.5 1.5B", "Alibaba", 1.5, 1.0, 32768, None, frozenset({"intent", "json", "multilingual"}), "Compact multilingual model."),
    CatalogEntry("qwen2.5:3b", "Qwen 2.5 3B", "Alibaba", 3.0, 1.9, 32768, None, frozenset({"intent", "json", "multilingual", "summarization"}), "Balanced structured-output model."),
    CatalogEntry("qwen2.5:7b", "Qwen 2.5 7B", "Alibaba", 7.0, 4.7, 32768, None, frozenset({"intent", "json", "multilingual", "summarization", "reasoning"}), "Local reasoning model."),
    CatalogEntry("llama3.2:1b", "Llama 3.2 1B", "Meta", 1.2, 1.3, 131072, ("en", "de", "fr", "it", "pt", "hi", "es", "th"), frozenset({"intent", "summarization"}), "Small long-context model."),
    CatalogEntry("llama3.2:3b", "Llama 3.2 3B", "Meta", 3.2, 2.0, 131072, ("en", "de", "fr", "it", "pt", "hi", "es", "th"), frozenset({"intent", "json", "summarization"}), "General-purpose model."),
    CatalogEntry("llama3.1:8b", "Llama 3.1 8B", "Meta", 8.0, 4.9, 131072, ("en", "de", "fr", "it", "pt", "hi", "es", "th"), frozenset({"intent", "json", "summarization", "reasoning"}), "Higher-capacity local model."),
    CatalogEntry("gemma2:2b", "Gemma 2 2B", "Google", 2.6, 1.6, 8192, ("en",), frozenset({"intent", "summarization"}), "Efficient English model."),
    CatalogEntry("gemma3:4b", "Gemma 3 4B", "Google", 4.0, 3.3, 131072, None, frozenset({"intent", "json", "multilingual", "summarization", "reasoning"}), "Broad multilingual model."),
    CatalogEntry("aya-expanse:8b", "Aya Expanse 8B", "Cohere", 8.0, 5.1, 8192, ("en", "ar", "zh", "cs", "nl", "fr", "de", "el", "he", "hi", "id", "it", "ja", "ko", "fa", "pl", "pt", "ro", "ru", "es", "tr", "uk", "vi"), frozenset({"multilingual", "summarization", "reasoning"}), "Multilingual specialist."),
    CatalogEntry("mistral:7b", "Mistral 7B", "Mistral AI", 7.2, 4.1, 32768, ("en", "fr", "de", "es", "it"), frozenset({"intent", "json", "summarization", "reasoning"}), "European-language model."),
)
CATALOG_BY_KEY = {item.key: item for item in CATALOG}

@dataclass(frozen=True)
class ModelInventoryItem:
    key: str
    status: str
    size_bytes: int
    parameter_billions: float | None = None
    benchmark: dict[str, float] | None = None
    calls: int = 0
    failures: int = 0

def catalog_for(key: str) -> CatalogEntry | None:
    return CATALOG_BY_KEY.get(key[:-7] if key.endswith(":latest") else key)

def supports_language(entry: CatalogEntry | None, language: str) -> bool | None:
    if entry is None:
        return None
    return entry.languages is None or language.lower() in entry.languages

def memory_compatibility(size_bytes: int, memory_gb: float | None) -> str:
    if type(size_bytes) is not int or size_bytes <= 0:
        raise ValueError("model size_bytes must be a positive integer")
    if memory_gb is None:
        return "unknown"
    if isinstance(memory_gb, bool) or not isinstance(memory_gb, (int, float)) or not math.isfinite(memory_gb) or memory_gb <= 0:
        raise ValueError("memory_gb must be a finite positive number or null")
    required = size_bytes / 1_000_000_000 * 1.2
    if required <= memory_gb * .6:
        return "compatible"
    if required <= memory_gb:
        return "high_memory"
    return "insufficient"

def _validate_model(item: ModelInventoryItem) -> None:
    if not item.key or len(item.key) > 256:
        raise ValueError("model key is required and must be at most 256 characters")
    if not isinstance(item.status, str) or not item.status:
        raise ValueError("model status must be a non-empty string")
    if type(item.calls) is not int or type(item.failures) is not int or item.calls < 0 or item.failures < 0 or item.failures > item.calls:
        raise ValueError("model health counters are invalid")
    if item.parameter_billions is not None and (isinstance(item.parameter_billions, bool) or not isinstance(item.parameter_billions, (int, float)) or not math.isfinite(item.parameter_billions) or item.parameter_billions <= 0):
        raise ValueError("parameter_billions must be finite and positive")
    if item.benchmark is not None:
        for key in ("intent_accuracy", "json_compliance", "multilingual_accuracy", "avg_latency_ms"):
            value = item.benchmark.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError(f"benchmark {key} must be finite and non-negative")
            if key != "avg_latency_ms" and value > 1:
                raise ValueError(f"benchmark {key} must be between 0 and 1")

def route_model(*, workload: str, language: str, models: list[ModelInventoryItem], assignments: dict[str, str], profile: str, memory_gb: float | None, context_tokens: int = 1) -> dict[str, Any]:
    if type(context_tokens) is not int or not 1 <= context_tokens <= 2_000_000:
        raise ValueError("context_tokens must be an integer between 1 and 2000000")
    if workload not in WORKLOADS:
        raise ValueError("unsupported workload")
    if not isinstance(language, str) or not language or len(language) > 32:
        raise ValueError("language must be a non-empty language tag")
    if profile not in PROFILES:
        raise ValueError("profile must be EDGE, BALANCED, or MAX")
    if not isinstance(assignments, dict) or any(k not in WORKLOADS or not isinstance(v, str) for k, v in assignments.items()):
        raise ValueError("assignments must map supported workloads to model keys")
    if len(models) > 500:
        raise ValueError("model inventory exceeds 500 entries")
    reasons: list[str] = []
    rejected: list[dict[str, str]] = []
    usable: list[ModelInventoryItem] = []
    seen: set[str] = set()
    for item in models:
        _validate_model(item)
        if item.key in seen:
            raise ValueError("model inventory contains duplicate keys")
        seen.add(item.key)
        if item.status not in ROUTABLE_STATUSES:
            rejected.append({"key": item.key, "reason": f"status {item.status}"})
            continue
        compatibility = memory_compatibility(item.size_bytes, memory_gb)
        if compatibility == "insufficient":
            rejected.append({"key": item.key, "reason": "insufficient memory"})
            continue
        entry = catalog_for(item.key)
        if entry is not None and context_tokens > entry.context_length:
            rejected.append({"key": item.key, "reason": f"context window {entry.context_length} is below requested {context_tokens}"})
            continue
        usable.append(item)
    for scope in (workload, "global"):
        pinned = assignments.get(scope)
        if pinned and pinned != "auto":
            match = next((item for item in usable if item.key == pinned), None)
            if match is not None:
                reasons.append(f"Explicit {scope} assignment selected {pinned}.")
                if language.lower() != "en" and supports_language(catalog_for(pinned), language) is False:
                    reasons.append(f"Warning: {pinned} may not support {language}.")
                entry = catalog_for(match.key)
                if entry is None:
                    reasons.append(f"Context capacity for custom model {match.key} is not catalogued.")
                return {"model": match.key, "reasons": reasons, "rejected": rejected, "compatibility": memory_compatibility(match.size_bytes, memory_gb), "requested_context_tokens": context_tokens, "context_window": entry.context_length if entry else None}
            reasons.append(f"Assigned model {pinned} is unavailable; AUTO fallback was used.")
    if not usable:
        return {"model": None, "reasons": reasons + ["No healthy, memory-compatible local model is installed."], "rejected": rejected, "compatibility": None, "requested_context_tokens": context_tokens, "context_window": None}
    pool = usable
    if language.lower() != "en":
        language_pool = [item for item in usable if supports_language(catalog_for(item.key), language) is True]
        if language_pool:
            pool = language_pool
            reasons.append(f"{len(language_pool)} installed model(s) declare support for {language}.")
        else:
            reasons.append(f"No installed model declares {language} support; best available model will be used.")
    target = PROFILES[profile]
    scored: list[tuple[float, str, ModelInventoryItem]] = []
    for item in pool:
        params = item.parameter_billions or item.size_bytes / 600_000_000
        size_fit = 1 - min(1, abs(math.log2(params / target)) / 4)
        bench = item.benchmark
        quality = ((bench["intent_accuracy"] + bench["json_compliance"] + (bench["multilingual_accuracy"] if language.lower() != "en" else 0)) / (3 if language.lower() != "en" else 2)) if bench else .5
        health = 1 - item.failures / item.calls if item.calls else 1.0
        reasoning_bonus = min(params / 10, .3) if workload == "reasoning" else 0
        score = size_fit * .35 + quality * .45 + health * .2 + reasoning_bonus
        scored.append((score, item.key, item))
    scored.sort(key=lambda entry: (-entry[0], entry[1]))
    score, _, selected = scored[0]
    reasons.append(f"AUTO ({profile}) selected {selected.key}, score {score:.2f}" + ("" if selected.benchmark else " (not benchmarked)") + ".")
    entry = catalog_for(selected.key)
    if entry is None:
        reasons.append(f"Context capacity for custom model {selected.key} is not catalogued.")
    return {"model": selected.key, "reasons": reasons, "rejected": rejected, "compatibility": memory_compatibility(selected.size_bytes, memory_gb), "requested_context_tokens": context_tokens, "context_window": entry.context_length if entry else None}
