"""Punto de entrada de la aplicacion Pacta."""
import os

from app import create_app
from app.config import Config
from app.workers.escudo_worker import iniciar_worker

app = create_app()

if __name__ == "__main__":
    if not Config.DEBUG or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        iniciar_worker()
    app.run(
        host=os.environ.get("PACTA_BACKEND_HOST", "127.0.0.1"),
        port=Config.PORT,
        debug=Config.DEBUG,
    )
