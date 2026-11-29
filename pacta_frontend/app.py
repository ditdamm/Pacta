import json
import os
import secrets
from datetime import datetime
from functools import wraps
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import datos


app = Flask(__name__, template_folder="pacta_frontend", static_folder="static")
app.secret_key = os.environ.get("PACTA_FRONTEND_SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
API_BASE_URL = os.environ.get("PACTA_API_URL", "http://127.0.0.1:5000").rstrip("/")


def _backend_request(path, method="GET", payload=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    outgoing = Request(
        f"{API_BASE_URL}{path}",
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(outgoing, timeout=10) as response:
            status = response.status
            response_body = response.read()
    except HTTPError as error:
        status = error.code
        response_body = error.read()
    except (URLError, TimeoutError):
        return {
            "ok": False,
            "data": None,
            "error": "No se pudo conectar con la API de Pactá. Comprueba que el backend esté iniciado.",
        }, 503

    try:
        return json.loads(response_body.decode("utf-8")), status
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {
            "ok": False,
            "data": None,
            "error": "La API de Pactá devolvió una respuesta inválida.",
        }, 502


def _respuesta_api(path, method="GET", payload=None):
    body, status = _backend_request(path, method, payload)
    return jsonify(body), status


def _guardar_sesion_usuario(body, status):
    usuario = body.get("data") if isinstance(body, dict) else None
    if not (200 <= status < 300) or not isinstance(usuario, dict):
        return body, status

    id_usuario = usuario.get("id_usuario")
    wallet = usuario.get("wallet")
    if not id_usuario or not wallet:
        return {
            "ok": False,
            "data": None,
            "error": "La API autenticó al usuario, pero no devolvió su identificador y wallet.",
        }, 502

    session.clear()
    session["usuario"] = {
        "id_usuario": id_usuario,
        "nombre_usuario": usuario.get("nombre_usuario", ""),
        "wallet": wallet,
    }
    return body, status


def _requiere_sesion(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("usuario"):
            flash("Inicia sesión para acceder a tu espacio de Pactá.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)

    return wrapped


def _fecha_corta(valor):
    if not valor:
        return ""
    try:
        return datetime.fromisoformat(valor.replace("Z", "+00:00")).date().isoformat()
    except (AttributeError, TypeError, ValueError):
        return str(valor)


def _meta_para_vista(fila):
    meta = fila.get("meta") if isinstance(fila, dict) else None
    if not isinstance(meta, dict):
        return None

    estados = {
        "activo": "En progreso",
        "completado": "Completada",
        "cancelado": "Cancelada",
        "suspendido": "Suspendida",
    }
    return {
        "id": str(meta.get("id_meta", "")),
        "titulo": meta.get("nombre_meta", "Meta sin nombre"),
        "descripcion": meta.get("descripcion") or "",
        "tipo": "Compartida" if meta.get("tipo") == "grupal" else "Personal",
        "moneda": "SOL ",
        "actual": round(int(meta.get("abonado") or 0) / 1_000_000_000, 9),
        "objetivo": round(int(meta.get("monto") or 0) / 1_000_000_000, 9),
        "fecha_creacion": _fecha_corta(meta.get("creada_en") or fila.get("hora_fecha_ingreso")),
        "fecha_fin": _fecha_corta(meta.get("fecha_fin")),
        "estado": estados.get(meta.get("estado"), str(meta.get("estado", "Desconocido"))),
        "integrantes": [],
    }


def _metas_del_usuario():
    usuario = session["usuario"]
    body, status = _backend_request(
        f"/api/metas/usuario/{quote(str(usuario['id_usuario']), safe='')}"
    )
    if not (200 <= status < 300):
        flash(body.get("error", "No se pudieron cargar tus metas."), "error")
        return []
    if not isinstance(body.get("data"), list):
        flash("La API devolvió una lista de metas inválida.", "error")
        return []
    return [
        meta
        for meta in (_meta_para_vista(fila) for fila in body["data"])
        if meta is not None
    ]


@app.get("/")
def index():
    if session.get("usuario"):
        return redirect(url_for("resumen_cliente"))
    return render_template("index.html")


@app.post("/auth/desafio-wallet")
def desafio_wallet():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "data": None, "error": "Envía un objeto JSON."}), 400
    return _respuesta_api("/api/auth/desafio-wallet", "POST", body)


@app.post("/auth/registro")
def registrar_usuario():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "data": None, "error": "Envía un objeto JSON."}), 400
    response, status = _backend_request("/api/auth/registro", "POST", body)
    response, status = _guardar_sesion_usuario(response, status)
    return jsonify(response), status


@app.post("/auth/login")
def login_usuario():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "data": None, "error": "Envía un objeto JSON."}), 400
    response, status = _backend_request("/api/auth/login", "POST", body)
    response, status = _guardar_sesion_usuario(response, status)
    return jsonify(response), status


@app.post("/cerrar-sesion")
def cerrar_sesion():
    session.clear()
    return redirect(url_for("index"))


@app.get("/cliente/resumen")
@_requiere_sesion
def resumen_cliente():
    metas = _metas_del_usuario()
    return render_template(
        "resumen.html",
        pagina_activa="resumen",
        metas=metas,
        transacciones=datos.transacciones,
        solana=datos.mercado["solana"],
        historial_sol=datos.historial_precios,
    )


@app.get("/cliente/mis-metas")
@_requiere_sesion
def mis_metas_cliente():
    metas = _metas_del_usuario()
    return render_template(
        "mis_metas.html",
        pagina_activa="mis_metas",
        metas=metas,
        total_metas=len(metas),
        metas_activas=sum(1 for meta in metas if meta["estado"] == "En progreso"),
    )


@app.get("/cliente/mis-fondos")
@_requiere_sesion
def mis_fondos_cliente():
    return render_template(
        "mis_fondos.html",
        pagina_activa="mis_fondos",
        fondos=datos.fondos,
    )


@app.get("/cliente/metas-personales")
@_requiere_sesion
def metas_personales_cliente():
    metas = [meta for meta in _metas_del_usuario() if meta["tipo"] == "Personal"]
    return render_template(
        "metas_personales.html",
        pagina_activa="metas_personales",
        metas=metas,
    )


@app.get("/cliente/metas-compartidas")
@_requiere_sesion
def metas_compartidas_cliente():
    metas = [meta for meta in _metas_del_usuario() if meta["tipo"] == "Compartida"]
    return render_template(
        "metas_compartidas.html",
        pagina_activa="metas_compartidas",
        metas=metas,
    )


@app.post("/cliente/unirse-meta")
@_requiere_sesion
def unirse_a_meta():
    id_meta = (request.form.get("id_meta") or "").strip()
    if not id_meta:
        flash("Ingresa el identificador de la meta grupal.", "error")
        return redirect(url_for("metas_compartidas_cliente"))

    response, status = _backend_request(
        f"/api/metas/{quote(id_meta, safe='')}/unirse",
        "POST",
        {"id_usuario": session["usuario"]["id_usuario"]},
    )
    if 200 <= status < 300:
        flash("Te uniste a la meta grupal.", "success")
    else:
        flash(response.get("error", "No se pudo unir a la meta."), "error")
    return redirect(url_for("metas_compartidas_cliente"))


@app.get("/cliente/transacciones")
@_requiere_sesion
def transacciones_cliente():
    return render_template(
        "transacciones.html",
        pagina_activa="transacciones",
        transacciones=datos.transacciones,
    )


@app.get("/cliente/solana")
@_requiere_sesion
def solana_cliente():
    return render_template(
        "solana.html",
        pagina_activa="solana",
        solana=datos.mercado["solana"],
        historial_sol=datos.historial_precios,
        velas_solana=datos.velas_solana,
    )


@app.get("/cliente/meta/<meta_id>")
@_requiere_sesion
def detalle_meta_cliente(meta_id):
    meta = next((meta for meta in _metas_del_usuario() if meta["id"] == meta_id), None)
    if not meta:
        return "Meta no encontrada", 404
    cuenta_body, cuenta_status = _backend_request("/api/pagos/cuenta-maestra")
    cuenta_maestra = None
    modo_demo = True
    if 200 <= cuenta_status < 300 and isinstance(cuenta_body.get("data"), dict):
        cuenta_maestra = cuenta_body["data"].get("wallet")
        modo_demo = cuenta_body["data"].get("modo_demo", True)
    else:
        flash(cuenta_body.get("error", "No se pudo consultar la Cuenta Maestra."), "error")
    return render_template(
        "detalle_meta.html",
        pagina_activa="mis_metas",
        meta=meta,
        movimientos=[],
        cuenta_maestra=cuenta_maestra,
        modo_demo=modo_demo,
    )


@app.post("/cliente/meta/<meta_id>/depositar")
@_requiere_sesion
def registrar_deposito(meta_id):
    hash_transaccion = (request.form.get("hash_transaccion") or "").strip()
    if not hash_transaccion:
        flash("Ingresa la firma de la transacción confirmada en Solana.", "error")
        return redirect(url_for("detalle_meta_cliente", meta_id=meta_id))

    response, status = _backend_request(
        "/api/pagos/registrar",
        "POST",
        {
            "id_meta": meta_id,
            "id_usuario": session["usuario"]["id_usuario"],
            "hash_transaccion": hash_transaccion,
        },
    )
    if 200 <= status < 300:
        flash("El aporte fue verificado y acreditado en la meta.", "success")
    else:
        flash(response.get("error", "No se pudo verificar el aporte."), "error")
    return redirect(url_for("detalle_meta_cliente", meta_id=meta_id))


@app.route("/cliente/nueva-meta", methods=["GET", "POST"])
@_requiere_sesion
def nueva_meta_cliente():
    if request.method == "POST":
        tipo_frontend = request.form.get("tipo", "Personal")
        tipo = "grupal" if tipo_frontend == "Compartida" else "personal"
        payload = {
            "id_creador": session["usuario"]["id_usuario"],
            "nombre_meta": (request.form.get("titulo") or "").strip(),
            "descripcion": (request.form.get("descripcion") or "").strip(),
            "tipo": tipo,
            "monto": request.form.get("objetivo"),
            "fecha_fin": request.form.get("fecha_fin"),
        }
        response, status = _backend_request("/api/metas", "POST", payload)
        if 200 <= status < 300:
            flash("La meta se creó correctamente.", "success")
            return redirect(url_for("mis_metas_cliente"))
        flash(response.get("error", "No se pudo crear la meta."), "error")
        return redirect(url_for("nueva_meta_cliente", tipo=tipo_frontend))

    tipo_inicial = request.args.get("tipo", "Personal")
    if tipo_inicial not in {"Personal", "Compartida"}:
        tipo_inicial = "Personal"
    return render_template(
        "nueva_meta.html",
        pagina_activa="mis_metas",
        tipo_inicial=tipo_inicial,
    )


if __name__ == "__main__":
    app.run(
        host=os.environ.get("PACTA_FRONTEND_HOST", "127.0.0.1"),
        port=int(os.environ.get("PACTA_FRONTEND_PORT", "5001")),
        debug=os.environ.get("PACTA_FRONTEND_DEBUG", "false").lower() == "true",
    )
