"""参考文献格式化：GB/T 7714-2015 顺序编码制（zh 基线）。只做字符串拼装，不碰 DOCX。"""

from __future__ import annotations

TYPE_MARK = {
    "J": "J",
    "M": "M",
    "C": "C",
    "D": "D",
    "R": "R",
    "S": "S",
    "P": "P",
    "N": "N",
    "EB": "EB/OL",
    "DB": "DB/OL",
    "CP": "CP/DK",
    "G": "G",
    "A": "A",
    "CM": "CM",
    "DS": "DS",
    "PP": "A",
    "Z": "Z",
}


def _authors(authors: list[str] | None) -> str:
    if not authors:
        return ""
    names = list(authors[:3])
    if len(authors) > 3:
        names.append("等")
    return ", ".join(names)


def format_reference_gbt7714(ref, *, lang: str = "zh") -> str:
    """返回一条 GB/T 7714 顺序编码制文献（不含 ``[n]`` 前缀）。

    期刊：作者. 题名[J]. 刊名, 年, 卷(期): 页.
    专著：作者. 题名[M]. 版次. 出版地: 出版者, 年.
    标准：起草者. 标准名: 标准号[S]. 出版地: 出版者, 年.
    电子：作者. 题名[EB/OL]. (发布日期)[引用日期]. URL.
    """
    f = ref.fields
    t = (ref.type or "Z").upper()
    mark = TYPE_MARK.get(t, "Z")
    zh = lang == "zh"
    authors = _authors(f.get("authors"))
    title = f.get("title", "")
    pieces: list[str] = []
    if authors:
        pieces.append(f"{authors}.")
    pieces.append(f"{title}[{mark}]")
    year = f.get("year")

    if t == "J":
        if f.get("journal"):
            pieces.append(f"{f['journal']}")
        tail = [str(year)] if year else []
        if f.get("volume"):
            tail.append(str(f["volume"]))
        if f.get("issue"):
            tail.append(f"({f['issue']})")
        if tail:
            pieces.append(", ".join(tail))
        if f.get("pages"):
            pieces.append(f"{f['pages']}")
    elif t in ("M", "G", "R", "D", "A", "Z", "CM", "DB", "CP", "S"):
        if f.get("edition"):
            pieces.append(f"{f['edition']}版" if zh else f"{f['edition']} ed.")
        if f.get("standard_no"):
            pieces.append(f"{f['standard_no']}")
        if f.get("place") and f.get("publisher"):
            pieces.append(f"{f['place']}: {f['publisher']}")
        elif f.get("publisher"):
            pieces.append(str(f["publisher"]))
        elif f.get("institution"):
            pieces.append(str(f["institution"]))
        if year:
            pieces.append(str(year))
        if f.get("pages"):
            pieces.append(str(f["pages"]))
    elif t in ("EB", "N", "P", "PP"):
        if f.get("url"):
            pieces.append(str(f["url"]))
        if f.get("accessed"):
            pieces.append(f"[{f['accessed']}]")
        if year:
            pieces.append(str(year))

    body = ". ".join(pieces).rstrip(". ")
    if f.get("doi"):
        body += f". DOI:{f['doi']}"
    if not body.endswith("."):
        body += "."
    return body.replace("..", ".")


def format_references_gbt7714(refs: list, *, lang: str = "zh") -> list[tuple[str, str]]:
    """返回 [(key, 格式化文本)]。"""
    return [(r.key, format_reference_gbt7714(r, lang=lang)) for r in refs]
