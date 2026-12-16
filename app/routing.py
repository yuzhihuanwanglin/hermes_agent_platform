import re


_CODE_ACTION = re.compile(
    r"\b(?:implement|write\s+code|generate\s+code|debug|fix|refactor|review|"
    r"build|compile|migrate|add|modify|update|remove|optimize|"
    r"run\s+(?:the\s+)?(?:tests?|pytest|unittest|build|compile))\b|"
    r"编写|写代码|生成代码|实现|修复|调试|重构|审查|修改|新增|添加|迁移|编译|优化|运行",
    re.IGNORECASE,
)
_CODE_CREATION_REQUEST = re.compile(
    r"\b(?:write|create|generate|develop)\b.{0,80}\b"
    r"(?:code|script|function|class|module|program|component|endpoint)\b|"
    r"(?:编写|写|创建|生成|开发).{0,40}(?:代码|脚本|函数|类|模块|程序|组件|接口)",
    re.IGNORECASE,
)
_CODE_CONTEXT = re.compile(
    r"\b(?:code|script|source|repository|repo|function|class|module|api|endpoint|"
    r"database|schema|migration|bug|stack\s*trace|traceback|exception|compiler|"
    r"package|dependency|javascript|typescript|python|rust|golang|java|sql|html|"
    r"css|react|fastapi|docker|pytest|unittest|tests?|pull\s+request|build|"
    r"failing|fails|broken|issue)\b|"
    r"代码|脚本|程序|仓库|项目|函数|类|模块|接口|数据库|迁移|缺陷|错误|异常|堆栈|"
    r"编译|依赖|测试|前端|后端|组件|接口|部署",
    re.IGNORECASE,
)
_CODE_FILE_OR_TRACE = re.compile(
    r"```|(?:^|\s)[\w./-]+\.(?:py|pyi|js|jsx|ts|tsx|go|rs|java|kt|c|cc|cpp|h|hpp|"
    r"cs|rb|php|sql|html|css|json|ya?ml)(?:[:#]\d+)?\b|"
    r"traceback \(most recent call last\)|\bat line \d+\b",
    re.IGNORECASE,
)
_MIXED_REQUEST_SEPARATOR = re.compile(
    r"\s+(?:and(?:\s+also|\s+then)?|also|additionally|plus)\s+|"
    r"[,!?;，。！？；]+\s*|\.(?=\s+)|同时|另外|然后|并且|还要",
    re.IGNORECASE,
)
MAX_MIXED_REQUEST_STEPS = 8


def classify_task(prompt: str) -> str:
    """Route implementation/debugging requests to OpenCode, and other requests to Hermes."""
    normalized = prompt.strip()
    if _CODE_FILE_OR_TRACE.search(normalized):
        return "coding"
    if _CODE_CREATION_REQUEST.search(normalized):
        return "coding"
    if _CODE_ACTION.search(normalized) and _CODE_CONTEXT.search(normalized):
        return "coding"
    return "assistant"


def decompose_mixed_request(prompt: str) -> list[dict[str, str]] | None:
    """Split only explicit clauses that independently route to different backends."""
    clauses = [clause.strip(" \t\r\n,，;；。.!?！？") for clause in _MIXED_REQUEST_SEPARATOR.split(prompt)]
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
    return plan if 2 <= len(plan) <= MAX_MIXED_REQUEST_STEPS else None
