"""从实际验收结果生成 Markdown。界面图仅接收用户手工截图。"""

import json

from db_common import ROOT

OUT = ROOT / "assets/b_evidence"


def main() -> None:
    """保留真实输入输出，只更新文本记录。"""
    records = json.loads((OUT / "test_records.json").read_text(encoding="utf-8"))
    env = json.loads((OUT / "environment.json").read_text(encoding="utf-8"))
    screenshots = json.loads((OUT / "gui_screenshots.json").read_text(encoding="utf-8"))
    md = [
        "# B 数据库验收记录",
        "",
        f"验证库：`{env['database']}`。版本号：`{env['version']}`。",
        "",
        f"本次 {len(records)} 项记录，{sum(r['passed'] for r in records)} 项通过。完整输入、预期、实际结果和执行时间见 `test_records.json`。",
        "",
        "以下记录由自动化脚本实际执行；不代表组员评审或应用端到端验收。已移除自动生成的整理图，手工现场证据见 gui_screenshots.json 和 截图归档记录.md。",
        "",
        f"当前登记 {len(screenshots['files'])} 张用户提供的 DBeaver 原图。各图所属数据库及执行时间见逐图元数据。",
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
    print(f"Updated acceptance record for {len(records)} checks.")


if __name__ == "__main__":
    main()
