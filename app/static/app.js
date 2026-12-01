"use strict";

/*
 * Stockroom web UI: a small single-page app with no build step and no dependencies.
 * All dynamic text is inserted with textContent/createTextNode, never innerHTML,
 * so user-supplied data (item names, notes, ...) cannot inject markup.
 */

// Change this to show prices in another currency (ISO 4217 code, e.g. "INR", "JPY").
const CURRENCY = "USD";
const PAGE_SIZE = 15;
const TOKEN_KEY = "stockroom.token";

const moneyFormat = new Intl.NumberFormat(undefined, { style: "currency", currency: CURRENCY });
const fmtMoney = (value) => moneyFormat.format(Number(value));
const fmtNumber = (value) => Number(value).toLocaleString();
const fmtDate = (iso) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

/* ------------------------------------------------------------------ DOM helpers */

function h(tag, props, ...children) {
  const el = document.createElement(tag);
  let pendingValue;
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "value") pendingValue = value;
    else if (key.startsWith("on") && typeof value === "function")
      el.addEventListener(key.slice(2).toLowerCase(), value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  // <select> needs its options to exist before a value can be chosen.
  if (pendingValue !== undefined) el.value = pendingValue;
  return el;
}

const root = document.getElementById("app");

function toast(message, kind = "info") {
  const box = document.getElementById("toast");
  const el = h("div", { class: `toast ${kind}` }, message);
  box.append(el);
  setTimeout(() => el.remove(), kind === "error" ? 6000 : 3000);
}

/* ------------------------------------------------------------------ API client */

const session = { token: sessionStorage.getItem(TOKEN_KEY), user: null };

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function errorMessage(res) {
  try {
    const data = await res.json();
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) {
      return data.detail
        .map((e) => `${(e.loc || []).slice(1).join(".") || "input"}: ${e.msg}`)
        .join("; ");
    }
  } catch {
    /* body was not JSON */
  }
  return `Request failed (${res.status})`;
}

async function api(method, path, { body, form, raw } = {}) {
  const headers = {};
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  let payload;
  if (form) {
    payload = new URLSearchParams(form);
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(path, { method, headers, body: payload });
  if (res.status === 401 && session.token) {
    signOut();
    throw new ApiError("Your session expired. Please sign in again.", 401);
  }
  if (!res.ok) throw new ApiError(await errorMessage(res), res.status);
  if (raw) return res;
  return res.status === 204 ? null : res.json();
}

function signOut() {
  session.token = null;
  session.user = null;
  sessionStorage.removeItem(TOKEN_KEY);
  renderLogin();
}

const canEdit = () => session.user && session.user.role !== "viewer";
const isAdmin = () => session.user && session.user.role === "admin";

/* ------------------------------------------------------------------ shared UI pieces */

// Column options: { num: true } right-aligns numbers; { wrap: true } lets long text wrap
// instead of stretching the table wider than its panel.
const cellClass = (column) => [column.num && "num", column.wrap && "wrap"].filter(Boolean).join(" ");

function dataTable(columns, rows, emptyText) {
  if (rows.length === 0) return h("div", { class: "empty" }, emptyText);
  return h(
    "div",
    { class: "table-wrap" },
    h(
      "table",
      null,
      h(
        "thead",
        null,
        h("tr", null, columns.map((c) => h("th", { class: cellClass(c) }, c.label)))
      ),
      h(
        "tbody",
        null,
        rows.map((cells) =>
          h(
            "tr",
            null,
            cells.map((cell, i) => h("td", { class: cellClass(columns[i]) }, cell))
          )
        )
      )
    )
  );
}

function stockBadge(item) {
  if (item.quantity === 0) return h("span", { class: "badge out" }, "Out of stock");
  if (item.low_stock) return h("span", { class: "badge low" }, "Low");
  return null;
}

function typeBadge(type) {
  const labels = { in: "Stock in", out: "Stock out", adjust: "Adjustment" };
  return h("span", { class: `badge ${type}` }, labels[type] || type);
}

function pager(state, total, onChange) {
  const from = total === 0 ? 0 : state.skip + 1;
  const to = Math.min(state.skip + PAGE_SIZE, total);
  return h(
    "div",
    { class: "pager" },
    h("span", null, `Showing ${from}-${to} of ${fmtNumber(total)}`),
    h(
      "div",
      { class: "buttons" },
      h(
        "button",
        {
          type: "button",
          disabled: state.skip === 0,
          onclick: () => onChange(Math.max(0, state.skip - PAGE_SIZE)),
        },
        "Previous"
      ),
      h(
        "button",
        {
          type: "button",
          disabled: state.skip + PAGE_SIZE >= total,
          onclick: () => onChange(state.skip + PAGE_SIZE),
        },
        "Next"
      )
    )
  );
}

function field(label, input, hint) {
  return h("label", { class: "field" }, h("span", null, label), input, hint && h("small", null, hint));
}

function modal(title, content) {
  const dialog = h(
    "dialog",
    { class: "modal", "aria-label": title },
    h(
      "div",
      { class: "modal-head" },
      h("h2", null, title),
      h(
        "button",
        { type: "button", class: "icon-btn", "aria-label": "Close", onclick: () => dialog.close() },
        "×"
      )
    ),
    content
  );
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

/** Wires a form to an async submit handler with a disabled button and inline error. */
function formWithErrors(fields, submitLabel, onSubmit, dialog) {
  const error = h("div", { class: "alert error", role: "alert", hidden: true });
  const submit = h("button", { type: "submit", class: "primary" }, submitLabel);
  const form = h(
    "form",
    { class: "form", novalidate: false },
    error,
    fields,
    h(
      "div",
      { class: "form-actions" },
      h("button", { type: "button", onclick: () => dialog().close() }, "Cancel"),
      submit
    )
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.hidden = true;
    submit.disabled = true;
    try {
      await onSubmit();
      dialog().close();
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
    } finally {
      submit.disabled = false;
    }
  });
  return form;
}

/* ------------------------------------------------------------------ shell & routing */

const ROUTES = {
  dashboard: { label: "Dashboard", render: renderDashboard },
  items: { label: "Items", render: renderItems },
  movements: { label: "Stock movements", render: renderMovements },
  users: { label: "Users", render: renderUsers, adminOnly: true },
};

function currentRouteName() {
  const name = location.hash.replace(/^#\/?/, "") || "dashboard";
  return ROUTES[name] ? name : "dashboard";
}

function renderShell(activeName, main) {
  const links = Object.entries(ROUTES)
    .filter(([, route]) => !route.adminOnly || isAdmin())
    .map(([name, route]) =>
      h("a", { href: `#/${name}`, "aria-current": name === activeName ? "page" : null }, route.label)
    );
  return h(
    "div",
    null,
    h(
      "header",
      { class: "topbar" },
      h("div", { class: "brand" }, h("img", { src: "/favicon.svg", alt: "" }), "Stockroom"),
      h("nav", { class: "nav", "aria-label": "Main" }, links),
      h(
        "div",
        { class: "userbox" },
        h("span", { class: "muted" }, `${session.user.username} (${session.user.role})`),
        h("button", { type: "button", class: "small", onclick: signOut }, "Sign out")
      )
    ),
    main
  );
}

async function render() {
  if (!session.token) return renderLogin();
  if (!session.user) {
    try {
      session.user = await api("GET", "/api/auth/me");
    } catch {
      return renderLogin();
    }
  }
  const name = currentRouteName();
  const route = ROUTES[name];
  if (route.adminOnly && !isAdmin()) {
    location.hash = "#/dashboard";
    return;
  }
  const main = h("main", { class: "content", id: "main" }, h("p", { class: "muted" }, "Loading..."));
  root.replaceChildren(renderShell(name, main));
  try {
    await route.render(main);
  } catch (err) {
    main.replaceChildren(h("div", { class: "alert error", role: "alert" }, err.message));
  }
}

window.addEventListener("hashchange", render);

/* ------------------------------------------------------------------ login */

function renderLogin() {
  const error = h("div", { class: "alert error", role: "alert", hidden: true });
  const username = h("input", {
    name: "username",
    autocomplete: "username",
    required: true,
    autofocus: true,
  });
  const password = h("input", {
    name: "password",
    type: "password",
    autocomplete: "current-password",
    required: true,
  });
  const submit = h("button", { type: "submit", class: "primary" }, "Sign in");
  const form = h(
    "form",
    { class: "form" },
    error,
    field("Username", username),
    field("Password", password),
    submit
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.hidden = true;
    submit.disabled = true;
    try {
      const data = await api("POST", "/api/auth/token", {
        form: { username: username.value, password: password.value },
      });
      session.token = data.access_token;
      sessionStorage.setItem(TOKEN_KEY, session.token);
      session.user = await api("GET", "/api/auth/me");
      location.hash = "#/dashboard";
      await render();
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
      submit.disabled = false;
    }
  });
  root.replaceChildren(
    h(
      "main",
      { class: "login" },
      h(
        "div",
        { class: "panel" },
        h("div", { class: "brand" }, h("img", { src: "/favicon.svg", alt: "" }), "Stockroom"),
        h("p", { class: "muted" }, "Sign in to manage your inventory"),
        form
      )
    )
  );
}

/* ------------------------------------------------------------------ dashboard */

async function renderDashboard(main) {
  const [summary, categories, lowStock] = await Promise.all([
    api("GET", "/api/reports/summary"),
    api("GET", "/api/reports/by-category"),
    api("GET", "/api/reports/low-stock"),
  ]);
  const card = (label, value, kind = "") =>
    h("div", { class: `card ${kind}` }, h("div", { class: "label" }, label), h("div", { class: "value" }, value));

  const lowTable = dataTable(
    [{ label: "Item", wrap: true }, { label: "Stock", num: true }, { label: "Reorder at", num: true }, { label: "" }],
    lowStock.map((item) => [
      `${item.sku} · ${item.name}`,
      fmtNumber(item.quantity),
      fmtNumber(item.reorder_level),
      stockBadge(item),
    ]),
    "Nothing to restock right now."
  );
  const categoryTable = dataTable(
    [{ label: "Category" }, { label: "Items", num: true }, { label: "Units", num: true }, { label: "Value", num: true }],
    categories.map((c) => [c.category, fmtNumber(c.item_count), fmtNumber(c.units), fmtMoney(c.value)]),
    "No items yet."
  );

  main.replaceChildren(
    h("h1", null, "Dashboard"),
    h(
      "section",
      { class: "cards" },
      card("Items", fmtNumber(summary.total_items)),
      card("Units in stock", fmtNumber(summary.total_units)),
      card("Stock value", fmtMoney(summary.total_value)),
      card("Low stock", fmtNumber(summary.low_stock_count), summary.low_stock_count > 0 ? "warn" : ""),
      card("Out of stock", fmtNumber(summary.out_of_stock_count), summary.out_of_stock_count > 0 ? "danger" : "")
    ),
    h(
      "div",
      { class: "grid-2" },
      h("section", { class: "panel" }, h("h2", null, "Needs restocking"), lowTable),
      h("section", { class: "panel" }, h("h2", null, "Value by category"), categoryTable)
    )
  );
}

/* ------------------------------------------------------------------ items */

async function renderItems(main) {
  const state = { search: "", category: "", lowOnly: false, skip: 0 };
  const results = h("div");

  async function loadCategories() {
    const categories = await api("GET", "/api/items/categories");
    categorySelect.replaceChildren(
      h("option", { value: "" }, "All categories"),
      // replaceChildren() does not flatten arrays (it would insert "[object ...]" text), so spread.
      ...categories.map((c) => h("option", { value: c }, c))
    );
    categorySelect.value = categories.includes(state.category) ? state.category : "";
  }

  async function load() {
    try {
      const params = new URLSearchParams({ skip: state.skip, limit: PAGE_SIZE });
      if (state.search) params.set("search", state.search);
      if (state.category) params.set("category", state.category);
      if (state.lowOnly) params.set("low_stock", "true");
      const page = await api("GET", `/api/items?${params}`);
      const rows = page.items.map((item) => [
        item.sku,
        item.name,
        item.category,
        fmtMoney(item.unit_price),
        fmtNumber(item.quantity),
        stockBadge(item),
        h(
          "div",
          { class: "actions" },
          canEdit() &&
            h("button", { type: "button", class: "small", onclick: () => openMovementForm(item, refresh) }, "Move stock"),
          canEdit() &&
            h("button", { type: "button", class: "small", onclick: () => openItemForm(item, refresh) }, "Edit"),
          isAdmin() &&
            h("button", { type: "button", class: "small danger", onclick: () => archive(item) }, "Archive")
        ),
      ]);
      results.replaceChildren(
        h("section", { class: "panel" },
          dataTable(
            [
              { label: "SKU" },
              { label: "Name", wrap: true },
              { label: "Category" },
              { label: "Price", num: true },
              { label: "Quantity", num: true },
              { label: "" },
              { label: "" },
            ],
            rows,
            "No items match your filters."
          ),
          pager(state, page.total, (skip) => {
            state.skip = skip;
            load();
          })
        )
      );
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function refresh() {
    await loadCategories();
    await load();
  }

  async function archive(item) {
    if (!confirm(`Archive "${item.name}"? It will be hidden, but its movement history is kept.`)) return;
    try {
      await api("DELETE", `/api/items/${item.id}`);
      toast("Item archived");
      await refresh();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  let debounce;
  const searchBox = h("input", {
    type: "search",
    placeholder: "Search name or SKU",
    "aria-label": "Search items",
    oninput: (event) => {
      clearTimeout(debounce);
      debounce = setTimeout(() => {
        state.search = event.target.value.trim();
        state.skip = 0;
        load();
      }, 300);
    },
  });
  const categorySelect = h("select", {
    "aria-label": "Filter by category",
    onchange: (event) => {
      state.category = event.target.value;
      state.skip = 0;
      load();
    },
  });
  const lowToggle = h(
    "label",
    { class: "check" },
    h("input", {
      type: "checkbox",
      onchange: (event) => {
        state.lowOnly = event.target.checked;
        state.skip = 0;
        load();
      },
    }),
    "Low stock only"
  );

  main.replaceChildren(
    h("h1", null, "Items"),
    h(
      "div",
      { class: "toolbar" },
      searchBox,
      categorySelect,
      lowToggle,
      h("span", { class: "spacer" }),
      canEdit() && h("button", { type: "button", class: "primary", onclick: () => openItemForm(null, refresh) }, "New item")
    ),
    results
  );
  await refresh();
}

function openItemForm(item, onSaved) {
  const editing = Boolean(item);
  let dialog;
  const inputs = {
    sku: h("input", { required: true, maxlength: 40, value: item ? item.sku : "", autocomplete: "off" }),
    name: h("input", { required: true, maxlength: 120, value: item ? item.name : "" }),
    category: h("input", { required: true, maxlength: 60, value: item ? item.category : "General" }),
    price: h("input", {
      type: "number",
      required: true,
      min: "0",
      step: "0.01",
      value: item ? item.unit_price : "",
    }),
    reorder: h("input", { type: "number", required: true, min: "0", step: "1", value: item ? item.reorder_level : 5 }),
    quantity: h("input", { type: "number", required: true, min: "0", step: "1", value: 0 }),
    description: h("textarea", { rows: 3, maxlength: 2000 }, item ? item.description : ""),
  };

  const fields = [
    h("div", { class: "row" }, field("SKU", inputs.sku), field("Category", inputs.category)),
    field("Name", inputs.name),
    h("div", { class: "row" }, field("Unit price", inputs.price), field("Reorder level", inputs.reorder, "Flag as low stock at or below this")),
    !editing && field("Initial quantity", inputs.quantity),
    field("Description", inputs.description),
  ];

  const body = () => {
    const payload = {
      sku: inputs.sku.value,
      name: inputs.name.value,
      category: inputs.category.value,
      unit_price: inputs.price.value,
      reorder_level: Number(inputs.reorder.value),
      description: inputs.description.value,
    };
    if (!editing) payload.quantity = Number(inputs.quantity.value || 0);
    return payload;
  };

  const form = formWithErrors(
    fields,
    editing ? "Save changes" : "Create item",
    async () => {
      await api(editing ? "PATCH" : "POST", editing ? `/api/items/${item.id}` : "/api/items", {
        body: body(),
      });
      toast(editing ? "Item updated" : "Item created");
      await onSaved();
    },
    () => dialog
  );
  dialog = modal(editing ? `Edit ${item.name}` : "New item", form);
}

function openMovementForm(item, onSaved) {
  let dialog;
  const type = h(
    "select",
    { onchange: syncLabels },
    h("option", { value: "in" }, "Stock in (received)"),
    h("option", { value: "out" }, "Stock out (removed)"),
    h("option", { value: "adjust" }, "Adjustment (stocktake count)")
  );
  const quantity = h("input", { type: "number", required: true, min: "1", step: "1", value: 1 });
  const quantityLabel = h("span", null, "Quantity");
  const note = h("input", { maxlength: 255, placeholder: "e.g. Order #1042, supplier delivery" });

  function syncLabels() {
    const adjusting = type.value === "adjust";
    quantityLabel.textContent = adjusting ? "Counted quantity (new total)" : "Quantity";
    quantity.min = adjusting ? "0" : "1";
    if (adjusting) quantity.value = item.quantity;
  }

  const fields = [
    h("p", { class: "muted" }, `${item.sku} · ${item.name} — currently ${fmtNumber(item.quantity)} in stock`),
    field("Movement type", type),
    h("label", { class: "field" }, quantityLabel, quantity),
    field("Note (optional)", note),
  ];

  const form = formWithErrors(
    fields,
    "Record movement",
    async () => {
      await api("POST", "/api/movements", {
        body: { item_id: item.id, type: type.value, quantity: Number(quantity.value), note: note.value },
      });
      toast("Stock updated");
      await onSaved();
    },
    () => dialog
  );
  dialog = modal("Move stock", form);
}

/* ------------------------------------------------------------------ movements */

async function renderMovements(main) {
  const state = { skip: 0 };
  const results = h("div");

  async function load() {
    try {
      const params = new URLSearchParams({ skip: state.skip, limit: PAGE_SIZE });
      const page = await api("GET", `/api/movements?${params}`);
      const rows = page.items.map((m) => [
        fmtDate(m.created_at),
        `${m.item_sku} · ${m.item_name}`,
        typeBadge(m.type),
        h("span", { class: m.quantity_change >= 0 ? "pos" : "neg" }, (m.quantity_change > 0 ? "+" : "") + fmtNumber(m.quantity_change)),
        fmtNumber(m.quantity_after),
        m.username,
        m.note,
      ]);
      results.replaceChildren(
        h("section", { class: "panel" },
          dataTable(
            [
              { label: "When" },
              { label: "Item", wrap: true },
              { label: "Type" },
              { label: "Change", num: true },
              { label: "After", num: true },
              { label: "By" },
              { label: "Note", wrap: true },
            ],
            rows,
            "No stock movements yet."
          ),
          pager(state, page.total, (skip) => {
            state.skip = skip;
            load();
          })
        )
      );
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function exportCsv() {
    try {
      const res = await api("GET", "/api/reports/movements.csv", { raw: true });
      const url = URL.createObjectURL(await res.blob());
      const link = h("a", { href: url, download: "stock-movements.csv" });
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  main.replaceChildren(
    h("h1", null, "Stock movements"),
    h(
      "div",
      { class: "toolbar" },
      h("span", { class: "muted" }, "Every change to stock is recorded here and can't be edited."),
      h("span", { class: "spacer" }),
      h("button", { type: "button", onclick: exportCsv }, "Export CSV")
    ),
    results
  );
  await load();
}

/* ------------------------------------------------------------------ users (admin) */

async function renderUsers(main) {
  const results = h("div");

  async function load() {
    try {
      const users = await api("GET", "/api/users");
      const rows = users.map((u) => {
        const self = u.id === session.user.id;
        const role = h(
          "select",
          {
            "aria-label": `Role for ${u.username}`,
            disabled: self,
            value: u.role,
            onchange: (event) => update(u, { role: event.target.value }),
          },
          ["admin", "staff", "viewer"].map((r) => h("option", { value: r }, r))
        );
        return [
          u.username,
          role,
          u.is_active ? h("span", { class: "badge in" }, "Active") : h("span", { class: "badge out" }, "Disabled"),
          fmtDate(u.created_at),
          h(
            "div",
            { class: "actions" },
            !self &&
              h(
                "button",
                { type: "button", class: "small", onclick: () => update(u, { is_active: !u.is_active }) },
                u.is_active ? "Deactivate" : "Reactivate"
              )
          ),
        ];
      });
      results.replaceChildren(
        h("section", { class: "panel" },
          dataTable(
            [{ label: "Username" }, { label: "Role" }, { label: "Status" }, { label: "Created" }, { label: "" }],
            rows,
            "No users."
          )
        )
      );
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function update(user, changes) {
    try {
      await api("PATCH", `/api/users/${user.id}`, { body: changes });
      toast("User updated");
    } catch (err) {
      toast(err.message, "error");
    }
    await load();
  }

  function openCreate() {
    let dialog;
    const username = h("input", { required: true, minlength: 3, maxlength: 50, autocomplete: "off" });
    const password = h("input", { type: "password", required: true, minlength: 8, maxlength: 72, autocomplete: "new-password" });
    const role = h(
      "select",
      { value: "viewer" },
      ["viewer", "staff", "admin"].map((r) => h("option", { value: r }, r))
    );
    const form = formWithErrors(
      [
        field("Username", username, "Letters, numbers, dot, dash and underscore"),
        field("Temporary password", password, "At least 8 characters"),
        field("Role", role, "viewer: read-only · staff: edit items and move stock · admin: everything"),
      ],
      "Create user",
      async () => {
        await api("POST", "/api/users", {
          body: { username: username.value, password: password.value, role: role.value },
        });
        toast("User created");
        await load();
      },
      () => dialog
    );
    dialog = modal("New user", form);
  }

  main.replaceChildren(
    h("h1", null, "Users"),
    h(
      "div",
      { class: "toolbar" },
      h("span", { class: "spacer" }),
      h("button", { type: "button", class: "primary", onclick: openCreate }, "New user")
    ),
    results
  );
  await load();
}

/* ------------------------------------------------------------------ start */

render();
