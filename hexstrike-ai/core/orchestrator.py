"""Task orchestration with dependency handling for modules and agents."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Sequence

from core.context import AnalysisContext
from core.exceptions import HexStrikeError


@dataclass
class Task:
    """One unit of work. Dependencies must be completed before it runs."""

    name: str
    run: Callable[[AnalysisContext], Any]
    depends_on: Sequence[str] = ()
    optional: bool = False
    description: str = ""


@dataclass
class TaskOutcome:
    name: str
    status: str  # completed | failed | skipped
    duration: float = 0.0
    error: str | None = None
    result: Any = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "duration": round(self.duration, 3),
            "error": self.error,
        }


@dataclass
class OrchestrationResult:
    outcomes: List[TaskOutcome] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return all(outcome.status != "failed" for outcome in self.outcomes)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "tasks": [outcome.to_dict() for outcome in self.outcomes],
            "completed": [o.name for o in self.outcomes if o.status == "completed"],
            "failed": [o.name for o in self.outcomes if o.status == "failed"],
            "skipped": [o.name for o in self.outcomes if o.status == "skipped"],
        }


class Orchestrator:
    """Runs tasks in dependency order and shares one analysis context."""

    def __init__(self, *, fail_fast: bool = False, logger: logging.Logger | None = None) -> None:
        self.fail_fast = fail_fast
        self.logger = logger or logging.getLogger("hexstrike.orchestrator")

    @staticmethod
    def _order(tasks: Sequence[Task]) -> List[Task]:
        by_name = {task.name: task for task in tasks}
        if len(by_name) != len(tasks):
            raise ValueError("Duplicate task names in orchestration plan")
        ordered: List[Task] = []
        visited: Dict[str, int] = {}

        def visit(name: str, trail: List[str]) -> None:
            state = visited.get(name, 0)
            if state == 2:
                return
            if state == 1:
                raise ValueError(f"Circular dependency: {' -> '.join(trail + [name])}")
            task = by_name.get(name)
            if task is None:
                raise ValueError(f"Unknown dependency: {name}")
            visited[name] = 1
            for dep in task.depends_on:
                visit(dep, trail + [name])
            visited[name] = 2
            ordered.append(task)

        for task in tasks:
            visit(task.name, [])
        return ordered

    def run(self, tasks: Sequence[Task], context: AnalysisContext) -> OrchestrationResult:
        result = OrchestrationResult()
        status: Dict[str, str] = {}
        ordered = self._order(tasks)
        for task in ordered:
            if self.fail_fast and any(outcome.status == "failed" for outcome in result.outcomes):
                break
            blocking = [
                dep for dep in task.depends_on if status.get(dep) in ("failed", "skipped")
            ]
            if blocking:
                outcome = TaskOutcome(
                    name=task.name,
                    status="skipped",
                    error=f"Dependency not completed: {', '.join(blocking)}",
                )
                status[task.name] = outcome.status
                result.outcomes.append(outcome)
                context.note(f"Task '{task.name}' skipped: {outcome.error}")
                continue

            started = time.monotonic()
            try:
                value = task.run(context)
                outcome = TaskOutcome(
                    name=task.name,
                    status="completed",
                    duration=time.monotonic() - started,
                    result=value,
                )
            except HexStrikeError as exc:
                outcome = TaskOutcome(
                    name=task.name,
                    status="failed",
                    duration=time.monotonic() - started,
                    error=exc.message,
                )
            except Exception as exc:  # unexpected errors still get recorded
                outcome = TaskOutcome(
                    name=task.name,
                    status="failed",
                    duration=time.monotonic() - started,
                    error=f"{type(exc).__name__}: {exc}",
                )
            status[task.name] = outcome.status
            result.outcomes.append(outcome)
            level = logging.ERROR if outcome.status == "failed" else logging.INFO
            self.logger.log(
                level,
                "task_finished",
                extra={
                    "event": "task_finished",
                    "task": task.name,
                    "status": outcome.status,
                    "duration": round(outcome.duration, 3),
                },
            )
        return result
