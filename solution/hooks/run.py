#!/usr/bin/env python3
"""Entry point for every hook: python3 run.py <HookEventName> < hook-input.json

A hook must never break the session, so any error is logged (redacted) and the
hook exits 0 with no output.
"""
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))


def main():
    event = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        inp = json.load(sys.stdin)
    except Exception:
        return 0
    try:
        from nsit import hooks
        handler = hooks.HANDLERS.get(event or inp.get("hook_event_name"))
        if not handler:
            return 0
        out = handler(inp)
        if out:
            sys.stdout.write(json.dumps(out))
    except Exception:
        try:
            from nsit import store
            from nsit.redact import redact
            root = store.project_root(inp.get("cwd"))
            with open(os.path.join(store.state_dir(root), "errors.log"), "a") as f:
                f.write("%s %s\n%s\n" % (store.now_iso(), event, redact(traceback.format_exc())))
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
