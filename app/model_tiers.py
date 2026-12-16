import re
from dataclasses import dataclass

from app.providers import ModelProviderError, ProviderCredentials


_MAX_COMPLEXITY = re.compile(
    r"\b(?:architecture|redesign|root cause|security audit|comprehensive review|"
    r"across (?:the )?(?:repository|codebase|modules)|multi[- ]file|"
    r"long[- ]horizon|end[- ]to[- ]end)\b|"
    r"架构|系统设计|根因|安全审计|全面审查|跨(?:文件|模块|仓库)|多步骤|端到端|整体重构",
    re.IGNORECASE,
)
_HIGH_COMPLEXITY = re.compile(
    r"\b(?:analy[sz]e|compare|evaluate|trade[- ]?offs|plan|step[- ]by[- ]step|"
    r"reason through|explain why|investigate|review)\b|"
    r"分析|比较|评估|权衡|规划|分步骤|解释原因|调查|审查",
    re.IGNORECASE,
)
_SUPPORTED_MODEL_PATTERNS = {
    "openai": re.compile(r"^(?:o[134](?:-|$)|gpt-(?:5|6)(?:[.-]|$))", re.IGNORECASE),
    "qwen": re.compile(
        r"^(?:qwen4-|qwen3\.(?:6|7|8)-)",
        re.IGNORECASE,
    ),
    "deepseek": re.compile(r"^deepseek-(?:v4|flash)", re.IGNORECASE),
}


@dataclass(frozen=True)
class ModelTierDecision:
    tier: str
    reason: str


def _auto_tier(prompt: str) -> ModelTierDecision:
    if _MAX_COMPLEXITY.search(prompt) or len(prompt) >= 1800:
        return ModelTierDecision(
            "max",
            "检测到架构、根因、跨模块或超长任务信号",
        )
    if _HIGH_COMPLEXITY.search(prompt) or len(prompt) >= 500:
        return ModelTierDecision(
            "high",
            "检测到分析、比较、规划或较长任务信号",
        )
    return ModelTierDecision("standard", "简单直接的单步任务")


def _supports_effort(provider: str, model: str) -> bool:
    pattern = _SUPPORTED_MODEL_PATTERNS.get(provider)
    return bool(pattern and pattern.search(model))


def select_model_tier(
    requested_tier: str,
    prompt: str,
    provider: ProviderCredentials,
    model: str,
) -> ModelTierDecision:
    decision = (
        _auto_tier(prompt)
        if requested_tier == "auto"
        else ModelTierDecision(requested_tier, "用户手动指定")
    )
    if decision.tier == "standard":
        return decision
    if _supports_effort(provider.provider, model):
        return decision
    if requested_tier == "auto":
        return ModelTierDecision(
            "standard",
            f"当前模型 {model} 未确认支持 reasoning_effort；自动退回模型默认推理档位",
        )
    raise ModelProviderError(
        f"Model {model} on provider {provider.provider} is not known to support "
        f"the {decision.tier} reasoning_effort tier"
    )


def model_parameters_for_tier(
    parameters: dict[str, object],
    decision: ModelTierDecision,
) -> dict[str, object]:
    result = dict(parameters)
    result.pop("reasoning_effort", None)
    if decision.tier in ("high", "max"):
        result["reasoning_effort"] = decision.tier
    return result
