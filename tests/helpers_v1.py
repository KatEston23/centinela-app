import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

BRIDGE = Path(__file__).resolve().parent / "integration" / "v1_bridge.mjs"


def v1(op: str, payload: Any, *, key: str | None = None) -> Any:
    node = shutil.which("node")
    if node is None:
        pytest.fail("hace falta node para comparar con la v1")
    env = {k: v for k, v in os.environ.items() if k not in ("PWA_KEY", "PWA_KEY_NEW")}
    env["TZ"] = "UTC"
    if key is not None:
        env["PWA_KEY"] = key
    done = subprocess.run([node, str(BRIDGE), op], input=json.dumps(payload), capture_output=True, text=True,
                          env=env, check=True)
    return json.loads(done.stdout)
