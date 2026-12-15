"""从实际验收结果生成 Markdown。界面图仅接收用户手工截图。"""

import json

from db_common import ROOT

OUT = ROOT / "assets/b_evidence"


def main() -> None:
    """保留真实输入输出，只更新文本记录。"""
    records = json.loads((OUT / "test_records.json").read_text(encoding="utf-8"))
    env = json.loads((OUT / "environment.json").read_text(encoding="utf-8"))
    md = [
        "# B 数据库验收记录",
        "",
        f"验证库：`{env['database']}`。版本号：`{env['version']}`。",
        "",
        f"本次 {len(records)} 项记录，{sum(r['passed'] for r in records)} 项通过。完整输入、预期、实际结果和执行时间见 `test_records.json`。",
        "",
        "以下记录由自动化脚本实际执行；不代表人工评审或 C 的端到端验收。GUI_01/02 是用户提供的原始截图。已移除自动生成的整理图。原始数据见 JSON 和 CSV，后续仅归档用户手工截图。",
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
