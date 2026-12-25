"""Bitta oynadagi qadamlar: bajaradi va keyingi daraxtni tekshiradi."""
from __future__ import annotations

MAX_STEPS = 8
ALLOWED = {"click", "type_text", "press_keys", "scroll", "drag", "open_app", "open_url",
           "page_click", "page_type", "page_scroll", "wait", "look"}


def run_steps(executor, steps) -> dict:
    if not isinstance(steps, list) or not steps:
        return {"status": "error", "message": "run_plan needs a non-empty steps list"}
    if len(steps) > MAX_STEPS:
        return {"status": "error", "message": f"run_plan allows at most {MAX_STEPS} steps"}
    done = []
    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            return {"status": "error", "message": f"step {index} is not an object", "done": done}
        tool = str(step.get("tool") or "")
        if tool not in ALLOWED:
            return {"status": "error", "message": f"step {index} tool {tool} is not allowed", "done": done}
        result = executor.run(tool, step.get("args") or {})
        done.append({"tool": tool, "status": result.get("status")})
        if result.get("dry_run") or result.get("guide"):
            blocked = {"status": "ok", "done": done,
                       "message": result.get("message") or "The action was not performed."}
            if result.get("dry_run"):
                blocked["dry_run"] = True
            if result.get("guide"):
                blocked["guide"] = True
            return blocked
        if result.get("status") != "ok":
            return {"status": result.get("status") or "error",
                    "message": result.get("message") or f"step {index} failed",
                    "done": done}
        check = str(step.get("check") or "").strip()
        if check:
            text = executor.elements_text()
            if check.casefold() not in text.casefold():
                return {"status": "error",
                        "message": f"step {index} check failed: {check}",
                        "done": done}
    return {"status": "ok", "done": done, "message": "Plan finished."}
