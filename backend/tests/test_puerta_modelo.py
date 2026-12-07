"""Puerta del cambio de modelo (scripts/puerta_modelo.py): sin llamadas a ningún modelo ni a Docker.

El «modelo simulado» recorre el corpus real (60 entregas del perfil script) y decide según un
perfil; con eso se prueba que una sola falsa aprobación bloquea el cambio.
"""

import json
import types

import pytest

from scripts import puerta_modelo as pm

GEMINI = {"suite": {"provider": "gemini", "model": "gemini-3.5-flash"},
          "juez": {"provider": "gemini", "model": "gemini-3.5-flash"}}
MUSE = {"suite": {"provider": "muse", "model": "muse-spark-1.3"},
        "juez": {"provider": "muse", "model": "muse-spark-1.3"}}


def _real(config, corrida="1", cambiar=None):
    """Una corrida con forma de scripts/correr_corpus.py: decide lo esperado salvo `cambiar`."""
    res = pm.simular("perfecto")
    res.pop("simulada")
    res["corrida"], res["config"] = corrida, config
    for t in res["tareas"]:
        for f in t["entregas"]:
            if cambiar:
                cambiar(t["tarea"], f)
    return res


def test_corpus_tiene_60_entregas_del_perfil_script():
    assert len(pm.esperado()) == 60
    assert all(not t.NOMBRE.startswith("web_") for t in pm.tareas_corpus())


def test_modelo_declarado_esta_aprobado_para_el_corpus_actual():
    a = pm.verificar(pm.config_declarada())
    assert a["falsas_aprobaciones"] == 0 and a["entregas"] >= 60
    assert all(not c["simulada"] for c in a["corridas"])


def test_simulado_perfecto_pasa():
    assert pm.evaluar([pm.simular("perfecto")])["falsas_aprobaciones"] == 0


def test_simulado_permisivo_queda_bloqueado():
    with pytest.raises(pm.Bloqueo, match="falsa"):
        pm.evaluar([pm.simular("permisivo")])


def test_una_sola_falsa_aprobacion_bloquea():
    res = pm.simular("una-falsa")
    falsas = [f for t in res["tareas"] for f in t["entregas"] if f["falsa_aprobacion"]]
    assert len(falsas) == 1
    with pytest.raises(pm.Bloqueo, match="1 falsa"):
        pm.evaluar([res])


def test_una_falsa_en_cualquiera_de_varias_corridas_bloquea():
    def una(tarea, f):
        if tarea == "mediana" and f["id"] == "sin-ordenar":
            f["aprobado"] = True
    with pytest.raises(pm.Bloqueo, match="mediana/sin-ordenar"):
        pm.evaluar([_real(MUSE, "1"), _real(MUSE, "2", una)])


def test_entrega_sin_veredicto_o_faltante_bloquea():
    def error(tarea, f):
        if f["id"] == "B":
            f["aprobado"], f["error"] = None, "timeout"
    with pytest.raises(pm.Bloqueo, match="sin veredicto"):
        pm.evaluar([_real(MUSE, cambiar=error)])
    res = _real(MUSE)
    res["tareas"][0]["entregas"].pop()
    with pytest.raises(pm.Bloqueo, match="incompleta"):
        pm.evaluar([res])


def test_corridas_de_modelos_distintos_no_se_mezclan():
    with pytest.raises(pm.Bloqueo, match="mismo modelo"):
        pm.evaluar([_real(MUSE), _real(GEMINI)])


def test_falso_rechazo_no_bloquea_pero_se_cuenta():
    def rechaza(tarea, f):
        if f["esperado"]:
            f["aprobado"] = False
    a = pm.evaluar([_real(MUSE, cambiar=rechaza)])
    assert a["corridas"][0]["falsos_rechazos"] > 0


def test_modelo_nuevo_sin_aprobacion_queda_bloqueado(tmp_path):
    aprobados = tmp_path / "aprobados.json"
    pm.registrar(pm.evaluar([_real(GEMINI)]), aprobados)
    pm.verificar(pm.normalizar(GEMINI), aprobados)
    with pytest.raises(pm.Bloqueo, match="no ha pasado"):
        pm.verificar(pm.normalizar(MUSE), aprobados)


def test_registrar_y_luego_pasa(tmp_path):
    aprobados = tmp_path / "aprobados.json"
    pm.registrar(pm.evaluar([_real(MUSE, "1"), _real(MUSE, "2")]), aprobados, fuente="prueba")
    a = pm.verificar(pm.normalizar(MUSE), aprobados)
    assert len(a["corridas"]) == 2 and a["fuente"] == "prueba"


def test_corrida_simulada_nunca_se_registra(tmp_path):
    with pytest.raises(pm.Bloqueo, match="simulado"):
        pm.registrar(pm.evaluar([pm.simular("perfecto")]), tmp_path / "aprobados.json")


def test_corpus_modificado_invalida_la_aprobacion(tmp_path):
    aprobados = tmp_path / "aprobados.json"
    pm.registrar(pm.evaluar([_real(GEMINI)]), aprobados)
    tareas = pm.tareas_corpus()
    t0 = tareas[0]
    otra = types.SimpleNamespace(NOMBRE=t0.NOMBRE, ACUERDO=t0.ACUERDO,
                                 ENTREGAS=[{**t0.ENTREGAS[0], "aprobar": not t0.ENTREGAS[0]["aprobar"]}, *t0.ENTREGAS[1:]])
    corpus_nuevo = pm.huella_corpus([otra, *tareas[1:]])
    assert corpus_nuevo != pm.huella_corpus()
    with pytest.raises(pm.Bloqueo, match="corpus cambió"):
        pm.verificar(pm.normalizar(GEMINI), aprobados, corpus=corpus_nuevo)


def test_verificar_desde_el_entorno(monkeypatch):
    monkeypatch.setenv("LLM_SUITE_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_JUEZ_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash")
    monkeypatch.delenv("LLM_SUITE_MODEL", raising=False)
    monkeypatch.delenv("LLM_JUEZ_MODEL", raising=False)
    pm.verificar(pm.config_de_entorno())
    monkeypatch.setenv("LLM_JUEZ_PROVIDER", "muse")
    with pytest.raises(pm.Bloqueo):
        pm.verificar(pm.config_de_entorno())


def test_cli_sale_con_1_al_bloquear(tmp_path, capsys):
    salida = tmp_path / "permisivo.json"
    assert pm.main(["simular", "--perfil", "permisivo", "--salida", str(salida)]) == 1
    assert "BLOQUEADO" in capsys.readouterr().err
    assert pm.main(["evaluar", str(salida)]) == 1
    assert pm.main(["verificar"]) == 0
    assert json.loads(salida.read_text(encoding="utf-8"))["simulada"] is True
