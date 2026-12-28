"""Run the selected linter against visible first-party files."""

import os
from pathlib import Path
import re
import subprocess
import sys

from ci_changes import CPP, shell_dialect

# Freeze existing formatting debt, including the byte-pinned measurement sources.
BASELINE = "0a696e265a2de63f12d54835e8dab797ec9c9808"


def git_names(*args):
    return {
        Path(os.fsdecode(name))
        for name in subprocess.check_output(["git", *args]).split(b"\0")
        if name
    }


def run(*args):
    subprocess.run(args, check=True)


def format_files(files, python):
    legacy = git_names("ls-tree", "-rz", "--name-only", BASELINE)
    for path in files:
        command = (
            ["ruff", "format", "--no-cache", "--check"]
            if python
            else ["clang-format", "--dry-run", "--Werror"]
        )
        if path not in legacy:
            run(*command, "--", path)
            continue
        diff = subprocess.check_output(
            [
                "git",
                "--literal-pathspecs",
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--text",
                "--no-color",
                "-U0",
                BASELINE,
                "--",
                path,
            ]
        )
        for start, count in re.findall(rb"^@@ -[0-9,]+ \+(\d+)(?:,(\d+))? @@", diff, re.M):
            first, size = int(start), int(count or 1)
            if size:
                if python:
                    run(*command, "--range", f"{first}-{first + size}", "--", path)
                else:
                    run(*command, f"--lines={first}:{first + size - 1}", "--", path)


def main(check):
    files = sorted(
        path
        for path in git_names("ls-files", "-zco", "--exclude-standard")
        if not path.is_symlink() and path.is_file()
    )
    if check == "python":
        sources = [path for path in files if path.suffix in {".py", ".pyi"}]
        run("ruff", "check", "--no-cache", "--", *sources)
        format_files(sources, True)
    elif check == "c":
        format_files([path for path in files if path.suffix.lower() in CPP], False)
    elif check == "yaml":
        general = [
            path
            for path in files
            if path.suffix in {".yml", ".yaml"} and not path.is_relative_to(".github/workflows")
        ]
        run("yamllint", "--strict", "--", ".yamllint", *general)
    elif check == "shell":
        for path in files:
            with path.open("rb") as stream:
                dialect = shell_dialect(str(path), stream.read(4096))
            if dialect:
                run("shellcheck", "-s", dialect, "--", path)
                run(
                    "shfmt",
                    "-ln",
                    {"sh": "posix", "dash": "posix", "ksh": "mksh"}.get(dialect, dialect),
                    "-i",
                    "2",
                    "-d",
                    "--",
                    path,
                )
    else:
        raise ValueError("unknown linter")


if __name__ == "__main__":
    main(sys.argv[1])
