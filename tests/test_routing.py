import pytest

from app.routing import classify_task, decompose_mixed_request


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
    ],
)
def test_classify_task(prompt, expected):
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


def test_mixed_request_decomposition_avoids_same_route_and_multi_switch_prompts():
    assert decompose_mixed_request("Fix app.py and add a regression test") is None
    assert decompose_mixed_request(
        "Explain routing, fix app.py, and explain the change"
    ) is None
