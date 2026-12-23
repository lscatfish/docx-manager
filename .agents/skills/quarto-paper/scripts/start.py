"""Create a standalone synthetic Quarto example. Never overwrite an existing project."""

import argparse
import re
from pathlib import Path
from shutil import copyfile

ROOT = Path(__file__).resolve().parents[1]


def create(mode: str, dest: Path):
    writing = ROOT / "templates/writing"
    sources = {
        "reference.docx": ROOT / "templates/format/reference.docx",
        "spaces.lua": ROOT / "scripts/spaces.lua",
    }
    if mode == "paper":
        sources.update(
            {
                "paper.qmd": writing / "paper.qmd",
                "response.png": writing / "response.png",
            }
        )
    elif mode == "book":
        for name in (
            "_quarto.yml",
            "index.qmd",
            "method.qmd",
            "results.qmd",
            "references.qmd",
            "sources.bib",
            "online.csl",
        ):
            sources[name] = writing / "book" / name
        sources["response.png"] = writing / "response.png"
    elif mode == "svg":
        for name in ("flow.qmd", "flow.svg"):
            sources[name] = ROOT / "examples" / name
    else:
        raise ValueError(mode)
    for path in sources.values():
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"缺少可信的模板文件 {path}")
    dest.mkdir(parents=True, exist_ok=False)
    source_references = {
        "paper.qmd": "../format/reference.docx",
        "flow.qmd": "../templates/format/reference.docx",
    }
    for name, path in sources.items():
        target = dest / name
        if name in {*source_references, "_quarto.yml"}:
            text = path.read_text("utf-8")
            if name in source_references:
                text = text.replace(
                    f"reference-doc: {source_references[name]}",
                    "reference-doc: reference.docx",
                )
            text = re.sub(
                r"(?m)^(    path: )(?:\.\./)+scripts/spaces\.lua$",
                r"\1spaces.lua",
                text,
            )
            target.write_text(text, encoding="utf-8", newline="\n")
        else:
            copyfile(path, target)
    (dest / ".gitignore").write_text(
        ".quarto/\n_book/\n*_files/\n*.docx\n!reference.docx\n*.pdf\n*.html\n~$*\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["paper", "book", "svg"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    create(args.mode, args.directory)
    print(args.directory.resolve())
