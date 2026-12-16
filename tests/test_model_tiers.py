import pytest

from app.model_tiers import (
    ModelTierDecision,
    model_parameters_for_tier,
    select_model_tier,
)
from app.providers import ModelProviderError, ProviderCredentials


@pytest.mark.parametrize(
    ("prompt", "expected_tier"),
    [
        ("Hello, what time is it?", "standard"),
        ("Please compare these two options", "high"),
        ("请分析这个架构并定位根因", "max"),
    ],
)
def test_auto_selects_tier_from_prompt_complexity(prompt, expected_tier):
    decision = select_model_tier(
        requested_tier="auto",
        prompt=prompt,
        provider=ProviderCredentials("https://api.openai.com/v1", "key", "openai"),
        model="gpt-5.2",
    )

    assert decision.tier == expected_tier


def test_auto_falls_back_when_model_effort_support_is_unknown():
    decision = select_model_tier(
        requested_tier="auto",
        prompt="Analyze this thoroughly",
        provider=ProviderCredentials(
            "https://api.deepseek.com/v1", "key", "deepseek"
        ),
        model="deepseek-chat",
    )

    assert decision.tier == "standard"
    assert "退回" in decision.reason


def test_manual_tier_rejects_models_without_confirmed_effort_support():
    with pytest.raises(ModelProviderError, match="not known to support"):
        select_model_tier(
            requested_tier="high",
            prompt="Explain this",
            provider=ProviderCredentials(
                "https://api.deepseek.com/v1", "key", "deepseek"
            ),
            model="deepseek-chat",
        )


def test_tier_parameters_override_effort_and_preserve_other_parameters():
    parameters = model_parameters_for_tier(
        {"temperature": 0.2, "reasoning_effort": "low", "thinking_budget": 4096},
        ModelTierDecision("max", "manual"),
    )

    assert parameters == {
        "temperature": 0.2,
        "thinking_budget": 4096,
        "reasoning_effort": "max",
    }

    standard_parameters = model_parameters_for_tier(
        parameters,
        ModelTierDecision("standard", "manual"),
    )
    assert "reasoning_effort" not in standard_parameters
