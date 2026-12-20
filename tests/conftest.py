import atexit
import os
import shutil
import tempfile

# A caller-supplied URL wins: the continuous-integration backend job points this suite at a real
# PostgreSQL (含 pgvector 扩展) service so the row-lock and cascade assertions run on the engine
# that ships. Overriding the variable here would silently pull that run back onto SQLite.
# When nothing was supplied, the library lands on a directory of its own rather than a repo-relative
# file: two sessions started in one working tree used to share `./test.db`, and the `drop_all` below
# deleted tables the other session was mid-query on (`no such table: tasks`). Nor may an unset value
# fall through to `.env`, which names a developer's live database.
if not os.environ.get("DATABASE_URL"):
    _run_dir = tempfile.mkdtemp(prefix="hermes-test-")
    # Four slashes before the path: SQLAlchemy reads a third as a relative location.
    os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{_run_dir}/test.db"
    atexit.register(shutil.rmtree, _run_dir, True)  # ignore_errors: an interrupted run leaves nothing
# Hard assignment on purpose: the auth assertions compare against this exact key, and a shell or
# `.env` value leaking in would make those cases fail for a reason unrelated to the code.
os.environ["ADMIN_API_KEY"] = "change-me"
# 鉴权失败限流按客户端地址分桶，而 TestClient 的每个请求都算同一个地址：留着生产档位，
# 一条用例里断言「错 Key 返回 401」就会花掉下一条用例的额度。需要限流本身的用例再把这两个键改小。
os.environ["AUTH_ADMIN_FAIL_LIMIT"] = "100000"
os.environ["AUTH_TENANT_FAIL_LIMIT"] = "100000"

from app.database import Base, engine
from app import models  # noqa: F401


Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
