# Copyright 2026 CLR Technologies Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0

"""Instruction sentences with reference translations. Glossary terms are split by group."""

from foames_ai_tasks.synth import Rng

# English term: (German term, German accusative phrase, German dative phrase, Spanish phrase, Spanish term)
TERMS = {
	"torque wrench": (
		"Drehmomentschlüssel",
		"den Drehmomentschlüssel",
		"dem Drehmomentschlüssel",
		"la llave dinamométrica",
		"llave dinamométrica",
	),
	"conveyor belt": (
		"Förderband",
		"das Förderband",
		"dem Förderband",
		"la cinta transportadora",
		"cinta transportadora",
	),
	"spindle": ("Spindel", "die Spindel", "der Spindel", "el husillo", "husillo"),
	"fixture": ("Vorrichtung", "die Vorrichtung", "der Vorrichtung", "el utillaje", "utillaje"),
	"gripper": ("Greifer", "den Greifer", "dem Greifer", "la pinza", "pinza"),
	"light curtain": (
		"Lichtvorhang",
		"den Lichtvorhang",
		"dem Lichtvorhang",
		"la cortina óptica",
		"cortina óptica",
	),
	"nozzle": ("Düse", "die Düse", "der Düse", "la boquilla", "boquilla"),
	"filter": ("Filter", "den Filter", "dem Filter", "el filtro", "filtro"),
	"seal": ("Dichtung", "die Dichtung", "der Dichtung", "la junta", "junta"),
	"emergency stop button": (
		"Not-Halt-Taster",
		"den Not-Halt-Taster",
		"dem Not-Halt-Taster",
		"el pulsador de parada de emergencia",
		"pulsador de parada de emergencia",
	),
}
# (English, German, Spanish) with {en}, {acc}, {dat}, {es}
TEMPLATES = [
	(
		"Check the {en} before starting the shift.",
		"Prüfen Sie {acc} vor Schichtbeginn.",
		"Compruebe {es} antes de empezar el turno.",
	),
	(
		"Clean the {en} with a dry cloth.",
		"Reinigen Sie {acc} mit einem trockenen Tuch.",
		"Limpie {es} con un paño seco.",
	),
	(
		"Replace the {en} when damage is visible.",
		"Ersetzen Sie {acc}, wenn Schäden sichtbar sind.",
		"Sustituya {es} cuando haya daños visibles.",
	),
	(
		"Do not touch the {en} while the machine is running.",
		"Berühren Sie {acc} nicht, während die Maschine läuft.",
		"No toque {es} mientras la máquina esté en marcha.",
	),
	(
		"Use the {en} only after training.",
		"Verwenden Sie {acc} nur nach einer Einweisung.",
		"Utilice {es} solo después de recibir formación.",
	),
	(
		"Lock out the machine before you remove the {en}.",
		"Sichern Sie die Maschine gegen Wiedereinschalten, bevor Sie {acc} ausbauen.",
		"Bloquee la máquina antes de desmontar {es}.",
	),
	(
		"Wear gloves when you work with the {en}.",
		"Tragen Sie Handschuhe bei Arbeiten mit {dat}.",
		"Use guantes cuando trabaje con {es}.",
	),
	(
		"Inspect the {en} for wear every week.",
		"Prüfen Sie {acc} jede Woche auf Verschleiß.",
		"Inspeccione {es} cada semana para detectar desgaste.",
	),
	(
		"Keep the {en} free of dust and oil.",
		"Halten Sie {acc} frei von Staub und Öl.",
		"Mantenga {es} libre de polvo y aceite.",
	),
]


def generate(seed, ctx):
	rng = Rng(seed)
	terms = sorted(TERMS)
	rng.shuffle(terms)
	dev_terms = set(terms[:4])
	rows = []
	counts = {"dev": 0, "test": 0}
	for term in sorted(TERMS):
		de_term, acc, dat, es_phrase, es_term = TERMS[term]
		split = "dev" if term in dev_terms else "test"
		for en_t, de_t, es_t in TEMPLATES:
			en = en_t.format(en=term)
			for lang, ref, target_term in (
				("de", de_t.format(acc=acc, dat=dat), de_term),
				("es", es_t.format(es=es_phrase), es_term),
			):
				counts[split] += 1
				rows.append(
					{
						"id": f"mt-{split}-{counts[split]:03d}",
						"split": split,
						"group": term,
						"input": {
							"text": en,
							"source_language": "en",
							"target_language": lang,
							"glossary": {term: target_term},
						},
						"reference": {"translation": ref, "terms": [target_term]},
					}
				)
	return rows
