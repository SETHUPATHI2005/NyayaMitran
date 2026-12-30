from types import SimpleNamespace

import llm_service


def test_hybrid_translation_uses_online_fallback_when_pack_is_missing(monkeypatch):
    service = llm_service.LLMService()
    monkeypatch.setattr(llm_service, "TRANSLATION_MODE", "hybrid")
    monkeypatch.setattr(service, "_translate_offline", lambda *args, **kwargs: "")

    def mock_get(_url, *, params, timeout):
        assert params["sl"] == "en"
        assert params["tl"] == "hi"
        assert timeout == 12
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: [[["नमस्ते", "Hello", None, None]]],
        )

    monkeypatch.setattr(llm_service.requests, "get", mock_get)

    assert service._translate_if_needed("Hello", "hi") == "नमस्ते"


def test_hybrid_translation_uses_online_fallback_when_offline_result_is_unchanged(
    monkeypatch,
):
    service = llm_service.LLMService()
    monkeypatch.setattr(llm_service, "TRANSLATION_MODE", "hybrid")
    monkeypatch.setattr(service, "_translate_offline", lambda *args, **kwargs: "Hello")
    monkeypatch.setattr(
        llm_service.requests,
        "get",
        lambda *_args, **_kwargs: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: [[["नमस्ते", "Hello", None, None]]],
        ),
    )

    assert service._translate_if_needed("Hello", "hi") == "नमस्ते"
