"""Wait until a step issue is done (or a time limit), printing status changes. Scratch, G0."""

from __future__ import annotations

import sys
import time

from paperclip_api import call, client

issue, limit = sys.argv[1], int(sys.argv[2])
last = ""
deadline = time.time() + limit
with client() as c:
    while time.time() < deadline:
        i = call(c, "GET", f"/issues/{issue}")
        assert isinstance(i, dict)
        state = f"{i['status']}"
        if state != last:
            print(time.strftime("%H:%M:%S", time.gmtime()), state, flush=True)
            last = state
        if state in ("done", "cancelled"):
            break
        time.sleep(10)
