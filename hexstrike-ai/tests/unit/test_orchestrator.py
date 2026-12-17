import pytest

from core.context import AnalysisContext
from core.exceptions import ValidationError
from core.orchestrator import Orchestrator, Task


def test_tasks_run_in_dependency_order():
    order = []

    def record(name):
        def run(context):
            order.append(name)
            return name

        return run

    orchestrator = Orchestrator()
    result = orchestrator.run(
        [
            Task("third", record("third"), depends_on=("second",)),
            Task("first", record("first")),
            Task("second", record("second"), depends_on=("first",)),
        ],
        AnalysisContext(),
    )
    assert order == ["first", "second", "third"]
    assert result.success
    assert result.to_dict()["completed"] == ["first", "second", "third"]


def test_failed_dependency_skips_children():
    def fail(context):
        raise ValidationError("boom")

    result = Orchestrator().run(
        [Task("parent", fail), Task("child", lambda context: None, depends_on=("parent",))],
        AnalysisContext(),
    )
    statuses = {outcome.name: outcome.status for outcome in result.outcomes}
    assert statuses == {"parent": "failed", "child": "skipped"}
    assert result.success is False


def test_circular_dependency_detected():
    with pytest.raises(ValueError):
        Orchestrator().run(
            [
                Task("a", lambda context: None, depends_on=("b",)),
                Task("b", lambda context: None, depends_on=("a",)),
            ],
            AnalysisContext(),
        )
