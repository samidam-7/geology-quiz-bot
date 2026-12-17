"""
إدارة قاعدة البيانات - Neon.tech PostgreSQL

تم حذف جميع المواد وأسئلتها مؤقتاً، فلم يعد في هذا الملف
أي كود لجلب الأسئلة أو التعامل مع المواد.
تبقى فقط بيانات المستخدمين وإحصائياتهم السابقة.
"""

import os
import logging
import asyncio
import psycopg2
import psycopg2.extras
from psycopg2.pool import ThreadedConnectionPool
from typing import Optional

logger = logging.getLogger(__name__)

DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("NEON_DATABASE_URL")

_pool: Optional[ThreadedConnectionPool] = None


def get_pool() -> ThreadedConnectionPool:
    global _pool
    if _pool is None or _pool.closed:
        _pool = ThreadedConnectionPool(minconn=1, maxconn=5, dsn=DATABASE_URL)
    return _pool


def get_conn():
    return get_pool().getconn()


def release_conn(conn):
    get_pool().putconn(conn)


def init_db() -> None:
    """التأكد من وجود جداول المستخدمين والإحصائيات"""
    if not DATABASE_URL:
        logger.warning("⚠️ DATABASE_URL غير مضبوط — سيعمل البوت بدون قاعدة بيانات")
        return

    statements = [
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id    BIGINT PRIMARY KEY,
            username   VARCHAR(255),
            first_name VARCHAR(255),
            last_name  VARCHAR(255),
            created_at TIMESTAMP DEFAULT NOW()
        );""",
        """
        CREATE TABLE IF NOT EXISTS quiz_sessions (
            id               SERIAL PRIMARY KEY,
            user_id          BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            subject          VARCHAR(255) NOT NULL,
            total_questions  INT DEFAULT 0,
            correct_answers  INT DEFAULT 0,
            wrong_answers    INT DEFAULT 0,
            is_review        BOOLEAN DEFAULT FALSE,
            is_completed     BOOLEAN DEFAULT FALSE,
            start_time       TIMESTAMP DEFAULT NOW(),
            end_time         TIMESTAMP
        );""",
        """
        CREATE TABLE IF NOT EXISTS user_mistakes (
            user_id       BIGINT NOT NULL,
            question_id   INT NOT NULL,
            wrong_count   INT DEFAULT 1,
            last_wrong_at TIMESTAMP DEFAULT NOW(),
            PRIMARY KEY (user_id, question_id)
        );""",
    ]

    conn = None
    try:
        conn = get_conn()
        with conn.cursor() as cur:
            for sql in statements:
                cur.execute(sql)
        conn.commit()
        logger.info("✅ تم تهيئة قاعدة البيانات بنجاح")
    except Exception as e:
        logger.error(f"❌ خطأ في تهيئة قاعدة البيانات: {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            release_conn(conn)


async def register_user(user_id: int, username: str, first_name: str, last_name: str = "") -> None:
    if not DATABASE_URL:
        return
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _register_user_sync, user_id, username, first_name, last_name)


def _register_user_sync(user_id, username, first_name, last_name):
    conn = None
    try:
        conn = get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO users (user_id, username, first_name, last_name)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (user_id) DO UPDATE
                   SET username=EXCLUDED.username,
                       first_name=EXCLUDED.first_name,
                       last_name=EXCLUDED.last_name""",
                (user_id, username or "", first_name or "", last_name or ""),
            )
        conn.commit()
    except Exception as e:
        logger.error(f"خطأ في تسجيل المستخدم: {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            release_conn(conn)


async def get_user_stats(user_id: int) -> dict:
    if not DATABASE_URL:
        return {}
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _get_stats_sync, user_id)


def _get_stats_sync(user_id: int) -> dict:
    conn = None
    try:
        conn = get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT
                       COUNT(*)           AS sessions,
                       SUM(total_questions)   AS total_q,
                       SUM(correct_answers)   AS total_correct,
                       SUM(wrong_answers)     AS total_wrong
                   FROM quiz_sessions
                   WHERE user_id = %s AND is_completed = TRUE""",
                (user_id,),
            )
            row = cur.fetchone()
            sessions = row[0] or 0
            total_q = row[1] or 0
            total_correct = row[2] or 0
            total_wrong = row[3] or 0

            cur.execute(
                "SELECT COUNT(*) FROM user_mistakes WHERE user_id = %s",
                (user_id,),
            )
            mistakes = cur.fetchone()[0] or 0

        return {
            "sessions": sessions,
            "total_q": total_q,
            "total_correct": total_correct,
            "total_wrong": total_wrong,
            "mistakes": mistakes,
        }
    except Exception as e:
        logger.error(f"خطأ في جلب إحصائيات المستخدم: {e}")
        return {}
    finally:
        if conn:
            release_conn(conn)


async def get_leaderboard(limit: int = 10) -> list:
    if not DATABASE_URL:
        return []
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _get_leaderboard_sync, limit)


def _get_leaderboard_sync(limit: int) -> list:
    conn = None
    try:
        conn = get_conn()
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            cur.execute(
                """SELECT
                       u.user_id,
                       u.username,
                       u.first_name,
                       SUM(qs.correct_answers)   AS total_correct,
                       SUM(qs.total_questions)   AS total_q
                   FROM quiz_sessions qs
                   JOIN users u ON qs.user_id = u.user_id
                   WHERE qs.is_completed = TRUE
                   GROUP BY u.user_id, u.username, u.first_name
                   ORDER BY total_correct DESC
                   LIMIT %s""",
                (limit,),
            )
            return [dict(row) for row in cur.fetchall()]
    except Exception as e:
        logger.error(f"خطأ في جلب قائمة المتصدرين: {e}")
        return []
    finally:
        if conn:
            release_conn(conn)


async def get_all_user_ids() -> list[int]:
    """الحصول على جميع معرفات المستخدمين لإرسال إعلانات البث"""
    if not DATABASE_URL:
        return []
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _get_all_user_ids_sync)


def _get_all_user_ids_sync() -> list[int]:
    conn = None
    try:
        conn = get_conn()
        with conn.cursor() as cur:
            cur.execute("SELECT user_id FROM users ORDER BY created_at")
            return [row[0] for row in cur.fetchall()]
    except Exception as e:
        logger.error(f"خطأ في جلب معرفات المستخدمين: {e}")
        return []
    finally:
        if conn:
            release_conn(conn)


async def get_all_users() -> list[dict]:
    """الحصول على بيانات جميع المستخدمين كاملةً"""
    if not DATABASE_URL:
        return []
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _get_all_users_sync)


def _get_all_users_sync() -> list[dict]:
    conn = None
    try:
        conn = get_conn()
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                "SELECT user_id, username, first_name, last_name, created_at "
                "FROM users ORDER BY created_at DESC"
            )
            return [dict(row) for row in cur.fetchall()]
    except Exception as e:
        logger.error(f"خطأ في جلب بيانات المستخدمين: {e}")
        return []
    finally:
        if conn:
            release_conn(conn)


def _is_new_user_sync(user_id: int) -> bool:
    conn = None
    try:
        conn = get_conn()
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM users WHERE user_id = %s", (user_id,))
            return cur.fetchone() is None
    except Exception as e:
        logger.error(f"خطأ في التحقق من المستخدم: {e}")
        return False
    finally:
        if conn:
            release_conn(conn)


async def is_new_user(user_id: int) -> bool:
    """يتحقق هل المستخدم جديد (قبل التسجيل)"""
    if not DATABASE_URL:
        return False
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _is_new_user_sync, user_id)
