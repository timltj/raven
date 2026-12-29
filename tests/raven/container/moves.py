"""The real `./raven backup` and `./raven restore`, for the containers and volumes of a test."""

import re
import shutil
import subprocess
from pathlib import Path

from tests.conftest import ROOT

PASSWORD = "open 'SESAME' 12\n"
# Beside the script, in place of `docker`: the image is there already.
NO_BUILD = '#!/bin/sh\n[ "$1" = build ] || exec REAL "$@"\n'


class Host:
    """A project folder on a computer. The script in it knows only the names of the test."""

    def __init__(self, folder: Path, image: str, name: str) -> None:
        self.project, programs = folder / "project", folder / "programs"
        for each in (self.project, programs):
            each.mkdir(parents=True)
        script = (ROOT / "raven").read_text()
        for theirs, ours in (
            ("raven-import:local", image),
            ("raven-data", f"{name}-data"),
            ("raven-traces", f"{name}-traces"),  # A restore deletes it.
            ("compose -p raven ", f"compose -p {name} "),
            ("--name raven-backup", f"--name {name}-backup"),
            ("raven-agent", f"{name}-agent"),
            ("raven-exchange", f"{name}-exchange"),  # Of an older Raven: a start deletes these two.
            ("raven-runner:local", f"{name}-runner:local"),
            ("each in raven ", f"each in {name} "),
            (" raven; do", f" {name}; do"),
            ("Running raven ", f"Running {name} "),
        ):
            assert theirs in script
            script = script.replace(theirs, ours)
        # Never the owner's.
        assert not re.search(r"\braven-(data|traces|exchange|agent|runner)\b", script.replace(name, ""))
        (self.project / "raven").write_text(script)
        (programs / "docker").write_text(NO_BUILD.replace("REAL", str(shutil.which("docker"))))
        (programs / "docker").chmod(0o755)
        self._path = f"{programs}:/usr/bin:/bin"

    def run(self, *arguments: str, typed: str) -> None:
        done = subprocess.run(
            ["/bin/sh", self.project / "raven", *arguments],
            check=False,
            capture_output=True,
            text=True,
            input=typed,
            env={"PATH": self._path, "HOME": str(Path.home())},
            timeout=120,
        )
        said = done.stdout + done.stderr
        assert done.returncode == 0, said
        assert "PRIVATE" not in said and "SESAME" not in said
