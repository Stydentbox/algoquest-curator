import sys, pathlib
# rag/ модули импортируются как в скриптах (sys.path[0] = rag/)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rag"))
