"""在已审核的仓库副本中构建公开示例。需要桌面Word。"""
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Pt

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parents[1]
sys.path.insert(0, str(ROOT / ".agents/skills/quarto-paper/scripts"))
import word_report


def arrange(path):
    doc = Document(path)
    for table in doc.tables:
        for row in table.rows:
            props = row._tr.get_or_add_trPr()
            props.append(OxmlElement("w:cantSplit"))
        if len(table.rows) > 1:
            table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for p in doc.paragraphs:
        if p.style.name == "Title":
            p.paragraph_format.space_before = Pt(185)
        if p.style.style_id == "SourceCode":
            p.alignment = 0
        if p.style.style_id == "Bibliography":
            p.alignment = 0
            p.paragraph_format.keep_together = True
            p.paragraph_format.space_after = Pt(5)
        if p.style.style_id == "TableCaption":
            p.paragraph_format.keep_with_next = True
    doc.save(path)


def check_citations(path):
    """核对顺序编码制引文和文末条目，避免把未解析的引用带进交付稿。"""
    doc = Document(path)
    entries = []
    cited = set()
    for p in doc.paragraphs:
        if p.style.name == "Bibliography":
            match = re.match(r"\[(\d+)\]", p.text)
            if not match or any(run.font.superscript for run in p.runs):
                raise ValueError(f"文末编号异常 {p.text[:60]}")
            entries.append(int(match[1]))
            continue
        for match in re.finditer(r"\[([\d,–-]+)\]", p.text):
            for part in match[1].split(","):
                ends = re.split("[–-]", part)
                cited.update(range(int(ends[0]), int(ends[-1]) + 1))
    raised = "".join(doc._element.xpath(
        '//w:r[w:rPr/w:vertAlign[@w:val="superscript"]]/w:t/text()'
    ))
    expected = "".join(
        ref for p in doc.paragraphs if p.style.name != "Bibliography"
        for ref in re.findall(r"\[[\d,–-]+\]", p.text)
    )
    if not entries or raised != expected or sorted(cited) != entries:
        raise ValueError("请检查正文上标、未解析的文献键和文末顺序编号")


def main(name):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("请用字母、数字、连字符或下划线命名输出目录")
    scratch = ROOT / ".scratch"
    scratch.mkdir(exist_ok=True)
    target = scratch / name
    if target.exists():
        raise FileExistsError(target)
    for asset in (SOURCE / "assets/lfs").iterdir():
        if asset.read_bytes().startswith(b"version https://git-lfs"):
            raise ValueError(f"请先执行git lfs pull，缺少原件 {asset.name}")
    with TemporaryDirectory(dir=scratch) as work:
        copy = Path(work) / "book"
        shutil.copytree(SOURCE, copy, ignore=shutil.ignore_patterns(
            "delivery", ".quarto", "_book", "__pycache__", "*_files"))
        subprocess.run(["quarto", "render", "--to", "docx", "--no-execute"],
                       check=True, cwd=copy)
        source = copy / "_book/guide.docx"
        stage = Path(work) / "delivery"
        stage.mkdir()
        dest = stage / "guide.docx"
        word_report.prepare(source, dest, "AI智能体入门与实践指南", False)
        arrange(dest)
        word_report.refresh(dest)
        doc = Document(dest)
        doc.core_properties.last_modified_by = ""
        doc.core_properties.author = ""
        doc.save(dest)
        check_citations(dest)
        if word_report.images(source) - word_report.images(dest):
            raise ValueError("Word排版后图片发生变化")
        images = {hashlib.sha256(p.blob).digest() for p in Document(dest).part.package.parts
                  if p.content_type.startswith("image/")}
        for image in (copy / "assets/lfs").glob("*.png"):
            if hashlib.sha256(image.read_bytes()).digest() not in images:
                raise ValueError(f"图片未原样嵌入 {image.name}")
        stage.rename(target)
        print(target)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) == 2 else "ai-guide")
