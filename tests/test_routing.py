import json

import pytest

from app import routing
from app.routing import classify_task, decompose_mixed_request, model_route_rules, select_model_route


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("Hello, can you help me plan a trip?", "assistant"),
        ("Explain Python to a beginner", "assistant"),
        ("Fix the bug in app/routes/tasks.py", "coding"),
        ("Please implement an API endpoint for agent routing", "coding"),
        ("Fix the failing tests", "coding"),
        ("Run pytest for this project", "coding"),
        ("帮我写一段代码，实现任务路由", "coding"),
        ("请解释一下数据库索引", "assistant"),
        ("Write a Python script to merge CSV files", "coding"),
        ("Create a React component that validates email addresses", "coding"),
        ("Please debug this failing build", "coding"),
        ("Build a Docker image for the service", "coding"),
        ("请写一个 Python 脚本整理文件", "coding"),
        ("创建一个 React 组件显示用户资料", "coding"),
        ("Write an article about Python for beginners", "assistant"),
        ("Plan a weekend trip and recommend local food", "assistant"),
        ("What does a Python virtual environment do?", "assistant"),
        ("请用简单的话解释 Docker 镜像", "assistant"),
        ("帮我规划一次周末旅行", "assistant"),
    ],
)
def test_classify_task_on_curated_english_and_chinese_cases(prompt, expected):
    assert classify_task(prompt) == expected


@pytest.mark.parametrize(
    ("prompt", "expected_routes"),
    [
        (
            "Explain HTTP caching and add a cache header to app.py",
            ["assistant", "coding"],
        ),
        (
            "Fix the bug in app.py, then explain the root cause",
            ["coding", "assistant"],
        ),
        (
            "解释一下任务队列，同时修改 app/routes/tasks.py",
            ["assistant", "coding"],
        ),
    ],
)
def test_decompose_explicit_mixed_requests(prompt, expected_routes):
    plan = decompose_mixed_request(prompt)
    assert plan is not None
    assert [step["route"] for step in plan] == expected_routes


def test_mixed_request_decomposition_avoids_same_route_prompts():
    assert decompose_mixed_request("Fix app.py and add a regression test") is None


def test_mixed_request_decomposition_supports_multiple_route_switches():
    plan = decompose_mixed_request(
        "Explain routing, fix app.py, and explain the change"
    )
    assert plan is not None
    assert [step["route"] for step in plan] == [
        "assistant",
        "coding",
        "assistant",
    ]


def test_mixed_request_decomposition_caps_execution_steps():
    assert decompose_mixed_request(
        "Explain routing, fix app.py, explain the root cause, add a test to tests/test.py, "
        "summarize the test, update app.py, explain the update, update docs/index.ts, "
        "and summarize the documentation"
    ) is None


# --------------------------------------------------------------------------- #
# Vendor/model routing rules: ordered, validated at load, and silently doing
# nothing is the failure mode the validation exists to prevent.
# --------------------------------------------------------------------------- #


def _routes(monkeypatch, entries):
    monkeypatch.setitem(routing._RULES, "model_routes", routing._compile_model_routes(entries, "test"))


def test_first_matching_model_route_wins_and_carries_its_selection(monkeypatch):
    _routes(
        monkeypatch,
        [
            {"name": "wide", "pattern": "report", "provider": "qwen", "model": "qwen-plus", "tier": "standard"},
            {"name": "narrow", "pattern": "monthly report", "provider": "deepseek", "model": "deepseek-chat"},
        ],
    )
    assert select_model_route("Write the monthly report") == {
        "name": "wide",
        "pattern": routing._RULES["model_routes"][0]["pattern"],
        "provider": "qwen",
        "model": "qwen-plus",
        "tier": "standard",
    }


def test_model_route_without_a_model_or_tier_defers_to_the_agent(monkeypatch):
    _routes(monkeypatch, [{"name": "vendor-only", "pattern": "audit", "provider": "deepseek"}])
    route = select_model_route("Run the audit")
    assert route["model"] is None
    assert route["tier"] is None


def test_no_model_routes_configured_leaves_the_agents_choice_alone(monkeypatch):
    _routes(monkeypatch, [])
    assert select_model_route("anything at all") is None
    _routes(monkeypatch, [{"name": "r", "pattern": "match", "provider": "qwen"}])
    assert select_model_route("") is None
    assert select_model_route("   ") is None
    assert select_model_route("no hit") is None


def test_model_route_rules_expose_the_selection_without_the_compiled_pattern(monkeypatch):
    _routes(
        monkeypatch,
        [{"name": "r1", "pattern": "alpha", "provider": "openai", "model": "gpt-4.1", "tier": "high"}],
    )
    assert model_route_rules() == [
        {"name": "r1", "provider": "openai", "model": "gpt-4.1", "tier": "high"}
    ]


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        ({"name": "x", "pattern": "a", "provider": "qwen", "extra": 1}, r"unknown keys \['extra'\]"),
        ({"pattern": "a", "provider": "qwen"}, "needs a non-empty 'name'"),
        ({"name": "x", "provider": "qwen"}, "needs a non-empty 'pattern'"),
        ({"name": "x", "pattern": "a"}, "needs a 'provider' that is a valid provider id"),
        ({"name": "x", "pattern": "a", "provider": "Qwen API"}, "needs a 'provider' that is a valid provider id"),
        ({"name": "x", "pattern": "a", "provider": "qwen", "model": "  "}, "has an empty 'model'"),
        ({"name": "x", "pattern": "a", "provider": "qwen", "tier": ""}, "has an empty 'tier'"),
        ({"name": "x", "pattern": "a", "provider": "qwen", "tier": "ultra"}, "has tier 'ultra'"),
        ({"name": "x", "pattern": "(", "provider": "qwen"}, "is not a valid regex"),
    ],
)
def test_an_unusable_model_route_fails_at_load(entry, expected):
    with pytest.raises(RuntimeError, match=expected):
        routing._compile_model_routes([entry], "unit-test")


def test_model_routes_must_be_a_list_of_objects():
    with pytest.raises(RuntimeError, match="must be a list"):
        routing._compile_model_routes({"name": "x"}, "unit-test")
    with pytest.raises(RuntimeError, match="must be an object"):
        routing._compile_model_routes(["qwen/gpt-4.1"], "unit-test")


@pytest.mark.parametrize(
    ("writer", "expected"),
    [
        (lambda path: None, "points to a missing file"),
        (lambda path: path.write_text("{not json", encoding="utf-8"), "not valid JSON"),
        (lambda path: path.write_text("[]", encoding="utf-8"), "must contain a JSON object"),
        (
            lambda path: path.write_text(json.dumps({"unknown_rule": "x"}), encoding="utf-8"),
            "has unknown keys",
        ),
        (
            lambda path: path.write_text(json.dumps({"model_routes": "qwen/gpt-4.1"}), encoding="utf-8"),
            "must be a list",
        ),
    ],
)
def test_a_broken_routing_rules_file_fails_at_load_instead_of_being_ignored(
    tmp_path, monkeypatch, writer, expected
):
    path = tmp_path / "rules.json"
    if writer is not None:
        writer(path)
    monkeypatch.setattr(routing.settings, "routing_rules_file", str(path))
    with pytest.raises(RuntimeError, match=expected):
        routing._load_rules()


def test_the_builtin_rules_load_without_a_rules_file(monkeypatch):
    monkeypatch.setattr(routing.settings, "routing_rules_file", "")
    rules = routing._load_rules()
    assert rules["model_routes"] == []
    assert rules["max_mixed_request_steps"] == routing.DEFAULT_MAX_MIXED_REQUEST_STEPS
