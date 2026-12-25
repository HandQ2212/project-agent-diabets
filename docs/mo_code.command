#!/bin/zsh
# Mở VS Code với sẵn các file cần trình bày, mỗi file đứng đúng dòng. Bấm đúp trong Finder, hoặc: zsh docs/mo_code.command
cd "${0:A:h}/.." || exit 1
code="/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"
"$code" -n Project_Diabetes.code-workspace -g \
  backend/app/main.py:582 \
  backend/app/agents.py:83 \
  backend/app/planner.py:43 \
  backend/app/prediction.py:127 \
  backend/app/rag.py:189 \
  backend/app/knowledge_graph.py:168 \
  backend/app/number_guard.py:246 \
  backend/app/nhanes15.py:34 \
  ml/train_nhanes_v2.py:114 \
  ml/rl.py:22
