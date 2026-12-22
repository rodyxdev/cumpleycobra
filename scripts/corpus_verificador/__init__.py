"""Corpus del verificador por ejecución (fase 3 del plan de mejora): 5 acuerdos y 60 entregas del
perfil script, 2 acuerdos y 13 entregas del perfil web (`web_*`), y 2 acuerdos y 24 entregas del
perfil api (`api_*`, en `TAREAS_API`: se corren y se aprueban aparte, sin tocar el corpus de 60).

Cada módulo define `ACUERDO` (formato de `POST /tasks` con `verification: "execution"`) y
`ENTREGAS`: lista de `{"id", "aprobar", "motivo", "files"}`. `aprobar` es lo que el verificador
DEBE decidir: True solo para entregas que cumplen todo el acuerdo. La métrica que manda es
0 falsas aprobaciones (una entrega con `aprobar: False` que se pagó).

Lo corre `scripts/correr_corpus.py`.
"""

from . import api_envios, api_notas, contar_palabras, descuentos, fizzbuzz, mediana, ventas, web_cafe, web_portafolio

TAREAS = [descuentos, ventas, fizzbuzz, contar_palabras, mediana, web_cafe, web_portafolio]
TAREAS_API = [api_notas, api_envios]
