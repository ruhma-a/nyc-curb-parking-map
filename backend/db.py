import os

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://curb:curb@localhost:5432/curb")
