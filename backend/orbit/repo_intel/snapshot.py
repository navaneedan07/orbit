"""Materialize only Git-tracked files from the selected baseline."""

import subprocess
import tarfile
import tempfile
from pathlib import Path


def copy_baseline(root: Path, destination: Path) -> None:
    with tempfile.TemporaryFile() as archive:
        subprocess.run(
            ["git", "-c", "core.autocrlf=false", "-C", str(root), "archive", "HEAD"],
            stdout=archive, check=True, timeout=60,
        )
        archive.seek(0)
        with tarfile.open(fileobj=archive) as files:
            for member in files:
                if not (member.isfile() or member.isdir()):
                    raise ValueError(f"Unsupported Git archive entry: {member.name}")
                files.extract(member, destination, filter="data")
