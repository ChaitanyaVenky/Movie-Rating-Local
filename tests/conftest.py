import os
import tempfile

# Keep tests out of the real library DB (this must run before database.py is imported).
os.environ.setdefault(
    "MOVIE_DB_PATH", os.path.join(tempfile.gettempdir(), "movie_rating_test.db")
)
