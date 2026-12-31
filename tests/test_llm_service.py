import logging
import sys
from types import SimpleNamespace

import pytest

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


def test_huggingface_generates_answer_in_selected_language(monkeypatch):
    service = llm_service.LLMService()
    service.use_hf = True

    def mock_post(_url, *, headers, json, timeout):
        assert "RESPONSE LANGUAGE: Hindi" in json["inputs"]
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: [{"generated_text": "नमस्ते"}],
        )

    def fail_translation(*_args, **_kwargs):
        raise AssertionError("Successful LLM answers should not use translation fallback")

    monkeypatch.setattr(llm_service.requests, "post", mock_post)
    monkeypatch.setattr(service, "_translate_if_needed", fail_translation)

    answer, _, _ = service.generate_answer("Hello", [], response_language="hi")

    assert answer == "नमस्ते"


def test_huggingface_english_answer_is_translated_to_selected_language(monkeypatch):
    service = llm_service.LLMService()
    service.use_hf = True
    monkeypatch.setattr(
        llm_service.requests,
        "post",
        lambda *_args, **_kwargs: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: [{"generated_text": "The legal aid helpline is 15100."}],
        ),
    )
    translated = []

    def mock_translate(text, language):
        translated.append((text, language))
        return "कानूनी सहायता हेल्पलाइन 15100 है।"

    monkeypatch.setattr(service, "_translate_if_needed", mock_translate)

    answer, _, _ = service.generate_answer("Question", [], response_language="hi")

    assert answer == "कानूनी सहायता हेल्पलाइन 15100 है।"
    assert translated == [("The legal aid helpline is 15100.", "hi")]


def test_openai_generates_answer_in_selected_language(monkeypatch):
    service = llm_service.LLMService()
    service.use_openai = True

    def mock_create(*, model, messages, temperature, max_tokens):
        assert any(
            message["role"] == "user" and "RESPONSE LANGUAGE: Hindi" in message["content"]
            for message in messages
        )
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="नमस्ते"))])

    monkeypatch.setitem(
        sys.modules,
        "openai",
        SimpleNamespace(
            api_key="",
            ChatCompletion=SimpleNamespace(create=mock_create),
        ),
    )

    def fail_translation(*_args, **_kwargs):
        raise AssertionError("Successful LLM answers should not use translation fallback")

    monkeypatch.setattr(service, "_translate_if_needed", fail_translation)

    answer, _, _ = service.generate_answer("Hello", [], response_language="hi")

    assert answer == "नमस्ते"


def test_rule_based_answer_still_uses_translation_fallback(monkeypatch):
    service = llm_service.LLMService()
    monkeypatch.setattr(
        service,
        "_fallback_generate",
        lambda *_args, **_kwargs: ("English answer", [], 0.3),
    )

    def mock_translate(text, language):
        assert text == "English answer"
        assert language == "hi"
        return "हिंदी उत्तर"

    monkeypatch.setattr(service, "_translate_if_needed", mock_translate)

    answer, _, _ = service.generate_answer("Hello", [], response_language="hi")

    assert answer == "हिंदी उत्तर"


def test_translate_text_translates_non_english_question_for_retrieval(monkeypatch):
    service = llm_service.LLMService()
    monkeypatch.setattr(llm_service, "TRANSLATION_MODE", "online")

    def mock_get(_url, *, params, timeout):
        assert params["sl"] == "auto"
        assert params["tl"] == "en"
        assert params["q"] == "मुझे कानूनी सहायता चाहिए"
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: [[["I need legal aid", "", None, None]]],
        )

    monkeypatch.setattr(llm_service.requests, "get", mock_get)

    assert service.translate_text("मुझे कानूनी सहायता चाहिए", "auto", "en") == "I need legal aid"


def test_translate_text_skips_english_questions_for_retrieval(monkeypatch):
    service = llm_service.LLMService()

    def fail_translation(*_args, **_kwargs):
        raise AssertionError("ASCII English questions should not be translated")

    monkeypatch.setattr(llm_service.requests, "get", fail_translation)

    question = "My employer withheld wages. What can I do?"
    assert service.translate_text(question, "auto", "en") == question


def test_translation_error_log_does_not_include_source_text(monkeypatch, caplog):
    service = llm_service.LLMService()
    monkeypatch.setattr(llm_service, "TRANSLATION_MODE", "online")

    def mock_get(*_args, **_kwargs):
        raise llm_service.requests.HTTPError(
            "429 Too Many Requests for URL containing sensitive legal text",
            response=SimpleNamespace(status_code=429),
        )

    monkeypatch.setattr(llm_service.requests, "get", mock_get)

    with caplog.at_level(logging.WARNING), pytest.raises(llm_service.TranslationUnavailableError):
        service._translate_if_needed("sensitive legal text", "hi")

    assert "sensitive legal text" not in caplog.text
    assert "status=429" in caplog.text
