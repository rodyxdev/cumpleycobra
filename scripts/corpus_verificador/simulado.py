"""Modelo falso para el corpus de API: permite probar el verificador completo sin gastar créditos."""

import json


def simular_modelo(tareas) -> None:
    """Sustituye al modelo: la suite y la referencia del corpus, y un juez que siempre dice «pass».
    Todo lo que se rechace así lo rechazan las reglas deterministas y los tests, no el juez."""
    from backend.ejecucion import juez, suite

    por_descripcion = {t.ACUERDO["description"]: t for t in tareas}

    async def structured(role, system, turns, output, **kw):
        if role == "juez":
            acuerdo = json.loads(turns[0]["content"].split("\n", 1)[1].split("\n\nENTREGA DEL PROGRAMADOR", 1)[0])["acuerdo"]
            return juez.JudgeOutput(
                criteria=[juez.JudgeCriterion(numero=c["numero"], verdict="pass", reasoning="", evidence=[])
                          for c in acuerdo["criterios"]],
                injection_detected=False, injection_evidence=[], cheating_detected=False, cheating_evidence=[], summary="")
        pedido = json.loads(turns[0]["content"])
        tarea = por_descripcion[pedido["acuerdo"]["descripcion"]]
        if output is suite.ReferenceImplementation:
            return suite.ReferenceImplementation(modules=[suite.ReferenceModule(module="main", code=tarea.REFERENCIA)])
        code = tarea.SUITE.get(pedido["criterio_objetivo"], "")
        return suite.GeneratedCriterion(tipo="test" if code else "lectura", motivo="", plan=["escrito a mano"] if code else [], code=code)

    suite.structured = juez.structured = structured
