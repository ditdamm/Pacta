# ==========================================
# PACTA - DATOS SIMULADOS

mercado = {
    "solana": {
        "nombre": "Solana",
        "simbolo": "SOL",
        "precio": 185.42,
        "cambio_24h": 5.28,
        "capitalizacion": 87500000000,
        "volumen_24h": 3250000000,
        "oferta_circulante": 472000000
    }
}

historial_precios = [
    {"dia": "Lun", "precio": 172},
    {"dia": "Mar", "precio": 175},
    {"dia": "Mié", "precio": 169},
    {"dia": "Jue", "precio": 178},
    {"dia": "Vie", "precio": 181},
    {"dia": "Sáb", "precio": 176},
    {"dia": "Dom", "precio": 185.42}
]

metas = [
    {
        "id": 1,
        "titulo": "Fondo de emergencia",
        "descripcion": "Reserva personal para imprevistos.",
        "tipo": "Personal",
        "moneda": "$",
        "actual": 850,
        "objetivo": 1000,
        "fecha_creacion": "2026-09-01",
        "fecha_fin": "2026-12-31",
        "estado": "En progreso"
    },
    {
        "id": 2,
        "titulo": "Viaje a la costa",
        "descripcion": "Ahorro colectivo para fin de semana.",
        "tipo": "Compartida",
        "moneda": "$",
        "actual": 650,
        "objetivo": 1000,
        "fecha_creacion": "2026-10-10",
        "fecha_fin": "2026-12-15",
        "estado": "En progreso",
        "integrantes": ["Carlos", "María", "Sofía", "Diego", "Valentina"]
    },
    {
        "id": 3,
        "titulo": "Setup de escritorio",
        "descripcion": "Monitor y silla ergonómica.",
        "tipo": "Personal",
        "moneda": "$",
        "actual": 500,
        "objetivo": 500,
        "fecha_creacion": "2026-08-15",
        "fecha_fin": "2026-11-01",
        "estado": "Completada"
    },
    {
        "id": 4,
        "titulo": "Cena de fin de año",
        "descripcion": "Fondo común para la reunión anual.",
        "tipo": "Compartida",
        "moneda": "$",
        "actual": 180,
        "objetivo": 300,
        "fecha_creacion": "2026-10-01",
        "fecha_fin": "2026-11-20",
        "estado": "Excedida de plazo",
        "integrantes": ["Carlos", "Lucía", "Pedro", "Andrés"]
    },
    {
        "id": 5,
        "titulo": "Concierto de rock",
        "descripcion": "Entradas y traslado grupal.",
        "tipo": "Compartida",
        "moneda": "$",
        "actual": 50,
        "objetivo": 200,
        "fecha_creacion": "2026-09-12",
        "fecha_fin": "2026-10-30",
        "estado": "Cancelada",
        "integrantes": ["Carlos", "Tomás", "Julieta"]
    }
]

fondos = [
    {"id": 1, "nombre": "Billetera Principal USD", "tipo": "Cuenta digital", "saldo": 1450.00, "moneda": "USD", "simbolo": "$"},
    {"id": 2, "nombre": "Ahorro en Pesos", "tipo": "Caja de ahorro", "saldo": 320000.00, "moneda": "ARS", "simbolo": "$"},
    {"id": 3, "nombre": "Billetera Solana", "tipo": "Cripto / Web3", "saldo": 4.50, "moneda": "SOL", "simbolo": "◈"}
]


transacciones = [
    {"id": "TX-001", "meta": "Fondo de emergencia", "concepto": "Aporte mensual", "tipo": "Ingreso", "monto": 250, "moneda": "USD", "fecha": "2026-11-18", "estado": "Completado"},
    {"id": "TX-002", "meta": "Viaje a la costa", "concepto": "Aporte grupal", "tipo": "Ingreso", "monto": 150, "moneda": "USD", "fecha": "2026-11-20", "estado": "Completado"}
]

velas_solana = [
    {"hora": "08:00", "apertura": 170.0, "cierre": 173.5, "maximo": 175.0, "minimo": 169.0, "tipo": "alza", "vol": 45},
    {"hora": "09:00", "apertura": 173.5, "cierre": 171.2, "maximo": 174.5, "minimo": 170.0, "tipo": "baja", "vol": 32},
    {"hora": "10:00", "apertura": 171.2, "cierre": 176.8, "maximo": 178.0, "minimo": 170.8, "tipo": "alza", "vol": 68},
    {"hora": "11:00", "apertura": 176.8, "cierre": 179.4, "maximo": 181.0, "minimo": 175.5, "tipo": "alza", "vol": 80},
    {"hora": "12:00", "apertura": 179.4, "cierre": 175.0, "maximo": 180.0, "minimo": 173.8, "tipo": "baja", "vol": 54},
    {"hora": "13:00", "apertura": 175.0, "cierre": 172.5, "maximo": 176.2, "minimo": 171.0, "tipo": "baja", "vol": 61},
    {"hora": "14:00", "apertura": 172.5, "cierre": 177.9, "maximo": 179.0, "minimo": 172.0, "tipo": "alza", "vol": 72},
    {"hora": "15:00", "apertura": 177.9, "cierre": 182.3, "maximo": 183.5, "minimo": 177.0, "tipo": "alza", "vol": 95},
    {"hora": "16:00", "apertura": 182.3, "cierre": 180.1, "maximo": 184.0, "minimo": 179.2, "tipo": "baja", "vol": 48},
    {"hora": "17:00", "apertura": 180.1, "cierre": 184.6, "maximo": 186.0, "minimo": 179.8, "tipo": "alza", "vol": 88},
    {"hora": "18:00", "apertura": 184.6, "cierre": 181.8, "maximo": 185.5, "minimo": 180.5, "tipo": "baja", "vol": 42},
    {"hora": "19:00", "apertura": 181.8, "cierre": 183.9, "maximo": 185.2, "minimo": 181.0, "tipo": "alza", "vol": 76},
    {"hora": "20:00", "apertura": 183.9, "cierre": 182.1, "maximo": 184.8, "minimo": 181.2, "tipo": "baja", "vol": 51},
    {"hora": "21:00", "apertura": 182.1, "cierre": 184.8, "maximo": 186.5, "minimo": 181.8, "tipo": "alza", "vol": 84},
    {"hora": "22:00", "apertura": 184.8, "cierre": 183.7, "maximo": 185.9, "minimo": 182.9, "tipo": "baja", "vol": 63},
    {"hora": "23:00", "apertura": 183.7, "cierre": 185.42, "maximo": 187.2, "minimo": 183.1, "tipo": "alza", "vol": 91},
]

