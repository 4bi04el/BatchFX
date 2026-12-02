# Componentes de terceiros

A distribuição inicial planejada do BatchFX inclui somente seu código-fonte. A MIT em `LICENSE` cobre o código próprio do BatchFX; as dependências são instaladas separadamente a partir dos requisitos e não são copiadas, incorporadas ou relicenciadas por este repositório. Este inventário registra evidências do ambiente candidato Python 3.12.3 com PySide6-Essentials 6.12.1; não é um inventário completo de materiais de software (SBOM) dos binários nem parecer jurídico.

## Dependências de execução

| Pacote instalado | Licença declarada / evidência local | Avisos e limites |
|---|---|---|
| Pillow 13.0.0 | `License-Expression: MIT-CMU`; `License-File: LICENSE` no METADATA e `pillow-13.0.0.dist-info/licenses/LICENSE` no RECORD. | O texto completo existe no pacote instalado. O wheel contém bibliotecas nativas de JPEG e WebP; implementação, composição e avisos de cada codec não foram auditados individualmente nesta revisão. |
| NumPy 2.5.5 | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`; METADATA lista `LICENSE.txt` e licenças adicionais para componentes como libdivide, Highway, pocketfft, LAPACK e geradores aleatórios. Esses arquivos constam no RECORD do pacote. | A expressão do pacote não substitui os avisos dos componentes listados. Nenhum desses textos foi copiado para o repositório BatchFX. |
| opencv-python-headless 5.1.0.95 | O METADATA declara Apache 2.0; o wheel contém `LICENSE.txt` e `LICENSE-3RD-PARTY.txt`, também sob `cv2/` e na área dist-info. | O aviso do wheel registra libvpx e FFmpeg incluídos nos pacotes Linux; libvpx possui aviso BSD de três cláusulas. A seção seguinte associa LGPL 2.1 ao FFmpeg e às outras bibliotecas ali listadas para macOS, não ao libvpx. O inventário completo desse arquivo de 181 KB, os componentes nativos efetivos e Intel IPP/OpenJPEG/libjpeg/libpng/libwebp não foram verificados componente a componente. O aplicativo usa OpenCV sobre arrays; isso não remove obrigações se o wheel for redistribuído. |
| PySide6-Essentials 6.12.1 | `License-Expression: LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`; `Requires-Dist: shiboken6==6.12.1`. METADATA/RECORD do pacote não declaram arquivos `License-File`. | A documentação Qt descreve opções Community LGPL/GPL e comercial; partes/módulos podem ter licenças distintas e existem componentes de terceiros. Não foi selecionada nem certificada aqui uma opção/licença para redistribuir Qt. |
| Shiboken6 6.12.1 | `License-Expression: LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`; declarado como dependência transitiva exata. METADATA/RECORD não declaram `License-File`. | As condições de distribuição e os materiais/avisos precisam ser conferidos para a composição exata caso seja redistribuído. |

## Dependências de desenvolvimento

O conjunto resolvido no mesmo ambiente inclui pytest 9.2.0 (MIT), pluggy 1.7.0 (MIT), packaging 26.4 (Apache-2.0 OU BSD-2-Clause), iniconfig 2.3.1 (MIT) e Pygments 2.21.0 (BSD-2-Clause). METADATA/RECORD locais indicam os respectivos arquivos de licença. São ferramentas de desenvolvimento/teste e não são necessárias para executar o aplicativo; não são copiadas ao código-fonte público como bibliotecas.

## O que acompanha o código-fonte

O aviso que acompanha diretamente este projeto é `LICENSE`, com o texto integral da MIT e copyright `2026 4bi04el`, aplicável ao código próprio. Nenhum código vendorizado, wheel, biblioteca nativa, imagem, fonte externa ou arquivo de licença de dependência foi encontrado entre os arquivos rastreados. Por isso, esta preparação não replica indiscriminadamente os textos instalados dentro dos pacotes. Os metadados de dependência apontam para distribuições separadas; os avisos delas acompanham seus pacotes conforme seus próprios termos.

## Redistribuição futura de binários

Empacotar wheels, bibliotecas nativas ou executáveis mudaria o conjunto efetivamente distribuído e exige revisão própria antes de qualquer release: inventário por wheel/plataforma e módulo, avisos e textos integrais, atribuições de todos os componentes nativos, condições LGPL/GPL/comerciais aplicáveis ao Qt e mecanismos/termos de relinkabilidade quando exigidos. Isso inclui rever FFmpeg, libvpx, codecs de Pillow, NumPy, OpenCV, Intel IPP e demais componentes realmente presentes. O estado atual não confirma conformidade integral nem autoriza concluir que esses materiais seriam dispensáveis numa distribuição binária.

## Fontes oficiais

- [PyPI: Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/)
- [PyPI: NumPy 2.5.5](https://pypi.org/project/numpy/2.5.5/)
- [PyPI: opencv-python-headless 5.1.0.95](https://pypi.org/project/opencv-python-headless/5.1.0.95/)
- [PyPI: PySide6-Essentials 6.12.1](https://pypi.org/project/PySide6-Essentials/6.12.1/) e [Shiboken6 6.12.1](https://pypi.org/project/shiboken6/6.12.1/)
- [PyPI: pytest 9.2.0](https://pypi.org/project/pytest/9.2.0/)
- [Licenças usadas pelo Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) e [licenciamento Qt 6.12, módulos e código de terceiros](https://doc.qt.io/qt-6/licensing.html)
- [Licença OpenCV](https://opencv.org/license/)
