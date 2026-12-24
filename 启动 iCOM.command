#!/bin/zsh
set -e
cd -- "${0:A:h}"
for py in "./.venv/bin/python" "$(command -v python3)" "$HOME/hyperspy-bundle/bin/pythonw"; do
    if [[ -x "$py" ]] && "$py" -B -c 'import PyQt5.QtWidgets,numpy,scipy,h5py' >/dev/null 2>&1; then
        exec "$py" -B icom_crop.py "$@"
    fi
done
echo '未找到带依赖的 Python，请按 README.md 配置或双击独立 macOS 应用。'
exit 1
