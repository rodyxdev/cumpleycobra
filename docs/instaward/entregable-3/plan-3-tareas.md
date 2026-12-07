# Plan de las 3 tareas reales (Entregable 3)

**Estado:** plan listo. Participantes y tareas reales pendientes.

Meta del SOW: 3 tareas de punta a punta en **Stellar Testnet** con USDC de prueba (describir, depositar, entregar, verificar y liberar), con al menos 2 participantes distintos de Rodrigo, reclutados por el capítulo de Embajadores y comunidades de desarrolladores.

## Reglas

- **Personas reales con cuentas propias.** Cada cliente y cada programador entra con su propio correo y su propia wallet. No se simulan participantes ni se crean cuentas falsas o de relleno.
- **Rodrigo no hace de cliente ni de programador** en las tareas que cuentan. Puede acompañar, resolver dudas y operar el sistema.
- **Consentimiento firmado** antes de empezar ([`guia-participantes.md`](guia-participantes.md)).
- **Todo en testnet.** No se mueve dinero real.
- Lo que falle se registra tal cual. Una tarea que no termina también es un resultado.

## Requisitos antes de empezar

| Requisito | Estado hoy |
| --- | --- |
| API, base de datos y verificador encendidos en Google Cloud (hoy apagados para ahorrar) | Pendiente; requiere decisión de Rodrigo |
| Perfil de API HTTP en el verificador (para la tarea 2) | Pendiente (`docs/mejora/diseno-perfil-api.md`) |
| Puerta del modelo en verde (`python scripts/puerta_modelo.py verificar`) | Hecho para Gemini 3.5 Flash |
| Participantes confirmados (mínimo 2 distintos de Rodrigo) | Pendiente |

## Las 3 tareas

Una por cada tipo que cubre el SOW. Los pedidos los escriben los clientes con sus palabras; los de abajo son solo ejemplos del tamaño adecuado (unas horas de trabajo).

| # | Tipo | Ejemplo de pedido | Cliente | Programador |
| --- | --- | --- | --- | --- |
| 1 | Script de Python | Una función que limpie y resuma un CSV de ventas | Participante A | Participante B |
| 2 | API HTTP de Python | Una API de notas en memoria: crear, listar y borrar, con validación | Participante C (o B) | Participante D (o A) |
| 3 | Landing web | Una página de un negocio con formulario de contacto, que se vea bien en celular | Participante E (o A) | Participante F (o B) |

- Con 2 participantes, se alternan los papeles: A es cliente en la 1 y programador en la 2, y así.
- Si el perfil de API no está listo a tiempo, la tarea 2 se hace como script y se registra el cambio en el reporte.

## Pasos de cada tarea

| Paso | Quién | Qué se registra |
| --- | --- | --- |
| 1. Describir y editar criterios | Cliente | Pedido original, criterios finales, cuántas ediciones, `rules_hash`, tiempo |
| 2. Crear la tarea y preparar la suite | Cliente / sistema | `task_id`, tiempo de preparación de la suite, si hubo reintento |
| 3. Invitar | Cliente | — |
| 4. Entrar y activar USDC | Los dos | Si hubo problemas para entrar |
| 5. Depositar | Cliente | Monto, hash de la transacción de `deposit`, tiempo |
| 6. Aceptar criterios | Programador | Hora de aceptación |
| 7. Entregar (hasta 3 veces) | Programador | Por envío: `verification_id`, `workspace_hash`, latencia, veredicto por criterio, tokens del modelo |
| 8. Liberar o cerrar | Sistema / cliente | Hash de `release`, `client_release` o `timeout_refund` |
| 9. Revisión humana del veredicto | Rodrigo y el cliente | ¿La entrega cumplía de verdad? Así se detecta una **falsa aprobación** (pagó sin cumplir) o un **falso rechazo** |
| 10. Cuestionario | Los dos | Respuestas ([`cuestionario-feedback.md`](cuestionario-feedback.md)) |

## Qué se mide

- **Tasa de aprobación:** envíos aprobados / envíos totales.
- **Falsas aprobaciones:** envíos aprobados que, en la revisión humana del paso 9, no cumplían. Meta: 0.
- **Falsos rechazos:** envíos rechazados que sí cumplían.
- **Latencia por verificación:** desde el envío hasta el veredicto, tomada de los tiempos del servidor.
- **Costo por verificación:** tokens del modelo por llamada (los registra el backend en `usage`) por el precio del modelo, más el costo de la VM por minuto de uso.
- **Tiempo de punta a punta** por tarea.
- **Feedback** del cuestionario.

## Cómo se registra

- Una ficha por tarea en `docs/instaward/entregable-3/tareas/tarea-N.md`, con la tabla de pasos de arriba llena **solo con datos observados**.
- Las transacciones se comprueban con `scripts/verificar_pago.py` y se enlazan en stellar.expert. Si el participante pidió anonimizarse, las direcciones van recortadas y sin enlace directo.
- Los tokens y las latencias se exportan del estado del backend con `python -m backend.storage.transfer exportar`. La exportación tiene tokens de acceso: no se sube al repositorio, solo se copian los números.
- Al final, los números pasan a [`plantilla-reporte.md`](plantilla-reporte.md).
