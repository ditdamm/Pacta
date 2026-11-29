"""Paquete principal de la aplicacion Pacta."""
from flask import Flask, jsonify
from flask_cors import CORS
from app.config import Config

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # Habilitar CORS para permitir peticiones desde el Frontend (React)
    CORS(app)

    # Ruta de prueba para verificar que el servidor está activo
    @app.route("/api/health", methods=["GET"])
    def health_check():
        return jsonify({
            "ok": True,
            "data": {"status": "Pactá API funcionando correctamente"},
            "error": None
        }), 200

    # Aquí iremos registrando los Blueprints (auth, metas, pagos, extracciones)
    return app
