/* ForgeLine browser client. Every interpolated record value is escaped before DOM insertion. */
"use strict";

const TOKEN_KEY = "forgeline.session";
const USER_KEY = "forgeline.user";
const DEMO_PASSWORDS = {
  admin: "admin-demo-2026",
  planner: "planner-demo-2026",
  operator: "operator-demo-2026",
  quality: "quality-demo-2026",
  engineer: "engineer-demo-2026",
  maintenance: "maintenance-demo-2026",
  auditor: "auditor-demo-2026",
};
const VIEW_LABELS = {
  dashboard: "Overview", production: "Production", quality: "Quality",
  engineering: "Engineering", maintenance: "Maintenance", traceability: "Traceability",
  audit: "Audit trail",
};
const RESOURCES = {
  orders: "/api/orders", products: "/api/products", stations: "/api/stations",
  operators: "/api/operators", shifts: "/api/shifts", materials: "/api/materials",
  instructions: "/api/instructions", bom: "/api/bom", routing: "/api/routing",
  inspections: "/api/inspections", nonconformities: "/api/nonconformities",
  capa: "/api/capa", calibrations: "/api/calibrations", maintenance: "/api/maintenance",
  engineering: "/api/engineering", telemetry: "/api/telemetry", downtime: "/api/downtime",
  audit: "/api/audit", transitions: "/api/state-transitions", schedules: "/api/schedules",
  dispatch: "/api/dispatch",
  material_quality: "/api/material-quality",
  suppliers: "/api/suppliers",
  inventory: "/api/inventory",
  cycle_counts: "/api/cycle-counts",
  inventory_movements: "/api/inventory-movements",
  scrap_requests: "/api/scrap-requests",
  handovers: "/api/shift-handovers",
};
const state = {
  token: sessionStorage.getItem(TOKEN_KEY),
  user: JSON.parse(sessionStorage.getItem(USER_KEY) || "null"),
  selectedOrder: null,
  orderFilter: "",
  data: {},
};
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => {
    const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
    return entities[character];
  });
}

function can(permission) {
  const capabilities = state.user ? state.user.capabilities : [];
  return capabilities.includes("all operations") || capabilities.includes(permission);
}

async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("Accept", "application/json");
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  if (state.token) headers.set("Authorization", "Bearer " + state.token);
  const response = await fetch(path, {
    ...options,
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    cache: "no-store",
  });
  const payload = await response.json().catch(() => ({}));
  if (response.status === 401 && path !== "/api/auth/login") {
    clearSession();
    showLogin("Your session expired. Sign in again.");
  }
  if (!response.ok) {
    const details = payload.error || {};
    throw new Error(details.message || "Request failed with status " + response.status);
  }
  return payload;
}

function notify(message, failed = false) {
  const region = $("#toast-region");
  const item = document.createElement("div");
  item.className = failed ? "toast error" : "toast";
  item.textContent = message;
  region.append(item);
  window.setTimeout(() => item.remove(), 4500);
}

function showLogin(message = "") {
  $("#login-modal").classList.remove("hidden");
  $("#login-message").textContent = message;
  $("#login-username").value = "admin";
  $("#login-password").value = DEMO_PASSWORDS.admin;
}

function clearSession() {
  state.token = null;
  state.user = null;
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(USER_KEY);
  updateIdentity();
}

function updateIdentity() {
  const user = state.user;
  $("#user-name").textContent = user ? user.display_name : "Not signed in";
  $("#user-role").textContent = user ? user.role.replaceAll("_", " ") : "Choose a demo account";
  $("#user-initials").textContent = user
    ? user.display_name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("")
    : "?";
  $$("[data-action='open-order']").forEach((button) => button.hidden = !can("order.manage"));
  $("#run-demo").hidden = !can("all operations");
  $$("[data-order-action='release']").forEach((button) => button.hidden = !can("order.manage"));
  $$("[data-order-action='release-lot']").forEach((button) => button.hidden = !can("quality.release"));
  $$("[data-order-action='consume']").forEach((button) => button.hidden = !can("production.execute"));
  $$("[data-order-action='simulate-next']").forEach((button) => button.hidden = !can("machine.simulate"));
  $$("[data-order-action='downtime']").forEach((button) => button.hidden = !can("downtime.record"));
  const inspectionForm = $("[data-capability='quality.inspect']");
  if (inspectionForm) inspectionForm.hidden = !can("quality.inspect");
  $$("[data-capability='schedule.manage']").forEach((form) => form.hidden = !can("schedule.manage"));
  const receiptForm = $("[data-capability='inventory.receive']");
  if (receiptForm) receiptForm.hidden = !can("inventory.receive");
  const incomingInspectionForm = $("[data-capability='material.inspect']");
  if (incomingInspectionForm) incomingInspectionForm.hidden = !can("material.inspect");
  const supplierRegistrationForm = $("[data-capability='supplier.manage']");
  if (supplierRegistrationForm) supplierRegistrationForm.hidden = !can("supplier.manage");
  const supplierQualificationForm = $("[data-capability='supplier.qualify']");
  if (supplierQualificationForm) supplierQualificationForm.hidden = !can("supplier.qualify");
  $$(`[data-capability='inventory.manage']`).forEach((form) => form.hidden = !can("inventory.manage"));
  const viewPermission = {
    dashboard: "catalog.read", production: "order.read", quality: "quality.read",
    engineering: "engineering.read", maintenance: "maintenance.read",
    traceability: "traceability.read", audit: "audit.read",
  };
  $$("[data-view]").forEach((button) => {
    const requirement = viewPermission[button.dataset.view];
    button.hidden = Boolean(requirement && !can(requirement));
  });
}

function badge(value) {
  const normalized = String(value || "unknown").toLowerCase();
  return '<span class="status-pill status-' + escapeHtml(normalized) + '">' + escapeHtml(value || "—") + "</span>";
}

function table(columns, records, emptyMessage = "No records yet.") {
  if (!records || records.length === 0) {
    return '<div class="empty-inline">' + escapeHtml(emptyMessage) + "</div>";
  }
  const head = columns.map((column) => "<th>" + escapeHtml(column.label) + "</th>").join("");
  const body = records.map((record) => {
    const cells = columns.map((column) => {
      const value = column.render ? column.render(record) : escapeHtml(record[column.key]);
      return "<td>" + (value || "") + "</td>";
    }).join("");
    return "<tr>" + cells + "</tr>";
  }).join("");
  return "<table><thead><tr>" + head + "</tr></thead><tbody>" + body + "</tbody></table>";
}

function workOrderTable(records, compact = false) {
  const filtered = records.filter((row) => {
    const terms = [row.order_code, row.product_code, row.product_name].join(" ").toLowerCase();
    return terms.includes(state.orderFilter.toLowerCase());
  });
  const columns = [
    { label: "Order", render: (row) => '<button class="link-code" data-select-order="' + escapeHtml(row.id) + '">' + escapeHtml(row.order_code) + '</button><small class="table-secondary">' + escapeHtml(row.product_code) + " · Rev " + escapeHtml(row.revision) + "</small>" },
    { label: "Product", key: "product_name" },
    { label: "Produced", render: (row) => escapeHtml(row.produced_quantity || 0) + " / " + escapeHtml(row.planned_quantity) },
    { label: "Shift", key: "shift_code" },
    { label: "Lot", key: "lot_code" },
    { label: "Order state", render: (row) => badge(row.state) },
    { label: "Lot state", render: (row) => badge(row.lot_state) },
  ];
  return table(compact ? columns.slice(0, 5) : columns, filtered, "Create a work order to start production.");
}

function renderDashboard(data) {
  const metrics = data.metrics || {};
  $$("[data-metric]").forEach((node) => {
    const value = metrics[node.dataset.metric];
    node.textContent = node.dataset.metric === "average_oee"
      ? Math.round((value || 0) * 100) + "%"
      : String(value ?? 0);
  });
  $("#recent-orders").innerHTML = workOrderTable(data.orders || [], true);
  const alerts = data.alerts || [];
  $("#quality-count").textContent = String(alerts.filter((item) => item.state !== "CLOSED").length);
  $("#quality-alerts").innerHTML = alerts.length
    ? alerts.slice(0, 5).map((item) => '<div class="alert-item"><strong>' + escapeHtml(item.nc_code) + " · " + escapeHtml(item.order_code) + "</strong><small>" + escapeHtml(item.defect) + " · " + escapeHtml(item.state) + "</small></div>").join("")
    : '<div class="empty-inline">No open quality alerts.</div>';
}

function refreshReceiptSupplierOptions() {
  const select = $("#receipt-supplier-code");
  if (!select) return;
  const itemCode = $("#receipt-item").value;
  const eligible = (state.data.suppliers || []).filter((supplier) =>
    supplier.approval_current && (supplier.item_codes || []).includes(itemCode));
  const previous = select.value;
  select.innerHTML = eligible.map((supplier) => '<option value="' + escapeHtml(supplier.supplier_code) + '">' +
    escapeHtml(supplier.supplier_code + " · " + supplier.name) + "</option>").join("");
  if (eligible.some((supplier) => supplier.supplier_code === previous)) select.value = previous;
  if (!eligible.length) select.innerHTML = '<option value="">No currently qualified supplier for this item</option>';
}

function renderTables() {
  const data = state.data;
  const d = (name) => data[name] || [];
  $("#orders-table").innerHTML = workOrderTable(d("orders"));
  const activeOrders = d("orders").filter((row) => ["RELEASED", "IN_PROGRESS"].includes(row.state));
  $("#inspection-order").innerHTML = activeOrders.length
    ? activeOrders.map((row) => '<option value="' + escapeHtml(row.id) + '">' + escapeHtml(row.order_code) + " · " + escapeHtml(row.product_code) + " · " + escapeHtml(row.state) + "</option>").join("")
    : '<option value="">No active work orders</option>';
  $("#materials-table").innerHTML = table([
    { label: "Material lot", key: "lot_code" }, { label: "Supplier", render: (row) => escapeHtml(row.supplier_code || "Legacy seed") }, { label: "Item", key: "item_code" },
    { label: "Available", render: (row) => escapeHtml(row.quantity_available) + " " + escapeHtml(row.unit) },
    { label: "Quality", render: (row) => badge(row.quality_status) },
  ], d("materials"));
  $("#schedule-table").innerHTML = table([
    { label: "Operator", key: "display_name" }, { label: "Employee", key: "employee_code" },
    { label: "Skills", render: (row) => escapeHtml((row.skills || []).join(", ")) },
    { label: "Active", render: (row) => badge(row.active ? "ACTIVE" : "INACTIVE") },
  ], d("operators"));
  const fillDispatchSelect = (selector, records, valueKey, labelFor) => {
    const select = $(selector);
    if (!select) return;
    const previous = select.value;
    const options = records.map((row) => ({ value: row[valueKey], label: labelFor(row) }));
    select.innerHTML = options.map((item) => '<option value="' + escapeHtml(item.value) + '">' + escapeHtml(item.label) + '</option>').join("");
    if (options.some((item) => item.value === previous)) select.value = previous;
  };
  fillDispatchSelect("#dispatch-order", d("orders").filter((row) => row.state === "DRAFT"), "order_code", (row) => row.order_code + " · " + row.product_code + " · " + row.planned_quantity + " units");
  fillDispatchSelect("#dispatch-station", d("stations"), "code", (row) => row.code + " · " + row.name);
  fillDispatchSelect("#dispatch-operator", d("operators").filter((row) => row.active), "employee_code", (row) => row.employee_code + " · " + row.display_name);
  fillDispatchSelect("#dispatch-shift", d("shifts").filter((row) => row.active), "code", (row) => row.code + " · " + row.starts_at + "–" + row.ends_at);
  fillDispatchSelect("#handover-shift", d("shifts").filter((row) => row.active), "code", (row) => row.code + " · " + row.name);
  const uniqueItems = Array.from(new Map(d("bom").map((row) => [row.item_code, row])).values());
  fillDispatchSelect("#receipt-item", uniqueItems, "item_code", (row) => row.item_code + " · " + row.item_name);
  refreshReceiptSupplierOptions();
  fillDispatchSelect("#supplier-qual-code", d("suppliers"), "supplier_code", (row) => row.supplier_code + " · " + row.state);
  fillDispatchSelect("#inventory-move-lot", d("materials"), "lot_code", (row) => row.lot_code + " · " + row.item_code + " · " + row.location);
  fillDispatchSelect("#cycle-count-lot", d("materials"), "lot_code", (row) => row.lot_code + " · " + row.item_code + " · " + row.quantity_available + " " + row.unit);
  fillDispatchSelect("#scrap-lot", d("materials"), "lot_code", (row) => row.lot_code + " · " + row.item_code + " · " + row.quantity_available + " " + row.unit);
  const qualificationItems = $("#supplier-qual-items");
  if (qualificationItems) {
    qualificationItems.innerHTML = uniqueItems.map((row) => '<option value="' + escapeHtml(row.item_code) + '">' +
      escapeHtml(row.item_code + " · " + row.item_name) + "</option>").join("");
  }
  const pendingMaterial = d("material_quality").filter((row) => ["QUARANTINE", "HOLD"].includes(row.quality_status));
  fillDispatchSelect("#material-inspection-lot", pendingMaterial, "lot_code", (row) => row.lot_code + " · " + row.item_code + " · " + row.quality_status);
  const dispatchActions = (row) => {
    if (row.state === "PLANNED" && can("schedule.manage")) {
      return '<button class="row-action" data-release-dispatch="' + escapeHtml(row.id) + '">Release</button> <button class="row-action" data-cancel-dispatch="' + escapeHtml(row.id) + '">Cancel</button>';
    }
    if (row.state === "RELEASED" && can("schedule.manage")) {
      return '<button class="row-action" data-cancel-dispatch="' + escapeHtml(row.id) + '">Cancel</button>';
    }
    return "—";
  };
  $("#dispatch-table").innerHTML = table([
    { label: "Date / shift", render: (row) => escapeHtml(row.work_date) + " · " + escapeHtml(row.shift_code) },
    { label: "Order / route", render: (row) => escapeHtml(row.order_code) + " · " + escapeHtml(row.route_sequence) + " " + escapeHtml(row.step_code) },
    { label: "Station", key: "station_code" }, { label: "Operator", render: (row) => escapeHtml(row.employee_code) + " · " + escapeHtml(row.operator_name) },
    { label: "Window", render: (row) => escapeHtml(row.planned_start) + "–" + escapeHtml(row.planned_end) },
    { label: "State", render: (row) => badge(row.state) }, { label: "Actions", render: dispatchActions },
  ], d("dispatch"), "No route operations have been scheduled.");
  $("#material-quality-table").innerHTML = table([
    { label: "Lot / supplier", render: (row) => escapeHtml(row.lot_code) + " · " + escapeHtml(row.supplier_code || "Legacy seed") + " · " + escapeHtml(row.supplier_lot) },
    { label: "Material", render: (row) => escapeHtml(row.item_code) + " · " + escapeHtml(row.item_name) },
    { label: "Available", render: (row) => escapeHtml(row.quantity_available) + " " + escapeHtml(row.unit) },
    { label: "Disposition", render: (row) => badge(row.quality_status) },
    { label: "Latest result", render: (row) => row.outcome ? badge(row.outcome) + " · " + escapeHtml(row.measured_value) + " " + escapeHtml(row.characteristic) : "Awaiting inspection" },
    { label: "Inspector / time", render: (row) => escapeHtml(row.inspector || "—") + " · " + escapeHtml(row.inspected_at || "—") },
    { label: "History", render: (row) => '<button class="row-action" data-material-history="' + escapeHtml(row.lot_code) + '">Review</button>' },
  ], d("material_quality"));
  const supplierActions = (row) => {
    const history = '<button class="row-action" data-supplier-history="' + escapeHtml(row.supplier_code) + '">Assessments</button>';
    const score = '<button class="row-action" data-supplier-score="' + escapeHtml(row.supplier_code) + '">Scorecard</button>';
    const suspend = row.state !== "SUSPENDED" && can("supplier.manage")
      ? ' <button class="row-action" data-suspend-supplier="' + escapeHtml(row.supplier_code) + '">Suspend</button>' : "";
    return history + " " + score + suspend;
  };
  $("#suppliers-table").innerHTML = table([
    { label: "Supplier", render: (row) => escapeHtml(row.supplier_code) + " · " + escapeHtml(row.name) },
    { label: "State", render: (row) => badge(row.approval_current ? "APPROVED" : row.state === "QUALIFIED" ? "EXPIRED" : row.state) },
    { label: "Risk", render: (row) => badge(row.risk_level) },
    { label: "Approved material scope", render: (row) => escapeHtml((row.item_codes || []).join(", ") || "None") },
    { label: "Valid through", render: (row) => escapeHtml(row.valid_until || "—") },
    { label: "Receipts", key: "receipt_count" }, { label: "Actions", render: supplierActions },
  ], d("suppliers"));
  $("#inventory-table").innerHTML = table([
    { label: "Material lot", key: "lot_code" }, { label: "Item", render: (row) => escapeHtml(row.item_code) + " · " + escapeHtml(row.item_name) },
    { label: "Supplier", render: (row) => escapeHtml(row.supplier_code || "Legacy seed") },
    { label: "Balance", render: (row) => escapeHtml(row.quantity_available) + " / " + escapeHtml(row.quantity_received) + " " + escapeHtml(row.unit) },
    { label: "Location", key: "location" }, { label: "Quality", render: (row) => badge(row.quality_status) },
    { label: "Count", render: (row) => row.count_state === "OPEN" ? badge("COUNT OPEN") : escapeHtml(row.count_code || "—") },
  ], d("inventory"));
  $("#cycle-counts-table").innerHTML = table([
    { label: "Count", key: "count_code" }, { label: "Lot", render: (row) => escapeHtml(row.lot_code) + " · " + escapeHtml(row.item_code) },
    { label: "Expected", render: (row) => escapeHtml(row.expected_quantity) + " " + escapeHtml(row.unit) },
    { label: "Counted", render: (row) => row.counted_quantity === null ? "Awaiting count" : escapeHtml(row.counted_quantity) + " " + escapeHtml(row.unit) },
    { label: "Location / state", render: (row) => escapeHtml(row.expected_location) + " · " + badge(row.state) },
    { label: "Opened", render: (row) => escapeHtml(row.opened_by) + " · " + escapeHtml(row.opened_at) },
    { label: "Action", render: (row) => row.state === "OPEN" && can("inventory.manage")
      ? '<button class="row-action" data-reconcile-count="' + escapeHtml(row.count_code) + '" data-expected-quantity="' + escapeHtml(row.expected_quantity) + '">Reconcile</button> <button class="row-action" data-cancel-count="' + escapeHtml(row.count_code) + '">Cancel</button>' : "—" },
  ], d("cycle_counts"));
  $("#inventory-movements-table").innerHTML = table([
    { label: "Lot / item", render: (row) => escapeHtml(row.lot_code) + " · " + escapeHtml(row.item_code) },
    { label: "Event", render: (row) => badge(row.movement_type) },
    { label: "Quantity", render: (row) => escapeHtml(row.quantity) + " · " + escapeHtml(row.quantity_before) + " → " + escapeHtml(row.quantity_after) + " " + escapeHtml(row.unit) },
    { label: "Location", render: (row) => escapeHtml(row.from_location || "—") + " → " + escapeHtml(row.to_location || "—") },
    { label: "Actor / time", render: (row) => escapeHtml(row.actor) + " · " + escapeHtml(row.occurred_at) },
    { label: "Reason", key: "reason" },
  ], d("inventory_movements"));
  $("#scrap-table").innerHTML = table([
    { label: "Request", key: "request_code" }, { label: "Lot", key: "lot_code" },
    { label: "Quantity", render: (row) => escapeHtml(row.quantity) + " " + escapeHtml(row.unit) },
    { label: "Category", key: "category" }, { label: "Reason", key: "reason" },
    { label: "State", render: (row) => badge(row.state) },
    { label: "Requested by", key: "requested_by" },
    { label: "Decision", render: (row) => row.state === "PENDING" && can("material.inspect")
      ? '<button class="row-action" data-scrap-decision="' + escapeHtml(row.request_code) + '">Review</button>' : escapeHtml(row.decided_by || "—") },
  ], d("scrap_requests"));
  $("#handover-table").innerHTML = table([
    { label: "Handover", key: "handover_code" }, { label: "Shift", key: "shift_code" },
    { label: "Date", key: "work_date" }, { label: "Summary", key: "summary" },
    { label: "State", render: (row) => badge(row.state) }, { label: "Author", key: "created_by" },
    { label: "Actions", render: (row) => {
      const id = escapeHtml(row.handover_code);
      const inspect = '<button class="row-action" data-handover-view="' + id + '">View</button>';
      const draft = row.state === "DRAFT" && can("schedule.manage")
        ? ' <button class="row-action" data-handover-item="' + id + '">Add item</button> <button class="row-action" data-handover-publish="' + id + '">Publish</button>' : "";
      const accept = row.state === "PUBLISHED" && can("production.execute")
        ? ' <button class="row-action" data-handover-accept="' + id + '">Accept</button>' : "";
      return inspect + draft + accept;
    } },
  ], d("handovers"));
  $("#inspections-table").innerHTML = table([
    { label: "Order", key: "order_code" }, { label: "Phase", key: "phase" },
    { label: "Characteristic", key: "characteristic" },
    { label: "Measurement", render: (row) => escapeHtml(row.measured_value) + " (" + escapeHtml(row.lower_limit) + "–" + escapeHtml(row.upper_limit) + ")" },
    { label: "Result", render: (row) => badge(row.outcome) },
    { label: "Inspector", key: "inspector" },
  ], d("inspections"));
  $("#ncs-table").innerHTML = table([
    { label: "NC", key: "nc_code" }, { label: "Order", key: "order_code" },
    { label: "Severity", render: (row) => badge(row.severity) },
    { label: "State", render: (row) => badge(row.state) }, { label: "Defect", key: "defect" },
    { label: "Action", render: (row) => row.state === "OPEN" && can("capa.manage")
      ? '<button class="row-action" data-create-capa="' + escapeHtml(row.id) + '">Create CAPA →</button>' : "—" },
  ], d("nonconformities"));
  $("#capa-table").innerHTML = table([
    { label: "NC", key: "nc_code" }, { label: "Owner", key: "owner" },
    { label: "Root cause", key: "root_cause" }, { label: "Due", key: "due_at" },
    { label: "State", render: (row) => badge(row.state) },
    { label: "Action", render: (row) => row.state === "OPEN" && can("capa.manage")
      ? '<button class="row-action" data-verify-capa="' + escapeHtml(row.id) + '">Verify →</button>' : "—" },
  ], d("capa"));
  $("#calibration-table").innerHTML = table([
    { label: "Instrument", key: "instrument_code" }, { label: "Station", key: "station_code" },
    { label: "Calibrated", key: "calibrated_at" }, { label: "Due", key: "due_at" },
    { label: "Status", render: (row) => badge(row.status) },
    { label: "Action", render: (row) => can("calibration.manage")
      ? '<button class="row-action" data-calibrate="' + escapeHtml(row.id) + '">Record →</button>' : "—" },
  ], d("calibrations"));
  $("#products-table").innerHTML = table([
    { label: "Code", key: "code" }, { label: "Product", key: "name" },
    { label: "Revision", key: "current_revision" }, { label: "Unit", key: "unit" },
  ], d("products"));
  $("#instructions-table").innerHTML = table([
    { label: "Code", key: "code" }, { label: "Instruction", key: "title" },
    { label: "Revision", key: "revision" },
    { label: "Approved", render: (row) => badge(row.approved ? "APPROVED" : "DRAFT") },
  ], d("instructions"));
  $("#engineering-table").innerHTML = table([
    { label: "ECO", key: "change_code" }, { label: "Product", key: "product_code" },
    { label: "Change", key: "title" },
    { label: "Revision", render: (row) => escapeHtml(row.from_revision) + " → " + escapeHtml(row.to_revision) },
    { label: "State", render: (row) => badge(row.state) },
    { label: "Action", render: (row) => engineeringAction(row) },
  ], d("engineering"));
  $("#bom-table").innerHTML = table([
    { label: "Product", key: "product_code" }, { label: "Revision", key: "revision" },
    { label: "Component", key: "item_code" }, { label: "Description", key: "item_name" },
    { label: "Quantity", render: (row) => escapeHtml(row.quantity) + " " + escapeHtml(row.unit) },
  ], d("bom"));
  $("#routing-table").innerHTML = table([
    { label: "Step", key: "sequence" }, { label: "Code", key: "code" },
    { label: "Operation", key: "name" }, { label: "Station", key: "station_code" },
    { label: "Cycle", render: (row) => escapeHtml(row.ideal_cycle_seconds) + " sec" },
    { label: "Instruction", key: "instruction_title" },
  ], d("routing"));
  $("#maintenance-table").innerHTML = table([
    { label: "Ticket", key: "ticket_code" }, { label: "Station", key: "station_code" },
    { label: "Severity", render: (row) => badge(row.severity) },
    { label: "State", render: (row) => badge(row.state) }, { label: "Summary", key: "summary" },
    { label: "Action", render: (row) => row.state === "OPEN" && can("maintenance.manage")
      ? '<button class="row-action" data-close-ticket="' + escapeHtml(row.id) + '">Complete →</button>' : "—" },
  ], d("maintenance"));
  $("#maintenance-stations").innerHTML = table([
    { label: "Station", key: "code" }, { label: "Name", key: "name" },
    { label: "Area", key: "area" }, { label: "Type", key: "machine_type" },
    { label: "State", render: (row) => badge(row.state) },
  ], d("stations"));
  $("#telemetry-table").innerHTML = table([
    { label: "Station", key: "station_code" }, { label: "Metric", key: "metric" },
    { label: "Value", render: (row) => escapeHtml(row.value) + " " + escapeHtml(row.unit) },
    { label: "Source", key: "source" }, { label: "When", key: "observed_at" },
  ], d("telemetry"));
  $("#downtime-table").innerHTML = table([
    { label: "Order", key: "order_code" }, { label: "Station", key: "station_code" },
    { label: "Category", key: "category" }, { label: "Minutes", key: "minutes" },
    { label: "Reason", key: "reason" }, { label: "When", key: "recorded_at" },
  ], d("downtime"));
  $("#audit-table").innerHTML = table([
    { label: "Actor", key: "actor" }, { label: "Action", key: "action" },
    { label: "Entity", render: (row) => escapeHtml(row.entity_type) + " · " + escapeHtml(row.entity_id) },
    { label: "When", key: "occurred_at" },
  ], d("audit"));
  $("#transition-table").innerHTML = table([
    { label: "Entity", key: "entity_type" }, { label: "ID", key: "entity_id" },
    { label: "From", key: "from_state" }, { label: "To", render: (row) => badge(row.to_state) },
    { label: "Actor", key: "actor" }, { label: "Reason", key: "reason" },
    { label: "When", key: "occurred_at" },
  ], d("transitions"));
  $("#policy-json").textContent = JSON.stringify(data.policy || {}, null, 2);
  $("#station-list").innerHTML = d("stations").map((row) =>
    '<div class="station-row"><span class="station-info"><strong>' + escapeHtml(row.name) + '</strong><small>' +
    escapeHtml(row.area) + " · " + escapeHtml(row.machine_type) + "</small></span>" + badge(row.state) + "</div>",
  ).join("") || '<div class="empty-inline">No stations.</div>';
  $("#connector-list").innerHTML =
    '<div class="connector-row"><span class="connector-info"><strong>Telemetry simulator</strong><small>In-process SQLite journal</small></span>' +
    badge("READY") + '</div><div class="connector-row"><span class="connector-info"><strong>Maintenance bridge</strong><small>Threshold tickets · local only</small></span>' +
    badge("READY") + "</div>";
  $("#order-count").textContent = d("orders").length + " orders";
  updateSelectedOrder();
}

function engineeringAction(row) {
  if (row.state === "DRAFT" && can("engineering.manage")) {
    return '<button class="row-action" data-approve-eco="' + escapeHtml(row.id) + '">Approve →</button>';
  }
  if (row.state === "APPROVED" && can("engineering.manage")) {
    return '<button class="row-action" data-release-eco="' + escapeHtml(row.id) + '">Release →</button>';
  }
  return "—";
}

async function loadDashboard() {
  try {
    const dashboard = await request("/api/dashboard");
    if (can("quality.read")) dashboard.alerts = await request("/api/nonconformities");
    renderDashboard(dashboard);
  } catch (error) {
    $("#recent-orders").innerHTML = '<div class="empty-inline">' + escapeHtml(error.message) + "</div>";
  }
}

async function loadCollections() {
  const permissions = {
    orders: "order.read", products: "catalog.read", stations: "catalog.read",
    operators: "catalog.read", shifts: "schedule.read", materials: "catalog.read",
    instructions: "catalog.read", bom: "catalog.read", routing: "catalog.read",
    inspections: "quality.read", nonconformities: "quality.read", capa: "quality.read",
    calibrations: "calibration.manage", maintenance: "maintenance.read",
    engineering: "engineering.read", telemetry: "oee.read", downtime: "oee.read",
    audit: "audit.read", transitions: "audit.read", schedules: "schedule.read", dispatch: "schedule.read",
    material_quality: "quality.read",
    suppliers: "supplier.read",
    inventory: "inventory.read", cycle_counts: "inventory.read", inventory_movements: "inventory.read",
    scrap_requests: "inventory.read",
    handovers: "schedule.read",
  };
  await Promise.all(Object.entries(RESOURCES).map(async ([key, path]) => {
    if (!can(permissions[key])) {
      state.data[key] = [];
      return;
    }
    try {
      state.data[key] = await request(path);
    } catch (error) {
      state.data[key] = [];
      notify(key + ": " + error.message, true);
    }
  }));
  state.data.policy = await request("/api/system/policy").catch(() => ({}));
  renderTables();
  await loadDashboard();
}

function updateSelectedOrder() {
  const order = (state.data.orders || []).find((row) => row.id === state.selectedOrder);
  $("#selected-order-title").textContent = order
    ? order.order_code + " · " + order.product_code + " · " + order.state
    : "Choose a work order below";
  $$("[data-select-order]").forEach((button) => {
    button.closest("tr")?.classList.toggle("row-selected", button.dataset.selectOrder === state.selectedOrder);
  });
}

function showView(name) {
  if (!VIEW_LABELS[name]) return;
  $$(".view").forEach((view) => view.classList.toggle("active", view.id === "view-" + name));
  $$(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.view === name));
  $("#page-crumb").textContent = VIEW_LABELS[name];
  if (name === "dashboard") loadDashboard();
  else loadCollections();
}

function toggleModal(id, opened) {
  const target = $("#" + id);
  target.classList.toggle("hidden", !opened);
  if (opened) window.setTimeout(() => $("input,select,button", target)?.focus(), 20);
}

async function orderAction(action) {
  if (!state.selectedOrder) throw new Error("Select a work order first.");
  const base = "/api/orders/" + encodeURIComponent(state.selectedOrder);
  if (action === "downtime") {
    const reason = window.prompt("Describe the downtime reason");
    if (!reason) return;
    const minutes = Number(window.prompt("Downtime minutes", "12"));
    if (!Number.isFinite(minutes) || minutes <= 0) throw new Error("Enter downtime greater than zero.");
    await request(base + "/downtime", { method: "POST", body: { category: "OTHER", reason, minutes } });
  } else if (action === "simulate-next") {
    const pending = await request(base + "/next-instruction");
    if (pending.required) {
      window.alert(pending.content + "\n\nSafety: " + pending.safety_notes);
      if (!window.confirm("I read this instruction and will follow the listed safety notes.")) {
        throw new Error("Acknowledge the current work instruction before continuing.");
      }
      await request(base + "/instruction-acknowledgements", {
        method: "POST",
        body: {
          instruction_id: pending.instruction_id,
          revision: pending.revision,
          operator_code: pending.operator_code,
          acknowledge: true,
        },
      });
    }
    await request(base + "/simulate-next", { method: "POST", body: {} });
  } else {
    await request(base + "/" + action, { method: "POST", body: {} });
  }
  notify("Order action recorded: " + action);
  await loadCollections();
}

async function createOrder(event) {
  event.preventDefault();
  const payload = {
    product_code: $("#order-product").value,
    quantity: Number($("#order-quantity").value),
    priority: $("#order-priority").value,
    station_code: $("#order-station").value,
    operator_code: $("#order-operator").value,
    shift_code: $("#order-shift").value,
  };
  try {
    const result = await request("/api/orders", { method: "POST", body: payload });
    state.selectedOrder = result.id;
    toggleModal("order-modal", false);
    notify("Created draft " + result.order_code);
    showView("production");
  } catch (error) {
    $("#order-message").textContent = error.message;
  }
}

async function createDispatch(event) {
  event.preventDefault();
  const payload = {
    order_code: $("#dispatch-order").value,
    route_sequence: Number($("#dispatch-sequence").value),
    work_date: $("#dispatch-date").value,
    shift_code: $("#dispatch-shift").value,
    station_code: $("#dispatch-station").value,
    operator_code: $("#dispatch-operator").value,
    planned_start: $("#dispatch-start").value,
    planned_end: $("#dispatch-end").value,
  };
  try {
    const slot = await request("/api/dispatch/assignments", { method: "POST", body: payload });
    notify("Planned " + slot.order_code + " · " + slot.step_code);
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function receiveMaterial(event) {
  event.preventDefault();
  const payload = {
    lot_code: $("#receipt-lot").value.trim(),
    item_code: $("#receipt-item").value,
    supplier_code: $("#receipt-supplier-code").value,
    supplier_lot: $("#receipt-supplier-lot").value.trim(),
    quantity: Number($("#receipt-quantity").value),
    location: $("#receipt-location").value.trim(),
    expiry_at: $("#receipt-expiry").value || null,
  };
  try {
    const receipt = await request("/api/material-receipts", { method: "POST", body: payload });
    notify(receipt.lot_code + " received into quarantine");
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function registerSupplier(event) {
  event.preventDefault();
  try {
    const supplier = await request("/api/suppliers", {
      method: "POST",
      body: {
        supplier_code: $("#supplier-new-code").value.trim(),
        name: $("#supplier-new-name").value.trim(),
        risk_level: $("#supplier-new-risk").value,
      },
    });
    notify(supplier.supplier_code + " registered; quality assessment is still required.");
    event.currentTarget.reset();
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function assessSupplier(event) {
  event.preventDefault();
  const supplierCode = $("#supplier-qual-code").value;
  if (!supplierCode) return notify("Register a supplier before assessing it.", true);
  const itemCodes = Array.from($("#supplier-qual-items").selectedOptions).map((option) => option.value);
  try {
    const result = await request("/api/suppliers/" + encodeURIComponent(supplierCode) + "/qualifications", {
      method: "POST",
      body: {
        decision: $("#supplier-qual-decision").value,
        item_codes: itemCodes,
        valid_until: $("#supplier-qual-valid").value,
        evidence: $("#supplier-qual-evidence").value.trim(),
      },
    });
    notify(supplierCode + " assessment recorded: " + result.state);
    $("#supplier-qual-evidence").value = "";
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function moveInventory(event) {
  event.preventDefault();
  const lotCode = $("#inventory-move-lot").value;
  if (!lotCode) return notify("Choose a material lot with an available balance.", true);
  try {
    const movement = await request("/api/material-lots/" + encodeURIComponent(lotCode) + "/moves", {
      method: "POST",
      body: {
        to_location: $("#inventory-move-location").value.trim(),
        reason: $("#inventory-move-reason").value.trim(),
      },
    });
    notify(lotCode + " moved to " + movement.to_location);
    $("#inventory-move-reason").value = "";
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function requestScrap(event) {
  event.preventDefault();
  const lot = $("#scrap-lot").value;
  if (!lot) return notify("Choose a material lot.", true);
  try {
    const record = await request("/api/material-lots/" + encodeURIComponent(lot) + "/scrap-requests", {
      method: "POST", body: {
        quantity: Number($("#scrap-quantity").value), category: $("#scrap-category").value,
        reason: $("#scrap-reason").value.trim(),
      },
    });
    notify(record.request_code + " awaits an independent quality decision.");
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function createHandover(event) {
  event.preventDefault();
  try {
    const record = await request("/api/shift-handovers", { method: "POST", body: {
      shift_code: $("#handover-shift").value, work_date: $("#handover-date").value,
      summary: $("#handover-summary").value.trim(),
    } });
    notify(record.handover_code + " created.");
    await loadCollections();
  } catch (error) { notify(error.message, true); }
}

async function analyzeSpc(event) {
  event.preventDefault();
  const query = new URLSearchParams({
    product_code: $("#spc-product").value.trim(), revision: $("#spc-revision").value.trim(),
    characteristic: $("#spc-characteristic").value.trim(), phase: $("#spc-phase").value,
  });
  try {
    const chart = await request("/api/spc/chart?" + query.toString());
    $("#spc-result").textContent = JSON.stringify(chart, null, 2);
  } catch (error) { notify(error.message, true); }
}

async function openCycleCount(event) {
  event.preventDefault();
  const lotCode = $("#cycle-count-lot").value;
  if (!lotCode) return notify("Choose a material lot before opening a count.", true);
  try {
    const count = await request("/api/inventory/cycle-counts", {
      method: "POST", body: { lot_code: lotCode },
    });
    notify(count.count_code + " opened for " + lotCode);
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function inspectMaterial(event) {
  event.preventDefault();
  const lotCode = $("#material-inspection-lot").value;
  if (!lotCode) return notify("Receive a material lot before recording an incoming inspection.", true);
  try {
    const result = await request("/api/material-lots/" + encodeURIComponent(lotCode) + "/inspections", {
      method: "POST",
      body: {
        characteristic: $("#material-characteristic").value.trim(),
        measured_value: Number($("#material-measured").value),
        lower_limit: Number($("#material-lower").value),
        upper_limit: Number($("#material-upper").value),
        notes: $("#material-notes").value.trim(),
      },
    });
    notify(lotCode + " incoming inspection: " + result.outcome);
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function runDemo() {
  const button = $("#run-demo");
  button.disabled = true;
  button.textContent = "Running simulated flow…";
  try {
    const result = await request("/api/demo/run", { method: "POST", body: {} });
    state.selectedOrder = result.order.id;
    const serial = result.lot_release.serial_numbers[0];
    notify("Released " + result.lot_release.lot_code + "; serial " + serial);
    showView("traceability");
    $("#serial-search").value = serial;
    await loadCollections();
    await traceSerial(serial);
  } catch (error) {
    notify(error.message, true);
  } finally {
    button.disabled = false;
    button.textContent = "Run quality recovery demo ↗";
  }
}

function traceCard(title, columns, rows) {
  return '<article class="trace-card"><h3>' + escapeHtml(title) + "</h3>" + table(columns, rows) + "</article>";
}

async function traceSerial(serial) {
  if (!serial) return;
  const target = $("#trace-result");
  target.textContent = "Loading genealogy for " + serial + "…";
  try {
    const result = await request("/api/traceability/" + encodeURIComponent(serial));
    const product = result.serial;
    const materials = result.materials.map((row) => ({ ...row, material_lot_code: row.lot_code }));
    target.innerHTML =
      '<article class="trace-hero"><h2>' + escapeHtml(product.product_name) + "</h2><p>" +
      escapeHtml(product.serial_number) + " · " + escapeHtml(product.product_code) + " · Rev " +
      escapeHtml(product.revision) + " · " + escapeHtml(product.order_code) + " · Lot " +
      escapeHtml(product.lot_code) + " · " + escapeHtml(product.lot_state) + "</p></article>" +
      '<div class="trace-grid">' +
      traceCard("Incoming materials", [
        { label: "Item", key: "item_code" }, { label: "Material lot", key: "material_lot_code" },
        { label: "Supplier", render: (row) => escapeHtml(row.supplier_code || "Legacy seed") },
        { label: "Supplier lot", key: "supplier_lot" },
        { label: "Issued", render: (row) => escapeHtml(row.quantity) + " " + escapeHtml(row.unit) },
      ], materials) +
      traceCard("Inventory issue journal", [
        { label: "Material lot", key: "lot_code" }, { label: "Movement", render: (row) => badge(row.movement_type) },
        { label: "Order", key: "order_code" },
        { label: "Balance", render: (row) => escapeHtml(row.quantity_before) + " → " + escapeHtml(row.quantity_after) + " " + escapeHtml(row.unit) },
        { label: "Actor / time", render: (row) => escapeHtml(row.actor) + " · " + escapeHtml(row.occurred_at) },
      ], result.inventory_movements) +
      traceCard("Routing and machines", [
        { label: "Operation", key: "operation_name" }, { label: "Station", key: "station_code" },
        { label: "Operator", key: "operator_name" },
        { label: "Cycle", render: (row) => escapeHtml(row.cycle_seconds) + " sec" },
      ], result.operations) +
      traceCard("Inspections", [
        { label: "Phase", key: "phase" }, { label: "Characteristic", key: "characteristic" },
        { label: "Measurement", key: "measured_value" }, { label: "Outcome", render: (row) => badge(row.outcome) },
      ], result.inspections) +
      traceCard("Nonconformity and CAPA", [
        { label: "NC", key: "nc_code" }, { label: "State", render: (row) => badge(row.state) },
        { label: "Root cause", key: "root_cause" }, { label: "CAPA", key: "capa_state" },
      ], result.nonconformities) +
      traceCard("Simulated telemetry", [
        { label: "Station", key: "station_code" }, { label: "Metric", key: "metric" },
        { label: "Reading", render: (row) => escapeHtml(row.value) + " " + escapeHtml(row.unit) },
        { label: "Source", key: "source" },
      ], result.telemetry) +
      traceCard("State transitions", [
        { label: "Entity", key: "entity_type" },
        { label: "Transition", render: (row) => escapeHtml(row.from_state || "—") + " → " + escapeHtml(row.to_state) },
        { label: "Actor", key: "actor" }, { label: "Reason", key: "reason" },
      ], result.state_transitions) + "</div>";
  } catch (error) {
    target.innerHTML = '<div class="empty-state"><strong>Serial not found</strong><p>' + escapeHtml(error.message) + "</p></div>";
  }
}

async function proposeChange() {
  const title = window.prompt("Change title");
  if (!title) return;
  const reason = window.prompt("Reason for the change");
  if (!reason) return;
  try {
    const record = await request("/api/engineering-changes", {
      method: "POST", body: { product_code: "FLOW-100", title, reason },
    });
    notify("Created " + record.change_code);
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function rowAction(event) {
  const button = event.target.closest("[data-create-capa], [data-verify-capa], [data-calibrate], [data-close-ticket], [data-approve-eco], [data-release-eco], [data-release-dispatch], [data-cancel-dispatch], [data-material-history], [data-supplier-history], [data-supplier-score], [data-suspend-supplier], [data-reconcile-count], [data-cancel-count], [data-scrap-decision], [data-handover-view], [data-handover-item], [data-handover-publish], [data-handover-accept]");
  if (!button) return;
  try {
    if (button.dataset.createCapa) {
      const owner = window.prompt("CAPA owner");
      if (!owner) return;
      const rootCause = window.prompt("Verified or suspected root cause");
      if (!rootCause) return;
      const corrective = window.prompt("Corrective action");
      if (!corrective) return;
      const preventive = window.prompt("Preventive action");
      if (!preventive) return;
      const due = window.prompt("Due date (YYYY-MM-DD)", new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10));
      if (!due) return;
      await request("/api/nonconformities/" + button.dataset.createCapa + "/capa", {
        method: "POST", body: { owner, root_cause: rootCause, corrective_action: corrective, preventive_action: preventive, due_at: due },
      });
    } else if (button.dataset.verifyCapa) {
      const evidence = window.prompt("Verification evidence");
      if (!evidence) return;
      await request("/api/capa/" + button.dataset.verifyCapa + "/verify", { method: "POST", body: { evidence } });
    } else if (button.dataset.calibrate) {
      const certificate = window.prompt("New calibration certificate reference");
      if (!certificate) return;
      const due = window.prompt("Next due date (YYYY-MM-DD)", new Date(Date.now() + 365 * 86400000).toISOString().slice(0, 10));
      if (!due) return;
      await request("/api/calibrations/" + button.dataset.calibrate + "/complete", {
        method: "POST", body: { certificate_ref: certificate, calibrated_at: new Date().toISOString(), due_at: due },
      });
    } else if (button.dataset.closeTicket) {
      const resolution = window.prompt("Maintenance resolution note");
      if (!resolution) return;
      await request("/api/maintenance/" + button.dataset.closeTicket + "/complete", { method: "POST", body: { resolution } });
    } else if (button.dataset.approveEco) {
      await request("/api/engineering-changes/" + button.dataset.approveEco + "/approve", { method: "POST", body: {} });
    } else if (button.dataset.releaseEco) {
      await request("/api/engineering-changes/" + button.dataset.releaseEco + "/release", { method: "POST", body: {} });
    } else if (button.dataset.releaseDispatch) {
      await request("/api/dispatch/assignments/" + encodeURIComponent(button.dataset.releaseDispatch) + "/release", { method: "POST", body: {} });
    } else if (button.dataset.cancelDispatch) {
      const reason = window.prompt("Reason for cancelling this dispatch slot");
      if (!reason) return;
      await request("/api/dispatch/assignments/" + encodeURIComponent(button.dataset.cancelDispatch) + "/cancel", { method: "POST", body: { reason } });
    } else if (button.dataset.materialHistory) {
      const history = await request("/api/material-lots/" + encodeURIComponent(button.dataset.materialHistory) + "/inspections");
      const entries = history.map((row) => "#" + row.inspection_number + " " + row.outcome + " · " + row.characteristic + ": " + row.measured_value + " [" + row.lower_limit + ", " + row.upper_limit + "] · " + (row.inspector || "") + " · " + (row.inspected_at || "") + (row.notes ? "\n" + row.notes : ""));
      window.alert(entries.length ? entries.join("\n\n") : "No incoming inspection has been recorded for this lot.");
    } else if (button.dataset.supplierHistory) {
      const history = await request("/api/suppliers/" + encodeURIComponent(button.dataset.supplierHistory) + "/qualifications");
      const entries = history.map((row) => row.decision + " through " + row.valid_until + " · " + row.item_codes.join(", ") + " · " + row.assessed_by + (row.evidence ? "\n" + row.evidence : ""));
      window.alert(entries.length ? entries.join("\n\n") : "No supplier assessments have been recorded.");
    } else if (button.dataset.supplierScore) {
      const scorecard = await request("/api/suppliers/" + encodeURIComponent(button.dataset.supplierScore) + "/scorecard");
      window.alert(JSON.stringify(scorecard, null, 2));
    } else if (button.dataset.suspendSupplier) {
      const reason = window.prompt("Reason for suspending this supplier");
      if (!reason) return;
      await request("/api/suppliers/" + encodeURIComponent(button.dataset.suspendSupplier) + "/suspend", {
        method: "POST", body: { reason },
      });
    } else if (button.dataset.reconcileCount) {
      const counted = window.prompt("Physical quantity counted", button.dataset.expectedQuantity);
      if (counted === null || counted.trim() === "") return;
      const reason = window.prompt("Count evidence or variance explanation");
      if (!reason) return;
      await request("/api/inventory/cycle-counts/" + encodeURIComponent(button.dataset.reconcileCount) + "/reconcile", {
        method: "POST", body: { counted_quantity: Number(counted), reason },
      });
    } else if (button.dataset.cancelCount) {
      const reason = window.prompt("Reason for cancelling this count");
      if (!reason) return;
      await request("/api/inventory/cycle-counts/" + encodeURIComponent(button.dataset.cancelCount) + "/cancel", {
        method: "POST", body: { reason },
      });
    } else if (button.dataset.scrapDecision) {
      const decision = window.prompt("Enter APPROVED or REJECTED");
      if (!decision) return;
      const reason = window.prompt("Decision evidence");
      if (!reason) return;
      await request("/api/scrap-requests/" + encodeURIComponent(button.dataset.scrapDecision) + "/decision", {
        method: "POST", body: { decision, reason },
      });
    } else if (button.dataset.handoverView) {
      const record = await request("/api/shift-handovers/" + encodeURIComponent(button.dataset.handoverView));
      window.alert(JSON.stringify(record, null, 2));
      if (can("production.execute")) {
        const item = window.prompt("Enter an open item ID to resolve, or leave empty");
        if (item) {
          const resolution = window.prompt("Resolution evidence");
          if (resolution) await request("/api/shift-handovers/" + encodeURIComponent(button.dataset.handoverView) + "/items/" + encodeURIComponent(item) + "/resolve", { method: "POST", body: { resolution } });
        }
      }
    } else if (button.dataset.handoverItem) {
      const category = window.prompt("Category: PRODUCTION, QUALITY, MAINTENANCE, SAFETY or MATERIAL");
      if (!category) return;
      const description = window.prompt("Open item description");
      if (!description) return;
      const owner = window.prompt("Responsible person");
      if (!owner) return;
      await request("/api/shift-handovers/" + encodeURIComponent(button.dataset.handoverItem) + "/items", { method: "POST", body: { category, description, owner } });
    } else if (button.dataset.handoverPublish) {
      await request("/api/shift-handovers/" + encodeURIComponent(button.dataset.handoverPublish) + "/publish", { method: "POST", body: {} });
    } else if (button.dataset.handoverAccept) {
      const note = window.prompt("Acceptance note");
      if (!note) return;
      await request("/api/shift-handovers/" + encodeURIComponent(button.dataset.handoverAccept) + "/acknowledge", { method: "POST", body: { accepted: true, note } });
    }
    notify("Record updated.");
    await loadCollections();
  } catch (error) {
    notify(error.message, true);
  }
}

async function signIn(event) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try {
    const result = await request("/api/auth/login", {
      method: "POST", body: { username: form.get("username"), password: form.get("password") },
    });
    state.token = result.token;
    state.user = result.user;
    sessionStorage.setItem(TOKEN_KEY, result.token);
    sessionStorage.setItem(USER_KEY, JSON.stringify(result.user));
    $("#login-modal").classList.add("hidden");
    updateIdentity();
    await loadCollections();
    notify("Signed in as " + result.user.display_name);
  } catch (error) {
    $("#login-message").textContent = error.message;
  }
}

function bindEvents() {
  $("#main-nav").addEventListener("click", (event) => {
    const button = event.target.closest("[data-view]");
    if (button && !button.hidden) showView(button.dataset.view);
  });
  document.addEventListener("click", async (event) => {
    const viewLink = event.target.closest("[data-view-link]");
    if (viewLink) showView(viewLink.dataset.viewLink);
    const openAction = event.target.closest("[data-action]");
    if (openAction?.dataset.action === "open-order") toggleModal("order-modal", true);
    if (openAction?.dataset.action === "engineering-change") await proposeChange();
    const selected = event.target.closest("[data-select-order]");
    if (selected) {
      state.selectedOrder = selected.dataset.selectOrder;
      updateSelectedOrder();
    }
    const action = event.target.closest("[data-order-action]");
    if (action) {
      try {
        await orderAction(action.dataset.orderAction);
      } catch (error) {
        notify(error.message, true);
      }
    }
    await rowAction(event);
    if (event.target.matches("[data-close-modal]")) event.target.closest(".modal-backdrop").classList.add("hidden");
  });
  $("#login-form").addEventListener("submit", signIn);
  $("#order-form").addEventListener("submit", createOrder);
  $("#dispatch-form").addEventListener("submit", createDispatch);
  $("#receipt-form").addEventListener("submit", receiveMaterial);
  $("#supplier-register-form").addEventListener("submit", registerSupplier);
  $("#supplier-qualification-form").addEventListener("submit", assessSupplier);
  $("#inventory-move-form").addEventListener("submit", moveInventory);
  $("#cycle-count-form").addEventListener("submit", openCycleCount);
  $("#scrap-form").addEventListener("submit", requestScrap);
  $("#handover-form").addEventListener("submit", createHandover);
  $("#spc-form").addEventListener("submit", analyzeSpc);
  $("#receipt-item").addEventListener("change", refreshReceiptSupplierOptions);
  $("#material-inspection-form").addEventListener("submit", inspectMaterial);
  $("#inspection-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const orderId = $("#inspection-order").value;
    if (!orderId) return notify("Create and release a work order first.", true);
    try {
      const result = await request("/api/orders/" + encodeURIComponent(orderId) + "/inspections", {
        method: "POST",
        body: {
          phase: $("#inspection-phase").value,
          characteristic: $("#inspection-characteristic").value,
          measured_value: Number($("#inspection-value").value),
          lower_limit: Number($("#inspection-lower").value),
          upper_limit: Number($("#inspection-upper").value),
          notes: $("#inspection-notes").value,
        },
      });
      notify("Inspection result: " + result.outcome + (result.nonconformity ? " · " + result.nonconformity.nc_code : ""));
      await loadCollections();
    } catch (error) {
      notify(error.message, true);
    }
  });
  $("#login-username").addEventListener("change", (event) => {
    $("#login-password").value = DEMO_PASSWORDS[event.target.value] || "";
  });
  $("#supplier-qual-decision").addEventListener("change", (event) => {
    $("#supplier-qual-items").required = event.target.value === "APPROVED";
  });
  $("#user-chip").addEventListener("click", async () => {
    if (!state.token) return showLogin();
    try {
      await request("/api/auth/logout", { method: "POST", body: {} });
    } catch (error) {
      notify(error.message, true);
    }
    clearSession();
    showLogin("Signed out.");
  });
  $("#run-demo").addEventListener("click", runDemo);
  $("#refresh-button").addEventListener("click", loadCollections);
  $("#order-filter").addEventListener("input", (event) => {
    state.orderFilter = event.target.value;
    renderTables();
  });
  $("#trace-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    await traceSerial($("#serial-search").value.trim());
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") $$(".modal-backdrop").forEach((item) => item.classList.add("hidden"));
  });
}

async function bootstrap() {
  const localToday = new Date();
  $("#dispatch-date").value = [
    localToday.getFullYear(), String(localToday.getMonth() + 1).padStart(2, "0"),
    String(localToday.getDate()).padStart(2, "0"),
  ].join("-");
  $("#today-label").textContent = new Date().toLocaleDateString(undefined, {
    weekday: "short", month: "short", day: "numeric",
  });
  bindEvents();
  updateIdentity();
  if (!state.token) {
    showLogin();
    return;
  }
  try {
    state.user = await request("/api/auth/me");
    sessionStorage.setItem(USER_KEY, JSON.stringify(state.user));
    updateIdentity();
    await loadCollections();
  } catch (error) {
    clearSession();
    showLogin(error.message);
  }
}

document.addEventListener("DOMContentLoaded", bootstrap, { once: true });
