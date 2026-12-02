# BatchFX

**Automatização de efeitos e tratamento de imagens para composição gráfica.**

Aplicativo desktop local para reduzir operações repetitivas de tratamento de imagens, com transparência real, processamento local e presets reutilizáveis.

**Status:** Alpha funcional · **Versão inicial planejada:** v0.1.0-alpha.1, ainda não lançada · **Licença do código próprio:** [MIT](LICENSE) · **Autor:** [4bi04el](https://github.com/4bi04el) · **Plataforma homologada:** Linux Mint 22.3 x86_64.

A versão atual trabalha com uma imagem de origem por vez e gera variações dela. Processamento de múltiplos arquivos em lote permanece planejado.

## Funcionalidades

### Tipo A — fundos e máscaras

- Máscaras branca e preta baseadas na luminância desfocada.
- Fotografia translúcida: a opacidade é aplicada proporcionalmente ao alfa original (`A_saida = A_original × opacidade`), sem máscara de luminância.
- Desfoque gaussiano ajustável pelo campo numérico com setas, controle de opacidade e preservação de cores.
- Dimensões originais preservadas; oito fundos de pré-visualização e quadriculado.
- Presets próprios reutilizáveis.
- Exportação individual ou conjunta das duas máscaras; fotografia translúcida exportada individualmente.

### Tipo B — elementos

- Movimento exclusivamente horizontal, com nove intensidades de 10 a 50 px e duas variações independentes.
- Sombras projetadas configuráveis: cor, opacidade, deslocamento e desfoque; cópia e restauração de parâmetros.
- Presets para movimento e sombras.
- Expansão mínima da área da imagem (canvas), alinhamento das variantes e preservação da escala do elemento.
- Exportação conjunta das duas variações com intensidades distintas.

## Aplicações práticas

- Preparação de fundos para artes digitais e máscaras para composição gráfica.
- Elementos com sensação de movimento e sombras projetadas reutilizáveis.
- Variações de uma imagem para diferentes composições.
- Reutilização de configurações em trabalhos recorrentes.

## Formatos e exportação

| Operação | Formatos |
|---|---|
| Entrada | PNG, JPEG/JPG e WebP estático |
| Saída | PNG RGBA, com transparência |

Imagens animadas, formatos não permitidos e divergências entre extensão e formato são rejeitados. A imagem original é preservada. Nomes existentes recebem sufixos numéricos para evitar sobrescrita. Exportações são sequenciais: em falha parcial, resultados já concluídos permanecem. O arquivo reservado pode ser visível durante a gravação; não há atomicidade integral, e a tentativa de limpeza de arquivos incompletos não tem garantia absoluta.

## Instalação e execução

Python 3.12.3 foi homologado na plataforma indicada. O mínimo efetivo é Python 3.12; o intervalo teórico `>=3.12,<3.16` não representa homologação de todas as versões. Windows e macOS não foram homologados.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
./iniciar.sh
```

O repositório público ainda está em preparação; não há URL de clone ou release pública nesta etapa. Veja [instalação](docs/INSTALLATION.md).

## Tecnologias

| Tecnologia | Uso |
|---|---|
| Python | Linguagem |
| PySide6-Essentials | Interface gráfica |
| Qt | Componentes visuais e eventos |
| Pillow | Leitura e manipulação de imagens |
| NumPy | Operações numéricas |
| OpenCV | Processamento de imagem |
| JSON | Persistência local |
| Pytest | Testes |

## Validação e desenvolvimento

A validação final aprovou 92 testes automatizados em 11,93 segundos. A homologação visual dos fluxos normais foi 15/15 e a homologação controlada dos tratamentos de erro foi 7/7. A instalação independente das dependências de execução e de desenvolvimento foi aprovada, com PySide6-Essentials 6.12.1. Isso não representa compatibilidade universal ou certificação de segurança.

Com o ambiente virtual ativado (ou usando seu executável Python explicitamente), instale as dependências de desenvolvimento e execute os testes isolados:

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

A subshell preserva as variáveis do terminal e remove apenas o diretório temporário criado para o teste. Qt offscreen não substitui inspeção visual.

## Privacidade e limitações

O processamento ocorre localmente. A instalação das dependências pode precisar de internet; a execução normal não requer APIs, cadastro ou serviços remotos. Presets são JSON locais. O aplicativo não é uma ferramenta de sanitização de metadados.

Não há orçamento físico de RAM: uma imagem aceita ainda pode esgotar a memória, e falhas nativas podem não ser recuperáveis. Consulte as limitações e a política de segurança abaixo.

## Documentação

| Documento | Conteúdo |
|---|---|
| [Instalação](docs/INSTALLATION.md) | Requisitos, execução e solução de problemas |
| [Uso](docs/USAGE.md) | Parâmetros, presets e exportação |
| [Arquitetura](docs/ARCHITECTURE.md) | Componentes e fluxo de dados |
| [Processamento](docs/PROCESSING.md) | Fórmulas e recursos |
| [Limitações](docs/LIMITATIONS.md) | Restrições e riscos conhecidos |
| [Contribuições](CONTRIBUTING.md) | Desenvolvimento e testes |
| [Segurança](SECURITY.md) | Reporte responsável |
| [Histórico](CHANGELOG.md) | Mudanças ainda não publicadas |
| [Roadmap](ROADMAP.md) | Evolução planejada e possibilidades |
| [Avisos de terceiros](THIRD_PARTY_NOTICES.md) | Dependências, licenças e atribuições |
| [Licença MIT](LICENSE) | Termos do código próprio de 4bi04el |

A MIT cobre o código próprio. Dependências têm licenças próprias e são instaladas separadamente.
