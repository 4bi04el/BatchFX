# Arquitetura

Aplicação desktop local, sem serviços remotos. `main.py` chama `batchfx.ui.run`; `iniciar.sh` localiza a raiz e executa a Python de `.venv`.

```mermaid
flowchart LR
  User[Pessoa usuária] --> UI[ui.py · PySide6]
  UI --> Files[files.py · importação e exportação]
  UI --> Workers[QRunnable · QThreadPool]
  Workers --> Processing[processing.py · Pillow / NumPy / OpenCV]
  UI --> Presets[presets.py / presets_a.py · JSON local]
  Processing --> UI
  Files --> UI
```

## Componentes

- `batchfx/ui.py`: janela, abas Tipo A/B, controles, diálogos, prévias, presets e coordenação de workers.
- `batchfx/files.py`: extensão/formato, allowlist Pillow, orientação EXIF e exportação PNG com reserva exclusiva de nomes.
- `batchfx/processing.py`: máscaras, blur, movimento, sombra, expansão e alinhamento.
- `batchfx/resources.py`: verificações estruturais e mensagens de erro de alocação.
- `batchfx/presets.py`, `presets_a.py`: validação e persistência JSON separada por modalidade.
- `batchfx/__init__.py`: pacote Python; `main.py`: entrada; `iniciar.sh`: launcher local.

## Fluxo de imagem

A interface solicita um caminho a `load_image`. O carregador aceita PNG/JPEG/WebP estático, confere extensão/formato, valida dimensões, verifica e decodifica, aplica orientação EXIF e produz RGBA. A origem permanece intacta. A página envia parâmetros capturados a workers; estes chamam funções puras de processamento. Sinais retornam resultado/erro à interface, que valida tokens e atualiza as prévias. Exportadores recebem imagens prontas e chamam `export_variants`, que reserva cada nome e grava PNG. Falhas posteriores são comunicadas com os arquivos concluídos preservados.

## Workers e estado

`Job` usa `QRunnable`/`QThreadPool`. Timers single-shot de 180 ms reduzem recálculos durante alterações. Tokens descartam resultados antigos. Cada fluxo tem no máximo um trabalho submetido e um pendente local substituível: Tipo A, slots de movimento 0/1 e alinhamento. Código nativo já submetido não é cancelado; threads internas das bibliotecas não são limitadas por essa fila.

Tipo A mantém intermediários de imagem/raio para renderizar opacidade/preservação sem repetir o blur; mudança de imagem/raio invalida. Tipo B mantém blur e resultado bruto por variação; mudanças de sombra reutilizam blur. Alinhamento comum pode ser recalculado quando ambos resultados atuais estão prontos.

## Persistência e apresentação

Presets são JSON locais, separados em `presets.json` e `presets_tipo_a.json`, normalmente sob `$XDG_CONFIG_HOME/BatchFX` ou `~/.config/BatchFX`. Escrita usa temporário no mesmo diretório, `fsync` e `os.replace`; isso protege contra falha de escrita do arquivo, sem prometer coordenação entre processos concorrentes. Pré-visualizações reduzem imagem antes de converter a QPixmap; fundos de visualização não entram na exportação.
