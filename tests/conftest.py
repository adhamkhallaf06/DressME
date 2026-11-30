import os
import tempfile

# Point the app at a throwaway data dir before it's imported.
os.environ["DRESSME_DATA_DIR"] = tempfile.mkdtemp(prefix="dressme-test-")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
