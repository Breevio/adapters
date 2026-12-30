"""Run a pinned native scenario in its separate disposable Docker evaluation container."""
import json
import os
from pathlib import Path
import runpy
import sys

from .sii_history import monitor_bridge, native_sdk_compat


def report_files(root):
    """Only consider official model-directory outputs, never pre-existing reports."""
    reports = {}
    for path in root.glob("*/meta_eval.json"):
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            continue
        info = path.stat()
        reports[str(path)] = (info.st_mtime_ns, info.st_size)
    return reports


def main():
    if not Path("/.dockerenv").exists() or len(sys.argv) < 3:
        raise SystemExit("Usage (inside native Docker container): native_checked RECEIPT eval_task.py [args]")
    receipt, script = map(Path, sys.argv[1:3])
    if not script.is_absolute() or script.name != "eval_task.py":
        raise SystemExit("Expected absolute path to the pinned native eval_task.py")
    before = report_files(script.parent)
    log = receipt.open("x", encoding="utf-8")
    native_sdk_compat()
    audit = monitor_bridge()
    sys.argv = [str(script), *sys.argv[3:]]
    sys.path.insert(0, str(script.parent))
    os.chdir(script.parent)
    status = 0
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as exc:
        status = 0 if exc.code in (None, 0) else 1
    except BaseException:
        status = 1
        raise
    finally:
        # A native exception, absent bridge, or incomplete request is invalid even
        # if the evaluator catches the exception or writes a numeric score.
        fresh_report = any(before.get(path) != stamp
                           for path, stamp in report_files(script.parent).items())
        valid = audit.valid and status == 0 and fresh_report
        print(json.dumps({"sii_failure_codes": list(audit), "bridge_started": audit.started,
                          "query_requests": audit.requests, "completed_queries": audit.completed,
                          "native_exit_code": status, "fresh_report": fresh_report,
                          "valid": valid, "provider_failed": not audit.valid}), file=log)
        log.close()
        if not valid:
            raise SystemExit(75)



if __name__ == "__main__":
    main()
