import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "tiebreak" / "static"


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_single_tilde_is_a_range_not_strikethrough():
    setup = re.search(r"^marked\.use\(.*$", (STATIC / "app.js").read_text(encoding="utf-8"), re.M).group()
    md = "간극 50~200 µm, 10~50 ms, ~~지움~~"
    js = (f"const marked = require({json.dumps(str(STATIC / 'marked.umd.js'))});\n{setup}\n"
          f"process.stdout.write(marked.parse({json.dumps(md)}))")
    out = subprocess.run(["node", "-"], input=js, capture_output=True, encoding="utf-8", check=True).stdout
    assert out.strip() == "<p>간극 50~200 µm, 10~50 ms, <del>지움</del></p>"
