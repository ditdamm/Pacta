# Pactá

Pactá es un MVP para un hackathon: una plataforma de metas de ahorro personales
y grupales con identidad vinculada a wallets de Solana. El backend Flask valida
las operaciones y mantiene el libro mayor en Supabase; el frontend actual es una
interfaz Flask/Jinja con CSS (no es todavía una aplicación React/PWA).

## Alcance actual del MVP

- Registro con nombre, contraseña, aceptación de términos y prueba de propiedad
  de wallet mediante firma de un desafío.
- Inicio y cierre de sesión desde el frontend.
- Creación y consulta de metas personales y grupales. Los objetivos se ingresan
  en SOL; el backend los convierte a lamports para guardarlos.
- Unión a una meta grupal mediante su identificador.
- Registro de aportes mediante una firma de transacción ya enviada; el backend
  verifica la transferencia antes de acreditar el ledger.
- Interfaces y lógica de backend para extracciones, votos y el Escudo, aún sin
  todas sus pantallas conectadas.

### Reglas de negocio principales

- El registro requiere aceptar los términos y demostrar la propiedad de una
  wallet Solana con una firma.
- Las extracciones grupales requieren aprobación unánime y cada voto lleva una
  firma verificable que se conserva como evidencia de no repudio.
- Si un miembro abandona una meta grupal, su reembolso se calcula según sus
  aportes completados y puede aplicarse una comisión del 5%, distribuida entre
  quienes permanecen. Si abandona el último miembro, la meta se cancela y se
  devuelve el saldo restante completo, sin comisión.
- El Escudo está pensado para actuar ante una caída del 10% de SOL respecto del
  precio de referencia; la conversión a USDC sigue simulada en este MVP.

Fondos, historial de transacciones y gráficos/precios mostrados en algunas
secciones del frontend todavía usan datos de demostración. En modo mock, la
pantalla de meta advierte que no se deben enviar fondos reales. El swap del
Escudo también es una simulación del MVP.

## Estructura

```text
.
├── pacta-backend/
│   ├── app/
│   │   ├── routes/       # Endpoints JSON de Flask
│   │   ├── services/     # Reglas de negocio
│   │   ├── repositories/ # Acceso a Supabase/PostgreSQL
│   │   ├── adapters/     # Solana, precios y servicios externos
│   │   └── workers/      # Tareas periódicas del Escudo
│   ├── supabase/
│   │   └── migrations/
│   ├── tests/
│   ├── schema.sql
│   ├── requirements.txt
│   └── run.py
└── pacta_frontend/
    ├── app.py            # Servidor web y proxy hacia el backend
    ├── pacta_frontend/   # Plantillas Jinja
    ├── static/css/
    ├── tests/
    └── requirements.txt
```

La arquitectura y las reglas de negocio detalladas están en
[pacta-backend/agents.md](pacta-backend/agents.md).

## Requisitos

- Python y PowerShell en Windows (los comandos siguientes usan el entorno
  virtual `.venv` ubicado en la raíz).
- Un proyecto Supabase para registro y persistencia de usuarios/metas.
- Phantom instalado en el navegador para firmar el desafío durante el registro.

## Instalación

Desde la raíz del repositorio:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r pacta-backend\requirements.txt -r pacta_frontend\requirements.txt
```

### Configurar Supabase

1. Crea un proyecto Supabase.
2. En su **SQL Editor**, ejecuta el contenido completo de
   [pacta-backend/schema.sql](pacta-backend/schema.sql) sobre una base nueva.
   Esto crea tablas, tipos, funciones, trigger, RLS y permisos del rol
   `service_role`.
3. Ejecuta después
   [20261130000000_gobernanza_depositos.sql](pacta-backend/supabase/migrations/20261130000000_gobernanza_depositos.sql).
   La migración
   [20261129010000_permisos_service_role.sql](pacta-backend/supabase/migrations/20261129010000_permisos_service_role.sql)
   es idempotente y cubre instalaciones donde faltan esos permisos. La tabla de
   desafíos ya está en `schema.sql`; `20261129000000_desafio_wallet.sql` solo es
   necesaria si la base existente todavía no tiene esa tabla.
4. No apliques
   `20261128230000_pacta_repository_rpcs.sql` a la base del esquema actual: es
   una migración heredada de una versión anterior.
5. Crea `pacta-backend/.env` con las credenciales del servidor:

   ```dotenv
   SUPABASE_URL=https://<project-ref>.supabase.co
   SUPABASE_SERVICE_ROLE_KEY=<clave-privada-del-proyecto>
   FLASK_ENV=development
   USE_MOCK_SOLANA=true
   PORT=5000
   ```

   Usa la clave privada `service_role` solo en el backend. Nunca la pongas en
   el frontend, en el navegador o en el repositorio. El `.env` está ignorado
   por Git.

Para probar transacciones reales se necesita una Cuenta Maestra configurada
solo en el backend, un RPC y una clave privada de tesorería con fondos de prueba
en el mismo cluster. Configura `USE_MOCK_SOLANA=false`,
`SOLANA_RPC_URL` y `TREASURY_PRIVATE_KEY`; `USDC_MINT` debe pertenecer al mismo
cluster. No uses fondos reales para una demostración. El MVP no construye una
transacción de aporte en el frontend: el usuario tendría que enviarla y luego
presentar su firma para que el backend la verifique.

## Ejecutar localmente

Se ejecutan dos procesos en terminales separadas, ambos desde la raíz:

```powershell
# Terminal 1: API backend
.\.venv\Scripts\python.exe pacta-backend\run.py
```

```powershell
# Terminal 2: frontend
.\.venv\Scripts\python.exe pacta_frontend\app.py
```

Abre el frontend en <http://127.0.0.1:5001/>. El backend escucha en
<http://127.0.0.1:5000>; su comprobación de salud es
<http://127.0.0.1:5000/api/health>. `GET /` en el backend no sirve una página y
puede responder `404`.

El frontend llama al backend desde su servidor Flask. Su URL predeterminada es
`http://127.0.0.1:5000`; para cambiarla, define `PACTA_API_URL` antes de iniciar
el frontend:

```powershell
$env:PACTA_API_URL = "http://127.0.0.1:5000"
$env:PACTA_FRONTEND_PORT = "5001"
.\.venv\Scripts\python.exe pacta_frontend\app.py
```

El backend se enlaza a `127.0.0.1` por defecto. No lo expongas en una red con
`debug` activado; el servidor integrado de Flask/Werkzeug es solo para
desarrollo. Si frontend y backend se despliegan en máquinas o contenedores
distintos, `PACTA_API_URL` debe ser una dirección alcanzable desde el proceso
del frontend, no necesariamente desde el navegador.

### Recorrido sugerido para el demo

1. Abre el frontend en un navegador con Phantom.
2. En **Crear cuenta**, conecta la wallet, completa usuario y contraseña,
   acepta los términos y firma el mensaje de verificación. La firma no es una
   transacción ni envía fondos.
3. Inicia sesión y crea una meta personal o grupal con monto en SOL y fecha
   futura.
4. Para probar una meta grupal, registra otro usuario con otra wallet e ingresa
   el ID de la meta en **Metas compartidas**.
5. En modo mock no intentes depositar fondos. Las tarjetas de fondos, historial
   y mercado son demostrativas.

## API disponible

Todas las respuestas siguen el formato `{"ok": ..., "data": ..., "error": ...}`.

| Método | Ruta | Función |
|---|---|---|
| `GET` | `/api/health` | Estado del backend |
| `POST` | `/api/auth/desafio-wallet` | Crear desafío para probar propiedad de wallet |
| `POST` | `/api/auth/registro` | Registrar usuario con firma y aceptación de términos |
| `POST` | `/api/auth/login` | Iniciar sesión con wallet y contraseña |
| `POST` | `/api/metas` | Crear meta personal o grupal |
| `GET` | `/api/metas/usuario/<id_usuario>` | Listar metas del usuario |
| `POST` | `/api/metas/<id_meta>/unirse` | Unirse a una meta grupal |
| `POST` | `/api/metas/<id_meta>/abandonar` | Solicitar abandono de una meta |
| `GET` | `/api/pagos/cuenta-maestra` | Obtener dirección pública y modo mock/real |
| `POST` | `/api/pagos/registrar` | Verificar y acreditar el hash de un aporte |
| `POST` | `/api/extracciones` | Crear solicitud de extracción |
| `GET` | `/api/extracciones/<id>/mensaje-voto` | Obtener mensaje canónico para firmar un voto |
| `POST` | `/api/extracciones/<id>/votar` | Registrar voto firmado |
| `POST` | `/api/extracciones/<id>/reintentar` | Reintentar una extracción elegible |

El frontend actual conecta autenticación, metas y registro de pagos. La
gobernanza/extracciones aún no tiene un flujo de interfaz completo.

## Pruebas

Desde la raíz del repositorio:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s pacta-backend\tests -v
.\.venv\Scripts\python.exe -m unittest discover -s pacta_frontend\tests -v
```

Las pruebas usan mocks para Supabase y Solana; no sustituyen una prueba de
extremo a extremo con un proyecto Supabase, Phantom y una transacción en
Devnet.

## Estado de seguridad y producción

Este repositorio es un MVP de hackathon, no una plataforma lista para producción.
No publiques claves privadas ni la clave `service_role`; no envíes fondos reales
en modo mock. Antes de una exposición pública hacen falta, como mínimo,
autenticación/autorización robusta entre el frontend y todos los endpoints,
configuración de sesiones y secretos de producción, revisión de seguridad y
pruebas de transacciones en un entorno controlado. Mantén el servidor de
desarrollo de Flask limitado a localhost.
