from flask import Flask, render_template, request, redirect, url_for
from datetime import date
import datos

# Indicamos que los HTML están directamente en 'pacta_frontend'
app = Flask(__name__, template_folder='pacta_frontend', static_folder='static')

@app.route('/')
def index():
    return render_template('index.html')

# ==========================================
# GENERAL
# ==========================================
@app.route('/cliente/resumen')
def resumen_cliente():
    return render_template(
        'resumen.html',
        pagina_activa='resumen',
        metas=datos.metas,
        transacciones=datos.transacciones,
        solana=datos.mercado["solana"],
        historial_sol=datos.historial_precios
    )

@app.route('/cliente/mis-metas')
def mis_metas_cliente():
    total_metas = len(datos.metas)
    metas_activas = sum(1 for m in datos.metas if m["estado"] == "En progreso")
    return render_template(
        'mis_metas.html',
        pagina_activa='mis_metas',
        metas=datos.metas,
        total_metas=total_metas,
        metas_activas=metas_activas
    )

# ==========================================
# GESTIÓN
# ==========================================
@app.route('/cliente/mis-fondos')
def mis_fondos_cliente():
    return render_template(
        'mis_fondos.html',
        pagina_activa='mis_fondos',
        fondos=datos.fondos
    )

@app.route('/cliente/metas-personales')
def metas_personales_cliente():
    personales = [m for m in datos.metas if m["tipo"] == "Personal"]
    return render_template(
        'metas_personales.html',
        pagina_activa='metas_personales',
        metas=personales
    )

@app.route('/cliente/metas-compartidas')
def metas_compartidas_cliente():
    compartidas = [m for m in datos.metas if m["tipo"] == "Compartida"]
    return render_template(
        'metas_compartidas.html',
        pagina_activa='metas_compartidas',
        metas=compartidas
    )

@app.route('/cliente/transacciones')
def transacciones_cliente():
    return render_template(
        'transacciones.html',
        pagina_activa='transacciones',
        transacciones=datos.transacciones
    )

# ==========================================
# ECOSISTEMA
# ==========================================
@app.route('/cliente/solana')
def solana_cliente():
    return render_template(
        'solana.html',
        pagina_activa='solana',
        solana=datos.mercado["solana"],
        historial_sol=datos.historial_precios,
        velas_solana=datos.velas_solana
    )

# ==========================================
# FUNCIONALIDADES
# ==========================================
@app.route('/cliente/meta/<int:meta_id>')
def detalle_meta_cliente(meta_id):
    meta = next((m for m in datos.metas if m["id"] == meta_id), None)
    if not meta:
        return "Meta no encontrada", 404
    # Filtramos movimientos relacionados por el nombre de la meta
    movimientos_meta = [tx for tx in datos.transacciones if tx["meta"] == meta["titulo"]]
    return render_template(
        'detalle_meta.html',
        pagina_activa='mis_metas',
        meta=meta,
        movimientos=movimientos_meta
    )

@app.route('/cliente/nueva-meta', methods=['GET', 'POST'])
def nueva_meta_cliente():
    if request.method == 'POST':
        titulo = request.form.get('titulo')
        descripcion = request.form.get('descripcion') or 'Objetivo creado en Pacta.'
        tipo = request.form.get('tipo', 'Personal')
        moneda = request.form.get('moneda', '$')
        objetivo = float(request.form.get('objetivo', 100))
        fecha_fin = request.form.get('fecha_fin')
        color = request.form.get('color', '#8b5cf6')

        nuevo_id = max((m["id"] for m in datos.metas), default=0) + 1
        nueva = {
            "id": nuevo_id,
            "titulo": titulo,
            "descripcion": descripcion,
            "tipo": tipo,
            "moneda": moneda,
            "actual": 0,
            "objetivo": int(objetivo) if objetivo.is_integer() else objetivo,
            "fecha_creacion": date.today().isoformat(),
            "fecha_fin": fecha_fin,
            "estado": "En progreso",
            "color": color
        }
        if tipo == "Compartida":
            nueva["integrantes"] = ["Carlos"]

        datos.metas.insert(0, nueva)
        return redirect(url_for('mis_metas_cliente'))

    tipo_inicial = request.args.get('tipo', 'Personal')
    return render_template(
        'nueva_meta.html',
        pagina_activa='mis_metas',
        tipo_inicial=tipo_inicial
    )

if __name__ == '__main__':
    app.run(debug=True)
