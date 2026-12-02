# Contribuindo

O BatchFX é uma Alpha em preparação para distribuição pública por 4bi04el. Não há equipe nem prazo de resposta prometido. Antes de propor uma mudança, leia [arquitetura](docs/ARCHITECTURE.md), [limitações](docs/LIMITATIONS.md) e [segurança](SECURITY.md).

## Preparar ambiente

Use Python 3.12 no sistema homologado Linux Mint 22.3 x86_64. A partir da raiz:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
```

Com o ambiente virtual ativado (ou seu executável Python explícito), para testes de interface, use Qt offscreen e isole a configuração do usuário:

```bash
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

## Como contribuir

Mantenha mudanças pequenas e compatíveis com os fluxos existentes. Separe interface (`batchfx/ui.py`), arquivos (`files.py`), presets (`presets.py`, `presets_a.py`) e processamento (`processing.py`). Reutilize validações de recursos (`resources.py`) e evite alterar fórmulas ou padrões sem descrever o impacto. Use imagens sintéticas; nunca inclua imagem pessoal, exportação de usuário, preset particular, credencial ou dado de cliente.

Adicione testes significativos para comportamento novo ou corrigido, sem depender de arquivos particulares. Documente mudanças de uso, limites e validação real. Faça commits pequenos com mensagens que expliquem o comportamento. Não há CI configurada; rode localmente os checks pertinentes e informe exatamente o resultado.

Para bugs, descreva versão/ambiente, passos mínimos, resultado esperado/observado e logs reduzidos a dados seguros. Para propostas, explique o caso de uso, alternativas e impacto em compatibilidade/recursos. Não anexe dados privados. Problemas de segurança devem seguir a [política de segurança](SECURITY.md), não ser publicados como bug comum.
