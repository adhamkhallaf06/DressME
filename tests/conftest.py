import os
import tempfile

# Point the app at a throwaway data dir before it's imported.
os.environ["DRESSME_DATA_DIR"] = tempfile.mkdtemp(prefix="dressme-test-")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("DRESSME_REMOVE_BG", "0")  # don't load the cut-out model in tests
os.environ["DRESSME_PASSWORD"] = ""  # ignore the password in .env; test_password_gate sets its own
