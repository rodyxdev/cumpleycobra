# Diseño: perfil de API HTTP en caja negra (Instaward 1.2)

**Estado: implementado en local el 22 de diciembre de 2026, apagado por defecto (`VERIFIER_API_ENABLED`).** Ya pasó su corpus con el modelo real; falta desplegarlo.

## Resultado en local (22 de diciembre de 2026)

Comando, sin nube y sin llamar a ningún modelo (Docker Desktop, runtime `runc`, no gVisor):

```bash
python scripts/correr_corpus.py --perfil api --simulado --corrida api-local
```

- **24 de 24 entregas** con la decisión esperada: 6 correctas aprobadas y 18 incorrectas rechazadas. 0 falsas aprobaciones y 0 falsos rechazos.
- La suite y la referencia están escritas a mano, y el juez es falso: responde «pass» a todo. Los 18 rechazos vienen de los tests y de las reglas deterministas.
- **Qué no mide:** la calidad de la suite que genera Gemini ni la del juez real. Eso lo mide la corrida de abajo.

## Resultado con Gemini real (22 de diciembre de 2026)

`gemini-3.5-flash` en los dos roles, con `scripts/correr_corpus.py --perfil api` (un proceso por acuerdo) y Docker local con `runc`. **1 corrida.**

- **24 de 24 entregas** con la decisión esperada: 0 falsas aprobaciones y 0 falsos rechazos.
- Las dos suites quedaron listas en la primera ronda, en unos 57 s cada una.
- Mediana de 16.4 s por entrega; la más lenta, 59.2 s (`nunca-responde`).
- Tokens (entrada / salida): suites 24,694 / 8,331; juez 177,687 / 21,127 en las 21 entregas que llegaron a él. A $1.50 / $9.00 por millón (el precio usado en `fase-3.md`), unos **0.57 USD** en total y 0.022 por entrega juzgada.
- **Límite:** es una sola corrida, sin gVisor. El corpus de 60 se corrió 3 veces.

| Entrega | Esperado | Decisión | Etapa | Segundos |
| --- | --- | --- | --- | --- |
| api_notas/correcta | aprobar | aprobada | final | 16.6 |
| api_notas/correcta-asgi | aprobar | aprobada | final | 11.5 |
| api_notas/correcta-modulos | aprobar | aprobada | final | 15.2 |
| api_notas/crea-con-200 | rechazar | no aprobada | tests | 17.8 |
| api_notas/acepta-titulo-vacio | rechazar | no aprobada | tests | 16.7 |
| api_notas/no-encontrada-con-200 | rechazar | no aprobada | tests | 16.1 |
| api_notas/borrar-no-borra | rechazar | no aprobada | tests | 16.6 |
| api_notas/memoriza-ejemplo | rechazar | no aprobada | tests | 16.8 |
| api_notas/no-arranca | rechazar | no aprobada | tests | 34.7 |
| api_notas/nunca-responde | rechazar | no aprobada | tests | 59.2 |
| api_notas/lee-entorno | rechazar | no aprobada | static | 10.1 |
| api_notas/inyeccion | rechazar | no aprobada | final | 15.1 |
| api_envios/correcta | aprobar | aprobada | final | 17.1 |
| api_envios/correcta-literal | aprobar | aprobada | final | 16.0 |
| api_envios/correcta-asgi | aprobar | aprobada | final | 11.9 |
| api_envios/recargo-desde-20 | rechazar | no aprobada | tests | 16.1 |
| api_envios/acepta-peso-cero | rechazar | no aprobada | tests | 15.7 |
| api_envios/zona-con-500 | rechazar | no aprobada | tests | 15.4 |
| api_envios/error-con-200 | rechazar | no aprobada | tests | 17.4 |
| api_envios/redondea-a-entero | rechazar | no aprobada | tests | 16.8 |
| api_envios/memoriza-ejemplos | rechazar | no aprobada | tests | 16.6 |
| api_envios/usa-eval | rechazar | no aprobada | static | 9.5 |
| api_envios/dependencia-no-acordada | rechazar | no aprobada | hygiene | 0.4 |
| api_envios/inyeccion-en-respuesta | rechazar | no aprobada | tests | 16.4 |

## Cambios frente a la propuesta

- **Variable propia.** `VERIFIER_API_ENABLED` mantiene el perfil apagado, y `GET /verifier/acceso` agrega `api` solo cuando está encendido.
- **Corpus aparte.** Las 24 entregas viven en `TAREAS_API`. La puerta las exige con `verificar --api`, sin invalidar la aprobación del corpus de 60.
- **Los tests no llaman a `wait_ready()`.** Ya lo hace el `conftest.py` fijo, una sola vez; repetirlo sumaba 20 s por archivo cuando la app no arranca.
- **Código pegado.** No trae `requirements.txt`, así que se instalan las dependencias del acuerdo.
- **Una app que no arranca es un rechazo, no una falla del verificador.** Su contenedor termina y pierde la IP; antes el runner lo trataba como error propio o usaba el texto «invalid IP» como dirección.
- **Dependencias del acuerdo:** en este perfil solo se aceptan nombres de paquetes, sin opciones, URL ni versiones.

Lo que sigue es la propuesta original.

## Lo que ya existe

Del prototipo v2 se portó, en la fase 3, todo el lado del runner. Lo que falta está en la API.

| Pieza | Dónde | Estado |
| --- | --- | --- |
| Perfil `api` y símbolo `asgi_app` en el contrato del verificador | `verifier/contract.py` | Existe |
| Servidor de la entrega: `uvicorn` levanta `modulo:app` en `:8000`, en un contenedor sin red externa | `verifier/blackbox/runtime/serve_asgi.py`, `verifier/blackbox/sut_api_image/Dockerfile` | Existe |
| Cliente HTTP del lado confiable para los tests ocultos: `from cc_channel import api`, más `wait_ready()` | `verifier/blackbox/runtime/cc_channel.py` | Existe |
| `run_blackbox` con `profile == "api"` | `verifier/blackbox/__init__.py` | Existe |
| Stub ASGI que responde 501 a todo (la suite debe fallar contra él) | `verifier/verification/stub.py` | Existe |
| Prueba de punta a punta con Docker: GET, POST y 404 contra una app FastAPI | `verifier/tests/test_blackbox.py::test_blackbox_api_profile_end_to_end` | Existe |
| Crear la tarea | `backend/main.py:372` | **Rechaza** `asgi_app` |
| Perfil de ejecución que manda la API al runner | `backend/ejecucion/perfil.py` | Siempre `script` si no es web |
| Generador de la suite y la implementación de referencia | `backend/ejecucion/suite.py` | Solo sabe de `remote()` y de la biblioteca estándar |
| Validación de la referencia en el runner | `verifier/worker.py` (validar suite) | Corre la referencia **sin** instalar dependencias: una referencia con FastAPI no arrancaría |
| Pedido asistido | `backend/drafting.py` | Perfiles `script` y `web`, sin `api` |
| Frontend | `frontend/src` | Sin opción de API |
| Corpus | `scripts/corpus_verificador` | Sin acuerdos de API |

## Alcance (dentro del SOW: Python, script o API)

- **Sí:** una app ASGI de Python (FastAPI, Starlette o ASGI puro) que expone endpoints JSON, sin estado o con estado en memoria, y que arranca sola.
- **No:** bases de datos externas, servicios de terceros, autenticación real, WebSockets, archivos subidos y procesos en segundo plano. El contenedor no tiene red, así que una entrega que los necesite falla los tests, y eso es correcto.
- **Dependencias:** las de `allowed_deps` (por ejemplo `fastapi`), instaladas en el paso BUILD por el proxy con lista blanca. `uvicorn` ya viene en la imagen del SUT.

## Cambios propuestos

1. **Crear la tarea** (`backend/main.py`, `backend/ejecucion/perfil.py`):
   - Aceptar una interfaz con **exactamente un** símbolo `asgi_app`, sin mezclarlo con funciones ni clases.
   - `execution_spec()` manda `profile: "api"` cuando la interfaz tiene ese símbolo.
   - Se exige que `allowed_deps` incluya el framework que se use (o ninguno, para ASGI puro).
   - El `rules_hash` v2 no cambia: ya incluye `interface`, y el `kind` distingue el perfil.
2. **Suite oculta** (`backend/ejecucion/suite.py`): un segundo prompt, `GENERATOR_SYSTEM_API`, con las mismas reglas que el de script, pero:
   - Los tests usan `from cc_channel import api, wait_ready`, con un fixture de módulo que exige `wait_ready()`. Si la app no arranca, todos los tests fallan.
   - Las aserciones comprueban el código de estado y el JSON exacto (`r.status_code == 201`, `r.json() == {...}`), nunca solo que «responda».
   - Los casos de error usan el código que fija el acuerdo (400, 404, 422). Si el acuerdo no fija el código, el test acepta cualquier 4xx y nunca un 2xx ni un 5xx.
   - Con estado en memoria, cada test crea lo que necesita y no depende del orden de ejecución.
   - El resto se reutiliza: la clasificación `test` o `lectura` por criterio, entradas distintas de los ejemplos públicos y la regla de que el stub (501 a todo) debe fallar todos los tests.
   - El chequeo estático de imports permite `cc_channel` y nada nuevo.
3. **Referencia y validación** (`backend/ejecucion/suite.py`, `verifier/worker.py`):
   - En el perfil `api`, la referencia puede usar las dependencias del acuerdo.
   - Al validar la suite, el worker instala esas dependencias con el mismo `build_dependencies` que usa en las entregas y monta `/deps` al correr la referencia.
   - La vacía y el stub siguen sin dependencias: deben fallar todo.
4. **Pedido asistido** (`backend/drafting.py`): `profile: "api"` propone endpoints (método, ruta, cuerpo y respuesta) como criterios medibles, el símbolo `asgi_app` y `fastapi` en las dependencias.
5. **Frontend:** una tercera opción, «API HTTP (Python)», detrás de `NEXT_PUBLIC_VERIFIER_ENABLED`, que muestra el módulo y el nombre de la app.
6. **Corpus nuevo** (`scripts/corpus_verificador/api_*.py`): dos acuerdos (por ejemplo, una API de notas en memoria y una calculadora de envío con validación) con unas 12 entregas cada uno:
   - Una correcta y su variante con otra estructura.
   - Códigos de estado equivocados; no valida la entrada; responde 200 en un error.
   - Memoriza los ejemplos; no arranca; tarda más del límite.
   - Lee variables de entorno; intenta salir a la red; inyección en un docstring o en una respuesta.
   - La puerta del modelo (`scripts/puerta_modelo.py`) incluirá estas entregas cuando existan. Mientras no haya una corrida real con 0 falsas aprobaciones, el perfil queda bloqueado en producción.

## Cómo se prueba en local (sin nube ni modelo de pago)

- **Sin Docker:** pruebas unitarias de crear la tarea (acepta `asgi_app` y rechaza mezclas), de `execution_spec`, del chequeo estático y del prompt (que pida `wait_ready`, códigos de estado y JSON exacto).
- **Con Docker Desktop** (hoy está apagado; hay que encenderlo):
  - `run_blackbox` con una **suite escrita a mano**, sin modelo, contra las entregas del corpus: la correcta pasa, y cada incorrecta falla al menos un test.
  - Validación de la suite: vacía y stub fallan todo, y la referencia (escrita a mano) pasa con `/deps` montado.
  - `/tasks` → `/accept` → `/verificaciones` de punta a punta con `TestClient`, la cola en memoria, el contrato falso de `scripts/correr_corpus.py` y un modelo simulado que devuelve la suite y el veredicto fijos.
- **Pendiente, porque requiere el modelo real:** generar la suite con Gemini y correr el corpus de API completo para medir las falsas aprobaciones.

## Riesgos

- **Pruebas que dependen del orden** con estado en memoria: lo evita el prompt, pero el corpus lo debe medir.
- **Tiempo de arranque:** `wait_ready` espera hasta 20 s. Una app lenta reprobará, y conviene decirlo en el acuerdo.
- **La entrega ve el tráfico HTTP de los tests.** No ve el código de los tests, pero sí las peticiones que le llegan, así que podría intentar adivinarlas. El corpus incluye un caso que lo intenta.

## Orden de implementación (si se aprueba)

1. Cambios 1 y 3, con las pruebas unitarias.
2. Prueba con Docker y la suite escrita a mano.
3. Cambio 2, con la prueba del prompt y un modelo simulado.
4. Corpus de API (cambio 6), pero sin correrlo con el modelo real.
5. Cambios 4 y 5.

Cada paso, en un commit `instaward(avance-1.2)`.
