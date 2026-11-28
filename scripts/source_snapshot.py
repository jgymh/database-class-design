"""记录执行时的真实 Git 状态和 B 源文件摘要，不把旧提交冒充当前代码。"""

import hashlib
import subprocess
from pathlib import Path

from db_common import ROOT


def snapshot() -> dict:
    """返回可复核的源码身份，不读取本地密钥文件。"""

    def git(*args: str) -> str | None:
        """只执行固定 Git 只读命令。"""
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=ROOT,
                text=True,
                encoding="utf-8",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except FileNotFoundError:
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    top = git("rev-parse", "--show-toplevel")
    in_repo = bool(top and Path(top).resolve() == ROOT.resolve())

    files = sorted(
        set((ROOT / "sql").rglob("*.sql")) | set((ROOT / "scripts").rglob("*.py"))
    )
    return dict(
        git_repository=in_repo,
        head_commit=git("rev-parse", "HEAD") if in_repo else None,
        contract_base_commit=(
            git("merge-base", "HEAD", "origin/main") if in_repo else None
        ),
        branch=git("branch", "--show-current") if in_repo else None,
        working_tree_dirty=bool(git("status", "--porcelain")) if in_repo else None,
        source_sha256={
            p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in files
        },
    )
