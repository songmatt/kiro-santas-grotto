"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { base64url, challengeFor } = require("../auth.js");

test("S256 challenge matches the RFC 7636 example", async () => {
  assert.equal(
    await challengeFor("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"),
    "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
  );
});

test("base64url has no padding or URL-unsafe characters", () => {
  assert.equal(base64url(new Uint8Array([251, 255, 254])), "-__-");
  assert.ok(!/[+/=]/.test(base64url(new Uint8Array(32).fill(255))));
});
