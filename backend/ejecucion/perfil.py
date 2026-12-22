"""Lo que cambia entre los perfiles: script (funciones de Python), api (app ASGI por HTTP) y web (sitio en un navegador)."""

from __future__ import annotations

from verifier.contract import ExecutionSpec, Interface, agreed_requirements

from . import suite as suite_mod
from . import web as web_mod


def is_web(spec: dict) -> bool:
    return spec.get("web") is not None


def is_api(spec: dict) -> bool:
    return suite_mod.is_api(spec)


def api_problem(interface: Interface, allowed_deps: list[str]) -> str | None:
    """Motivo por el que un acuerdo de API no es válido, o None. Una tarea de API expone una sola app."""
    if len(interface.symbols) != 1:
        return "Una API lleva exactamente una app ('asgi_app') en 'interface', sin funciones ni clases"
    try:
        agreed_requirements(allowed_deps)
    except ValueError as exc:
        return str(exc)
    return None


def execution_spec(spec: dict) -> dict:
    """Lo mínimo que necesita el verificador para ejecutar una entrega de la tarea."""
    if is_web(spec):
        built = ExecutionSpec(profile="web", web=spec["web"], allowed_dependencies=spec["allowed_deps"])
    else:
        built = ExecutionSpec(profile="api" if is_api(spec) else "script", interface=spec["interface"], allowed_dependencies=spec["allowed_deps"])
    return built.model_dump(mode="json", exclude_none=True)


def suite_module(suite: dict):
    return web_mod if suite.get("profile") == "web" else suite_mod


def public_plan(suite: dict | None) -> dict | None:
    if not suite:
        return None
    return suite_module(suite).public_plan(suite)
