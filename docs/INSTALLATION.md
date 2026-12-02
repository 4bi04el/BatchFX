# Instalação

## Requisitos confirmados

Python mínimo efetivo 3.12; intervalo teórico das dependências `>=3.12,<3.16`. A validação disponível é Python 3.12.3 em Linux Mint 22.3 x86_64. Windows/macOS e as outras versões não foram homologados. Instalação de pacotes pode precisar de internet; depois, o aplicativo funciona localmente sem serviço remoto.

Runtime fixado em `requirements.txt`: Pillow 13.0.0, NumPy 2.5.5, opencv-python-headless 5.1.0.95 e PySide6-Essentials 6.12.1; Shiboken6 6.12.1 é transitivo. Desenvolvimento acrescenta pytest 9.2.0.

## Instalar e executar

Na raiz do checkout local:

```bash
python3.12 --version
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
./iniciar.sh
```

`iniciar.sh` exige `.venv/bin/python`, calcula a raiz pelo próprio caminho e chama `main.py`; não requer diretório de trabalho específico. Alternativamente, com ambiente ativado: `python main.py`.

## Desenvolvimento e testes

Ative o ambiente virtual ou use seu executável Python explicitamente. A subshell isola variáveis do terminal e limpa apenas o temporário criado.

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
(
  set -e

  TEST_XDG=$(mktemp -d)
  trap 'rm -rf -- "$TEST_XDG"' EXIT

  export XDG_CONFIG_HOME="$TEST_XDG/config"
  export XDG_CACHE_HOME="$TEST_XDG/cache"
  export XDG_DATA_HOME="$TEST_XDG/data"
  export XDG_STATE_HOME="$TEST_XDG/state"
  export PYTHONDONTWRITEBYTECODE=1
  export QT_QPA_PLATFORM=offscreen

  python -m pytest -p no:cacheprovider -q
)
```

Qt pode precisar de uma plataforma gráfica disponível. Em ambiente sem display, `QT_QPA_PLATFORM=offscreen` permite testes e smoke tests, mas não valida aparência visual.

## Presets e remoção

Presets ficam em `$XDG_CONFIG_HOME/BatchFX/` quando XDG config absoluto está configurado; caso contrário em `~/.config/BatchFX/`. Para remover, feche o aplicativo, remova `.venv` e o checkout local conforme seu gerenciador de arquivos. Apague a pasta de presets somente se desejar removê-los permanentemente; ela não é parte necessária do checkout. Não inclua presets pessoais em relatórios públicos.

Não há URL de clone enquanto o repositório não for publicado. Não use sudo para instalar dependências Python.

## Solução de problemas

| Situação | Conferência |
|---|---|
| Ambiente virtual ausente | Crie `.venv` na raiz com o comando acima; o launcher exige `.venv/bin/python`. |
| Dependências não instaladas | Ative `.venv`, instale os requisitos e execute `python -m pip check`. |
| Python incompatível | Confira `python --version`; o conjunto exige no mínimo 3.12, com 3.12.3 homologado. |
| Plataforma gráfica indisponível | Execute a interface em uma sessão gráfica disponível. Qt offscreen serve aos testes sem display e não valida a aparência da janela. |
