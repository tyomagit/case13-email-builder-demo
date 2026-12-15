#!/usr/bin/env sh
# Пересборка SVG/PNG из исходников диаграмм (запуск из корня репозитория).
# Нужно: Java + plantuml.jar (проверено с PlantUML 1.2022.7, встроенная библиотека C4), Graphviz (dot), rsvg-convert.
# PLANTUML=/путь/к/plantuml.jar sh docs/diagrams/build.sh
set -e
PLANTUML=${PLANTUML:-plantuml.jar}
cd docs/diagrams
for f in c4-1-context-prototype c4-2-container-prototype c4-2b-container-target c4-3-component-api erd-sqlite-prototype uml-usecase uml-sequence-run; do
  java -Djava.awt.headless=true -jar "$PLANTUML" -charset UTF-8 -tsvg -o ../images "$f.puml"
  java -Djava.awt.headless=true -jar "$PLANTUML" -charset UTF-8 -tpng -o ../images "$f.puml"
done
dot -Tsvg dfd-level1.dot -o ../images/dfd-level1.svg
dot -Tpng -Gdpi=150 dfd-level1.dot -o ../images/dfd-level1.png
echo "BPMN: экспортируйте bpmn-main-process.bpmn из bpmn.io/Camunda Modeler или см. tools/render_bpmn.py"
