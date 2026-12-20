"""测量参考 .docx：每段有效格式 → 统计 → 产出 template.toml 草稿（ADR 004）。只读。"""

from __future__ import annotations

from collections import Counter

from docx.oxml.ns import qn


def _eff_rpr(paragraph) -> dict:
    """沿 run 直接格式 → 字符样式 → 段落样式 basedOn 链 → docDefaults 解析有效字符格式。"""
    style = paragraph.style
    chain = []
    s = style
    seen = set()
    while s is not None and s.style_id not in seen:
        seen.add(s.style_id)
        chain.append(s.element)
        base = s.base_style
        s = base
    rpr_chain = [el.find(qn("w:rPr")) for el in chain]
    rpr_chain = [r for r in rpr_chain if r is not None]
    doc_defaults = paragraph.part.document.styles.element.find(qn("w:docDefaults"))
    if doc_defaults is not None:
        rd = doc_defaults.find(qn("w:rPrDefault"))
        if rd is not None and rd.find(qn("w:rPr")) is not None:
            rpr_chain.append(rd.find(qn("w:rPr")))
    out: dict = {}

    def pick(tag, attr="w:val"):
        for rpr in reversed(rpr_chain):
            el = rpr.find(qn(tag))
            if el is not None:
                return el.get(qn(attr))
        return None

    run = next((r for r in paragraph.runs if r.text.strip()), None)
    direct = run._r.rPr if run is not None and run._r.rPr is not None else None
    fonts = None
    for rpr in [direct, *rpr_chain]:
        if rpr is not None and rpr.find(qn("w:rFonts")) is not None:
            fonts = rpr.find(qn("w:rFonts"))
            break
    if fonts is not None:
        out["eastAsia"] = fonts.get(qn("w:eastAsia")) or fonts.get(qn("w:eastAsiaTheme"))
        out["latin"] = fonts.get(qn("w:ascii")) or fonts.get(qn("w:asciiTheme"))
    sz = None
    for rpr in [direct, *rpr_chain]:
        if rpr is not None and rpr.find(qn("w:sz")) is not None:
            sz = rpr.find(qn("w:sz")).get(qn("w:val"))
            break
    out["size_pt"] = int(sz) / 2 if sz else None
    out["bold"] = pick("w:b") not in (None, "0", "false")
    out["italic"] = pick("w:i") not in (None, "0", "false")
    return out


def _eff_ppr(paragraph) -> dict:
    style = paragraph.style
    chain = []
    s = style
    seen = set()
    while s is not None and s.style_id not in seen:
        seen.add(s.style_id)
        chain.append(s.element)
        s = s.base_style
    ppr_chain = [el.find(qn("w:pPr")) for el in chain]
    ppr_chain = [p for p in ppr_chain if p is not None]
    doc_defaults = paragraph.part.document.styles.element.find(qn("w:docDefaults"))
    if doc_defaults is not None:
        pd = doc_defaults.find(qn("w:pPrDefault"))
        if pd is not None and pd.find(qn("w:pPr")) is not None:
            ppr_chain.append(pd.find(qn("w:pPr")))
    direct = paragraph._p.pPr
    out = {}

    def pick(tag, attr="w:val"):
        for ppr in [direct, *ppr_chain]:
            if ppr is not None and ppr.find(qn(tag)) is not None:
                return ppr.find(qn(tag)).get(qn(attr))
        return None

    out["jc"] = pick("w:jc")
    sp = None
    for ppr in [direct, *ppr_chain]:
        if ppr is not None and ppr.find(qn("w:spacing")) is not None:
            sp = ppr.find(qn("w:spacing"))
            break
    if sp is not None:
        out["before_pt"] = int(sp.get(qn("w:before"), "0")) / 20
        out["after_pt"] = int(sp.get(qn("w:after"), "0")) / 20
        line = sp.get(qn("w:line"))
        out["line_rule"] = sp.get(qn("w:lineRule"))
        out["line_pt"] = (
            int(line) / 20 if line and sp.get(qn("w:lineRule")) in ("exact", "atLeast") else None
        )
        if line and sp.get(qn("w:lineRule")) == "auto":
            out["line_multiple"] = int(line) / 240
    ind = None
    for ppr in [direct, *ppr_chain]:
        if ppr is not None and ppr.find(qn("w:ind")) is not None:
            ind = ppr.find(qn("w:ind"))
            break
    if ind is not None:
        fl = ind.get(qn("w:firstLine"))
        out["first_line_pt"] = int(fl) / 20 if fl else None
        out["first_line_chars"] = int(ind.get(qn("w:firstLineChars"), "0")) / 100 or None
        left = ind.get(qn("w:left"))
        out["left_pt"] = int(left) / 20 if left else None
    out["outline"] = pick("w:outlineLvl")
    out["keep_next"] = pick("w:keepNext") not in (None, "0", "false")
    return out


def _fmt_r(r: dict) -> str:
    return (
        f"{r.get('eastAsia') or '-'} / {r.get('latin') or '-'} "
        f"{r.get('size_pt') if r.get('size_pt') is not None else '-'}pt "
        f"{'B' if r.get('bold') else ''}{'I' if r.get('italic') else ''}"
    ).rstrip()


def _fmt_p(p: dict) -> str:
    bits = [str(p.get("jc") or "left")]
    if p.get("line_pt"):
        bits.append(f"line={p['line_pt']:.0f}pt exact")
    elif p.get("line_multiple"):
        bits.append(f"line={p['line_multiple']:.2f}x")
    bits.append(f"before={p.get('before_pt', 0):.0f} after={p.get('after_pt', 0):.0f}")
    if p.get("first_line_pt"):
        bits.append(
            f"first={p['first_line_pt']:.0f}pt"
            + (f"({p['first_line_chars']:.1f}字)" if p.get("first_line_chars") else "")
        )
    if p.get("left_pt"):
        bits.append(f"left={p['left_pt']:.0f}pt")
    if p.get("outline") not in (None, "9"):
        bits.append(f"outline={p.get('outline')}")
    if p.get("keep_next"):
        bits.append("keepNext")
    return " ".join(bits)


def measure_document(path, *, max_paras: int = 60) -> str:
    import docx
    from docx.oxml.ns import nsmap  # noqa: F401

    doc = docx.Document(str(path))
    out = []
    out.append(f"# 测量报告：{path}")
    core = doc.core_properties
    out.append(
        f"- 标题：{core.title!r}  作者：{core.author!r}  创建：{core.created}  修改：{core.modified}  最后保存者：{core.last_modified_by!r}"
    )
    out.append("")
    secs = doc.sections
    out.append(f"## 页面设置（{len(secs)} 节）")
    for i, sec in enumerate(secs, 1):
        pgmar = sec._sectPr.pgMar
        out.append(
            f"- 节 {i}：{sec.page_width.mm:.1f}×{sec.page_height.mm:.1f} mm；边距 上{sec.top_margin.mm:.1f} 下{sec.bottom_margin.mm:.1f} 左{sec.left_margin.mm:.1f} 右{sec.right_margin.mm:.1f}；"
            f" 装订线 {int(pgmar.get(qn('w:gutter'), '0')) / 56.7:.1f} mm；页眉 {sec.header_distance.mm:.1f} 页脚 {sec.footer_distance.mm:.1f}；起始 {sec.start_type}"
        )
    out.append("")
    out.append("## 样式表")
    for s in sorted(doc.styles, key=lambda x: (x.type or 0, x.name)):
        if s.type not in (1, 2):
            continue
        el = s.element
        rpr, ppr = el.find(qn("w:rPr")), el.find(qn("w:pPr"))
        base = s.base_style.name if s.base_style else "-"
        bits = []
        if rpr is not None and rpr.find(qn("w:rFonts")) is not None:
            f = rpr.find(qn("w:rFonts"))
            bits.append(
                f"fonts={f.get(qn('w:eastAsia')) or f.get(qn('w:eastAsiaTheme')) or '-'}/{f.get(qn('w:ascii')) or f.get(qn('w:asciiTheme')) or '-'}"
            )
        if rpr is not None and rpr.find(qn("w:sz")) is not None:
            bits.append(f"sz={float(rpr.find(qn('w:sz')).get(qn('w:val'))) / 2:g}")
        if ppr is not None:
            jc = ppr.find(qn("w:jc"))
            if jc is not None:
                bits.append(f"jc={jc.get(qn('w:val'))}")
            ol = ppr.find(qn("w:outlineLvl"))
            if ol is not None:
                bits.append(f"outline={ol.get(qn('w:val'))}")
        out.append(
            f"- {'P' if s.type == 1 else 'C'} `{s.name}` (id `{s.style_id}`, basedOn {base}) {' '.join(bits)}"
        )
    out.append("")
    out.append("## 段落有效格式（按出现顺序，取有文字的段落；直接格式 → 样式链 → docDefaults）")
    n = 0
    counter = Counter()
    rows = []
    for i, p in enumerate(doc.paragraphs):
        text = p.text.strip()
        if not text:
            continue
        r, pp = _eff_rpr(p), _eff_ppr(p)
        sig = (_fmt_r(r), _fmt_p(pp), p.style.name)
        counter[sig] += 1
        if n < max_paras:
            rows.append(f"| {i} | `{p.style.name}` | {_fmt_r(r)} | {_fmt_p(pp)} | {text[:28]} |")
            n += 1
    out.append("| # | 样式 | 有效字符格式 | 有效段落格式 | 文本 |")
    out.append("|---|---|---|---|---|")
    out.extend(rows)
    out.append("")
    out.append("## 格式签名频次（高者可作模板样式的依据）")
    for (r, pp, sty), c in counter.most_common(25):
        out.append(f"- ×{c}：样式 `{sty}`；{r}；{pp}")
    out.append("")
    out.append("## template.toml 草稿（需人工核对后定稿；数值取自最常见签名）")
    out.append(_draft(counter, secs))
    return "\n".join(out) + "\n"


def _draft(counter: Counter, secs) -> str:
    lines = [
        "schema_version = 1",
        "",
        "[template]",
        'id = "measured"',
        'version = "0.1.0"',
        'title = "从参考文档测量的模板（草稿）"',
        "",
        "[page]",
    ]
    sec = secs[0]
    lines += [
        'size = "custom"',
        f"width_mm = {round(sec.page_width.mm, 1)}",
        f"height_mm = {round(sec.page_height.mm, 1)}",
        f"margin_mm = {{ top = {round(sec.top_margin.mm, 1)}, bottom = {round(sec.bottom_margin.mm, 1)}, left = {round(sec.left_margin.mm, 1)}, right = {round(sec.right_margin.mm, 1)} }}",
        f"gutter_mm = {round(int(sec._sectPr.pgMar.get(qn('w:gutter'), '0')) / 56.7, 1)}",
        f"header_mm = {round(sec.header_distance.mm, 1)}",
        f"footer_mm = {round(sec.footer_distance.mm, 1)}",
        "",
    ]
    top = counter.most_common(1)
    if top:
        (r, _pp, _sty), _c = top[0]
        lines += [
            "[defaults]",
            "# 以下取自最常见的段落签名，请核对",
            f'east_asia = "{(r.split(" / ")[0] if r else "宋体")}"',
            f'latin = "{(r.split(" / ")[1].split()[0] if r and "/" in r else "Times New Roman")}"',
            "size_pt = 12",
            "",
        ]
    lines += [
        "[header]",
        'left = ""',
        'right = "{{part}}"',
        "border_bottom_eighth_pt = 0",
        'style = "Header"',
        "",
        "[footer]",
        'text = "{{page}}"',
        'align = "center"',
        'style = "Footer"',
        "",
        "# 请参考上方“格式签名频次”，为每个语义样式键补 [[styles]]（name 与 profile [styles] 对应）",
    ]
    return "\n".join(lines)
