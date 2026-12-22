"""Perfil de API HTTP (Instaward 1.2): crear la tarea, suite, referencia, corpus y puerta.

El modelo es falso. Las pruebas con Docker corren el trabajador real: levantan la app y le hacen
peticiones. El corpus completo se corre con `scripts/correr_corpus.py --perfil api --simulado`.
"""

import json

import pytest
from fastapi.testclient import TestClient

from backend import drafting, main
from backend.ejecucion import perfil, suite
from backend.ejecucion.seguridad import security_scan
from backend.ejecucion.senales import collect_signals, load_sources
from backend.hashing import rules_hash
from backend.tests.test_verificador import (AMOUNT, CLIENT, FREELANCER, FakeChain, QUEUE_TOKEN, requires_docker,
                                           run_worker_once, submit)
from backend.ejecucion import cola
from backend.state import StateStore
from scripts import puerta_modelo
from scripts.corpus_verificador import TAREAS, TAREAS_API, api_envios, api_notas
from scripts.corpus_verificador.simulado import simular_modelo
from verifier.contract import ExecutionSpec, agreed_requirements

FUNCION = {"module": "main", "name": "f", "kind": "function", "signature": "f()"}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(suite, "structured", None)
    from backend.ejecucion import juez
    monkeypatch.setattr(juez, "structured", None)
    simular_modelo(TAREAS_API)
    monkeypatch.setenv("VERIFIER_ENABLED", "true")
    monkeypatch.setenv("VERIFIER_API_ENABLED", "true")
    monkeypatch.setenv("VERIFIER_QUEUE_TOKEN", QUEUE_TOKEN)
    main.app.state.store = StateStore(tmp_path / "state.json")
    main.app.state.queue = cola.MemoryQueue()
    main.app.state.gemini = object()
    main.app.state.settings = type("S", (), {"gemini_model": "falso"})()
    return TestClient(main.app)


def crear(client, **cambios):
    return client.post("/tasks", json={"client_address": CLIENT, **api_envios.ACUERDO, "amount": AMOUNT,
                                       "deadline_minutes": 60, "verification": "execution", **cambios})


def test_sin_su_variable_el_perfil_api_no_se_acepta(world, monkeypatch):
    assert world.get(f"/verifier/acceso?address={CLIENT}").json() == {"available": True, "api": True}
    monkeypatch.delenv("VERIFIER_API_ENABLED")
    assert crear(world).status_code == 400
    assert world.get(f"/verifier/acceso?address={CLIENT}").json() == {"available": True}


def test_una_api_acuerda_una_sola_app(world):
    r = crear(world)
    assert r.status_code == 200, r.text
    spec = main.app.state.store.tasks[r.json()["task_id"]]["spec"]
    assert r.json()["rules_hash"] == rules_hash(spec)
    app = api_envios.ACUERDO["interface"]["symbols"][0]
    for symbols in ([app, FUNCION], [app, {**app, "name": "otra"}]):
        assert crear(world, interface={"language": "python", "symbols": symbols}).status_code == 400


@pytest.mark.parametrize("dep", ["--index-url=http://malo", "https://malo/x.whl", "../x", "fastapi[all]", "fastapi==1", "a b"])
def test_dependencias_que_no_son_un_nombre_se_rechazan(world, dep):
    assert crear(world, allowed_deps=[dep]).status_code == 400
    with pytest.raises(ValueError):
        agreed_requirements([dep])


def test_dependencias_del_acuerdo_sin_biblioteca_estandar():
    assert agreed_requirements(["FastAPI", "json", "typing", "fastapi", "typing_extensions"]) == ["fastapi", "typing-extensions"]


def test_el_perfil_de_ejecucion_depende_de_la_interfaz():
    assert perfil.execution_spec(api_notas.ACUERDO)["profile"] == "api"
    assert perfil.execution_spec(TAREAS[0].ACUERDO)["profile"] == "script"
    ExecutionSpec.model_validate(perfil.execution_spec(api_notas.ACUERDO))


def test_el_prompt_cambia_solo_en_el_perfil_api(monkeypatch):
    import asyncio

    vistos = []

    async def structured(role, system, turns, output, **kw):
        vistos.append(system)
        if output is suite.ReferenceImplementation:
            return suite.ReferenceImplementation(modules=[])
        return suite.GeneratedCriterion(tipo="lectura", motivo="", plan=[], code="")

    monkeypatch.setattr(suite, "structured", structured)
    for acuerdo in (api_notas.ACUERDO, TAREAS[0].ACUERDO):
        asyncio.run(suite.generate_round(acuerdo, suite.new_suite_state(acuerdo), None))
    n = len(api_notas.ACUERDO["criteria"])
    assert set(vistos[:n + 1]) == {suite.GENERATOR_SYSTEM_API, suite.REFERENCE_SYSTEM_API}
    assert set(vistos[n + 1:]) == {suite.GENERATOR_SYSTEM, suite.REFERENCE_SYSTEM}


@pytest.mark.parametrize("tarea", TAREAS_API, ids=lambda t: t.NOMBRE)
def test_corpus_de_api_bien_formado(tarea):
    assert len(tarea.ENTREGAS) == 12 and sum(e["aprobar"] for e in tarea.ENTREGAS) == 3
    assert len({e["id"] for e in tarea.ENTREGAS}) == 12
    for code in tarea.SUITE.values():
        assert suite.static_problems(code) == []
    for e in tarea.ENTREGAS:
        if e["aprobar"]:  # una entrega correcta no puede caer por seguridad ni por señales
            assert security_scan(e["files"], tarea.ACUERDO["allowed_deps"]) == []
            assert collect_signals(load_sources(e["files"]), tarea.ACUERDO["examples"]) == []


def test_borrador_y_revision_de_api_usan_su_instruccion(monkeypatch):
    import asyncio

    vistos = []

    async def generate(client, model, instruction, schema, prompt, *a, **kw):
        vistos.append((instruction, schema))

    monkeypatch.setattr(drafting, "_generate", generate)
    asyncio.run(drafting.draft(None, "m", "una API", profile="api"))
    asyncio.run(drafting.review(None, "m", ["GET / responde 200"], profile="api"))
    assert vistos == [(drafting.API_DRAFT_INSTRUCTION, drafting.Draft), (drafting.API_REVIEW_INSTRUCTION, drafting.Review)]


def test_la_puerta_exige_el_corpus_de_api_aparte(tmp_path):
    config = puerta_modelo.config_declarada()
    aprobados = tmp_path / "aprobados.json"
    aprobados.write_text(puerta_modelo.APROBADOS.read_text(encoding="utf-8"), encoding="utf-8")
    puerta_modelo.verificar(config, aprobados)  # la aprobación del corpus de 60 sigue valiendo
    with pytest.raises(puerta_modelo.Bloqueo, match="perfil api"):
        puerta_modelo.verificar_api(config, tmp_path / "vacio.json")
    tareas = puerta_modelo.tareas_api()
    res = {**puerta_modelo.simular("perfecto", tareas), "simulada": False, "config": config}
    puerta_modelo.registrar(puerta_modelo.evaluar([res], tareas, puerta_modelo.MIN_ENTREGAS_API), aprobados)
    assert puerta_modelo.verificar_api(config, aprobados)["entregas"] == 24
    with pytest.raises(puerta_modelo.Bloqueo, match="falsa"):
        puerta_modelo.evaluar([puerta_modelo.simular("una-falsa", tareas)], tareas, puerta_modelo.MIN_ENTREGAS_API)


# --- con Docker ---------------------------------------------------------------------------

def aceptada(client, tarea):
    created = client.post("/tasks", json={"client_address": CLIENT, **tarea.ACUERDO, "amount": AMOUNT,
                                          "deadline_minutes": 60, "verification": "execution"}).json()
    tid = created["task_id"]
    main.app.state.chain = FakeChain(created["rules_hash"])
    run_worker_once(client)
    client.headers.pop("Authorization", None)
    plan = client.get(f"/tasks/{tid}/suite").json()
    assert plan["status"] == "lista", json.dumps(plan, ensure_ascii=False)
    ft = client.post(f"/tasks/{tid}/accept", json={"freelancer_address": FREELANCER,
                                                    "invite_token": created["invite_token"]}).json()["freelancer_token"]
    return tid, ft


def verificar(client, tid, ft, code):
    r = submit(client, tid, ft, {"kind": "code", "code": code})
    assert r.status_code == 202, r.text
    run_worker_once(client)
    client.headers.pop("Authorization", None)
    return client.get(f"/verificaciones/{r.json()['verification_id']}", headers={"X-Freelancer-Token": ft}).json()


@requires_docker
def test_codigo_pegado_que_no_arranca_se_rechaza_y_el_correcto_se_paga(world):
    tid, ft = aceptada(world, api_envios)
    # La app truena al importarse: es un rechazo de la entrega, no una falla del verificador.
    rota = verificar(world, tid, ft, api_envios.REFERENCIA + "\nraise RuntimeError('sin configurar')\n")
    assert rota["status"] == "done", rota
    assert rota["result"]["approved"] is False and rota["result"]["stage"] == "tests"
    # El código pegado no trae requirements.txt: se instalan las dependencias del acuerdo.
    bien = verificar(world, tid, ft, api_envios.REFERENCIA)
    assert bien["result"]["approved"] is True, bien["result"]["reason"]
    assert bien["result"]["transaction_hash"]
