# Guia de uso

## Abrir e importar

Execute `./iniciar.sh` a partir do checkout com a `.venv` instalada. Em uma aba, use o seletor de arquivo ou arraste uma imagem PNG, JPG/JPEG ou WebP estática. A origem aparece ao lado do resultado. Formato incompatível com extensão, imagens animadas e formatos fora da lista de formatos permitidos são recusados.

## Tipo A — fundo

Use o campo numérico com setas para ajustar o raio gaussiano (padrão 2,5 px; faixa 0–100, passo 0,5), opacidade máxima (padrão 25%, 0–100%) e preservação de cores (0–100%). Escolha máscara branca, máscara preta ou Fotografia translúcida. As máscaras variam alfa segundo luminância; fotografia translúcida usa alfa de entrada vezes opacidade, sem máscara de luminância. Preservação mistura RGB e não altera o alfa. Compare nos oito fundos coloridos ou quadriculado; a saída conserva tamanho original. Presets Tipo A guardam raio, opacidade, preservação e modo. Exporte a opção selecionada; exportação conjunta inclui as duas máscaras e exclui a fotografia translúcida.

## Tipo B — elemento

Escolha independentemente uma distância por variação: 10, 15, 20, 25, 30, 35, 40, 45 ou 50 px. Ângulo é fixo em 0° (horizontal). Em Configurações de sombra ajuste ativação, cor, opacidade (0–100, padrão 60%), X/Y (−50 a +50 px; padrão −3/+10), desfoque gaussiano (0–50 px, passo 0,5; padrão 4). Padrão da cor `#000000`, sombra ativa. Copie parâmetros entre variações ou restaure padrões; presets Tipo B guardam as distâncias e as duas configurações de sombra.

Pré-visualizações mostram origem e resultados em escala comum, além de oito combinações coloridas do resultado selecionado. Dimensões finais são informadas. A área da imagem (canvas) cresce pela união mínima da origem inteira e conteúdos das duas variações; elemento não é redimensionado. Para exportar, as intensidades precisam ser distintas; ambas são gravadas em PNG RGBA.

## Arquivos e erros

Tipo A gera nomes com modalidade; Tipo B inclui `motion_<px>`. Se o nome existe, o exportador tenta sufixos `_1`, `_2` etc. Escolha uma pasta de destino. Exportações múltiplas são sequenciais: se uma gravação posterior falhar, arquivos já concluídos permanecem e uma mensagem indica o item não concluído. A reserva pode ser visível durante gravação; não há atomicidade integral de publicação do arquivo. Se faltar memória, a aplicação informa quando consegue recuperar a falha. OOM killer e abortos nativos não têm recuperação garantida.

Exemplos de uso: criar máscaras para composição gráfica; gerar fundo translúcido para uma arte; adicionar sensação de movimento horizontal a um recorte; reutilizar sombras em elementos; preparar variações da mesma origem para composições digitais. O aplicativo reduz passos repetitivos, sem ganho percentual de produtividade medido.

## Presets e restauração

1. Ajuste os parâmetros da aba e use **Salvar como…** para nomear uma configuração.
2. Escolha um preset no seletor para aplicá-lo. Use **Atualizar** para gravar alterações no preset personalizado selecionado ou **Excluir** para removê-lo após confirmação.
3. O item **Padrão BatchFX** restaura os valores iniciais e não pode ser excluído. **Restaurar padrão** restaura os parâmetros do Tipo A ou da sombra correspondente no Tipo B.

Os presets do Tipo A guardam raio, opacidade, preservação e modo; os do Tipo B guardam as duas distâncias e sombras. **Copiar sombra V1 → V2** ou **Copiar sombra V2 → V1** copia somente a sombra, sem alterar as distâncias de movimento.

## Exportar e conferir

1. Use **Escolher pasta…** para definir o destino.
2. No Tipo A, **Exportar variação selecionada** grava o modo selecionado; **Exportar as duas máscaras** grava branca e preta. A fotografia translúcida só é exportada individualmente.
3. No Tipo B, aguarde os dois resultados atuais e selecione intensidades distintas para exportá-los juntos.
4. Compare dimensões originais e finais: no Tipo A são iguais; no Tipo B podem crescer para incluir os efeitos, sem redimensionar o elemento.
5. Confira a pasta: arquivos do Tipo B incluem `motion_<px>`; no Tipo A, a modalidade identifica o resultado. Em conclusão parcial, preserve os arquivos concluídos e confira a mensagem antes de tentar novamente. Repetir a exportação gera sufixos numéricos nos nomes já existentes, sem sobrescrever resultados.

### Parâmetros de referência

| Controle | Padrão | Faixa |
|---|---|---|
| Raio gaussiano Tipo A | 2,5 px | 0–100 px; passo 0,5 |
| Opacidade Tipo A | 25% | 0–100% |
| Preservação de cores | 0% | 0–100% |
| Movimento Tipo B | V1: 10 px; V2: 15 px | 10, 15, 20, 25, 30, 35, 40, 45, 50 px |
| Sombra | Habilitada; #000000 | Ativação e cor configuráveis |
| Opacidade da sombra | 60% | 0–100% |
| Deslocamento X / Y | −3 / +10 px | −50 a +50 px |
| Desfoque da sombra | 4 px | 0–50 px; passo 0,5 |

X negativo desloca para a esquerda; positivo, para a direita. Y negativo desloca para cima; positivo, para baixo.
