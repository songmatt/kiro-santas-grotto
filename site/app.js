"use strict";

// Order forms for the two shops. The browser sends only {shop, registry_id, quantity}.
// Prices and limits live on the server. The Registry ID is cleared after every attempt
// and is never put in a URL, storage or the page text.

var ORDERS_URL = "/api/orders";

// The signed-in shopper's access token (see auth.js), or undefined.
function getToken() {
  return typeof window !== "undefined" && window.GrottoAuth ? window.GrottoAuth.getToken() : undefined;
}

// Pure: maps the API outcome to { kind, text }. `response` is { status, body },
// where status is the HTTP status (0 when the request never completed).
function outcomeMessage(response) {
  var body = (response && response.body) || {};
  var status = body.status;
  var reason = body.reason;

  if (status === "allowed" && body.receipt) {
    var r = body.receipt;
    return {
      kind: "allowed",
      text: "Order confirmed: " + r.quantity + " x " + r.item + ", total £" + r.total + "."
    };
  }
  if (status === "refused") {
    return { kind: "refused", text: "Sorry, this order was refused. You are not eligible for this purchase." };
  }
  if (status === "error") {
    if (reason === "bad_input") {
      return { kind: "error", text: "Check your details: the Registry ID must look like NP-123456 and the quantity must be a whole number within the shop's limit." };
    }
    if (reason === "unknown_citizen") {
      return { kind: "error", text: "That Registry ID was not found. Check it and try again." };
    }
    if (reason === "registry_unavailable") {
      return { kind: "error", text: "The Registry is not answering right now. Your order was not refused. Please try again in a moment." };
    }
  }
  if (response && response.status === 401) {
    return { kind: "error", text: "Please sign in to place an order." };
  }
  return { kind: "error", text: "Something went wrong. Your order was not placed. Please try again." };
}

async function sendOrder(payload) {
  var headers = { "Content-Type": "application/json" };
  var token = getToken();
  if (token) {
    headers["Authorization"] = "Bearer " + token;
  }
  try {
    var res = await fetch(ORDERS_URL, {
      method: "POST",
      headers: headers,
      body: JSON.stringify(payload),
      cache: "no-store",
      credentials: "omit"
    });
    var body = null;
    try {
      body = await res.json();
    } catch (e) {
      body = null;
    }
    return { status: res.status, body: body };
  } catch (e) {
    return { status: 0, body: null };
  }
}

async function handleSubmit(event) {
  event.preventDefault();
  var form = event.currentTarget;
  var idInput = form.elements["registry_id"];
  var qtyInput = form.elements["quantity"];
  var button = form.querySelector("button");
  var result = form.querySelector(".result");

  var payload = {
    shop: form.dataset.shop,
    registry_id: idInput.value,
    quantity: Number(qtyInput.value)
  };

  button.disabled = true;
  result.className = "result";
  result.textContent = "Checking...";
  try {
    var outcome = outcomeMessage(await sendOrder(payload));
    result.className = "result " + outcome.kind;
    result.textContent = outcome.text;
  } finally {
    payload = null;
    idInput.value = "";
    button.disabled = false;
  }
}

if (typeof document !== "undefined") {
  document.querySelectorAll("form[data-shop]").forEach(function (form) {
    form.addEventListener("submit", handleSubmit);
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { outcomeMessage: outcomeMessage, handleSubmit: handleSubmit };
}
