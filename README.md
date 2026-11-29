# Pacta

## Ejecutar el prototipo conectado

Se necesitan dos procesos Flask: el API backend y la interfaz web.

1. Configura `pacta-backend/.env` con las credenciales de Supabase y aplica el
   esquema y las migraciones documentadas en `pacta-backend/Agents.md`.
2. Desde una terminal, inicia el backend:

   ```powershell
   .\.venv\Scripts\python.exe pacta-backend\run.py
   ```

3. En otra terminal, inicia el frontend desde la raíz:

   ```powershell
   .\.venv\Scripts\python.exe pacta_frontend\app.py
   ```

4. Abre `http://127.0.0.1:5001`. El frontend usa por defecto el API en
   `http://127.0.0.1:5000`; cambia `PACTA_API_URL` si el backend está en otra URL.

El alta requiere Phantom para conectar y firmar el desafío de wallet. Las metas
se consultan y crean en el backend. El frontend usa `USE_MOCK_SOLANA=true` para
desarrollo; en ese modo no envíes fondos reales. Los fondos, movimientos y datos
de mercado de esas secciones continúan siendo demostrativos.