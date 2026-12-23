from pathlib import Path
import json
import re

from app.config import settings
from app.providers import PROVIDER_ID_PATTERN


_BUILTIN_PATTERNS: dict[str, str] = {
    "code_action": (
        r"\b(?:implement|write\s+code|generate\s+code|debug|fix|refactor|review|"
        r"build|compile|migrate|add|modify|update|remove|optimize|"
        r"run\s+(?:the\s+)?(?:tests?|pytest|unittest|build|compile))\b|"
        r"编写|写代码|生成代码|实现|修复|调试|重构|审查|修改|新增|添加|迁移|编译|优化|运行"
    ),
    "code_creation_request": (
        r"\b(?:write|create|generate|develop)\b.{0,80}\b"
        r"(?:code|script|function|class|module|program|component|endpoint)\b|"
        r"(?:编写|写|创建|生成|开发).{0,40}(?:代码|脚本|函数|类|模块|程序|组件|接口)"
    ),
    "code_context": (
        r"\b(?:code|script|source|repository|repo|function|class|module|api|endpoint|"
        r"database|schema|migration|bug|stack\s*trace|traceback|exception|compiler|"
        r"package|dependency|javascript|typescript|python|rust|golang|java|sql|html|"
        r"css|react|fastapi|docker|pytest|unittest|tests?|pull\s+request|build|"
        r"failing|fails|broken|issue)\b|"
        r"代码|脚本|程序|仓库|项目|函数|类|模块|接口|数据库|迁移|缺陷|错误|异常|堆栈|"
        r"编译|依赖|测试|前端|后端|组件|接口|部署"
    ),
    "code_file_or_trace": (
        r"```|(?:^|\s)[\w./-]+\.(?:py|pyi|js|jsx|ts|tsx|go|rs|java|kt|c|cc|cpp|h|hpp|"
        r"cs|rb|php|sql|html|css|json|ya?ml)(?:[:#]\d+)?\b|"
        r"traceback \(most recent call last\)|\bat line \d+\b"
    ),
    "mixed_request_separator": (
        r"\s+(?:and(?:\s+also|\s+then)?|also|additionally|plus)\s+|"
        r"[,!?;，。！？；]+\s*|\.(?=\s+)|同时|另外|然后|并且|还要"
    ),
}
DEFAULT_MAX_MIXED_REQUEST_STEPS = 8
MODEL_ROUTE_KEYS = ("name", "pattern", "provider", "model", "tier")
MODEL_ROUTE_TIERS = ("auto", "standard", "high", "max")
ALLOWED_RULE_KEYS = (*_BUILTIN_PATTERNS, "max_mixed_request_steps", "model_routes")


def _compile_rule(name: str, pattern: str, source: str) -> re.Pattern[str]:
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise RuntimeError(f"Routing rule '{name}' in {source} is not a valid regex: {exc}") from exc


def _compile_model_routes(value: object, source: str) -> list[dict[str, object]]:
    """Vendor/model routing rules are ordered, and an unusable entry fails at import.

    A rule that silently did nothing would send traffic to a provider nobody chose.
    """
    if not isinstance(value, list):
        raise RuntimeError(f"Routing rule 'model_routes' in {source} must be a list, got {type(value).__name__}")
    routes: list[dict[str, object]] = []
    for index, item in enumerate(value):
        where = f"model_routes[{index}] in {source}"
        if not isinstance(item, dict):
            raise RuntimeError(f"{where} must be an object, got {type(item).__name__}")
        unknown = sorted(set(item) - set(MODEL_ROUTE_KEYS))
        if unknown:
            raise RuntimeError(f"{where} has unknown keys {unknown}; allowed keys are {list(MODEL_ROUTE_KEYS)}")
        name = item.get("name")
        pattern = item.get("pattern")
        provider = item.get("provider")
        if not isinstance(name, str) or not name.strip():
            raise RuntimeError(f"{where} needs a non-empty 'name'")
        if not isinstance(pattern, str) or not pattern.strip():
            raise RuntimeError(f"{where} (rule '{name}') needs a non-empty 'pattern'")
        if not isinstance(provider, str) or not PROVIDER_ID_PATTERN.fullmatch(provider.strip()):
            raise RuntimeError(
                f"{where} (rule '{name}') needs a 'provider' that is a valid provider id "
                "(lowercase letters, digits, '_' or '-')"
            )
        for key in ("model", "tier"):
            field_value = item.get(key)
            if field_value is None:
                continue
            if not isinstance(field_value, str) or not field_value.strip():
                raise RuntimeError(f"{where} (rule '{name}') has an empty '{key}'")
        tier = item.get("tier")
        if isinstance(tier, str) and tier.strip() not in MODEL_ROUTE_TIERS:
            raise RuntimeError(
                f"{where} (rule '{name}') has tier '{tier}'; allowed tiers are {list(MODEL_ROUTE_TIERS)}"
            )
        try:
            compiled = re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            raise RuntimeError(f"{where} (rule '{name}') is not a valid regex: {exc}") from exc
        routes.append(
            {
                "name": name.strip(),
                "pattern": compiled,
                "provider": provider.strip(),
                "model": (item.get("model").strip() if isinstance(item.get("model"), str) else None),
                "tier": (tier.strip() if isinstance(tier, str) else None),
            }
        )
    return routes


def _load_rules() -> dict[str, object]:
    """Build the router from ROUTING_RULES_FILE, or from the built-in patterns.

    A configured file that is missing, malformed or only partly valid raises during import:
    silently ignoring it would route traffic on patterns nobody asked for.
    """
    rules: dict[str, object] = {
        name: _compile_rule(name, pattern, "built-in defaults") for name, pattern in _BUILTIN_PATTERNS.items()
    }
    rules["max_mixed_request_steps"] = DEFAULT_MAX_MIXED_REQUEST_STEPS
    rules["model_routes"] = []
    path = (settings.routing_rules_file or "").strip()
    if not path:
        return rules

    source = Path(path)
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError(f"ROUTING_RULES_FILE points to a missing file: {source}") from exc
    except OSError as exc:
        raise RuntimeError(f"ROUTING_RULES_FILE is not readable: {source} ({exc})") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ROUTING_RULES_FILE is not valid JSON: {source} ({exc})") from exc
    if not isinstance(raw, dict):
        raise RuntimeError(f"ROUTING_RULES_FILE must contain a JSON object, got {type(raw).__name__}: {source}")
    unknown = sorted(set(raw) - set(ALLOWED_RULE_KEYS))
    if unknown:
        raise RuntimeError(
            f"ROUTING_RULES_FILE {source} has unknown keys {unknown}; allowed keys are {list(ALLOWED_RULE_KEYS)}"
        )

    for name in _BUILTIN_PATTERNS:
        if name not in raw:
            continue
        value = raw[name]
        if not isinstance(value, str):
            raise RuntimeError(f"Routing rule '{name}' in {source} must be a string, got {type(value).__name__}")
        rules[name] = _compile_rule(name, value, str(source))
    if "max_mixed_request_steps" in raw:
        value = raw["max_mixed_request_steps"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 2:
            raise RuntimeError(
                f"Routing rule 'max_mixed_request_steps' in {source} must be an integer >= 2, got {value!r}"
            )
        rules["max_mixed_request_steps"] = value
    if "model_routes" in raw:
        rules["model_routes"] = _compile_model_routes(raw["model_routes"], str(source))
    return rules


_RULES = _load_rules()


def select_model_route(prompt: str) -> dict[str, object] | None:
    """First matching vendor/model rule wins; no rules configured means the Agent's own choice."""
    normalized = (prompt or "").strip()
    if not normalized:
        return None
    for route in _RULES["model_routes"]:
        if route["pattern"].search(normalized):
            return route
    return None


def model_route_rules() -> list[dict[str, object]]:
    return [
        {
            "name": route["name"],
            "provider": route["provider"],
            "model": route["model"],
            "tier": route["tier"],
        }
        for route in _RULES["model_routes"]
    ]


def classify_task(prompt: str) -> str:
    """Route implementation/debugging requests to OpenCode, and other requests to Hermes."""
    normalized = prompt.strip()
    if _RULES["code_file_or_trace"].search(normalized):
        return "coding"
    if _RULES["code_creation_request"].search(normalized):
        return "coding"
    if _RULES["code_action"].search(normalized) and _RULES["code_context"].search(normalized):
        return "coding"
    return "assistant"


def max_mixed_request_steps() -> int:
    return _RULES["max_mixed_request_steps"]


def decompose_mixed_request(prompt: str) -> list[dict[str, str]] | None:
    """Split only explicit clauses that independently route to different backends."""
    clauses = [clause.strip(" \t\r\n,，;；。.!?！？") for clause in _RULES["mixed_request_separator"].split(prompt)]
    clauses = [clause for clause in clauses if clause]
    routes = [classify_task(clause) for clause in clauses]
    if "assistant" not in routes or "coding" not in routes:
        return None

    plan: list[dict[str, str]] = []
    for route, clause in zip(routes, clauses):
        if plan and plan[-1]["route"] == route:
            plan[-1]["prompt"] += f"\n{clause}"
        else:
            plan.append({"route": route, "prompt": clause})
    return plan if 2 <= len(plan) <= max_mixed_request_steps() else None
