# Histórico de mudanças

Formato inspirado em Keep a Changelog.

## v0.1.0-alpha.1 — em preparação

Ainda não lançada; sem data definida.

## Não publicado

### Adicionado

- Máscaras de luminosidade branca e preta, movimento horizontal e interface com prévias.
- Sombras projetadas configuráveis e presets JSON independentes por modalidade.
- Preservação de cores e fotografia translúcida.

### Alterado

- Duas variações independentes de movimento com expansão mínima e alinhamento comum, preservando a escala.
- Prévias coloridas, cache de intermediários e redução de recálculos por temporizadores e descarte de resultados obsoletos.
- Separação das dependências de execução e desenvolvimento e redução dos componentes Qt exigidos com PySide6-Essentials 6.12.1.

### Corrigido

- Seleção de cor da sombra, identificação de presets padrão e tratamento de falhas obsoletas.

### Segurança

- Importação restrita a PNG/JPEG/WebP estático, com correspondência entre extensão e formato.
- Reserva exclusiva de nomes, sufixos em colisões e comunicação de exportação parcialmente concluída.
- Verificações estruturais de dimensões e áreas, tratamento recuperável de falhas de memória e controle de trabalhos pendentes por fluxo.

As proteções têm limites; consulte [limitações](docs/LIMITATIONS.md).
