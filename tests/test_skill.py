import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from docx import Document

SKILL = Path(__file__).resolve().parents[1] / ".agents/skills/quarto-paper"


@pytest.mark.parametrize("kind", ["paper", "book", "svg"])
def test_standalone_example(tmp_path, kind):
    skill = shutil.copytree(SKILL, tmp_path / "skill")
    target = tmp_path / "draft"
    args = [sys.executable, str(skill / "scripts/start.py"), kind, str(target)]
    subprocess.run(args, cwd=tmp_path, check=True)
    Document(target / "reference.docx")
    files = list(target.glob("*.qmd"))
    if kind == "book":
        files.append(target / "_quarto.yml")
    text = "\n".join(f.read_text("utf8") for f in files)
    assert "reference-doc: reference.docx" in text
    assert "enabled: false" in text
    for name in re.findall(r"!\[.*?\]\(([^)]+)\)", text):
        assert (target / name).is_file()
    keys = re.findall(r"\{#([\w-]+)", text)
    assert len(set(keys)) == len(keys)
    assert set(re.findall(r"@((?:tbl|fig|eq|sec)-[\w-]+)", text)) <= set(keys)
    if kind == "book":
        assert (target / "sources.bib").is_file()
        assert len(files) == 5
    files[0].write_text("不可覆盖", encoding="utf8")
    assert (
        subprocess.run(args, cwd=tmp_path, capture_output=True, check=False).returncode
        != 0
    )
    assert files[0].read_text("utf8") == "不可覆盖"


def test_references_stay_in_skill():
    for path in [*SKILL.rglob("*.md"), *SKILL.rglob("*.html")]:
        text = re.sub(
            r"^```.*?^```", "", path.read_text("utf8"), flags=re.MULTILINE | re.DOTALL
        )
        if path.suffix == ".md":
            text = re.sub(r"`[^`]*`", "", text)
            links = re.findall(r"\]\(([^)]+)\)", text)
        else:
            links = re.findall(r'(?:href|src)="([^"]+)"', text)
        for link in links:
            if link.startswith(("https://", "http://", "#")):
                continue
            target = (path.parent / link.split("#")[0]).resolve()
            assert target.is_relative_to(SKILL) and target.exists(), (path, link)
