"""Servidor de producao local (Waitress) — usado pelo servico Windows CentralGraficaLocal.
Uso manual: .venv\\Scripts\\python.exe scripts\\servidor.py
"""
import logging
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
os.chdir(BASE)
sys.path.insert(0, str(BASE))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

log_dir = BASE / "backups"
log_dir.mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(log_dir / "servidor.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)

import django  # noqa: E402

django.setup()

from django.core.wsgi import get_wsgi_application  # noqa: E402

from waitress import serve  # noqa: E402

if __name__ == "__main__":
    logging.info("CentralGrafica iniciando em 0.0.0.0:8000 (Waitress)")
    serve(get_wsgi_application(), host="0.0.0.0", port=8000, threads=8)
