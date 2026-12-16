"""登录、退出与会话账号加载；登录失败计数由 account 表独立维护。"""

from __future__ import annotations

from ..config import Settings
from ..constants import (
    DB_ROLE_STAFF,
    LOGIN_LOCK_MINUTES,
    LOGIN_MAX_FAILURES,
    AccountRole,
    AuditAction,
    AuditResult,
    LoginResult,
    TargetType,
)
from ..db.connection import Database
from ..db.errors import ApiError
from .audit_service import insert_audit
from .crypto import hash_password, verify_password
from .serialize import flag

# 用户名不存在时也执行一次等价的 Argon2 校验，避免通过响应时间判断账号是否存在。
_DUMMY_HASH = hash_password("dummy-password-for-timing")


def _identity(conn, account_id: int, role: str) -> dict:
    """按角色加载 customer_id 或 employee_id 及其显示名。"""
    if role == AccountRole.CUSTOMER:
        row = conn.execute(
            "SELECT customer_id, name FROM customer WHERE account_id = %s",
            (account_id,),
        ).fetchone()
        return {
            "customer_id": row["customer_id"] if row else None,
            "employee_id": None,
            "display_name": row["name"] if row else "",
        }
    row = conn.execute(
        "SELECT employee_id, employee_no, name FROM employee WHERE account_id = %s",
        (account_id,),
    ).fetchone()
    return {
        "customer_id": None,
        "employee_id": row["employee_id"] if row else None,
        "display_name": row["name"] if row else "",
    }


def _log_attempt(
    conn,
    *,
    account_id: int | None,
    username: str,
    ip: str | None,
    user_agent: str,
    result: str,
    reason: str | None,
) -> None:
    conn.execute(
        """INSERT INTO login_attempt (
               account_id, username_attempted, ip_address, user_agent, result, reason
           ) VALUES (%s, %s, %s, %s, %s, %s)""",
        (account_id, username[:64], ip, user_agent, result, reason),
    )


def login(
    db: Database,
    settings: Settings,
    *,
    username: str,
    password: str,
    ip: str | None,
    user_agent: str | None,
) -> dict:
    """校验用户名与口令；失败写 login_attempt 与 LOGIN 审计，成功重置失败计数。"""
    ua = (user_agent or "")[:300]

    def work(conn) -> dict:
        account = conn.execute(
            """SELECT account_id, username, password_hash, role, is_active,
                      (locked_until IS NOT NULL AND locked_until > CURRENT_TIMESTAMP(6)) AS is_locked
               FROM account
               WHERE username = %s""",
            (username,),
        ).fetchone()
        if account is None:
            verify_password(_DUMMY_HASH, password)
            _log_attempt(
                conn,
                account_id=None,
                username=username,
                ip=ip,
                user_agent=ua,
                result=LoginResult.FAIL_PASSWORD.value,
                reason="unknown username",
            )
            insert_audit(
                conn,
                actor_account_id=None,
                action=AuditAction.LOGIN.value,
                target_type=TargetType.ACCOUNT.value,
                target_id=None,
                result=AuditResult.FAILED.value,
                ip=ip,
                detail="登录失败：用户名不存在",
            )
            raise ApiError(401, "用户名或密码错误", commit=True)

        account_id = account["account_id"]
        if not flag(account["is_active"]):
            _log_attempt(
                conn,
                account_id=account_id,
                username=username,
                ip=ip,
                user_agent=ua,
                result=LoginResult.FAIL_LOCKED.value,
                reason="account disabled",
            )
            insert_audit(
                conn,
                actor_account_id=account_id,
                action=AuditAction.LOGIN.value,
                target_type=TargetType.ACCOUNT.value,
                target_id=account_id,
                result=AuditResult.DENIED.value,
                ip=ip,
                detail="登录被拒绝：账号已停用",
            )
            raise ApiError(403, "账号已停用，请联系管理员", commit=True)

        if flag(account["is_locked"]):
            _log_attempt(
                conn,
                account_id=account_id,
                username=username,
                ip=ip,
                user_agent=ua,
                result=LoginResult.FAIL_LOCKED.value,
                reason="account locked",
            )
            insert_audit(
                conn,
                actor_account_id=account_id,
                action=AuditAction.LOGIN.value,
                target_type=TargetType.ACCOUNT.value,
                target_id=account_id,
                result=AuditResult.DENIED.value,
                ip=ip,
                detail="登录被拒绝：账号处于锁定期",
            )
            raise ApiError(423, "登录失败次数过多，账号已锁定，请稍后再试", commit=True)

        if not verify_password(account["password_hash"], password):
            conn.execute(
                """UPDATE account
                   SET failed_attempts = failed_attempts + 1,
                       locked_until = CASE WHEN failed_attempts + 1 >= %s
                           THEN DATE_ADD(CURRENT_TIMESTAMP(6), INTERVAL %s MINUTE)
                           ELSE locked_until END
                   WHERE account_id = %s""",
                (LOGIN_MAX_FAILURES, LOGIN_LOCK_MINUTES, account_id),
            )
            updated = conn.execute(
                """SELECT failed_attempts,
                          (locked_until IS NOT NULL AND locked_until > CURRENT_TIMESTAMP(6)) AS is_locked
                   FROM account WHERE account_id = %s""",
                (account_id,),
            ).fetchone()
            attempts = updated["failed_attempts"]
            _log_attempt(
                conn,
                account_id=account_id,
                username=username,
                ip=ip,
                user_agent=ua,
                result=LoginResult.FAIL_PASSWORD.value,
                reason=f"wrong password; failed_attempts={attempts}",
            )
            insert_audit(
                conn,
                actor_account_id=account_id,
                action=AuditAction.LOGIN.value,
                target_type=TargetType.ACCOUNT.value,
                target_id=account_id,
                result=AuditResult.FAILED.value,
                ip=ip,
                detail=f"登录失败：口令错误（连续第 {attempts} 次）",
            )
            if flag(updated["is_locked"]):
                raise ApiError(
                    423,
                    f"登录失败次数已达 {LOGIN_MAX_FAILURES} 次，账号已锁定 {LOGIN_LOCK_MINUTES} 分钟",
                    commit=True,
                )
            raise ApiError(
                401,
                f"用户名或密码错误，还可尝试 {LOGIN_MAX_FAILURES - attempts} 次",
                commit=True,
            )

        conn.execute(
            """UPDATE account
               SET failed_attempts = 0, locked_until = NULL
               WHERE account_id = %s""",
            (account_id,),
        )
        _log_attempt(
            conn,
            account_id=account_id,
            username=username,
            ip=ip,
            user_agent=ua,
            result=LoginResult.SUCCESS.value,
            reason=None,
        )
        insert_audit(
            conn,
            actor_account_id=account_id,
            action=AuditAction.LOGIN.value,
            target_type=TargetType.ACCOUNT.value,
            target_id=account_id,
            result=AuditResult.SUCCESS.value,
            ip=ip,
            detail="登录成功",
        )
        identity = _identity(conn, account_id, account["role"])
        return {
            "account_id": account_id,
            "username": account["username"],
            "role": account["role"],
            **identity,
        }

    return db.run(DB_ROLE_STAFF, work)


def logout(db: Database, *, account_id: int, ip: str | None) -> None:
    """写 LOGOUT 审计；审计失败不阻止前端清理会话。"""
    def work(conn) -> None:
        insert_audit(
            conn,
            actor_account_id=account_id,
            action=AuditAction.LOGOUT.value,
            target_type=TargetType.ACCOUNT.value,
            target_id=account_id,
            result=AuditResult.SUCCESS.value,
            ip=ip,
            detail="退出登录",
        )

    try:
        db.run(DB_ROLE_STAFF, work)
    except ApiError:
        pass


def load_session_account(db: Database, account_id: int) -> dict | None:
    """每个请求按会话账号重新读取数据库状态，停用或锁定立即失效。"""
    def work(conn) -> dict | None:
        row = conn.execute(
            """SELECT a.account_id, a.username, a.role, a.is_active,
                      (a.locked_until IS NOT NULL AND a.locked_until > CURRENT_TIMESTAMP(6)) AS is_locked,
                      cu.customer_id, cu.name AS customer_name,
                      e.employee_id, e.name AS employee_name, e.employee_no
               FROM account AS a
               LEFT JOIN customer AS cu ON cu.account_id = a.account_id
               LEFT JOIN employee AS e ON e.account_id = a.account_id
               WHERE a.account_id = %s""",
            (account_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "account_id": row["account_id"],
            "username": row["username"],
            "role": row["role"],
            "is_active": flag(row["is_active"]),
            "is_locked": flag(row["is_locked"]),
            "customer_id": row["customer_id"],
            "employee_id": row["employee_id"],
            "employee_no": row["employee_no"],
            "display_name": row["customer_name"] or row["employee_name"] or row["username"],
        }

    return db.run(DB_ROLE_STAFF, work)
