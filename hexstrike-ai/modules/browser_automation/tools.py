"""Browser tool interface: one validated entry point for every browser operation.

The operations are in-process Selenium calls, so they are not registered in the
external binary tool registry (`config/tools.yaml`). They expose the same
contract: declared input schema, parameter validation, session validation,
time limits from the WebDriver configuration, structured output and cleanup.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from core import approval as approval_gate
from core.exceptions import ApprovalRequired, BrowserUnavailable, HexStrikeError, ValidationError
from modules.browser_automation.exceptions import (
    BrowserNavigationBlocked,
    BrowserSessionError,
)
from modules.browser_automation.schemas import (
    OPERATIONS,
    OperationSpec,
    operation_metadata,
    validate_script,
    validate_url,
)

if TYPE_CHECKING:  # pragma: no cover
    from modules.browser_automation.module import BrowserAutomationModule

LINE_UNSAFE_PARAMS = ("script",)


class BrowserToolset:
    """Validated operations used by the API, MCP and the agents."""

    def __init__(self, module: "BrowserAutomationModule") -> None:
        self.module = module

    @property
    def manager(self) -> Any:
        return self.module.manager

    # -- schema and validation -------------------------------------------
    def schemas(self) -> List[Dict[str, Any]]:
        return operation_metadata()

    def metadata(self) -> Dict[str, Any]:
        return {
            "operations": self.schemas(),
            "engine": "firefox",
            "webdriver": "geckodriver",
            "framework": "selenium",
            "available": self.manager.available(),
        }

    def _validate(self, spec: OperationSpec, params: Dict[str, Any]) -> Dict[str, Any]:
        specs = spec.spec_map()
        unknown = sorted(set(params) - set(specs))
        if unknown:
            raise ValidationError(
                f"Unknown parameters for {spec.name}: {', '.join(unknown)}",
                details={"allowed": sorted(specs)},
            )
        cleaned: Dict[str, Any] = {}
        for name, parameter in specs.items():
            value = params.get(name)
            if name in LINE_UNSAFE_PARAMS:
                if value in (None, ""):
                    if parameter.required:
                        raise ValidationError(f"Parameter '{name}' is required")
                    continue
                if name == "script":
                    cleaned[name] = validate_script(
                        value, self.module.config.security.max_script_length
                    )
                continue
            cleaned[name] = parameter.validate(value)
        return cleaned

    def _require_approval(self, spec: OperationSpec, context: Any) -> None:
        config = self.module.config.security
        if not spec.sensitive or not config.require_approval_for_sensitive_actions:
            return
        approval_gate.require(
            self.module.settings,
            getattr(context, "approval", None),
            approval_gate.SENSITIVE_BROWSER_ACTION,
        )

    # -- session helpers --------------------------------------------------
    def _session(self, params: Dict[str, Any], context: Any, *, recover: bool = True) -> Any:
        session_id = str(params.get("session_id") or "")
        if not session_id and context is not None:
            session_id = str(getattr(context, "metadata", {}).get("browser_session_id") or "")
        if not session_id:
            raise BrowserSessionError("A session_id is required for this operation")
        session = self.manager.get_session(session_id)
        if recover:
            health = session.health()
            if not health["ok"]:
                session = self.manager.recover_session(session)
        return session

    # -- operations -------------------------------------------------------
    def _op_check(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        return {
            "diagnostics": self.manager.diagnostics(refresh=True),
            "sessions": self.manager.sessions(),
            "operations": [spec.name for spec in OPERATIONS.values()],
        }

    def _op_start(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        headless = params.get("headless")
        scope = getattr(context, "scope", None)
        session = self.manager.start_session(
            scope=scope,
            run_id=getattr(context, "run_id", "") or "",
            headless=headless if headless not in ("", None) else None,
            url=params.get("url") or "",
        )
        if context is not None:
            context.metadata["browser_session_id"] = session.id
            for note in session.notes:
                context.note(note)
        return {
            "session": session.info(),
            "environment": session.metadata,
            "network_capabilities": session.monitor.capabilities(),
        }

    def _op_stop(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        result = self.manager.stop_session(str(params["session_id"]))
        if context is not None and context.metadata.get("browser_session_id") == params["session_id"]:
            context.metadata.pop("browser_session_id", None)
        return result

    def _op_navigate(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        url = validate_url(params.get("url"))
        result = session.navigate(url)
        result["session_id"] = session.id
        return result

    def _op_get_page_info(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        info = session.page_info()
        info["tabs"] = session.tabs()
        return info

    def _op_get_dom(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.controller.dom(
            params.get("selector") or "", params.get("by") or "css",
            params.get("max_chars") or 20000,
        )

    def _op_find_elements(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.controller.find(
            params.get("selector") or "", params.get("by") or "css", params.get("limit") or 25
        )

    def _op_click(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.controller.click(
            params.get("selector") or "", params.get("by") or "css", params.get("wait") or 10
        )

    def _op_fill(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.controller.fill(
            params.get("selector") or "",
            params.get("by") or "css",
            params.get("value") or "",
            bool(params.get("clear", True)),
            bool(params.get("sensitive", False)),
        )

    def _op_submit(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.controller.submit(params.get("selector") or "", params.get("by") or "css")

    def _op_scroll(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.controller.scroll(
            int(params.get("x") or 0), int(params.get("y") or 0),
            params.get("selector") or "", params.get("by") or "css",
        )

    def _op_get_links(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.inspector.links(
            limit=params.get("limit") or 200,
            same_origin_only=bool(params.get("same_origin_only", False)),
        )

    def _op_get_forms(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.inspector.forms(limit=params.get("limit") or 25)

    def _op_get_cookies(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.cookies(include_values=bool(params.get("include_values", False)))

    def _op_get_storage(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.storage(params.get("kind") or "both", params.get("limit") or 25)

    def _op_get_navigation_history(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        entries = session.history_entries(params.get("limit") or 25)
        return {"session_id": session.id, "count": len(entries), "history": entries}

    def _op_get_network_events(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        source = params.get("source") or "all"
        events = session.monitor.events(limit=params.get("limit") or 50, source=source)
        return {
            "session_id": session.id,
            "source": source,
            "capabilities": session.monitor.capabilities(),
            "summary": session.monitor.summary(),
            "count": len(events),
            "events": events,
        }

    def _op_take_screenshot(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        screenshot = session.controller.screenshot(bool(params.get("full_page", False)))
        if context is not None and screenshot.get("path"):
            context.add_artifact(screenshot["path"])
        return screenshot

    def _op_execute_script(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.controller.execute_script(params.get("script") or "")

    def _op_close_tab(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.close_tab(params.get("handle") or "")

    def _op_switch_tab(self, params: Dict[str, Any], context: Any) -> Dict[str, Any]:
        session = self._session(params, context)
        return session.switch_tab(params.get("handle") or "", int(params.get("index", -1)))

    # -- dispatcher -------------------------------------------------------
    def run(self, operation: str, params: Optional[Dict[str, Any]] = None, *,
            context: Any = None, session_id: str = "") -> Dict[str, Any]:
        started = time.monotonic()
        payload = dict(params or {})
        if session_id and "session_id" not in payload:
            payload["session_id"] = session_id
        if ("session_id" not in payload and context is not None
                and isinstance(getattr(context, "metadata", None), dict)):
            fallback = context.metadata.get("browser_session_id")
            if fallback:
                payload["session_id"] = fallback
        spec = OPERATIONS.get((operation or "").strip())
        if spec is None:
            return {
                "operation": operation,
                "success": False,
                "status": "error",
                "session_id": payload.get("session_id"),
                "data": {},
                "error": {
                    "type": "UnknownOperation",
                    "message": f"Unknown browser operation: {operation!r}",
                    "details": {"available": sorted(OPERATIONS)},
                },
                "duration": 0.0,
            }
        handler = getattr(self, f"_op_{spec.name[len('browser_'):]}", None)
        if handler is None:  # pragma: no cover - registrations are complete
            return {
                "operation": spec.name,
                "success": False,
                "status": "error",
                "session_id": payload.get("session_id"),
                "data": {},
                "error": {"type": "NotImplemented", "message": f"{spec.name} has no handler"},
                "duration": 0.0,
            }
        status = "ok"
        data: Dict[str, Any] = {}
        error: Optional[Dict[str, Any]] = None
        success = True
        try:
            cleaned = self._validate(spec, payload)
            self._require_approval(spec, context)
            data = handler(cleaned, context) or {}
        except ApprovalRequired as exc:
            success, status = False, "needs_approval"
            error = {"type": "ApprovalRequired", "message": exc.message, "details": exc.details}
        except (BrowserNavigationBlocked,) as exc:
            success, status = False, "blocked"
            error = {"type": type(exc).__name__, "message": exc.message, "details": exc.details}
        except (ValidationError,) as exc:
            success, status = False, "rejected"
            error = {"type": type(exc).__name__, "message": exc.message, "details": exc.details}
        except (BrowserUnavailable, BrowserSessionError) as exc:
            success, status = False, "error"
            error = {"type": type(exc).__name__, "message": exc.message, "details": exc.details}
        except HexStrikeError as exc:
            success, status = False, "error"
            error = {"type": type(exc).__name__, "message": exc.message, "details": exc.details}
        except Exception as exc:  # never leak a traceback to the caller
            success, status = False, "error"
            error = {"type": type(exc).__name__, "message": str(exc)[:500], "details": {}}
            if self.module.logger is not None:
                self.module.logger.exception(
                    "browser_operation_failed",
                    extra={"event": "browser_operation_failed", "operation": spec.name},
                )
        if context is not None and error is not None:
            context.note(f"Browser operation '{spec.name}' {status}: {error['message']}")
        return {
            "operation": spec.name,
            "success": success,
            "status": status,
            "session_id": payload.get("session_id"),
            "data": data,
            "error": error,
            "duration": round(time.monotonic() - started, 3),
            "limits": {
                "page_load_timeout": self.module.config.selenium.page_load_timeout,
                "script_timeout": self.module.config.selenium.script_timeout,
            },
        }


__all__ = ["BrowserToolset"]
