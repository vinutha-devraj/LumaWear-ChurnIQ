process.env.NODE_ENV = "test";
import test from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import jwt from "jsonwebtoken";

import {
  generateUnsubscribeToken,
  verifyUnsubscribeToken,
  generateUnsubscribeUrl,
  getUnsubscribeSecret,
  validateProductionSecrets,
  KNOWN_INSECURE_DEV_SECRETS,
} from "./unsubscribeToken.js";

import { app, User, Activity } from "../server.js";
import { getStrategyEmailContent } from "./retentionEmailTemplates.js";

// =====================================================================
// 1. PRODUCTION SECRET VALIDATION & SECURITY TESTS
// =====================================================================

test("Production Secret Validation: rejects missing UNSUBSCRIBE_SECRET in production mode", () => {
  const prodEnv = {
    NODE_ENV: "production",
    JWT_ACCESS_SECRET: "strong-random-jwt-access-secret-production-key-32ch",
    JWT_REFRESH_SECRET: "strong-random-jwt-refresh-secret-production-key-32ch",
    // UNSUBSCRIBE_SECRET is omitted
  };

  assert.throws(
    () => validateProductionSecrets(prodEnv),
    /UNSUBSCRIBE_SECRET environment variable is required and cannot be empty in production/
  );

  assert.throws(
    () => getUnsubscribeSecret(prodEnv),
    /UNSUBSCRIBE_SECRET environment variable is missing or empty in production mode/
  );
});

test("Production Secret Validation: rejects development-default UNSUBSCRIBE_SECRET in production", () => {
  for (const devDefault of KNOWN_INSECURE_DEV_SECRETS) {
    const prodEnv = {
      NODE_ENV: "production",
      JWT_ACCESS_SECRET: "strong-random-jwt-access-secret-production-key-32ch",
      JWT_REFRESH_SECRET: "strong-random-jwt-refresh-secret-production-key-32ch",
      UNSUBSCRIBE_SECRET: devDefault,
    };

    assert.throws(
      () => validateProductionSecrets(prodEnv),
      /UNSUBSCRIBE_SECRET cannot use a known development-default secret in production/
    );

    assert.throws(
      () => getUnsubscribeSecret(prodEnv),
      /UNSUBSCRIBE_SECRET cannot use a known development-default secret in production/
    );
  }
});

test("Production Secret Validation: rejects missing or development-default JWT secrets in production", () => {
  // Missing JWT_ACCESS_SECRET
  assert.throws(
    () =>
      validateProductionSecrets({
        NODE_ENV: "production",
        JWT_REFRESH_SECRET: "strong-random-refresh-secret-min-32-chars",
        UNSUBSCRIBE_SECRET: "strong-random-unsub-secret-min-32-chars",
      }),
    /JWT_ACCESS_SECRET \(or JWT_SECRET\) environment variable is required/
  );

  // Default JWT_ACCESS_SECRET
  assert.throws(
    () =>
      validateProductionSecrets({
        NODE_ENV: "production",
        JWT_ACCESS_SECRET: "change-this-development-secret",
        JWT_REFRESH_SECRET: "strong-random-refresh-secret-min-32-chars",
        UNSUBSCRIBE_SECRET: "strong-random-unsub-secret-min-32-chars",
      }),
    /JWT_ACCESS_SECRET cannot use a known development-default secret in production/
  );

  // Default JWT_REFRESH_SECRET
  assert.throws(
    () =>
      validateProductionSecrets({
        NODE_ENV: "production",
        JWT_ACCESS_SECRET: "strong-random-access-secret-min-32-chars",
        JWT_REFRESH_SECRET: "change-this-refresh-secret",
        UNSUBSCRIBE_SECRET: "strong-random-unsub-secret-min-32-chars",
      }),
    /JWT_REFRESH_SECRET cannot use a known development-default secret in production/
  );
});

test("Production Secret Validation: passes with strong dedicated secrets in production", () => {
  const strongProdEnv = {
    NODE_ENV: "production",
    JWT_ACCESS_SECRET: "b9c71a34d28e4692a7f80512e36b8994a5c378910dbe245a7698ef1234567890",
    JWT_REFRESH_SECRET: "f1a2b3c4d5e678901234567890abcdef1234567890abcdef1234567890abcdef",
    UNSUBSCRIBE_SECRET: "9876543210fedcba9876543210fedcba9876543210fedcba9876543210fedcba",
  };

  const validation = validateProductionSecrets(strongProdEnv);
  assert.equal(validation.valid, true);

  const secret = getUnsubscribeSecret(strongProdEnv);
  assert.equal(secret, strongProdEnv.UNSUBSCRIBE_SECRET);
});

test("Production Secret Validation: never leaks secret values in error messages", () => {
  const secretPlaceholder = "my-secret-value-that-should-never-leak";
  try {
    validateProductionSecrets({
      NODE_ENV: "production",
      UNSUBSCRIBE_SECRET: "",
      JWT_ACCESS_SECRET: secretPlaceholder,
    });
  } catch (err) {
    assert.ok(
      !err.message.includes(secretPlaceholder),
      "Error message must not include secret values"
    );
  }
});

test("Non-production: passes validation without throwing for local dev and tests", () => {
  assert.doesNotThrow(() => validateProductionSecrets({ NODE_ENV: "test" }));
  assert.doesNotThrow(() => validateProductionSecrets({ NODE_ENV: "development" }));
});

// =====================================================================
// 2. CRYPTOGRAPHIC TOKEN GENERATION & VERIFICATION UNIT TESTS
// =====================================================================

test("Token: generates a valid signed JWT for a valid email", () => {
  const email = "customer@example.com";
  const token = generateUnsubscribeToken(email);

  assert.ok(typeof token === "string", "Token must be a string");
  assert.ok(token.split(".").length === 3, "Token must be a valid 3-part JWT");

  const verification = verifyUnsubscribeToken(token);
  assert.equal(verification.valid, true);
  assert.equal(verification.email, "customer@example.com");
  assert.ok(verification.expiresAt instanceof Date);
});

test("Token: normalizes email to lowercase and trims whitespace", () => {
  const token = generateUnsubscribeToken("  User.Test@Example.COM  ");
  const verification = verifyUnsubscribeToken(token);

  assert.equal(verification.valid, true);
  assert.equal(verification.email, "user.test@example.com");
});

test("Token: rejects empty or non-string emails during generation", () => {
  assert.throws(() => generateUnsubscribeToken(""), /valid email string is required/);
  assert.throws(() => generateUnsubscribeToken("   "), /valid email string is required/);
  assert.throws(() => generateUnsubscribeToken(null), /valid email string is required/);
  assert.throws(() => generateUnsubscribeToken(undefined), /valid email string is required/);
  assert.throws(() => generateUnsubscribeToken(12345), /valid email string is required/);
});

test("Token: returns missing_token reason for empty or missing inputs", () => {
  assert.deepEqual(verifyUnsubscribeToken(""), { valid: false, reason: "missing_token" });
  assert.deepEqual(verifyUnsubscribeToken("   "), { valid: false, reason: "missing_token" });
  assert.deepEqual(verifyUnsubscribeToken(null), { valid: false, reason: "missing_token" });
  assert.deepEqual(verifyUnsubscribeToken(undefined), { valid: false, reason: "missing_token" });
});

test("Token: rejects malformed or tampered token signatures", () => {
  const validToken = generateUnsubscribeToken("victim@example.com");

  // Malformed structure
  assert.equal(verifyUnsubscribeToken("not.a.real.jwt.token").valid, false);
  assert.equal(verifyUnsubscribeToken("randomstring12345").valid, false);

  // Tampered payload
  const parts = validToken.split(".");
  const decodedPayload = JSON.parse(Buffer.from(parts[1], "base64url").toString("utf8"));
  decodedPayload.email = "attacker@example.com";
  const tamperedPayloadBase64 = Buffer.from(JSON.stringify(decodedPayload)).toString("base64url");
  const tamperedToken = `${parts[0]}.${tamperedPayloadBase64}.${parts[2]}`;

  const tamperedResult = verifyUnsubscribeToken(tamperedToken);
  assert.equal(tamperedResult.valid, false);
  assert.equal(tamperedResult.reason, "invalid_token");
});

test("Token: rejects tokens signed with an unapproved secret key", () => {
  const rogueSecret = "rogue-unauthorized-attacker-secret-key-min-32";
  const forgedToken = jwt.sign(
    {
      sub: "victim@example.com",
      email: "victim@example.com",
      action: "unsubscribe",
      scope: "marketing_emails",
    },
    rogueSecret,
    { expiresIn: "1h" }
  );

  const verification = verifyUnsubscribeToken(forgedToken);
  assert.equal(verification.valid, false);
  assert.equal(verification.reason, "invalid_token");
});

test("Token: correctly detects and reports expired tokens", () => {
  const expiredToken = generateUnsubscribeToken("old@example.com", { expiresIn: "-1s" });
  const result = verifyUnsubscribeToken(expiredToken);

  assert.equal(result.valid, false);
  assert.equal(result.reason, "expired_token");
  assert.ok(result.expiredAt instanceof Date);
});

test("Token: rejects JWTs with incorrect action or missing email payload", () => {
  const secret = getUnsubscribeSecret();

  const wrongActionToken = jwt.sign(
    { sub: "user@example.com", email: "user@example.com", action: "password_reset" },
    secret,
    { expiresIn: "1h" }
  );
  assert.deepEqual(verifyUnsubscribeToken(wrongActionToken), {
    valid: false,
    reason: "invalid_payload",
  });

  const missingEmailToken = jwt.sign(
    { action: "unsubscribe" },
    secret,
    { expiresIn: "1h" }
  );
  assert.deepEqual(verifyUnsubscribeToken(missingEmailToken), {
    valid: false,
    reason: "invalid_payload",
  });
});

test("Token: generateUnsubscribeUrl constructs trusted storefront URL with encoded params", () => {
  const url = generateUnsubscribeUrl("https://luma-wear-ecommerce-seven.vercel.app", "Test.User@Example.com");
  const parsed = new URL(url);

  assert.equal(parsed.origin, "https://luma-wear-ecommerce-seven.vercel.app");
  assert.equal(parsed.pathname, "/unsubscribe");
  assert.equal(parsed.searchParams.get("email"), "test.user@example.com");

  const tokenParam = parsed.searchParams.get("token");
  assert.ok(tokenParam, "URL must contain a token parameter");

  const verification = verifyUnsubscribeToken(tokenParam);
  assert.equal(verification.valid, true);
  assert.equal(verification.email, "test.user@example.com");
});

// =====================================================================
// 3. EMAIL LINK & HEADER INTEGRATION TESTS
// =====================================================================

test("Email Headers & Templates: retention templates preserve user-click unsubscribe links with tokens", () => {
  const mockCustomer = {
    _id: "test-cust-123",
    email: "customer@example.com",
    name: "Alex Customer",
  };

  const content = getStrategyEmailContent("inactivity_reengagement", mockCustomer);

  assert.ok(content.html.includes("/unsubscribe?email=customer%40example.com"), "HTML must include unsubscribe path");
  assert.ok(content.html.includes("&amp;token=") || content.html.includes("&token="), "HTML must include signed token");
  assert.ok(content.text.includes("/unsubscribe?email=customer%40example.com&token="), "Text must include signed token");
  assert.ok(content.html.includes("Notification Preferences"), "HTML must include Notification Preferences text");
  assert.ok(content.html.includes("Unsubscribe"), "HTML must include Unsubscribe text");
});

// =====================================================================
// 4. HTTP ENDPOINT TESTS (JSON & FORM-URLENCODED ONE-CLICK)
// =====================================================================

test("API Endpoint Suite: Unsubscribe Security, Authorization, and Idempotency", async (t) => {
  let server;
  let baseUrl;

  // Mock DB store for isolated test execution
  const mockUsers = new Map();
  const activityLogs = [];

  // Seed test users
  mockUsers.set("alice@example.com", {
    _id: "user-alice-1",
    email: "alice@example.com",
    marketingOptOut: false,
    isOptedOut: false,
    saveCalls: 0,
    async save() {
      this.saveCalls += 1;
      return this;
    },
  });

  mockUsers.set("bob@example.com", {
    _id: "user-bob-2",
    email: "bob@example.com",
    marketingOptOut: false,
    isOptedOut: false,
    saveCalls: 0,
    async save() {
      this.saveCalls += 1;
      return this;
    },
  });

  // Stub User.findOne and Activity.create
  const originalFindOne = User.findOne;
  const originalCreate = Activity.create;

  User.findOne = async (query) => {
    if (query?.email) {
      return mockUsers.get(query.email) || null;
    }
    return null;
  };

  Activity.create = async (activity) => {
    activityLogs.push(activity);
    return activity;
  };

  // Start test server on dynamic port
  await new Promise((resolve) => {
    server = http.createServer(app);
    server.listen(0, "127.0.0.1", () => {
      const port = server.address().port;
      baseUrl = `http://127.0.0.1:${port}`;
      resolve();
    });
  });

  t.after(() => {
    User.findOne = originalFindOne;
    Activity.create = originalCreate;
    server.close();
  });

  await t.test("Valid token: successfully unsubscribes recipient and sets preferences (JSON)", async () => {
    const email = "alice@example.com";
    const token = generateUnsubscribeToken(email);

    const res = await fetch(`${baseUrl}/api/auth/unsubscribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, email }),
    });

    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.success, true);
    assert.equal(body.email, email);

    const alice = mockUsers.get(email);
    assert.equal(alice.marketingOptOut, true);
    assert.equal(alice.isOptedOut, true);
    assert.equal(alice.saveCalls, 1);
  });

  await t.test("Idempotency: repeating valid unsubscribe requests is safe and succeeds", async () => {
    const email = "alice@example.com";
    const token = generateUnsubscribeToken(email);

    const res = await fetch(`${baseUrl}/api/auth/unsubscribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, email }),
    });

    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.success, true);

    const alice = mockUsers.get(email);
    assert.equal(alice.marketingOptOut, true);
    assert.equal(alice.isOptedOut, true);
    assert.equal(alice.saveCalls, 2);
  });

  await t.test("Missing token: rejects with 400 Bad Request and touches no user preferences", async () => {
    const bobBefore = { ...mockUsers.get("bob@example.com") };

    const res = await fetch(`${baseUrl}/api/auth/unsubscribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: "bob@example.com" }),
    });

    assert.equal(res.status, 400);
    const body = await res.json();
    assert.equal(body.success, false);
    assert.equal(body.reason, "missing_token");

    const bobAfter = mockUsers.get("bob@example.com");
    assert.equal(bobAfter.marketingOptOut, bobBefore.marketingOptOut);
    assert.equal(bobAfter.isOptedOut, bobBefore.isOptedOut);
    assert.equal(bobAfter.saveCalls, bobBefore.saveCalls);
  });

  await t.test("Invalid token: rejects with 400 Bad Request and touches no user preferences", async () => {
    const bobBefore = { ...mockUsers.get("bob@example.com") };

    const res = await fetch(`${baseUrl}/api/auth/unsubscribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: "invalid.jwt.token", email: "bob@example.com" }),
    });

    assert.equal(res.status, 400);
    const body = await res.json();
    assert.equal(body.success, false);
    assert.equal(body.reason, "invalid_token");

    const bobAfter = mockUsers.get("bob@example.com");
    assert.equal(bobAfter.marketingOptOut, bobBefore.marketingOptOut);
    assert.equal(bobAfter.isOptedOut, bobBefore.isOptedOut);
    assert.equal(bobAfter.saveCalls, bobBefore.saveCalls);
  });

  await t.test("Expired token: rejects with 400 Bad Request and touches no user preferences", async () => {
    const expiredToken = generateUnsubscribeToken("bob@example.com", { expiresIn: "-1s" });
    const bobBefore = { ...mockUsers.get("bob@example.com") };

    const res = await fetch(`${baseUrl}/api/auth/unsubscribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: expiredToken, email: "bob@example.com" }),
    });

    assert.equal(res.status, 400);
    const body = await res.json();
    assert.equal(body.success, false);
    assert.equal(body.reason, "expired_token");

    const bobAfter = mockUsers.get("bob@example.com");
    assert.equal(bobAfter.marketingOptOut, bobBefore.marketingOptOut);
    assert.equal(bobAfter.isOptedOut, bobBefore.isOptedOut);
    assert.equal(bobAfter.saveCalls, bobBefore.saveCalls);
  });

  await t.test("Email mismatch security: rejects if token belongs to Alice but email claims Bob (403)", async () => {
    const aliceToken = generateUnsubscribeToken("alice@example.com");
    const bobBefore = { ...mockUsers.get("bob@example.com") };
    const aliceBeforeSaveCalls = mockUsers.get("alice@example.com").saveCalls;

    const res = await fetch(`${baseUrl}/api/auth/unsubscribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: aliceToken, email: "bob@example.com" }),
    });

    assert.equal(res.status, 403);
    const body = await res.json();
    assert.equal(body.success, false);
    assert.equal(body.reason, "email_mismatch");

    // Verify Bob is not modified
    const bobAfter = mockUsers.get("bob@example.com");
    assert.equal(bobAfter.marketingOptOut, false);
    assert.equal(bobAfter.isOptedOut, false);
    assert.equal(bobAfter.saveCalls, bobBefore.saveCalls);

    // Verify Alice is also not modified
    assert.equal(mockUsers.get("alice@example.com").saveCalls, aliceBeforeSaveCalls);
  });

  await t.test("One-Click Endpoint: RFC 8058 simulated POST with application/x-www-form-urlencoded body", async () => {
    const email = "bob@example.com";
    const token = generateUnsubscribeToken(email);

    // Simulated email provider POST (RFC 8058: List-Unsubscribe=One-Click in form-urlencoded body, query token/email)
    const url = `${baseUrl}/api/auth/unsubscribe/one-click?token=${encodeURIComponent(token)}&email=${encodeURIComponent(email)}`;
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
      },
      body: "List-Unsubscribe=One-Click",
    });

    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.success, true);
    assert.equal(body.email, email);

    const bob = mockUsers.get(email);
    assert.equal(bob.marketingOptOut, true);
    assert.equal(bob.isOptedOut, true);
    assert.equal(bob.saveCalls, 1);
  });

  await t.test("One-Click Endpoint: form-urlencoded body containing token and email", async () => {
    const email = "bob@example.com";
    const token = generateUnsubscribeToken(email);

    const formParams = new URLSearchParams();
    formParams.set("token", token);
    formParams.set("email", email);
    formParams.set("List-Unsubscribe", "One-Click");

    const res = await fetch(`${baseUrl}/api/auth/unsubscribe/one-click`, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
      },
      body: formParams.toString(),
    });

    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.success, true);
    assert.equal(body.email, email);
  });

  await t.test("One-Click Endpoint: rejects invalid or tampered form requests without altering data", async () => {
    const bobBefore = { ...mockUsers.get("bob@example.com") };

    const res = await fetch(`${baseUrl}/api/auth/unsubscribe/one-click`, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
      },
      body: "token=invalid.tampered.token&email=bob%40example.com&List-Unsubscribe=One-Click",
    });

    assert.equal(res.status, 400);
    const body = await res.json();
    assert.equal(body.success, false);
    assert.equal(body.reason, "invalid_token");

    const bobAfter = mockUsers.get("bob@example.com");
    assert.equal(bobAfter.saveCalls, bobBefore.saveCalls);
  });

  await t.test("Logging audit: raw token is NEVER logged in Activity records", () => {
    assert.ok(activityLogs.length > 0, "Activity records must be created");

    for (const log of activityLogs) {
      const serialized = JSON.stringify(log);
      assert.ok(
        !serialized.includes("eyJh"),
        "Raw JWT token header must not appear in activity logs"
      );
      assert.ok(
        !log.metadata?.token,
        "Metadata must not contain raw token property"
      );
    }
  });
});
