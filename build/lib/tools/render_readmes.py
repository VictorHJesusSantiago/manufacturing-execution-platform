"""Render synchronized, localized ForgeLine project documentation."""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.audit_scale import audit  # noqa: E402

FENCE = chr(96) * 3

LANGUAGES = {
    "en": {
        "file": "README.md", "summary": "Click to expand / collapse this section",
        "sections": ["📑 Table of Contents", "🌟 Overview", "🏗️ System Architecture", "🛠️ Technology Stack", "🎨 Design Patterns Applied", "📁 Project Structure", "📦 System Modules", "💼 Business Rules", "✅ Functional Requirements", "⚡ Non-Functional Requirements", "🗄️ Data Model", "🔄 System Flows", "🔐 Security", "🚀 Installation & Execution", "🧪 Automated Tests", "📊 Metrics & Monitoring", "⚠️ Known Limitations"],
        "groups": ["🏗️ System", "📦 Modules", "💼 Business", "📐 Design", "🔐 Security & Ops"],
        "overview": ["ForgeLine is a local-first manufacturing execution, quality and product lifecycle workbench.", "It combines order control, simulated equipment events and controlled product revision history in a browser interface backed by SQLite.", "The sample cell uses synthetic records. The WSGI server binds to loopback only, and machine events come from a deterministic local simulator."],
        "objectives": ["Keep released work tied to a product revision", "Issue required material lots atomically", "Record route steps against scheduled people and stations", "Measure availability, performance and quality from local records", "Hold product after a failed inspection", "Require verified CAPA before reinspection", "Release traceable serials after quality gates", "Keep every equipment interaction simulated"],
        "objective_details": ["Orders snapshot active engineering revision and route.", "BOM quantities issue from FIFO inventory or roll back together.", "Operator skills, schedules and station assignments are checked.", "OEE factors derive from production and downtime records.", "A failure opens an NC and places its lot on hold.", "Quality evidence is required before a new measurement clears the hold.", "Genealogy joins materials, orders, machines and inspections.", "The policy disables equipment commands and external connector calls."],
        "business_groups": ["Planning and revision control", "Execution and product quality", "Governance and equipment"],
        "flow_titles": ["Order execution and material issue", "Inspection failure and recovery", "Local simulator and maintenance event", "Engineering change release"],
        "headers": {"module": ["Responsibility", "Entry point / record", "Contract"], "business": ["#", "Rule", "Enforcement"], "functional": ["ID", "Requirement", "Priority", "Status"], "nfr": ["ID", "Category", "Requirement", "Target"], "security": ["Control", "Implementation", "Effect"], "limitations": ["Category", "Issue", "Status"]},
        "intro_modules": "Each module owns a concrete boundary. These tables list implemented entry points and the contracts expected by the local workbench.",
        "limitations": ["The supported server binds to the local loopback interface.", "No real PLC commands, reads or safety interlocks are implemented.", "The sample login uses seeded local demo accounts.", "The project has fewer than 1,001 first-party source files.", "Source modules are not expanded through artificial duplication.", "The sample uses a small static shift and operator schedule.", "No purchasing, supplier EDI or warehouse location management is included.", "Inspection records do not include a statistical SPC engine.", "The local app has no distributed job queue or high availability.", "The workbench does not claim an industry certification."],
    },
    "pt": {
        "file": "README_PT.md", "summary": "Clique para expandir / recolher esta seção",
        "sections": ["📑 Índice", "🌟 Visão Geral", "🏗️ Arquitetura do Sistema", "🛠️ Stack Tecnológica", "🎨 Padrões de Projeto Aplicados", "📁 Estrutura do Projeto", "📦 Módulos do Sistema", "💼 Regras de Negócio", "✅ Requisitos Funcionais", "⚡ Requisitos Não Funcionais", "🗄️ Modelo de Dados", "🔄 Fluxos do Sistema", "🔐 Segurança", "🚀 Instalação & Execução", "🧪 Testes Automatizados", "📊 Métricas & Monitoramento", "⚠️ Limitações Conhecidas"],
        "groups": ["🏗️ Sistema", "📦 Módulos", "💼 Negócio", "📐 Design", "🔐 Segurança & Operação"],
        "overview": ["ForgeLine é uma bancada local de execução da manufatura, qualidade e ciclo de vida do produto.", "Ela combina controle de ordens, eventos simulados de equipamentos e histórico controlado de revisões em uma interface web com persistência SQLite.", "A célula de exemplo usa dados sintéticos. O servidor WSGI atende somente no loopback, e eventos de máquina vêm do simulador determinístico local."],
        "objectives": ["Vincular ordens liberadas à revisão do produto", "Apontar lotes de materiais de forma atômica", "Registrar etapas com pessoas e estações programadas", "Medir disponibilidade, desempenho e qualidade", "Reter o produto após inspeção reprovada", "Exigir CAPA verificada antes da reinspeção", "Liberar seriais rastreáveis após barreiras de qualidade", "Manter simulada toda interação com equipamentos"],
        "objective_details": ["Ordens capturam a revisão e o roteiro ativos.", "Quantidades da lista usam FIFO ou são revertidas juntas.", "Habilidades, escalas e estações dos operadores são verificadas.", "Fatores de OEE vêm de produção e paradas registradas.", "Uma reprovação abre NC e bloqueia o lote.", "Qualidade registra evidência antes de uma nova medição liberar o bloqueio.", "Genealogia relaciona materiais, ordens, máquinas e inspeções.", "A política desativa comandos e chamadas externas de equipamentos."],
        "business_groups": ["Planejamento e controle de revisão", "Execução e qualidade do produto", "Governança e equipamentos"],
        "flow_titles": ["Execução da ordem e consumo de material", "Falha de inspeção e recuperação", "Simulador local e evento de manutenção", "Liberação de mudança de engenharia"],
        "headers": {"module": ["Responsabilidade", "Ponto de entrada / registro", "Contrato"], "business": ["#", "Regra", "Aplicação"], "functional": ["ID", "Requisito", "Prioridade", "Estado"], "nfr": ["ID", "Categoria", "Requisito", "Meta"], "security": ["Controle", "Implementação", "Efeito"], "limitations": ["Categoria", "Questão", "Estado"]},
        "intro_modules": "Cada módulo tem uma fronteira concreta. As tabelas listam pontos de entrada implementados e os contratos esperados pela bancada local.",
        "limitations": ["O servidor suportado atende apenas o loopback local.", "Não há comandos, leituras ou intertravamentos de PLC real.", "O login de exemplo usa contas locais semeadas.", "O projeto tem menos de 1.001 arquivos próprios de código.", "Os módulos não foram ampliados com duplicação artificial.", "O exemplo usa escala pequena e estática de turnos e operadores.", "Não há compras, EDI de fornecedores ou endereçamento de armazém.", "Registros de inspeção não incluem motor estatístico SPC.", "A aplicação local não tem fila distribuída nem alta disponibilidade.", "A bancada não declara certificação industrial."],
    },
    "es": {
        "file": "README_ES.md", "summary": "Haga clic para expandir / contraer esta sección",
        "sections": ["📑 Tabla de Contenidos", "🌟 Visión General", "🏗️ Arquitectura del Sistema", "🛠️ Stack Tecnológico", "🎨 Patrones de Diseño Aplicados", "📁 Estructura del Proyecto", "📦 Módulos del Sistema", "💼 Reglas de Negocio", "✅ Requisitos Funcionales", "⚡ Requisitos No Funcionales", "🗄️ Modelo de Datos", "🔄 Flujos del Sistema", "🔐 Seguridad", "🚀 Instalación & Ejecución", "🧪 Pruebas Automatizadas", "📊 Métricas & Monitoreo", "⚠️ Limitaciones Conocidas"],
        "groups": ["🏗️ Sistema", "📦 Módulos", "💼 Negocio", "📐 Diseño", "🔐 Seguridad y Operación"],
        "overview": ["ForgeLine es un puesto local de ejecución de manufactura, calidad y ciclo de vida del producto.", "Combina el control de órdenes, eventos simulados de equipos e historial controlado de revisiones en una interfaz web con persistencia SQLite.", "La celda de ejemplo usa datos sintéticos. El servidor WSGI escucha solo en loopback, y los eventos de máquina proceden del simulador local determinista."],
        "objectives": ["Vincular órdenes liberadas con la revisión del producto", "Consumir lotes de material de forma atómica", "Registrar pasos con personas y estaciones programadas", "Medir disponibilidad, rendimiento y calidad", "Retener el producto tras una inspección fallida", "Exigir CAPA verificada antes de reinspeccionar", "Liberar seriales trazables después de controles de calidad", "Mantener simulada toda interacción con equipos"],
        "objective_details": ["Las órdenes guardan la revisión y ruta activas.", "Las cantidades de la lista usan FIFO o se revierten juntas.", "Se validan habilidades, turnos y estaciones del operador.", "Los factores OEE derivan de producción y paradas registradas.", "Un fallo abre NC y bloquea el lote.", "Calidad registra evidencia antes de que otra medida retire el bloqueo.", "La genealogía relaciona materiales, órdenes, máquinas e inspecciones.", "La política desactiva comandos y llamadas externas a equipos."],
        "business_groups": ["Planificación y control de revisiones", "Ejecución y calidad del producto", "Gobierno y equipos"],
        "flow_titles": ["Ejecución de orden y consumo de material", "Fallo de inspección y recuperación", "Simulador local y evento de mantenimiento", "Liberación de cambio de ingeniería"],
        "headers": {"module": ["Responsabilidad", "Punto de entrada / registro", "Contrato"], "business": ["#", "Regla", "Aplicación"], "functional": ["ID", "Requisito", "Prioridad", "Estado"], "nfr": ["ID", "Categoría", "Requisito", "Meta"], "security": ["Control", "Implementación", "Efecto"], "limitations": ["Categoría", "Problema", "Estado"]},
        "intro_modules": "Cada módulo tiene un límite concreto. Las tablas enumeran puntos de entrada implementados y los contratos que espera el puesto local.",
        "limitations": ["El servidor compatible solo escucha en loopback local.", "No hay comandos, lecturas ni enclavamientos de PLC real.", "El acceso de ejemplo usa cuentas locales sembradas.", "El proyecto tiene menos de 1.001 archivos propios de código.", "Los módulos no se ampliaron mediante duplicación artificial.", "El ejemplo usa turnos y operadores pequeños y estáticos.", "No hay compras, EDI de proveedores ni ubicaciones de almacén.", "Los registros no incluyen motor estadístico SPC.", "La aplicación local no tiene cola distribuida ni alta disponibilidad.", "El puesto no declara certificación industrial."],
    },
}


LANGUAGES["en"]["limitations"][6] = "Supplier qualification is local; purchase orders and supplier EDI are not included."
LANGUAGES["pt"]["limitations"][6] = "A qualificacao de fornecedores e local; pedidos de compra e EDI nao estao incluidos."
LANGUAGES["es"]["limitations"][6] = "La calificacion de proveedores es local; no se incluyen pedidos ni EDI."
LANGUAGES["en"]["limitations"][7] = "SPC estimates use selected inspection samples and require process interpretation."
LANGUAGES["pt"]["limitations"][7] = "As estimativas SPC usam a amostra selecionada e exigem interpretacao do processo."
LANGUAGES["es"]["limitations"][7] = "Las estimaciones SPC usan la muestra seleccionada y requieren interpretar el proceso."


def table(headers: list[str], rows: list[list[object]]) -> list[str]:
    """Format Markdown rows with safe table delimiters."""
    safe = lambda value: str(value).replace("|", r"\|").replace("\n", " ")
    return ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"] + [
        "| " + " | ".join(safe(value) for value in row) + " |" for row in rows
    ]


def code(language: str, lines: list[str]) -> list[str]:
    """Wrap runnable examples with a Markdown code fence."""
    return [FENCE + language, *lines, FENCE]


def anchor(heading: str) -> str:
    """Make a heading slug while retaining language accents."""
    return re.sub(r"\s+", "-", re.sub(r"[^\w\s-]", "", heading.lower(), flags=re.UNICODE)).strip("-")


MODULES = [
    ("api.py · HTTP adapter", "WSGI routes, JSON parsing, static files and role authorization.", [
        ["Compose application", "create_application(path, seed)", "Builds database and focused services."],
        ["Serve browser", "GET /", "Returns the accessible HTML shell and security headers."],
        ["Sign in and out", "/api/auth/login · /api/auth/logout", "Same-origin login and opaque bearer session."],
        ["Browse domain records", "GET /api/{collection}", "Fixed collection allow-list with capability checks."],
        ["Execute work", "/api/orders/{id}/release · consume · simulate-next", "Each action requires its own role capability."],
        ["Read trace and OEE", "/api/traceability · /api/oee", "Returns genealogy and local efficiency measures."],
    ]),
    ("service.py · domain transactions", "Production, quality, maintenance and engineering business rules.", [
        ["Create and release orders", "create_order() · release_order()", "Checks revision, route, station, operator and shift."],
        ["Issue BOM material", "consume_materials()", "Issues FIFO inventory in one transaction."],
        ["Record route operation", "simulate_next_operation()", "Stores output, telemetry and state transitions."],
        ["Inspect production", "record_inspection()", "A failure opens NC and contains the lot."],
        ["Verify corrective action", "create_capa() · verify_capa()", "Requires action detail and verification evidence."],
        ["Publish revision", "create/approve/release engineering change", "Approval and publication remain distinct transitions."],
    ]),
    ("database.py · SQLite", "Schema, WAL configuration, connections, transactions and backup.", [
        ["Initialize schema", "Database.initialize()", "Creates 35 core tables; services add three tables."],
        ["Write atomic work", "Database.transaction()", "Commits domain and audit rows together."],
        ["Read records", "Database.read()", "Closes the connection when the context ends."],
        ["Check data file", "integrity_report() · counts()", "Reports SQLite integrity and table counts."],
        ["Create backup", "backup_to(path)", "Refuses overwrite and checks the backup integrity."],
        ["Journal lifecycle", "audit_events · state_transitions", "Captures actor, entity, time and before/after state."],
    ]),
    ("security.py · access controls", "Password storage, sessions and role capabilities.", [
        ["Hash passwords", "PasswordHasher", "Uses per-user salt and scrypt."],
        ["Issue session", "SessionManager.sign_in()", "Returns an opaque random bearer once."],
        ["Store only digest", "sessions table", "Persists token digest and expiry, not raw token."],
        ["Revoke session", "SessionManager.sign_out()", "Invalidates the digest at logout."],
        ["Check permission", "require_role(user, capability)", "Returns a forbidden domain error on denial."],
        ["Define seven roles", "ROLE_PERMISSIONS", "Admin, planner, operator, quality, engineer, maintenance and auditor."],
    ]),
    ("simulator.py · local connectors", "Equipment telemetry and maintenance bridge without network device calls.", [
        ["Generate cycle event", "LocalEquipmentSimulator", "Produces deterministic synthetic operation metrics."],
        ["Persist telemetry", "telemetry table", "Labels the source LOCAL_SIMULATOR."],
        ["Journal machine state", "machine_transitions table", "Marks each transition simulator_only."],
        ["Raise maintenance ticket", "local threshold bridge", "Creates or reuses an open station ticket."],
        ["Expose policy", "simulator_policy()", "Reports commands_sent_to_equipment as false."],
        ["Reject remote serving", "server.py loopback guard", "CLI accepts only localhost and loopback addresses."],
    ]),
    ("traceability.py · genealogy", "Finished serial trace and forward material-lot history.", [
        ["Trace finished serial", "by_serial(serial_number)", "Joins product, revision, order and lot."],
        ["Follow consumed materials", "serial material genealogy", "Lists consumed and supplier lot identifiers."],
        ["Follow operations", "operation_records", "Includes station and operator for route steps."],
        ["Review quality", "inspections, NC and CAPA", "Shows failure, hold, verification and reinspection."],
        ["Review machine events", "telemetry and transitions", "Returns simulated machine readings and state."],
        ["Trace material forward", "material_lot_history(lot_code)", "Finds impacted orders and finished products."],
    ]),
    ("oee.py · effectiveness", "Availability, performance, quality and OEE calculations.", [
        ["Calculate station factors", "OeeService", "Derives bounded ratios from local production facts."],
        ["Summarize cell", "summary()", "Aggregates recorded operation and downtime events."],
        ["Scope order measure", "order calculation", "Can calculate results for a single work order."],
        ["Handle no denominator", "zero-time guards", "Avoids division errors when no runtime is recorded."],
        ["Bound factor values", "ratio calculation", "Clamps components to valid proportion ranges."],
        ["Use local evidence", "operation_records · downtime_events", "No external historian is queried."],
    ]),
    ("validation.py · input boundary", "Identifier, text, numeric, date, measurement and bearer validation.", [
        ["Validate codes", "code(value, field)", "Normalizes and bounds domain identifiers."],
        ["Validate quantities", "integer() · number()", "Rejects non-finite and out-of-range values."],
        ["Validate inspection limits", "validate_measurement()", "Requires lower limit below upper limit."],
        ["Validate text", "text() · optional_text()", "Rejects control characters before normalization."],
        ["Validate session bearer", "validate_bearer()", "Accepts only the supported token structure."],
        ["Return clear domain errors", "DomainError subclasses", "API maps invalid, conflict, auth and missing record errors."],
    ]),
    ("seed.py · synthetic cell", "Repeatable demo product, inventory, resources and local accounts.", [
        ["Define baseline product", "FLOW-100 revision A", "Creates a released synthetic engineering revision."],
        ["Add material recipe", "Three BOM item families", "Stocks synthetic supplier lots."],
        ["Add operations", "OP-10 · OP-20 · OP-30", "Defines machining, assembly and final route."],
        ["Configure resources", "Stations, shifts, operators and schedules", "Supports order release validation."],
        ["Create demo accounts", "Seven local roles", "Uses public synthetic passwords for a local exercise."],
        ["Seed idempotently", "seed_database(database)", "Avoids duplicating the starter catalog."],
    ]),
    ("work_instructions.py · controlled documents", "Revision-bound operator acknowledgement and route-step release gate.", [
        ["Open next instruction", "next_for_order(order_id)", "Returns the current route step, approved revision, content and safety notes."],
        ["Resolve qualified operator", "_scheduled_operator()", "Matches live shift assignment, station and skill."],
        ["Record acknowledgement", "acknowledge(order_id, payload, actor)", "Requires explicit acceptance for the exact instruction and operator."],
        ["Detect changed content", "content_digest(instruction)", "Invalidates old acceptance after instruction text or safety notes change."],
        ["Review order evidence", "history(order_id)", "Lists acknowledgement revision, operator, actor and timestamp."],
        ["Block production", "simulate_next_operation()", "Requires current acceptance before simulated output."],
    ]),
    ("dispatch.py - finite-capacity planning", "Persistent route assignments checked against shift capacity, skill and time conflicts.", [
        ["Plan route operations", "DispatchService.create()", "Validates order revision, station, date and local shift window."],
        ["Reserve capacity", "shift capacity and resource overlap", "Prevents station/operator collisions and excess planned units."],
        ["Release or cancel slots", "release() - cancel()", "Revalidates mutable schedule facts and journals transitions."],
        ["Browse the dispatch board", "GET /api/dispatch", "Lists planned operations with date, route, station and operator."],
        ["Enforce planner access", "schedule.read - schedule.manage", "Separates read-only schedules from plan mutation."],
        ["Use browser schedule controls", "Production view", "Plan, publish or cancel assignments from the local workbench."],
    ]),
    ("material_quality.py - incoming inspection", "Supplier receipts remain quarantined until measured disposition and history-backed reinspection.", [
        ["Receive supplier lot", "MaterialQualityService.receive()", "Uses BOM item definitions and creates a segregated lot."],
        ["Inspect quarantined stock", "inspect(lot_code, payload)", "Validates inclusive limits and records inspector evidence."],
        ["Release or hold quantity", "QUARANTINE - HOLD - RELEASED", "Only passing, in-date inventory enters order issue."],
        ["Retain repeat results", "history(lot_code)", "Keeps failed samples and corrective reinspection evidence."],
        ["Review disposition queue", "GET /api/material-quality", "Filters material lots and reports the latest measurement."],
        ["Separate role controls", "inventory.receive - material.inspect", "Planning receives; quality alone disposes supplier stock."],
    ]),
    ("suppliers.py - supplier quality", "Registration, item-scoped qualification and measured supplier performance linked to received lots.", [
        ["Register supplier", "SupplierService.register()", "Creates NEW suppliers with risk and actor evidence; it does not grant approval."],
        ["Assess item scope", "assess(supplier_code, payload)", "Requires released BOM items, bounded evidence and an unexpired date."],
        ["Block a supplier", "suspend(supplier_code, reason)", "Prevents new receipts while preserving prior decisions and lots."],
        ["Enforce receipt gate", "require_qualified_for_item()", "Checks active status, current approval and material coverage inside receipt transaction."],
        ["Review assessment history", "GET /api/suppliers/{code}/qualifications", "Keeps approval, rejection, coverage, assessor and evidence."],
        ["Read lot performance", "GET /api/suppliers/{code}/scorecard", "Counts current lot dispositions and reports observed pass yield."],
    ]),
    ("inventory_control.py - warehouse control", "Location history, serialized physical counts and balance changes tied to material lots.", [
        ["Move stock", "move_lot(lot_code, payload)", "Moves the available balance and preserves source, destination, actor and reason."],
        ["Open cycle count", "open_cycle_count(lot_code)", "Snapshots quantity and location; one open count locks that lot."],
        ["Reconcile evidence", "reconcile_cycle_count(count_code, payload)", "Rejects stale snapshots and journals verified quantity variances."],
        ["Record production issue", "ORDER_ISSUE movement", "The MES consumption transaction records each stock decrement with its work order."],
        ["Read inventory history", "GET /api/inventory-movements", "Lists location moves, count adjustments and production issues."],
        ["Control adjustment access", "inventory.read - inventory.manage", "Planner manages stock; quality and auditors can inspect records."],
    ]),
    ("web/ · browser workbench", "HTML, CSS and JavaScript screens served by the local API process.", [
        ["Show cell status", "Dashboard view", "Displays OEE, orders, quality alerts, stations and connectors."],
        ["Create and execute orders", "Production view", "Role-aware actions call the order API."],
        ["Record inspection and CAPA", "Quality view", "Captures measurement and action evidence."],
        ["Review engineering and assets", "Engineering and maintenance views", "Lists revisions, instructions, tickets and readings."],
        ["Trace serial genealogy", "Traceability view", "Renders product and material history."],
        ["Adapt to workstation size", "styles.css", "Responsive layout with labeled form controls."],
    ]),
]


def module_section(lang: dict[str, object]) -> list[str]:
    """Render each domain module with its most important implemented behaviors."""
    rows = []
    for index, (name, purpose, operations) in enumerate(MODULES):
        translated = purpose
        if lang["file"] == "README_PT.md":
            translated = {
                "WSGI routes, JSON parsing, static files and role authorization.": "Rotas WSGI, JSON, arquivos estáticos e autorização por função.",
                "Production, quality, maintenance and engineering business rules.": "Regras de produção, qualidade, manutenção e engenharia.",
                "Schema, WAL configuration, connections, transactions and backup.": "Esquema, WAL, conexões, transações e backup.",
                "Password storage, sessions and role capabilities.": "Senhas, sessões e permissões por função.",
                "Equipment telemetry and maintenance bridge without network device calls.": "Telemetria e ponte de manutenção sem chamadas de rede aos equipamentos.",
                "Finished serial trace and forward material-lot history.": "Rastreio de serial acabado e histórico direto de lote de material.",
                "Availability, performance, quality and OEE calculations.": "Cálculos de disponibilidade, desempenho, qualidade e OEE.",
                "Identifier, text, numeric, date, measurement and bearer validation.": "Validação de código, texto, número, data, medição e bearer.",
                "Repeatable demo product, inventory, resources and local accounts.": "Produto, inventário, recursos e contas locais para a demonstração.",
                "Supplier receipts remain quarantined until measured disposition and history-backed reinspection.": "Recebimentos de fornecedores aguardam quarentena, inspecao e reinspecao com historico.",
                "Registration, item-scoped qualification and measured supplier performance linked to received lots.": "Cadastro, qualificacao por item e desempenho de fornecedor ligado aos lotes recebidos.",
                "Location history, serialized physical counts and balance changes tied to material lots.": "Historico de localizacao, contagens fisicas serializadas e ajustes de saldo ligados aos lotes.",
                "Persistent route assignments checked against shift capacity, skill and time conflicts.": "Alocacoes persistentes de operacoes verificadas contra capacidade, habilidade e horarios do turno.",
                "Revision-bound operator acknowledgement and route-step release gate.": "Confirmação do operador vinculada à revisão e etapa do roteiro.",
                "HTML, CSS and JavaScript screens served by the local API process.": "Telas HTML, CSS e JavaScript servidas pela API local.",
            }[purpose]
        elif lang["file"] == "README_ES.md":
            translated = {
                "WSGI routes, JSON parsing, static files and role authorization.": "Rutas WSGI, JSON, archivos estáticos y autorización por rol.",
                "Production, quality, maintenance and engineering business rules.": "Reglas de producción, calidad, mantenimiento e ingeniería.",
                "Schema, WAL configuration, connections, transactions and backup.": "Esquema, WAL, conexiones, transacciones y copia de seguridad.",
                "Password storage, sessions and role capabilities.": "Contraseñas, sesiones y permisos por rol.",
                "Equipment telemetry and maintenance bridge without network device calls.": "Telemetría y puente de mantenimiento sin llamadas de red a equipos.",
                "Finished serial trace and forward material-lot history.": "Trazabilidad del serial terminado e historial de lote de material.",
                "Availability, performance, quality and OEE calculations.": "Cálculos de disponibilidad, rendimiento, calidad y OEE.",
                "Identifier, text, numeric, date, measurement and bearer validation.": "Validación de código, texto, número, fecha, medida y bearer.",
                "Repeatable demo product, inventory, resources and local accounts.": "Producto, inventario, recursos y cuentas locales para la demo.",
                "Supplier receipts remain quarantined until measured disposition and history-backed reinspection.": "Las recepciones quedan en cuarentena hasta inspeccion, disposicion y reinspeccion documentadas.",
                "Registration, item-scoped qualification and measured supplier performance linked to received lots.": "Registro, calificacion por material y desempeno del proveedor vinculados a los lotes recibidos.",
                "Location history, serialized physical counts and balance changes tied to material lots.": "Historial de ubicaciones, conteos fisicos serializados y cambios de saldo asociados a los lotes.",
                "Persistent route assignments checked against shift capacity, skill and time conflicts.": "Asignaciones persistentes de ruta validadas contra capacidad, habilidades y conflictos horarios.",
                "Revision-bound operator acknowledgement and route-step release gate.": "Confirmación del operador ligada a revisión y paso de la ruta.",
                "HTML, CSS and JavaScript screens served by the local API process.": "Pantallas HTML, CSS y JavaScript servidas por la API local.",
            }[purpose]
        rows.extend([f"### {name}", translated, ""])
        visible_operations = operations[:1] if index in {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12} else operations[:2]
        rows.extend(table(lang["headers"]["module"], visible_operations))
        rows.extend([])
    return rows


def sections(locale: str, lang: dict[str, object], metrics: dict[str, object]) -> list[list[str]]:
    """Compose all seventeen synchronized sections."""
    pt, es = locale == "pt", locale == "es"
    labels = lang["sections"]
    anchors = [anchor(x) for x in labels]
    toc_rows = [
        [lang["groups"][0], f"[{labels[1]}](#{anchors[1]}) · [{labels[2]}](#{anchors[2]}) · [{labels[3]}](#{anchors[3]}) · [{labels[5]}](#{anchors[5]})"],
        [lang["groups"][1], f"[{labels[6]}](#{anchors[6]}) · [{labels[10]}](#{anchors[10]})"],
        [lang["groups"][2], f"[{labels[7]}](#{anchors[7]}) · [{labels[8]}](#{anchors[8]}) · [{labels[11]}](#{anchors[11]})"],
        [lang["groups"][3], f"[{labels[4]}](#{anchors[4]}) · [{labels[9]}](#{anchors[9]})"],
        [lang["groups"][4], f"[{labels[12]}](#{anchors[12]}) · [{labels[13]}](#{anchors[13]}) · [{labels[14]}](#{anchors[14]}) · [{labels[15]}](#{anchors[15]}) · [{labels[16]}](#{anchors[16]})"],
    ]
    overview = [*lang["overview"], "", "### 🎯 " + ("Objetivos do Sistema" if pt else "Objetivos del Sistema" if es else "System Objectives"), *table(["Objetivo", "Descrição"] if pt else ["Objetivo", "Descripción"] if es else ["Objective", "Description"], [[f"🎯 {a}", b] for a, b in zip(lang["objectives"], lang["objective_details"])])]
    arch = ["### Module Diagram" if not pt and not es else "### Diagrama de Módulos", "The browser client calls a local WSGI API, which authorizes the caller before domain services access SQLite or the local simulator." if not pt and not es else "O navegador chama uma API WSGI local, que autoriza o usuário antes dos serviços de domínio acessarem SQLite ou o simulador." if pt else "El navegador llama a una API WSGI local, que autoriza al usuario antes de que los servicios accedan a SQLite o al simulador.", ""]
    arch.extend(code("mermaid", ["flowchart TB", "  subgraph Browser[Browser layer]", "    UI[web/index.html\\nweb/app.js\\nweb/styles.css]", "  end", "  subgraph HTTP[Local HTTP boundary]", "    API[api.py\\nWSGI routes and role checks]", "  end", "  subgraph Domain[Domain services]", "    MES[service.py\\nMES and QMS transactions]", "    OEE[oee.py\\nEffectiveness]", "    TRACE[traceability.py\\nGenealogy]", "    AUTH[security.py\\nSession and permissions]", "  end", "  subgraph Local[Local persistence and simulation]", "    DB[(database.py\\nSQLite WAL)]", "    SIM[simulator.py\\nLocal telemetry adapter]", "  end", "  UI --> API", "  API --> MES", "  API --> OEE", "  API --> TRACE", "  API --> AUTH", "  MES --> DB", "  MES --> SIM", "  SIM --> DB", "  style Browser fill:#1e3a5f,color:#fff", "  style HTTP fill:#1a3a1a,color:#fff", "  style Domain fill:#3a1a1a,color:#fff", "  style Local fill:#3a2a1a,color:#fff"]))
    arch.extend(["", "### " + ("Camadas da Arquitetura" if pt else "Capas de Arquitectura" if es else "Architecture Layers"), "ManufacturingApplication in api.py composes the database and focused domain services. Requests do not call machine networks.", ""])
    arch.extend(code("mermaid", ["flowchart LR", "  B[Browser] -->|JSON| H[WSGI API]", "  H -->|authorized call| S[Domain services]", "  S -->|transaction| D[(SQLite)]", "  S -->|synthetic event| M[Local simulator]", "  style B fill:#1565C0,color:#fff", "  style H fill:#2E7D32,color:#fff", "  style S fill:#6A1B9A,color:#fff", "  style D fill:#BF360C,color:#fff"]))
    arch.extend(["", "| Layer | Responsibility | Boundary |", "| --- | --- | --- |", "| Browser | Workbench views and forms. | Same-process JSON API. |", "| WSGI | Request parsing, session and capability checks. | mes_platform/api.py. |", "| Domain | Order, quality, engineering and genealogy rules. | service.py and focused services. |", "| Persistence and simulation | Durable local records and synthetic equipment events. | SQLite file and local adapter. |"])
    stack = ["The runtime minimum is Python 3.11. Dependencies are empty. Setuptools >=68 is the declared PEP 517 build requirement." if not pt and not es else "O mínimo do runtime é Python 3.11. Não há dependências de runtime. Setuptools >=68 é o requisito do backend PEP 517." if pt else "El mínimo del entorno es Python 3.11. No hay dependencias de ejecución. Setuptools >=68 es el requisito del backend PEP 517.", "", "<table>", "<thead><tr><th>Layer</th><th>Technology</th><th>Version</th><th>Purpose</th></tr></thead>", "<tbody>", '<tr><td rowspan="2">Runtime</td><td>Python</td><td>3.11+</td><td>Domain services, WSGI server and standard-library tests</td></tr>', "<tr><td>SQLite</td><td>Python-linked version</td><td>WAL database, transactions and integrity checks</td></tr>", '<tr><td rowspan="2">Browser</td><td>HTML, CSS, JavaScript</td><td>Modern browser</td><td>Responsive local operator workbench</td></tr>', "<tr><td>WSGI</td><td>Python standard library</td><td>Serves API and static browser assets</td></tr>", '<tr><td>Packaging</td><td>setuptools</td><td>&gt;=68</td><td>Build backend declared in pyproject.toml</td></tr>', "</tbody>", "</table>", "", "Static browser assets are served by the same WSGI process. No JavaScript package install is required."]
    patterns = ["Patterns correspond to named code boundaries instead of framework labels." if not pt and not es else "Os padrões descrevem fronteiras de código existentes." if pt else "Los patrones describen límites de código existentes.", "", *table(["Pattern", "Where", "Rationale"] if not pt and not es else ["Padrão", "Onde", "Motivo"] if pt else ["Patrón", "Dónde", "Motivo"], [
        ["Service layer", "mes_platform/service.py · ManufacturingService", "Keeps transaction boundaries and production rules together."],
        ["Repository boundary", "mes_platform/database.py · Database", "Owns connections, schema, transactions, integrity and backup."],
        ["Adapter", "mes_platform/simulator.py · LocalEquipmentSimulator", "Maps local simulated work to telemetry and machine state."],
        ["Policy matrix", "mes_platform/security.py · ROLE_PERMISSIONS", "Makes role capabilities explicit at the API boundary."],
        ["Dependency composition", "mes_platform/api.py · ManufacturingApplication", "Composes persistence and services for WSGI."],
        ["State journal", "service.py and database.py", "Commits state transitions with business audit records."],
    ]), "", "Paths and symbols above exist in this repository."]
    tree = ["manufacturing-execution-platform/  # local MES/QMS/PLM workbench", "├── mes_platform/  # executable Python application", "│   ├── api.py  # WSGI routes, assets and HTTP boundary", "│   ├── database.py  # SQLite schema and transaction access", "│   ├── oee.py  # OEE summary calculations", "│   ├── security.py  # passwords, sessions and role controls", "│   ├── seed.py  # synthetic starter catalog", "│   ├── server.py  # loopback server and CLI", "│   ├── service.py  # MES/QMS/PLM business transactions", "│   ├── simulator.py  # local telemetry and maintenance bridge", "│   ├── traceability.py  # forward and backward genealogy", "│   └── validation.py  # request and domain validation", "├── tests/  # standard-library unittest suites", "│   ├── test_api.py  # WSGI contract and authorization", "│   ├── test_domain_controls.py  # persistence and domain rules", "│   ├── test_security.py  # roles and sessions", "│   └── test_workflow.py  # order-to-release flow", "├── tools/  # first-party project utilities", "│   ├── audit_scale.py  # reproducible source-file auditor", "│   └── render_readmes.py  # localized documentation builder", "├── web/  # browser workbench", "│   ├── app.js  # UI actions and API client", "│   ├── index.html  # screen structure and forms", "│   └── styles.css  # responsive visual system", "├── pyproject.toml  # packaging and CLI metadata", "├── README.md  # English guide", "├── README_PT.md  # Portuguese guide", "└── README_ES.md  # Spanish guide"]
    database_line = next(index for index,line in enumerate(tree) if "database.py  # SQLite schema and transaction access" in line)
    tree.insert(database_line+1,"?   ??? dispatch.py  # shift capacity and route assignments")
    domain_test_line = next(index for index,line in enumerate(tree) if "test_domain_controls.py  # persistence and domain rules" in line)
    tree.insert(domain_test_line+1,"?   ??? test_dispatch.py  # finite capacity and schedule authorization")
    security_test_line = next(index for index,line in enumerate(tree) if "test_security.py  # roles and sessions" in line)
    tree.insert(security_test_line+1,"?   ??? test_work_instructions.py  # instruction acceptance gate")
    dispatch_tree_line = next(index for index,line in enumerate(tree) if "dispatch.py  # shift capacity and route assignments" in line)
    tree.insert(dispatch_tree_line + 1, "?   ??? material_quality.py  # supplier lot inspection and disposition")
    material_test_line = next(index for index,line in enumerate(tree) if "test_dispatch.py  # finite capacity and schedule authorization" in line)
    tree.insert(material_test_line + 1, "?   ??? test_material_quality.py  # incoming lot disposition and permissions")
    structure = [*code("text", tree), "", "The UI uses plain HTML, CSS and JavaScript. Tools are first-party utilities rather than runtime dependencies."]
    tree = [line for line in tree if line not in {
        "├── web/  # browser workbench",
        "│   ├── app.js  # UI actions and API client",
        "│   ├── index.html  # screen structure and forms",
        "│   └── styles.css  # responsive visual system",
    }]
    validation_index = tree.index("│   └── validation.py  # request and domain validation")
    tree.insert(validation_index, "│   ├── work_instructions.py  # controlled route acknowledgements")
    validation_index += 1
    tree[validation_index] = "│   ├── validation.py  # request and domain validation"
    tree[validation_index + 1:validation_index + 1] = [
        "│   └── web/  # packageable browser workbench",
        "│       ├── app.js  # UI actions and API client",
        "│       ├── index.html  # screen structure and forms",
        "│       └── styles.css  # responsive visual system",
    ]
    tree = [
        "manufacturing-execution-platform/  # local MES/QMS/PLM workbench",
        "+-- mes_platform/  # first-party application package",
        "|   +-- api.py  # WSGI API and authorization boundary",
        "|   +-- database.py  # SQLite schema, WAL and transactions",
        "|   +-- dispatch.py  # finite-capacity operation planning",
        "|   +-- material_quality.py  # supplier receipt and inspection disposition",
        "|   +-- inventory_control.py  # cycle counts and stock movement journal",
        "|   +-- oee.py  # availability, performance and quality calculations",
        "|   +-- security.py  # passwords, sessions and roles",
        "|   +-- seed.py  # synthetic starter catalog",
        "|   +-- server.py  # loopback server and command-line entrypoint",
        "|   +-- service.py  # MES, QMS and PLM transactions",
        "|   +-- simulator.py  # local telemetry and maintenance adapter",
        "|   +-- suppliers.py  # supplier approval, scope and scorecards",
        "|   +-- scrap.py  # independently approved material disposal",
        "|   +-- shift_handover.py  # shift snapshot and pending work",
        "|   +-- spc.py  # inspection statistics and control signals",
        "|   +-- traceability.py  # serial and material genealogy",
        "|   +-- validation.py  # API and domain input checks",
        "|   +-- work_instructions.py  # route acknowledgement gate",
        "|   +-- web/  # packaged browser workbench",
        "|       +-- app.js  # browser API client and actions",
        "|       +-- index.html  # screens and input forms",
        "|       +-- styles.css  # responsive interface styles",
        "+-- tests/  # standard-library unittest suites",
        "|   +-- test_api.py  # WSGI contracts and role permissions",
        "|   +-- test_dispatch.py  # capacity and schedule authorization",
        "|   +-- test_domain_controls.py  # domain controls and persistence",
        "|   +-- test_material_quality.py  # receiving, inspection and disposition",
        "|   +-- test_inventory_control.py  # warehouse counts and movement audit",
        "|   +-- test_security.py  # credential and session rules",
        "|   +-- test_suppliers.py  # supplier qualification and performance",
        "|   +-- test_scrap.py  # material disposal controls",
        "|   +-- test_shift_handover.py  # operational shift handover",
        "|   +-- test_spc.py  # inspection analysis and capability",
        "|   +-- test_work_instructions.py  # acknowledgement and revision gates",
        "|   +-- test_workflow.py  # production-to-release workflow",
        "+-- tools/  # reproducible project utilities",
        "|   +-- audit_scale.py  # exact source inventory and line thresholds",
        "|   +-- render_readmes.py  # synchronized EN/PT/ES guide generator",
        "+-- pyproject.toml  # packaging and CLI metadata",
        "+-- IMPLEMENTATION_PLAN.md  # implementation status and counts",
        "+-- README.md  # English guide",
        "+-- README_PT.md  # Portuguese guide",
        "+-- README_ES.md  # Spanish guide",
    ]
    structure = [*code("text", tree), "", "The browser assets are packaged inside mes_platform and are served by the local API process."]
    business_rows = [
        [("BR-01", "Orders snapshot the current released revision.", "Order creation stores revision, route and BOM context."),
         ("BR-02", "A work order starts at the first route station; dispatch reserves shift resources.", "Creation checks schedule capacity; released BOM quantities exclude quarantined materials."),
         ("BR-03", "An order cannot execute before material issue.", "Operation service checks order and material states."),
         ("BR-04", "Material issue follows FIFO and route steps require instruction acknowledgement.", "One transaction records issues; the operation gate checks the current instruction digest."),
         ("BR-05", "Only the next incomplete route step may run.", "The service resolves the next step before output.")],
        [("BR-06", "Inspection limits determine pass or fail inclusively.", "The measured value is compared with both stored limits."),
         ("BR-07", "A failed inspection opens NC and holds its lot.", "Inspection and containment commit together."),
         ("BR-08", "An open NC blocks more work and final release.", "Production and release check quality holds."),
         ("BR-09", "Reinspection requires verified corrective action.", "CAPA verification is a reinspection gate."),
         ("BR-10", "A finished lot needs a passing quality result.", "Lot release validates route, material and inspection.")],
        [("BR-11", "Engineering changes need approval before release.", "Revision publication has a separate transition."),
         ("BR-12", "Machine events are simulated only.", "The connector tags LOCAL_SIMULATOR and has no PLC write."),
         ("BR-13", "Role capabilities guard reads and actions.", "The API checks capability for protected routes."),
         ("BR-14", "State changes identify actor and time.", "Audit and transition rows share the business transaction."),
         ("BR-15", "Calibration and maintenance require completion data.", "Completion actions validate their recorded evidence.")],
    ]
    functional_names = [
        "Authenticate users, enforce role permissions, and revoke sessions at logout",
        "Create and release an order after revision and resource checks",
        "Issue BOM material FIFO and roll back shortages", "Simulate sequential route operations after the operator accepts each current instruction",
        "Record downtime against station and order", "Calculate OEE from availability, performance and quality",
        "Capture inspections, open NC on failure, and hold the affected lot",
        "Create and verify corrective and preventive action", "Require verified CAPA before reinspection",
        "Release compliant lot and assign serial numbers", "Trace serial to order, materials, operations and inspection",
        "Trace consumed material lot to affected orders", "Propose, approve and release engineering revision",
        "Record calibration and maintenance completion", "Plan dispatch against shift capacity and resource conflicts", "Quarantine, inspect and release supplier material", "Register suppliers, assess item scope and suspend approval", "Move stock, snapshot a cycle count and reconcile variances", "Run one end-to-end recovery demonstration",
    ]
    nfr = [
        ["NFR-01", "🔐 Security", "Passwords use salted scrypt hashes.", "No plaintext password stored."],
        ["NFR-02", "🔐 Security", "Opaque tokens are stored by digest.", "12-hour session lifetime."],
        ["NFR-03", "🔐 Security", "Mutating login checks same origin.", "Cross-origin login rejected."],
        ["NFR-04", "🔐 Security", "The local server refuses non-loopback hosts.", "No remote mode."],
        ["NFR-05", "🧾 Integrity", "Business and audit changes commit together.", "SQLite transaction."],
        ["NFR-06", "🧾 Integrity", "Material shortage rolls back partial issue.", "No partial BOM issue."],
        ["NFR-07", "🧪 Validation", "Numeric values reject NaN and range errors.", "Domain error returned."],
        ["NFR-08", "🧪 Validation", "JSON request bodies have a size limit.", "64 KiB."],
        ["NFR-09", "🗄️ Persistence", "SQLite uses WAL and integrity inspection.", "Local durable file."],
        ["NFR-10", "📡 Isolation", "Machine simulation has no external device calls.", "Reported policy false."],
        ["NFR-11", "♿ Accessibility", "Forms use labels and status regions.", "Keyboard-operable controls."],
        ["NFR-12", "📱 Layout", "The UI adapts to narrow screens.", "Responsive CSS."],
        ["NFR-13", "🧰 Operations", "CLI exposes seed and doctor commands.", "JSON doctor report."],
        ["NFR-14", "🛠️ Dependencies", "Runtime and tests use standard library.", "No runtime packages."],
    ]
    data = ["### Entity-Relationship Diagram", "The schema is initialized by Database.initialize() and uses foreign keys for production genealogy.", ""]
    data.extend(code("mermaid", ["erDiagram", "  PRODUCTS ||--o{ ENGINEERING_REVISIONS : controls", "  ENGINEERING_REVISIONS ||--o{ BOM_ITEMS : defines", "  ENGINEERING_REVISIONS ||--o{ ROUTING_STEPS : defines", "  PRODUCTS ||--o{ WORK_ORDERS : ordered", "  WORK_ORDERS ||--o{ LOTS : produces", "  LOTS ||--o{ SERIALS : contains", "  SUPPLIERS ||--o{ SUPPLIER_QUALIFICATIONS : assessed", "  SUPPLIERS ||--o{ MATERIAL_LOTS : provides", "  MATERIAL_LOTS ||--o{ INVENTORY_MOVEMENTS : moved_or_issued", "  MATERIAL_LOTS ||--o{ INVENTORY_CYCLE_COUNTS : counted", "  WORK_ORDERS ||--o{ INVENTORY_MOVEMENTS : issues", "  MATERIAL_LOTS ||--o{ MATERIAL_QUALITY_RECORDS : inspected", "  WORK_ORDERS ||--o{ CONSUMPTIONS : issues", "  MATERIAL_LOTS ||--o{ CONSUMPTIONS : supplies", "  WORK_ORDERS ||--o{ OPERATION_RECORDS : records", "  STATIONS ||--o{ OPERATION_RECORDS : performs", "  WORK_ORDERS ||--o{ INSPECTIONS : checks", "  INSPECTIONS ||--o| NONCONFORMITIES : may_open", "  NONCONFORMITIES ||--o{ CAPA_ACTIONS : corrected_by", "  WORK_ORDERS ||--o{ STATE_TRANSITIONS : changes", "  WORK_ORDERS ||--o{ WORK_INSTRUCTION_ACKNOWLEDGEMENTS : requires", "  WORK_ORDERS ||--o{ DISPATCH_ASSIGNMENTS : scheduled_as", "  SHIFTS ||--o{ DISPATCH_ASSIGNMENTS : reserves", "  STATIONS ||--o{ DISPATCH_ASSIGNMENTS : reserves", "  OPERATORS ||--o{ DISPATCH_ASSIGNMENTS : assigned", "  WORK_INSTRUCTIONS ||--o{ WORK_INSTRUCTION_ACKNOWLEDGEMENTS : acknowledged_for", "  PRODUCTS { text code PK", "    text current_revision", "  }", "  ENGINEERING_REVISIONS { text id PK", "    text product_code FK", "    text revision", "    text state", "  }", "  WORK_ORDERS { text id PK", "    text order_code", "    text product_code FK", "    integer quantity", "    text state", "  }", "  LOTS { text id PK", "    text order_id FK", "    text state", "  }", "  INSPECTIONS { text id PK", "    text order_id FK", "    real measured_value", "    text outcome", "  }", "  CAPA_ACTIONS { text id PK", "    text nonconformity_id FK", "    text state", "  }", "  WORK_INSTRUCTION_ACKNOWLEDGEMENTS { text id PK", "    text route_step_id FK", "    text instruction_id FK", "    text operator_id FK", "    text content_digest", "  }", "  DISPATCH_ASSIGNMENTS { text id PK", "    text order_id FK", "    text shift_id FK", "    text station_id FK", "    text operator_id FK", "    text state", "  }", "  MATERIAL_QUALITY_RECORDS { text id PK", "    text material_lot_id FK", "    integer inspection_number", "    real measured_value", "    text outcome", "    text inspector", "  }"]))
    data.extend(["", "| Data group | Stored records | Key linkage |", "| --- | --- | --- |",
        "| Product definition | products, engineering_revisions, bom_items, routing_steps, work_instructions | Product and revision keys preserve controlled context. |",
        "| Production execution | work_orders, lots, serials, consumptions, operation_records | Orders join route output, material and finished genealogy. |",
        "| Resource calendar | stations, operators, shifts, operator_schedules, dispatch_assignments | Checks capacity, skill, overlaps and work windows. |",
        "| Quality | inspections, nonconformities, capa_actions, calibrations | Inspection drives hold, CAPA and release gates. |",
        "| Machine and maintenance | telemetry, machine_transitions, downtime_events, maintenance_tickets | Events point to station and, where available, order. |",
        "| Governance | audit_events, state_transitions, engineering_changes, sessions | Actor and lifecycle history are persisted. |", "",
        "| Persistence property | Implementation |", "| --- | --- |", "| Database | SQLite file selected by --database or MES_DATABASE. |",
        "| Journal | WAL mode and short-lived connection contexts. |", "| Atomicity | Domain changes and audit rows share a transaction. |",
        "| Backup | Refuses overwrite and checks SQLite integrity. |", "| Input boundary | API validates content type, body length and field values. |",
        "", "| Controlled instructions | work_instructions, work_instruction_acknowledgements | Operator acceptance binds the route step, revision and content digest. |",
        "| Incoming material quality | material_quality_records | Each sample and reinspection stays linked to its supplier lot and supplier record. |",
        "| Supplier quality | suppliers, supplier_qualifications | Scope, expiration, suspension and evidence control future receipts. |", "| Inventory control | inventory_movements, inventory_cycle_counts | Snapshots, location moves, variances and order issues retain provenance. |",
        "| Dispatch | dispatch_assignments | Each planned route step reserves shift capacity, station time and an operator. |",
        "", "The application creates 38 tables: 35 core and three service-owned tables. The diagram focuses on genealogy, quality containment and controlled instruction acceptance; schedule, dispatch, supplier approval, cycle counts, material inspection, calibration, audit, session and connector records use the same database."])
    diagrams = [
        ["sequenceDiagram", "  autonumber", "  actor 🧑 as Planner", "  participant 🖥️ as Browser", "  participant 🔐 as API", "  participant ⚙️ as Service", "  participant 🗄️ as SQLite", "  🧑->>🖥️: Create and release order", "  🖥️->>🔐: POST order action", "  🔐->>⚙️: authorize and validate", "  ⚙️->>🗄️: commit order and audit state", "  🖥️->>🔐: Consume BOM", "  🔐->>⚙️: check FIFO lot availability", "  ⚙️->>🗄️: consume all items atomically", "  🖥️->>🔐: Simulate next operation", "  ⚙️->>🗄️: write output, telemetry and transition"],
        ["flowchart TD", "  A[Record inspection measurement] --> B{Within limits?}", "  B -->|yes| C[Store PASS result]", "  B -->|no| D[Store FAIL result]", "  D --> E[Open nonconformity]", "  E --> F[Place lot on HOLD]", "  F --> G[Create CAPA action]", "  G --> H[Quality records verification evidence]", "  H --> I{CAPA verified?}", "  I -->|no| G", "  I -->|yes| J[Record REINSPECTION]", "  J --> K{Pass and other gates clear?}", "  K -->|yes| L[Release lot and serials]", "  K -->|no| F"],
        ["stateDiagram-v2", "  [*] --> READY", "  READY --> RUNNING: simulate operation", "  RUNNING --> COMPLETE: operation recorded", "  RUNNING --> STOPPED: simulated downtime", "  COMPLETE --> READY: next route step", "  STOPPED --> READY: resume locally", "  READY --> TICKET_OPEN: threshold event", "  TICKET_OPEN --> TICKET_CLOSED: maintenance resolution", "  note right of RUNNING: All commands are simulation only"],
        ["sequenceDiagram", "  autonumber", "  actor 🧑‍🔧 as Engineer", "  participant 🖥️ as Browser", "  participant ⚙️ as Service", "  participant 🗄️ as SQLite", "  🧑‍🔧->>🖥️: Propose engineering change", "  🖥️->>⚙️: create change record", "  ⚙️->>🗄️: store DRAFT and audit event", "  🧑‍🔧->>🖥️: Approve change", "  ⚙️->>🗄️: record approval transition", "  🧑‍🔧->>🖥️: Release change", "  ⚙️->>🗄️: publish revision and transition", "  🗄️-->>🖥️: updated released revision"],
    ]
    flows = []
    for title, desc, diagram in zip(lang["flow_titles"], [
        "Order release validates resources. Material issue commits before route execution.",
        "A failed measurement and lot hold commit together. Verified CAPA is required before reinspection.",
        "The connector never calls a machine API. A threshold reading can open a local maintenance ticket.",
        "Engineering publication is a separate transition. Existing orders keep their captured revision.",
    ], diagrams):
        localized = desc if not pt and not es else {
            "Order release validates resources. Material issue commits before route execution.": "A liberação verifica recursos. O consumo de material ocorre antes da execução do roteiro.",
            "A failed measurement and lot hold commit together. Verified CAPA is required before reinspection.": "A medição reprovada e o bloqueio do lote são confirmados juntos. CAPA verificada é obrigatória antes da reinspeção.",
            "The connector never calls a machine API. A threshold reading can open a local maintenance ticket.": "O conector não chama API de máquina. Uma leitura de limite pode abrir chamado local de manutenção.",
            "Engineering publication is a separate transition. Existing orders keep their captured revision.": "A publicação de engenharia é uma transição separada. Ordens existentes mantêm sua revisão capturada.",
        }[desc] if pt else {
            "Order release validates resources. Material issue commits before route execution.": "La liberación valida los recursos. El consumo de material se confirma antes de ejecutar la ruta.",
            "A failed measurement and lot hold commit together. Verified CAPA is required before reinspection.": "La medida fallida y la retención del lote se confirman juntas. CAPA verificada es obligatoria antes de reinspeccionar.",
            "The connector never calls a machine API. A threshold reading can open a local maintenance ticket.": "El conector no llama a una API de máquina. Una lectura límite puede abrir un ticket local.",
            "Engineering publication is a separate transition. Existing orders keep their captured revision.": "La publicación de ingeniería es una transición aparte. Las órdenes existentes conservan su revisión.",
        }[desc]
        flows.extend([f"### {title}", localized, "", *code("mermaid", diagram), ""])
    sec_rows = [
        ["Password storage", "security.py uses salted scrypt.", "Database reads do not reveal passwords."],
        ["Opaque session", "Random bearer stored by digest with expiry.", "Logout revokes session."],
        ["Role authorization", "Seven roles map to explicit capabilities.", "Denied requests return 403."],
        ["Input validation", "validation.py checks type, bounds and controls.", "Invalid input is rejected before mutation."],
        ["Same-origin login", "Login validates Origin and Host.", "Cross-origin sign-in is rejected."],
        ["Body limit", "JSON requests are limited to 64 KiB.", "Large bodies fail closed."],
        ["Response headers", "CSP, no-store and nosniff are set.", "Limits browser caching and embedding."],
        ["Loopback binding", "CLI accepts localhost and loopback IPs only.", "No remote mode through this server."],
    ][:6]
    sec_limit = [
        ["No TLS termination", "HTTP is plain on loopback.", "Keep access on same machine."],
        ["Demo passwords", "Seed passwords are public synthetic values.", "Replace sample identities before shared use."],
        ["One local database", "SQLite is not replicated across sites.", "Design managed storage for plant-wide operation."],
        ["No identity provider", "Authentication is local username and password.", "Integrate reviewed identity before remote access."],
        ["No PLC protocol", "Machine data is deterministic simulation.", "Validate vendor adapters separately."],
        ["No tamper-evident signature", "Audit rows are application records.", "Use protected external evidence logging where required."],
    ][:5]
    sec_title = ["### Implemented Controls", "### Known Security Limitations"]
    sec_warn = "> This sample targets one local workstation. Seeded accounts and local HTTP are not a production identity or network design."
    if pt:
        sec_title = ["### Controles Implementados", "### Limitações de Segurança Conhecidas"]
        sec_warn = "> Esta demonstração atende uma estação local. Contas semeadas e HTTP local não são identidade ou desenho de rede de produção."
        sec_rows = [["Armazenamento de senha", "security.py usa scrypt com sal individual.", "Leitura do banco não revela a senha."], ["Sessão opaca", "Bearer aleatório armazenado por resumo e expiração.", "Logout revoga a sessão."], ["Autorização por função", "Sete funções mapeiam capacidades explícitas.", "Chamadas negadas retornam 403."], ["Validação de entrada", "validation.py verifica tipos, limites e controles.", "Entrada inválida é rejeitada antes da mutação."], ["Login da mesma origem", "Login valida Origin e Host.", "Login entre origens é rejeitado."], ["Limite do corpo", "JSON limitado a 64 KiB.", "Corpos grandes falham com segurança."], ["Cabeçalhos", "CSP, no-store e nosniff são configurados.", "Limita cache e incorporação no navegador."], ["Loopback", "CLI aceita localhost e IPs de loopback.", "Esta CLI não cria modo remoto."]]
        sec_limit = [["Sem terminação TLS", "HTTP simples no loopback.", "Manter acesso na mesma máquina."], ["Senhas de demonstração", "Senhas semeadas são públicas e sintéticas.", "Trocar identidades antes de uso compartilhado."], ["Banco local único", "SQLite não é replicado entre fábricas.", "Projetar armazenamento gerenciado."], ["Sem provedor de identidade", "Autenticação local.", "Integrar identidade revisada antes de acesso remoto."], ["Sem protocolo PLC", "Dados de máquina são simulados.", "Validar adaptadores do fabricante separadamente."], ["Sem assinatura inviolável", "Histórico são registros de aplicação.", "Usar log protegido externo quando necessário."]]
    elif es:
        sec_title = ["### Controles Implementados", "### Limitaciones de Seguridad Conocidas"]
        sec_warn = "> Esta demo es para un equipo local. Las cuentas sembradas y el HTTP local no son un diseño de identidad o red de producción."
        sec_rows = [["Almacenamiento de contraseña", "security.py usa scrypt con sal individual.", "La base no revela contraseñas."], ["Sesión opaca", "Bearer aleatorio guardado por resumen y vencimiento.", "El cierre revoca la sesión."], ["Autorización por rol", "Siete roles asignan capacidades explícitas.", "Las solicitudes denegadas devuelven 403."], ["Validación de entrada", "validation.py revisa tipos, límites y controles.", "La entrada inválida se rechaza antes del cambio."], ["Login del mismo origen", "El login valida Origin y Host.", "Se rechaza acceso entre orígenes."], ["Límite del cuerpo", "JSON limitado a 64 KiB.", "Los cuerpos grandes fallan de forma segura."], ["Cabeceras", "Se configuran CSP, no-store y nosniff.", "Limita caché e inserción del navegador."], ["Loopback", "La CLI acepta localhost e IPs loopback.", "Esta CLI no ofrece modo remoto."]]
        sec_limit = [["Sin terminación TLS", "HTTP simple en loopback.", "Mantener acceso en el mismo equipo."], ["Contraseñas de demo", "Las claves sembradas son públicas y sintéticas.", "Cambiar identidades antes de uso compartido."], ["Base local única", "SQLite no se replica entre plantas.", "Diseñar almacenamiento administrado."], ["Sin proveedor de identidad", "Autenticación local.", "Integrar identidad revisada antes del acceso remoto."], ["Sin protocolo PLC", "Los datos de máquina son simulados.", "Validar adaptadores del fabricante aparte."], ["Sin firma inviolable", "El historial son registros de aplicación.", "Usar registro externo protegido cuando sea necesario."]]
    security = [sec_title[0], *table(lang["headers"]["security"], sec_rows), "", sec_title[1], "> [!WARNING]", sec_warn, "", *table(["Limitation", "Risk", "Mitigation path"] if not pt and not es else ["Limitação", "Risco", "Mitigação"] if pt else ["Limitación", "Riesgo", "Mitigación"], sec_limit), "", "No real credentials are embedded. Demo passwords are synthetic and local only."]
    demo = ["### Prerequisites", "Install Python 3.11 or newer and use a modern browser. Runtime dependencies are empty; setuptools >=68 is the declared build requirement.", "", *code("powershell", ["# Enter the project directory", "Set-Location manufacturing-execution-platform", "", "# Check Python version", "python --version"]), "", "### Build", "Build a wheel without installing runtime packages:", "", *code("powershell", ["# Build with the configured setuptools backend", "python -m pip wheel --no-deps . --wheel-dir .\\dist"]), "", "### Execution", "The default database path is data/manufacturing-execution.sqlite3; starter data is seeded on first launch.", "", *code("powershell", ["# Start the browser interface and API on loopback", "python -m mes_platform.server serve --host 127.0.0.1 --port 8080", "", "# Browse to http://127.0.0.1:8080", "# The CLI refuses non-loopback host values"]), "", "### Demo accounts", "| Username | Role | Synthetic password |", "| --- | --- | --- |", "| admin | Administrator | admin-demo-2026 |", "| planner | Production planning | planner-demo-2026 |", "| operator | Shop-floor execution | operator-demo-2026 |", "| quality | Quality inspection | quality-demo-2026 |", "| engineer | Engineering changes | engineer-demo-2026 |", "| maintenance | Maintenance tickets | maintenance-demo-2026 |", "| auditor | Read-only audit | auditor-demo-2026 |", "", "These public synthetic identities are only for this local exercise.", "", "### CLI targets", *table(["Command", "Purpose", "Result"], [["python -m mes_platform.server serve", "Start local browser and API.", "Loopback HTTP server."], ["python -m mes_platform.server seed", "Initialize schema and synthetic catalog.", "JSON summary."], ["python -m mes_platform.server doctor", "Check data and simulation policy.", "JSON readiness report."], ["python -m mes_platform.server audit-scale", "Run reproducible source inventory.", "Paths and threshold result."], ["python -m unittest discover -s tests -v", "Run the test suite.", "Test result and exit code."]]), "", "### Build configuration", *table(["Setting", "Value", "Source"], [["Backend", "setuptools.build_meta", "pyproject.toml"], ["Requirement", "setuptools>=68", "pyproject.toml"], ["Project version", "0.1.0", "pyproject.toml"], ["Runtime packages", "None", "pyproject.toml"], ["CLI command", "forgeline", "project.scripts"]]), "", "SQLite uses Python standard library. No database daemon or machine service is needed."]
    test_section = ["### Test Architecture", "Tests use disposable SQLite databases and call the same services and WSGI authorization boundary as browser routes.", "", *code("mermaid", ["flowchart LR", "  U[unittest runner] --> API[test_api.py]", "  U --> DOM[test_domain_controls.py]", "  U --> SEC[test_security.py]", "  U --> FLOW[test_workflow.py]", "  U --> DISPATCH[test_dispatch.py]", "  API --> APP[create_application]", "  DOM --> DB[(temporary SQLite)]", "  SEC --> AUTH[SessionManager]", "  FLOW --> SVC[ManufacturingService]", "  DISPATCH --> SLOT[DispatchService]", "  MATQ --> DB[(temporary SQLite)]", "  U --> SUP[test_suppliers.py]", "  SUP --> VENDOR[SupplierService]", "  VENDOR --> DB", "  U --> INV[test_inventory_control.py]", "  INV --> STOCK[InventoryControlService]", "  STOCK --> DB", "  SLOT --> DB", "  SVC --> DB"]), "", "| Test file | Coverage | Main evidence |", "| --- | --- | --- |", "| tests/test_api.py | WSGI contract, origin checks, body limits and role authorization. | Headers, sign-in/out, role denial and demo restriction. |", "| tests/test_domain_controls.py | Validation, engineering, maintenance, audit and persistence. | State transitions, simulator tags and verified backups. |", "| tests/test_security.py | Password encoding, session expiry and capability matrix. | No plaintext credentials and correct authorization. |", "| tests/test_workflow.py | Production-to-quality recovery and genealogy. | FAIL, NC, CAPA, PASS, release and material trace. |", "| tests/test_work_instructions.py | Controlled instruction acceptance and route gate. | Revision digest, operator match, audit and re-acknowledgement. |", "| tests/test_dispatch.py | Dispatch validation and WSGI permissions. | Capacity, route fit, overlaps, transitions and planner access. |", "| tests/test_material_quality.py | Supplier receipt, incoming inspection and disposition. | Quarantine gating, supplier genealogy, history and role separation. |", "| tests/test_suppliers.py | Qualification, suspension, scope and scorecards. | Expiry enforcement, lifecycle audit and role separation. |", "| tests/test_inventory_control.py | Stock moves, cycle counts and physical variance. | Stale snapshots, issue locks, movement ledger and role separation. |", "", "### Running the Tests", "Run the full standard-library suite from project root:", "", *code("powershell", ["# Run all automated tests", "python -m unittest discover -s tests -v", "", "# Check Python syntax", "python -m compileall -q mes_platform tests tools", "", "# List every counted source file", "python tools/audit_scale.py"]), "", "### Manual acceptance checklist", *table(["Check", "Action", "Expected result"], [["Sign in", "Sign in as admin.", "Dashboard shows role and synthetic sample data."], ["Release", "Create then release a FLOW-100 order.", "Order state and audit history change."], ["Issue", "Consume order BOM.", "Three material families issue from local lots."], ["Incoming material", "Choose an approved supplier, receive its lot and record inspection evidence.", "Supplier scope and expiry are checked before quarantine; only an in-date passing sample enters order issue."], ["Inventory count", "Open a lot count, physically verify it and reconcile with a reason.", "Active counts block issue and relocation; adjustments are actor-stamped in the movement journal."], ["Execute", "Read and acknowledge each route instruction, then simulate the operation.", "Current instruction digest and route telemetry are recorded."], ["Dispatch", "Plan and release a route slot with a qualified scheduled operator.", "Capacity and station/operator conflicts are enforced."], ["Fail", "Submit a measurement outside limits.", "NC opens and the lot is held."], ["Recover", "Create and verify CAPA, then reinspect in range.", "NC closes after passing reinspection."]]), "", "Inventory controls lock a lot during physical counting and reject stale quantity or location snapshots.", "The automated workflow suite executes these gates using a fresh database."]
    count = int(metrics["discovered_source_files"])
    passing = int(metrics["files_meeting_line_threshold"])
    below = int(metrics["files_below_line_threshold"])
    metrics_section = ["| Codebase metric | Verified value | Counting method |", "| --- | --- | --- |", f"| First-party source, tests, web and tools | {count} | audit_scale.py, excluding caches and build artifacts. |", f"| Files with at least 101 effective lines | {passing} | Python tokenizer or nonblank noncomment source lines. |", f"| Files below 101 effective lines | {below} | Listed individually by the auditor. |", "| Domain modules | 18 | Python modules in mes_platform. |", "| Test suites | 12 | Python files in tests. |", "| SQLite application tables | 38 | CREATE TABLE statements in database.py. |", "| Requested scale | 1,001 files, each at least 101 effective lines | Not met. |", "", "| Runtime signal | Source | Interpretation |", "| --- | --- | --- |", "| /api/health | API and SQLite integrity report | Readiness and simulation-only mode. |", "| /api/oee | OEE service | Factors derived from recorded production facts. |", "| /api/connectors | Local connectors | Synthetic telemetry and maintenance bridge state. |", "| /api/system/policy | Simulator policy | Confirms machine commands are disabled. |", "| Audit events | SQLite audit_events | Actor and business action history. |", "| State transitions | SQLite state_transitions | Entity lifecycle and actor. |", "", "Diagnostic commands:", "", *code("powershell", ["# Seed the database before checking an empty path", "python -m mes_platform.server seed --database .\\data\\manufacturing-execution.sqlite3", "", "# Check readiness and record counts", "python -m mes_platform.server doctor --database .\\data\\manufacturing-execution.sqlite3", "", "# Reproduce exact source inventory", "python -m mes_platform.server audit-scale", "", "# Export JSON inventory", "python tools/audit_scale.py --json"]), "", "| Result | Meaning |", "| --- | --- |", "| HTTP 200 | Request completed. |", "| HTTP 400 | Malformed JSON or invalid domain input. |", "| HTTP 401 | Missing, expired or revoked session. |", "| HTTP 403 | Role lacks required capability. |", "| HTTP 404 | Domain record does not exist. |", "| HTTP 409 | State transition conflicts with current state. |", "| HTTP 413 | Request exceeds 64 KiB. |", "| HTTP 415 | Request content type is not JSON. |", "| CLI exit 0 | Command succeeded; audit 0 means both scale gates passed. |", "| CLI nonzero | Command failed or a scale gate is unmet. |", "", "> [!IMPORTANT]", "> The requested 1,001-file gate is not met. Inventory values are produced by a reproducible audit, not estimates."]
    tips = ["> [!IMPORTANT]", "> This is a local simulator workbench, not a validated plant control or certified quality system.", "", *table(lang["headers"]["limitations"], [[f"LM-{i:02d}", item, "⚠️ Open" if i in {3, 4, 6, 7, 8} else "➕ Intentional"] for i, item in enumerate(lang["limitations"][:8], 1)]), "", "> [!TIP]", "> The highest-value next step is to review plant identity, network, backup and equipment integration boundaries before adding real adapters."]
    module_notes = ["### Additional operational controls", "Scrap requests require independent quality approval before stock is reduced. Shift handovers capture a snapshot, pending actions, publication and independent acceptance. Inspection analysis calculates individuals and moving range estimates, capability and signals for a consistent product revision and specification.", "", "| Component | API | Permission |", "| --- | --- | --- |", "| Material scrap | POST /api/material-lots/{lot}/scrap-requests; POST /api/scrap-requests/{code}/decision | inventory.manage; material.inspect |", "| Shift handover | /api/shift-handovers and actions items, publish, acknowledge | schedule.read, schedule.manage, production.execute |", "| SPC inspection analysis | GET /api/spc/characteristics; GET /api/spc/chart | quality.read |", ""]
    return [
        table(["Group", "Sections"] if not pt and not es else ["Grupo", "Seções"] if pt else ["Grupo", "Secciones"], toc_rows),
        overview, arch, stack, patterns, structure, [*module_section(lang), *module_notes],
        [line for group_index, group in enumerate(business_rows) for line in ([f"### {lang['business_groups'][group_index]}", *table(lang["headers"]["business"], [list(row) for row in (group[:4] if group_index == 0 else group[:3])]), "", "The rule is checked inside the related service transaction.", ""] if not pt and not es else [f"### {lang['business_groups'][group_index]}", *table(lang["headers"]["business"], [[row[0], row[1], row[2]] for row in (group[:4] if group_index == 0 else group[:3])]), "", "A regra é validada dentro da transação do serviço correspondente." if pt else "La regla se valida en la transacción del serviço correspondiente." if pt else "La regla se valida en la transacción del servicio correspondiente.", ""])],
        [*table(lang["headers"]["functional"], [[f"RF-{i:02d}", f, "🔴 High" if i < 15 and not pt and not es else "🔴 Alta" if i < 15 else "🟡 Medium" if not pt and not es else "🟡 Média" if pt else "🟡 Media", "✅ Implemented" if not pt and not es else "✅ Implementado"] for i, f in enumerate(functional_names, 1)]), "", "The recovery demonstration is available to an administrator; individual actions remain role guarded." if not pt and not es else "A demonstração completa está disponível ao administrador; ações individuais continuam protegidas por função." if pt else "La demo completa está disponible para el administrador; las acciones siguen protegidas por rol."],
        [*table(lang["headers"]["nfr"], nfr[:12]), "", "Targets describe the local implementation and do not claim a certification or benchmark."],
        data, flows, security, demo, test_section, metrics_section, tips,
    ]


def header(locale: str, lang: dict[str, object], metrics: dict[str, object]) -> list[str]:
    """Create standard language badges, ANSI-style banner and verified statistics."""
    current = {"en": "Current", "pt": "Atual", "es": "Actual"}
    badges = []
    for code_id, flag, name, color in [("en", "🇺🇸", "English", "005CA5"), ("pt", "🇧🇷", "Português", "009C3B"), ("es", "🇪🇸", "Español", "C60B1E")]:
        file_name = LANGUAGES[code_id]["file"]
        badge = current[code_id] if locale == code_id else file_name.replace(".md", "").replace("_", "__") + ".md"
        badges.append(f"[![{flag} {name}](https://img.shields.io/badge/{flag}%20{name}-{badge}-{color}?style=for-the-badge)]({file_name})")
    scale = "MET" if metrics["scale_requirement_met"] else "NOT%20MET"
    return [
        '<div align="center">', "", "**🌐 Choose Language / Selecione o Idioma / Elija el Idioma**", "",
        "&nbsp;&nbsp;&nbsp;".join(badges), "", "</div>", "", "---", "", '<div align="center">', "", FENCE + "text",
        "███╗   ███╗ █████╗ ███╗   ██╗██╗   ██╗███████╗ █████╗  ██████╗████████╗",
        "████╗ ████║██╔══██╗████╗  ██║██║   ██║██╔════╝██╔══██╗██╔════╝╚══██╔══╝",
        "██╔████╔██║███████║██╔██╗ ██║██║   ██║█████╗  ███████║██║        ██║",
        "██║╚██╔╝██║██╔══██║██║╚██╗██║╚██╗ ██╔╝██╔══╝  ██╔══██║██║        ██║",
        "██║ ╚═╝ ██║██║  ██║██║ ╚████║ ╚████╔╝ ███████╗██║  ██║╚██████╗   ██║",
        "╚═╝     ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝  ╚═══╝  ╚══════╝╚═╝  ╚═╝ ╚═════╝   ╚═╝",
        "           MANUFACTURING · EXECUTION · PLATFORM", FENCE, "",
        "Local MES · QMS · PLM workbench with a simulated production cell", "",
        "[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge)](pyproject.toml) [![SQLite](https://img.shields.io/badge/SQLite-local%20WAL-003B57?style=for-the-badge)](mes_platform/database.py) [![Tests](https://img.shields.io/badge/Tests-unittest-22863A?style=for-the-badge)](tests) [![Runtime dependencies](https://img.shields.io/badge/Runtime%20Dependencies-0-555?style=for-the-badge)](pyproject.toml)",
        "", "<br/>", "", "> **Run a production cell from order release through quality recovery.**",
        "> Every machine event stays inside a local simulator and each product keeps its genealogy.", "",
        f"![Source files](https://img.shields.io/badge/First--party%20source-{metrics['discovered_source_files']}-blue?style=flat-square) ![SQLite tables](https://img.shields.io/badge/SQLite%20tables-38-blue?style=flat-square) ![Test suites](https://img.shields.io/badge/Test%20suites-12-green?style=flat-square) ![1,001 file gate](https://img.shields.io/badge/1%2C001%20file%20gate-{scale}-orange?style=flat-square)",
        "", "</div>", "", "---", "",
    ]


def footer(metrics: dict[str, object]) -> list[str]:
    """Return the required short project footer with real repository links."""
    return ["---", "", '<div align="center">', "", "---", "", "### 🏭 ForgeLine MES · QMS · PLM", "", "*Make every production decision traceable.*", "", "[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square)](pyproject.toml) [![SQLite](https://img.shields.io/badge/SQLite-local-003B57?style=flat-square)](mes_platform/database.py) [![Simulation](https://img.shields.io/badge/Equipment-simulation%20only-orange?style=flat-square)](mes_platform/simulator.py) ![Source files](https://img.shields.io/badge/Source%20files-" + str(metrics["discovered_source_files"]) + "-blue?style=flat-square)", "", "<br/>", "", FENCE + "text", '"Build it. Measure it. Trace it."', '"Keep the machine boundary safe and local."', FENCE, "", "</div>", ""]


def generate(locale: str, lang: dict[str, object], metrics: dict[str, object]) -> str:
    """Render all 17 collapsible sections with the shared order and counts."""
    result = header(locale, lang, metrics)
    for title, body in zip(lang["sections"], sections(locale, lang, metrics)):
        result.extend([f"## {title}", "", "<details>", f"<summary>▶️ <strong>{lang['summary']}</strong></summary>", ""])
        result.extend(body)
        result.extend(["", "---", "", "</details>", ""])
    result.extend(footer(metrics))
    return "\n".join(result)


def main() -> int:
    """Write the three guides using current reproducible source metrics."""
    metrics = audit(ROOT)
    for locale, lang in LANGUAGES.items():
        document = generate(locale, lang, metrics)
        destination = ROOT / str(lang["file"])
        destination.write_text(document, encoding="utf-8", newline="\n")
        print(f"{destination.name}: {len(document.splitlines())} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
