import os
import sys
import locale
import threading

os.environ["PYTHONIOENCODING"] = "utf-8"
os.environ["PYTHONUTF8"] = "1"
os.environ["LC_ALL"] = "en_US.UTF-8"
os.environ["LANG"] = "en_US.UTF-8"

try:
    locale.setlocale(locale.LC_ALL, "en_US.UTF-8")
except Exception:
    try:
        locale.setlocale(locale.LC_ALL, "")
    except Exception:
        pass

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

def _safe_excepthook(exc_type, exc_value, exc_tb):
    import traceback
    import time
    try:
        err_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_path = os.path.join(os.path.dirname(__file__), "error_log.txt")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n--- Exception at {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            f.write(err_text)
        if sys.stderr and hasattr(sys.stderr, "write"):
            sys.stderr.write(err_text)
    except Exception:
        pass

sys.excepthook = _safe_excepthook
if hasattr(threading, "excepthook"):
    threading.excepthook = lambda args: _safe_excepthook(args.exc_type, args.exc_value, args.exc_tb)

from mac_widget import GemTranslateApp, load_local_env


if __name__ == "__main__":
    load_local_env()
    GemTranslateApp().run()

