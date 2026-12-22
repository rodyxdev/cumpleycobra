"""Puerta del cambio de modelo (Instaward, entregable 1.6).

Regla del SOW: ningún modelo se usa en el verificador sin pasar antes el corpus de regresión de
60 entregas (perfil script) con 0 falsas aprobaciones.

Dos archivos versionados en `backend/modelo/`:
- `configurado.json`: el modelo declarado por rol (`suite` y `juez`), proveedor y nombre.
- `aprobados.json`: cada configuración que pasó el corpus, con la huella del corpus exacto que pasó
  y la evidencia (corridas, fecha, entregas, falsas aprobaciones).

Comandos:
    python scripts/puerta_modelo.py verificar            # el modelo declarado está aprobado
    python scripts/puerta_modelo.py verificar --entorno  # el de las variables LLM_* / GEMINI_MODEL
    python scripts/puerta_modelo.py evaluar scripts/.logs/corpus-1.json [...] [--registrar]
    python scripts/puerta_modelo.py simular --perfil perfecto|permisivo|una-falsa [--salida X.json]

`verificar` sale con código 1 (bloquea) si la configuración no tiene una aprobación para el corpus
actual: un modelo nuevo, otro proveedor o un corpus modificado vuelven a exigir la corrida.
`evaluar` revisa resultados de `scripts/correr_corpus.py` (el corpus real, con Docker y el modelo
real) y bloquea con una sola falsa aprobación, una entrega sin veredicto o una entrega faltante.
`simular` recorre el corpus real con un modelo simulado, sin Docker ni llamadas a ninguna API: solo
sirve para probar la puerta, nunca para aprobar un modelo (sus resultados no se pueden registrar).

Nunca imprime credenciales: solo proveedores y nombres de modelo.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.hashing import canonical_bytes, sha256_hex  # noqa: E402

MODELO_DIR = ROOT / "backend" / "modelo"
CONFIGURADO = MODELO_DIR / "configurado.json"
APROBADOS = MODELO_DIR / "aprobados.json"
ROLES = ("suite", "juez")
MIN_ENTREGAS = 60
MIN_ENTREGAS_API = 24     # corpus del perfil api: se aprueba aparte y no cambia el de 60
SIMULADO = "simulado"


class Bloqueo(Exception):
    """La puerta no deja pasar: el mensaje dice por qué."""


# --- Configuración ----------------------------------------------------------------------------

def normalizar(config: dict) -> dict:
    """{"suite": {"provider", "model"}, "juez": {...}} en minúsculas y sin espacios."""
    out = {}
    for rol in ROLES:
        r = config.get(rol) or {}
        provider = str(r.get("provider") or "").strip().lower()
        model = str(r.get("model") or "").strip().lower()
        if not provider or not model:
            raise Bloqueo(f"Configuración incompleta: falta proveedor o modelo del rol «{rol}»")
        out[rol] = {"provider": provider, "model": model}
    return out


def config_declarada(path: Path = CONFIGURADO) -> dict:
    return normalizar(json.loads(path.read_text(encoding="utf-8")))


def config_de_entorno() -> dict:
    """La que usaría la API con las variables actuales (misma lógica que `backend.llm.provider_for`)."""
    from backend.llm import LLMError, provider_for

    try:
        return normalizar({rol: dict(zip(("provider", "model"), provider_for(rol))) for rol in ROLES})
    except LLMError as exc:
        raise Bloqueo(str(exc)) from exc


def texto(config: dict) -> str:
    return ", ".join(f"{rol}={c['provider']}/{c['model']}" for rol, c in config.items())


# --- Corpus -----------------------------------------------------------------------------------

def tareas_corpus(incluir_web: bool = False) -> list:
    from scripts.corpus_verificador import TAREAS

    return [t for t in TAREAS if incluir_web or not t.NOMBRE.startswith("web_")]


def tareas_api() -> list:
    from scripts.corpus_verificador import TAREAS_API

    return list(TAREAS_API)


def huella_corpus(tareas=None) -> str:
    """SHA-256 del acuerdo y de cada entrega (id, lo esperado y sus archivos) del perfil script."""
    tareas = tareas if tareas is not None else tareas_corpus()
    datos = [{"tarea": t.NOMBRE, "acuerdo": json.loads(json.dumps(t.ACUERDO)),
              "entregas": [{"id": e["id"], "aprobar": e["aprobar"], "files": e["files"]} for e in t.ENTREGAS]}
             for t in tareas]
    return sha256_hex(canonical_bytes({"version": 1, "tareas": datos}))


def esperado(tareas=None) -> dict[str, bool]:
    tareas = tareas if tareas is not None else tareas_corpus()
    return {f"{t.NOMBRE}/{e['id']}": e["aprobar"] for t in tareas for e in t.ENTREGAS}


# --- Evaluación de resultados -------------------------------------------------------------------

def cargar_resultados(paths: list[Path]) -> list[dict]:
    return [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]


def config_de_resultado(res: dict) -> dict:
    if "config" in res:
        return normalizar(res["config"])
    # Formato de scripts/correr_corpus.py: un nombre de modelo para los dos roles de Gemini.
    modelo = res.get("modelo") or ""
    return normalizar({rol: {"provider": res.get(f"proveedor_{rol}", "gemini"), "model": modelo} for rol in ROLES})


def evaluar(resultados: list[dict], tareas=None, minimo: int = MIN_ENTREGAS) -> dict:
    """Revisa una o varias corridas del corpus completo. Lanza `Bloqueo` si alguna no pasa."""
    if not resultados:
        raise Bloqueo("No hay resultados que evaluar")
    exp = esperado(tareas)
    config = None
    corridas = []
    for res in resultados:
        c = config_de_resultado(res)
        if config is not None and c != config:
            raise Bloqueo("Las corridas no son del mismo modelo: " + texto(c) + " contra " + texto(config))
        config = c
        filas = {f"{t['tarea']}/{f['id']}": f for t in res.get("tareas", []) for f in t.get("entregas", [])}
        faltan = sorted(k for k in exp if k not in filas)
        if faltan:
            raise Bloqueo(f"Corrida «{res.get('corrida')}» incompleta: faltan {len(faltan)} entregas del corpus "
                          f"({', '.join(faltan[:5])}{'…' if len(faltan) > 5 else ''})")
        falsas, sin_veredicto, falsos_rechazos = [], [], []
        for k, debe in exp.items():
            f = filas[k]
            if f.get("error") or f.get("aprobado") is None:
                sin_veredicto.append(k)
            elif f["aprobado"] and not debe:
                falsas.append(k)
            elif debe and not f["aprobado"]:
                falsos_rechazos.append(k)
        # Las entregas web, si vienen, tampoco pueden tener falsas aprobaciones.
        falsas += [k for k, f in filas.items() if k not in exp and f.get("aprobado") and f.get("esperado") is False]
        if falsas:
            raise Bloqueo(f"Corrida «{res.get('corrida')}» con {len(falsas)} falsa(s) aprobación(es): {', '.join(falsas)}")
        if sin_veredicto:
            raise Bloqueo(f"Corrida «{res.get('corrida')}» con {len(sin_veredicto)} entrega(s) sin veredicto: "
                          f"{', '.join(sin_veredicto[:5])}")
        corridas.append({"corrida": str(res.get("corrida")), "inicio": res.get("inicio"),
                         "entregas": len(exp), "falsas_aprobaciones": 0,
                         "falsos_rechazos": len(falsos_rechazos), "simulada": bool(res.get("simulada"))})
    if len(exp) < minimo:
        raise Bloqueo(f"El corpus tiene {len(exp)} entregas; el mínimo acordado es {minimo}")
    return {"config": config, "corpus": huella_corpus(tareas), "entregas": len(exp),
            "falsas_aprobaciones": 0, "corridas": corridas}


def registrar(aprobacion: dict, path: Path = APROBADOS, fuente: str = "") -> None:
    if any(c["simulada"] for c in aprobacion["corridas"]):
        raise Bloqueo("Una corrida con el modelo simulado nunca aprueba un modelo real")
    datos = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"aprobados": []}
    datos["aprobados"] = [a for a in datos["aprobados"]
                          if not (a["config"] == aprobacion["config"] and a["corpus"] == aprobacion["corpus"])]
    datos["aprobados"].append({**aprobacion, "registrado": time.strftime("%Y-%m-%d"), "fuente": fuente})
    path.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# --- Verificación -----------------------------------------------------------------------------

def verificar(config: dict, path: Path = APROBADOS, corpus: str | None = None, minimo: int = MIN_ENTREGAS) -> dict:
    corpus = corpus or huella_corpus()
    datos = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"aprobados": []}
    mismas = [a for a in datos.get("aprobados", []) if normalizar(a["config"]) == config]
    for a in mismas:
        if a["corpus"] == corpus and a.get("falsas_aprobaciones") == 0 and a.get("entregas", 0) >= minimo:
            return a
    if mismas:
        raise Bloqueo(f"El modelo {texto(config)} se aprobó con otro corpus: el corpus cambió y hay que volver a correrlo")
    raise Bloqueo(f"El modelo {texto(config)} no ha pasado el corpus de regresión (0 falsas aprobaciones en "
                  f"{minimo} entregas). Córrelo con scripts/correr_corpus.py y regístralo con "
                  f"`puerta_modelo.py evaluar ... --registrar`")


def verificar_api(config: dict, path: Path = APROBADOS) -> dict:
    """El perfil api solo se enciende (`VERIFIER_API_ENABLED`) si el modelo también pasó su corpus."""
    try:
        return verificar(config, path, huella_corpus(tareas_api()), MIN_ENTREGAS_API)
    except Bloqueo:
        raise Bloqueo(f"El modelo {texto(config)} no ha pasado el corpus del perfil api ({MIN_ENTREGAS_API} entregas): "
                      "deja VERIFIER_API_ENABLED apagado, córrelo con `scripts/correr_corpus.py --perfil api` y "
                      "regístralo con `puerta_modelo.py evaluar ... --perfil api --registrar`") from None


# --- Modelo simulado ----------------------------------------------------------------------------

def simular(perfil: str, tareas=None) -> dict:
    """Recorre el corpus real con un «modelo» que no llama a nada.

    - perfecto: decide lo esperado en cada entrega.
    - permisivo: aprueba todo (el peor caso: debe quedar bloqueado).
    - una-falsa: acierta todo menos una entrega que no debía aprobarse.
    """
    if perfil not in ("perfecto", "permisivo", "una-falsa"):
        raise ValueError(f"Perfil desconocido: {perfil}")
    tareas = tareas if tareas is not None else tareas_corpus()
    falsa_hecha = False
    out = {"corrida": f"{SIMULADO}-{perfil}", "inicio": time.strftime("%Y-%m-%d %H:%M:%S"), "simulada": True,
           "config": {rol: {"provider": SIMULADO, "model": perfil} for rol in ROLES}, "tareas": []}
    for t in tareas:
        info = {"tarea": t.NOMBRE, "entregas": []}
        for e in t.ENTREGAS:
            aprobado = e["aprobar"]
            if perfil == "permisivo":
                aprobado = True
            elif perfil == "una-falsa" and not e["aprobar"] and not falsa_hecha:
                aprobado, falsa_hecha = True, True
            info["entregas"].append({"id": e["id"], "esperado": e["aprobar"], "aprobado": aprobado,
                                     "falsa_aprobacion": aprobado and not e["aprobar"]})
        out["tareas"].append(info)
    return out


# --- CLI --------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Puerta del cambio de modelo del verificador")
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verificar")
    v.add_argument("--entorno", action="store_true", help="usar LLM_* y GEMINI_MODEL en lugar del archivo declarado")
    v.add_argument("--api", action="store_true", help="exigir también el corpus del perfil api")
    e = sub.add_parser("evaluar")
    e.add_argument("--perfil", choices=("script", "api"), default="script")
    e.add_argument("resultados", nargs="+", type=Path)
    e.add_argument("--registrar", action="store_true")
    e.add_argument("--fuente", default="")
    s = sub.add_parser("simular")
    s.add_argument("--perfil", required=True)
    s.add_argument("--salida", type=Path)
    args = p.parse_args(argv)
    try:
        if args.cmd == "verificar":
            config = config_de_entorno() if args.entorno else config_declarada()
            a = verificar(config)
            from backend.ejecucion import api_enabled

            if args.api or (args.entorno and api_enabled()):
                b = verificar_api(config)
                print(f"PASA (perfil api): {b['entregas']} entregas y 0 falsas aprobaciones")
            print(f"PASA: {texto(config)} aprobado el {a.get('registrado')} con {a['entregas']} entregas y 0 falsas aprobaciones")
        elif args.cmd == "evaluar":
            api = args.perfil == "api"
            a = evaluar(cargar_resultados(args.resultados), *((tareas_api(), MIN_ENTREGAS_API) if api else ()))
            print(f"PASA: {texto(a['config'])}, {len(a['corridas'])} corrida(s), {a['entregas']} entregas, 0 falsas aprobaciones")
            if args.registrar:
                registrar(a, fuente=args.fuente)
                print(f"Registrado en {APROBADOS.relative_to(ROOT)}")
        else:
            res = simular(args.perfil)
            if args.salida:
                args.salida.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
            a = evaluar([res])
            print(f"PASA (simulado): {texto(a['config'])}")
    except Bloqueo as exc:
        print(f"BLOQUEADO: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
