"use strict";

// Browser sign-in with the Cognito managed login: authorization code flow + PKCE,
// no client secret. Tokens live in sessionStorage only (cleared on sign-out and
// when the tab closes). Settings come from config.js, written by Terraform.

var TOKEN_KEY = "grotto.tokens";
var FLOW_KEY = "grotto.flow";
var EXPIRY_MARGIN_MS = 30 * 1000;

function base64url(bytes) {
  var s = "";
  for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function randomString(byteCount) {
  var bytes = new Uint8Array(byteCount);
  crypto.getRandomValues(bytes);
  return base64url(bytes);
}

// S256 code challenge: base64url(SHA-256(verifier)).
async function challengeFor(verifier) {
  var digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return base64url(new Uint8Array(digest));
}

function config() {
  var c = typeof window !== "undefined" ? window.GROTTO_CONFIG : undefined;
  if (!c || !c.cognitoDomain || !c.clientId || !c.redirectUri) return null;
  return c;
}

function readTokens() {
  try {
    var t = JSON.parse(sessionStorage.getItem(TOKEN_KEY));
    if (t && t.access_token && t.expires_at - Date.now() > EXPIRY_MARGIN_MS) return t;
  } catch (e) { /* fall through */ }
  sessionStorage.removeItem(TOKEN_KEY);
  return null;
}

function currentToken() {
  var t = readTokens();
  return t ? t.access_token : undefined;
}

async function startLogin(c) {
  var verifier = randomString(48);
  var state = randomString(16);
  sessionStorage.setItem(FLOW_KEY, JSON.stringify({ verifier: verifier, state: state }));
  var params = new URLSearchParams({
    response_type: "code",
    client_id: c.clientId,
    redirect_uri: c.redirectUri,
    scope: "openid email",
    state: state,
    code_challenge_method: "S256",
    code_challenge: await challengeFor(verifier)
  });
  window.location.assign(c.cognitoDomain + "/oauth2/authorize?" + params.toString());
}

async function exchangeCode(c, code, flow) {
  var res = await fetch(c.cognitoDomain + "/oauth2/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      client_id: c.clientId,
      code: code,
      redirect_uri: c.redirectUri,
      code_verifier: flow.verifier
    }).toString(),
    credentials: "omit"
  });
  if (!res.ok) throw new Error("token exchange failed");
  var t = await res.json();
  sessionStorage.setItem(TOKEN_KEY, JSON.stringify({
    access_token: t.access_token,
    id_token: t.id_token,
    expires_at: Date.now() + Number(t.expires_in) * 1000
  }));
}

// Resolves true when a valid token is held. Otherwise redirects to the login page
// (and resolves false). Returns false without redirecting if config.js is missing.
async function ensureSignedIn() {
  var c = config();
  if (!c) return false;
  if (readTokens()) return true;

  var url = new URL(window.location.href);
  var code = url.searchParams.get("code");
  var state = url.searchParams.get("state");
  var flow = null;
  try { flow = JSON.parse(sessionStorage.getItem(FLOW_KEY)); } catch (e) { flow = null; }

  if (code && flow && state === flow.state) {
    sessionStorage.removeItem(FLOW_KEY);
    window.history.replaceState({}, document.title, url.pathname);
    try {
      await exchangeCode(c, code, flow);
      return true;
    } catch (e) {
      // fall through to a fresh login
    }
  }
  sessionStorage.removeItem(FLOW_KEY);
  await startLogin(c);
  return false;
}

function signOut() {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(FLOW_KEY);
  var c = config();
  if (!c) return;
  var params = new URLSearchParams({ client_id: c.clientId, logout_uri: c.redirectUri });
  window.location.assign(c.cognitoDomain + "/logout?" + params.toString());
}

if (typeof document !== "undefined") {
  window.GrottoAuth = { getToken: currentToken, ensureSignedIn: ensureSignedIn, signOut: signOut };
  document.addEventListener("DOMContentLoaded", async function () {
    var main = document.querySelector("main");
    var notice = document.getElementById("auth-notice");
    var signOutButton = document.getElementById("sign-out");
    if (signOutButton) signOutButton.addEventListener("click", signOut);
    var ok = await ensureSignedIn();
    if (ok) {
      if (main) main.hidden = false;
      if (signOutButton) signOutButton.hidden = false;
    } else if (!config() && notice) {
      notice.textContent = "Sign-in is not configured (config.js is missing).";
      notice.hidden = false;
    }
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { base64url: base64url, challengeFor: challengeFor };
}
