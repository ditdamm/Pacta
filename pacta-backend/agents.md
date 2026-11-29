\# AGENTS.md — Arquitectura, Reglas de Negocio y Estándares de Desarrollo de "Pactá"



\## 1. Identidad del Proyecto

\- \*\*Nombre:\*\* Pactá

\- \*\*Descripción:\*\* Plataforma web progresiva (PWA) de ahorro individual y colaborativo sobre la red Solana con custodia centralizada en Cuenta Maestra (\*Treasury Wallet\*), Libro Mayor auditable en Supabase, escudo automático contra caídas de mercado (-10% SOL → USDC) y gobernanza grupal con comprobantes criptográficos de no repudio.

\- \*\*Stack Tecnológico:\*\*

&#x20; - \*\*Frontend:\*\* React + CSS (PWA).

&#x20; - \*\*Backend / API:\*\* Python 3.11+ con Flask.

&#x20; - \*\*Base de Datos / Auth:\*\* Supabase (PostgreSQL).

&#x20; - \*\*Blockchain / DeFi:\*\* Solana (`solders` / `solana-py`), Jupiter API (swaps SOL ↔ USDC), Servicio \*Fee Payer\* en Node.js.



\---



\## 2. Patrón de Diseño y Estructura de Carpetas (Obligatorio)

El backend debe seguir estrictamente una \*\*Arquitectura en Capas (Layered Architecture)\*\* combinada con \*\*Service Layer\*\*, \*\*Repository Pattern\*\*, \*\*Adapter Pattern\*\* y \*\*Máquina de Estados (State Pattern)\*\*.



```text

pacta-backend/

├── app/

│   ├── routes/          # Capa 1: Controladores HTTP (solo reciben/responden JSON, cero lógica de negocio)

│   ├── services/        # Capa 2: Lógica de negocio, Máquina de Estados y cumplimiento de Bases y Condiciones

│   ├── repositories/    # Capa 3: Acceso exclusivo a Supabase / Libro Mayor (consultas SQL/ORM)

│   ├── adapters/        # Capa 4: Integración aislada con Solana RPC, Jupiter API y verificación de firmas

│   └── workers/         # Tareas programadas en segundo plano (Monitor de caída -10% de SOL)

├── agents.md

└── run.py

```



\### Reglas de Dependencia entre Capas:

\- `routes` → solo puede llamar a `services`. Nunca importa `repositories` ni `adapters`.

\- `services` → contiene las reglas de negocio y orquesta llamadas entre `repositories` y `adapters`.

\- `repositories` → único módulo autorizado para interactuar con el cliente de \*\*Supabase\*\*.

\- `adapters` → único módulo autorizado para interactuar con la red \*\*Solana\*\*, claves privadas y APIs externas. Debe soportar una interfaz intercambiable (`SolanaAdapter` / `MockSolanaAdapter`) para pruebas en demo.



\---



\## 3. Reglas Financieras y de Negocio (Inviolables)



1\. \*\*Custodia Centralizada + Libro Mayor (Ledger):\*\*

&#x20;  - Todos los aportes de los usuarios ingresan a una \*\*única Cuenta Maestra (\*Treasury Wallet\*)\*\* controlada por \*\*Pactá\*\*.

&#x20;  - La base de datos actúa como Libro Mayor estricto. Ningún saldo se acredita ni se debita sin un registro auditable y su `hash\_transaccion` verificado en Solana.

&#x20;  - \*\*Idempotencia:\*\* Antes de acreditar un `pago`, `SolanaAdapter` debe verificar que el `hash\_transaccion` esté confirmado en Solana, que tenga como destino la Cuenta Maestra y que no exista previamente en la tabla `pago`.



2\. \*\*Escudo Anti-Volatilidad (Stop-Loss Automático del 10%):\*\*

&#x20;  - El worker (`escudo\_worker.py`) + `EscudoService` monitorean periódicamente el precio de \*\*SOL/USDC\*\*.

&#x20;  - Si SOL cae un \*\*10% o más\*\* respecto al precio de referencia de las metas activas, el sistema dispara un swap en la Cuenta Maestra vía `JupiterAdapter` convirtiendo los fondos de \*\*SOL a USDC\*\* (1 USDC = 1 USD) para proteger el ahorro.



3\. \*\*Gobernanza Grupal y No Repudio Criptográfico:\*\*

&#x20;  - Una extracción grupal solo puede ejecutarse cuando `cuorum\_actual == cuorum\_necesario` (100% de aprobación de los miembros activos de la meta).

&#x20;  - Todo voto (`aprobado`) exige validar criptográficamente en `SolanaAdapter` la firma digital emitida por la `wallet` del usuario sobre un mensaje estructurado. El hash/firma resultante se guarda obligatoriamente en `cuorum.no\_repudio`.



\---



\## 4. Esquema de Base de Datos (Supabase / PostgreSQL)

Respetar exactamente los nombres de tablas, columnas y estados permitidos:

La migración `supabase/migrations/20261128230000_pacta_repository_rpcs.sql` conserva RPCs de una versión anterior. La implementación actual usa las funciones de `schema.sql` (`acreditar_pago`, `registrar_voto` y `registrar_conversion_escudo`) y la migración `supabase/migrations/20261130000000_gobernanza_depositos.sql` para liquidar depósitos y registrar salidas de miembros. Aplicar `schema.sql` en una base nueva y ejecutar las migraciones en orden. Para operaciones reales, `USDC_MINT` debe corresponder al cluster de `SOLANA_RPC_URL` y `USE_MOCK_SOLANA` debe ser `false`.



\- \*\*`usuario`\*\*: `id\_usuario` (PK), `nombre\_usuario`, `contraseña`, `wallet` (única y verificada), `hora\_fecha\_registro`.

\- \*\*`meta`\*\*: `id\_meta` (PK), `nombre\_meta`, `descripcion`, `tipo` (`personal` | `grupal`), `monto`, `abonado`, `estado` (`activo` | `suspendido` | `completado` | `cancelado`), `fecha\_inicio`, `fecha\_fin`.

\- \*\*`meta\_usuario`\*\*: `id\_meta` (FK), `id\_usuario` (FK), `hora\_fecha\_ingreso`, `estado` (`activo` | `salio` | `expulsado`).

\- \*\*`pago`\*\*: `id\_pago` (PK), `id\_meta` (FK), `id\_usuario` (FK), `monto`, `hash\_transaccion` (único), `hora\_fecha`, `estado` (`completada` | `error` | `procesando`).

\- \*\*`extraccion`\*\*: `id\_extraccion` (PK), `id\_meta` (FK), `motivo` (`meta completa` | `cancelacion` | `retiro de un miembro`), `descripcion`, `total`, `hash\_transaccion`, `cuorum\_necesario`, `cuorum\_actual`, `estado`.

\- \*\*`deposito`\*\*: `id\_deposito` (PK), `id\_extraccion` (FK), `id\_usuario` (FK), `cuenta\_destino`, `monto`, `estado`, `hora\_fecha\_deposito`.

\- \*\*`cuorum`\*\*: `id\_cuorum` (PK), `id\_extraccion` (FK), `id\_meta` (FK), `id\_usuario` (FK), `motivo`, `estado` (`aprobado` | `abstencion` | `no voto` | `negativo`), `no\_repudio`, `hora\_fecha`.



\---



\## 5. Cumplimiento Programático de Bases y Condiciones

Todo código generado en `services` debe hacer cumplir estas normas:

\- \*\*Art. 1.1 (Identidad):\*\* Impedir el registro o creación de metas si el usuario no acreditó una `wallet` válida de Solana mediante firma de propiedad.

\- \*\*Art. 1.2 (Tipos de Meta):\*\* Soportar flujos para `tipo = 'personal'` (1 integrante) y `tipo = 'grupal'` (N integrantes).

\- \*\*Art. 1.3 (Aprobación Unánime):\*\* `GobernanzaService` debe bloquear cualquier ejecución de `deposito` grupal si `cuorum\_actual < cuorum\_necesario`.

\- \*\*Art. 1.4 (Abandono Voluntario):\*\* Si un usuario abandona una meta grupal (`motivo = 'retiro de un miembro'`), marcar `meta\_usuario.estado = 'salio'`, recalcular el `cuorum\_necesario` restante y reembolsar su aporte completado menos una comisión del 5%, distribuida en partes iguales entre los miembros que permanecen. Si abandona el último miembro, la meta se cancela y recibe el saldo completo, sin comisión.

\- \*\*Art. 2.1 y 2.2 (Protección Legal de Pactá):\*\* Exigir aceptación de términos en el alta y bloquear el cierre de votaciones si falta el registro en `cuorum.no\_repudio`.



\---



\## 6. Convenciones de Código para el Agente

\- \*\*Seguridad:\*\* Jamás hardcodear llaves privadas (`TREASURY\_PRIVATE\_KEY` o claves de Supabase). Leer siempre desde variables de entorno (`.env`).

\- \*\*Transacciones Atómicas:\*\* Toda operación que actualice `meta.abonado` o cree registros en `deposito` tras una acción en Solana debe manejar excepciones explícitas (`try/except`) y registrar estados intermedios (`procesando` → `completada` o `error`) para evitar pérdida de sincronización entre el Libro Mayor y la blockchain.

\- \*\*Idioma:\*\* Mantener el español en nombres de tablas, campos, servicios de dominio (`MetaService`, `GobernanzaService`, `EscudoService`) y respuestas de error para el cliente.



