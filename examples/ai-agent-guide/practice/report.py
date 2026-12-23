"""在终端输出可离线打开的统计页。"""
import csv
from html import escape
from pathlib import Path

from summary import summarize

with Path(__file__).with_name("penguins.csv").open(encoding="utf-8") as source:
    rows = list(summarize(csv.DictReader(source)))

print("""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>企鹅观测表复核</title>
<style>
body{font:17px/1.7 system-ui;margin:7vh auto;max-width:46em;padding:1em;color:#18344a}
h1{font-size:1.6em}table{width:100%;border-collapse:collapse}
td,th{text-align:right;padding:.5em;border-bottom:1px solid #cedede}
th:first-child,td:first-child{text-align:left}
thead{background:#e1f3f0}input{accent-color:#006961}
small{color:#386565}section{overflow:auto}
</style><main><small>PALMER ARCHIPELAGO · 2007–2009</small>
<h1>三种企鹅的体重记录</h1>
<label><input type="checkbox" id="missing">只看有体重缺失的组</label>
<section><table><thead><tr><th>物种</th><th>总数</th><th>有效</th>
<th>缺失</th><th>平均体重（g）</th></tr></thead><tbody>""")
for name, total, valid, missing, avg in rows:
    print(f'<tr data-count="{missing}"><td>{escape(name)}</td><td>{total}</td>'
          f'<td>{valid}</td><td>{missing}</td><td>{avg}</td></tr>')
print("""</tbody></table></section>
<p>每组均值按该组有效体重计算。筛选只改变显示范围。</p>
<small>数据来源　Palmer Station LTER · palmerpenguins</small>
</main><script>
const box = document.querySelector('#missing');
function showGroups() {
  for (const row of document.querySelectorAll('tbody tr')) {
    row.hidden = box.checked && row.dataset.count === '0';
  }
}
box.addEventListener('change', showGroups);
showGroups();
</script></html>""")
