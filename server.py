import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"
STATS_FILE = DATA_DIR / "stats.json"
MODEL_CATALOG_FILE = DATA_DIR / "models.json"

MODE_CONFIG = {
    "balanced": {
        "label": "Balanced",
        "prompt_ratio": 0.72,
        "output_ratio": 0.72,
        "risk": "Low",
        "brief": "Preserve nuance while removing repetition.",
    },
    "aggressive": {
        "label": "Aggressive",
        "prompt_ratio": 0.48,
        "output_ratio": 0.50,
        "risk": "Medium",
        "brief": "Compress hard and keep only operational detail.",
    },
    "output_saver": {
        "label": "Output Saver",
        "prompt_ratio": 0.82,
        "output_ratio": 0.38,
        "risk": "Low",
        "brief": "Keep the prompt stable and cap answer length.",
    },
    "structured": {
        "label": "Structured",
        "prompt_ratio": 0.62,
        "output_ratio": 0.56,
        "risk": "Low",
        "brief": "Favor compact JSON, tables, or terse bullet output.",
    },
}

VISIBLE_MODE_IDS = {"balanced", "aggressive"}

PROVIDER_GUIDANCE = {
    "openai": [
        "Use compact task framing, explicit constraints, and concise output format instructions.",
        "Prefer structured bullets or JSON only when the user's task benefits from it.",
    ],
    "anthropic": [
        "Preserve context, caveats, and boundaries explicitly; Claude often benefits from clear task framing.",
        "Keep important constraints visible rather than relying on terse implication.",
    ],
    "google": [
        "Use direct task framing and a compact output contract.",
        "Avoid deeply nested instructions; keep the optimized prompt easy to scan.",
    ],
    "custom": [
        "Use provider-neutral wording, preserve constraints, and avoid assumptions about hidden model behavior.",
    ],
}

HIGH_RISK_RULES = [
    (
        "Legal",
        re.compile(r"\b(legal|lawyer|attorney|contract|nda|compliance|lawsuit|terms|policy)\b", re.I),
    ),
    (
        "Medical",
        re.compile(r"\b(medical|diagnosis|patient|treatment|clinical|drug|dosage|symptom)\b", re.I),
    ),
    (
        "Financial",
        re.compile(r"\b(financial|investment|tax|loan|insurance|banking|trading|portfolio)\b", re.I),
    ),
    (
        "Code/spec",
        re.compile(r"```|\b(function|class|schema|api|endpoint|regex|sql|json|yaml|typescript|python)\b", re.I),
    ),
    (
        "Exact wording",
        re.compile(r"\b(exact wording|verbatim|do not change|must include|must preserve|quote exactly)\b", re.I),
    ),
]

FALLBACK_MODEL_CATALOG = {
    "updated": "2026-06-08",
    "sources": [
        "https://developers.openai.com/api/docs/pricing",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "https://ai.google.dev/gemini-api/docs/pricing",
    ],
    "models": [
        {
            "provider": "openai",
            "id": "gpt-5.5",
            "name": "GPT-5.5",
            "input_price": 5.00,
            "cached_input_price": 0.50,
            "output_price": 30.00,
            "context_window": 1000000,
            "max_output": 128000,
            "tone": "Best fit for complex reasoning and high-value work.",
        },
        {
            "provider": "openai",
            "id": "gpt-5.4",
            "name": "GPT-5.4",
            "input_price": 2.50,
            "cached_input_price": 0.25,
            "output_price": 15.00,
            "context_window": 1000000,
            "max_output": 128000,
            "tone": "Strong general model at lower cost than flagship.",
        },
        {
            "provider": "openai",
            "id": "gpt-5.4-mini",
            "name": "GPT-5.4 Mini",
            "input_price": 0.75,
            "cached_input_price": 0.075,
            "output_price": 4.50,
            "context_window": 400000,
            "max_output": 128000,
            "tone": "Efficient default for prompt rewriting.",
        },
        {
            "provider": "openai",
            "id": "gpt-5.4-nano",
            "name": "GPT-5.4 Nano",
            "input_price": 0.20,
            "cached_input_price": 0.02,
            "output_price": 1.25,
            "context_window": 400000,
            "max_output": 64000,
            "tone": "Lowest-cost OpenAI option for simple compression.",
        },
        {
            "provider": "anthropic",
            "id": "claude-opus-4-8",
            "name": "Claude Opus 4.8",
            "input_price": 5.00,
            "cached_input_price": 0.50,
            "output_price": 25.00,
            "context_window": 1000000,
            "max_output": 128000,
            "token_multiplier": 1.08,
            "tone": "Claude target profile for complex reasoning prompts.",
        },
        {
            "provider": "anthropic",
            "id": "claude-sonnet-4-6",
            "name": "Claude Sonnet 4.6",
            "input_price": 3.00,
            "cached_input_price": 0.30,
            "output_price": 15.00,
            "context_window": 1000000,
            "max_output": 64000,
            "token_multiplier": 1.08,
            "tone": "Claude target profile for coding and analysis prompts.",
        },
        {
            "provider": "anthropic",
            "id": "claude-haiku-4-5",
            "name": "Claude Haiku 4.5",
            "input_price": 1.00,
            "cached_input_price": 0.10,
            "output_price": 5.00,
            "context_window": 200000,
            "max_output": 64000,
            "token_multiplier": 1.08,
            "tone": "Claude target profile for fast, lower-cost prompts.",
        },
        {
            "provider": "google",
            "id": "gemini-3-pro-preview",
            "name": "Gemini 3 Pro Preview",
            "input_price": 2.00,
            "output_price": 12.00,
            "long_threshold": 200000,
            "long_input_price": 4.00,
            "long_output_price": 18.00,
            "context_window": 1000000,
            "max_output": 128000,
            "tone": "Gemini target profile for advanced multimodal and agentic prompts.",
        },
        {
            "provider": "google",
            "id": "gemini-3-flash-preview",
            "name": "Gemini 3 Flash Preview",
            "input_price": 0.50,
            "output_price": 3.00,
            "context_window": 1000000,
            "max_output": 64000,
            "tone": "Gemini target profile for high-throughput prompts.",
        },
        {
            "provider": "google",
            "id": "gemini-3.1-flash-lite",
            "name": "Gemini 3.1 Flash-Lite",
            "input_price": 0.25,
            "output_price": 1.50,
            "context_window": 1000000,
            "max_output": 64000,
            "tone": "Gemini target profile for cost-sensitive prompts.",
        },
        {
            "provider": "google",
            "id": "gemini-2.5-pro",
            "name": "Gemini 2.5 Pro",
            "input_price": 1.25,
            "output_price": 10.00,
            "long_threshold": 200000,
            "long_input_price": 2.50,
            "long_output_price": 15.00,
            "context_window": 1000000,
            "max_output": 64000,
            "tone": "Gemini Pro target profile.",
        },
        {
            "provider": "google",
            "id": "gemini-2.5-flash",
            "name": "Gemini 2.5 Flash",
            "input_price": 0.30,
            "output_price": 2.50,
            "context_window": 1000000,
            "max_output": 64000,
            "tone": "Gemini target profile with strong price/performance.",
        },
        {
            "provider": "google",
            "id": "gemini-2.5-flash-lite",
            "name": "Gemini 2.5 Flash-Lite",
            "input_price": 0.10,
            "output_price": 0.40,
            "context_window": 1000000,
            "max_output": 64000,
            "tone": "Very low-cost Gemini target profile.",
        },
    ],
}

def load_model_catalog():
    try:
        data = json.loads(MODEL_CATALOG_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            raise ValueError("Model catalog must contain a models array")
        for model in data["models"]:
            required = {"provider", "id", "name", "input_price", "output_price"}
            if not isinstance(model, dict) or not required.issubset(model):
                raise ValueError("Each model must include provider, id, name, input_price, output_price")
        return data
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"[EcoPrompt] Using fallback model catalog: {exc}")
        return FALLBACK_MODEL_CATALOG


MODEL_CATALOG = load_model_catalog()


DEFAULT_STATS = {
    "runs": 0,
    "prompt_tokens_saved": 0,
    "output_tokens_saved": 0,
    "gross_saved_usd": 0.0,
    "optimizer_cost_usd": 0.0,
    "validation_cost_usd": 0.0,
    "validation_runs": 0,
    "repair_cost_usd": 0.0,
    "repair_runs": 0,
    "net_saved_usd": 0.0,
    "best_single_save_usd": 0.0,
    "history": [],
}


def json_response(handler, payload, status=200):
    raw = json.dumps(payload, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    handler.end_headers()
    handler.wfile.write(raw)


def read_json(handler):
    length = int(handler.headers.get("Content-Length", "0"))
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    return json.loads(raw.decode("utf-8"))


def load_dotenv(path):
    if not path.exists():
        return
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if not key:
                continue
            value = value.strip()
            if (value.startswith('"') and value.endswith('"')) or (
                value.startswith("'") and value.endswith("'")
            ):
                value = value[1:-1]
            # Keep real environment values as highest priority.
            os.environ.setdefault(key, value)
    except OSError:
        pass


def get_model(model_id, custom_model=None):
    if model_id == "custom":
        custom_model = custom_model or {}
        return {
            "provider": custom_model.get("provider", "custom"),
            "id": "custom",
            "name": custom_model.get("name", "Custom Model"),
            "input_price": float(custom_model.get("input_price", 1.0) or 1.0),
            "output_price": float(custom_model.get("output_price", 5.0) or 5.0),
            "context_window": int(custom_model.get("context_window", 200000) or 200000),
            "max_output": int(custom_model.get("max_output", 32000) or 32000),
            "tone": "User supplied target profile.",
        }
    for model in MODEL_CATALOG["models"]:
        if model["id"] == model_id:
            return model
    return MODEL_CATALOG["models"][2]


def estimate_tokens(text, model=None):
    if not text:
        return 0
    text = str(text)
    words = re.findall(r"\S+", text)
    char_estimate = len(text) / 4.0
    word_estimate = len(words) * 0.78
    syntax_weight = len(re.findall(r"[{}\[\]<>:=/\\|#_*`$%^&+~]", text)) * 0.10
    newline_weight = text.count("\n") * 0.18
    estimate = max(char_estimate, word_estimate) + syntax_weight + newline_weight
    if model:
        estimate *= float(model.get("token_multiplier", 1.0))
    return max(1, int(math.ceil(estimate)))


def model_prices(model, input_tokens):
    input_price = float(model.get("input_price", 0.0))
    output_price = float(model.get("output_price", 0.0))
    threshold = model.get("long_threshold")
    if threshold and input_tokens > int(threshold):
        input_price = float(model.get("long_input_price", input_price))
        output_price = float(model.get("long_output_price", output_price))
    return input_price, output_price


def cost_for(model, input_tokens, output_tokens):
    input_price, output_price = model_prices(model, input_tokens)
    return ((input_tokens / 1_000_000.0) * input_price) + (
        (output_tokens / 1_000_000.0) * output_price
    )


def output_budget(mode, expected_output_tokens):
    config = MODE_CONFIG.get(mode, MODE_CONFIG["balanced"])
    expected = max(40, int(expected_output_tokens or 600))
    budget = int(max(40, math.ceil(expected * config["output_ratio"])))
    return min(expected, budget)


def provider_guidance(target_model):
    guidance = list(PROVIDER_GUIDANCE.get(target_model.get("provider"), PROVIDER_GUIDANCE["custom"]))
    name = target_model.get("name", "").lower()
    if any(label in name for label in ["nano", "haiku", "lite", "flash"]):
        guidance.append("Flatten complex instructions because smaller or faster models need simpler prompts.")
    if any(label in name for label in ["opus", "pro", "gpt-5.5"]):
        guidance.append("Allow concise nuance when it protects correctness, even if the prompt is slightly longer.")
    return guidance


def detect_prompt_risks(prompt, token_count=None):
    text = prompt or ""
    categories = []
    for label, pattern in HIGH_RISK_RULES:
        if pattern.search(text):
            categories.append(label)
    example_count = len(re.findall(r"\b(example|sample|case)\b", text, re.I))
    if example_count >= 3:
        categories.append("Many examples")
    if token_count is None:
        token_count = estimate_tokens(text)
    if token_count >= 2500:
        categories.append("Long prompt")
    if len(re.findall(r"\b(must|never|required|exactly|only|always)\b", text, re.I)) >= 6:
        categories.append("Many hard constraints")

    unique_categories = []
    for category in categories:
        if category not in unique_categories:
            unique_categories.append(category)

    if any(category in unique_categories for category in ["Legal", "Medical", "Financial"]):
        level = "High"
    elif len(unique_categories) >= 2:
        level = "High"
    elif unique_categories:
        level = "Medium"
    else:
        level = "Low"

    return {
        "level": level,
        "categories": unique_categories,
        "suggested_mode": "balanced" if level in {"High", "Medium"} else "aggressive",
        "message": risk_message(level, unique_categories),
    }


def risk_message(level, categories):
    if level == "High":
        return "High-risk prompt. EcoPrompt will avoid aggressive compression and preserve constraints explicitly."
    if level == "Medium":
        return "Some risky details detected. Balanced optimization is recommended."
    return "No major risk signals detected."


def normalize_whitespace(text):
    text = re.sub(r"[ \t]+", " ", text or "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def build_optimizer_payload(
    prompt,
    mode,
    target_model,
    expected_output_tokens,
    suggested_output_tokens,
    risk_profile,
):
    config = MODE_CONFIG.get(mode, MODE_CONFIG["balanced"])
    return {
        "target_model": {
            "provider": target_model["provider"],
            "id": target_model["id"],
            "name": target_model["name"],
            "input_price_per_mtok": target_model.get("input_price"),
            "output_price_per_mtok": target_model.get("output_price"),
        },
        "mode": mode,
        "mode_intent": config["brief"],
        "risk_profile": risk_profile,
        "provider_guidance": provider_guidance(target_model),
        "expected_output_tokens_before": expected_output_tokens,
        "suggested_max_output_tokens": suggested_output_tokens,
        "user_prompt": prompt,
    }


SYSTEM_PROMPT = """You are EcoPrompt, a prompt optimizer for LLM API cost reduction.
Rewrite the user's prompt for the target provider/model while preserving all requirements, names, numbers, constraints, and success criteria.
Tailor wording, structure, and output instructions to the selected target model profile in the user payload.
Follow the provider_guidance and risk_profile in the user payload.
For high-risk prompts, prefer safety and intent preservation over maximum compression.
Prefer fewer input tokens and a smaller correct output. Remove filler, repetition, and vague wording.
Add a compact output-length instruction when helpful.
Return only JSON with keys: optimized_prompt, output_instruction, risk, confidence, notes.
risk must be Low, Medium, or High. notes must be an array of short strings."""

VALIDATION_PROMPT = """You are EcoPrompt QA, a prompt preservation auditor.
Compare the original prompt and optimized prompt for the selected target model.
Judge whether the optimized prompt preserves intent, constraints, required details, output format, names, numbers, and edge cases.
Return only JSON with keys: intent_match, constraint_preservation, output_format_preserved, risk, preserved, changed_or_removed, warnings, recommendation.
intent_match and constraint_preservation must be integers from 0 to 100.
output_format_preserved must be true or false.
risk must be Low, Medium, or High.
preserved, changed_or_removed, and warnings must be short string arrays."""

FIX_PROMPT = """You are EcoPrompt Repair.
Revise the optimized prompt using the validation findings while preserving token efficiency.
Restore missing constraints, output format requirements, names, numbers, and risky details from the original prompt.
Do not expand into a verbose prompt unless needed for correctness.
Return only JSON with keys: optimized_prompt, output_instruction, risk, confidence, notes.
risk must be Low, Medium, or High. notes must be an array of short strings."""


def extract_text_from_openai(data):
    if data.get("output_text"):
        return data["output_text"]
    pieces = []
    for item in data.get("output", []):
        for content in item.get("content", []):
            text = content.get("text")
            if text:
                pieces.append(text)
    return "\n".join(pieces).strip()


def parse_ai_json(text):
    text = (text or "").strip()
    if not text:
        raise ValueError("Empty model response")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def normalize_ai_result(payload, target_model, mode, suggested_output_tokens):
    data = payload if isinstance(payload, dict) else {}
    optimized = normalize_whitespace(data.get("optimized_prompt") or "")
    if not optimized:
        raise ValueError("OpenAI response missing optimized_prompt")
    risk = data.get("risk") or MODE_CONFIG.get(mode, MODE_CONFIG["balanced"])["risk"]
    if risk not in {"Low", "Medium", "High"}:
        risk = MODE_CONFIG.get(mode, MODE_CONFIG["balanced"])["risk"]
    notes = data.get("notes")
    if not isinstance(notes, list):
        notes = []
    return {
        "optimized_prompt": optimized,
        "output_instruction": normalize_whitespace(
            data.get("output_instruction")
            or f"Target {target_model['name']}: answer in <= {suggested_output_tokens} tokens."
        ),
        "risk": risk,
        "confidence": float(data.get("confidence", 0.70) or 0.70),
        "notes": [str(item) for item in notes[:5]],
    }


def clamp_score(value, default=0):
    try:
        score = int(round(float(value)))
    except (TypeError, ValueError):
        score = default
    return max(0, min(100, score))


def short_list(value, limit=6):
    if not isinstance(value, list):
        return []
    result = []
    for item in value[:limit]:
        text = normalize_whitespace(str(item))
        if text:
            result.append(text[:180])
    return result


def parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1"}
    return bool(value)


def normalize_validation_result(payload):
    data = payload if isinstance(payload, dict) else {}
    risk = data.get("risk") or "Medium"
    if risk not in {"Low", "Medium", "High"}:
        risk = "Medium"
    return {
        "intent_match": clamp_score(data.get("intent_match"), 0),
        "constraint_preservation": clamp_score(data.get("constraint_preservation"), 0),
        "output_format_preserved": parse_bool(data.get("output_format_preserved")),
        "risk": risk,
        "preserved": short_list(data.get("preserved")),
        "changed_or_removed": short_list(data.get("changed_or_removed")),
        "warnings": short_list(data.get("warnings")),
        "recommendation": normalize_whitespace(str(data.get("recommendation") or ""))[:220],
    }


def safety_gate(validation):
    intent = int(validation.get("intent_match", 0) or 0)
    constraints = int(validation.get("constraint_preservation", 0) or 0)
    format_ok = bool(validation.get("output_format_preserved"))
    risk = validation.get("risk", "Medium")
    warnings = validation.get("warnings") or []

    if risk == "High" or intent < 75 or constraints < 70 or not format_ok:
        status = "not_safe"
        label = "Not safe to use yet"
        message = "Repair the optimized prompt before copying it into a target model."
    elif risk == "Medium" or intent < 90 or constraints < 85 or warnings:
        status = "needs_review"
        label = "Needs review"
        message = "Review the warnings before using this optimized prompt."
    else:
        status = "safe"
        label = "Safe to use"
        message = "The optimized prompt appears to preserve the original intent."

    return {
        "status": status,
        "label": label,
        "message": message,
    }


def http_json(url, headers, payload, timeout=45):
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{exc.code} {exc.reason}: {detail[:600]}") from exc


def call_openai_json(model_id, instructions, task, max_output_tokens=900):
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set")
    data = http_json(
        "https://api.openai.com/v1/responses",
        {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        {
            "model": model_id,
            "instructions": instructions,
            "input": json.dumps(task, ensure_ascii=False),
            "max_output_tokens": max_output_tokens,
        },
    )
    text = extract_text_from_openai(data)
    usage = data.get("usage", {})
    return parse_ai_json(text), {
        "input_tokens": usage.get("input_tokens", estimate_tokens(json.dumps(task))),
        "output_tokens": usage.get("output_tokens", estimate_tokens(text)),
    }


def call_openai(model_id, task):
    return call_openai_json(model_id, SYSTEM_PROMPT, task, 900)


def call_openai_validation(model_id, task):
    return call_openai_json(model_id, VALIDATION_PROMPT, task, 700)


def call_openai_fix(model_id, task):
    return call_openai_json(model_id, FIX_PROMPT, task, 900)


def load_stats():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not STATS_FILE.exists():
        return dict(DEFAULT_STATS)
    try:
        data = json.loads(STATS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULT_STATS)
    merged = dict(DEFAULT_STATS)
    merged.update(data)
    if not isinstance(merged.get("history"), list):
        merged["history"] = []
    return merged


def save_stats(stats):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATS_FILE.write_text(json.dumps(stats, indent=2), encoding="utf-8")


def update_stats(result):
    stats = load_stats()
    stats["runs"] += 1
    stats["prompt_tokens_saved"] += int(result["prompt_tokens_saved"])
    stats["output_tokens_saved"] += int(result["output_tokens_saved"])
    stats["gross_saved_usd"] += float(result["gross_saved_usd"])
    stats["optimizer_cost_usd"] += float(result["optimizer_cost_usd"])
    stats["net_saved_usd"] += float(result["net_saved_usd"])
    stats["best_single_save_usd"] = max(
        float(stats.get("best_single_save_usd", 0.0)), float(result["net_saved_usd"])
    )
    history_item = {
        "ts": int(time.time()),
        "target_model": result["target_model"],
        "mode": result["mode"],
        "prompt_tokens_saved": result["prompt_tokens_saved"],
        "output_tokens_saved": result["output_tokens_saved"],
        "net_saved_usd": result["net_saved_usd"],
        "risk": result["risk"],
    }
    stats["history"] = [history_item] + stats.get("history", [])[:19]
    save_stats(stats)
    return stats


def update_validation_stats(validation_cost):
    stats = load_stats()
    stats["validation_runs"] = int(stats.get("validation_runs", 0)) + 1
    stats["validation_cost_usd"] = float(stats.get("validation_cost_usd", 0.0)) + float(
        validation_cost
    )
    stats["net_saved_usd"] = float(stats.get("net_saved_usd", 0.0)) - float(validation_cost)
    save_stats(stats)
    return stats


def build_cost_summary(
    target_model,
    mode,
    original_prompt,
    optimized_prompt,
    expected_output,
    suggested_output,
    optimizer_cost,
    risk,
    source_risk,
    validation_cost=0.0,
):
    original_input_tokens = estimate_tokens(original_prompt, target_model)
    optimized_input_tokens = estimate_tokens(optimized_prompt, target_model)
    prompt_saved = max(0, original_input_tokens - optimized_input_tokens)
    output_saved = max(0, expected_output - suggested_output)
    original_target_cost = cost_for(target_model, original_input_tokens, expected_output)
    optimized_target_cost = cost_for(target_model, optimized_input_tokens, suggested_output)
    gross_saved = original_target_cost - optimized_target_cost
    net_saved = gross_saved - float(optimizer_cost) - float(validation_cost)
    return {
        "target_model": target_model["id"],
        "target_provider": target_model["provider"],
        "mode": mode,
        "original_input_tokens": original_input_tokens,
        "optimized_input_tokens": optimized_input_tokens,
        "prompt_tokens_saved": prompt_saved,
        "expected_output_tokens": expected_output,
        "suggested_output_tokens": suggested_output,
        "output_tokens_saved": output_saved,
        "original_target_cost_usd": original_target_cost,
        "optimized_target_cost_usd": optimized_target_cost,
        "gross_saved_usd": gross_saved,
        "optimizer_cost_usd": optimizer_cost,
        "validation_cost_usd": validation_cost,
        "net_saved_usd": net_saved,
        "risk": risk,
        "source_risk": source_risk,
    }


def update_repair_stats(previous_summary, repaired_summary, repair_cost):
    stats = load_stats()
    stats["repair_runs"] = int(stats.get("repair_runs", 0)) + 1
    stats["repair_cost_usd"] = float(stats.get("repair_cost_usd", 0.0)) + float(repair_cost)
    stats["optimizer_cost_usd"] = float(stats.get("optimizer_cost_usd", 0.0)) + float(
        repair_cost
    )
    stats["prompt_tokens_saved"] = int(stats.get("prompt_tokens_saved", 0)) + (
        int(repaired_summary["prompt_tokens_saved"])
        - int(previous_summary.get("prompt_tokens_saved", 0) or 0)
    )
    stats["output_tokens_saved"] = int(stats.get("output_tokens_saved", 0)) + (
        int(repaired_summary["output_tokens_saved"])
        - int(previous_summary.get("output_tokens_saved", 0) or 0)
    )
    stats["gross_saved_usd"] = float(stats.get("gross_saved_usd", 0.0)) + (
        float(repaired_summary["gross_saved_usd"])
        - float(previous_summary.get("gross_saved_usd", 0.0) or 0.0)
    )
    stats["net_saved_usd"] = float(stats.get("net_saved_usd", 0.0)) + (
        float(repaired_summary["gross_saved_usd"])
        - float(previous_summary.get("gross_saved_usd", 0.0) or 0.0)
        - float(repair_cost)
    )
    save_stats(stats)
    return stats


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"[EcoPrompt] {self.address_string()} - {fmt % args}")

    def translate_path(self, path):
        parsed = urllib.parse.urlparse(path)
        request_path = parsed.path
        if request_path == "/":
            request_path = "/index.html"
        return str(STATIC_DIR / request_path.lstrip("/"))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/models":
            return json_response(self, {"catalog": MODEL_CATALOG, "modes": MODE_CONFIG})
        if parsed.path == "/api/stats":
            return json_response(self, load_stats())
        return super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        try:
            if parsed.path == "/api/estimate":
                return self.handle_estimate()
            if parsed.path == "/api/optimize":
                return self.handle_optimize()
            if parsed.path == "/api/validate":
                return self.handle_validate()
            if parsed.path == "/api/fix":
                return self.handle_fix()
            if parsed.path == "/api/reset-stats":
                save_stats(dict(DEFAULT_STATS))
                return json_response(self, load_stats())
            json_response(self, {"error": "Not found"}, status=404)
        except Exception as exc:
            json_response(self, {"error": str(exc)}, status=500)

    def handle_estimate(self):
        body = read_json(self)
        target_model = get_model(body.get("target_model_id"), body.get("custom_model"))
        prompt = body.get("prompt", "")
        expected_output = int(body.get("expected_output_tokens") or 600)
        prompt_tokens = estimate_tokens(prompt, target_model)
        risk_profile = detect_prompt_risks(prompt, prompt_tokens)
        cost = cost_for(target_model, prompt_tokens, expected_output)
        return json_response(
            self,
            {
                "target_model": target_model,
                "prompt_tokens": prompt_tokens,
                "expected_output_tokens": expected_output,
                "estimated_cost_usd": cost,
                "risk_profile": risk_profile,
            },
        )

    def handle_optimize(self):
        body = read_json(self)
        prompt = body.get("prompt", "").strip()
        if not prompt:
            return json_response(self, {"error": "Prompt is required"}, status=400)

        requested_mode = body.get("mode", "balanced")
        mode = requested_mode if requested_mode in MODE_CONFIG else "balanced"
        target_model = get_model(body.get("target_model_id"), body.get("custom_model"))
        expected_output = int(body.get("expected_output_tokens") or 600)
        original_input_tokens = estimate_tokens(prompt, target_model)
        risk_profile = detect_prompt_risks(prompt, original_input_tokens)
        mode_adjusted = False
        if risk_profile["level"] == "High" and mode == "aggressive":
            mode = "balanced"
            mode_adjusted = True
        suggested_output = output_budget(mode, expected_output)
        task = build_optimizer_payload(
            prompt,
            mode,
            target_model,
            expected_output,
            suggested_output,
            risk_profile,
        )

        optimizer_model_id = default_optimizer_model()
        ai_payload, raw_usage = call_openai(optimizer_model_id, task)
        result = normalize_ai_result(ai_payload, target_model, mode, suggested_output)
        provider_status = "openai"
        provider_error = None

        optimized_prompt = result["optimized_prompt"]
        optimizer_model = get_model(optimizer_model_id)
        optimizer_cost = cost_for(
            optimizer_model,
            int(raw_usage.get("input_tokens", 0) or 0),
            int(raw_usage.get("output_tokens", 0) or 0),
        )

        summary = build_cost_summary(
            target_model,
            mode,
            prompt,
            optimized_prompt,
            expected_output,
            suggested_output,
            optimizer_cost,
            result["risk"],
            risk_profile["level"],
        )
        stats = update_stats(summary)
        return json_response(
            self,
            {
                "optimized_prompt": optimized_prompt,
                "output_instruction": result["output_instruction"],
                "risk": result["risk"],
                "confidence": result["confidence"],
                "notes": result["notes"],
                "provider_status": provider_status,
                "provider_error": provider_error,
                "optimizer_usage": raw_usage,
                "summary": summary,
                "stats": stats,
                "risk_profile": risk_profile,
                "mode_adjusted": mode_adjusted,
                "requested_mode": requested_mode,
            },
        )

    def handle_validate(self):
        body = read_json(self)
        original_prompt = body.get("original_prompt", "").strip()
        optimized_prompt = body.get("optimized_prompt", "").strip()
        if not original_prompt or not optimized_prompt:
            return json_response(
                self,
                {"error": "Original and optimized prompts are required"},
                status=400,
            )

        target_model = get_model(body.get("target_model_id"), body.get("custom_model"))
        task = {
            "target_model": {
                "provider": target_model["provider"],
                "id": target_model["id"],
                "name": target_model["name"],
                "tone": target_model.get("tone", ""),
            },
            "original_prompt": original_prompt,
            "optimized_prompt": optimized_prompt,
            "output_instruction": body.get("output_instruction", ""),
        }
        model_id = default_optimizer_model()
        ai_payload, raw_usage = call_openai_validation(model_id, task)
        validation = normalize_validation_result(ai_payload)
        validation_cost = cost_for(
            get_model(model_id),
            int(raw_usage.get("input_tokens", 0) or 0),
            int(raw_usage.get("output_tokens", 0) or 0),
        )
        stats = update_validation_stats(validation_cost)
        gate = safety_gate(validation)
        return json_response(
            self,
            {
                "validation": validation,
                "safety_gate": gate,
                "validation_cost_usd": validation_cost,
                "validation_usage": raw_usage,
                "stats": stats,
            },
        )

    def handle_fix(self):
        body = read_json(self)
        original_prompt = body.get("original_prompt", "").strip()
        optimized_prompt = body.get("optimized_prompt", "").strip()
        if not original_prompt or not optimized_prompt:
            return json_response(
                self,
                {"error": "Original and optimized prompts are required"},
                status=400,
            )

        mode = body.get("mode", "balanced")
        if mode not in MODE_CONFIG:
            mode = "balanced"
        target_model = get_model(body.get("target_model_id"), body.get("custom_model"))
        expected_output = int(body.get("expected_output_tokens") or 600)
        suggested_output = int(
            body.get("suggested_output_tokens") or output_budget(mode, expected_output)
        )
        risk_profile = detect_prompt_risks(original_prompt, estimate_tokens(original_prompt, target_model))
        previous_summary = body.get("previous_summary") or {}
        prior_optimizer_cost = float(previous_summary.get("optimizer_cost_usd", 0.0) or 0.0)
        validation_cost = float(body.get("validation_cost_usd", 0.0) or 0.0)

        task = {
            "target_model": {
                "provider": target_model["provider"],
                "id": target_model["id"],
                "name": target_model["name"],
                "tone": target_model.get("tone", ""),
            },
            "provider_guidance": provider_guidance(target_model),
            "risk_profile": risk_profile,
            "mode": mode,
            "expected_output_tokens_before": expected_output,
            "suggested_max_output_tokens": suggested_output,
            "original_prompt": original_prompt,
            "optimized_prompt": optimized_prompt,
            "output_instruction": body.get("output_instruction", ""),
            "validation": body.get("validation") or {},
            "safety_gate": body.get("safety_gate") or {},
        }
        model_id = default_optimizer_model()
        ai_payload, raw_usage = call_openai_fix(model_id, task)
        result = normalize_ai_result(ai_payload, target_model, mode, suggested_output)
        repair_cost = cost_for(
            get_model(model_id),
            int(raw_usage.get("input_tokens", 0) or 0),
            int(raw_usage.get("output_tokens", 0) or 0),
        )
        summary = build_cost_summary(
            target_model,
            mode,
            original_prompt,
            result["optimized_prompt"],
            expected_output,
            suggested_output,
            prior_optimizer_cost + repair_cost,
            result["risk"],
            risk_profile["level"],
            validation_cost,
        )
        stats = update_repair_stats(previous_summary, summary, repair_cost)
        return json_response(
            self,
            {
                "optimized_prompt": result["optimized_prompt"],
                "output_instruction": result["output_instruction"],
                "risk": result["risk"],
                "confidence": result["confidence"],
                "notes": result["notes"],
                "repair_cost_usd": repair_cost,
                "repair_usage": raw_usage,
                "summary": summary,
                "stats": stats,
                "risk_profile": risk_profile,
            },
        )


def default_optimizer_model():
    return "gpt-5.5"


def main():
    load_dotenv(ROOT / ".env")
    port = int(os.environ.get("PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"EcoPrompt running at http://127.0.0.1:{port}")
    if os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY detected. Provider-backed optimization is enabled.")
    else:
        print("OPENAI_API_KEY not set. OpenAI optimization requests will fail.")
    server.serve_forever()


if __name__ == "__main__":
    main()
