import pytest

from app.routing import classify_task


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
