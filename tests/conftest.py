import os

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///./test.db"

from app.database import Base, engine
from app import models  # noqa: F401


Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
