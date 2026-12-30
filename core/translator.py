"""Translation providers with a no-key default that works on mainland networks."""

from __future__ import annotations

import html
import json
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlparse

import requests

from core.database import polish_provider_is_explicit
from core.offline_dict import OfflineDictionary
from core.textutil import classify_text, detect_language, target_for

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

POLISH_STYLES: dict[str, tuple[str, str, str]] = {
    "fluent": (
        "自然流畅",
        "修正语法与拗口之处，使语序自然顺畅、表达地道，保留全部原意与专有名词。",
        "natural, smooth, and idiomatic English while fixing grammar and awkward phrasing",
    ),
    "academic": (
        "学术书面",
        "采用严谨客观的学术论文书面语风格，提升措辞准确度与逻辑衔接，避免口语词；不要擅自展开原有英文缩写或术语。",
        "formal, rigorous, scholarly academic English for a peer-reviewed paper without contractions",
    ),
    "concise": (
        "精简干练",
        "大刀阔斧删去冗余修饰和重复表达，用更短更紧凑的句式完整传达原意。",
        "noticeably shorter, tighter, and more concise English that eliminates filler words and wordiness",
    ),
    "formal": (
        "正式得体",
        "采用得体、专业、礼貌的正式书面商务表达，适合工作邮件、汇报与正式沟通。",
        "polite, authoritative, and professional business English suitable for formal reports or emails",
    ),
}

CLOUD_API_FORMATS: dict[str, str] = {
    "openai": "OpenAI 兼容格式 (/chat/completions)",
    "anthropic": "Anthropic Claude 格式 (/v1/messages)",
    "gemini": "Google Gemini 原生格式 (:generateContent)",
}

CLOUD_API_PRESETS: dict[str, tuple[str, str, str, str]] = {
    "deepseek": ("DeepSeek", "openai", "https://api.deepseek.com/v1", "deepseek-chat"),
    "qwen": ("通义千问 DashScope", "openai", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "glm": ("智谱 GLM", "openai", "https://open.bigmodel.cn/api/paas/v4", "glm-4-flash"),
    "moonshot": ("Kimi (Moonshot)", "openai", "https://api.moonshot.cn/v1", "moonshot-v1-8k"),
    "siliconflow": ("SiliconFlow 硅基流动", "openai", "https://api.siliconflow.cn/v1", "Qwen/Qwen2.5-7B-Instruct"),
    "openai": ("OpenAI", "openai", "https://api.openai.com/v1", "gpt-4o-mini"),
    "anthropic": ("Anthropic Claude", "anthropic", "https://api.anthropic.com", "claude-sonnet-4-20250514"),
    "gemini": ("Google Gemini", "gemini", "https://generativelanguage.googleapis.com/v1beta", "gemini-2.5-flash"),
    "custom": ("自定义云端接口", "openai", "", ""),
}

POLISH_DOMAIN_PRESETS: dict[str, tuple[str, str]] = {
    "": ("默认（不附加额外领域指令）", ""),
    "ieee_abstract": (
        "学术论文 / 摘要（严谨术语，客观表述）",
        "Use crisp, objective academic phrasing appropriate for peer-reviewed papers; preserve technical terms exactly.",
    ),
    "rebuttal": (
        "审稿意见回复（礼貌有据，客观回应）",
        "Adopt a respectful, constructive, evidence-oriented tone suitable for responding to peer reviewers.",
    ),
    "email": (
        "正式学术/工作邮件（清晰得体）",
        "Keep the wording polite, concise, and natural for professional email communication.",
    ),
}

_PROTECTED_SPAN_RE = re.compile(
    r"\$\$[\s\S]+?\$\$"
    r"|\$[^$\n]+?\$"
    r"|\\(?:cite|citep|citet|ref|eqref|autoref|label|url)\{[^}]+\}"
    r"|`[^`\n]+`"
    r"|https?://[^\s<>)\]]+"
    r"|\[[0-9,\s\-–]+\]"
)


def _mask_protected_spans(text: str) -> tuple[str, list[str]]:
    """Replace LaTeX formulas, citations, inline code, and URLs with invariant tokens."""
    spans: list[str] = []

    def _sub(match: re.Match[str]) -> str:
        idx = len(spans)
        spans.append(match.group(0))
        return f"[KEEP{idx}]"

    masked = _PROTECTED_SPAN_RE.sub(_sub, text)
    return masked, spans


def _unmask_protected_spans(text: str, spans: list[str]) -> str:
    if not spans:
        return text
    out = text
    for idx, original in enumerate(spans):
        token = f"[KEEP{idx}]"
        if token in out:
            out = out.replace(token, original)
        else:
            out = re.sub(rf"\[\s*KEEP\s*{idx}\s*\]", lambda _m, v=original: v, out, flags=re.I)
    return out


def is_local_endpoint(url: str) -> bool:
    """Return True if *url* points to a loopback host."""
    try:
        host = (urlparse((url or "").strip()).hostname or "").lower()
    except Exception:
        return False
    return host in {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


def _clean_llm_output(content: Any) -> str:
    if isinstance(content, list):
        content = "".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict)
        )
    text = str(content or "")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<\|thought\|>.*?<\|thought\|>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = text.strip()
    if len(text) >= 2 and (
        (text[0] == '"' and text[-1] == '"')
        or (text[0] == "“" and text[-1] == "”")
    ):
        text = text[1:-1].strip()
    return text


class TranslationError(RuntimeError):
    """A translation failure with a message suitable for the UI."""

    def __init__(self, message: str, *, detail: str = ""):
        super().__init__(message)
        self.message = message
        self.detail = detail


@dataclass(slots=True)
class TranslationResult:
    source: str
    translation: str
    provider: str
    source_lang: str
    target_lang: str
    kind: str
    phonetic: str = ""
    note: str = ""
    alternatives: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PolishResult:
    source: str
    polished: str
    style: str
    style_label: str
    provider: str
    language: str


class Translator:
    """Resolve translations and text polishing using the configured providers."""

    def __init__(self, db):
        self.db = db
        self._cache: dict[tuple[str, str, str, str], TranslationResult] = {}
        self._cache_order: list[tuple[str, str, str, str]] = []
        self._polish_cache: dict[tuple[str, str, str], PolishResult] = {}
        self._polish_order: list[tuple[str, str, str]] = []
        self._active_responses: dict[int, requests.Response] = {}
        self._lock = threading.RLock()
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.offline = OfflineDictionary()

    # ------------------------------------------------------------------ public
    def clear_polish_cache(self) -> None:
        """Release cached polish variants (called when the popup closes)."""
        with self._lock:
            self._polish_cache.clear()
            self._polish_order.clear()

    def abort_request(self, cancel_event: threading.Event | None) -> None:
        """Mark *cancel_event* set and close any active HTTP stream bound to it."""
        if cancel_event is None:
            return
        cancel_event.set()
        with self._lock:
            resp = self._active_responses.pop(id(cancel_event), None)
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass

    def _register_response(
        self, cancel_event: threading.Event | None, response: requests.Response
    ) -> None:
        if cancel_event is None:
            return
        with self._lock:
            self._active_responses[id(cancel_event)] = response
        if cancel_event.is_set():
            self.abort_request(cancel_event)

    def _unregister_response(
        self, cancel_event: threading.Event | None, response: requests.Response
    ) -> None:
        if cancel_event is None:
            return
        with self._lock:
            if self._active_responses.get(id(cancel_event)) is response:
                self._active_responses.pop(id(cancel_event), None)

    def translate(self, text: str) -> TranslationResult:
        text = (text or "").strip()
        if not text:
            raise TranslationError("没有可翻译的文字")
        provider = self.db.get_setting("provider", "mymemory")
        target = self.db.get_setting("target_lang", "zh-CN") or "zh-CN"
        source_lang = detect_language(text)
        target_lang = target_for(source_lang, target)
        provider_sig = provider
        if provider == "local":
            provider_sig = (
                f"local:{self.db.get_setting('local_base_url', '')}:"
                f"{self.db.get_setting('local_model', '')}"
            )
        elif provider == "openai":
            provider_sig = (
                f"openai:{self.db.get_setting('openai_format', 'openai')}:"
                f"{self.db.get_setting('openai_base_url', '')}:"
                f"{self.db.get_setting('openai_model', '')}"
            )
        elif provider == "mymemory":
            provider_sig = (
                f"mymemory:{int(self.db.get_bool('offline_dict', True))}:"
                f"{self.db.get_setting('offline_dict_path', '')}"
            )
        cache_key = (provider_sig, text, source_lang, target_lang)
        with self._lock:
            hit = self._cache.get(cache_key)
        if hit is not None:
            return hit

        try:
            if provider == "local":
                result = self._local(text, source_lang, target_lang)
            elif provider == "openai":
                result = self._openai(text, source_lang, target_lang)
            elif provider == "deepl":
                result = self._deepl(text, source_lang, target_lang)
            elif provider == "google":
                result = self._google(text, source_lang, target_lang)
            else:
                result = self._free_default(text, source_lang, target_lang)
        except TranslationError:
            raise
        except requests.Timeout as exc:
            raise TranslationError("翻译服务响应超时，请稍后重试", detail=str(exc)) from exc
        except requests.RequestException as exc:
            raise TranslationError("网络连接失败，请检查服务地址或网络后重试", detail=str(exc)) from exc
        except Exception as exc:  # defensive: provider parsers should never crash the UI
            raise TranslationError("翻译服务暂时不可用，请稍后重试", detail=repr(exc)) from exc

        if not result.translation.strip():
            raise TranslationError("翻译服务没有返回内容，请换一种服务试试")
        with self._lock:
            self._cache[cache_key] = result
            self._cache_order.append(cache_key)
            while len(self._cache_order) > 250:
                old = self._cache_order.pop(0)
                self._cache.pop(old, None)
        return result

    def test(self, sample: str = "Reading changes the way we see the world.") -> TranslationResult:
        return self.translate(sample)

    def test_translation(
        self,
        *,
        base_url: str,
        api_key: str = "",
        model: str = "",
        api_format: str = "openai",
        is_local: bool = False,
        sample: str = "Reading changes the way we see the world.",
    ) -> TranslationResult:
        """Test an explicitly supplied LLM endpoint without reading provider settings or cache."""
        text = (sample or "").strip()
        if not text:
            raise TranslationError("没有可翻译的文字")
        source_lang = detect_language(text)
        target = self.db.get_setting("target_lang", "zh-CN") or "zh-CN"
        target_lang = target_for(source_lang, target)
        try:
            result = self._llm_translate(
                text,
                source_lang,
                target_lang,
                base_url=base_url,
                api_key=api_key,
                model=model,
                api_format=api_format,
                is_local=is_local,
            )
        except TranslationError:
            raise
        except requests.Timeout as exc:
            raise TranslationError("翻译服务响应超时，请稍后重试", detail=str(exc)) from exc
        except requests.RequestException as exc:
            raise TranslationError("网络连接失败，请检查服务地址或网络后重试", detail=str(exc)) from exc
        except Exception as exc:  # defensive: provider parsers should never crash the UI
            raise TranslationError("翻译服务暂时不可用，请稍后重试", detail=repr(exc)) from exc
        if not result.translation.strip():
            raise TranslationError("翻译服务没有返回内容，请换一种服务试试")
        return result

    def test_polish(
        self,
        *,
        base_url: str,
        api_key: str = "",
        model: str = "",
        api_format: str = "openai",
        is_local: bool = False,
        style: str | None = None,
        sample: str = "Hence, this draft shows our method works cleanly.",
    ) -> PolishResult:
        """Test polish on an explicitly supplied LLM endpoint, bypassing the polish cache."""
        text = (sample or "").strip()
        if not text:
            raise TranslationError("没有可润色的文字")
        style_key = self._normalize_polish_style(style)
        return self._polish_with_config(
            text,
            style_key,
            base_url=base_url,
            api_key=api_key,
            model=model,
            is_local=is_local,
            api_format=api_format,
            protect_markup=self.db.get_bool("polish_protect_markup", True),
            custom_prompt=self.db.get_setting("polish_custom_prompt", "").strip(),
            cache_key=None,
            on_chunk=None,
            cancel_event=None,
        )

    def _normalize_polish_style(self, style: str | None) -> str:
        style_key = style if style in POLISH_STYLES else self.db.get_setting("polish_style", "fluent")
        if style_key not in POLISH_STYLES:
            style_key = "fluent"
        return style_key

    def list_local_models(self, base_url: str | None = None, api_key: str | None = None) -> list[str]:
        """Query an OpenAI-compatible ``/models`` endpoint and return available model IDs."""
        url = (base_url if base_url is not None else self.db.get_setting("local_base_url", "http://127.0.0.1:8081/v1")).strip()
        key = (api_key if api_key is not None else self.db.get_setting("local_api_key", "")).strip()
        if not url:
            return []
        endpoint = url.rstrip("/")
        if endpoint.endswith("/chat/completions"):
            endpoint = endpoint[: -len("/chat/completions")]
        models_url = endpoint + "/models"
        headers: dict[str, str] = {}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        proxies = {"http": None, "https": None} if is_local_endpoint(models_url) else None
        response = self.session.get(models_url, headers=headers, proxies=proxies, timeout=4)
        if response.status_code >= 400:
            raise TranslationError(f"本地模型接口返回 {response.status_code}", detail=self._api_error(response))
        payload = response.json()
        models: list[str] = []
        for item in payload.get("data") or []:
            if isinstance(item, dict) and item.get("id"):
                models.append(str(item["id"]))
        if not models:
            for item in payload.get("models") or []:
                if isinstance(item, dict) and (item.get("model") or item.get("name")):
                    models.append(str(item.get("model") or item.get("name")))
        return models

    @staticmethod
    def _cloud_llm_ready(base_url: str, api_key: str, model: str) -> bool:
        """Whether the cloud endpoint has enough configuration to be preferred."""
        return bool(base_url and model and (api_key or is_local_endpoint(base_url)))

    def _polish_provider_source(self) -> str:
        """Return auto/local/cloud, treating legacy implicit values as auto.

        Only values the user explicitly pinned (recorded by
        ``polish_provider_explicit``) override auto-follow.  Old databases that
        stored the historical local default without that marker behave as auto
        so switching the translation source keeps polish in sync.
        """
        raw = (self.db.get_setting("polish_provider", "auto") or "auto").strip().lower()
        if raw not in {"auto", "local", "cloud"}:
            return "auto"
        if raw in {"local", "cloud"} and not polish_provider_is_explicit(self.db, raw):
            return "auto"
        return raw

    def _choose_polish_route(
        self,
        *,
        provider: str,
        local_url: str,
        openai_url: str,
        openai_key: str,
        openai_model: str,
    ) -> str:
        """Resolve the effective polish route: explicit choice first, then intuitive auto."""
        polish_source = self._polish_provider_source()
        if polish_source == "cloud":
            return "cloud"
        if polish_source == "local":
            return "local"
        # Auto follows whichever LLM the user is actively using for translation.
        if provider == "openai":
            return "cloud"
        if provider == "local":
            return "local"
        if local_url and not self._cloud_llm_ready(openai_url, openai_key, openai_model):
            return "local"
        if self._cloud_llm_ready(openai_url, openai_key, openai_model):
            return "cloud"
        return "local"

    def _cloud_target(self) -> tuple[str, str, str, bool, str]:
        api_format = (self.db.get_setting("openai_format", "openai") or "openai").strip().lower()
        if api_format not in CLOUD_API_FORMATS:
            api_format = "openai"
        url = self.db.get_setting("openai_base_url", "https://api.deepseek.com/v1").strip()
        key = self.db.get_setting("openai_api_key", "").strip()
        model = self.db.get_setting("openai_model", "deepseek-chat").strip()
        return url, key, model, is_local_endpoint(url), api_format

    def _local_target(self) -> tuple[str, str, str, bool, str]:
        url = self.db.get_setting("local_base_url", "http://127.0.0.1:8081/v1").strip()
        key = self.db.get_setting("local_api_key", "").strip()
        model = self.db.get_setting("local_model", "ggml-org/gemma-4-E2B-it-GGUF:Q4_0").strip()
        return url, key, model, True, "openai"

    def _resolve_llm_target(self, task: str = "polish") -> tuple[str, str, str, bool, str]:
        """Return ``(base_url, api_key, model, is_local, api_format)`` for *task*."""
        provider = self.db.get_setting("provider", "mymemory")
        local_url = self.db.get_setting("local_base_url", "http://127.0.0.1:8081/v1").strip()
        openai_url = self.db.get_setting("openai_base_url", "https://api.deepseek.com/v1").strip()
        openai_key = self.db.get_setting("openai_api_key", "").strip()
        openai_model = self.db.get_setting("openai_model", "deepseek-chat").strip()

        if task == "translate":
            if provider == "openai":
                return self._cloud_target()
            return self._local_target()

        route = self._choose_polish_route(
            provider=provider,
            local_url=local_url,
            openai_url=openai_url,
            openai_key=openai_key,
            openai_model=openai_model,
        )
        if route == "cloud":
            return self._cloud_target()
        return self._local_target()

    def get_polish_target_info(self) -> dict[str, object]:
        """Describe the configured and effective polish target for UI and error hints."""
        provider = self.db.get_setting("provider", "mymemory")
        local_url = self.db.get_setting("local_base_url", "http://127.0.0.1:8081/v1").strip()
        openai_url = self.db.get_setting("openai_base_url", "https://api.deepseek.com/v1").strip()
        openai_key = self.db.get_setting("openai_api_key", "").strip()
        openai_model = self.db.get_setting("openai_model", "deepseek-chat").strip()
        source = self._polish_provider_source()
        effective = self._choose_polish_route(
            provider=provider,
            local_url=local_url,
            openai_url=openai_url,
            openai_key=openai_key,
            openai_model=openai_model,
        )
        if effective == "cloud":
            base_url, _, model, is_local, api_format = self._cloud_target()
        else:
            base_url, _, model, is_local, api_format = self._local_target()
        return {
            "source": source,
            "effective": effective,
            "base_url": base_url,
            "model": model,
            "is_local": is_local,
            "api_format": api_format,
        }

    def _resolve_llm_config(self) -> tuple[str, str, str, bool]:
        """Return ``(base_url, api_key, model, is_local)`` for LLM-powered tasks."""
        base_url, api_key, model, is_local, _ = self._resolve_llm_target("polish")
        return base_url, api_key, model, is_local

    def _polish_signature(self) -> tuple[str, bool, str]:
        base_url, _, model, _, api_format = self._resolve_llm_target("polish")
        protect = self.db.get_bool("polish_protect_markup", True)
        custom = self.db.get_setting("polish_custom_prompt", "").strip()
        return f"{api_format}:{base_url}:{model}:{int(protect)}:{custom}", protect, custom

    def get_cached_polish(self, text: str, style: str | None = None) -> PolishResult | None:
        """Return a cached PolishResult immediately if already computed."""
        cleaned = (text or "").strip()
        if not cleaned:
            return None
        style_key = style if style in POLISH_STYLES else self.db.get_setting("polish_style", "fluent")
        if style_key not in POLISH_STYLES:
            style_key = "fluent"
        sig, _, _ = self._polish_signature()
        cache_key = (sig, style_key, cleaned)
        with self._lock:
            return self._polish_cache.get(cache_key)

    @staticmethod
    def _polish_prompts(
        text: str,
        style_key: str,
        language: str,
        *,
        protect_markup: bool = True,
        custom_prompt: str = "",
    ) -> tuple[str, str, bool]:
        style_label, style_desc_zh, style_desc_en = POLISH_STYLES[style_key]
        is_cjk_source = language in {"zh-CN", "zh", "ja", "ko"}
        custom_note = (custom_prompt or "").strip()
        if is_cjk_source:
            parts = [
                f"你是一名专业的中文写作润色编辑。请按「{style_label}」风格润色用户提供的中文文本：{style_desc_zh}",
                "严格要求：必须继续使用中文输出，不要翻译成外文；保持原意不变；只输出润色后的最终正文，不要解释、不要加前缀或引号。",
            ]
            if protect_markup:
                parts.append("保留原文中的 [KEEP0] 等占位标记、公式（$...$）、引用（\\cite{...} / [1]）、行内代码与网址原样不动。")
            if custom_note:
                parts.append(f"附加要求：{custom_note}")
            return "".join(parts), text, True
        parts_en = [
            "You are a native English writing editor. ",
            "Rewrite and polish the user's English text in the SAME language (strictly English, NEVER translate to Chinese). ",
            "Keep acronyms, abbreviations (e.g. DT), and technical terms verbatim without expanding them. ",
            "Output ONLY the polished English text itself — no explanations, no labels, no surrounding quotes. ",
            f"Target tone: {style_desc_en}.",
        ]
        if protect_markup:
            parts_en.append(
                " Preserve placeholder tokens like [KEEP0], LaTeX math ($...$), citations (\\cite{...}, [1]), code, and URLs completely untouched."
            )
        if custom_note:
            parts_en.append(f" Extra requirement: {custom_note}")
        return "".join(parts_en), f"Polish this English text (respond only in English):\n\n{text}", False

    def polish(
        self,
        text: str,
        style: str | None = None,
        *,
        on_chunk: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> PolishResult:
        """Polish selected text while keeping its original language (with optional streaming)."""
        text = (text or "").strip()
        if not text:
            raise TranslationError("没有可润色的文字")
        style_key = self._normalize_polish_style(style)
        base_url, api_key, model, is_local, api_format = self._resolve_llm_target("polish")
        sig, protect_markup, custom_prompt = self._polish_signature()
        return self._polish_with_config(
            text,
            style_key,
            base_url=base_url,
            api_key=api_key,
            model=model,
            is_local=is_local,
            api_format=api_format,
            protect_markup=protect_markup,
            custom_prompt=custom_prompt,
            cache_key=(sig, style_key, text),
            on_chunk=on_chunk,
            cancel_event=cancel_event,
        )

    def _polish_with_config(
        self,
        text: str,
        style_key: str,
        *,
        base_url: str,
        api_key: str,
        model: str,
        is_local: bool,
        api_format: str,
        protect_markup: bool,
        custom_prompt: str,
        cache_key: tuple[str, str, str] | None,
        on_chunk: Callable[[str], None] | None,
        cancel_event: threading.Event | None,
    ) -> PolishResult:
        style_label, _, style_desc_en = POLISH_STYLES[style_key]
        language = detect_language(text)
        if cache_key is not None:
            with self._lock:
                hit = self._polish_cache.get(cache_key)
            if hit is not None:
                if on_chunk is not None:
                    on_chunk(hit.polished)
                return hit

        masked_text, protected_spans = (
            _mask_protected_spans(text) if protect_markup else (text, [])
        )
        system, user_prompt, is_cjk_source = self._polish_prompts(
            masked_text,
            style_key,
            language,
            protect_markup=protect_markup,
            custom_prompt=custom_prompt,
        )
        wrapped_chunk = (
            (lambda partial: on_chunk(_unmask_protected_spans(partial, protected_spans)))
            if on_chunk is not None
            else None
        )

        try:
            polished, used_model = self._run_polish_completion(
                base_url=base_url,
                api_key=api_key,
                model=model,
                api_format=api_format,
                system_prompt=system,
                user_text=user_prompt,
                is_local=is_local,
                is_cjk_source=is_cjk_source,
                on_chunk=wrapped_chunk,
                cancel_event=cancel_event,
            )
            if cancel_event is not None and cancel_event.is_set():
                raise TranslationError("已取消本次润色", detail="cancelled")
            # Guard against small local LLMs accidentally translating English input into Chinese.
            if not is_cjk_source:
                cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", polished))
                latin_chars = len(re.findall(r"[A-Za-z]", polished))
                if cjk_chars > max(4, latin_chars):
                    retry_system = (
                        "STRICT ENGLISH REWRITE TASK. You must respond ONLY in English words. "
                        "Do NOT translate into Chinese. Improve the English wording into a "
                        f"{style_desc_en} style and output only the revised English text."
                    )
                    if protect_markup:
                        retry_system += " Preserve tokens like [KEEP0] untouched."
                    polished_retry, used_model = self._run_polish_completion(
                        base_url=base_url,
                        api_key=api_key,
                        model=model,
                        api_format=api_format,
                        system_prompt=retry_system,
                        user_text=masked_text,
                        is_local=is_local,
                        is_cjk_source=False,
                        on_chunk=wrapped_chunk,
                        cancel_event=cancel_event,
                    )
                    if len(re.findall(r"[A-Za-z]", polished_retry)) >= len(
                        re.findall(r"[\u4e00-\u9fff]", polished_retry)
                    ):
                        polished = polished_retry
        except TranslationError:
            raise
        except requests.Timeout as exc:
            raise TranslationError("润色服务响应超时，请稍后重试", detail=str(exc)) from exc
        except requests.RequestException as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise TranslationError("已取消本次润色", detail="cancelled") from exc
            hint = "请确认本地大模型服务已启动（如 127.0.0.1:8081）" if is_local else "请检查网络与接口设置"
            raise TranslationError(f"无法连接润色模型：{hint}", detail=str(exc)) from exc
        except Exception as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise TranslationError("已取消本次润色", detail="cancelled") from exc
            raise TranslationError("润色服务暂时不可用，请稍后重试", detail=repr(exc)) from exc

        polished = _unmask_protected_spans(polished, protected_spans)
        if not polished.strip():
            raise TranslationError("模型没有返回润色内容，请重试")
        result = PolishResult(
            source=text,
            polished=polished,
            style=style_key,
            style_label=style_label,
            provider=used_model or ("本地模型" if is_local else "云端模型"),
            language=language,
        )
        if cache_key is not None:
            with self._lock:
                self._polish_cache[cache_key] = result
                self._polish_order.append(cache_key)
                while len(self._polish_order) > 40:
                    old = self._polish_order.pop(0)
                    self._polish_cache.pop(old, None)
        return result

    def _run_polish_completion(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        api_format: str,
        system_prompt: str,
        user_text: str,
        is_local: bool,
        is_cjk_source: bool,
        on_chunk: Callable[[str], None] | None,
        cancel_event: threading.Event | None,
    ) -> tuple[str, str]:
        if on_chunk is None:
            return self._chat_completion(
                base_url=base_url,
                api_key=api_key,
                model=model,
                api_format=api_format,
                system_prompt=system_prompt,
                user_text=user_text,
                temperature=0.25,
                max_tokens=1024,
                is_local=is_local,
                task_label="润色",
                cancel_event=cancel_event,
            )
        return self._chat_completion_stream(
            base_url=base_url,
            api_key=api_key,
            model=model,
            api_format=api_format,
            system_prompt=system_prompt,
            user_text=user_text,
            temperature=0.25,
            max_tokens=1024,
            is_local=is_local,
            task_label="润色",
            suppress_cjk_preview=(not is_cjk_source),
            on_chunk=on_chunk,
            cancel_event=cancel_event,
        )

    # ------------------------------------------------------------------ free
    def _free_default(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        """Look up English words in the local dictionary first, then online dictionaries/MyMemory."""
        cleaned = text.strip()
        kind = classify_text(text)
        is_english_lookup = bool(
            re.fullmatch(r"[A-Za-z][A-Za-z'’\- ]{0,48}", cleaned) and len(cleaned.split()) <= 3
        )
        # 1) Prioritize the bundled FreeDict / configured ECDICT local dictionary for instant, offline hits.
        if self.db.get_bool("offline_dict", True) and kind in {"word", "phrase"} and is_english_lookup:
            local = self.offline.lookup(cleaned, self.db.get_setting("offline_dict_path", ""))
            if local:
                translation, phonetic, provider = local
                return TranslationResult(
                    source=text,
                    translation=translation,
                    provider=provider,
                    source_lang=source_lang,
                    target_lang="zh-CN" if target_lang.startswith("zh") else target_lang,
                    kind=kind,
                    phonetic=phonetic,
                    note="本地词典 · 默认优先",
                )
        # 2) Fall back to online Youdao word lookup when an English word isn't found locally.
        if kind == "word" and is_english_lookup:
            dictionary = self._youdao_word(cleaned)
            if dictionary:
                translation, phonetic, note = dictionary
                return TranslationResult(
                    source=text,
                    translation=translation,
                    provider="有道词典",
                    source_lang=source_lang,
                    target_lang="zh-CN" if target_lang.startswith("zh") else target_lang,
                    kind="word",
                    phonetic=phonetic,
                    note=note,
                )
        translation = self._mymemory(text, source_lang, target_lang)
        return TranslationResult(
            source=text,
            translation=translation,
            provider="MyMemory",
            source_lang=source_lang,
            target_lang=target_lang,
            kind=kind,
        )

    def _youdao_word(self, word: str) -> tuple[str, str, str] | None:
        try:
            response = self.session.get(
                "https://dict.youdao.com/jsonapi",
                params={"q": word},
                timeout=8,
            )
            response.raise_for_status()
            data = response.json()
            ec = data.get("ec") or {}
            words = ec.get("word") or []
            if not words:
                return None
            item = words[0]
            phonetic = str(item.get("usphone") or item.get("ukphone") or "").strip(" /")
            meanings: list[str] = []
            for tr_group in item.get("trs") or []:
                for tr in tr_group.get("tr") or []:
                    for line in tr.get("l", {}).get("i", []) or []:
                        value = html.unescape(re.sub(r"<[^>]+>", "", str(line))).strip()
                        if value and value not in meanings:
                            meanings.append(value)
            if not meanings:
                return None
            translation = "；".join(meanings[:4])
            if len(translation) > 500:
                translation = translation[:499].rstrip() + "…"
            note = ""
            exam = ec.get("exam_type") or []
            if exam:
                note = " · ".join(map(str, exam[:4]))
            return translation, phonetic, note
        except Exception:
            return None

    def _mymemory(self, text: str, source_lang: str, target_lang: str) -> str:
        source = self._mymemory_lang(source_lang)
        target = self._mymemory_lang(target_lang)
        if source == target:
            target = "en" if not target.startswith("en") else "zh-CN"
        chunks = self._split_for_mymemory(text, max_bytes=440)
        translated: list[str] = []
        email = self.db.get_setting("mymemory_email", "").strip()
        for chunk in chunks:
            params = {"q": chunk, "langpair": f"{source}|{target}"}
            if email:
                params["de"] = email
            response = self.session.get(
                "https://api.mymemory.translated.net/get", params=params, timeout=15
            )
            response.raise_for_status()
            payload = response.json()
            status = payload.get("responseStatus")
            if status not in (200, "200"):
                detail = payload.get("responseDetails") or "MyMemory 请求失败"
                raise TranslationError("免费翻译额度暂时不可用，请稍后再试", detail=str(detail))
            if payload.get("quotaFinished"):
                raise TranslationError("今日免费翻译额度已用完，可在设置中配置大模型接口")
            piece = payload.get("responseData", {}).get("translatedText", "")
            piece = html.unescape(re.sub(r"<[^>]+>", "", str(piece))).strip()
            if not piece:
                raise TranslationError("免费翻译没有返回内容")
            translated.append(piece)
        return "".join(translated)

    @staticmethod
    def _mymemory_lang(lang: str) -> str:
        mapping = {
            "zh": "zh-CN",
            "zh-cn": "zh-CN",
            "zh-hans": "zh-CN",
            "en": "en",
            "ja": "ja",
            "ko": "ko",
            "ru": "ru",
            "fr": "fr",
            "de": "de",
            "es": "es",
        }
        return mapping.get(lang.lower(), "en")

    @staticmethod
    def _split_for_mymemory(text: str, max_bytes: int = 440) -> list[str]:
        if len(text.encode("utf-8")) <= max_bytes:
            return [text]
        sentences = re.split(r"(?<=[.!?。！？])\s+", text)
        chunks: list[str] = []
        current = ""
        for sentence in sentences:
            if not sentence:
                continue
            candidate = (current + " " + sentence).strip()
            if len(candidate.encode("utf-8")) <= max_bytes:
                current = candidate
                continue
            if current:
                chunks.append(current)
            if len(sentence.encode("utf-8")) <= max_bytes:
                current = sentence
            else:
                words = sentence.split()
                piece = ""
                for word in words:
                    candidate = (piece + " " + word).strip()
                    if len(candidate.encode("utf-8")) > max_bytes and piece:
                        chunks.append(piece)
                        piece = word
                    else:
                        piece = candidate
                current = piece
        if current:
            chunks.append(current)
        return chunks or [text[:200]]

    # ------------------------------------------------------------------ providers
    def _google(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        response = self.session.get(
            "https://translate.googleapis.com/translate_a/single",
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": target_lang,
                "dt": "t",
                "q": text,
            },
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
        translation = "".join(segment[0] for segment in payload[0] if segment and segment[0])
        return TranslationResult(
            source=text,
            translation=translation.strip(),
            provider="Google 翻译",
            source_lang=source_lang,
            target_lang=target_lang,
            kind=classify_text(text),
        )

    @staticmethod
    def _build_llm_request(
        *,
        api_format: str,
        base_url: str,
        api_key: str,
        model: str,
        system_prompt: str,
        user_text: str,
        temperature: float,
        max_tokens: int,
        local_mode: bool,
        stream: bool,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        """Construct ``(url, headers, json_body)`` for OpenAI, Anthropic or Gemini formats."""
        fmt = (api_format or "openai").strip().lower()
        root = base_url.rstrip("/")

        if fmt == "anthropic":
            if root.endswith("/messages"):
                url = root
            elif root.endswith("/v1"):
                url = root + "/messages"
            else:
                url = root + "/v1/messages"
            headers = {
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            }
            body: dict[str, Any] = {
                "model": model,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_text}],
            }
            if stream:
                body["stream"] = True
            return url, headers, body

        if fmt == "gemini":
            clean_model = model[7:] if model.startswith("models/") else model
            if root.endswith(":generateContent") or root.endswith(":streamGenerateContent"):
                url = root + ("?alt=sse" if stream and "alt=sse" not in root else "")
            else:
                action = "streamGenerateContent?alt=sse" if stream else "generateContent"
                url = f"{root}/models/{clean_model}:{action}"
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["x-goog-api-key"] = api_key
            body = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_text}]}],
                "generationConfig": {
                    "temperature": temperature,
                    "maxOutputTokens": max_tokens,
                },
            }
            return url, headers, body

        url = root if root.endswith("/chat/completions") else root + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        body = {
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
        }
        if stream:
            body["stream"] = True
        if local_mode:
            body["chat_template_kwargs"] = {"enable_thinking": False}
        return url, headers, body

    @staticmethod
    def _extract_llm_payload(api_format: str, payload: dict[str, Any], default_model: str) -> tuple[str, str]:
        fmt = (api_format or "openai").strip().lower()
        used_model = str(payload.get("model") or payload.get("modelVersion") or default_model)
        if fmt == "anthropic":
            blocks = payload.get("content") or []
            if isinstance(blocks, list):
                text = _clean_llm_output(
                    "".join(
                        str(block.get("text", ""))
                        for block in blocks
                        if isinstance(block, dict) and block.get("type", "text") == "text"
                    )
                )
                return text, used_model
            return "", used_model
        if fmt == "gemini":
            candidates = payload.get("candidates") or []
            if candidates and isinstance(candidates[0], dict):
                parts = (candidates[0].get("content") or {}).get("parts") or []
                text = _clean_llm_output(
                    "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
                )
                return text, used_model
            return "", used_model
        choices = payload.get("choices") or []
        if not choices:
            return "", used_model
        content = _clean_llm_output(choices[0].get("message", {}).get("content", ""))
        return content, used_model

    @staticmethod
    def _extract_sse_delta(api_format: str, chunk: dict[str, Any]) -> tuple[str, str]:
        """Return ``(delta_text, model_override)`` from one parsed SSE JSON object."""
        fmt = (api_format or "openai").strip().lower()
        model_override = str(chunk.get("model") or chunk.get("modelVersion") or "")
        if fmt == "anthropic":
            event_type = str(chunk.get("type") or "")
            if event_type == "content_block_delta":
                delta = chunk.get("delta") or {}
                return str(delta.get("text") or ""), model_override
            if event_type == "message_start":
                msg = chunk.get("message") or {}
                if msg.get("model"):
                    model_override = str(msg["model"])
            return "", model_override
        if fmt == "gemini":
            candidates = chunk.get("candidates") or []
            if candidates and isinstance(candidates[0], dict):
                parts = (candidates[0].get("content") or {}).get("parts") or []
                return "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)), model_override
            return "", model_override
        choices = chunk.get("choices") or []
        if not choices:
            return "", model_override
        delta = choices[0].get("delta", {}).get("content")
        if delta is None:
            delta = choices[0].get("message", {}).get("content")
        return str(delta or ""), model_override

    def _open_llm_request(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        api_format: str = "openai",
        system_prompt: str,
        user_text: str,
        temperature: float,
        max_tokens: int,
        is_local: bool,
        stream: bool,
        cancel_event: threading.Event | None = None,
    ) -> tuple[requests.Response, str, bool]:
        local_mode = is_local or is_local_endpoint(base_url)
        if not base_url:
            raise TranslationError("还没有填写大模型接口地址，请到设置中填写")
        if not api_key and not local_mode:
            raise TranslationError("还没有填写大模型 API Key，请到设置中填写")
        if not model and local_mode:
            try:
                detected = self.list_local_models(base_url, api_key)
                if detected:
                    model = detected[0]
            except Exception:
                pass
        if not model:
            raise TranslationError("还没有填写模型名称，请到设置中填写")

        url, headers, body = self._build_llm_request(
            api_format=api_format,
            base_url=base_url,
            api_key=api_key,
            model=model,
            system_prompt=system_prompt,
            user_text=user_text,
            temperature=temperature,
            max_tokens=max_tokens,
            local_mode=local_mode,
            stream=stream,
        )

        timeout_s = 60 if local_mode else 45
        proxies = {"http": None, "https": None} if local_mode else None
        try:
            response = self.session.post(
                url, headers=headers, json=body, proxies=proxies, stream=stream, timeout=timeout_s
            )
        except requests.ConnectionError as exc:
            if local_mode:
                raise TranslationError(
                    f"无法连接本地模型服务（{base_url}），请先启动本地模型",
                    detail=str(exc),
                ) from exc
            raise

        self._register_response(cancel_event, response)

        if response.status_code == 400 and "chat_template_kwargs" in body:
            self._unregister_response(cancel_event, response)
            response.close()
            body_retry = dict(body)
            body_retry.pop("chat_template_kwargs", None)
            try:
                response = self.session.post(
                    url, headers=headers, json=body_retry, proxies=proxies, stream=stream, timeout=timeout_s
                )
            except requests.ConnectionError as exc:
                if local_mode:
                    raise TranslationError(
                        f"无法连接本地模型服务（{base_url}），请先启动本地模型",
                        detail=str(exc),
                    ) from exc
                raise
            self._register_response(cancel_event, response)

        if response.status_code >= 400:
            self._ensure_utf8_encoding(response)
            detail = self._api_error(response)
            self._unregister_response(cancel_event, response)
            response.close()
            prefix = "本地模型接口" if local_mode else "大模型接口"
            raise TranslationError(f"{prefix}返回 {response.status_code}", detail=detail)
        self._ensure_utf8_encoding(response)
        return response, model, local_mode

    def _chat_completion(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        api_format: str = "openai",
        system_prompt: str,
        user_text: str,
        temperature: float = 0.15,
        max_tokens: int = 1024,
        is_local: bool = False,
        task_label: str = "翻译",
        cancel_event: threading.Event | None = None,
    ) -> tuple[str, str]:
        response, resolved_model, _ = self._open_llm_request(
            base_url=base_url,
            api_key=api_key,
            model=model,
            api_format=api_format,
            system_prompt=system_prompt,
            user_text=user_text,
            temperature=temperature,
            max_tokens=max_tokens,
            is_local=is_local,
            stream=False,
            cancel_event=cancel_event,
        )
        try:
            payload = response.json()
        finally:
            self._unregister_response(cancel_event, response)
            response.close()
        content, used_model = self._extract_llm_payload(api_format, payload, resolved_model)
        if not content:
            raise TranslationError(
                f"模型接口没有返回{task_label}结果",
                detail=json.dumps(payload, ensure_ascii=False)[:500],
            )
        return content, used_model

    def _chat_completion_stream(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        api_format: str = "openai",
        system_prompt: str,
        user_text: str,
        temperature: float = 0.25,
        max_tokens: int = 1024,
        is_local: bool = False,
        task_label: str = "润色",
        suppress_cjk_preview: bool = False,
        on_chunk: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[str, str]:
        response, resolved_model, _ = self._open_llm_request(
            base_url=base_url,
            api_key=api_key,
            model=model,
            api_format=api_format,
            system_prompt=system_prompt,
            user_text=user_text,
            temperature=temperature,
            max_tokens=max_tokens,
            is_local=is_local,
            stream=True,
            cancel_event=cancel_event,
        )
        parts: list[str] = []
        used_model = resolved_model
        preview_unlocked = not suppress_cjk_preview
        try:
            # Handle mocks or servers returning plain JSON even when stream=True.
            ctype = str(response.headers.get("Content-Type", "")).lower() if hasattr(response, "headers") else ""
            if not hasattr(response, "iter_lines") or ("application/json" in ctype):
                payload = response.json()
                text, used_model = self._extract_llm_payload(api_format, payload, resolved_model)
                if text and on_chunk is not None and not (cancel_event and cancel_event.is_set()):
                    if not suppress_cjk_preview or len(re.findall(r"[A-Za-z]", text)) >= len(
                        re.findall(r"[\u4e00-\u9fff]", text)
                    ):
                        on_chunk(text)
                return text, used_model

            for raw_line in response.iter_lines(decode_unicode=False):
                if cancel_event is not None and cancel_event.is_set():
                    break
                if not raw_line:
                    continue
                line = self._decode_sse_line(raw_line).strip()
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except Exception:
                    continue
                if isinstance(chunk, dict) and chunk.get("error"):
                    err = chunk.get("error")
                    err_msg = str(err.get("message") or err) if isinstance(err, dict) else str(err)
                    raise TranslationError(
                        f"模型接口返回错误：{err_msg[:160]}",
                        detail=json.dumps(chunk, ensure_ascii=False)[:500],
                    )
                delta, model_override = self._extract_sse_delta(api_format, chunk)
                if model_override:
                    used_model = model_override
                if not delta:
                    continue
                parts.append(delta)
                accumulated = _clean_llm_output("".join(parts))
                if on_chunk is not None and accumulated:
                    if not preview_unlocked:
                        latin = len(re.findall(r"[A-Za-z]", accumulated))
                        cjk = len(re.findall(r"[\u4e00-\u9fff]", accumulated))
                        if cjk > 4 and cjk > latin:
                            # Abort early instead of wasting tokens on an accidental translation.
                            break
                        if latin >= 8 and cjk == 0:
                            preview_unlocked = True
                    if preview_unlocked:
                        on_chunk(accumulated)
        finally:
            self._unregister_response(cancel_event, response)
            response.close()
        return _clean_llm_output("".join(parts)), used_model

    def _local(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        base_url = self.db.get_setting("local_base_url", "http://127.0.0.1:8081/v1").strip()
        model = self.db.get_setting("local_model", "ggml-org/gemma-4-E2B-it-GGUF:Q4_0").strip()
        api_key = self.db.get_setting("local_api_key", "").strip()
        return self._llm_translate(
            text,
            source_lang,
            target_lang,
            base_url=base_url,
            api_key=api_key,
            model=model,
            api_format="openai",
            is_local=True,
        )

    def _openai(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        api_key = self.db.get_setting("openai_api_key", "").strip()
        base_url = self.db.get_setting("openai_base_url", "https://api.deepseek.com/v1").strip()
        model = self.db.get_setting("openai_model", "deepseek-chat").strip()
        api_format = (self.db.get_setting("openai_format", "openai") or "openai").strip().lower()
        return self._llm_translate(
            text,
            source_lang,
            target_lang,
            base_url=base_url,
            api_key=api_key,
            model=model,
            api_format=api_format,
            is_local=is_local_endpoint(base_url),
        )

    def _llm_translate(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        *,
        base_url: str,
        api_key: str,
        model: str,
        api_format: str = "openai",
        is_local: bool,
    ) -> TranslationResult:
        target_name = (
            "简体中文"
            if target_lang.startswith("zh")
            else ("英文" if target_lang.startswith("en") else target_lang)
        )
        system = (
            "你是一名严谨的学术文献翻译助手。将用户给出的文本翻译成"
            f"{target_name}。只输出译文，不要解释、不要加引号。"
            "如果是单词，输出“词性 + 简洁释义”；如果是句子，保持学术语气、"
            "术语准确、语句通顺。不要遗漏否定和限定词。"
        )
        content, used_model = self._chat_completion(
            base_url=base_url,
            api_key=api_key,
            model=model,
            api_format=api_format,
            system_prompt=system,
            user_text=text,
            temperature=0.15,
            max_tokens=1024,
            is_local=is_local,
            task_label="翻译",
        )
        kind = classify_text(text)
        phonetic = ""
        if (
            kind == "word"
            and re.fullmatch(r"[A-Za-z][A-Za-z'’\- ]{0,38}", text.strip())
            and self.db.get_bool("offline_dict", True)
        ):
            local_dict = self.offline.lookup(
                text.strip(), self.db.get_setting("offline_dict_path", "")
            )
            if local_dict and local_dict[1]:
                phonetic = local_dict[1]
        short_model = used_model.split("/")[-1].split(":")[0] if used_model else "本地模型"
        return TranslationResult(
            source=text,
            translation=content,
            provider=short_model,
            source_lang=source_lang,
            target_lang=target_lang,
            kind=kind,
            phonetic=phonetic,
            note="本地模型" if is_local else "",
        )

    @staticmethod
    def _ensure_utf8_encoding(response: requests.Response) -> None:
        enc = getattr(response, "encoding", None)
        if enc is None or str(enc).strip().lower() in {"", "iso-8859-1", "latin-1", "latin1", "ascii"}:
            try:
                response.encoding = "utf-8"
            except Exception:
                pass

    @staticmethod
    def _decode_sse_line(raw_line: bytes | str) -> str:
        if isinstance(raw_line, bytes):
            return raw_line.decode("utf-8", errors="replace")
        return str(raw_line)

    @staticmethod
    def _api_error(response: requests.Response) -> str:
        Translator._ensure_utf8_encoding(response)
        try:
            data = response.json()
            if isinstance(data, dict):
                error = data.get("error")
                if isinstance(error, dict):
                    return str(error.get("message") or error)[:500]
                if error:
                    return str(error)[:500]
                return str(data.get("message") or data)[:500]
        except Exception:
            pass
        return response.text[:500]

    def _deepl(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        key = self.db.get_setting("deepl_api_key", "").strip()
        if not key:
            raise TranslationError("还没有填写 DeepL API Key，请到设置中填写")
        host = "https://api-free.deepl.com" if key.endswith(":fx") else "https://api.deepl.com"
        target = {"zh-CN": "ZH-HANS", "zh-TW": "ZH-HANT", "en": "EN"}.get(target_lang, target_lang.upper())
        response = self.session.post(
            host + "/v2/translate",
            headers={"Authorization": f"DeepL-Auth-Key {key}"},
            data={"text": text, "target_lang": target},
            timeout=30,
        )
        if response.status_code >= 400:
            raise TranslationError(f"DeepL 接口返回 {response.status_code}", detail=self._api_error(response))
        payload = response.json()
        translations = payload.get("translations") or []
        if not translations:
            raise TranslationError("DeepL 没有返回翻译结果")
        return TranslationResult(
            source=text,
            translation=str(translations[0].get("text", "")).strip(),
            provider="DeepL",
            source_lang=source_lang,
            target_lang=target_lang,
            kind=classify_text(text),
        )
