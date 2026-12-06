# Contratos v2 a v15: comparativa y candidatos a v1.1

Revisión del 6 de diciembre de 2026 sobre `main` en `ca700a4`. Es investigación: no cambia el contrato desplegado, el backend ni producción, que siguen en v1 (`CAWAZODO…RATQ`). **Los pilotos usarán v1.** Nada de esto se despliega: las funciones recomendadas quedan como «candidato v1.1» y se decide después de los pilotos. El SOW del Instaward deja fuera las funciones nuevas del contrato, así que este documento no es un avance del Instaward.

## Cómo se midió

- **Funciones:** las `pub fn` de `contracts/cumpleycobra/src/lib.rs`, asignadas a la versión de la sección donde viven (v2 a v15: 114 funciones, 3 656 líneas, 82 mueven USDC). `lib.rs` tiene 121 `pub fn` en total: las 7 restantes son de v1 (`initialize`, `deposit`, `release`, `client_release`, `timeout_refund`, `get_task`, `get_config`) y no entran en la comparativa.
- **Líneas:** de la firma a la llave de cierre de la función, sin contar los ayudantes internos que usa.
- **Tests:** los `#[test]` de `src/test*.rs` que llaman a la función (`.f(` o `.try_f(`). Entre paréntesis, cuántos corren en `Modo::Estricto` (autorizaciones reales); el resto usa `mock_all_auths`, que **no prueba quién firma**.
- **Estado:** las claves de `DataKey` que la función lee o escribe.
- **Superficie:** quién firma (`require_auth`) y si transfiere USDC. «cualquiera» = sin firma.
- **Backend:** invocaciones en `backend/stellar_client.py`. El frontend de producción solo usa `deposit` y `client_release` de v1; `/mainnet` usa el contrato ligero aparte.
- El script que genera la tabla está fuera del repo; se puede rehacer con un `grep` de `pub fn` y `require_auth`.

## Resumen por versión

| Ver. | Qué trae | Func. | Líneas | Mueven USDC | Sin test estricto | Estado nuevo | Sin firma y mueven USDC |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v2 | Pago por hitos | 5 | 204 | 4 | 1 | `Project` | `timeout_refund_milestone` (solo al cliente) |
| v3 | Agregar y aumentar hitos | 2 | 114 | 2 | 0 | — | — |
| v4 | Repartos y cancelaciones con doble firma, recorte/división/prórroga de hitos, bono, depósito por lote, rotación del árbitro | 11 | 581 | 8 | 0 | — | `refund_all_expired_milestones` (solo al cliente) |
| v5 | El contrato conoce al programador antes de pagar; prórroga, recarga, devolución voluntaria | 6 | 159 | 2 | 1 | `Task.freelancer` | — |
| v6 | Acuerdos de las dos partes, pago parcial, propina, disputas, pausa, totales | 14 | 297 | 4 | 0 | `Dispute`, `TotalIn/Out`, `Paused` | — |
| v7 | Lo mismo para hitos, retiro de disputas, lotes | 13 | 392 | 5 | 1 | `MilestoneDispute` | `refund_batch` (solo al cliente) |
| v8 | Pago por tiempo y garantía del programador | 8 | 217 | 6 | 1 | `Stream`, `Bond` | — |
| v9 | Recarga y reasignación de pagos por tiempo, garantía parcial, comisión | 4 | 183 | 4 | 0 | — | — |
| v10 | Aumento de garantía, comisión en hitos, cambio de cliente del pago por tiempo | 3 | 116 | 2 | 0 | — | — |
| v11 | Acuerdos y disputas sobre pagos por tiempo, lotes, propina de proyecto | 10 | 289 | 9 | **5** | `StreamDispute` | — |
| v12 | Aprobación manual parcial, garantía de proyecto | 6 | 134 | 6 | 1 | `ProjectBond` | — |
| v13 | Comisión en aprobación manual, patrocinio de terceros, más lotes | 10 | 247 | 9 | **8** | — | `refund_expired_projects_batch` (solo al cliente) |
| v14 | Concursos, retainers, financiamiento colectivo, equipos, pago por tiempo con cliff | 16 | 539 | 16 | **8** | `Bounty`, `Retainer`, `Crowdfund`, `TeamTask`, `StreamCliff` | 4 reembolsos (a quien depositó) |
| v15 | Lotes para cliente y programador | 6 | 184 | 5 | **6** | — | — |

**Lo que pesa más que cualquier función individual:**

1. **Un solo saldo para todo.** Todas las funciones comparten la misma bolsa de USDC del contrato. Un error de cálculo en cualquiera de las 82 que mueven dinero puede pagar con el depósito de otra tarea. `get_stats().held == balance` se comprueba en los tests, pero no en cadena.
2. **El árbitro gana poder discrecional.** v1 solo deja al árbitro pagar el monto completo tras el veredicto. Desde v6 también decide repartos de disputas, pagos parciales, castigos de garantía, comisiones (hasta 10% a la dirección que él elija en `release_with_fee`) y premios de concursos. Con una sola llave caliente en Cloud Run, eso amplía lo que roba quien la obtenga.
3. **Cobertura delgada en lo reciente.** 32 de las 114 funciones no tienen ningún test en `Modo::Estricto`, así que sus firmas no están probadas (la suma de la columna «Sin test estricto»). De esas 32, 29 tienen un solo test; las otras 3 tienen varios, todos con `mock_all_auths`: `deposit_milestones` (4), `get_tasks` (2) y `reclaim_bond` (4). Se concentran en v11, v13, v14 y v15.
4. **Tamaño.** El WASM completo pesa 107 KB; el ligero de mainnet, 9 KB. En mainnet, la subida cuesta en proporción (la versión de 63 KB costaba unos 77 XLM).
5. **Comentario desactualizado.** La cabecera de v14 en `lib.rs` menciona «conversión entre acuerdos activos», pero no existe ninguna función que lo haga.

## Recomendación

**Los pilotos corren sobre v1, sin cambios.** No se despliega ningún contrato ni se cambia el backend.

**Candidato v1.1 (se decide después de los pilotos):** si lo que pidan los pilotos lo justifica, un contrato pequeño «v1 + 7», desplegado aparte en testnet. Lo que digan los usuarios puede sacar o meter funciones de esta lista.

| Función | De | Por qué es candidata | Trabajo si se aprueba |
| --- | --- | --- | --- |
| `assign_freelancer` | v5 | Cierra el límite honesto de hoy: el programador queda amarrado en cadena y ni el árbitro ni `client_release` pueden pagarle a otra dirección. Encaja en `/accept`, que ya amarra en el backend. 17 tests, 10 estrictos | Llamarla en `/accept` (una transacción del árbitro por aceptación) y adaptar `client_release` del frontend al error `WrongFreelancer` |
| `extend_deadline`, `top_up_task` | v5 | Dos peticiones obvias de un cliente real. Ya probadas en mainnet con el contrato ligero y con UI en `/mainnet` | Llevar los botones de `/mainnet` a la vista del cliente |
| `freelancer_refund` | v5 | Salida limpia si el programador se retira: solo él firma y el dinero solo vuelve al cliente | Botón en la vista del programador |
| `pause`, `unpause` | v6 | Freno de emergencia para depósitos nuevos. Solo frena lo que entra (depósitos y recargas); pagos y reembolsos de lo ya depositado siguen funcionando. Ya está en el contrato ligero | Ninguno en el backend; documentar quién la usa |
| `rotate_arbiter` | v4 | Necesaria para la regla 16 (separar las llaves de staging y producción antes de cualquier mainnet), con doble firma | Script de rotación y prueba en testnet |

Son unas 140 líneas sobre v1; todas firmadas por una parte con interés propio y, salvo `assign_freelancer`, ya ejercidas en mainnet o con tests estrictos.

**Después de v1.1, si los usuarios lo piden:**

- **Hitos (v2 + `add_milestone`, `top_up_milestone` de v3):** el backend ya los soporta detrás de `MILESTONES_ENABLED` contra el v3 desplegado, pero no hay interfaz para depositar un proyecto. Se pueden activar con el v3 existente sin redesplegar.
- **`mutual_split_task` y `mutual_split_milestone` (v4):** resuelven un desacuerdo sin el árbitro, porque firman las dos partes. Bajo riesgo, pero piden UI para proponer y aceptar el reparto.
- **`cancel_unassigned_task` (v4):** útil si el cliente se equivoca de monto antes de invitar; exige al árbitro.

**Quedan como investigación (no entran al producto por ahora):**

- **Disputas, pago parcial del árbitro y comisiones (v6, v7, v9, v10, v13):** dan al árbitro decisiones de criterio que hoy toma una regla determinista. Contradicen «Si cumple lo acordado, cobras. Sin discusiones» hasta que haya un proceso de disputa definido.
- **Pago por tiempo, garantías y patrocinio (v8 a v13):** modelos de negocio distintos al acuerdo verificable por entrega; ningún usuario los ha pedido.
- **Concursos, retainers, financiamiento colectivo y equipos (v14):** cuatro productos nuevos con su propio estado, todos con un test cada uno y reembolsos sin firma.
- **Lotes (v7, v11, v13, v15):** solo ahorran transacciones; con pocos usuarios no hacen falta.
- **Lecturas y mantenimiento (`get_*`, `bump_ttl`):** útiles para herramientas, no para el flujo.

## Tabla completa por función

| Ver. | Función | Qué añade | Líneas | Tests (estrictos) | Estado que guarda | Quién firma · dinero | Backend |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v2 | `deposit_milestones` | El cliente deposita un proyecto por hitos. | 84 | 4 (0) | `Project`, `Task` | cliente · mueve USDC | No |
| v2 | `release_milestone` | El árbitro paga UN hito tras su veredicto aprobado. | 45 | 6 (1) | `Project` | árbitro · mueve USDC | Sí, con MILESTONES_ENABLED (apagado) |
| v2 | `client_release_milestone` | Aprobación manual de UN hito por el cliente (por ejemplo, tras un rechazo de la IA). | 35 | 18 (6) | `Project` | cliente · mueve USDC | No |
| v2 | `timeout_refund_milestone` | Reembolso de UN hito vencido. | 37 | 10 (2) | `MilestoneDispute`, `Project` | **cualquiera** · mueve USDC | No |
| v2 | `get_project` | Lectura de un proyecto: cliente, programador (si ya hubo un pago) y sus hitos con monto, plazo, `rules_hash` y estado. | 3 | 21 (8) | `Project` | **cualquiera** · no mueve USDC | Sí, con MILESTONES_ENABLED (apagado) |
| v3 | `add_milestone` | El cliente agrega un hito nuevo al final de un proyecto existente y deposita su monto en el contrato. | 64 | 4 (1) | `Project` | cliente · mueve USDC | No |
| v3 | `top_up_milestone` | El cliente aumenta el monto de un hito que todavía está en Funded y antes de su plazo, transfiriendo la diferencia al contrato. | 50 | 5 (1) | `Project` | cliente · mueve USDC | No |
| v4 | `mutual_split_task` | Reparto parcial acordado para una tarea simple: cliente y programador firman juntos para pagar `freelancer_amount` al programador y devolver el resto  | 45 | 3 (1) | `Task` | cliente + programador · mueve USDC | No |
| v4 | `mutual_split_milestone` | Reparto parcial acordado para un hito de un proyecto: cliente y programador firman juntos para liberar `freelancer_amount` al programador y devolver l | 49 | 3 (1) | `Project` | cliente + programador · mueve USDC | No |
| v4 | `cancel_unassigned_task` | Cancelación antes del plazo de una tarea simple que ningún programador ha aceptado: exige doble firma (cliente + árbitro) para que el cliente no pueda | 36 | 3 (1) | `Task` | cliente + árbitro · mueve USDC | No |
| v4 | `cancel_unassigned_project` | Cancelación antes del plazo de un proyecto por hitos que aún no tiene programador fijado: exige doble firma (cliente + árbitro), marca todos los hitos | 48 | 4 (1) | `Project` | cliente + árbitro · mueve USDC | No |
| v4 | `refund_all_expired_milestones` | Reembolso en lote de todos los hitos vencidos de un proyecto. | 51 | 5 (2) | `MilestoneDispute`, `Project` | **cualquiera** · mueve USDC | No |
| v4 | `reduce_milestone` | Recorta el monto de un hito activo (Funded y antes de su plazo), dejando un saldo positivo en el hito y devolviendo `reduce_amount` al cliente. | 47 | 2 (1) | `Project` | cliente + programador · mueve USDC | No |
| v4 | `client_release_with_bonus` | Aprobación manual con bono extra: el cliente libera el depósito de una tarea en Funded y transfiere un bono adicional (`bonus > 0`) desde su wallet al | 43 | 3 (1) | `Task` | cliente · mueve USDC | No |
| v4 | `batch_deposit` | Depósito por lote de 2 a 10 tareas simples independientes en una sola transacción y una sola transferencia de USDC del cliente al contrato. | 95 | 2 (1) | `Project`, `Task` | cliente · mueve USDC | No |
| v4 | `split_milestone` | Divide un hito en Funded (y antes de su plazo) en dos hitos consecutivos cuya suma de montos es exactamente igual al monto original, sin mover USDC fu | 92 | 3 (1) | `Project` | cliente + programador · no mueve USDC | No |
| v4 | `extend_milestone_deadline` | Amplía el plazo de un hito en Funded hacia adelante (`extra_secs > 0`). | 54 | 3 (1) | `Project` | cliente · no mueve USDC | No |
| v4 | `rotate_arbiter` | Rotación segura del árbitro en un paso con doble firma atómica: deben firmar el árbitro actual y el nuevo árbitro. | 21 | 1 (1) | `Arbiter` | árbitro actual + árbitro nuevo · no mueve USDC | No |
| v5 | `assign_freelancer` | El árbitro registra al programador que aceptó los criterios de una tarea simple. | 24 | 17 (10) | `Task` | árbitro · no mueve USDC | No |
| v5 | `assign_project_freelancer` | Lo mismo para un proyecto por hitos: el programador queda fijo desde que acepta, no desde el primer pago. | 35 | 6 (2) | `Project` | árbitro · no mueve USDC | No |
| v5 | `extend_deadline` | El cliente le da más tiempo al programador: el plazo solo puede crecer. | 35 | 4 (1) | `Task` | cliente · no mueve USDC | No |
| v5 | `top_up_task` | El cliente agrega dinero a una tarea depositada (por ejemplo, porque amplió el alcance o quiere asegurar un pago mayor). | 32 | 5 (1) | `Task` | cliente · mueve USDC | No |
| v5 | `freelancer_refund` | El programador asignado renuncia a la tarea: el depósito vuelve íntegro al cliente en el acto, sin esperar el plazo. | 23 | 3 (1) | `Task` | programador · mueve USDC | No |
| v5 | `get_tasks` | Lectura por lote: de 1 a 20 tareas en una sola simulación. | 10 | 2 (0) | `Task` | **cualquiera** · no mueve USDC | No |
| v6 | `amend_rules` | Cliente y programador renegocian los criterios: el `rules_hash` on-chain cambia solo si los dos firman. | 24 | 1 (1) | `Task` | cliente + programador · no mueve USDC | No |
| v6 | `release_partial` | Pago parcial del árbitro: el motor aprobó una parte de los criterios y se paga esa parte al programador registrado; el resto sigue en Funded y se pued | 40 | 3 (1) | `Task` | árbitro · mueve USDC | No |
| v6 | `mutual_cancel` | Cancelación de común acuerdo: cliente y programador registrado firman y el depósito vuelve íntegro al cliente, antes o después del plazo. | 22 | 2 (1) | `Task` | cliente + programador · mueve USDC | No |
| v6 | `reassign_freelancer` | El programador registrado le pasa la tarea a otro. | 27 | 1 (1) | `Task` | cliente + programador actual + programador nuevo · no mueve USDC | No |
| v6 | `transfer_client` | La tarea pasa a otro cliente (por ejemplo, la cuenta de una empresa). | 25 | 1 (1) | `Task` | cliente + cliente nuevo + programador · no mueve USDC | No |
| v6 | `tip` | El cliente le da una propina al programador de una tarea ya pagada. | 28 | 1 (1) | `Task` | cliente · mueve USDC | No |
| v6 | `bump_ttl` | Cualquiera puede extender la vida en el ledger de una tarea o de un proyecto (y de la instancia), para que no se archive mientras espera. | 16 | 1 (1) | `Project`, `Task` | **cualquiera** · no mueve USDC | No |
| v6 | `get_stats` | Totales del contrato: cuánto USDC entró, cuánto salió y cuánto debe tener guardado. | 9 | 14 (6) | `TotalIn`, `TotalOut` | **cualquiera** · no mueve USDC | No |
| v6 | `deposit_assigned` | Depósito con el programador ya registrado desde el inicio, en una sola transacción: firman el cliente (el dinero) y el programador (acepta). | 23 | 3 (1) | `Task` | programador · no mueve USDC | No |
| v6 | `open_dispute` | El cliente o el programador registrado abre una disputa antes del plazo. | 29 | 5 (4) | `Dispute`, `Task` | cliente o programador · no mueve USDC | No |
| v6 | `resolve_dispute` | El árbitro resuelve la disputa: `freelancer_amount` va al programador registrado y el resto vuelve al cliente (cualquiera de los dos puede ser 0). | 45 | 1 (1) | `Dispute`, `Task` | árbitro · mueve USDC | No |
| v6 | `get_dispute` | Quién abrió la disputa de una tarea, o `None` si no hay. | 3 | 3 (3) | `Dispute` | **cualquiera** · no mueve USDC | No |
| v6 | `pause` | Pausa de emergencia (solo el árbitro): detiene los depósitos nuevos y las recargas. | 3 | 3 (1) | — | árbitro · no mueve USDC | No |
| v6 | `unpause` | Reanuda los depósitos (solo el árbitro). | 3 | 2 (1) | — | árbitro · no mueve USDC | No |
| v7 | `amend_milestone_rules` | Cliente y programador fijado cambian los criterios de UN hito. | 31 | 1 (1) | `Project` | cliente + programador · no mueve USDC | No |
| v7 | `release_milestone_partial` | Pago parcial de un hito por el árbitro, al programador fijado y antes del plazo de ese hito. | 45 | 1 (1) | `Project` | árbitro · mueve USDC | No |
| v7 | `mutual_cancel_project` | Cancelación de común acuerdo de un proyecto: cliente y programador fijado firman y TODOS los hitos que siguen en Funded vuelven al cliente en una sola | 38 | 1 (1) | `Project` | cliente + programador · mueve USDC | No |
| v7 | `reassign_project_freelancer` | Otro programador sigue el proyecto. | 28 | 1 (1) | `Project` | cliente + programador actual + programador nuevo · no mueve USDC | No |
| v7 | `transfer_project_client` | El proyecto pasa a otro cliente. | 30 | 1 (1) | `Project` | cliente + cliente nuevo + programador · no mueve USDC | No |
| v7 | `open_milestone_dispute` | El cliente o el programador fijado abre una disputa sobre UN hito antes de su plazo. | 36 | 3 (2) | `MilestoneDispute`, `Project` | cliente o programador · no mueve USDC | No |
| v7 | `resolve_milestone_dispute` | El árbitro resuelve la disputa de un hito: `freelancer_amount` al programador fijado y el resto al cliente. | 52 | 1 (1) | `MilestoneDispute`, `Project` | árbitro · mueve USDC | No |
| v7 | `cancel_dispute` | Quien abrió la disputa de una tarea simple la retira. | 19 | 1 (1) | `Dispute` | quien abrió · no mueve USDC | No |
| v7 | `cancel_milestone_dispute` | Lo mismo para la disputa de un hito. | 19 | 1 (1) | `MilestoneDispute` | quien abrió · no mueve USDC | No |
| v7 | `get_milestone_dispute` | Quién abrió la disputa de un hito, o `None` si no hay. | 5 | 3 (2) | `MilestoneDispute` | **cualquiera** · no mueve USDC | No |
| v7 | `release_batch` | El árbitro paga de 2 a 10 tareas aprobadas en una sola transacción. | 44 | 2 (1) | `Task` | árbitro · mueve USDC | No |
| v7 | `refund_batch` | Cualquiera reembolsa de una vez varias tareas vencidas (de 1 a 20), cada una a SU cliente. | 35 | 1 (1) | `Dispute`, `Task` | **cualquiera** · mueve USDC | No |
| v7 | `get_projects` | Lectura por lote de proyectos: de 1 a 20, con `None` si no existe. | 10 | 1 (0) | `Project` | **cualquiera** · no mueve USDC | No |
| v8 | `deposit_stream` | El cliente deposita `amount` para `freelancer`, que se libera de forma lineal durante `duration_secs` (de 1 s a 28 días) desde ahora. | 51 | 9 (4) | `Stream` | cliente · mueve USDC | No |
| v8 | `withdraw_stream` | El programador retira todo lo liberado que aún no ha retirado. | 27 | 11 (1) | `Stream` | programador · mueve USDC | No |
| v8 | `cancel_stream` | El cliente corta el pago por tiempo. | 38 | 8 (3) | `Stream`, `StreamDispute` | cliente · mueve USDC | No |
| v8 | `get_stream` | Lectura de un pago por tiempo. | 3 | 9 (2) | `Stream` | **cualquiera** · no mueve USDC | No |
| v8 | `post_bond` | El programador registrado deposita una garantía sobre una tarea en Funded, antes del plazo: le muestra al cliente que va en serio. | 35 | 6 (2) | `Bond`, `Task` | programador · mueve USDC | No |
| v8 | `reclaim_bond` | El programador recupera su garantía cuando la tarea ya se pagó (`Released`). | 34 | 4 (0) | `Bond`, `Task` | programador · mueve USDC | No |
| v8 | `slash_bond` | El árbitro da la garantía al cliente cuando la tarea terminó reembolsada (el programador no entregó lo acordado). | 26 | 4 (1) | `Bond`, `Task` | árbitro · mueve USDC | No |
| v8 | `get_bond` | Lectura de la garantía de una tarea, o `None` si no hay. | 3 | 3 (1) | `Bond` | **cualquiera** · no mueve USDC | No |
| v9 | `top_up_stream` | El cliente agrega `amount` a un pago por tiempo activo. | 47 | 2 (1) | `Stream` | cliente · mueve USDC | No |
| v9 | `reassign_stream` | Otro programador sigue un pago por tiempo activo. | 44 | 2 (1) | `Stream` | cliente + programador actual + programador nuevo · mueve USDC | No |
| v9 | `slash_bond_partial` | El árbitro reparte la garantía de una tarea reembolsada: `client_amount` al cliente como compensación y el resto de vuelta al programador. | 36 | 1 (1) | `Bond`, `Task` | árbitro · mueve USDC | No |
| v9 | `release_with_fee` | Pago del árbitro con comisión de plataforma: el programador recibe el monto menos `fee_bps` puntos base (máximo 10%) y la comisión va a `fee_to`. | 56 | 2 (1) | `Task` | árbitro · mueve USDC | No |
| v10 | `top_up_bond` | El programador aumenta su garantía sobre una tarea que sigue en Funded y antes del plazo (por ejemplo, para dar más confianza al ampliar el alcance). | 28 | 2 (1) | `Bond`, `Task` | programador · mueve USDC | No |
| v10 | `release_milestone_with_fee` | Pago de un hito por el árbitro con comisión de plataforma (1 a 1000 puntos base). | 59 | 2 (1) | `Project` | árbitro · mueve USDC | No |
| v10 | `transfer_stream_client` | Un pago por tiempo activo cambia de cliente: desde ahí, lo que no se ha liberado vuelve al cliente nuevo si se cancela, y solo él puede recargarlo o c | 29 | 2 (1) | `Stream` | cliente + cliente nuevo + programador · no mueve USDC | No |
| v11 | `extend_stream` | Cliente y programador alargan un pago por tiempo activo. | 26 | 2 (1) | `Stream` | cliente + programador · mueve USDC | No |
| v11 | `reduce_stream` | Cliente y programador recortan lo que falta por liberar: `reduce_amount` vuelve al cliente y el resto sigue fluyendo hasta el mismo final. | 18 | 2 (1) | `Stream` | cliente + programador · mueve USDC | No |
| v11 | `mutual_split_stream` | Cliente y programador cierran el pago por tiempo con un reparto: el programador recibe lo ganado más `freelancer_amount` de lo pendiente y el resto vu | 20 | 2 (1) | `Stream` | cliente + programador · mueve USDC | No |
| v11 | `tip_stream` | Propina del cliente al programador de un pago por tiempo (activo o terminado). | 14 | 1 (0) | `Stream` | cliente · mueve USDC | No |
| v11 | `open_stream_dispute` | El cliente o el programador abre una disputa sobre un pago por tiempo activo. | 15 | 1 (1) | `Stream`, `StreamDispute` | cliente o programador · no mueve USDC | No |
| v11 | `resolve_stream_dispute` | El árbitro resuelve la disputa de un pago por tiempo: el programador recibe lo ganado más `freelancer_amount` de lo pendiente (puede ser 0) y el resto | 32 | 1 (1) | `Stream`, `StreamDispute` | árbitro · mueve USDC | No |
| v11 | `batch_deposit_streams` | El cliente abre de 2 a 10 pagos por tiempo en una transacción y una sola transferencia. | 55 | 1 (0) | `Stream` | cliente · mueve USDC | No |
| v11 | `cancel_stream_batch` | El cliente cancela de 1 a 20 pagos por tiempo suyos en una transacción; cada uno con las reglas de `cancel_stream`. | 44 | 1 (0) | `Stream`, `StreamDispute` | cliente · mueve USDC | No |
| v11 | `release_milestones_batch` | El árbitro paga de 2 a 10 hitos de un proyecto en una transacción y una sola transferencia; cada hito con las reglas de `release_milestone`. | 45 | 1 (0) | `Project` | árbitro · mueve USDC | No |
| v11 | `tip_project` | Propina del cliente al programador fijado de un proyecto con al menos un hito pagado. | 20 | 1 (0) | `Project` | cliente · mueve USDC | No |
| v12 | `client_release_partial` | Aprobación manual parcial: el cliente paga una parte de la tarea al programador (el registrado, si lo hay) y el resto sigue en Funded para pagarse o r | 19 | 1 (1) | `Task` | cliente · mueve USDC | No |
| v12 | `client_release_milestone_partial` | Lo mismo para un hito: el cliente paga una parte y el resto del hito sigue en Funded. | 23 | 1 (1) | `Project` | cliente · mueve USDC | No |
| v12 | `post_project_bond` | El programador fijado de un proyecto deposita una garantía mientras quede algún hito con dinero. | 20 | 3 (1) | `Project`, `ProjectBond` | programador · mueve USDC | No |
| v12 | `reclaim_project_bond` | El programador recupera la garantía del proyecto cuando ya no queda ningún hito con dinero y al menos uno se pagó. | 14 | 2 (1) | `Project`, `ProjectBond` | programador · mueve USDC | No |
| v12 | `slash_project_bond` | El árbitro reparte la garantía de un proyecto cerrado con algún hito reembolsado: `client_amount` al cliente (hasta toda) y el resto de vuelta al prog | 22 | 2 (1) | `Project`, `ProjectBond` | árbitro · mueve USDC | No |
| v12 | `withdraw_stream_batch` | El programador retira lo liberado de 1 a 20 pagos por tiempo suyos en una sola transferencia. | 36 | 1 (0) | `Stream` | programador · mueve USDC | No |
| v13 | `client_release_with_fee` | Aprobación manual del cliente con comisión de plataforma (1 a 1000 puntos base): el programador recibe el monto menos la comisión, que va a `fee_to`. | 20 | 1 (1) | `Task` | cliente · mueve USDC | No |
| v13 | `client_release_milestone_fee` | Lo mismo para un hito: el cliente aprueba manualmente con comisión. | 22 | 1 (1) | `Project` | cliente · mueve USDC | No |
| v13 | `contribute_task` | Un tercero (patrocinador) aporta USDC a una tarea depositada, antes del plazo. | 20 | 1 (0) | `Task` | tercero · mueve USDC | No |
| v13 | `contribute_milestone` | Patrocinio de un hito: un tercero aporta a un hito en Funded antes de su plazo. | 29 | 1 (0) | `Project` | tercero · mueve USDC | No |
| v13 | `contribute_stream` | Patrocinio de un pago por tiempo activo: el aporte se reparte en lo que falta del periodo (el final no cambia, la tarifa sube). | 21 | 1 (0) | `Stream` | tercero · mueve USDC | No |
| v13 | `top_up_project_bond` | El programador aumenta la garantía de un proyecto mientras quede algún hito con dinero. | 17 | 1 (0) | `Project`, `ProjectBond` | programador · mueve USDC | No |
| v13 | `extend_project_deadlines` | El cliente prorroga de una vez todos los hitos de un proyecto que siguen en Funded, `extra_secs` cada uno (el orden de los plazos se conserva). | 32 | 1 (0) | `Project` | cliente · no mueve USDC | No |
| v13 | `withdraw_stream_to` | El programador retira lo liberado de un pago por tiempo hacia otra dirección suya (por ejemplo, la de un exchange o la de su empresa). | 19 | 1 (0) | `Stream` | programador · mueve USDC | No |
| v13 | `refund_expired_projects_batch` | Cualquiera reembolsa de una vez los hitos vencidos de 1 a 10 proyectos, cada uno a su cliente. | 40 | 1 (0) | `MilestoneDispute`, `Project` | **cualquiera** · mueve USDC | No |
| v13 | `mutual_split_project` | Cliente y programador fijado cierran un proyecto con un reparto de todo lo pendiente: `freelancer_amount` al programador y el resto al cliente, en una | 27 | 1 (0) | `Project` | cliente + programador · mueve USDC | No |
| v14 | `open_bounty` | El cliente abre un concurso con un fondo inicial (`amount`), un plazo y el hash de las reglas. | 39 | 1 (1) | `Bounty` | cliente · mueve USDC | No |
| v14 | `top_up_bounty` | Cualquier patrocinador (incluido el cliente) puede sumar USDC al fondo de un concurso abierto antes de su plazo y mientras siga con saldo. | 27 | 1 (1) | `Bounty` | tercero · mueve USDC | No |
| v14 | `award_bounty` | El árbitro premia a un ganador (`amount <= remaining`) antes del plazo, tras verificar su entrega. | 29 | 1 (1) | `Bounty` | árbitro · mueve USDC | No |
| v14 | `refund_bounty` | Reembolso sin permisos cuando vence el plazo de un concurso: todo lo que quedó sin premiar vuelve siempre al cliente que lo abrió. | 18 | 1 (1) | `Bounty` | **cualquiera** · mueve USDC | No |
| v14 | `create_retainer` | El cliente deposita de 2 a 12 ciclos fijos de `period_amount` para un programador (`freelancer`). | 49 | 1 (1) | `Retainer` | cliente · mueve USDC | No |
| v14 | `release_retainer_cycle` | El árbitro libera el pago del ciclo vigente antes de que venza su plazo. | 29 | 1 (1) | `Retainer` | árbitro · mueve USDC | No |
| v14 | `refund_expired_retainer_cycle` | Cualquiera reembolsa un ciclo vencido sin liberar y avanza el contador al siguiente ciclo. | 22 | 1 (1) | `Retainer` | **cualquiera** · mueve USDC | No |
| v14 | `cancel_retainer` | Cliente y programador acuerdan cerrar los ciclos restantes del retainer: todo lo pendiente vuelve al cliente en una sola transferencia. | 18 | 1 (1) | `Retainer` | cliente + programador · mueve USDC | No |
| v14 | `create_crowdfund_task` | Abre una tarea financiada entre varios aportantes (hasta 10). | 45 | 1 (0) | `Crowdfund` | creador · mueve USDC | No |
| v14 | `pledge_crowdfund_task` | Suma la aportación de un patrocinador a una tarea colectiva en Funded y antes de su plazo (máximo 10 aportantes distintos; si ya aportó, se acumula). | 46 | 1 (0) | `Crowdfund` | tercero · mueve USDC | No |
| v14 | `release_crowdfund_task` | El árbitro libera el pozo colectivo completo al programador tras aprobarse. | 27 | 1 (0) | `Crowdfund` | árbitro · mueve USDC | No |
| v14 | `refund_crowdfund_task` | Reembolso proporcional sin permisos al vencer una tarea colectiva: cada aportante recibe exactamente lo que depositó en una transacción atómica. | 20 | 1 (0) | `Crowdfund` | **cualquiera** · mueve USDC | No |
| v14 | `deposit_team_task` | El cliente deposita una tarea para un equipo de 2 a 5 programadores cuyas participaciones en puntos base suman exactamente 10_000 (100%). | 69 | 1 (0) | `TeamTask` | cliente · mueve USDC | No |
| v14 | `release_team_task` | El árbitro libera la tarea en equipo antes del plazo y el contrato reparte automáticamente `amount` entre los 2..5 integrantes en la misma tx. | 39 | 1 (0) | `TeamTask` | árbitro · mueve USDC | No |
| v14 | `refund_team_task` | Reembolso sin permisos de una tarea en equipo cuando vence su plazo. | 17 | 1 (0) | `TeamTask` | **cualquiera** · mueve USDC | No |
| v14 | `deposit_cliff_stream` | Pago por tiempo con periodo inicial cerrado (`cliff_secs`): antes de `start + cliff_secs` el saldo liberado es 0; al cruzar el cliff se desbloquea ret | 45 | 1 (0) | `Stream`, `StreamCliff` | cliente · mueve USDC | No |
| v15 | `client_release_batch` | El cliente aprueba manualmente de 2 a 10 tareas suyas, cada una a su programador (el registrado, si lo hay). | 30 | 1 (0) | `Task` | cliente · mueve USDC | No |
| v15 | `client_release_milestones_batch` | El cliente aprueba manualmente de 2 a 10 hitos de un proyecto en una sola transferencia al programador (fijo desde el primer pago). | 24 | 1 (0) | `Project` | cliente · mueve USDC | No |
| v15 | `extend_deadlines_batch` | El cliente prorroga de 2 a 10 tareas suyas, `extra_secs` cada una (tope de 28 días desde ahora, como `extend_deadline`). | 32 | 1 (0) | `Task` | cliente · no mueve USDC | No |
| v15 | `top_up_tasks_batch` | El cliente recarga de 2 a 10 tareas suyas en una sola transferencia, cada una antes de su plazo. | 36 | 1 (0) | `Task` | cliente · mueve USDC | No |
| v15 | `reclaim_bonds_batch` | El programador recupera de 2 a 10 garantías de tareas ya pagadas en una sola transferencia (reglas de `reclaim_bond` con la tarea Released). | 30 | 1 (0) | `Bond`, `Task` | programador · mueve USDC | No |
| v15 | `cancel_unassigned_tasks_batch` | Cliente y árbitro cancelan de 2 a 10 tareas sin programador antes de su plazo (reglas de `cancel_unassigned_task`), con un solo reembolso. | 32 | 1 (0) | `Task` | cliente + árbitro · mueve USDC | No |
