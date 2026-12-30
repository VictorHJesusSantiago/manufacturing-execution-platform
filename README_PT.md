<div align="center">

**🌐 Choose Language / Selecione o Idioma / Elija el Idioma**

[![🇺🇸 English](https://img.shields.io/badge/🇺🇸%20English-README.md-005CA5?style=for-the-badge)](README.md)&nbsp;&nbsp;&nbsp;[![🇧🇷 Português](https://img.shields.io/badge/🇧🇷%20Português-Atual-009C3B?style=for-the-badge)](README_PT.md)&nbsp;&nbsp;&nbsp;[![🇪🇸 Español](https://img.shields.io/badge/🇪🇸%20Español-README__ES.md-C60B1E?style=for-the-badge)](README_ES.md)

</div>

---

<div align="center">

```text
███╗   ███╗ █████╗ ███╗   ██╗██╗   ██╗███████╗ █████╗  ██████╗████████╗
████╗ ████║██╔══██╗████╗  ██║██║   ██║██╔════╝██╔══██╗██╔════╝╚══██╔══╝
██╔████╔██║███████║██╔██╗ ██║██║   ██║█████╗  ███████║██║        ██║
██║╚██╔╝██║██╔══██║██║╚██╗██║╚██╗ ██╔╝██╔══╝  ██╔══██║██║        ██║
██║ ╚═╝ ██║██║  ██║██║ ╚████║ ╚████╔╝ ███████╗██║  ██║╚██████╗   ██║
╚═╝     ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝  ╚═══╝  ╚══════╝╚═╝  ╚═╝ ╚═════╝   ╚═╝
           MANUFACTURING · EXECUTION · PLATFORM
```

Local MES · QMS · PLM workbench with a simulated production cell

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge)](pyproject.toml) [![SQLite](https://img.shields.io/badge/SQLite-local%20WAL-003B57?style=for-the-badge)](mes_platform/database.py) [![Tests](https://img.shields.io/badge/Tests-unittest-22863A?style=for-the-badge)](tests) [![Runtime dependencies](https://img.shields.io/badge/Runtime%20Dependencies-0-555?style=for-the-badge)](pyproject.toml)

<br/>

> **Run a production cell from order release through quality recovery.**
> Every machine event stays inside a local simulator and each product keeps its genealogy.

![Source files](https://img.shields.io/badge/First--party%20source-58-blue?style=flat-square) ![SQLite tables](https://img.shields.io/badge/SQLite%20tables-50-blue?style=flat-square) ![Test suites](https://img.shields.io/badge/Test%20suites-24-green?style=flat-square) ![1,001 file gate](https://img.shields.io/badge/1%2C001%20file%20gate-NOT%20MET-orange?style=flat-square)

</div>

---

## 📑 Índice

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

| Grupo | Seções |
| --- | --- |
| 🏗️ Sistema | [🌟 Visão Geral](#visão-geral) · [🏗️ Arquitetura do Sistema](#arquitetura-do-sistema) · [🛠️ Stack Tecnológica](#stack-tecnológica) · [📁 Estrutura do Projeto](#estrutura-do-projeto) |
| 📦 Módulos | [📦 Módulos do Sistema](#módulos-do-sistema) · [🗄️ Modelo de Dados](#modelo-de-dados) |
| 💼 Negócio | [💼 Regras de Negócio](#regras-de-negócio) · [✅ Requisitos Funcionais](#requisitos-funcionais) · [🔄 Fluxos do Sistema](#fluxos-do-sistema) |
| 📐 Design | [🎨 Padrões de Projeto Aplicados](#padrões-de-projeto-aplicados) · [⚡ Requisitos Não Funcionais](#requisitos-não-funcionais) |
| 🔐 Segurança & Operação | [🔐 Segurança](#segurança) · [🚀 Instalação & Execução](#instalação-execução) · [🧪 Testes Automatizados](#testes-automatizados) · [📊 Métricas & Monitoramento](#métricas-monitoramento) · [⚠️ Limitações Conhecidas](#limitações-conhecidas) |

---

</details>

## 🌟 Visão Geral

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

ForgeLine é uma bancada local de execução da manufatura, qualidade e ciclo de vida do produto.
Ela combina controle de ordens, eventos simulados de equipamentos e histórico controlado de revisões em uma interface web com persistência SQLite.
A célula de exemplo usa dados sintéticos. O servidor WSGI atende somente no loopback, e eventos de máquina vêm do simulador determinístico local.

### 🎯 Objetivos do Sistema
| Objetivo | Descrição |
| --- | --- |
| 🎯 Vincular ordens liberadas à revisão do produto | Ordens capturam a revisão e o roteiro ativos. |
| 🎯 Apontar lotes de materiais de forma atômica | Quantidades da lista usam FIFO ou são revertidas juntas. |
| 🎯 Registrar etapas com pessoas e estações programadas | Habilidades, escalas e estações dos operadores são verificadas. |
| 🎯 Medir disponibilidade, desempenho e qualidade | Fatores de OEE vêm de produção e paradas registradas. |
| 🎯 Reter o produto após inspeção reprovada | Uma reprovação abre NC e bloqueia o lote. |
| 🎯 Exigir CAPA verificada antes da reinspeção | Qualidade registra evidência antes de uma nova medição liberar o bloqueio. |
| 🎯 Liberar seriais rastreáveis após barreiras de qualidade | Genealogia relaciona materiais, ordens, máquinas e inspeções. |
| 🎯 Manter simulada toda interação com equipamentos | A política desativa comandos e chamadas externas de equipamentos. |

---

</details>

## 🏗️ Arquitetura do Sistema

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

### Diagrama de Módulos
O navegador chama uma API WSGI local, que autoriza o usuário antes dos serviços de domínio acessarem SQLite ou o simulador.

```mermaid
flowchart TB
  subgraph Browser[Browser layer]
    UI[web/index.html\nweb/app.js\nweb/styles.css]
  end
  subgraph HTTP[Local HTTP boundary]
    API[api.py\nWSGI routes and role checks]
  end
  subgraph Domain[Domain services]
    MES[service.py\nMES and QMS transactions]
    OEE[oee.py\nEffectiveness]
    TRACE[traceability.py\nGenealogy]
    AUTH[security.py\nSession and permissions]
  end
  subgraph Local[Local persistence and simulation]
    DB[(database.py\nSQLite WAL)]
    SIM[simulator.py\nLocal telemetry adapter]
  end
  UI --> API
  API --> MES
  API --> OEE
  API --> TRACE
  API --> AUTH
  MES --> DB
  MES --> SIM
  SIM --> DB
  style Browser fill:#1e3a5f,color:#fff
  style HTTP fill:#1a3a1a,color:#fff
  style Domain fill:#3a1a1a,color:#fff
  style Local fill:#3a2a1a,color:#fff
```

### Camadas da Arquitetura
ManufacturingApplication in api.py composes the database and focused domain services. Requests do not call machine networks.

```mermaid
flowchart LR
  B[Browser] -->|JSON| H[WSGI API]
  H -->|authorized call| S[Domain services]
  S -->|transaction| D[(SQLite)]
  S -->|synthetic event| M[Local simulator]
  style B fill:#1565C0,color:#fff
  style H fill:#2E7D32,color:#fff
  style S fill:#6A1B9A,color:#fff
  style D fill:#BF360C,color:#fff
```

| Layer | Responsibility | Boundary |
| --- | --- | --- |
| Browser | Workbench views and forms. | Same-process JSON API. |
| WSGI | Request parsing, session and capability checks. | mes_platform/api.py. |
| Domain | Order, quality, engineering and genealogy rules. | service.py and focused services. |
| Persistence and simulation | Durable local records and synthetic equipment events. | SQLite file and local adapter. |

---

</details>

## 🛠️ Stack Tecnológica

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

O mínimo do runtime é Python 3.11. Não há dependências de runtime. Setuptools >=68 é o requisito do backend PEP 517.

<table>
<thead><tr><th>Layer</th><th>Technology</th><th>Version</th><th>Purpose</th></tr></thead>
<tbody>
<tr><td rowspan="2">Runtime</td><td>Python</td><td>3.11+</td><td>Domain services, WSGI server and standard-library tests</td></tr>
<tr><td>SQLite</td><td>Python-linked version</td><td>WAL database, transactions and integrity checks</td></tr>
<tr><td rowspan="2">Browser</td><td>HTML, CSS, JavaScript</td><td>Modern browser</td><td>Responsive local operator workbench</td></tr>
<tr><td>WSGI</td><td>Python standard library</td><td>Serves API and static browser assets</td></tr>
<tr><td>Packaging</td><td>setuptools</td><td>&gt;=68</td><td>Build backend declared in pyproject.toml</td></tr>
</tbody>
</table>

Static browser assets are served by the same WSGI process. No JavaScript package install is required.

---

</details>

## 🎨 Padrões de Projeto Aplicados

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

Os padrões descrevem fronteiras de código existentes.

| Padrão | Onde | Motivo |
| --- | --- | --- |
| Service layer | mes_platform/service.py · ManufacturingService | Keeps transaction boundaries and production rules together. |
| Repository boundary | mes_platform/database.py · Database | Owns connections, schema, transactions, integrity and backup. |
| Adapter | mes_platform/simulator.py · LocalEquipmentSimulator | Maps local simulated work to telemetry and machine state. |
| Policy matrix | mes_platform/security.py · ROLE_PERMISSIONS | Makes role capabilities explicit at the API boundary. |
| Dependency composition | mes_platform/api.py · ManufacturingApplication | Composes persistence and services for WSGI. |
| State journal | service.py and database.py | Commits state transitions with business audit records. |

Paths and symbols above exist in this repository.

---

</details>

## 📁 Estrutura do Projeto

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

```text
manufacturing-execution-platform/  # local MES/QMS/PLM workbench
+-- mes_platform/  # first-party application package
|   +-- api.py  # WSGI API and authorization boundary
|   +-- database.py  # SQLite schema, WAL and transactions
|   +-- dispatch.py  # finite-capacity operation planning
|   +-- material_quality.py  # supplier receipt and inspection disposition
|   +-- inventory_control.py  # cycle counts and stock movement journal
|   +-- oee.py  # availability, performance and quality calculations
|   +-- plm_changes.py  # staged BOM and routing revision edits
|   +-- inspection_plans.py  # controlled inspection specifications
|   +-- inspection_gates.py  # enforce recorded final inspection evidence
|   +-- engineering_impact.py  # consultative ECO impact analysis
|   +-- execution_reconciliation.py  # diagnose operation inconsistencies
|   +-- quality_containment.py  # material investigation and genealogy
|   +-- capa_effectiveness.py  # follow-up sampling and independent decision
|   +-- preventive_maintenance.py  # simulated recurring maintenance plans
|   +-- shelf_life.py  # material expiry outlook and pending demand
|   +-- metrology.py  # calibration events and potential impact reviews
|   +-- readiness.py  # production order readiness snapshot
|   +-- security.py  # passwords, sessions and roles
|   +-- seed.py  # synthetic starter catalog
|   +-- server.py  # loopback server and command-line entrypoint
|   +-- service.py  # MES, QMS and PLM transactions
|   +-- simulator.py  # local telemetry and maintenance adapter
|   +-- suppliers.py  # supplier approval, scope and scorecards
|   +-- scrap.py  # independently approved material disposal
|   +-- shift_handover.py  # shift snapshot and pending work
|   +-- spc.py  # inspection statistics and control signals
|   +-- traceability.py  # serial and material genealogy
|   +-- validation.py  # API and domain input checks
|   +-- work_instructions.py  # route acknowledgement gate
|   +-- web/  # packaged browser workbench
|       +-- app.js  # browser API client and actions
|       +-- index.html  # screens and input forms
|       +-- styles.css  # responsive interface styles
+-- tests/  # standard-library unittest suites
|   +-- test_api.py  # WSGI contracts and role permissions
|   +-- test_dispatch.py  # capacity and schedule authorization
|   +-- test_domain_controls.py  # domain controls and persistence
|   +-- test_material_quality.py  # receiving, inspection and disposition
|   +-- test_plm_changes.py  # ECO line review and revision publication
|   +-- test_inspection_plans.py  # plan approval and sample evaluation
|   +-- test_inspection_gates.py  # controlled inspection release gates
|   +-- test_engineering_impact.py  # ECO impact analysis
|   +-- test_execution_reconciliation.py  # operation consistency diagnostics
|   +-- test_quality_containment.py  # material investigation lifecycle
|   +-- test_capa_effectiveness.py  # follow-up evidence and decision
|   +-- test_preventive_maintenance.py  # simulated preventive cycles
|   +-- test_shelf_life.py  # expiry outlook and demand snapshot
|   +-- test_metrology.py  # calibration history and impact review
|   +-- test_readiness.py  # order blocker snapshots
|   +-- test_scale_audit.py  # audit counting and exclusion rules
|   +-- test_inventory_control.py  # warehouse counts and movement audit
|   +-- test_security.py  # credential and session rules
|   +-- test_suppliers.py  # supplier qualification and performance
|   +-- test_scrap.py  # material disposal controls
|   +-- test_shift_handover.py  # operational shift handover
|   +-- test_spc.py  # inspection analysis and capability
|   +-- test_work_instructions.py  # acknowledgement and revision gates
|   +-- test_workflow.py  # production-to-release workflow
+-- tools/  # reproducible project utilities
|   +-- audit_scale.py  # exact source inventory and line thresholds
|   +-- render_readmes.py  # synchronized EN/PT/ES guide generator
+-- pyproject.toml  # packaging and CLI metadata
+-- IMPLEMENTATION_PLAN.md  # implementation status and counts
+-- README.md  # English guide
+-- README_PT.md  # Portuguese guide
+-- README_ES.md  # Spanish guide
```

The browser assets are packaged inside mes_platform and are served by the local API process.

---

</details>

## 📦 Módulos do Sistema

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

### api.py · HTTP adapter
Rotas WSGI, JSON, arquivos estáticos e autorização por função.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Compose application | create_application(path, seed) | Builds database and focused services. |
### service.py · domain transactions
Regras de produção, qualidade, manutenção e engenharia.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Create and release orders | create_order() · release_order() | Checks revision, route, station, operator and shift. |
### plm_changes.py - engineering change lines
As propostas ECO registram edicoes revisadas de BOM e roteiro em uma nova revisao imutavel.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Stage a line edit | EngineeringChangePlanner.stage() | Validates ADD, UPDATE and REMOVE against the exact source revision. |
### database.py · SQLite
Esquema, WAL, conexões, transações e backup.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Initialize schema | Database.initialize() | Creates 36 core tables; fourteen service-owned tables cover additional operational controls. |
### security.py · access controls
Senhas, sessões e permissões por função.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Hash passwords | PasswordHasher | Uses per-user salt and scrypt. |
### simulator.py · local connectors
Telemetria e ponte de manutenção sem chamadas de rede aos equipamentos.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Generate cycle event | LocalEquipmentSimulator | Produces deterministic synthetic operation metrics. |
### traceability.py · genealogy
Rastreio de serial acabado e histórico direto de lote de material.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Trace finished serial | by_serial(serial_number) | Joins product, revision, order and lot. |
### oee.py · effectiveness
Cálculos de disponibilidade, desempenho, qualidade e OEE.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Calculate station factors | OeeService | Derives bounded ratios from local production facts. |
### validation.py · input boundary
Validação de código, texto, número, data, medição e bearer.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Validate codes | code(value, field) | Normalizes and bounds domain identifiers. |
### seed.py · synthetic cell
Produto, inventário, recursos e contas locais para a demonstração.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Define baseline product | FLOW-100 revision A | Creates a released synthetic engineering revision. |
### work_instructions.py · controlled documents
Confirmação do operador vinculada à revisão e etapa do roteiro.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Open next instruction | next_for_order(order_id) | Returns the current route step, approved revision, content and safety notes. |
### dispatch.py - finite-capacity planning
Alocacoes persistentes de operacoes verificadas contra capacidade, habilidade e horarios do turno.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Plan route operations | DispatchService.create() | Validates order revision, station, date and local shift window. |
| Reserve capacity | shift capacity and resource overlap | Prevents station/operator collisions and excess planned units. |
### material_quality.py - incoming inspection
Recebimentos de fornecedores aguardam quarentena, inspecao e reinspecao com historico.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Receive supplier lot | MaterialQualityService.receive() | Uses BOM item definitions and creates a segregated lot. |
### suppliers.py - supplier quality
Cadastro, qualificacao por item e desempenho de fornecedor ligado aos lotes recebidos.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Register supplier | SupplierService.register() | Creates NEW suppliers with risk and actor evidence; it does not grant approval. |
| Assess item scope | assess(supplier_code, payload) | Requires released BOM items, bounded evidence and an unexpired date. |
### inventory_control.py - warehouse control
Historico de localizacao, contagens fisicas serializadas e ajustes de saldo ligados aos lotes.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Move stock | move_lot(lot_code, payload) | Moves the available balance and preserves source, destination, actor and reason. |
| Open cycle count | open_cycle_count(lot_code) | Snapshots quantity and location; one open count locks that lot. |
### web/ · browser workbench
Telas HTML, CSS e JavaScript servidas pela API local.

| Responsabilidade | Ponto de entrada / registro | Contrato |
| --- | --- | --- |
| Show cell status | Dashboard view | Displays OEE, orders, quality alerts, stations and connectors. |
| Create and execute orders | Production view | Role-aware actions call the order API. |
### Additional operational controls
InspectionPlanService stages and independently approves revision-specific inspection specifications. Sample evaluation is a preview; recorded final inspections are linked to an approved plan and all required characteristics must pass before release. EngineeringImpactService estimates the possible effects of a proposed change, without reserving resources. ExecutionReconciliationService reports differences in aggregate operation quantities. MaterialContainmentService tracks investigations and affected genealogy, without blocking stock. CapaEffectivenessService tracks follow-up evidence and independent decisions. PreventiveMaintenanceService schedules simulated local maintenance tickets. ShelfLifeService forecasts expiry and unissued demand without allocation. MetrologyService records calibration history and potential station/date impacts; a review must be closed before restoring a failed instrument. ReadinessService gives a point-in-time explanation of order blockers without reserving materials.
Scrap requests require independent quality approval before stock is reduced. Shift handovers capture a snapshot, pending actions, publication and independent acceptance. Inspection analysis calculates individuals and moving range estimates, capability and signals for a consistent product revision and specification.

| Component | API | Permission |
| --- | --- | --- |
| Material scrap | POST /api/material-lots/{lot}/scrap-requests; POST /api/scrap-requests/{code}/decision | inventory.manage; material.inspect |
| Shift handover | /api/shift-handovers and actions items, publish, acknowledge | schedule.read, schedule.manage, production.execute |
| SPC inspection analysis | GET /api/spc/characteristics; GET /api/spc/chart | quality.read |


---

</details>

## 💼 Regras de Negócio

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

### Planejamento e controle de revisão
| # | Regra | Aplicação |
| --- | --- | --- |
| BR-01 | Orders snapshot the current released revision. | Order creation stores revision, route and BOM context. |
| BR-02 | A work order starts at the first route station; dispatch reserves shift resources. | Creation checks schedule capacity; released BOM quantities exclude quarantined materials. |
| BR-03 | An order cannot execute before material issue. | Operation service checks order and material states. |
| BR-04 | Material issue follows FIFO and route steps require instruction acknowledgement. | One transaction records issues; the operation gate checks the current instruction digest. |

A regra é validada dentro da transação do serviço correspondente.

### Execução e qualidade do produto
| # | Regra | Aplicação |
| --- | --- | --- |
| BR-06 | Inspection limits determine pass or fail inclusively. | The measured value is compared with both stored limits. |
| BR-07 | A failed inspection opens NC and holds its lot. | Inspection and containment commit together. |
| BR-08 | An open NC blocks more work and final release. | Production and release check quality holds. |

A regra é validada dentro da transação do serviço correspondente.

### Governança e equipamentos
| # | Regra | Aplicação |
| --- | --- | --- |
| BR-11 | Engineering changes need approval before release. | Revision publication has a separate transition. |
| BR-12 | Machine events are simulated only. | The connector tags LOCAL_SIMULATOR and has no PLC write. |
| BR-13 | Role capabilities guard reads and actions. | The API checks capability for protected routes. |

A regra é validada dentro da transação do serviço correspondente.


---

</details>

## ✅ Requisitos Funcionais

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

| ID | Requisito | Prioridade | Estado |
| --- | --- | --- | --- |
| RF-01 | Authenticate users, enforce role permissions, and revoke sessions at logout | 🔴 Alta | ✅ Implementado |
| RF-02 | Create and release an order after revision and resource checks | 🔴 Alta | ✅ Implementado |
| RF-03 | Issue BOM material FIFO and roll back shortages | 🔴 Alta | ✅ Implementado |
| RF-04 | Simulate sequential route operations after the operator accepts each current instruction | 🔴 Alta | ✅ Implementado |
| RF-05 | Record downtime against station and order | 🔴 Alta | ✅ Implementado |
| RF-06 | Calculate OEE from availability, performance and quality | 🔴 Alta | ✅ Implementado |
| RF-07 | Capture inspections, open NC on failure, and hold the affected lot | 🔴 Alta | ✅ Implementado |
| RF-08 | Create and verify corrective and preventive action | 🔴 Alta | ✅ Implementado |
| RF-09 | Require verified CAPA before reinspection | 🔴 Alta | ✅ Implementado |
| RF-10 | Release compliant lot and assign serial numbers | 🔴 Alta | ✅ Implementado |
| RF-11 | Trace serial to order, materials, operations and inspection | 🔴 Alta | ✅ Implementado |
| RF-12 | Trace consumed material lot to affected orders | 🔴 Alta | ✅ Implementado |
| RF-13 | Propose, review, approve and publish BOM and routing revisions | 🔴 Alta | ✅ Implementado |
| RF-14 | Record calibration and maintenance completion | 🔴 Alta | ✅ Implementado |
| RF-15 | Plan dispatch against shift capacity and resource conflicts | 🟡 Média | ✅ Implementado |
| RF-16 | Quarantine, inspect and release supplier material | 🟡 Média | ✅ Implementado |
| RF-17 | Register suppliers, assess item scope and suspend approval | 🟡 Média | ✅ Implementado |
| RF-18 | Move stock, snapshot a cycle count and reconcile variances | 🟡 Média | ✅ Implementado |
| RF-19 | Run one end-to-end recovery demonstration | 🟡 Média | ✅ Implementado |

A demonstração completa está disponível ao administrador; ações individuais continuam protegidas por função.

---

</details>

## ⚡ Requisitos Não Funcionais

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

| ID | Categoria | Requisito | Meta |
| --- | --- | --- | --- |
| NFR-01 | 🔐 Security | Passwords use salted scrypt hashes. | No plaintext password stored. |
| NFR-02 | 🔐 Security | Opaque tokens are stored by digest. | 12-hour session lifetime. |
| NFR-03 | 🔐 Security | Mutating login checks same origin. | Cross-origin login rejected. |
| NFR-04 | 🔐 Security | The local server refuses non-loopback hosts. | No remote mode. |
| NFR-05 | 🧾 Integrity | Business and audit changes commit together. | SQLite transaction. |
| NFR-06 | 🧾 Integrity | Material shortage rolls back partial issue. | No partial BOM issue. |
| NFR-07 | 🧪 Validation | Numeric values reject NaN and range errors. | Domain error returned. |
| NFR-08 | 🧪 Validation | JSON request bodies have a size limit. | 64 KiB. |
| NFR-09 | 🗄️ Persistence | SQLite uses WAL and integrity inspection. | Local durable file. |
| NFR-10 | 📡 Isolation | Machine simulation has no external device calls. | Reported policy false. |
| NFR-11 | ♿ Accessibility | Forms use labels and status regions. | Keyboard-operable controls. |
| NFR-12 | 📱 Layout | The UI adapts to narrow screens. | Responsive CSS. |

Targets describe the local implementation and do not claim a certification or benchmark.

---

</details>

## 🗄️ Modelo de Dados

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

### Entity-Relationship Diagram
The schema is initialized by Database.initialize() and uses foreign keys for production genealogy.

```mermaid
erDiagram
  PRODUCTS ||--o{ ENGINEERING_REVISIONS : controls
  ENGINEERING_REVISIONS ||--o{ BOM_ITEMS : defines
  ENGINEERING_REVISIONS ||--o{ ROUTING_STEPS : defines
  ENGINEERING_CHANGES ||--o{ ENGINEERING_CHANGE_LINES : stages
  PRODUCTS ||--o{ WORK_ORDERS : ordered
  WORK_ORDERS ||--o{ LOTS : produces
  LOTS ||--o{ SERIALS : contains
  SUPPLIERS ||--o{ SUPPLIER_QUALIFICATIONS : assessed
  SUPPLIERS ||--o{ MATERIAL_LOTS : provides
  MATERIAL_LOTS ||--o{ INVENTORY_MOVEMENTS : moved_or_issued
  MATERIAL_LOTS ||--o{ INVENTORY_CYCLE_COUNTS : counted
  WORK_ORDERS ||--o{ INVENTORY_MOVEMENTS : issues
  MATERIAL_LOTS ||--o{ MATERIAL_QUALITY_RECORDS : inspected
  WORK_ORDERS ||--o{ CONSUMPTIONS : issues
  MATERIAL_LOTS ||--o{ CONSUMPTIONS : supplies
  WORK_ORDERS ||--o{ OPERATION_RECORDS : records
  STATIONS ||--o{ OPERATION_RECORDS : performs
  WORK_ORDERS ||--o{ INSPECTIONS : checks
  INSPECTIONS ||--o| NONCONFORMITIES : may_open
  NONCONFORMITIES ||--o{ CAPA_ACTIONS : corrected_by
  WORK_ORDERS ||--o{ STATE_TRANSITIONS : changes
  WORK_ORDERS ||--o{ WORK_INSTRUCTION_ACKNOWLEDGEMENTS : requires
  WORK_ORDERS ||--o{ DISPATCH_ASSIGNMENTS : scheduled_as
  SHIFTS ||--o{ DISPATCH_ASSIGNMENTS : reserves
  STATIONS ||--o{ DISPATCH_ASSIGNMENTS : reserves
  OPERATORS ||--o{ DISPATCH_ASSIGNMENTS : assigned
  WORK_INSTRUCTIONS ||--o{ WORK_INSTRUCTION_ACKNOWLEDGEMENTS : acknowledged_for
  PRODUCTS { text code PK
    text current_revision
  }
  ENGINEERING_CHANGE_LINES { text id PK
    text scope
    text action
    text before_snapshot
    text proposed_snapshot
  }
  ENGINEERING_REVISIONS { text id PK
    text product_code FK
    text revision
    text state
  }
  WORK_ORDERS { text id PK
    text order_code
    text product_code FK
    integer quantity
    text state
  }
  LOTS { text id PK
    text order_id FK
    text state
  }
  INSPECTIONS { text id PK
    text order_id FK
    real measured_value
    text outcome
  }
  CAPA_ACTIONS { text id PK
    text nonconformity_id FK
    text state
  }
  WORK_INSTRUCTION_ACKNOWLEDGEMENTS { text id PK
    text route_step_id FK
    text instruction_id FK
    text operator_id FK
    text content_digest
  }
  DISPATCH_ASSIGNMENTS { text id PK
    text order_id FK
    text shift_id FK
    text station_id FK
    text operator_id FK
    text state
  }
  MATERIAL_QUALITY_RECORDS { text id PK
    text material_lot_id FK
    integer inspection_number
    real measured_value
    text outcome
    text inspector
  }
```

| Data group | Stored records | Key linkage |
| --- | --- | --- |
| Product definition | products, engineering_revisions, bom_items, routing_steps, work_instructions | Product and revision keys preserve controlled context. |
| Production execution | work_orders, lots, serials, consumptions, operation_records | Orders join route output, material and finished genealogy. |
| Resource calendar | stations, operators, shifts, operator_schedules, dispatch_assignments | Checks capacity, skill, overlaps and work windows. |
| Quality | inspections, nonconformities, capa_actions, calibrations | Inspection drives hold, CAPA and release gates. |
| Machine and maintenance | telemetry, machine_transitions, downtime_events, maintenance_tickets | Events point to station and, where available, order. |
| Governance | audit_events, state_transitions, engineering_changes, engineering_change_lines, sessions | Actor and lifecycle history are persisted. |

| Persistence property | Implementation |
| --- | --- |
| Database | SQLite file selected by --database or MES_DATABASE. |
| Journal | WAL mode and short-lived connection contexts. |
| Atomicity | Domain changes and audit rows share a transaction. |
| Backup | Refuses overwrite and checks SQLite integrity. |
| Input boundary | API validates content type, body length and field values. |

| Controlled instructions | work_instructions, work_instruction_acknowledgements | Operator acceptance binds the route step, revision and content digest. |
| Incoming material quality | material_quality_records | Each sample and reinspection stays linked to its supplier lot and supplier record. |
| Supplier quality | suppliers, supplier_qualifications | Scope, expiration, suspension and evidence control future receipts. |
| Inventory control | inventory_movements, inventory_cycle_counts | Snapshots, location moves, variances and order issues retain provenance. |
| Dispatch | dispatch_assignments | Each planned route step reserves shift capacity, station time and an operator. |
| Engineering changes | engineering_changes, engineering_change_lines | Reviewed before/proposed snapshots apply to a new revision; prior orders keep their captured revision. |

The application creates 50 tables: 36 core and fourteen service-owned tables. The diagram focuses on genealogy, quality containment and controlled instruction acceptance; schedule, dispatch, supplier approval, cycle counts, material inspection, calibration, audit, session and connector records use the same database.

---

</details>

## 🔄 Fluxos do Sistema

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

### Execução da ordem e consumo de material
A liberação verifica recursos. O consumo de material ocorre antes da execução do roteiro.

```mermaid
sequenceDiagram
  autonumber
  actor 🧑 as Planner
  participant 🖥️ as Browser
  participant 🔐 as API
  participant ⚙️ as Service
  participant 🗄️ as SQLite
  🧑->>🖥️: Create and release order
  🖥️->>🔐: POST order action
  🔐->>⚙️: authorize and validate
  ⚙️->>🗄️: commit order and audit state
  🖥️->>🔐: Consume BOM
  🔐->>⚙️: check FIFO lot availability
  ⚙️->>🗄️: consume all items atomically
  🖥️->>🔐: Simulate next operation
  ⚙️->>🗄️: write output, telemetry and transition
```

### Falha de inspeção e recuperação
A medição reprovada e o bloqueio do lote são confirmados juntos. CAPA verificada é obrigatória antes da reinspeção.

```mermaid
flowchart TD
  A[Record inspection measurement] --> B{Within limits?}
  B -->|yes| C[Store PASS result]
  B -->|no| D[Store FAIL result]
  D --> E[Open nonconformity]
  E --> F[Place lot on HOLD]
  F --> G[Create CAPA action]
  G --> H[Quality records verification evidence]
  H --> I{CAPA verified?}
  I -->|no| G
  I -->|yes| J[Record REINSPECTION]
  J --> K{Pass and other gates clear?}
  K -->|yes| L[Release lot and serials]
  K -->|no| F
```

### Simulador local e evento de manutenção
O conector não chama API de máquina. Uma leitura de limite pode abrir chamado local de manutenção.

```mermaid
stateDiagram-v2
  [*] --> READY
  READY --> RUNNING: simulate operation
  RUNNING --> COMPLETE: operation recorded
  RUNNING --> STOPPED: simulated downtime
  COMPLETE --> READY: next route step
  STOPPED --> READY: resume locally
  READY --> TICKET_OPEN: threshold event
  TICKET_OPEN --> TICKET_CLOSED: maintenance resolution
  note right of RUNNING: All commands are simulation only
```

### Liberação de mudança de engenharia
A publicação de engenharia é uma transição separada. Ordens existentes mantêm sua revisão capturada.

```mermaid
sequenceDiagram
  autonumber
  actor 🧑‍🔧 as Engineer
  participant 🖥️ as Browser
  participant ⚙️ as Service
  participant 🗄️ as SQLite
  🧑‍🔧->>🖥️: Propose engineering change
  🖥️->>⚙️: create change record
  ⚙️->>🗄️: store DRAFT and audit event
  🧑‍🔧->>🖥️: Approve change
  ⚙️->>🗄️: record approval transition
  🧑‍🔧->>🖥️: Release change
  ⚙️->>🗄️: publish revision and transition
  🗄️-->>🖥️: updated released revision
```


---

</details>

## 🔐 Segurança

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

### Controles Implementados
| Controle | Implementação | Efeito |
| --- | --- | --- |
| Armazenamento de senha | security.py usa scrypt com sal individual. | Leitura do banco não revela a senha. |
| Sessão opaca | Bearer aleatório armazenado por resumo e expiração. | Logout revoga a sessão. |
| Autorização por função | Sete funções mapeiam capacidades explícitas. | Chamadas negadas retornam 403. |
| Validação de entrada | validation.py verifica tipos, limites e controles. | Entrada inválida é rejeitada antes da mutação. |
| Login da mesma origem | Login valida Origin e Host. | Login entre origens é rejeitado. |
| Limite do corpo | JSON limitado a 64 KiB. | Corpos grandes falham com segurança. |
| Cabeçalhos | CSP, no-store e nosniff são configurados. | Limita cache e incorporação no navegador. |
| Loopback | CLI aceita localhost e IPs de loopback. | Esta CLI não cria modo remoto. |

### Limitações de Segurança Conhecidas
> [!WARNING]
> Esta demonstração atende uma estação local. Contas semeadas e HTTP local não são identidade ou desenho de rede de produção.

| Limitação | Risco | Mitigação |
| --- | --- | --- |
| Sem terminação TLS | HTTP simples no loopback. | Manter acesso na mesma máquina. |
| Senhas de demonstração | Senhas semeadas são públicas e sintéticas. | Trocar identidades antes de uso compartilhado. |
| Banco local único | SQLite não é replicado entre fábricas. | Projetar armazenamento gerenciado. |
| Sem provedor de identidade | Autenticação local. | Integrar identidade revisada antes de acesso remoto. |
| Sem protocolo PLC | Dados de máquina são simulados. | Validar adaptadores do fabricante separadamente. |
| Sem assinatura inviolável | Histórico são registros de aplicação. | Usar log protegido externo quando necessário. |

No real credentials are embedded. Demo passwords are synthetic and local only.

---

</details>

## 🚀 Instalação & Execução

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

### Prerequisites
Install Python 3.11 or newer and use a modern browser. Runtime dependencies are empty; setuptools >=68 is the declared build requirement.

```powershell
# Enter the project directory
Set-Location manufacturing-execution-platform

# Check Python version
python --version
```

### Build
Build a wheel without installing runtime packages:

```powershell
# Build with the configured setuptools backend
python -m pip wheel --no-deps . --wheel-dir .\dist
```

### Execution
The default database path is data/manufacturing-execution.sqlite3; starter data is seeded on first launch.

```powershell
# Start the browser interface and API on loopback
python -m mes_platform.server serve --host 127.0.0.1 --port 8080

# Browse to http://127.0.0.1:8080
# The CLI refuses non-loopback host values
```

### Demo accounts
| Username | Role | Synthetic password |
| --- | --- | --- |
| admin | Administrator | admin-demo-2026 |
| planner | Production planning | planner-demo-2026 |
| operator | Shop-floor execution | operator-demo-2026 |
| quality | Quality inspection | quality-demo-2026 |
| engineer | Engineering changes | engineer-demo-2026 |
| maintenance | Maintenance tickets | maintenance-demo-2026 |
| auditor | Read-only audit | auditor-demo-2026 |

These public synthetic identities are only for this local exercise.

### CLI targets
| Command | Purpose | Result |
| --- | --- | --- |
| python -m mes_platform.server serve | Start local browser and API. | Loopback HTTP server. |
| python -m mes_platform.server seed | Initialize schema and synthetic catalog. | JSON summary. |
| python -m mes_platform.server doctor | Check data and simulation policy. | JSON readiness report. |
| python -m mes_platform.server audit-scale | Run reproducible source inventory. | Paths and threshold result. |
| python -m unittest discover -s tests -v | Run the test suite. | Test result and exit code. |

### Build configuration
| Setting | Value | Source |
| --- | --- | --- |
| Backend | setuptools.build_meta | pyproject.toml |
| Requirement | setuptools>=68 | pyproject.toml |
| Project version | 0.1.0 | pyproject.toml |
| Runtime packages | None | pyproject.toml |
| CLI command | forgeline | project.scripts |

SQLite uses Python standard library. No database daemon or machine service is needed.

---

</details>

## 🧪 Testes Automatizados

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

### Test Architecture
Tests use disposable SQLite databases and call the same services and WSGI authorization boundary as browser routes.

```mermaid
flowchart LR
  U[unittest runner] --> API[test_api.py]
  U --> DOM[test_domain_controls.py]
  U --> SEC[test_security.py]
  U --> FLOW[test_workflow.py]
  U --> DISPATCH[test_dispatch.py]
  API --> APP[create_application]
  DOM --> DB[(temporary SQLite)]
  SEC --> AUTH[SessionManager]
  FLOW --> SVC[ManufacturingService]
  DISPATCH --> SLOT[DispatchService]
  U --> PLM[test_plm_changes.py]
  PLM --> ECO[EngineeringChangePlanner]
  MATQ --> DB[(temporary SQLite)]
  U --> SUP[test_suppliers.py]
  SUP --> VENDOR[SupplierService]
  VENDOR --> DB
  U --> INV[test_inventory_control.py]
  INV --> STOCK[InventoryControlService]
  STOCK --> DB
  SLOT --> DB
  SVC --> DB
```

| Test file | Coverage | Main evidence |
| --- | --- | --- |
| tests/test_api.py | WSGI contract, origin checks, body limits and role authorization. | Headers, sign-in/out, role denial and demo restriction. |
| tests/test_domain_controls.py | Validation, engineering, maintenance, audit and persistence. | State transitions, simulator tags and verified backups. |
| tests/test_security.py | Password encoding, session expiry and capability matrix. | No plaintext credentials and correct authorization. |
| tests/test_workflow.py | Production-to-quality recovery and genealogy. | FAIL, NC, CAPA, PASS, release and material trace. |
| tests/test_work_instructions.py | Controlled instruction acceptance and route gate. | Revision digest, operator match, audit and re-acknowledgement. |
| tests/test_dispatch.py | Dispatch validation and WSGI permissions. | Capacity, route fit, overlaps, transitions and planner access. |
| tests/test_material_quality.py | Supplier receipt, incoming inspection and disposition. | Quarantine gating, supplier genealogy, history and role separation. |
| tests/test_suppliers.py | Qualification, suspension, scope and scorecards. | Expiry enforcement, lifecycle audit and role separation. |
| tests/test_inventory_control.py | Stock moves, cycle counts and physical variance. | Stale snapshots, issue locks, movement ledger and role separation. |
| tests/test_plm_changes.py | ECO BOM and routing lines, approval and release. | Preview snapshots, stale source rejection, route validation and role enforcement. |

### Running the Tests
Run the full standard-library suite from project root:

```powershell
# Run all automated tests
python -m unittest discover -s tests -v

# Check Python syntax
python -m compileall -q mes_platform tests tools

# List every counted source file
python tools/audit_scale.py
```

### Manual acceptance checklist
| Check | Action | Expected result |
| --- | --- | --- |
| Sign in | Sign in as admin. | Dashboard shows role and synthetic sample data. |
| Release | Create then release a FLOW-100 order. | Order state and audit history change. |
| Issue | Consume order BOM. | Three material families issue from local lots. |
| Incoming material | Choose an approved supplier, receive its lot and record inspection evidence. | Supplier scope and expiry are checked before quarantine; only an in-date passing sample enters order issue. |
| Inventory count | Open a lot count, physically verify it and reconcile with a reason. | Active counts block issue and relocation; adjustments are actor-stamped in the movement journal. |
| Execute | Read and acknowledge each route instruction, then simulate the operation. | Current instruction digest and route telemetry are recorded. |
| Dispatch | Plan and release a route slot with a qualified scheduled operator. | Capacity and station/operator conflicts are enforced. |
| Fail | Submit a measurement outside limits. | NC opens and the lot is held. |
| Recover | Create and verify CAPA, then reinspect in range. | NC closes after passing reinspection. |

Inventory controls lock a lot during physical counting and reject stale quantity or location snapshots.
The automated workflow suite executes these gates using a fresh database.

---

</details>

## 📊 Métricas & Monitoramento

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

| Codebase metric | Verified value | Counting method |
| --- | --- | --- |
| First-party source, tests, web and tools | 58 | audit_scale.py, excluding caches and build artifacts. |
| Files with at least 101 effective lines | 58 | Python tokenizer or nonblank noncomment source lines. |
| Files below 101 effective lines | 0 | Listed individually by the auditor. |
| Domain modules | 29 | Python modules in mes_platform. |
| Test suites | 24 | Python files in tests. |
| SQLite application tables | 50 | Database and service-owned tables. |
| Requested scale | 1,001 files, each at least 101 effective lines | Not met. |

| Runtime signal | Source | Interpretation |
| --- | --- | --- |
| /api/health | API and SQLite integrity report | Readiness and simulation-only mode. |
| /api/oee | OEE service | Factors derived from recorded production facts. |
| /api/connectors | Local connectors | Synthetic telemetry and maintenance bridge state. |
| /api/system/policy | Simulator policy | Confirms machine commands are disabled. |
| Audit events | SQLite audit_events | Actor and business action history. |
| State transitions | SQLite state_transitions | Entity lifecycle and actor. |

Diagnostic commands:

```powershell
# Seed the database before checking an empty path
python -m mes_platform.server seed --database .\data\manufacturing-execution.sqlite3

# Check readiness and record counts
python -m mes_platform.server doctor --database .\data\manufacturing-execution.sqlite3

# Reproduce exact source inventory
python -m mes_platform.server audit-scale

# Export JSON inventory
python tools/audit_scale.py --json
```

| Result | Meaning |
| --- | --- |
| HTTP 200 | Request completed. |
| HTTP 400 | Malformed JSON or invalid domain input. |
| HTTP 401 | Missing, expired or revoked session. |
| HTTP 403 | Role lacks required capability. |
| HTTP 404 | Domain record does not exist. |
| HTTP 409 | State transition conflicts with current state. |
| HTTP 413 | Request exceeds 64 KiB. |
| HTTP 415 | Request content type is not JSON. |
| CLI exit 0 | Command succeeded; audit 0 means both scale gates passed. |
| CLI nonzero | Command failed or a scale gate is unmet. |

> [!IMPORTANT]
> The requested 1,001-file gate is not met. Inventory values are produced by a reproducible audit, not estimates.

---

</details>

## ⚠️ Limitações Conhecidas

<details>
<summary>▶️ <strong>Clique para expandir / recolher esta seção</strong></summary>

> [!IMPORTANT]
> This is a local simulator workbench, not a validated plant control or certified quality system.

| Categoria | Questão | Estado |
| --- | --- | --- |
| LM-01 | O servidor suportado atende apenas o loopback local. | ➕ Intentional |
| LM-02 | Não há comandos, leituras ou intertravamentos de PLC real. | ➕ Intentional |
| LM-03 | O login de exemplo usa contas locais semeadas. | ⚠️ Open |
| LM-04 | O projeto tem menos de 1.001 arquivos próprios de código. | ⚠️ Open |
| LM-05 | Os módulos não foram ampliados com duplicação artificial. | ➕ Intentional |
| LM-06 | O exemplo usa escala pequena e estática de turnos e operadores. | ⚠️ Open |
| LM-07 | A qualificacao de fornecedores e local; pedidos de compra e EDI nao estao incluidos. | ⚠️ Open |
| LM-08 | As estimativas SPC usam a amostra selecionada e exigem interpretacao do processo. | ⚠️ Open |

> [!TIP]
> The highest-value next step is to review plant identity, network, backup and equipment integration boundaries before adding real adapters.

---

</details>

---

<div align="center">

---

### 🏭 ForgeLine MES · QMS · PLM

*Make every production decision traceable.*

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square)](pyproject.toml) [![SQLite](https://img.shields.io/badge/SQLite-local-003B57?style=flat-square)](mes_platform/database.py) [![Simulation](https://img.shields.io/badge/Equipment-simulation%20only-orange?style=flat-square)](mes_platform/simulator.py) ![Source files](https://img.shields.io/badge/Source%20files-58-blue?style=flat-square)

<br/>

```text
"Build it. Measure it. Trace it."
"Keep the machine boundary safe and local."
```

</div>
