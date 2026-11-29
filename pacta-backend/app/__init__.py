"""Paquete principal de la aplicacion Pacta."""
from flask import Flask, jsonify
from flask_cors import CORS
from app.config import Config
from app.routes.auth_routes import auth_bp
from app.routes.extraccion_routes import extraccion_bp
from app.routes.meta_routes import meta_bp
from app.routes.pago_routes import pago_bp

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

    app.register_blueprint(auth_bp)
    app.register_blueprint(meta_bp)
    app.register_blueprint(pago_bp)
    app.register_blueprint(extraccion_bp)

    return app
