"""Tests for the Makefile: the service files are written for whichever clone runs it, from any directory,
and an old install's link into the repo is replaced without touching the repo's file. Needs `make`."""
import os
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SERVICES = ["anki-mandarin-bot", "anki-mandarin-web"]


def make(*args, cwd="/"):
    return subprocess.run(["make", "-s", "-C", str(REPO), *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def test_the_services_are_written_for_this_clone_from_anywhere():
    with tempfile.TemporaryDirectory() as units:
        make("units", f"UNITS_DIR={units}", "PYTHON=/opt/py/bin/python3", cwd=tempfile.gettempdir())
        for name in SERVICES:
            text = (Path(units) / f"{name}.service").read_text()
            assert f"WorkingDirectory={REPO}\n" in text
            assert "ExecStart=/opt/py/bin/python3 scripts/study/" in text
            assert "@REPO@" not in text and "@PYTHON@" not in text    # every placeholder filled in


def test_an_old_link_into_the_repo_is_replaced_and_the_repo_file_kept():
    template = REPO / "scripts/study/anki-mandarin-web.service"
    before = template.read_text()
    with tempfile.TemporaryDirectory() as units:
        link = Path(units) / "anki-mandarin-web.service"
        os.symlink(template, link)
        make("units", f"UNITS_DIR={units}")
        assert not link.is_symlink() and f"WorkingDirectory={REPO}" in link.read_text()
    assert template.read_text() == before and "@REPO@" in before


def test_a_units_folder_linked_into_a_git_repository_is_refused():
    """stow can make ~/.config/systemd/user a link into the dotfiles: the services must not land there."""
    with tempfile.TemporaryDirectory() as tmp:
        dotfiles = Path(tmp) / "dotfiles"
        units = dotfiles / "systemd" / "user"
        units.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(dotfiles)], check=True)
        link = Path(tmp) / "user"
        os.symlink(units, link)
        result = subprocess.run(["make", "-s", "-C", str(REPO), "units", f"UNITS_DIR={link}"], capture_output=True, text=True)
        assert result.returncode != 0 and "inside the Git repository" in result.stdout + result.stderr
        assert list(units.iterdir()) == []                          # nothing was written


def test_the_templates_name_no_place():
    for name in SERVICES:
        text = (REPO / f"scripts/study/{name}.service").read_text()
        assert "WorkingDirectory=@REPO@" in text and "ExecStart=@PYTHON@ " in text
        assert "/home/" not in text and "Programming" not in text


def test_a_backup_goes_to_the_backups_folder_and_skips_temporary_files():
    plan = subprocess.run(["make", "-n", "-C", str(REPO), "backup", "BACKUPS=/b/anki"], cwd="/",
                          capture_output=True, text=True, check=True).stdout
    assert "mkdir -p /b/anki" in plan and '"/b/anki/data-' in plan
    assert f"-C {REPO} --exclude=data/tmp_pages --exclude=data/lesson.lock data" in plan


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        fn()
    print(f"{len(tests)} passed")
