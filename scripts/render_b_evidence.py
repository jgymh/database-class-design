"""将真实 SQL 输出排成证据图；这些 PNG 不是应用界面截图。"""

import argparse
import csv
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from db_common import ROOT

OUT = ROOT / "assets/b_evidence"
FONT = Path("C:/Windows/Fonts/msyh.ttc")
RENDER_IMAGES = False


def make_image(name: str, title: str, lines: list[str]) -> None:
    """仅在显式选择时排版 SQL 输出图；不进行界面截图。"""
    if not RENDER_IMAGES:
        return
    font = ImageFont.truetype(str(FONT), 21)
    heading = ImageFont.truetype(str(FONT), 30)
    wrapped = []
    for line in lines:
        current = ""
        for char in str(line):
            if font.getlength(current + char) > 1300:
                wrapped.append(current)
                current = ""
            current += char
        wrapped.append(current)
    image = Image.new("RGB", (1400, max(250, 160 + len(wrapped) * 32)), "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 25), title, font=heading, fill="black")
    draw.text(
        (40, 75),
        "SQL 实际输出整理图（非界面截图）；完整数据见同目录 JSON / CSV",
        font=font,
        fill="#444444",
    )
    y = 125
    for line in wrapped:
        draw.text((40, y), line, font=font, fill="black")
        y += 32
    image.save(OUT / name, optimize=True)


def main() -> None:
    """默认更新文本验收记录；用户提供的原始截图不会被更改。"""
    global RENDER_IMAGES
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--render-images", action="store_true", help="另外生成非界面截图的输出整理图"
    )
    RENDER_IMAGES = parser.parse_args().render_images
    records = json.loads((OUT / "test_records.json").read_text(encoding="utf-8"))
    env = json.loads((OUT / "environment.json").read_text(encoding="utf-8"))
    make_image(
        "B_验证汇总.png",
        "B 数据库验证结果",
        [
            f"数据库：{env['database']}；版本：{env['version']}；时区：{env['timezone']}",
            f"本次记录 {len(records)} 项，通过 {sum(r['passed'] for r in records)} 项。",
            "范围：数据库层。HTTP 登录、越权、防爆破和页面验收由 C 另测。",
        ]
        + [f"{r['case']}: {'PASS' if r['passed'] else 'FAIL'}" for r in records],
    )
    for number in range(1, 14):
        name = f"Q{number}"
        with (OUT / f"{name}_result.csv").open(
            encoding="utf-8-sig", newline=""
        ) as file:
            rows = list(csv.reader(file))
        shown = rows[1:13]
        make_image(
            f"{name}_查询结果.png",
            f"{name} 查询实际结果",
            [
                f"共 {len(rows)-1} 行；此图显示前 {len(shown)} 行，完整结果见 CSV。",
                "字段：" + " | ".join(rows[0]),
            ]
            + [" | ".join(row) for row in shown],
        )
    for key, label in [
        ("X-A", "重复取件竞争"),
        ("X-B", "未提交修改与回滚"),
        ("X-C", "死锁"),
    ]:
        entry = next(r for r in records if r["case"] == key)
        make_image(
            f"{key}_并发实验.png",
            f"{key} {label}",
            [
                "输入：" + entry["input"],
                "预期：" + entry["expected"],
                "实际：" + json.dumps(entry["actual"], ensure_ascii=False),
                "结论：" + ("通过" if entry["passed"] else "未通过"),
            ],
        )
    for prefix in ["S5", "S6", "S7", "AUDIT-TAIL"]:
        matching = [r for r in records if r["case"].startswith(prefix)]
        make_image(
            f"{prefix}_数据库证据.png",
            prefix + " 数据库实际验证",
            [
                f"{r['case']} | 输入：{r['input']} | 预期：{r['expected']} | 实际：{json.dumps(r['actual'],ensure_ascii=False)}"
                for r in matching
            ],
        )
    plans = json.loads((OUT / "index_plans.json").read_text(encoding="utf-8"))
    lines = []
    for i, query in enumerate(plans["queries"]):
        before, after = plans["before"][i][0], plans["after"][i][0]
        lines += [
            f"查询 {i+1}：{query}",
            f"索引前：{before['Plan']['Node Type']}；执行时间 {before['Execution Time']} ms",
            f"索引后：{after['Plan']['Node Type']}；执行时间 {after['Execution Time']} ms",
        ]
    lines += ["当前小样本仍使用顺序扫描；单次时间只作运行记录，不据此宣称提速。"]
    make_image("INDEX_执行计划.png", "索引前后实际执行计划", lines)
    md = [
        "# B 数据库验收记录",
        "",
        f"验证库：`{env['database']}`。版本号：`{env['version']}`。",
        "",
        f"本次 {len(records)} 项记录，{sum(r['passed'] for r in records)} 项通过。完整输入、预期、实际结果和执行时间见 `test_records.json`。",
        "",
        "以下记录由自动化脚本实际执行；不代表人工评审或 C 的端到端验收。GUI_01/02 是用户提供的原始截图。首轮 22 张输出整理图已移至 history/初轮输出整理图/，不能当作本轮测试截图。本轮以 JSON、CSV 为证据，脚本默认只更新本 Markdown。",
        "",
        "| 编号 | 预期 | 实际摘要 | 结论 |",
        "| --- | --- | --- | --- |",
    ]
    for entry in records:
        actual = json.dumps(entry["actual"], ensure_ascii=False)
        if entry["case"].startswith("Q") and entry["case"][1:].isdigit():
            actual = f"返回 {entry['actual']['row_count']} 行，详见 {entry['case']}_result.csv"
        expected = str(entry["expected"])
        md.append(
            "| "
            + " | ".join(
                [
                    entry["case"],
                    expected.replace("|", "\\|"),
                    actual.replace("|", "\\|").replace("\n", " "),
                    "通过" if entry["passed"] else "未通过",
                ]
            )
            + " |"
        )
    (OUT / "验收记录.md").write_text(
        "\n".join(md) + "\n", encoding="utf-8", newline="\n"
    )
    print(
        f"Updated acceptance record for {len(records)} checks; render_images={RENDER_IMAGES}."
    )


if __name__ == "__main__":
    main()
