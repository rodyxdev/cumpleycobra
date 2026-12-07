# Guía para participantes de Cumple&Cobra

Gracias por ayudarnos a probar Cumple&Cobra. Esta guía explica qué vas a hacer, qué se registra y qué decides tú sobre tus datos. No necesitas saber nada de criptomonedas.

## Antes de empezar: no hay dinero real

- Todo ocurre en **Stellar Testnet**, una red de pruebas.
- El dinero que se usa es **USDC de prueba**: no vale nada y no se puede cambiar por pesos ni por dólares.
- **No pagas nada ni recibes nada de valor.** Nunca te pediremos datos bancarios, tarjetas ni dinero.
- Si alguien te pide un pago o una clave privada en nombre de este proyecto, no es nuestro: avísanos.

## Qué es Cumple&Cobra, en una frase

Un acuerdo verificable para trabajo de código: el cliente y el programador acuerdan criterios medibles, el dinero se aparta en un contrato y se libera solo si la entrega cumple esos criterios al ejecutarse.

## Los dos papeles

- **Cliente:** describe lo que necesita y deposita el pago de prueba.
- **Programador:** acepta los criterios, entrega el código y cobra si cumple.

Cada tarea tiene un cliente y un programador, que son personas distintas. Cada quien usa su propia cuenta.

## Los pasos

1. **Describir (cliente).** Escribe tu pedido con tus palabras. La IA lo convierte en criterios medibles, y tú los editas hasta que digan exactamente lo que quieres.
2. **Invitar (cliente).** Copia el enlace de invitación y compártelo con tu programador.
3. **Entrar (los dos).** Inicia sesión con tu correo. Se crea una wallet: una cuenta en la red de pruebas, con una dirección pública que empieza con «G». Si la app pide «Activar USDC», acéptalo: solo prepara la cuenta para recibir USDC de prueba y no cuesta nada.
4. **Depositar (cliente).** Consigue USDC de prueba en el faucet de Circle (la app muestra el enlace) y deposita el monto acordado. El dinero queda apartado en el contrato, no en manos de nadie.
5. **Aceptar (programador).** Lee los criterios y pulsa «Acepto los criterios». Desde ese momento la tarea es tuya.
6. **Entregar (programador).** Sube tu código. Puedes adjuntar un video corto de demostración (opcional).
7. **Verificar (automático).** El sistema ejecuta tu entrega en un entorno aislado con pruebas que no ves, y muestra criterio por criterio si cumple (✓) o no (✗). Hay hasta 3 intentos.
8. **Liberar.** Si cumple, el pago de prueba llega al programador en segundos. Si no cumple, el cliente puede revisar y aprobar a mano; si nadie hace nada, al vencer el plazo el dinero vuelve al cliente.

Después te pediremos unas preguntas cortas de opinión ([`cuestionario-feedback.md`](cuestionario-feedback.md)).

## Qué datos se registran

**En el sistema de Cumple&Cobra (servidor):**
- Tu dirección pública de wallet (la que empieza con «G»).
- El pedido, los criterios acordados, el monto y el plazo.
- El código que entregues, los resultados de la verificación y el enlace a tu video, si lo subes.
- La fecha y la duración de cada paso, para medir los tiempos.
- Para iniciar sesión, Pollar (el servicio de wallets) maneja tu correo. Cumple&Cobra no lo guarda en sus tablas.

**En la cadena de bloques (pública, para siempre):**
- Las transacciones del depósito y del pago: las direcciones de cliente y programador, el monto y la fecha.
- Las huellas (hashes) de los criterios, del código y del veredicto. Son números que permiten comprobar que nada cambió, pero no muestran el texto ni el código.
- **Cualquier persona puede ver estas transacciones** en un explorador como stellar.expert, y no se pueden borrar. No pongas tu nombre ni datos personales en el pedido, en los criterios ni en el código.

**Qué no se registra:** contraseñas, claves privadas ni datos bancarios. Las claves de tu wallet las guarda Pollar; Cumple&Cobra nunca las ve.

## Para qué se usan tus datos

Para un reporte público del proyecto (Instaward de Stellar), con:
- cuántas entregas se aprobaron y cuántas no, y si hubo aprobaciones equivocadas;
- cuánto tardó y cuánto costó cada verificación;
- enlaces a las transacciones, para que cualquiera pueda comprobarlas;
- un resumen de las opiniones del cuestionario.

El código que entregues no se publica en el reporte.

## Consentimiento

Marca una opción y fírmala con tu nombre o alias antes de empezar. Puedes retirarte en cualquier momento sin dar explicaciones.

- [ ] **Acepto** que mi dirección de wallet y los enlaces de mis transacciones aparezcan en el reporte público.
- [ ] **Prefiero anonimizarme hasta donde sea posible:** en el reporte, mi dirección aparecerá recortada (por ejemplo `GABC…WXYZ`) y sin enlaces directos a mis transacciones.

Aun si eliges anonimizarte, las transacciones **siguen siendo públicas en la cadena** y alguien podría encontrarlas buscando por fecha o monto. No podemos ocultarlas ni borrarlas.

- [ ] Acepto que mis respuestas al cuestionario se resuman en el reporte, sin mi nombre.
- [ ] Entiendo que es una red de pruebas, sin dinero real.

Nombre o alias: ______________________  Fecha: ______________

## Dudas o problemas

Escríbele a quien te invitó (capítulo de Embajadores de Stellar México). Si encuentras un problema de seguridad, no lo publiques: repórtalo en privado como indica [`SECURITY.md`](../../../SECURITY.md).
