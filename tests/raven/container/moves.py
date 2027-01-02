"""The real `./raven backup`, `restore`, `import` and `stop`, for the containers and volumes of a test."""

import re
import shutil
import subprocess
from pathlib import Path

from tests.conftest import ROOT

PASSWORD = "open 'SESAME' 12\n"
# Beside the script, in place of `docker`: the image is there already.
NO_BUILD = '#!/bin/sh\ncase " $* " in *" build "*) ;; *) exec REAL "$@" ;; esac\n'


def script_for(name: str) -> str:
    """`./raven` with the name of a test in its one line, and no name of the owner's Raven anywhere else."""
    script, lines = re.subn(r"^NAME=raven$", f"NAME={name}", (ROOT / "raven").read_text(), flags=re.MULTILINE)
    code = re.sub(r"^ *#.*", "", script.replace(name, ""), flags=re.MULTILINE)
    # Left are the script itself, and the names of the file of a backup and of the folder of a list.
    assert lines == 1 and not re.findall(r"(?<!\./)\braven\b(?!-backup-\$|-import/people)", code)
    return script


class Host:
    """A project folder on a computer. The script in it knows only the names of the test."""

    def __init__(self, folder: Path, name: str) -> None:
        self.project, programs = folder / "project", folder / "programs"
        for each in (self.project, programs):
            each.mkdir(parents=True)
        (self.project / "raven").write_text(script_for(name))
        shutil.copytree(ROOT / "docker", self.project / "docker")
        (programs / "docker").write_text(NO_BUILD.replace("REAL", str(shutil.which("docker"))))
        (programs / "docker").chmod(0o755)
        self.env = {"PATH": f"{programs}:/usr/bin:/bin", "HOME": str(Path.home())}

    def run(self, *arguments: str, typed: str) -> str:
        done = subprocess.run(
            ["/bin/sh", self.project / "raven", *arguments],
            check=False,
            capture_output=True,
            text=True,
            input=typed,
            env=self.env,
            timeout=300,
        )
        said = done.stdout + done.stderr
        assert done.returncode == 0, said
        assert "PRIVATE" not in said and "SESAME" not in said
        return said
