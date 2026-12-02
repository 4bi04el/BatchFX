# Processamento de imagem

As fórmulas descrevem o código atual. R, G, B e alfa são normalizados em `[0,1]` dividindo os canais de 8 bits por 255. `A` é o alfa original; `O` e `P` são opacidade e preservação divididas por 100.

## Tipo A

Para as máscaras, a luminância original Rec. 709 é `L0 = 0,2126R + 0,7152G + 0,0722B`. No caminho de compatibilidade, o código calcula essa soma na escala 0–255, zera onde o alfa original é zero e converte para uint8 antes do GaussianBlur do Pillow. A luminância desfocada, dividida por 255, é `Lb`.

Os alfas são branco `Lb·A·O` e preto `(1−Lb)·A·O`. A cor mistura a base `M` (branco ou preto) e a cor desfocada `C`: `RGB = M·(1−P) + C·P`. Preservação não muda alfa.

Para obter `C`, OpenCV GaussianBlur desfoca separadamente RGB pré-multiplicado (`RGB·A`) e alfa, em float32, com sigma igual ao raio e bordas replicadas. Divide-se a cor filtrada pelo alfa filtrado onde este supera `1e-8`; nos demais pixels a cor é zero, com resultado limitado a `[0,1]`. RGB oculto sob alfa zero não contribui. Com raio zero, mantém-se RGB original nos pixels com alfa positivo e zero nos demais. Esse caminho de cor serve às máscaras com preservação e à fotografia.

Na fotografia translúcida, `A_saida = A·O`; a opacidade é proporcional ao alfa original, sem fator de luminância. A cor é `RGB = gray(C)·(1−P) + C·P`, com `gray(C)` calculado pelos mesmos pesos Rec. 709. Saídas são arredondadas para RGBA de 8 bits e conservam as dimensões originais.

## Tipo B

Kernel horizontal normalizado pela soma usa nove distâncias de 10 a 50 px em incrementos de cinco. Distâncias ímpares usam `distance` amostras iguais; pares usam `distance + 1`, com meio peso nas extremidades. O movimento usa `cv2.filter2D` com bordas replicadas. RGB pré-multiplicado por alfa e alfa são filtrados separadamente. A sombra vem do alfa do resultado com movimento: GaussianBlur do Pillow, opacidade, deslocamento afim pelo Pillow sem retorno pela borda oposta, coloração e composição do elemento na frente. Padrão: habilitada, preta, 60%, X −3, Y +10, blur 4. Faixas: opacidade 0–100, offsets −50…50, blur 0…50.

Canvas temporário expande apenas quando filtros/deslocamentos alcançam além das bordas. Após quantização RGBA 8-bit, bounding box do alfa remove padding transparente. As duas variantes são alinhadas na união mínima que também inclui o canvas original inteiro. Só se copiam pixels em coordenadas inteiras: a escala não muda, mas proporção do PNG pode mudar.

## Cache e trabalhos

Tipo A reutiliza arrays de luminância/alfa/RGB dependentes da imagem/raio. Opacidade e preservação podem renderizar novamente sem blur; imagem/raio invalida. Tipo B mantém blur e resultado bruto por slot; alteração de sombra reutiliza blur. Debounce é 180 ms e tokens descartam resultados obsoletos. Cada fluxo permite um trabalho submetido ao pool (que pode aguardar antes de executar) e um pendente local substituível; os trabalhos nativos já iniciados concluem. Pool da janela serve os fluxos Tipo A, duas variações e alinhamento. Isso não limita threads internas ou processos distintos.

## Memória e metodologia

A verificação estrutural confere dimensões representáveis, área endereçável para RGBA float32 e teto de erro existente do Pillow para canvas. Não há orçamento físico de RAM. A medição `scripts/measure_memory.py` usa `resource.getrusage(RUSAGE_SELF).ru_maxrss` (Linux, KiB), processo novo, imagens sintéticas uniformes 640×480/1200×800 e casos A/B; calcula também bytes persistentes de pixels. Arrays/imagens conservados não equivalem ao pico. RSS inclui bibliotecas nativas e alocador; temporários e concorrência de interface não foram isolados. Os dados históricos registram uma execução por caso e não sustentam extrapolação para imagens enormes nem promessa de ganho de velocidade.
