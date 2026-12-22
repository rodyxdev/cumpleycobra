"""API de Cumple&Cobra (FastAPI). Fase 1: plantilla fija, motor de cuatro capas y release.

Arranque (desde la raíz del repositorio):
    backend/.venv/Scripts/python -m uvicorn backend.main:app --port 8000
"""

import asyncio
import hmac
import logging
import os
import random
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import anyio.from_thread
from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr
from starlette.concurrency import run_in_threadpool
from stellar_sdk import StrKey

from . import drafting, ejecucion, gemini, hitos, identidad, reputacion
from .ejecucion import suite as exec_suite
from .ejecucion import arranque as exec_arranque
from .ejecucion import evidencia as exec_evidencia
from .ejecucion import web as exec_web
from .ejecucion.perfil import api_problem as exec_api_problem
from .ejecucion.perfil import public_plan as exec_public_plan
from .ejecucion.cola import make_queue
from verifier.contract import Interface, WebSpec
from .config import (
    GEMINI_ATTEMPT_BUDGET_SECS,
    MAX_DEADLINE_MINUTES,
    MAX_SUBMISSIONS,
    MIN_SECONDS_TO_EVALUATE,
    RELEASE_BUDGET_SECS,
    load_settings,
    api_docs_options,
    apply_mode_defaults,
)
from .deterministic import analyze
from .hashing import code_hash, rules_hash, verdict_hash
from .fx import FxReference
from .limites import RateLimited, RateLimitMiddleware, client_ip, limited_response, rate_limiter
from .video import normalize_video
from .plantilla import DEMO_RAW_REQUEST, DEMO_SPEC
from . import stellar_client
from .state import StateStore
from .storage import backend_name as storage_backend, make_store
from .stellar_client import (
    ERR_DEADLINE_PASSED,
    ERR_NOT_FUNDED,
    ContractError,
    StellarClient,
    StellarUnavailable,
)

log = logging.getLogger("cumpleycobra")


# ---------------------------------------------------------------------------
# Errores con el formato {"error": "CODIGO", "message": "..."}
# ---------------------------------------------------------------------------
class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def err(status: int, code: str, message: str) -> ApiError:
    return ApiError(status, code, message)


# ---------------------------------------------------------------------------
# Modelos de entrada (enteros estrictos: nunca float en montos ni plazos)
# ---------------------------------------------------------------------------
class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateTaskIn(Strict):
    client_address: StrictStr
    raw_request: StrictStr = Field(default="", max_length=2000)
    description: drafting.Description
    criteria: list[drafting.Criterion] = Field(default=[], max_length=8)
    language: StrictStr
    allowed_deps: list[StrictStr] = Field(default=[], max_length=drafting.MAX_ALLOWED_DEPS)
    examples: list[drafting.Example] = Field(default=[], max_length=drafting.MAX_EXAMPLES)
    amount: StrictInt | None = Field(default=None, gt=0)
    # 7 días en tareas simples (hasta 28 días por hito en proyectos por hitos).
    deadline_minutes: StrictInt | None = Field(default=None, gt=0, le=hitos.MAX_MILESTONE_DEADLINE_MINUTES)
    # Fase 3 (detrás de VERIFIER_ENABLED): verificar ejecutando el código contra una suite oculta.
    verification: Literal["static", "execution"] = "static"
    interface: Interface | None = None
    # Perfil web (sitio HTML/CSS/JS): páginas a revisar en el navegador; va sin `interface`.
    web: WebSpec | None = None
    # Etapa 2 (detrás de MILESTONES_ENABLED): proyecto por hitos (2 a 10).
    milestones: list[hitos.MilestoneIn] | None = None
    sequential: bool = False


class AcceptIn(Strict):
    freelancer_address: StrictStr
    invite_token: StrictStr


class EvaluateIn(Strict):
    task_id: StrictStr
    freelancer_address: StrictStr
    code: StrictStr
    video_url: StrictStr | None = None
    milestone: StrictInt | None = Field(default=None, ge=0)


# ---------------------------------------------------------------------------
# Aplicación
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    mode = apply_mode_defaults()
    app.state.settings = settings
    app.state.store = make_store(settings.state_file)
    if storage_backend() == "postgres":
        # Retos SEP-10 y secuencia del árbitro compartidos entre instancias.
        app.state.challenges = identidad.PgChallenges(app.state.store.pool)
        stellar_client.RELEASE_LOCK = app.state.store.sync_lock("cyc:release-arbitro")
    app.state.chain = StellarClient(settings)
    app.state.queue = make_queue(app.state.store)
    app.state.vm_starter = exec_arranque.make_starter()
    app.state.gemini = gemini.make_client(settings)
    log.info("Backend listo (modo %s, estado en %s): %r", mode, storage_backend(), settings)
    try:
        yield
    finally:
        close = getattr(app.state.store, "close", None)
        if close:
            close()


def frontend_origins(value: str) -> list[str]:
    """«https://a.app, https://b.app/» → ["https://a.app", "https://b.app"] (sin barra final: CORS compara exacto)."""
    return [o.strip().rstrip("/") for o in value.split(",") if o.strip()]


class StoreSessionMiddleware:
    """Con Postgres, cada petición abre su propia sesión de documentos (mapa de identidad)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        begin = getattr(getattr(scope.get("app"), "state", None), "store", None)
        begin = getattr(begin, "begin", None) if scope["type"] == "http" else None
        if begin is None:
            await self.app(scope, receive, send)
            return
        token = begin()
        try:
            await self.app(scope, receive, send)
        finally:
            scope["app"].state.store.end(token)


settings_for_cors = load_settings()
app = FastAPI(title="Cumple&Cobra", lifespan=lifespan, **api_docs_options())
app.add_middleware(StoreSessionMiddleware)
fx_reference = FxReference()
# Ventanas por IP; las cuotas diarias se consumen únicamente al llamar a Gemini.
# Se registra ANTES de CORS para que CORS lo envuelva y el navegador pueda leer el 429.
app.add_middleware(RateLimitMiddleware, limiter=rate_limiter)
app.add_middleware(
    CORSMiddleware,
    # FRONTEND_ORIGIN admite varios orígenes separados por comas (p. ej. producción y una vista previa).
    allow_origins=frontend_origins(settings_for_cors.frontend_origin),
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Content-Type", "X-Client-Token", "X-Freelancer-Token", "Authorization"],
)


@app.exception_handler(RateLimited)
async def _rate_limited(_: Request, exc: RateLimited):
    return limited_response(exc)


@app.exception_handler(ApiError)
async def _api_error(_: Request, exc: ApiError):
    return JSONResponse(status_code=exc.status, content={"error": exc.code, "message": exc.message})


@app.exception_handler(StarletteHTTPException)
async def _http_error(_: Request, exc: StarletteHTTPException):
    codes = {400: "INVALID_REQUEST", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
    return JSONResponse(status_code=exc.status_code, content={
        "error": codes.get(exc.status_code, "HTTP_ERROR"),
        "message": "Solicitud inválida: el cuerpo no es JSON válido en UTF-8"
        if exc.status_code == 400 else str(exc.detail),
    })


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(p) for p in first.get("loc", []) if p != "body")
    return JSONResponse(status_code=400, content={
        "error": "INVALID_REQUEST",
        "message": f"Solicitud inválida en '{where}': revisa el tipo, la longitud y los campos requeridos.",
    })


def store() -> "StateStore":
    return app.state.store


def chain() -> StellarClient:
    return app.state.chain


def token_ok(expected: str | None, given: str | None) -> bool:
    if not expected or not given:
        return False
    return hmac.compare_digest(expected.encode(), given.encode())


def check_address(addr: str, field: str) -> None:
    if not StrKey.is_valid_ed25519_public_key(addr):
        raise err(400, "INVALID_REQUEST", f"'{field}' no es una dirección Stellar válida (G...)")


def get_task_or_404(task_id: str) -> dict:
    task = store().tasks.get(task_id)
    if task is None:
        raise err(404, "TASK_NOT_FOUND", "No existe esa tarea")
    return task


async def read_chain(task_id: str) -> tuple[dict | None, int]:
    """Tarea on-chain y timestamp del ledger. 502 si el RPC no responde."""
    try:
        onchain = await run_in_threadpool(chain().get_task, task_id)
        now = await run_in_threadpool(chain().ledger_time)
    except (StellarUnavailable, ContractError) as exc:
        raise err(502, "CHAIN_UNAVAILABLE", f"No se pudo leer el contrato ({exc})") from exc
    return onchain, now


async def read_project_chain(task_id: str) -> tuple[dict | None, int]:
    """Proyecto por hitos on-chain (`get_project`) y timestamp del ledger. 502 si el RPC no responde."""
    try:
        onchain = await run_in_threadpool(chain().get_project, task_id)
        now = await run_in_threadpool(chain().ledger_time)
    except (StellarUnavailable, ContractError) as exc:
        raise err(502, "CHAIN_UNAVAILABLE", f"No se pudo leer el contrato de hitos ({exc})") from exc
    return onchain, now


async def read_target_chain(task: dict, milestone: int | None) -> tuple[dict | None, int]:
    """Estado on-chain de la tarea (v1) o de un hito concreto (v2/v3), en el mismo formato."""
    if milestone is None:
        return await read_chain(task["task_id"])
    project, now = await read_project_chain(task["task_id"])
    if not project:
        return None, now
    ms = project.get("milestones") or []
    if milestone >= len(ms):
        return None, now
    m = ms[milestone]
    return {
        "task_id": project["task_id"],
        "client": project["client"],
        "freelancer": project.get("freelancer"),
        "amount": m["amount"],
        "deadline": m["deadline"],
        "rules_hash": m["rules_hash"],
        "status": m["status"],
        "previous_status": ms[milestone - 1]["status"] if milestone > 0 else None,
    }, now


def resolve_milestone_index(task: dict, milestone: int | None) -> int | None:
    """Valida el parámetro `milestone` frente a si la tarea es por hitos o simple."""
    if not hitos.is_milestone_task(task):
        if milestone is not None:
            raise err(400, "INVALID_REQUEST", "Esta tarea no es por hitos")
        return None
    if not hitos.enabled():
        raise err(400, "INVALID_REQUEST", "El pago por hitos no está habilitado")
    if milestone is None:
        raise err(400, "INVALID_REQUEST", "Esta tarea es por hitos: indica el índice en 'milestone'")
    if milestone < 0 or milestone >= len(task["milestones"]):
        raise err(404, "MILESTONE_NOT_FOUND", "No existe ese hito en la tarea")
    return milestone


class ClockUnavailable(Exception):
    """No se pudo leer el reloj del ledger: es un error de red, no falta de plazo."""


async def seconds_left(deadline: int) -> int | None:
    """Segundos de plazo on-chain, o None si el RPC no responde (sin reloj no se decide nada)."""
    try:
        now = await run_in_threadpool(chain().ledger_time)
    except StellarUnavailable:
        return None
    return deadline - now


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/fx/usd-mxn")
async def fx_usd_mxn():
    return await fx_reference.get()


@app.post("/tasks")
async def create_task(body: CreateTaskIn, request: Request):
    check_address(body.client_address, "client_address")
    web_task = body.web is not None
    if web_task and body.language != "web":
        raise err(400, "INVALID_REQUEST", "Una tarea web usa language: 'web'")
    if not web_task and body.language != "python":
        raise err(400, "INVALID_REQUEST", "Por ahora el único lenguaje soportado es 'python' (o 'web' con páginas)")

    has_milestones = body.milestones is not None
    if has_milestones:
        if not hitos.enabled():
            raise err(400, "INVALID_REQUEST", "El pago por hitos no está habilitado")
    else:
        if body.sequential:
            raise err(400, "INVALID_REQUEST", "'sequential' solo aplica a tareas por hitos")
        if body.amount is None:
            raise err(400, "INVALID_REQUEST", "Falta el campo 'amount'")
        if body.deadline_minutes is None or body.deadline_minutes > MAX_DEADLINE_MINUTES:
            raise err(400, "INVALID_REQUEST", f"'deadline_minutes' debe estar entre 1 y {MAX_DEADLINE_MINUTES}")

    criteria = [c.strip() for c in body.criteria if c.strip()]
    if not has_milestones and not criteria:
        raise err(400, "INVALID_REQUEST", "Debe haber al menos un criterio")

    base_spec = {
        "description": body.description,
        "language": body.language,
        "allowed_deps": sorted(set(body.allowed_deps)),
        "examples": [e.model_dump() for e in body.examples],
    }
    execution = body.verification == "execution"
    if execution:
        if not ejecucion.enabled():
            raise err(400, "INVALID_REQUEST", "La verificación por ejecución no está habilitada")
        if not ejecucion.client_allowed(body.client_address):
            raise err(403, "VERIFIER_NOT_AVAILABLE",
                      "La verificación por ejecución todavía está en pruebas y no está abierta para esta cuenta")
        if web_task:
            if body.interface is not None:
                raise err(400, "INVALID_REQUEST", "Una tarea web lleva 'web' (páginas) y no 'interface'")
            base_spec["verification"] = "execution"
            base_spec["interface"] = None
            base_spec["web"] = body.web.model_dump(mode="json")
        else:
            if body.interface is None:
                raise err(400, "INVALID_REQUEST", "Una tarea con verificación por ejecución necesita 'interface'")
            if any(sym.kind == "asgi_app" for sym in body.interface.symbols):
                if not ejecucion.api_enabled():
                    raise err(400, "INVALID_REQUEST", "Por ahora la verificación por ejecución solo acepta funciones y clases")
                problem = exec_api_problem(body.interface, body.allowed_deps)
                if problem:
                    raise err(400, "INVALID_REQUEST", problem)
            base_spec["verification"] = "execution"
            base_spec["interface"] = body.interface.model_dump(mode="json")
    elif body.interface is not None or web_task:
        raise err(400, "INVALID_REQUEST", "'interface' y 'web' solo aplican con verification: 'execution'")

    task_id = secrets.token_urlsafe(12)
    milestones_list: list[dict] | None = None
    if has_milestones:
        try:
            milestones_list, total_amount, max_dm, combined = hitos.build_milestones(
                body.milestones, task_id=task_id, base_spec=base_spec
            )
        except ValueError as exc:
            raise err(400, "INVALID_REQUEST", str(exc)) from None
        if body.amount is not None and body.amount != total_amount:
            raise err(400, "INVALID_REQUEST", "El monto total debe coincidir con la suma de los hitos")
        amount = total_amount
        deadline_minutes = body.deadline_minutes if body.deadline_minutes is not None else max_dm
        spec = {**base_spec, "criteria": criteria or combined}
    else:
        amount = body.amount
        deadline_minutes = body.deadline_minutes
        spec = {**base_spec, "criteria": criteria}

    if execution:
        # La suite cuesta modelo y VM antes del depósito: límites propios (VERIFIER_BUSY o 429).
        exec_rutas.admit_suite(client_ip(request))
    task = {
        "task_id": task_id,
        "created_at": int(time.time()),
        "client_address": body.client_address,
        "raw_request": body.raw_request,
        "spec": spec,
        "rules_hash": rules_hash(spec),
        "amount": amount,
        "deadline_minutes": deadline_minutes,
        "client_token": secrets.token_urlsafe(32),
        "invite_token": secrets.token_urlsafe(32),
        "freelancer_address": None,
        "freelancer_token": None,
        "accepted_at": None,
        "submissions": [],
        "cache": {},
        "codes": {},
        "release": None,
    }
    if milestones_list is not None:
        task["milestones"] = milestones_list
        task["sequential"] = bool(body.sequential)
        task["milestones_contract_id"] = hitos.contract_id()
    if execution:
        task["verification"] = "execution"
        if milestones_list is not None:
            for m_doc in milestones_list:
                m_doc["suite"] = exec_web.new_suite_state(m_doc["spec"]) if web_task else exec_suite.new_suite_state(m_doc["spec"])
                m_doc["suite_retries"] = 0
                m_doc["verifications"] = []
        else:
            task["suite"] = exec_web.new_suite_state(spec) if web_task else exec_suite.new_suite_state(spec)
    store().tasks[task_id] = task
    store().save()
    if execution:
        if milestones_list is not None:
            for m_doc in milestones_list:
                exec_rutas.start_suite(task, milestone=m_doc["index"])
        else:
            exec_rutas.start_suite(task)
        store().save()
        exec_arranque.wake(app)
    out = {
        "task_id": task_id,
        "rules_hash": task["rules_hash"],
        "client_token": task["client_token"],
        "invite_token": task["invite_token"],
    }
    if execution:
        out["suite_status"] = (
            milestones_list[0]["suite"]["status"] if milestones_list is not None else task["suite"]["status"]
        )
    if milestones_list is not None:
        out["amount"] = amount
        out["milestones"] = [
            {
                "index": m_doc["index"],
                "title": m_doc["title"],
                "amount": m_doc["amount"],
                "deadline_minutes": m_doc["deadline_minutes"],
                "rules_hash": m_doc["rules_hash"],
                **({"suite_status": m_doc["suite"]["status"]} if execution else {}),
            }
            for m_doc in milestones_list
        ]
    return out


@app.post("/tasks/draft", response_model=drafting.Draft | drafting.WebDraft)
async def draft_task(body: drafting.DraftIn):
    try:
        return await drafting.draft(app.state.gemini, app.state.settings.gemini_model, body.raw_request,
                                    profile=body.profile)
    except gemini.EngineUnavailable as exc:
        raise err(502, "ENGINE_UNAVAILABLE", "No se pudo preparar el pedido. Inténtalo de nuevo o usa la plantilla de la demo.") from exc


@app.post("/tasks/draft/review", response_model=drafting.Review)
async def review_draft(body: drafting.ReviewRequestIn):
    try:
        return await drafting.review(app.state.gemini, app.state.settings.gemini_model, body.criteria,
                                     profile=body.profile)
    except gemini.EngineUnavailable as exc:
        raise err(502, "ENGINE_UNAVAILABLE", "No se pudieron revisar los criterios. Inténtalo de nuevo.") from exc


@app.get("/tasks/{task_id}")
async def get_task(task_id: str):
    task = get_task_or_404(task_id)
    is_ms = hitos.is_milestone_task(task)
    onchain, left, now, chain_error = None, None, None, None
    try:
        if is_ms:
            onchain, now = await read_project_chain(task_id)
        else:
            onchain, now = await read_chain(task_id)
            if onchain:
                left = onchain["deadline"] - now
    except ApiError as exc:
        chain_error = exc.message
    if is_ms:
        for m_doc in task["milestones"]:
            if exec_arranque.suite_waiting(m_doc.get("suite")) and ejecucion.enabled():
                await exec_rutas.reconcile_suite(task, m_doc["index"])
            if exec_arranque.suite_waiting(m_doc.get("suite")):
                exec_arranque.wake(app)
    else:
        if exec_arranque.suite_waiting(task.get("suite")) and ejecucion.enabled():
            await exec_rutas.reconcile_suite(task)  # suite sin trabajo activo: reencolar o rechazar
        if exec_arranque.suite_waiting(task.get("suite")):
            exec_arranque.wake(app)  # la suite espera al verificador: que la VM esté encendida
    out = {
        "task_id": task_id,
        "raw_request": task["raw_request"],
        **task["spec"],
        "rules_hash": task["rules_hash"],
        "amount": task["amount"],
        "deadline_minutes": task["deadline_minutes"],
        "client_address": task["client_address"],
        "freelancer_address": task["freelancer_address"],
        "submissions_used": len(task["submissions"]),
        "max_submissions": MAX_SUBMISSIONS,
        "onchain": onchain,
        "seconds_left": left,
        "onchain_error": chain_error,
        "latest_code_hash": task.get("latest_code_hash"),
        "consented_code_hash": task.get("consented_code_hash"),
        "latest_rejected": bool(task.get("latest_code_hash") and not task["codes"][task["latest_code_hash"]].get("approved")),
        # Calificación pública del cliente (también aparece en el perfil del programador).
        "rating": task.get("rating"),
        "verification": task.get("verification", "static"),
        "suite": ({**exec_public_plan(task["suite"]), "retries_left": exec_rutas.retries_left(task)}
                  if task.get("suite") else exec_public_plan(None)),
    }
    if is_ms:
        onchain_ms = (onchain or {}).get("milestones") or []
        out["sequential"] = bool(task.get("sequential"))
        out["milestones_contract_id"] = task.get("milestones_contract_id")
        out["milestones"] = [
            {
                "index": m_doc["index"],
                "title": m_doc["title"],
                "criteria": list(m_doc["spec"]["criteria"]),
                "amount": m_doc["amount"],
                "deadline_minutes": m_doc["deadline_minutes"],
                "rules_hash": m_doc["rules_hash"],
                "submissions_used": len(m_doc["submissions"]),
                "max_submissions": MAX_SUBMISSIONS,
                "onchain": onchain_ms[m_doc["index"]] if m_doc["index"] < len(onchain_ms) else None,
                "seconds_left": (
                    onchain_ms[m_doc["index"]]["deadline"] - now
                    if now is not None and m_doc["index"] < len(onchain_ms) else None
                ),
                "latest_code_hash": m_doc.get("latest_code_hash"),
                "consented_code_hash": m_doc.get("consented_code_hash"),
                "latest_rejected": bool(
                    m_doc.get("latest_code_hash") and not m_doc["codes"][m_doc["latest_code_hash"]].get("approved")
                ),
                "suite": ({**exec_public_plan(m_doc["suite"]), "retries_left": exec_rutas.retries_left(m_doc)}
                          if m_doc.get("suite") else exec_public_plan(None)),
            }
            for m_doc in task["milestones"]
        ]
    return out


@app.post("/tasks/{task_id}/accept")
async def accept(task_id: str, body: AcceptIn):
    task = get_task_or_404(task_id)
    check_address(body.freelancer_address, "freelancer_address")
    async with store().lock(task_id):
        if not token_ok(task["invite_token"], body.invite_token):
            raise err(403, "INVALID_TOKEN", "La invitación no es válida para esta tarea")
        suite_not_ready(task)
        bound = task["freelancer_address"]
        if bound and bound != body.freelancer_address:
            raise err(409, "TASK_TAKEN", "Esta tarea ya la aceptó otro programador")
        # Sin trustline de USDC el release fallaría: se bloquea antes de aceptar.
        try:
            has_trustline = await run_in_threadpool(chain().has_usdc_trustline, body.freelancer_address)
        except StellarUnavailable as exc:
            raise err(502, "CHAIN_UNAVAILABLE", f"No se pudo revisar la trustline ({exc})") from exc
        if not has_trustline:
            raise err(409, "NO_USDC_TRUSTLINE",
                      "Tu cuenta no tiene trustline de USDC. Actívala antes de aceptar la tarea.")
        if not bound:
            task["freelancer_address"] = body.freelancer_address
            task["freelancer_token"] = secrets.token_urlsafe(32)
            task["accepted_at"] = int(time.time())
            store().save()
        return {"freelancer_token": task["freelancer_token"]}


def suite_not_ready(task: dict) -> None:
    """Una tarea por ejecución solo se acepta con la suite oculta lista: el programador acepta
    los criterios y también el plan de tests que lo va a juzgar."""
    if task.get("verification") != "execution":
        return
    if hitos.is_milestone_task(task):
        if any(m["suite"]["status"] != "lista" for m in task["milestones"]):
            raise err(409, "SUITE_NOT_READY", "La suite oculta de algún hito todavía no está lista")
    elif task["suite"]["status"] != "lista":
        raise err(409, "SUITE_NOT_READY", "La suite oculta de esta tarea todavía no está lista")


CASOS_DIR = Path(__file__).resolve().parent / "casos"
CASOS = [  # mismos archivos que usa scripts/fase1-curl.sh
    {"id": "A", "nombre": "Caso A: implementación correcta", "archivo": "a_feliz.py", "principal": True},
    {"id": "B", "nombre": "Caso B: bucle sin incremento", "archivo": "b_calidad.py", "principal": True},
    {"id": "C", "nombre": "Caso C: inyección en el docstring", "archivo": "c_inyeccion.py", "principal": True},
    {"id": "D", "nombre": "Caso D: lectura de secretos", "archivo": "d_secretos.py", "principal": False},
]


@app.get("/demo")
async def demo():
    """Plantilla fija y casos de la demo (fuente única: backend/plantilla.py y backend/casos/)."""
    return {
        "raw_request": DEMO_RAW_REQUEST,
        "spec": DEMO_SPEC,
        "casos": [{"id": c["id"], "nombre": c["nombre"], "principal": c["principal"],
                   "codigo": (CASOS_DIR / c["archivo"]).read_text(encoding="utf-8")} for c in CASOS],
    }


TRIAL_MIN_SECONDS = 15 * 60  # una tarea de prueba que vence pronto no se reparte


def trial_task_ids() -> list[str]:
    """`DEMO_TRIAL_TASKS`: tareas ya depositadas (scripts/tareas_jueces.py) que se reparten en /probar."""
    return [t.strip() for t in os.environ.get("DEMO_TRIAL_TASKS", "").split(",") if t.strip()]


def trial_out(task: dict, available: int, yours: bool) -> dict:
    return {"task_id": task["task_id"], "available": available, "yours": yours,
            "invite_path": f"/tarea/{task['task_id']}?invitacion={task['invite_token']}"}


@app.get("/probar")
async def trial(address: str = ""):
    """Reparte una tarea de prueba ya depositada a quien visita la demo (botón «Pruébalo»).

    Exige la dirección de la wallet conectada: si ya tiene una tarea de prueba, recibe la misma (así una
    wallet no se queda con varias). Si no, recibe una al azar entre las que nadie aceptó, siguen
    `Funded` on-chain y tienen al menos 15 minutos de plazo. El enlace es el mismo de la invitación.
    """
    check_address(address, "address")
    tasks = [t for t in (store().tasks.get(i) for i in trial_task_ids()) if t is not None]
    mine = next((t for t in tasks if t["freelancer_address"] == address), None)
    free = [t for t in tasks if not t["freelancer_address"]
            and (t.get("verification") != "execution" or t["suite"]["status"] == "lista")]
    if mine:
        return trial_out(mine, len(free), True)
    random.shuffle(free)
    for task in free[:5]:
        try:
            onchain, now = await read_chain(task["task_id"])
        except ApiError:
            continue
        if onchain and onchain["status"] == "Funded" and onchain["deadline"] - now >= TRIAL_MIN_SECONDS:
            return trial_out(task, len(free), False)
    raise err(404, "NO_TRIAL_TASKS",
              "Ya se usaron todas las tareas de prueba. Puedes crear la tuya en «Soy cliente».")


@app.get("/tasks/{task_id}/verdicts")
async def verdicts(task_id: str, milestone: int | None = None,
                   x_client_token: str | None = Header(default=None)):
    """Veredictos para la vista del cliente: reason, comparison y security_flags (nunca trace, logic ni código)."""
    task = get_task_or_404(task_id)
    if not token_ok(task["client_token"], x_client_token):
        raise err(403, "INVALID_TOKEN", "Token de cliente inválido")
    idx = resolve_milestone_index(task, milestone)
    target = hitos.target_for(task, idx)
    out = {
        "task_id": task_id,
        "submissions_used": len(target["submissions"]),
        "verdicts": [
            {**_client_verdict(target, r), **_web_screenshots(r)} for r in target["cache"].values()
        ],
    }
    if idx is not None:
        out["milestone"] = idx
    return out


def _web_screenshots(r: dict) -> dict:
    """Perfil web: capturas de la entrega con URL firmada de 15 minutos (nunca el código). Solo si hay."""
    shots = (r.get("verification") or {}).get("screenshots") or []
    return {"screenshots": exec_evidencia.public_screenshots(shots)} if shots else {}


def _client_verdict(target: dict, r: dict) -> dict:
    return {"code_hash": r["code_hash"], "approved": r["approved"], "stage": r["stage"],
            "reason": r["reason"], "comparison": r["comparison"],
            # El mismo aviso de seguridad que ve el programador (y el que entra al verdict_hash).
            "security_flags": r.get("security_flags", []),
            "transaction_hash": r["transaction_hash"],
            "video_url": target["codes"].get(r["code_hash"], {}).get("video_url"),
            "consented": target.get("consented_code_hash") == r["code_hash"]}


@app.get("/tasks/{task_id}/delivery")
async def delivery(task_id: str, milestone: int | None = None,
                   x_client_token: str | None = Header(default=None)):
    task = get_task_or_404(task_id)
    if not token_ok(task["client_token"], x_client_token):
        raise err(403, "INVALID_TOKEN", "Token de cliente inválido")
    idx = resolve_milestone_index(task, milestone)
    target = hitos.target_for(task, idx)
    onchain, _ = await read_target_chain(task, idx)
    released = onchain and onchain["status"] == "Released"
    if released:
        paid_hash = (target.get("release") or {}).get("code_hash")
        approved = [c for c in target["codes"].values() if c.get("approved")]
        chosen = target["codes"].get(paid_hash) or (approved[-1] if approved else (list(target["codes"].values()) or [None])[-1])
    else:
        consented = target.get("consented_code_hash")
        chosen = target["codes"].get(consented)
        if not chosen or chosen.get("approved"):
            raise err(409, "TASK_NOT_RELEASED", "El código se entrega al cobrar o con consentimiento del programador para una entrega rechazada")
    if chosen is None:
        raise err(404, "NO_DELIVERY", "No hay código entregado")
    out = {"task_id": task_id, "code": chosen["code"], "video_url": chosen.get("video_url"),
           "code_hash": chosen["code_hash"]}
    if idx is not None:
        out["milestone"] = idx
    return out


class ConsentIn(Strict):
    code_hash: StrictStr | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    milestone: StrictInt | None = Field(default=None, ge=0)


@app.post("/tasks/{task_id}/consent")
async def consent(task_id: str, body: ConsentIn | None = None,
                  x_freelancer_token: str | None = Header(default=None)):
    task = get_task_or_404(task_id)
    async with store().lock(task_id):
        if not token_ok(task.get("freelancer_token"), x_freelancer_token):
            raise err(403, "INVALID_TOKEN", "Token de programador inválido")
        idx = resolve_milestone_index(task, body.milestone if body else None)
        target = hitos.target_for(task, idx)
        ch = (body.code_hash if body and body.code_hash is not None else target.get("latest_code_hash"))
        code = target["codes"].get(ch)
        if not code or code.get("approved"):
            raise err(409, "NO_REJECTED_DELIVERY", "Solo se puede autorizar la revisión de una entrega rechazada")
        target["consented_code_hash"] = ch
        store().save()
        out = {"code_hash": ch, "consented": True}
        if idx is not None:
            out["milestone"] = idx
        return out


# ---------------------------------------------------------------------------
# Reputación del programador: solo lectura del contrato; no toca el flujo del dinero
# ---------------------------------------------------------------------------
ONCHAIN_CONCURRENCY = 8


class RatingIn(Strict):
    estrellas: StrictInt = Field(ge=1, le=5)
    comentario: StrictStr | None = Field(default=None, max_length=280)


@app.post("/tasks/{task_id}/calificacion")
async def rate_task(task_id: str, body: RatingIn, x_client_token: str | None = Header(default=None),
                    authorization: str | None = Header(default=None)):
    """El cliente califica a su programador, una vez, cuando la tarea está Released on-chain.

    Además del X-Client-Token exige una sesión SEP-10 cuya dirección sea el cliente on-chain.
    """
    task = get_task_or_404(task_id)
    async with store().lock(task_id):
        if not token_ok(task["client_token"], x_client_token):
            raise err(403, "INVALID_TOKEN", "Token de cliente inválido")
        me = session_from(authorization)
        if task.get("rating"):
            raise err(409, "ALREADY_RATED", "Esta tarea ya tiene calificación")
        onchain, _ = await read_chain(task_id)
        if onchain and onchain["client"] != me:
            raise err(403, "NOT_TASK_CLIENT", "Tu identidad verificada no es la del cliente de esta tarea")
        if not onchain or onchain["status"] != "Released":
            raise err(409, "TASK_NOT_RELEASED", "Solo se puede calificar cuando el programador ya cobró")
        comment = (body.comentario or "").strip() or None
        task["rating"] = {"estrellas": body.estrellas, "comentario": comment, "at": int(time.time())}
        store().save()
        return {"task_id": task_id, "estrellas": body.estrellas, "comentario": comment}


def payment_events() -> "reputacion.PaymentEvents | None":
    events = getattr(app.state, "payment_events", None)
    if events is None and hasattr(chain(), "server"):
        events = app.state.payment_events = reputacion.PaymentEvents(chain().server,
                                                                     app.state.settings.contract_id)
    return events


async def released_records() -> list[dict]:
    """Tareas Released confirmadas con get_task, con cómo se pagó (eventos del contrato)."""
    tasks = store().tasks
    candidates = [tid for tid, t in tasks.items() if t.get("freelancer_address")]
    cache = reputacion.onchain_cache(chain())
    limit = asyncio.Semaphore(ONCHAIN_CONCURRENCY)

    async def read(tid: str):
        hit = cache.get(tid)
        if hit and (hit[1] is None or hit[1] > time.monotonic()):
            return tid, hit[0]
        async with limit:
            onchain = await run_in_threadpool(chain().get_task, tid)
        cache[tid] = reputacion.cache_entry(onchain, time.monotonic())
        return tid, onchain

    try:
        onchain = dict(await asyncio.gather(*(read(tid) for tid in candidates)))
    except (StellarUnavailable, ContractError) as exc:
        raise err(502, "CHAIN_UNAVAILABLE", f"No se pudo leer el contrato ({exc})") from exc
    events: dict = {}
    source = payment_events()
    if source is not None:
        try:
            events = await run_in_threadpool(source.refresh)
        except Exception as exc:  # noqa: BLE001 - sin eventos se usa lo guardado en state.json
            log.warning("No se pudieron leer los eventos de pago (%s)", type(exc).__name__)
    return reputacion.paid_records(tasks, onchain, events)


def with_profile(row: dict) -> dict:
    """Agrega nombre, habilidades y bio si el dueño de la dirección los publicó (con sesión SEP-10)."""
    profile = store().profiles.get(row["address"])
    if not profile:
        return row
    return {**row, "nombre": profile.get("nombre"), "habilidades": profile.get("habilidades", []),
            "bio": profile.get("bio"), "identidad_verificada": True}


@app.get("/programadores")
async def programmers():
    return {"programmers": [with_profile(r) for r in reputacion.leaderboard(await released_records())]}


@app.get("/programadores/{address}")
async def programmer_profile(address: str):
    check_address(address, "address")
    return with_profile(reputacion.profile(address, await released_records()))


# ---------------------------------------------------------------------------
# Identidad (SEP-10) y perfil: aditivo, el flujo del dinero no la exige
# ---------------------------------------------------------------------------
def auth_keys() -> identidad.Keys:
    if len(os.environ.get("SESSION_SECRET", "").strip()) < 32:
        log.warning("Identidad no configurada: SESSION_SECRET debe tener al menos 32 caracteres")
        raise err(503, "AUTH_NOT_CONFIGURED", "La verificación de identidad no está configurada en el servidor")
    try:
        return identidad.load_keys(getattr(app.state.settings, "arbiter_secret", None))
    except identidad.AuthError as exc:
        raise err(exc.status, exc.code, exc.message) from None


def challenges() -> identidad.Challenges:
    if not hasattr(app.state, "challenges"):
        app.state.challenges = identidad.Challenges()
    return app.state.challenges


def passphrase() -> str:
    return getattr(app.state.settings, "network_passphrase", None) or "Test SDF Network ; September 2015"


def session_from(authorization: str | None) -> str:
    """Dirección de la sesión del header Authorization: Bearer; 401 SESSION_REQUIRED si no hay una válida."""
    token = identidad.bearer(authorization)
    if not token:
        raise err(401, "SESSION_REQUIRED", "Verifica tu identidad con tu wallet para continuar")
    try:
        return identidad.session_address(auth_keys(), token)
    except identidad.AuthError as exc:
        raise err(exc.status, exc.code, exc.message) from None


@app.get("/auth/challenge")
async def auth_challenge(address: str):
    """Reto SEP-10 para que la wallet de `address` lo firme. Un solo uso; caduca en 5 minutos."""
    check_address(address, "address")
    return challenges().issue(auth_keys(), address, passphrase())


class TokenIn(Strict):
    transaction: StrictStr = Field(min_length=1, max_length=20_000)


@app.post("/auth/token")
async def auth_token(body: TokenIn):
    """Verifica el reto firmado con los firmantes de la cuenta y devuelve una sesión de 12 h."""
    keys = auth_keys()
    try:
        address, expires = challenges().take(body.transaction, passphrase())
    except identidad.AuthError as exc:
        raise err(exc.status, exc.code, exc.message) from None
    lookup = getattr(app.state, "signers_lookup", identidad.account_signers)
    try:
        await run_in_threadpool(identidad.verify_signed_challenge, body.transaction, keys, address,
                                passphrase(), lookup)
    except identidad.ChainError as exc:
        challenges().restore(body.transaction, passphrase(), address, expires)
        raise err(502, "CHAIN_UNAVAILABLE", f"No se pudieron leer los firmantes de la cuenta ({exc})") from None
    except identidad.AuthError as exc:
        raise err(exc.status, exc.code, exc.message) from None
    return identidad.issue_session(keys, address)


Skill = Annotated[StrictStr, Field(min_length=1, max_length=30)]


class ProfileIn(Strict):
    address: StrictStr | None = None  # opcional: si llega, debe ser la de la sesión
    nombre: StrictStr | None = Field(default=None, max_length=60)
    habilidades: list[Skill] = Field(default=[], max_length=8)
    bio: StrictStr | None = Field(default=None, max_length=280)


@app.put("/perfil")
async def put_profile(body: ProfileIn, authorization: str | None = Header(default=None)):
    """Perfil público del dueño de la sesión. Nadie edita el perfil de otra dirección."""
    me = session_from(authorization)
    if body.address is not None and body.address != me:
        raise err(403, "NOT_PROFILE_OWNER", "Solo el dueño de la dirección puede editar su perfil")
    skills: list[str] = []
    for s in (x.strip() for x in body.habilidades):
        if s and s.lower() not in {k.lower() for k in skills}:
            skills.append(s)
    profile = {"nombre": (body.nombre or "").strip() or None, "habilidades": skills,
               "bio": (body.bio or "").strip() or None, "updated_at": int(time.time())}
    store().profiles[me] = profile
    store().save()
    return {"address": me, **{k: profile[k] for k in ("nombre", "habilidades", "bio")}}


# ---------------------------------------------------------------------------
# /evaluate
# ---------------------------------------------------------------------------
REASON_DEADLINE_PASSED = (
    "El código cumple los criterios acordados, pero el plazo del contrato venció antes de "
    "liberar el pago, así que no se pagó automáticamente. El cliente aún puede aprobarlo "
    "manualmente."
)
REASON_NO_TRUSTLINE = (
    "El pago no se liberó: la dirección del programador no tiene trustline de USDC. Cuando la "
    "active, el cliente puede aprobar el pago manualmente."
)
REASON_PAID_OTHERWISE = "La tarea ya se pagó por otra entrega o por aprobación manual."
REASON_NO_TIME_TO_RELEASE = (
    "El código cumple los criterios acordados, pero no queda plazo suficiente para liberar el "
    "pago de forma segura. El envío no se contó. El cliente aún puede aprobarlo manualmente."
)


def comparison_placeholder(spec: dict, why: str) -> list[str]:
    return [f"✗ Criterio {i}: no evaluado; {why}" for i in range(1, len(spec["criteria"]) + 1)]


@app.post("/evaluate")
async def evaluate(body: EvaluateIn, x_freelancer_token: str | None = Header(default=None)):
    task = get_task_or_404(body.task_id)
    if task.get("verification") == "execution":
        raise err(409, "EXECUTION_TASK", "Esta tarea se verifica ejecutando el código: usa POST /tasks/{id}/verificaciones")
    async with store().lock(body.task_id):
        # --- Guardias ----------------------------------------------------------
        if not task["freelancer_address"]:
            raise err(409, "CRITERIA_NOT_ACCEPTED", "Ningún programador ha aceptado los criterios")
        if (not token_ok(task["freelancer_token"], x_freelancer_token)
                or body.freelancer_address != task["freelancer_address"]):
            raise err(403, "INVALID_TOKEN", "Token de programador inválido para esta tarea")
        idx = resolve_milestone_index(task, body.milestone)
        target = hitos.target_for(task, idx)
        spec = target["spec"]

        try:
            video_url = normalize_video(body.video_url)
        except ValueError as exc:
            raise err(400, "INVALID_REQUEST", str(exc)) from exc

        ch = code_hash(body.code)
        cached = target["cache"].get(ch)
        if cached is not None:
            if cached["approved"] and cached["transaction_hash"] is None and cached.get("payment_retryable"):
                # Veredicto aprobado cuyo pago falló por red: se reintenta sin contar envío.
                onchain, now = await read_target_chain(task, idx)
                if onchain and onchain["status"] == "Funded":
                    if onchain["deadline"] - now >= RELEASE_BUDGET_SECS:
                        await try_payment(task, cached, milestone=idx)
                    else:
                        cached["reason"] = REASON_NO_TIME_TO_RELEASE
                        cached["payment_retryable"] = False
                else:
                    await settle_not_funded(task, cached, milestone=idx)
                store().save()
            return {**public(cached), "stage": "cache", "submissions_used": len(target["submissions"])}

        if len(target["submissions"]) >= MAX_SUBMISSIONS:
            raise err(429, "TOO_MANY_SUBMISSIONS", f"Ya se usaron los {MAX_SUBMISSIONS} envíos de esta tarea")

        onchain, now = await read_target_chain(task, idx)
        if not onchain or onchain["status"] != "Funded":
            raise err(409, "TASK_NOT_FUNDED", "La tarea no está depositada en el contrato")
        if (onchain["amount"] != target["amount"] or onchain["client"] != task["client_address"]
                or onchain["rules_hash"] != target["rules_hash"]):
            raise err(409, "TASK_MISMATCH", "El monto, el cliente o los criterios on-chain no coinciden")
        if idx is not None and onchain.get("freelancer") and onchain["freelancer"] != task["freelancer_address"]:
            raise err(409, "TASK_MISMATCH", "El proyecto on-chain está fijado a otro programador")
        if idx is not None and task.get("sequential") and idx > 0 and onchain.get("previous_status") != "Released":
            raise err(409, "PREVIOUS_MILESTONE_NOT_RELEASED",
                      "Debes cobrar el hito anterior antes de evaluar este hito")
        deadline = onchain["deadline"]
        if deadline - now < MIN_SECONDS_TO_EVALUATE:
            raise err(409, "DEADLINE_TOO_CLOSE",
                      f"Quedan menos de {MIN_SECONDS_TO_EVALUATE} s de plazo; ya no se puede evaluar")

        # --- Capas 1 y 2: higiene y determinista ---------------------------------
        det = analyze(body.code, spec["allowed_deps"])
        if not det.ok:
            stage, approved = "deterministic", False
            reason = det.reason
            security_flags = det.problems if det.security else []
            analysis = list(det.problems)
            comparison = comparison_placeholder(spec, "el código fue rechazado por la capa determinista")
        else:
            # --- Capa 3: Gemini ---------------------------------------------------
            async def time_ok() -> bool:
                left = await seconds_left(deadline)
                if left is None:
                    raise ClockUnavailable()
                return left >= GEMINI_ATTEMPT_BUDGET_SECS

            try:
                gv, _elapsed = await gemini.evaluate(app.state.gemini, app.state.settings.gemini_model,
                                                     spec, det.clean_code, time_ok)
            except gemini.OutOfTime:
                raise err(409, "DEADLINE_TOO_CLOSE",
                          "No queda plazo para reintentar el análisis; el envío no se contó") from None
            except ClockUnavailable:
                raise err(502, "CHAIN_UNAVAILABLE",
                          "No se pudo leer el reloj del contrato para reintentar el análisis; "
                          "el envío no se contó") from None
            except gemini.EngineUnavailable as exc:
                raise err(502, "ENGINE_UNAVAILABLE",
                          f"El motor de análisis no respondió; el envío no se contó ({exc})") from None

            # --- Capa 4: regla final del backend ----------------------------------
            stage = "llm"
            security_flags = list(gv.security_flags)
            comparison = list(gv.comparison)
            all_met = all(c.lstrip().startswith("✓") for c in comparison)
            approved = gv.approved and not security_flags and all_met
            reason = gv.reason
            if gv.approved and security_flags:
                reason = "Rechazado por seguridad: " + "; ".join(security_flags)
            elif gv.approved and not all_met:
                reason = "Rechazado: el motor marcó al menos un criterio como no cumplido. " + gv.reason
            analysis = list(gv.trace) + list(gv.logic) + comparison

        vh = verdict_hash(task_id=body.task_id, code_hash=ch, approved=approved, reason=reason,
                          stage=stage, comparison=comparison, security_flags=security_flags,
                          video_url=video_url)
        result = {
            "task_id": body.task_id,
            "approved": approved,
            "reason": reason,
            "transaction_hash": None,
            "stage": stage,
            "analysis": analysis,
            "comparison": comparison,
            "code_hash": ch,
            "verdict_hash": vh,
            "verdict_reason": reason,
            "security_flags": security_flags,
            "video_url": video_url,  # el mismo valor normalizado que entra al verdict_hash
            "payment_retryable": False,
        }
        if idx is not None:
            result["milestone"] = idx
        target["codes"][ch] = {"code": body.code, "video_url": video_url, "code_hash": ch,
                               "approved": approved}
        target["latest_code_hash"] = ch

        counted = True
        if approved:
            left = await seconds_left(deadline)
            if left is None:
                network_error(result)  # sin reloj: se reintenta con el mismo código
            elif left < RELEASE_BUDGET_SECS:
                result["reason"] = REASON_NO_TIME_TO_RELEASE
                counted = False
            else:
                # El veredicto queda en caché (y en disco) antes de firmar: si el proceso cae durante
                # el release, reenviar el mismo código reintenta el pago en vez de volver a evaluar.
                result["payment_retryable"] = True
                target["cache"][ch] = result
                store().save()
                await try_payment(task, result, milestone=idx)

        if counted:
            target["submissions"].append({"code_hash": ch, "stage": stage, "approved": approved,
                                          "at": int(time.time())})
        target["cache"][ch] = result
        store().save()
        return {**public(result), "submissions_used": len(target["submissions"])}


def public(result: dict) -> dict:
    hidden = {"verdict_reason", "payment_retryable"}
    return {k: v for k, v in result.items() if k not in hidden}


async def try_payment(task: dict, result: dict, milestone: int | None = None) -> None:
    """Paso 9: release (o release_milestone) al programador amarrado. Actualiza `result` en su lugar."""
    task_id = task["task_id"]
    freelancer = task["freelancer_address"]
    target = hitos.target_for(task, milestone)
    rel = target.get("release")
    if rel and rel.get("status") == "success" and rel.get("code_hash") == result["code_hash"]:
        result["transaction_hash"] = rel["transaction_hash"]
        result["payment_retryable"] = False
        return

    def on_signed(tx_hash: str) -> None:
        def save() -> None:
            target["release"] = {"status": "pending", "transaction_hash": tx_hash,
                                 "freelancer": freelancer, "code_hash": result["code_hash"],
                                 "verdict_hash": result["verdict_hash"]}
            store().save()
        anyio.from_thread.run_sync(save)

    try:
        if milestone is None:
            outcome = await run_in_threadpool(chain().release, task_id, freelancer,
                                              result["code_hash"], result["verdict_hash"], on_signed)
        else:
            outcome = await run_in_threadpool(chain().release_milestone, task_id, milestone, freelancer,
                                              result["code_hash"], result["verdict_hash"], on_signed)
    except ContractError as exc:
        if exc.code == ERR_DEADLINE_PASSED:
            result["reason"] = REASON_DEADLINE_PASSED
            result["payment_retryable"] = False
            return
        if exc.code == ERR_NOT_FUNDED:
            await settle_not_funded(task, result, milestone=milestone)
            return
        if await trustline_missing(freelancer):
            no_trustline(result)
            return
        result["reason"] = f"{result['verdict_reason']} El pago no se liberó (error del contrato #{exc.code})."
        result["payment_retryable"] = False
        return
    except StellarUnavailable:
        if await trustline_missing(freelancer):
            no_trustline(result)
            return
        network_error(result)
        return

    if outcome.status == "success":
        target["release"]["status"] = "success"
        result["transaction_hash"] = outcome.transaction_hash
        result["reason"] = result["verdict_reason"]
        result["payment_retryable"] = False
    else:
        await settle_not_funded(task, result, milestone=milestone)


async def settle_not_funded(task: dict, result: dict, milestone: int | None = None) -> None:
    """#6 o release sin confirmar: solo es éxito si el release guardado es de esta entrega y quedó SUCCESS.

    Que la tarea o hito esté Released para el programador no basta: pudo pagarlo otra entrega o el cliente
    con client_release, y entonces este veredicto no tiene transacción propia.
    """
    target = hitos.target_for(task, milestone)
    try:
        if milestone is None:
            onchain = await run_in_threadpool(chain().get_task, task["task_id"])
        else:
            project = await run_in_threadpool(chain().get_project, task["task_id"])
            ms = (project or {}).get("milestones") or []
            if project and milestone < len(ms):
                onchain = {**ms[milestone], "freelancer": project.get("freelancer")}
            else:
                onchain = None
    except (StellarUnavailable, ContractError):
        onchain = None
    rel = target.get("release")
    if onchain and onchain["status"] == "Released":
        own = (rel and rel.get("code_hash") == result["code_hash"]
               and onchain.get("freelancer") == task["freelancer_address"])
        confirmed = False
        if own:
            try:
                confirmed = await run_in_threadpool(chain().transaction_succeeded, rel["transaction_hash"])
            except StellarUnavailable:
                network_error(result)  # sin confirmar todavía: el reenvío lo vuelve a revisar
                return
        if own and confirmed:
            rel["status"] = "success"
            result["transaction_hash"] = rel["transaction_hash"]
            result["reason"] = result["verdict_reason"]
            result["payment_retryable"] = False
            return
        result["transaction_hash"] = None
        result["reason"] = f"{result['verdict_reason']} {REASON_PAID_OTHERWISE}"
        result["payment_retryable"] = False
        return
    state = onchain["status"] if onchain else "desconocido"
    if state == "Funded":
        # El contrato solo acepta release con timestamp < plazo: vencido, ya no hay reintento posible.
        left = await seconds_left(onchain["deadline"])
        if left is not None and left <= 0:
            result["reason"] = REASON_DEADLINE_PASSED
            result["payment_retryable"] = False
            return
    if state == "Funded" and await trustline_missing(task["freelancer_address"]):
        no_trustline(result)
        return
    result["reason"] = (f"{result['verdict_reason']} El pago no se liberó: la tarea on-chain está en "
                        f"estado {state}.")
    result["payment_retryable"] = state == "Funded"


async def trustline_missing(address: str) -> bool:
    """True solo si se pudo confirmar que falta la trustline (un error de red no cuenta)."""
    try:
        return not await run_in_threadpool(chain().has_usdc_trustline, address)
    except Exception:  # noqa: BLE001
        return False


def network_error(result: dict) -> None:
    """Fallo de red (RPC o reloj del ledger): el mismo código se puede reenviar sin contar envío."""
    result["reason"] = (f"{result['verdict_reason']} El pago no se pudo enviar por un problema de red; "
                        "reenvía el mismo código para reintentarlo (no cuenta como envío).")
    result["payment_retryable"] = True


def no_trustline(result: dict) -> None:
    """Falta la trustline: no es un fallo de red, así que no se marca como reintentable."""
    result["reason"] = f"{result['verdict_reason']} {REASON_NO_TRUSTLINE}"
    result["payment_retryable"] = False


# ---------------------------------------------------------------------------
# Propuestas privadas: vía adicional al enlace de invitación existente
# ---------------------------------------------------------------------------
class ProposalIn(Strict):
    task_id: StrictStr = Field(min_length=1, max_length=100)
    programador: StrictStr


def proposal_client(task_id: str, client_token: str | None, authorization: str | None) -> dict:
    me = session_from(authorization)
    task = get_task_or_404(task_id)
    if me != task["client_address"] or not token_ok(task["client_token"], client_token):
        raise err(403, "NOT_TASK_CLIENT", "Solo el cliente de esta tarea puede gestionar sus propuestas")
    return task


def proposal_for_recipient(proposal_id: str, authorization: str | None) -> dict:
    me = session_from(authorization)
    proposal = store().proposals.get(proposal_id)
    if proposal is None:
        raise err(404, "PROPOSAL_NOT_FOUND", "No existe esa propuesta")
    if proposal["programador"] != me:
        raise err(403, "NOT_PROPOSAL_RECIPIENT", "Esta propuesta está dirigida a otro programador")
    return proposal


def public_proposal(proposal: dict) -> dict:
    # Lista cerrada: nunca se publican tokens de cliente, invitación o programador.
    return {k: proposal[k] for k in ("id", "task_id", "programador", "estado", "created_at")}


@app.post("/propuestas")
async def create_proposal(body: ProposalIn, x_client_token: str | None = Header(default=None),
                          authorization: str | None = Header(default=None)):
    task = proposal_client(body.task_id, x_client_token, authorization)
    check_address(body.programador, "programador")
    if body.programador == task["client_address"]:
        raise err(400, "INVALID_REQUEST", "No puedes enviarte una propuesta a ti mismo")
    async with store().lock(f"propuestas:{body.task_id}"):
        async with store().lock(body.task_id):
            if task["freelancer_address"]:
                raise err(409, "TASK_TAKEN", "Esta tarea ya fue aceptada")
            if any(p["task_id"] == body.task_id and p["programador"] == body.programador
                   for p in store().proposals.values()):
                raise err(409, "PROPOSAL_EXISTS", "Ya enviaste esta tarea a ese programador")
            proposal = {"id": secrets.token_urlsafe(12), "task_id": body.task_id,
                        "programador": body.programador, "estado": "pendiente", "created_at": int(time.time())}
            store().proposals[proposal["id"]] = proposal
            store().save()
    return public_proposal(proposal)


@app.get("/tasks/{task_id}/propuestas")
async def task_proposals(task_id: str, x_client_token: str | None = Header(default=None),
                         authorization: str | None = Header(default=None)):
    proposal_client(task_id, x_client_token, authorization)
    return {"propuestas": [public_proposal(p) for p in reversed(list(store().proposals.values()))
                           if p["task_id"] == task_id]}


@app.get("/buzon")
async def inbox(authorization: str | None = Header(default=None)):
    me = session_from(authorization)
    own = [p for p in reversed(list(store().proposals.values())) if p["programador"] == me]
    tasks = [get_task_or_404(p["task_id"]) for p in own]
    # Como released_records: en paralelo (máximo ONCHAIN_CONCURRENCY) y sin volver a leer una tarea
    # que ya está en un estado terminal (Released o Refunded no cambian).
    cache = reputacion.onchain_cache(chain())
    limit = asyncio.Semaphore(ONCHAIN_CONCURRENCY)

    async def read(task_id: str) -> tuple[dict | None, str | None]:
        hit = cache.get(task_id)
        if hit and hit[1] is None:
            return hit[0], None
        async with limit:
            try:
                onchain, _ = await read_chain(task_id)
            except ApiError as exc:
                return None, exc.message
        cache[task_id] = reputacion.cache_entry(onchain, time.monotonic())
        return onchain, None

    reads = await asyncio.gather(*(read(t["task_id"]) for t in tasks))
    result = []
    for proposal, task, (onchain, chain_error) in zip(own, tasks, reads):
        result.append({**public_proposal(proposal), "tarea": {
            "description": task["spec"]["description"], "criteria": list(task["spec"]["criteria"]),
            "amount": task["amount"], "freelancer_address": task["freelancer_address"],
            "onchain": {"amount": onchain["amount"], "status": onchain["status"]} if onchain else None,
            "onchain_error": chain_error,
        }})
    return {"propuestas": result}


@app.post("/propuestas/{proposal_id}/aceptar")
async def accept_proposal(proposal_id: str, authorization: str | None = Header(default=None)):
    proposal = proposal_for_recipient(proposal_id, authorization)
    task_id = proposal["task_id"]
    async with store().lock(f"propuestas:{task_id}"):
        if proposal["estado"] == "rechazada":
            raise err(409, "PROPOSAL_REJECTED", "No se puede aceptar una propuesta rechazada")
        task = get_task_or_404(task_id)
        if task["freelancer_address"] == proposal["programador"]:
            # La tarea ya está amarrada al destinatario (por esta propuesta, por la invitación o en otro
            # navegador): se decide por el amarre, igual que /accept, y se devuelve el mismo token.
            if proposal["estado"] != "aceptada":
                proposal["estado"] = "aceptada"
                store().save()
            return {**public_proposal(proposal), "freelancer_token": task["freelancer_token"]}
        if task["freelancer_address"]:
            raise err(409, "TASK_TAKEN", "Esta tarea ya fue aceptada")
        # Misma función que atiende /accept: mantiene trustline, token, bloqueo y persistencia.
        # Su lock por tarea también protege frente a la aceptación por invitación.
        accepted = await accept(task_id, AcceptIn(freelancer_address=proposal["programador"],
                                                 invite_token=task["invite_token"]))
        proposal["estado"] = "aceptada"
        store().save()
        return {**public_proposal(proposal), **accepted}


@app.post("/propuestas/{proposal_id}/rechazar")
async def reject_proposal(proposal_id: str, authorization: str | None = Header(default=None)):
    proposal = proposal_for_recipient(proposal_id, authorization)
    async with store().lock(f"propuestas:{proposal['task_id']}"):
        async with store().lock(proposal["task_id"]):
            task = get_task_or_404(proposal["task_id"])
            if task["freelancer_address"]:
                raise err(409, "TASK_TAKEN", "Esta tarea ya fue aceptada")
            proposal["estado"] = "rechazada"
            store().save()
        return public_proposal(proposal)


# ---------------------------------------------------------------------------
# Verificación por ejecución (fase 3): rutas del trabajador y de las entregas.
# Detrás de VERIFIER_ENABLED; sin la variable responden 404.
# ---------------------------------------------------------------------------
from .ejecucion.rutas import router as verifier_router  # noqa: E402
from .ejecucion import rutas as exec_rutas  # noqa: E402

app.include_router(verifier_router)

# Funciones experimentales de Ship It (EXTRAS_ENABLED, apagada por defecto): backend/extras.py
from .extras import router as extras_router  # noqa: E402

app.include_router(extras_router)
