# Política de seguridad

## Cómo reportar una vulnerabilidad

Usa el **reporte privado de vulnerabilidades de GitHub**: en este repositorio, pestaña **Security** → **Report a vulnerability**, o directamente en https://github.com/rodyxdev/cumpleycobra/security/advisories/new. Solo el mantenedor ve el reporte.

No abras un *issue* ni un *pull request* público para una vulnerabilidad sin parchear.

Incluye el componente afectado (API, VM o sandbox del verificador, proxy, regla determinista, contrato Soroban o frontend), los pasos para reproducirla en un entorno local y el impacto observado. No incluyas secretos reales.

## Alcance

- El producto corre en **Stellar Testnet**, con USDC de prueba. La edición experimental en mainnet está pausada y sin fondos (`docs/mainnet.md`).
- No pruebes exploits ni cargas destructivas contra los servicios desplegados: usa una instancia local (`compose.yaml`, `pytest` y Docker).
- No hay programa de recompensas ni plazo de respuesta comprometido: es un proyecto de una sola persona.

Los límites conocidos del aislamiento y de las llaves están en [`docs/arquitectura-y-seguridad.md`](docs/arquitectura-y-seguridad.md) (sección 5).
