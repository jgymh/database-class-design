"""打包 B 的源码和证据，使用明确的文件范围排除本机配置。"""

import hashlib
import json
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo

from db_common import ROOT
from source_snapshot import snapshot


def main() -> None:
    """白名单打包，逐文件核对 ZIP 摘要并输出可校验的交付包。"""
    files = set((ROOT / "sql").rglob("*.sql"))
    # 运行器会读冻结字典；交付包必须同时带上未改动的权威输入。
    files.update(
        ROOT / name
        for name in [
            ".gitattributes",
            ".editorconfig",
            ".gitignore",
            "README.md",
            "CONTRIBUTING.md",
            "docs/contract.md",
            "docs/02_ER_EER_设计说明.md",
            "docs/03_关系模式与规范化分析.md",
            "docs/04_数据字典.md",
            "docs/09_测试记录模板.md",
        ]
    )
    for suffix in ["*.py", "*.txt", "*.sql", "*.example"]:
        files.update((ROOT / "scripts").rglob(suffix))
    files.update((ROOT / "docs").glob("B_*.md"))
    files.update((ROOT / "docs/工作日志").glob("????-??-??_B*.md"))
    evidence = ROOT / "assets/b_evidence"
    screenshots = json.loads(
        (evidence / "gui_screenshots.json").read_text(encoding="utf-8")
    )
    for entry in screenshots["files"]:
        original = evidence / entry["file"]
        if (
            original.resolve().parent != evidence.resolve()
            or hashlib.sha256(original.read_bytes()).hexdigest() != entry["sha256"]
        ):
            raise ValueError("截图文件与原图归档清单不符")
        files.add(original)
    files.update(
        p
        for p in evidence.rglob("*")
        if p.is_file() and p.suffix.lower() in {".csv", ".json", ".md"}
    )
    forbidden = {".env", ".git", ".venv", "__pycache__"}
    files = sorted(
        p
        for p in files
        if not any(part in forbidden for part in p.relative_to(ROOT).parts)
    )
    entries = []
    for path in files:
        data = path.read_bytes()
        entries.append(
            dict(
                path=path.relative_to(ROOT).as_posix(),
                bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
            )
        )
    manifest = dict(
        project="database-class-design",
        scope="B database source and observed evidence",
        built_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        source=snapshot(),
        source_state="Local working tree; no remote push or peer review implied",
        files=entries,
    )
    target_dir = ROOT.parent / "交付"
    target_dir.mkdir(exist_ok=True)
    target = target_dir / f"B_数据库交付_{manifest['built_at'][:10]}.zip"
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "B_delivery_manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2),
        )
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
        for entry in entries:
            assert (
                hashlib.sha256(archive.read(entry["path"])).hexdigest()
                == entry["sha256"]
            )
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".zip.sha256").write_text(
        digest + "  " + target.name + "\n", encoding="utf-8", newline="\n"
    )
    print(
        json.dumps(
            dict(
                output=str(target),
                files=len(entries),
                bytes=target.stat().st_size,
                sha256=digest,
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
