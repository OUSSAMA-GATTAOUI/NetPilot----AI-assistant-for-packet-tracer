import os, sys
os.environ["QT_LOGGING_RULES"] = "qt.qpa.window=false"
if "--cli" in sys.argv:
    from netpilot.cli import run
else:
    from ui import run
run()
