from pathlib import Path
from types import SimpleNamespace

import install_offline_language_packs

PROJECT_ROOT = Path(__file__).resolve().parents[1]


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
    english = SimpleNamespace(code="en", get_translation=lambda _target: translation)
    hindi = SimpleNamespace(code="hi")
    monkeypatch.setattr(
        install_offline_language_packs.argostranslate.translate,
        "get_installed_languages",
        lambda: [english, hindi],
    )

    assert install_offline_language_packs.has_installed_translation("en", "hi")


def test_render_build_uses_offline_package_directory():
    render_config = (PROJECT_ROOT / "render.yaml").read_text(encoding="utf-8")

    assert "python install_offline_language_packs.py --langs hi,bn,ur" in render_config
    assert "ARGOS_PACKAGES_DIR" in render_config
    assert "/opt/render/project/src/.argos-packages" in render_config


def test_docker_build_installs_packs_to_runtime_directory():
    dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")

    assert "ARGOS_PACKAGES_DIR=/app/.argos-packages" in dockerfile
    assert "python install_offline_language_packs.py --langs hi,bn,ur" in dockerfile
