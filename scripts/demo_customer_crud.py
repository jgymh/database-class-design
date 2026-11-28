"""新增校园用户、联系方式修改与未引用测试用户删除示例；始终回滚。"""

import json
import os
import uuid

import psycopg
from argon2 import PasswordHasher

from db_common import connect, load_env


def demonstrate(conn: psycopg.Connection) -> dict:
    """同一事务创建账号、父类和唯一子类，演示后回滚所有写入。"""
    load_env()
    password = os.environ["SEED_PASSWORD"]
    if len(password) < 16:
        raise ValueError("本地虚构测试口令必须至少 16 字符")
    password_hash = PasswordHasher().hash(password)
    tag = uuid.uuid4().hex[:12]
    before = conn.execute(
        "SELECT (SELECT COUNT(*) FROM account), (SELECT COUNT(*) FROM customer)"
    ).fetchone()
    with conn.transaction(force_rollback=True):
        account = conn.execute(
            """INSERT INTO account(username,password_hash,pwd_algo,role)
               VALUES (%s,%s,%s,%s) RETURNING account_id""",
            ("test_dml_user_" + tag, password_hash, "argon2id_v1", "CUSTOMER"),
        ).fetchone()[0]
        customer = conn.execute(
            """INSERT INTO customer(account_id,name,phone,customer_type)
               VALUES (%s,%s,%s,%s) RETURNING customer_id""",
            (account, "测试新增用户", "13800009998", "STUDENT"),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO student_customer(customer_id,student_no,major) VALUES (%s,%s,%s)",
            (customer, "TEST-DML-" + tag, "测试专业"),
        )
        conn.execute(
            "UPDATE customer SET phone=%s WHERE customer_id=%s",
            ("13800009999", customer),
        )
        actual = conn.execute(
            """SELECT c.phone,s.student_no FROM customer AS c
            JOIN student_customer AS s ON s.customer_id=c.customer_id
            WHERE c.customer_id=%s""",
            (customer,),
        ).fetchone()
        assert actual == ("13800009999", "TEST-DML-" + tag)
        # 只删除本事务刚创建且没有任何业务引用的测试对象；历史用户采用停用。
        conn.execute("DELETE FROM student_customer WHERE customer_id=%s", (customer,))
        conn.execute("DELETE FROM customer WHERE customer_id=%s", (customer,))
        conn.execute("DELETE FROM account WHERE account_id=%s", (account,))
    after = conn.execute(
        "SELECT (SELECT COUNT(*) FROM account), (SELECT COUNT(*) FROM customer)"
    ).fetchone()
    return dict(
        created_account_customer_student=True,
        contact_update_verified=True,
        deleted_only_new_unreferenced_test_user=True,
        transaction_rolled_back=True,
        before=before,
        after=after,
        passed=before == after,
    )


def main() -> None:
    """运行数据库 DML 示例，仅输出核对状态。"""
    with connect(autocommit=True) as conn:
        result = demonstrate(conn)
    print(json.dumps(result, ensure_ascii=False))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
