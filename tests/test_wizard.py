"""The setup page must only produce configs that the bot accepts."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from job_config import merge_config
from job_location import COUNTRIES

BUILDER = Path(__file__).parent.parent / "docs" / "config-builder.js"
SCRIPT = """
const b = require(process.argv[1]);
const out = {countries: Object.keys(b.COUNTRIES)};
for (const [key, p] of Object.entries(b.PRESETS))
  for (const juniorOnly of [true, false])
    if (key !== "custom") out[key + juniorOnly] = b.buildConfig({...p, juniorOnly});
out.custom = b.buildConfig({name: "", titles: b.splitList(" Accountant، bookkeeper,,accountant "), skills: [], juniorOnly: true});
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_wizard_configs_are_valid():
    result = subprocess.run(["node", "-e", SCRIPT, str(BUILDER)], capture_output=True, text=True, check=True)
    configs = json.loads(result.stdout)
    assert set(configs.pop("countries")) <= set(COUNTRIES)
    assert len(configs) == 13
    for name, overrides in configs.items():
        config = merge_config(overrides)
        if not name.startswith("seo"):
            assert "seo" not in json.dumps(config).lower(), name
    assert configs["custom"]["title_keywords"] == ["accountant", "bookkeeper"]
    assert configs["custom"]["name"] == "Accountant"
