"""Claude (Anthropic API) provider and paid-batch safeguards. No real API calls: the SDK client is faked."""
from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest

from tests.test_free_models import ORIGINAL_PASSAGE_P1, ORIGINAL_PASSAGE_P2, _doc, _run, gen, good_textbook_responder  # noqa: F401


class _FakeStream:
    def __init__(self, text, stop_reason="end_turn", usage=None, category=None, n_events=3):
        self.text, self.stop_reason, self.category, self.n = text, stop_reason, category, n_events
        self.usage = usage or SimpleNamespace(input_tokens=1000, output_tokens=500, cache_read_input_tokens=0,
                                              cache_creation_input_tokens=0)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for _ in range(self.n):
            yield SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="x"))

    def get_final_message(self):
        return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=self.text)],
                               stop_reason=self.stop_reason, usage=self.usage, model="claude-opus-5-5",
                               stop_details=SimpleNamespace(category=self.category) if self.category else None)


class _FakeClient:
    def __init__(self, stream):
        self.calls = []
        outer = self

        class _M:
            def stream(self, **kw):
                outer.calls.append(kw)
                return stream

        self.messages = _M()
        self.beta = SimpleNamespace(messages=_M())


def _provider(stream):
    from nexora_eval.providers.anthropic_api import AnthropicProvider

    p = AnthropicProvider("Claude", "claude-opus-5-5", "sk-test", effort="medium")
    fake = _FakeClient(stream)
    p._client = lambda timeout_s: fake  # type: ignore[method-assign]
    return p, fake


def test_request_shape_and_cost():
    from nexora_eval.config import GenerationDefaults

    p, fake = _provider(_FakeStream('{"ok": true}'))
    res = p.chat([{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}], GenerationDefaults(max_tokens=1024),
                 json_mode=True)
    kw = fake.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["output_config"] == {"effort": "medium"}
    assert kw["max_tokens"] >= 16000  # room for adaptive thinking
    assert not {"temperature", "top_p", "top_k", "thinking"} & set(kw)  # rejected / not needed on Opus 5.5
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    assert kw["system"].startswith("sys") and kw["messages"] == [{"role": "user", "content": "hi"}]
    assert res.text == '{"ok": true}' and res.prompt_tokens == 1000 and res.completion_tokens == 500
    assert res.raw["cost_usd"] == pytest.approx(1000 / 1e6 * 4 + 500 / 1e6 * 20)


def test_refusal_and_truncation():
    from nexora_eval.config import GenerationDefaults
    from nexora_eval.providers.base import ProviderCancelled, ProviderError

    p, _ = _provider(_FakeStream("", stop_reason="refusal", category="bio"))
    with pytest.raises(ProviderError, match="declined"):
        p.chat([{"role": "user", "content": "x"}], GenerationDefaults())
    p, _ = _provider(_FakeStream("{", stop_reason="max_tokens"))
    assert p.chat([{"role": "user", "content": "x"}], GenerationDefaults()).finish_reason == "length"
    ev = threading.Event()
    ev.set()
    p, _ = _provider(_FakeStream("{}"))
    with pytest.raises(ProviderCancelled):
        p.chat([{"role": "user", "content": "x"}], GenerationDefaults(), cancel=ev)


class _CostlyProvider:
    """Scripted provider that reports a cost per call, like the Claude provider does."""

    is_external = True
    kind = "anthropic"
    label = "costly"

    def __init__(self, cost):
        self.cost, self.calls = cost, 0

    def chat(self, messages, params, timeout_s=300.0, *, cancel=None, json_mode=False):
        from nexora_eval.providers.base import GenerationResult

        self.calls += 1
        return GenerationResult(text=good_textbook_responder(messages), latency_ms=10, prompt_tokens=10, completion_tokens=10,
                                raw={"cost_usd": self.cost})


def _claude_cfg(s):
    from nexora_eval.orm import ProviderConfig

    c = ProviderConfig(name="Claude", kind="anthropic", model_name="claude-opus-5-5", is_external=True, extra={"effort": "medium"})
    s.add(c)
    s.flush()
    return c.id


def test_external_blocked_without_switch_or_document_permission(gen):
    from nexora_eval.config import update_settings
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope

    update_settings({"external_ai_enabled": False})
    with session_scope() as s:
        did = _doc(s, status="ORIGINAL_USER_CREATED")
        cid = _claude_cfg(s)
        b = batches.create_textbook_batch(s, {"document_id": did, "settings": {"provider_config_id": cid}})
        bid = b.id
        assert batches.batch_estimate(s, b)["usd_high"] > 0
    batches.PROVIDER_OVERRIDES[cid] = _CostlyProvider(0.01)
    with pytest.raises(Exception, match="External AI processing is disabled"):
        _run(bid)
    update_settings({"external_ai_enabled": True})
    try:
        with pytest.raises(Exception, match="not been marked as permitted for external"):
            _run(bid)  # document has no external_processing_permitted record
    finally:
        update_settings({"external_ai_enabled": False})


def test_spending_cap_pauses_batch(gen):
    from nexora_eval.config import update_settings
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope
    from nexora_eval.orm import DocumentProvenance, GenerationBatch

    update_settings({"external_ai_enabled": True})
    try:
        with session_scope() as s:
            did = _doc(s, status="ORIGINAL_USER_CREATED", pages=(ORIGINAL_PASSAGE_P1, ORIGINAL_PASSAGE_P2, ORIGINAL_PASSAGE_P1 + " more"))
            s.query(DocumentProvenance).filter_by(document_id=did).one().external_processing_permitted = True
            cid = _claude_cfg(s)
            b = batches.create_textbook_batch(s, {"document_id": did, "settings": {"provider_config_id": cid, "max_cost_usd": 0.15,
                                                                                    "passage_chars": 600}})
            bid, n = b.id, len(b.chunks)
            assert b.model_snapshot["label"] == "Claude claude-opus-5-5" and n >= 3
        prov = _CostlyProvider(0.10)
        batches.PROVIDER_OVERRIDES[cid] = prov
        out = _run(bid)
        assert out["status"] == "paused" and "spending cap" in out["message"]
        assert prov.calls == 2  # 0.10 + 0.10 >= 0.15 -> stop before the third request
        with session_scope() as s:
            b = s.get(GenerationBatch, bid)
            assert b.counts["cost_usd"] == pytest.approx(0.2) and b.counts.get("pending", 0) == n - 2
    finally:
        update_settings({"external_ai_enabled": False})
