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
  for (const levels of [[], ["junior", "lead"]])
    if (key !== "custom") out[key + levels.length] = b.buildConfig({...p, levels});
out.mixed = b.buildConfig(b.combine(["frontend", "accounting"]));
out.custom = b.buildConfig({name: "", titles: b.splitList(" Accountant، bookkeeper,,accountant "), skills: [], levels: ["junior"]});
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_wizard_configs_are_valid():
    result = subprocess.run(["node", "-e", SCRIPT, str(BUILDER)], capture_output=True, text=True, check=True)
    configs = json.loads(result.stdout)
    assert set(configs.pop("countries")) <= set(COUNTRIES)
    assert len(configs) > 80
    for name, overrides in configs.items():
        config = merge_config(overrides)
        assert "" not in config["title_keywords"] and len(config["skills"]) >= 5 or name == "custom", name
        if not name.startswith("seo"):
            assert "seo" not in json.dumps(config).lower(), name
    assert configs["mixed"]["title_keywords"][:3] == ["frontend", "accountant", "react"]
    assert configs["custom"]["title_keywords"] == ["accountant", "bookkeeper"]
    assert configs["custom"]["name"] == "Accountant"
