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
