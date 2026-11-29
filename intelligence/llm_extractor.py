"""Structured contact & impressum extractor via LiteLLM OpenAI-compatible proxy.

Works with http://127.0.0.1:4000/v1 (Groq -> Gemini -> OpenRouter :free -> llama.cpp CPU).
Falls back to deterministic regex extraction when no LLM endpoint is reachable.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any, Dict, List

DEFAULT_BASE_URL = os.environ.get("LITELLM_BASE_URL", "http://127.0.0.1:4000/v1")
DEFAULT_API_KEY = os.environ.get("LITELLM_API_KEY", "sk-lazora-ampos-local")
DEFAULT_MODEL = os.environ.get("LITELLM_MODEL", "ampos-free")

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_PATTERN = re.compile(r"(?:\+49|\+43|\+41|0)[0-9\s/\-]{6,18}[0-9]")


def regex_fallback_extract(text: str) -> Dict[str, Any]:
    emails = list(dict.fromkeys(e.lower() for e in EMAIL_PATTERN.findall(text or "")))
    phones = list(dict.fromkeys(re.sub(r"\s+", " ", p.strip()) for p in PHONE_PATTERN.findall(text or "")))
    return {
        "company_name": "",
        "contact_person": "",
        "emails": emails[:10],
        "phones": phones[:5],
        "partnership_hints": [],
        "source": "regex_fallback",
    }


def extract_structured_contacts(
    page_text: str,
    base_url: str = DEFAULT_BASE_URL,
    api_key: str = DEFAULT_API_KEY,
    model: str = DEFAULT_MODEL,
    timeout: float = 25.0,
) -> Dict[str, Any]:
    snippet = (page_text or "")[:6000]
    if not snippet.strip():
        return regex_fallback_extract("")

    prompt = (
        "Extract business contact details from the following webpage/impressum text. "
        "Return ONLY valid JSON with keys: company_name (string), contact_person (string), "
        "emails (list of strings), phones (list of strings), partnership_hints (list of strings).\n\n"
        f"TEXT:\n{snippet}"
    )
    payload = json.dumps({
        "model": model,
        "temperature": 0.1,
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"].strip()
        m = re.search(r"\{.*\}", content, re.S)
        parsed = json.loads(m.group(0) if m else content)
        parsed.setdefault("emails", [])
        parsed.setdefault("phones", [])
        parsed.setdefault("partnership_hints", [])
        parsed["source"] = f"litellm:{model}"
        return parsed
    except Exception:
        return regex_fallback_extract(snippet)
