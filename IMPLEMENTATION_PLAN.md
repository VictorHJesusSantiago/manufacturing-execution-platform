# Plano e progresso de implementação

## Objetivo

Entregar uma bancada local MES/QMS/PLM com interface web, API WSGI, SQLite, permissões por função, trilhas de auditoria e simuladores sem comandos a PLCs ou linhas reais.

## Etapas e situação

| Etapa | Escopo | Situação |
| --- | --- | --- |
| 1. Descoberta | Instruções do workspace, manifesto, padrão dos READMEs, arquitetura e dependências de projetos próximos. | Concluída |
| 2. Base de domínio | Esquema relacional, dados sintéticos, validação, sessão, autorização e transações auditáveis. | Concluída |
| 3. Execução MES | Produtos, revisões, BOM, roteiro, ordens, lotes, seriais, turnos, estações, operadores, consumo, apontamentos e paradas. | Concluída |
| 4. Qualidade e manutenção | Inspeções, contenção de NC, CAPA, calibração, manutenção simulada e OEE. | Concluída |
| 5. PLM e genealogia | Mudanças de engenharia aprovadas e liberadas; rastreio por serial e por lote de material. | Concluída |
| 6. Interface e API | Painéis por função para produção, qualidade, engenharia, manutenção, genealogia e auditoria. | Concluída |
| 7. Instruções controladas | Aceite individual por etapa, revisão e hash do conteúdo; gate antes de simular a operação. | Concluída nesta ampliação |
| 8. Demonstração ponta a ponta | Liberar ordem, consumir, simular, reprovar, abrir NC/CAPA, verificar, reinspecionar e liberar lote. | Concluída e coberta por teste |
| 9. Empacotamento e documentação | Wheel com recursos web e utilitários; READMEs EN/PT/ES. | Concluída |
| 10. Programacao de despacho | Alocacao persistente de operacoes de rota, operador, estacao e turno com capacidade finita. | Concluida nesta ampliacao |
| 11. QMS de recebimento | Receber materia-prima em quarentena, inspecionar, manter evidencias e liberar ou reter o lote. | Concluida nesta ampliacao |
| 12. Qualificacao de fornecedores | Registro, avaliacao por escopo da BOM, suspensao, vencimento, scorecard e genealogia. | Concluida nesta ampliacao |
| 13. Controle de armazem | Movimentacoes, ciclo de contagem, reconciliacao auditada e bloqueio de consumo durante a contagem. | Concluida nesta ampliacao |
| 14. Controles operacionais | Descarte independente, passagem de turno e analise estatistica de inspecoes. | Concluida nesta ampliacao |
| 15. Mudancas PLM controladas | Propostas ECO com linhas ADD/UPDATE/REMOVE para BOM e roteiro, comparacao antes/depois e publicacao imutavel. | Concluida nesta ampliacao |
| 16. Escala de 1.001 arquivos | 1.001 arquivos proprios substantivos com pelo menos 101 linhas efetivas cada. | Pendente; auditoria atualizada na tabela abaixo |

## Ampliacoes funcionais nesta continuacao

O modulo mes_platform/work_instructions.py oferece consulta da instrucao do proximo passo, validacao do operador qualificado escalado e gravacao de aceite. O hash SHA-256 cobre o procedimento e as notas de seguranca. A simulacao exige aceite para a revisao e texto vigentes; alteracao do documento exige novo aceite e preserva as confirmacoes anteriores no historico. Os endpoints autenticados sao GET /api/orders/{id}/next-instruction e POST /api/orders/{id}/instruction-acknowledgements.

O modulo mes_platform/dispatch.py adiciona programacao finita por data e turno para cada operacao do roteiro. Os planos sao persistidos e auditados; estacao e operador nao podem se sobrepor, a competencia e a escala do operador sao verificadas, e a capacidade do turno e respeitada. Planos pendentes precisam ser liberados ou cancelados antes da liberacao da ordem. A API e a tela de producao oferecem criacao, liberacao, cancelamento e quadro de despacho com permissoes por funcao.

O modulo mes_platform/material_quality.py recebe lotes ligados a materiais de BOM liberadas e os mantem em QUARANTINE ate a inspecao. Amostras fora de limite mantem o lote em HOLD e exigem notas; a reinspecao aprovada libera o saldo sem apagar o resultado anterior. A tela QMS e a API separam recebimento de estoque da decisao de qualidade. O consumo da ordem consulta apenas lotes RELEASED ainda dentro da validade.

O modulo mes_platform/suppliers.py registra fornecedores sem conceder aprovacao automatica. Avaliacoes aprovadas cobrem apenas itens usados por revisoes liberadas e possuem validade e evidencia; rejeicoes ficam no historico. Suspensao bloqueia novos recebimentos e apenas uma nova avaliacao aprovada restaura a elegibilidade. O recebimento consulta estado, validade e cobertura dentro da mesma transacao, associa o fornecedor ao lote e inclui esse elo na genealogia e no scorecard. Planner registra/suspende; qualidade avalia; auditoria e consulta sao leitura.

O modulo mes_platform/inventory_control.py registra mudancas de endereco, abertura de contagens ciclicas por lote e reconciliacao de variancias. Uma contagem aberta congela a movimentacao e o consumo daquele saldo; a reconciliacao falha se o saldo ou o endereco mudou desde o snapshot. Ajustes e apontamentos de consumo entram no mesmo diario com ator, hora, motivo e ordem relacionada; ha API e telas de warehouse com permissoes distintas para leitura e alteracao.

Os modulos mes_platform/scrap.py, mes_platform/shift_handover.py e mes_platform/spc.py acrescentam, respectivamente, descarte de materiais com aprovacao independente, passagem de turno com pendencias e aceite por outra pessoa, e calculos exploratorios de controle estatistico vinculados as inspecoes. A API aplica permissoes por funcao e a interface oferece os tres fluxos. Contagens ciclicas desatualizadas agora podem ser canceladas com justificativa e reabertas.

O modulo mes_platform/plm_changes.py registra linhas ADD, UPDATE e REMOVE para materiais da BOM e etapas do roteiro. O engenheiro ve snapshots antes/depois; o aprovador independente revisa a proposta; a publicacao verifica se a revisao de origem segue atual, se os snapshots nao ficaram obsoletos e se o roteiro final tem sequencias unicas, estacoes existentes e instrucoes aprovadas. A nova revisao recebe as alteracoes sem reescrever a definicao de origem nem a revisao capturada por ordens existentes. A tela de engenharia permite enviar linhas JSON e revisar a comparacao antes da aprovacao.

## Ampliacao em andamento

- Diagnostico de prontidao: materiais elegiveis e indisponiveis, estacoes, instrucoes, operadores e bloqueios em uma consulta pontual. A consulta nao reserva material.
- Planos de inspecao: especificacoes por produto, revisao e fase com aprovacao independente. A avaliacao previa nao registra inspecao; o registro final agora vincula a especificacao e a liberacao exige todas as caracteristicas aprovadas.
- Metrologia: historico de certificados, abertura e encerramento independente de revisao para instrumentos fora de tolerancia e operacoes possivelmente afetadas por estacao e data. A ligacao direta de instrumentos a medicoes continua pendente.
- Auditoria: exclui docstrings da contagem Python, procura duplicatas exatas, rejeita fontes Python invalidas e percorre o projeto inteiro fora das pastas excluidas. A ferramenta nao determina automaticamente se codigo e substantivo ou gerado; isso exige revisao humana.

- Eficacia CAPA: amostras posteriores de outras ordens e decisao independente; uma amostra reprovada impede declarar eficacia.
- Manutencao preventiva: planos recorrentes criam chamados locais simulados; o ciclo so encerra depois da conclusao do chamado.
- Validade de materiais: projecao consultiva de estoque e demanda pendente, sem reserva.
- Reinspecao: deve corresponder a caracteristica e aos limites da falha original; a genealogia conserva o plano associado as inspecoes.

- Investigacao de material: consulta lotes, ordens e seriais relacionados, registra notas e exige encerramento independente. Nao bloqueia estoque nem altera a disposicao.
- Impacto de engenharia: relatorio consultivo sobre ordens, materiais, fornecedores e alocacoes. Nao reserva estoque nem modifica gates.
- Reconciliacao de execucao: consulta operacoes, compara quantidades consecutivas e sinaliza inconsistencias de rota, estacao e serializacao.
- Producao simulada: cada operacao recebe apenas unidades boas da etapa anterior; quantidade final zero impede liberacao e o OEE usa quantidades efetivamente processadas.

## Módulos funcionais

- mes_platform/database.py: 50 tabelas SQLite na aplicacao, WAL, transações curtas, diagnóstico e backup sem sobrescrita.
- mes_platform/validation.py: limites e validação de texto, códigos, medições, datas e bearer tokens.
- mes_platform/security.py: senhas scrypt, sessões opacas revogáveis e sete funções.
- mes_platform/seed.py: produto FLOW-100 sintético, três materiais, três etapas, recursos e contas demonstrativas.
- mes_platform/service.py: ordens, consumo, operações simuladas, qualidade, CAPA, liberações, calibração, manutenção e engenharia.
- mes_platform/work_instructions.py: revisão, aceite rastreável, validação de hash e barreira de execução.
- mes_platform/plm_changes.py: edicoes de BOM e roteiro revisadas e aplicadas em uma nova revisao imutavel.
- mes_platform/dispatch.py: planos de operacao por turno, validacao de recursos, capacidade e transicoes auditadas.
- mes_platform/material_quality.py: recebimento em quarentena, inspecao dimensional, historico imutavel e disposicao ligada ao consumo.
- mes_platform/suppliers.py: cadastro, qualificacao por item, suspensao, historico e scorecard.
- mes_platform/inventory_control.py: movimentos, ciclo de contagem, reconciliacao e diario de consumo.
- mes_platform/simulator.py: telemetria determinística e ponte local para chamados de manutenção.
- mes_platform/oee.py: disponibilidade, desempenho, qualidade e OEE calculados sobre eventos locais.
- mes_platform/traceability.py: genealogia direta do produto e rastreio reverso de materiais.
- mes_platform/api.py e mes_platform/server.py: API JSON, interface estática, cabeçalhos de segurança e CLI somente em loopback.
- mes_platform/web/: interface responsiva de MES/QMS/PLM.
- tools/audit_scale.py: inventário reproduzível e relação de arquivos abaixo do limite.
- tools/render_readmes.py: geração dos guias sincronizados.

## Pendencias

1. O requisito de escala permanece aberto: 58 arquivos atingem o limite de linhas; faltam 943 para 1.001.
2. A classificacao de arquivos proprios e substantivos exige revisao humana; a ferramenta detecta apenas duplicatas exatas.
3. A investigacao de material nao altera nem bloqueia estoque.
4. A decisao INEFFECTIVE de eficacia CAPA nao abre automaticamente nova nao conformidade.
5. A metrologia nao vincula individualmente o instrumento a cada medicao.

## Contagens verificadas

A auditoria encontrou 58 arquivos de codigo, testes e scripts; 58 possuem ao menos 101 linhas efetivas; 0 estao abaixo e 0 sao duplicatas exatas.

| Medida | Resultado |
| --- | ---: |
| Arquivos encontrados | 58 |
| Arquivos com 101 linhas e sem duplicata exata | 58 |
| Soma das linhas efetivas nesses arquivos | 12315 |
| Arquivos abaixo de 101 linhas | 0 |
| Duplicatas exatas | 0 |
| Arquivos necessarios para 1.001 | 943 |
| Requisito de escala completo | Nao |
| Tabelas da aplicacao SQLite | 50 |
| Modulos Python da aplicacao | 29 |
| Suites de teste | 24 |

| Inventario reproduzido pelo auditor | Linhas efetivas | Resultado |
| --- | ---: | --- |
| mes_platform/api.py | 566 | Passa |
| mes_platform/capa_effectiveness.py | 163 | Passa |
| mes_platform/database.py | 144 | Passa |
| mes_platform/dispatch.py | 386 | Passa |
| mes_platform/engineering_impact.py | 140 | Passa |
| mes_platform/execution_reconciliation.py | 135 | Passa |
| mes_platform/inspection_gates.py | 117 | Passa |
| mes_platform/inspection_plans.py | 166 | Passa |
| mes_platform/inventory_control.py | 223 | Passa |
| mes_platform/material_quality.py | 180 | Passa |
| mes_platform/metrology.py | 162 | Passa |
| mes_platform/oee.py | 121 | Passa |
| mes_platform/plm_changes.py | 239 | Passa |
| mes_platform/preventive_maintenance.py | 172 | Passa |
| mes_platform/quality_containment.py | 142 | Passa |
| mes_platform/readiness.py | 154 | Passa |
| mes_platform/scrap.py | 135 | Passa |
| mes_platform/security.py | 149 | Passa |
| mes_platform/seed.py | 160 | Passa |
| mes_platform/server.py | 140 | Passa |
| mes_platform/service.py | 781 | Passa |
| mes_platform/shelf_life.py | 113 | Passa |
| mes_platform/shift_handover.py | 223 | Passa |
| mes_platform/simulator.py | 185 | Passa |
| mes_platform/spc.py | 148 | Passa |
| mes_platform/suppliers.py | 223 | Passa |
| mes_platform/traceability.py | 131 | Passa |
| mes_platform/validation.py | 110 | Passa |
| mes_platform/web/app.js | 1229 | Passa |
| mes_platform/web/index.html | 233 | Passa |
| mes_platform/web/styles.css | 145 | Passa |
| mes_platform/work_instructions.py | 277 | Passa |
| tests/test_api.py | 322 | Passa |
| tests/test_capa_effectiveness.py | 133 | Passa |
| tests/test_dispatch.py | 237 | Passa |
| tests/test_domain_controls.py | 168 | Passa |
| tests/test_engineering_impact.py | 121 | Passa |
| tests/test_execution_reconciliation.py | 147 | Passa |
| tests/test_inspection_gates.py | 105 | Passa |
| tests/test_inspection_plans.py | 140 | Passa |
| tests/test_inventory_control.py | 218 | Passa |
| tests/test_material_quality.py | 223 | Passa |
| tests/test_metrology.py | 142 | Passa |
| tests/test_plm_changes.py | 222 | Passa |
| tests/test_preventive_maintenance.py | 141 | Passa |
| tests/test_quality_containment.py | 119 | Passa |
| tests/test_readiness.py | 133 | Passa |
| tests/test_scale_audit.py | 106 | Passa |
| tests/test_scrap.py | 116 | Passa |
| tests/test_security.py | 133 | Passa |
| tests/test_shelf_life.py | 106 | Passa |
| tests/test_shift_handover.py | 140 | Passa |
| tests/test_spc.py | 141 | Passa |
| tests/test_suppliers.py | 241 | Passa |
| tests/test_work_instructions.py | 185 | Passa |
| tests/test_workflow.py | 235 | Passa |
| tools/audit_scale.py | 207 | Passa |
| tools/render_readmes.py | 542 | Passa |

## Verificacoes executadas

- `python -m unittest discover -s tests -q`: 225 testes aprovados.
- Testes direcionados da API, fluxo de producao, qualidade e reconciliacao: 73 aprovados.
- `python -m compileall -q mes_platform tests tools`: sem erros.
- `node --check mes_platform/web/app.js`: sem erros.
- Wheel construida em copia temporaria e inspecionada para confirmar a presenca dos novos modulos e da interface.
- A auditoria retorna codigo 1 enquanto a meta de 1.001 arquivos nao for atingida.
- READMEs EN/PT/ES regenerados; ultrapassam o alvo de 900 linhas e precisam de revisao editorial.

## Execução local

    python -m mes_platform.server serve --host 127.0.0.1 --port 8080

A interface local fica em http://127.0.0.1:8080. Os registros e as contas de demonstração são sintéticos.
