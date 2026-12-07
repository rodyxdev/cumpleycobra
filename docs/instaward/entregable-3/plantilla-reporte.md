# Reporte de validación real de Cumple&Cobra (plantilla)

> **Plantilla.** Los campos de datos están vacíos (`—`) y se llenan solo con datos observados en las tareas reales ([`plan-3-tareas.md`](plan-3-tareas.md)). Nada de esta página es un resultado todavía.

- **Periodo:** —
- **Red:** Stellar Testnet (USDC de prueba, sin dinero real)
- **Contrato:** v1, `CAWAZODOFP67HETHN4NLYOECPCJACGLUTCLARVGLBZ7TJDLT4KLQRATQ`
- **Modelo del verificador:** — (debe pasar `python scripts/puerta_modelo.py verificar`)
- **Versión del repositorio:** — (commit o tag)

## Resumen

| Métrica | Valor |
| --- | --- |
| Tareas completadas de punta a punta | — de 3 |
| Participantes distintos de Rodrigo | — |
| Envíos verificados | — |
| Tasa de aprobación (aprobados / envíos) | — |
| Falsas aprobaciones (aprobó sin cumplir, según la revisión humana) | — |
| Falsos rechazos (rechazó una entrega que cumplía) | — |
| Latencia por verificación (mediana / máxima) | — / — |
| Costo de modelo por verificación (mediana) | — |
| Tiempo de punta a punta por tarea (mediana) | — |

## Tareas

| # | Tipo | Envíos | Veredicto final | Cómo se cerró | Depósito | Pago o reembolso |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Script | — | — | — | — | — |
| 2 | API HTTP | — | — | — | — | — |
| 3 | Landing web | — | — | — | — | — |

- «Cómo se cerró»: `release` (motor), `client_release` (aprobación manual), `timeout_refund` (reembolso por plazo) o sin cerrar.
- Las transacciones van con enlace a stellar.expert, salvo cuando el participante pidió anonimizarse: entonces van recortadas y sin enlace.
- Cualquiera puede recalcular los hashes con `scripts/verificar_pago.py`.

## Detalle por envío

| Tarea | Envío | Criterios ✓ / total | Aprobado | Revisión humana: ¿cumplía? | Latencia | Tokens (entrada / salida) | Costo |
| --- | --- | --- | --- | --- | --- | --- | --- |
| — | — | — | — | — | — | — | — |

## Opiniones de los participantes

Resumen del [cuestionario](cuestionario-feedback.md), sin nombres.

| Pregunta | Resultado |
| --- | --- |
| Los criterios decían lo que querían (1–5, promedio) | — |
| Facilidad sin saber de cripto (1–5, promedio) | — |
| El veredicto fue justo (sí / no / no sé) | — |
| Lo usarían con dinero real (sí / tal vez / no) | — |
| Comisión que les parece razonable | — |
| Paso donde más se atoraron | — |

Comentarios destacados: —

## Modelo de costos

> **Estimaciones.** Salen de los tokens medidos en el corpus de la fase 3 y de la configuración de Google Cloud leída el 22 de noviembre de 2026. Ese análisis está en `docs/mejora/plan.md`, en la sección «Validado el 22 de noviembre de 2026» (commit `a741fbc` de la rama `cumbre/preparacion`, todavía sin fusionar a `main`). Los precios del modelo vienen de agregadores, no de la página oficial de Google. Las tareas reales sustituyen estos números en la columna «Medido en las tareas».

### Costo por verificación (Gemini 3.5 Flash por Vertex, $1.50 / $9.00 USD por millón de tokens)

| Concepto | Estimación | Medido en las tareas |
| --- | --- | --- |
| Verificación de script (juez), por entrega | ≈0.017–0.02 USD | — |
| Verificación web (juez con capturas), por entrega | ≈0.014 USD | — |
| Suite oculta de script, por acuerdo | ≈0.05–0.06 USD | — |
| Suite web, por acuerdo | ≈0.03 USD | — |
| Proyecto completo (borrador, revisión, suite y 3 verificaciones) | ≈0.12–0.20 USD (hasta ≈0.25 si la suite necesita 2 rondas) | — |

### Costo fijo mensual (volumen bajo)

| Pieza | Estimación (USD al mes) | Medido |
| --- | --- | --- |
| API en Cloud Run (mínimo 0 instancias) | ≈0 | — |
| Base de datos Cloud SQL db-f1-micro con respaldos | ≈10–12 | — |
| VM del verificador (Spot, se apaga sola) | ≈1.2 apagada; ≈0.6 más por 20 h de uso | — |
| Evidencia en Cloud Storage | <0.01 | — |
| Artifact Registry y Secret Manager | ≈0.5 | — |
| Vercel | 0 en Hobby; 20 en Pro (necesario al cobrar comisión) | — |
| **Total** | **≈15 sin Vercel Pro; ≈35–40 con Pro** | — |

### Comisión propuesta

| Concepto | Valor |
| --- | --- |
| Comisión de referencia usada en el análisis | 5 % del monto (supuesto, por validar con el cuestionario) |
| Punto de equilibrio con ≈760 MXN fijos al mes | ~8 proyectos de 2,000 MXN, ~3 de 5,000 o ~2 de 10,000 (estimación) |
| Comisión que prefieren los participantes | — |
| Comisión propuesta tras el piloto | — |

Fuera de estas cuentas: tiempo de desarrollo, auditoría del contrato, impuestos, conversión de USDC a pesos, soporte y el costo de Pollar en mainnet.

## Límites de este reporte

- —
- Muestra pequeña: 3 tareas no permiten conclusiones estadísticas.
- La revisión humana de cada envío la hacen Rodrigo y el cliente de esa tarea.

## Siguiente paso

—
