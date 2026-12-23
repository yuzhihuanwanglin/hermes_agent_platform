"""Coverage for the registry-aware model reference parser added for vendors whose model ids
themselves contain a separator (``<namespace>/<id>``, e.g. OpenRouter).

Every expected value below is written literally rather than computed from ``app.model_ref``, so a
change to the parser cannot silently move the expectation along with it.
"""
import pytest

from app.model_ref import ModelRefError, compose_model_ref, model_segments, parse_model_ref

OPENROUTER = frozenset({"openrouter", "platform"})


def test_registry_known_first_segment_splits_and_keeps_inner_separators():
    ref = parse_model_ref("openrouter/meta-llama/llama-3.1-70b", known_providers=OPENROUTER)
    assert ref.provider == "openrouter"
    assert ref.model == "meta-llama/llama-3.1-70b"
    assert ref.variant is None
    assert ref.text == "openrouter/meta-llama/llama-3.1-70b"


def test_registry_unknown_first_segment_is_read_as_one_bare_model_name():
    ref = parse_model_ref("meta-llama/llama-3.1-70b", known_providers=OPENROUTER)
    assert ref.provider is None
    assert ref.model == "meta-llama/llama-3.1-70b"
    assert ref.text == "meta-llama/llama-3.1-70b"


def test_without_a_registry_two_separators_are_still_refused_positionally():
    with pytest.raises(ModelRefError) as caught:
        parse_model_ref("openrouter/meta-llama/llama-3.1-70b")
    assert "more than one '/' separator" in str(caught.value)


def test_registry_mode_refuses_an_empty_segment_around_the_separator():
    with pytest.raises(ModelRefError) as caught:
        parse_model_ref("openrouter//llama-3", known_providers=OPENROUTER)
    assert "empty segment around '/'" in str(caught.value)


def test_registry_mode_still_splits_the_variant_off_the_last_segment():
    ref = parse_model_ref("openrouter/meta-llama/llama-3#free", known_providers=OPENROUTER)
    assert ref.provider == "openrouter"
    assert ref.model == "meta-llama/llama-3"
    assert ref.variant == "free"
    assert ref.text == "openrouter/meta-llama/llama-3#free"


def test_bare_model_is_untouched_by_registry_mode():
    ref = parse_model_ref("gpt-4o-mini", known_providers=OPENROUTER)
    assert (ref.provider, ref.model, ref.variant) == (None, "gpt-4o-mini", None)


def test_surrounding_whitespace_does_not_change_the_canonical_text():
    ref = parse_model_ref("  openrouter/meta-llama/llama-3  ", known_providers=OPENROUTER)
    assert ref.provider == "openrouter"
    assert ref.model == "meta-llama/llama-3"
    assert ref.text == "openrouter/meta-llama/llama-3"


def test_whitespace_inside_a_segment_is_kept_verbatim_and_only_ends_are_trimmed():
    ref = parse_model_ref(" openrouter / meta-llama / llama-3 ", known_providers=OPENROUTER)
    assert ref.provider == "openrouter"
    assert ref.model == "meta-llama / llama-3"
    assert ref.text == "openrouter/meta-llama / llama-3"


def test_empty_and_none_are_refused_naming_the_field():
    for value in ("", "   ", None):
        with pytest.raises(ModelRefError) as caught:
            parse_model_ref(value, field="model", known_providers=OPENROUTER)
        assert caught.value.args[0].startswith("model is empty")


def test_compose_refuses_a_leading_segment_that_contradicts_the_selected_provider():
    with pytest.raises(ModelRefError) as caught:
        compose_model_ref("deepseek", "openrouter/meta-llama/llama-3", known_providers=OPENROUTER)
    assert "contradicts the selected provider 'deepseek'" in str(caught.value)


def test_compose_accepts_an_agreeing_prefix_and_returns_the_canonical_text():
    assert compose_model_ref("openrouter", "openrouter/meta-llama/llama-3", known_providers=OPENROUTER) == (
        "openrouter/meta-llama/llama-3"
    )
    assert compose_model_ref("openrouter", "meta-llama/llama-3", known_providers=OPENROUTER) == (
        "openrouter/meta-llama/llama-3"
    )


def test_model_segments_returns_the_model_with_its_variant_attached():
    assert model_segments("platform/gpt-4o-mini#thinking", known_providers=OPENROUTER) == (
        "platform",
        "gpt-4o-mini#thinking",
    )
    assert model_segments("meta-llama/llama-3", known_providers=OPENROUTER) == (
        None,
        "meta-llama/llama-3",
    )
