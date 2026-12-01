"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { outcomeMessage, handleSubmit } = require("../app.js");

const ALLOWED = { status: 200, body: { status: "allowed", receipt: { item: "Mulled wine", quantity: 2, total: "9.00" } } };
const REFUSED = { status: 200, body: { status: "refused", reason: "not_eligible" } };
const err = (status, reason) => ({ status, body: { status: "error", reason } });

test("allowed message shows item, quantity and total", () => {
  const m = outcomeMessage(ALLOWED);
  assert.equal(m.kind, "allowed");
  for (const part of ["Mulled wine", "2", "9.00"]) assert.ok(m.text.includes(part), part);
});

test("each outcome has distinct text", () => {
  const texts = [
    outcomeMessage(ALLOWED),
    outcomeMessage(REFUSED),
    outcomeMessage(err(400, "bad_input")),
    outcomeMessage(err(404, "unknown_citizen")),
    outcomeMessage(err(503, "registry_unavailable")),
    outcomeMessage(err(500, "internal_error")),
  ].map((m) => m.text);
  assert.equal(new Set(texts).size, texts.length);
});

test("registry unavailable says the order was not refused", () => {
  const m = outcomeMessage(err(503, "registry_unavailable"));
  assert.match(m.text, /not refused/i);
  assert.notEqual(m.text, outcomeMessage(REFUSED).text);
});

test("refused is not an error kind", () => {
  assert.equal(outcomeMessage(REFUSED).kind, "refused");
});

test("network failure and unparseable bodies fall back to the generic error", () => {
  const generic = outcomeMessage(err(500, "internal_error")).text;
  assert.equal(outcomeMessage({ status: 0, body: null }).text, generic);
  assert.equal(outcomeMessage(undefined).text, generic);
});

function fakeForm() {
  const idInput = { value: "NP-000123" };
  const qtyInput = { value: "2" };
  const button = { disabled: false };
  const result = { className: "", textContent: "" };
  return {
    idInput, button, result,
    dataset: { shop: "mulled-wine-stall" },
    elements: { registry_id: idInput, quantity: qtyInput },
    querySelector: (sel) => (sel === "button" ? button : result),
  };
}

async function submitWith(fetchImpl) {
  const original = globalThis.fetch;
  globalThis.fetch = fetchImpl;
  const form = fakeForm();
  try {
    await handleSubmit({ preventDefault() {}, currentTarget: form });
  } finally {
    globalThis.fetch = original;
  }
  return form;
}

const jsonResponse = (status, body) => async () => ({ status, json: async () => body });

test("Registry ID is cleared after allowed, refused, error and network failure", async () => {
  const cases = [
    jsonResponse(200, ALLOWED.body),
    jsonResponse(200, REFUSED.body),
    jsonResponse(503, { status: "error", reason: "registry_unavailable" }),
    async () => { throw new TypeError("network down"); },
  ];
  for (const fetchImpl of cases) {
    const form = await submitWith(fetchImpl);
    assert.equal(form.idInput.value, "");
    assert.equal(form.button.disabled, false);
    assert.ok(!form.result.textContent.includes("NP-000123"));
  }
});

test("request body has only shop, registry_id and quantity", async () => {
  let sent;
  await submitWith(async (url, opts) => {
    sent = { url, opts };
    return { status: 200, json: async () => REFUSED.body };
  });
  assert.equal(sent.url, "/api/orders");
  assert.deepEqual(Object.keys(JSON.parse(sent.opts.body)).sort(), ["quantity", "registry_id", "shop"]);
  assert.equal(JSON.parse(sent.opts.body).quantity, 2);
  assert.ok(!sent.url.includes("NP-"));
});
