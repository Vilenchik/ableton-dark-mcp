"""Offline optional skill tests. All source and destination trees are temporary."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "installers"))
import install  # noqa: E402


@pytest.fixture
def package(tmp_path, monkeypatch):
    skills = tmp_path / "bundle" / "skills"
    monkeypatch.setattr(install, "SKILL_SOURCE", skills / "darklive")
    source = skills / "dark-electronics"
    (source / "assets").mkdir(parents=True)
    (source / "scripts").mkdir()
    (source / "assets" / "data.bin").write_bytes(b"\x00\xff")
    (source / "SKILL.md").write_bytes(b"---\r\nname: dark-electronics\r\n---\r\n")
    return source


@pytest.fixture
def host(tmp_path):
    return install.Host(home=tmp_path / "home", hostname="test", which=lambda _: None,
                        environ={"CLAUDE_CONFIG_DIR": str(tmp_path / "Claude Code")})


def run(host, *args):
    output = []
    code = install.main(["--no-remote-script", "--no-mcp", *args], host=host,
                        runner=lambda *a, **kw: pytest.fail("unexpected command"),
                        out=output.append)
    return code, "\n".join(output)


@pytest.mark.parametrize("target", ["codex", "claude"])
def test_adjacent_package(host, package, target):
    assert run(host, "--dark-electronics", target)[0] == 1
    assert not host.home.exists()


@pytest.mark.parametrize("target", ["codex", "claude"])
def test_explicit_folder(host, package, target):
    base = (host.home / ".agents" / "skills" if target == "codex"
            else Path(host.env("CLAUDE_CONFIG_DIR")) / "skills")
    dest = base / "dark-electronics"
    args = ("--dark-electronics", target, "--dark-electronics-dir", str(package))
    code, output = run(host, *args, "--dry-run")
    assert code == 0 and "[dry-run]" in output and str(dest) in output
    assert not base.exists() and not host.home.exists()
    assert run(host, *args)[0] == 0
    assert (dest / "assets" / "data.bin").read_bytes() == b"\x00\xff"
    assert (dest / "scripts").is_dir()
    assert (dest / "SKILL.md").read_bytes() == (package / "SKILL.md").read_bytes()
    assert "unchanged: %s" % dest in run(host, *args)[1]
    assert not (host.home / ".darklive").exists()


def test_staged_directory_requires_opt_in(host, package, tmp_path):
    staged = package.rename(tmp_path / "stage with spaces")
    args = ("--dark-electronics-dir", str(staged))
    assert run(host, *args)[0] == 1
    assert run(host, "--dark-electronics", "codex")[0] == 1
    assert not host.home.exists()
    assert run(host, "--dark-electronics", "codex", *args)[0] == 0
    assert (host.home / ".agents/skills/dark-electronics/SKILL.md").is_file()


@pytest.mark.parametrize("entry", [None, b"---\nname: darklive\n---\nname: dark-electronics\n"])
def test_invalid_package(host, package, entry):
    if entry is None:
        (package / "SKILL.md").rename(package / "other.md")
    else:
        (package / "SKILL.md").write_bytes(entry)
    code, output = run(host, "--dark-electronics", "codex", "--dark-electronics-dir", str(package))
    assert code == 1 and "SKILL.md" in output and not host.home.exists()


@pytest.mark.parametrize("change", ["assets/data.bin", "extra.txt", "SKILL.md"])
def test_divergence_preserved(host, package, change):
    args = ("--dark-electronics", "claude", "--dark-electronics-dir", str(package))
    assert run(host, *args)[0] == 0
    dest = install.claude_skills_dir(host) / "dark-electronics"
    (dest / change).write_bytes(b"mine")
    before = install.tree_files(dest)
    for flags in [("--dry-run",), ()]:
        code, output = run(host, *args, *flags)
        assert code == 1 and "left unchanged" in output
        assert install.tree_files(dest) == before


def test_normal_install_keeps_generic_skill_separate(host, package, monkeypatch):
    generic = install.SKILL_SOURCE
    generic.mkdir()
    (generic / "SKILL.md").write_bytes(b"---\nname: darklive\n---\n")
    monkeypatch.setattr(install.Installer, "install_mcp_server", lambda self: "fake-mcp")
    args = ["--no-remote-script", "--no-desktop", "--no-claude-code", "--no-splice"]
    base = install.claude_skills_dir(host)
    assert install.main(args, host=host) == 0
    assert not (base / "dark-electronics").exists()
    archive = install.skill_zip_path(host).read_bytes()
    assert install.main(args + ["--dark-electronics", "claude", "--dark-electronics-dir", str(package)], host=host) == 0
    assert (base / "dark-electronics/SKILL.md").is_file()
    assert (base / "darklive/SKILL.md").read_bytes() == (generic / "SKILL.md").read_bytes()
    assert install.skill_zip_path(host).read_bytes() == archive

def test_generic_joint_install(host, package, monkeypatch, tmp_path):
    calls = []

    def remote(self, path):
        calls.append(path)

    def server(self):
        calls.append("mcp")
        return ("fake-mcp", [])

    monkeypatch.setattr(install.Installer, "install_remote_script", remote)
    monkeypatch.setattr(install.Installer, "install_mcp_server", server)
    scripts = tmp_path / "Remote Scripts"
    scripts.mkdir()
    args = ["--client", "generic", "--dark-electronics", "codex",
            "--dark-electronics-dir", str(package), "--remote-scripts-dir", str(scripts)]
    assert install.main(args, host=host) == 0
    assert calls == [scripts, "mcp"]
    assert install.electronics_tree(host.home / ".agents/skills/dark-electronics") == (
        install.electronics_tree(package))
