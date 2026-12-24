"""Exercise the local round trip on two identical disposable skills."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def demo(root):
    home = root / "sample home"
    project = root / "sample project"
    for p in [home, project]:
        skill = p / ".agents/skills/sample"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: sample\n---\nExample\n")
        (skill / "asset").write_bytes(bytes(range(256)))
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), CODEX_HOME=str(home / ".codex"))

    def invoke(cmd, *flags):
        return subprocess.check_output(
            [sys.executable, "-B", str(Path(__file__).with_name("detox.py")), cmd, *flags],
            text=True,
            env=env,
        ).strip()

    report = Path(invoke("scan", "--project", project))
    run = report.parent.name
    options = ["--run", run]
    choices = invoke("select", *options, "--item", "1")
    review = [*options, "--selection", choices]
    token = invoke("preview", *review).split()[-1]
    invoke("apply", *review, "--confirm", token)
    if skill.exists():
        raise RuntimeError("Archive failed")
    invoke("undo", *options, "--confirm", token)
    if (skill / "asset").read_bytes() != bytes(range(256)):
        raise RuntimeError("Restore failed")
    result = json.dumps(
        dict(result="archive and undo verified", fixture=True, run=run, report=str(report))
    )
    (root / "demo-result.json").write_text(result)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    if args.keep:
        args.keep.mkdir(parents=True)
        demo(args.keep.resolve())
    else:
        with tempfile.TemporaryDirectory() as t:
            demo(Path(t).resolve())
