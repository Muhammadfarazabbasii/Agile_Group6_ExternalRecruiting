// All calls to the Python backend live here.
// The "user" is sent as headers. This is a development stand-in for a real login.

// In the cloud the frontend and the backend have different addresses. Set VITE_API_BASE_URL when building
// (for example https://my-backend.azurewebsites.net). Empty means: same address, as with the Vite dev proxy.
const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

let currentUser = { name: "Abbasi", role: "SOURCING_MANAGER" };
let token = null;

// Development mode: the chosen user is sent as headers. Login mode: the token from the login is sent instead.
export function setUser(user) {
  currentUser = user;
}

const TOKEN_KEY = "g6-token";

export function loadToken() {
  try {
    token = window.sessionStorage.getItem(TOKEN_KEY);
  } catch {
    token = null;
  }
  return token;
}

export function setToken(value) {
  token = value;
  try {
    if (value) window.sessionStorage.setItem(TOKEN_KEY, value);
    else window.sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    // storage not available: the login then only lasts until the page is reloaded
  }
}

async function request(path, options = {}) {
  const res = await fetch(API_BASE + path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-User-Role": currentUser.role,
      "X-User-Name": currentUser.name,
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  });
  if (res.status === 401 && token && path !== "/api/auth/login") {
    // The login ran out (12 hours) or is not valid any more: go back to the login page.
    setToken(null);
    window.location.reload();
  }
  if (!res.ok) {
    let message = `Error ${res.status}`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (data.detail && typeof data.detail.message === "string") message = data.detail.message; // offers: {code, message}
      else if (Array.isArray(data.detail)) message = data.detail.map((d) => d.msg).join(", ");
    } catch {
      // response had no JSON body, keep the default message
    }
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

const post = (path, body) => request(path, { method: "POST", body: body ? JSON.stringify(body) : undefined });
const patch = (path, body) => request(path, { method: "PATCH", body: JSON.stringify(body) });

export const api = {
  me: () => request("/api/auth/me"),
  login: (username, password) => post("/api/auth/login", { username, password }),
  // US-01 role catalogue
  seniorityLevels: () => request("/api/seniority-levels"),
  categories: () => request("/api/role-categories"),
  createCategory: (name) => post("/api/role-categories", { name }),
  renameCategory: (id, name) => patch(`/api/role-categories/${id}`, { name }),
  deactivateCategory: (id) => post(`/api/role-categories/${id}/deactivate`),
  activateCategory: (id) => post(`/api/role-categories/${id}/activate`),
  roles: () => request("/api/roles"),
  createRole: (category_id, name) => post("/api/roles", { category_id, name }),
  renameRole: (id, name) => patch(`/api/roles/${id}`, { name }),
  deactivateRole: (id) => post(`/api/roles/${id}/deactivate`),
  activateRole: (id) => post(`/api/roles/${id}/activate`),

  // US-06 external expert requests (camelCase field names, as in the interface draft for Groups 1, 3 and 7)
  catalogue: () => request("/api/catalogue"),
  requests: () => request("/api/requests"),
  createRequest: (body) => post("/api/requests", body),
  // US-07 approve, reject and send
  approveRequest: (id) => post(`/api/requests/${id}/approve`),
  rejectRequest: (id, reason) => post(`/api/requests/${id}/reject`, { reason }),
  requestSuppliers: (id) => request(`/api/requests/${id}/suppliers`),
  sendRequest: (id, supplierIds) => post(`/api/requests/${id}/send`, { supplierIds }),
  // US-08 offers and the price check
  offers: (requestId, params = {}) => {
    const q = new URLSearchParams({ requestId, ...Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v !== null && v !== undefined)) });
    return request(`/api/offers?${q.toString()}`);
  },
  // US-10 award, order, dashboard of the Contract Manager
  awardPreview: (requestId) => request(`/api/requests/${requestId}/award-preview`),
  award: (requestId, note) => post(`/api/requests/${requestId}/award`, note ? { note } : {}),
  ordersOverview: () => request("/api/orders/overview"),
  // US-11 hand-over of the expert: extend, cancel, the events of an order
  extendOrder: (orderId, body) => post(`/api/orders/${orderId}/extend`, body),
  cancelOrder: (orderId, body) => post(`/api/orders/${orderId}/cancel`, body),
  handover: (orderId) => request(`/api/orders/${orderId}/handover`),
  // US-12 timesheets, invoices, budget use
  billing: (orderId) => request(`/api/orders/${orderId}/billing`),
  approveTimesheet: (id, comment) => post(`/api/timesheets/${id}/approve`, comment ? { comment } : {}),
  rejectTimesheet: (id, comment) => post(`/api/timesheets/${id}/reject`, { comment }),
  recordTimesheet: (body) => post("/api/timesheets", body),
  recordInvoice: (body) => post("/api/invoices", body),
  // US-09 select an offer (the reason is mandatory)
  selectOffer: (offerId, reason) => post(`/api/offers/${offerId}/select`, { reason }),
  recordOffer: (body) => post("/api/offers", body),
  rateOverview: (roleId, seniority) =>
    request(`/api/rate-overview?role_id=${encodeURIComponent(roleId)}&seniority=${encodeURIComponent(seniority)}`),

  // US-02 suppliers and framework contracts
  suppliers: () => request("/api/suppliers"),
  createSupplier: (name, supplier_id) => post("/api/suppliers", supplier_id ? { name, supplier_id } : { name }),
  renameSupplier: (id, name) => patch(`/api/suppliers/${id}`, { name }),
  deactivateSupplier: (id) => post(`/api/suppliers/${id}/deactivate`),
  activateSupplier: (id) => post(`/api/suppliers/${id}/activate`),
  createContract: (body) => post("/api/framework-contracts", body),
  updateContract: (id, body) => patch(`/api/framework-contracts/${id}`, body),
  activateContract: (id) => post(`/api/framework-contracts/${id}/activate`),
  terminateContract: (id) => post(`/api/framework-contracts/${id}/terminate`),

  // US-02 take-over from Group 7 (Expert Supplier)
  group7Suppliers: () => request("/api/group7/suppliers"),
  importGroup7Suppliers: (supplier_ids) => post("/api/group7/import-suppliers", { supplier_ids }),

  // US-03 contract versions (negotiation rounds) and their rates
  catalogue: () => request("/api/catalogue"),
  versions: (contractId) => request(`/api/framework-contracts/${contractId}/versions`),
  createVersion: (contractId, body) => post(`/api/framework-contracts/${contractId}/versions`, body),
  saveRates: (versionId, body) => request(`/api/contract-versions/${versionId}/rates`, { method: "PUT", body: JSON.stringify(body) }),
  saveTravelCap: (versionId, cap) =>
    request(`/api/contract-versions/${versionId}/travel-cap`, { method: "PUT", body: JSON.stringify({ travel_surcharge_cap: cap }) }),
  changeVersionStatus: (versionId, status) => post(`/api/contract-versions/${versionId}/status`, { status }),
  compareVersions: (contractId, fromVersion, toVersion) =>
    request(`/api/framework-contracts/${contractId}/versions/compare?from_version=${fromVersion}&to_version=${toVersion}`),

  // shared audit trail, optionally only some entities
  auditLog: (entities = []) =>
    request("/api/audit-log" + (entities.length ? "?" + entities.map((e) => `entity=${encodeURIComponent(e)}`).join("&") : "")),
};
