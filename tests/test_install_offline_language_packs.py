from types import SimpleNamespace

import install_offline_language_packs


def test_has_installed_translation_requires_a_pair(monkeypatch):
    english = SimpleNamespace(code="en", get_translation=lambda _target: None)
    hindi = SimpleNamespace(code="hi")
    monkeypatch.setattr(
        install_offline_language_packs.argostranslate.translate,
        "get_installed_languages",
        lambda: [english, hindi],
    )

    assert not install_offline_language_packs.has_installed_translation("en", "hi")


def test_has_installed_translation_accepts_an_installed_pair(monkeypatch):
    translation = object()
    english = SimpleNamespace(
        code="en", get_translation=lambda _target: translation
    )
    hindi = SimpleNamespace(code="hi")
    monkeypatch.setattr(
        install_offline_language_packs.argostranslate.translate,
        "get_installed_languages",
        lambda: [english, hindi],
    )

    assert install_offline_language_packs.has_installed_translation("en", "hi")
