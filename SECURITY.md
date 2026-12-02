# Segurança

Esta política cobre o código BatchFX e sua Alpha funcional. Não há promessa de suporte para versões anteriores nem garantia de prazo; a versão planejada `v0.1.0-alpha.1` ainda não foi lançada.

## Estado do canal

O canal está definido e aguarda ativação e conferência no futuro repositório público.

## Reportar uma vulnerabilidade

O canal oficial para reporte responsável será o **GitHub Private Vulnerability Reporting**. O repositório público ainda não foi criado e o recurso ainda não foi habilitado nem testado. Depois da ativação, use **Report a vulnerability** na página Advisories do repositório para enviar o relatório privado. Consulte a [documentação oficial do GitHub](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository) sobre o recurso.

Até que o canal esteja operacional, não envie detalhes sensíveis por issues públicas, discussões ou pull requests. Evite divulgação prematura da vulnerabilidade. Não inclua credenciais, dados pessoais ou informações de terceiros no relatório.

Ao reportar por canal privado futuro, inclua versão/commit, ambiente, passos mínimos reproduzíveis e impacto. Use imagem sintética e remova caminhos locais, nomes, metadados, tokens, dados de clientes e outras informações pessoais. Dê oportunidade razoável para análise e correção antes de divulgação coordenada.

## Limitações conhecidas

A allowlist PNG/JPEG/WebP reduz o alcance normal de OpenJPEG, sem certificar a biblioteca nativa. A auditoria de componentes embarcados e backports binários é incompleta; presença de módulo não prova que o fluxo vulnerável é alcançável. Proteções de dimensão e fila não impõem orçamento físico de RAM. Uma imagem aceita pode esgotar memória e falhas nativas/OOM killer podem não ser recuperáveis. Não há garantia de segurança absoluta.

Consulte as [limitações](docs/LIMITATIONS.md) e os [avisos de terceiros](THIRD_PARTY_NOTICES.md). Esta política não certifica segurança das dependências nem substitui seus avisos.
