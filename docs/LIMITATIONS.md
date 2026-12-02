# Limitações conhecidas

BatchFX é Alpha funcional; não é produto estável nem certificado empresarial. A versão recebe uma imagem de origem por vez. Exportar várias derivações dessa imagem não é processamento em lote; lote real não está implementado.

- Movimento exclusivamente horizontal, com nove intensidades fixas; sem ângulo configurável.
- Entradas PNG, JPEG/JPG e WebP estático; animações e outros formatos são rejeitados. Saída PNG RGBA.
- Linux Mint 22.3 x86_64/Python 3.12.3 foi homologado; Windows/macOS e demais versões Python não foram.
- Sem orçamento físico de RAM. Entrada dentro dos limites estruturais ainda pode esgotar memória. OOM killer, abortos nativos e falhas de alocação Qt não têm recuperação garantida.
- Até um trabalho submetido ao pool e um pendente local substituível por fluxo; o submetido pode aguardar no pool antes de executar; substituição reduz fila local, mas não interrompe trabalho nativo iniciado nem controla threads internas/instâncias.
- Presets são JSON locais separados por modalidade. Cada gravação é atômica por substituição do arquivo, mas não há coordenação garantida entre processos concorrentes; configurações inválidas desativam escrita daquele grupo. Alterações concorrentes entre instâncias podem ser perdidas. Não há limite agregado de tamanho de arquivo ou quantidade de presets: carregamento e validação leem o JSON inteiro.
- Exportações sequenciais podem falhar parcialmente. Resultados concluídos permanecem; reserva de nome pode ficar visível durante codificação e há tentativa de limpeza sem garantia de sucesso. Não há publicação atômica integral nem garantia contra mudanças externas no diretório.
- Pré-visualizações dependem do dimensionamento Qt; testes offscreen não substituem inspeção visual.
- A política de metadados não promete sanitização ou remoção integral de metadados.
- Segurança residual: lista de formatos permitidos limita acesso normal a OpenJPEG, sem certificar biblioteca; backports/binários e inventário de componentes nativos não foram auditados integralmente. Adoção de Essentials reduz componentes instalados separadamente, sem eliminar risco nas bibliotecas restantes. Veja a [política de segurança](../SECURITY.md) e os [avisos de terceiros](../THIRD_PARTY_NOTICES.md).

Mitigação reduz alcance ou probabilidade; não significa que a vulnerabilidade subjacente foi corrigida/certificada. Consulte também [política de segurança](../SECURITY.md).
