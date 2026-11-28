"""独立用 Python 重算审计链，可额外核对预先归档的链头。"""

import argparse
import hashlib
import json
from pathlib import Path

import psycopg

from db_common import connect


def verify(conn: psycopg.Connection, anchor: dict | None = None) -> dict:
    """逐行重算哈希，并在提供先前锚点时校验链头。"""
    rows = conn.execute(
        """SELECT log_id,
        (extract(epoch FROM occurred_at)*1000000)::BIGINT,
        actor_account_id, action, target_type, target_id, result, ip_address, detail,
        prev_hash::TEXT, row_hash::TEXT
        FROM security_audit_log ORDER BY log_id"""
    ).fetchall()
    previous = "0" * 64
    hashes = {}
    for row in rows:
        (
            log_id,
            epoch,
            actor,
            action,
            target_type,
            target,
            result,
            ip,
            detail,
            prev,
            stored,
        ) = row
        if prev != previous:
            return dict(
                valid=False, bad_log_id=log_id, problem="PREVIOUS_HASH_MISMATCH"
            )
        payload = [
            prev,
            log_id,
            epoch,
            actor,
            action,
            target_type,
            target,
            result,
            ip,
            detail,
        ]
        computed = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, separators=(", ", ": ")).encode(
                "utf-8"
            )
        ).hexdigest()
        if computed != stored:
            return dict(valid=False, bad_log_id=log_id, problem="ROW_HASH_MISMATCH")
        hashes[log_id] = stored
        previous = stored
    if anchor and (
        len(rows) < anchor["row_count"]
        or hashes.get(anchor["last_log_id"]) != anchor["last_row_hash"]
    ):
        return dict(valid=False, problem="ARCHIVED_ANCHOR_MISMATCH")
    return dict(
        valid=True,
        row_count=len(rows),
        last_log_id=rows[-1][0] if rows else None,
        last_row_hash=previous,
        anchor_checked=bool(anchor),
    )


def main() -> None:
    """解析参数、执行校验并按实际结果返回退出码。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--anchor", type=Path, help="核对此前外部归档的 JSON 链头")
    parser.add_argument(
        "--write-anchor", type=Path, help="保存本次参考链头；可信性取决于归档位置"
    )
    args = parser.parse_args()
    anchor = (
        json.loads(args.anchor.read_text(encoding="utf-8")) if args.anchor else None
    )
    with connect(autocommit=True) as conn:
        result = verify(conn, anchor)
    if args.write_anchor and result["valid"]:
        args.write_anchor.write_text(
            json.dumps(result, indent=2), encoding="utf-8", newline="\n"
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["valid"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
