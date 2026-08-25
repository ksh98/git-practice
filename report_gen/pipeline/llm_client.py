"""LM Studio (OpenAI-compatible) client wrapper.

All LLM traffic goes through :class:`LMStudioClient`, which adds:

* automatic retries with exponential backoff (transient/network errors),
* response token + latency logging,
* JSON-response parsing with a lower-temperature re-request on parse failure,
* context-overflow detection (raises before wasting a request),
* cooperative cancellation via a :class:`threading.Event`.

The concrete ``openai`` client is created lazily so importing this module never
requires a running LM Studio instance, and so tests can inject a fake client.
The pipeline steps depend only on the small duck-typed surface
(:meth:`chat` / :meth:`chat_json`), which makes them trivial to mock.
"""

from __future__ import annotations

import json
import math
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from report_gen.utils.config import LLMConfig


class LLMError(RuntimeError):
    """Base error for LLM interactions."""


class ContextOverflowError(LLMError):
    """Raised when an estimated prompt exceeds the model context window."""


class LLMCancelledError(LLMError):
    """Raised when a call is cancelled cooperatively via the cancel event."""


class JSONParseError(LLMError):
    """Raised when a JSON response cannot be parsed after all retries."""


@dataclass
class LLMResponse:
    """Result of a single completion.

    Attributes:
        text: The assistant message content.
        prompt_tokens: Prompt tokens reported by the server (best effort).
        completion_tokens: Completion tokens reported by the server.
        total_tokens: Total tokens reported by the server.
        elapsed_s: Wall-clock seconds for the successful request.
        model: Model name echoed by the server.
    """

    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    elapsed_s: float = 0.0
    model: str = ""


def estimate_tokens(text: str) -> int:
    """Roughly estimate token count for mixed Korean/English text.

    Korean text encodes at slightly under one token per two characters with
    typical BPE tokenizers; we use a conservative ~2.5 chars/token so we chunk
    early rather than overflow.  This is only a heuristic used for chunking and
    overflow warnings, never for billing.
    """
    if not text:
        return 0
    return int(math.ceil(len(text) / 2.5))


def extract_json(text: str) -> Any:
    """Extract and parse a JSON value from a raw LLM response.

    Handles the common cases: a bare JSON document, a ```json fenced block, or
    JSON surrounded by prose.  Raises :class:`JSONParseError` on failure.
    """
    if text is None:
        raise JSONParseError("empty response")
    candidate = text.strip()

    # 1) Strip a ```json ... ``` (or plain ``` ... ```) fence if present.
    fence = re.search(r"```(?:json)?\s*\n?(.*?)```", candidate, re.DOTALL)
    if fence:
        candidate = fence.group(1).strip()

    # 2) Try a direct parse.
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass

    # 3) Fall back to the first balanced { } or [ ] region.
    region = _first_json_region(candidate)
    if region is not None:
        try:
            return json.loads(region)
        except json.JSONDecodeError as exc:
            raise JSONParseError(f"could not parse JSON region: {exc}") from exc

    raise JSONParseError("no JSON object/array found in response")


def _first_json_region(text: str) -> Optional[str]:
    """Return the first balanced ``{...}`` or ``[...]`` substring, or ``None``."""
    starts = [i for i, c in enumerate(text) if c in "{["]
    for start in starts:
        opener = text[start]
        closer = "}" if opener == "{" else "]"
        depth = 0
        in_str = False
        escape = False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if escape:
                    escape = False
                elif c == "\\":
                    escape = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == opener:
                depth += 1
            elif c == closer:
                depth -= 1
                if depth == 0:
                    return text[start : i + 1]
    return None


class LMStudioClient:
    """Retry/logging wrapper around an OpenAI-compatible chat endpoint."""

    def __init__(
        self,
        config: LLMConfig,
        logger: Optional[Any] = None,
        openai_client: Optional[Any] = None,
        token_callback: Optional[Callable[[LLMResponse], None]] = None,
        cancel_event: Optional[threading.Event] = None,
        backoff_base: float = 2.0,
    ) -> None:
        """Create a client.

        Args:
            config: LLM connection/generation settings.
            logger: Optional logger for token/latency messages.
            openai_client: Pre-built OpenAI-compatible client (for tests). When
                ``None`` a real ``openai.OpenAI`` is created lazily.
            token_callback: Optional callback invoked with each successful
                :class:`LLMResponse` (used by the GUI status bar).
            cancel_event: Optional event; when set, in-flight retry loops abort
                with :class:`LLMCancelledError`.
            backoff_base: Base (seconds) for exponential backoff: 2, 4, 8, ...
        """
        self.config = config
        self.logger = logger
        self._client = openai_client
        self.token_callback = token_callback
        self.cancel_event = cancel_event or threading.Event()
        self.backoff_base = backoff_base
        # Injectable for tests so backoff waits are instant / assertable.
        self._sleep: Callable[[float], None] = time.sleep

    # -- connection ---------------------------------------------------------
    def _ensure_client(self) -> Any:
        """Create the underlying ``openai.OpenAI`` client on first use."""
        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as exc:  # pragma: no cover - env dependent
                raise LLMError(
                    "The 'openai' package is required. Install with "
                    "'pip install openai>=1.30'."
                ) from exc
            self._client = OpenAI(
                base_url=self.config.base_url,
                api_key=self.config.api_key or "lm-studio",
                timeout=self.config.request_timeout,
            )
        return self._client

    def test_connection(self) -> list[str]:
        """Call ``/v1/models`` and return the list of available model ids.

        Raises:
            LLMError: If the endpoint cannot be reached.
        """
        try:
            client = self._ensure_client()
            models = client.models.list()
            ids = [m.id for m in getattr(models, "data", [])]
            self._log("info", f"연결 성공: {len(ids)}개 모델 사용 가능")
            return ids
        except Exception as exc:  # noqa: BLE001 - surface as LLMError
            raise LLMError(f"LM Studio 연결 실패: {exc}") from exc

    # -- core call ----------------------------------------------------------
    def chat(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        """Send a single-turn chat completion with retries.

        Args:
            prompt: User message.
            system: Optional system message.
            temperature: Overrides ``config.temperature`` when given.
            max_tokens: Overrides ``config.max_tokens`` when given.

        Returns:
            The :class:`LLMResponse`.

        Raises:
            ContextOverflowError: If the estimated prompt is too large.
            LLMCancelledError: If cancelled while retrying.
            LLMError: If all retries fail.
        """
        temperature = self.config.temperature if temperature is None else temperature
        max_tokens = self.config.max_tokens if max_tokens is None else max_tokens

        self._check_context(prompt, system, max_tokens)
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        attempts = max(1, self.config.max_retries)
        last_exc: Optional[Exception] = None
        for attempt in range(1, attempts + 1):
            self._raise_if_cancelled()
            try:
                start = time.monotonic()
                client = self._ensure_client()
                resp = client.chat.completions.create(
                    model=self.config.model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                elapsed = time.monotonic() - start
                result = self._to_response(resp, elapsed)
                self._log(
                    "info",
                    f"LLM 응답: {result.total_tokens} 토큰, {elapsed:.1f}s "
                    f"(시도 {attempt}/{attempts})",
                )
                if self.token_callback:
                    self.token_callback(result)
                return result
            except (ContextOverflowError, LLMCancelledError):
                raise
            except Exception as exc:  # noqa: BLE001 - retry transient errors
                last_exc = exc
                self._log("warning", f"LLM 호출 실패(시도 {attempt}/{attempts}): {exc}")
                if attempt < attempts:
                    self._backoff(attempt)
        raise LLMError(f"LLM 호출이 {attempts}회 모두 실패했습니다: {last_exc}")

    def chat_json(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        parse_retries: int = 2,
    ) -> Any:
        """Send a chat completion and parse the response as JSON.

        On a parse failure the request is retried with a progressively lower
        temperature (more deterministic output), per the project spec.

        Args:
            prompt: User message.
            system: Optional system message.
            temperature: Starting temperature (defaults to ``config.temperature``).
            max_tokens: Max tokens override.
            parse_retries: Extra attempts after the first parse failure.

        Returns:
            The parsed JSON value (dict/list/etc.).

        Raises:
            JSONParseError: If parsing fails after all attempts.
        """
        temp = self.config.temperature if temperature is None else temperature
        last_exc: Optional[Exception] = None
        for attempt in range(parse_retries + 1):
            response = self.chat(
                prompt, system=system, temperature=temp, max_tokens=max_tokens
            )
            try:
                return extract_json(response.text)
            except JSONParseError as exc:
                last_exc = exc
                self._log(
                    "warning",
                    f"JSON 파싱 실패(시도 {attempt + 1}/{parse_retries + 1}), "
                    f"temperature 낮춰서 재시도",
                )
                temp = max(0.0, temp - 0.15)
        raise JSONParseError(f"JSON 파싱이 반복 실패했습니다: {last_exc}")

    # -- helpers ------------------------------------------------------------
    def _check_context(
        self, prompt: str, system: Optional[str], max_tokens: int
    ) -> None:
        """Warn/raise when the prompt is likely to overflow the context window."""
        prompt_tokens = estimate_tokens(prompt) + estimate_tokens(system or "")
        budget = self.config.context_length - max_tokens
        if prompt_tokens > budget:
            msg = (
                f"프롬프트 추정 토큰({prompt_tokens})이 컨텍스트 예산({budget}) "
                f"을 초과합니다. 청크 분할이 필요합니다."
            )
            self._log("error", msg)
            raise ContextOverflowError(msg)

    def _to_response(self, resp: Any, elapsed: float) -> LLMResponse:
        """Convert a raw OpenAI response object into an :class:`LLMResponse`."""
        text = ""
        try:
            text = resp.choices[0].message.content or ""
        except (AttributeError, IndexError, TypeError):
            text = ""
        usage = getattr(resp, "usage", None)
        return LLMResponse(
            text=text,
            prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
            completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
            total_tokens=int(getattr(usage, "total_tokens", 0) or 0),
            elapsed_s=elapsed,
            model=getattr(resp, "model", "") or self.config.model,
        )

    def _backoff(self, attempt: int) -> None:
        """Sleep with exponential backoff: base**attempt seconds."""
        delay = self.backoff_base ** attempt
        self._log("debug", f"{delay:.0f}s 대기 후 재시도")
        self._sleep(delay)

    def _raise_if_cancelled(self) -> None:
        """Raise :class:`LLMCancelledError` if the cancel event is set."""
        if self.cancel_event.is_set():
            raise LLMCancelledError("사용자에 의해 취소되었습니다")

    def _log(self, level: str, message: str) -> None:
        """Emit ``message`` at ``level`` when a logger is configured."""
        if self.logger is not None:
            getattr(self.logger, level, self.logger.info)(message)
