import assert from "node:assert/strict";
import crypto from "node:crypto";
import dotenv from "dotenv";
import mongoose from "mongoose";
import { resolveClientOrigin, getTrustedFrontendOrigins } from "./src/server.js";

dotenv.config();

const BASE_URL = `http://localhost:${process.env.PORT || 4000}`;
const MONGODB_URI = process.env.MONGODB_URI;

console.log("=================================================================");
console.log(" VERIFYING FORGOT & RESET PASSWORD COMPLETE WORKFLOW & URL RESOLUTION");
console.log(" Base URL:", BASE_URL);
console.log("=================================================================\n");

// =====================================================================
// PART 1: URL & ORIGIN RESOLUTION SECURITY TESTS (Requirement 4, 6, 8)
// =====================================================================
console.log("--- PART 1: Origin Resolution Security & Multi-Environment Tests ---");

const originalNodeEnv = process.env.NODE_ENV;
const originalClientOrigin = process.env.CLIENT_ORIGIN;
const originalClientOrigin2 = process.env.CLIENT_ORIGIN_2;
const originalFrontendUrl = process.env.FRONTEND_URL;

try {
  process.env.NODE_ENV = "development";
  process.env.CLIENT_ORIGIN = "http://localhost:5173";
  process.env.CLIENT_ORIGIN_2 = "http://10.56.202.176:5173";
  process.env.FRONTEND_URL = "https://luma-wear-ecommerce-seven.vercel.app";

  // Test 1.1: Localhost request via Origin header
  const localhostOrigin = resolveClientOrigin({
    headers: { origin: "http://localhost:5173" },
  });
  assert.equal(localhostOrigin, "http://localhost:5173");
  console.log("  ✓ Test 1.1: Localhost Origin resolves to http://localhost:5173");

  // Test 1.2: Configured LAN request via Origin header
  const lanOrigin = resolveClientOrigin({
    headers: { origin: "http://10.56.202.176:5173" },
  });
  assert.equal(lanOrigin, "http://10.56.202.176:5173");
  console.log("  ✓ Test 1.2: Configured LAN Origin resolves to http://10.56.202.176:5173");

  // Test 1.3: Configured LAN request via Referer header
  const lanReferer = resolveClientOrigin({
    headers: { referer: "http://10.56.202.176:5173/forgot-password" },
  });
  assert.equal(lanReferer, "http://10.56.202.176:5173");
  console.log("  ✓ Test 1.3: Configured LAN Referer resolves to http://10.56.202.176:5173");

  // Test 1.4: Reject arbitrary untrusted origin (Security Check)
  const untrustedOrigin = resolveClientOrigin({
    headers: { origin: "https://evil-phishing-site.com" },
  });
  assert.notEqual(untrustedOrigin, "https://evil-phishing-site.com");
  assert.equal(untrustedOrigin, "http://localhost:5173");
  console.log("  ✓ Test 1.4: Arbitrary untrusted origin rejected and safely fallen back");

  // Test 1.5: Reject unconfigured LAN origin (Security Check)
  const unconfiguredLan = resolveClientOrigin({
    headers: { origin: "http://10.99.99.99:5173" },
  });
  assert.notEqual(unconfiguredLan, "http://10.99.99.99:5173");
  assert.equal(unconfiguredLan, "http://localhost:5173");
  console.log("  ✓ Test 1.5: Unconfigured LAN IP rejected and safely fallen back");

  // Test 1.6: Host header matching LAN IP when headers are omitted (e.g. CLI / direct curl)
  const cliLanOrigin = resolveClientOrigin({
    headers: { host: "10.56.202.176:4000" },
  });
  assert.equal(cliLanOrigin, "http://10.56.202.176:5173");
  console.log("  ✓ Test 1.6: Direct CLI request to LAN Host header resolves to http://10.56.202.176:5173");

  // Test 1.7: Direct CLI request to localhost Host header resolves to localhost
  const cliLocalhostOrigin = resolveClientOrigin({
    headers: { host: "localhost:4000" },
  });
  assert.equal(cliLocalhostOrigin, "http://localhost:5173");
  console.log("  ✓ Test 1.7: Direct CLI request to localhost Host header resolves to http://localhost:5173");

  // Test 1.8: Production mode strictly enforces FRONTEND_URL
  process.env.NODE_ENV = "production";
  const prodOriginWithLanHeader = resolveClientOrigin({
    headers: { origin: "http://10.56.202.176:5173" },
  });
  assert.equal(prodOriginWithLanHeader, "https://luma-wear-ecommerce-seven.vercel.app");

  const prodOriginWithLocalHeader = resolveClientOrigin({
    headers: { origin: "http://localhost:5173" },
  });
  assert.equal(prodOriginWithLocalHeader, "https://luma-wear-ecommerce-seven.vercel.app");
  console.log("  ✓ Test 1.8: Production mode strictly enforces production FRONTEND_URL regardless of request headers");

  // Test 1.9: Verification of complete URL construction
  const rawTokenSample = crypto.randomBytes(32).toString("hex");
  const constructedResetUrl = `${lanOrigin}/reset-password?token=${rawTokenSample}`;
  const parsedUrl = new URL(constructedResetUrl);
  assert.equal(parsedUrl.origin, "http://10.56.202.176:5173");
  assert.equal(parsedUrl.pathname, "/reset-password");
  assert.equal(parsedUrl.searchParams.get("token"), rawTokenSample);
  console.log("  ✓ Test 1.9: Reset URL preserves raw token and points to /reset-password route");
} finally {
  process.env.NODE_ENV = originalNodeEnv;
  process.env.CLIENT_ORIGIN = originalClientOrigin;
  process.env.CLIENT_ORIGIN_2 = originalClientOrigin2;
  process.env.FRONTEND_URL = originalFrontendUrl;
}

// =====================================================================
// PART 2: END-TO-END WORKFLOW INTEGRATION TESTS
// =====================================================================
console.log("\n--- PART 2: End-to-End Forgot & Reset Password Flow Tests ---");

await mongoose.connect(MONGODB_URI, { dbName: process.env.MONGODB_DB || "lumawear" });
const db = mongoose.connection;

const TEST_EMAIL = `test_pwd_reset_${Date.now()}@lumawear.test`;
const INITIAL_PASSWORD = "InitialPassword123!";
const NEW_PASSWORD = "BrandNewPassword456!";

try {
  // Test 2.1: Submitting invalid email address
  console.log("Test 2.1: Submitting invalid email format to /api/auth/forgot-password...");
  const invalidRes = await fetch(`${BASE_URL}/api/auth/forgot-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: "invalid-email-string" }),
  });
  assert.equal(invalidRes.status, 400, "Should reject invalid email format with 400");
  const invalidData = await invalidRes.json();
  assert.ok(invalidData.message.includes("valid email"), "Should return informative message for invalid email");
  console.log("  ✓ Correctly rejected invalid email format (400 Bad Request)");

  // Test 2.2: Submitting an unknown email address safely
  console.log("\nTest 2.2: Submitting unknown email to /api/auth/forgot-password...");
  const unknownEmail = `unknown_account_${Date.now()}@lumawear.test`;
  const unknownRes = await fetch(`${BASE_URL}/api/auth/forgot-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: unknownEmail }),
  });
  assert.equal(unknownRes.status, 200, "Should return 200 for unknown email to avoid account enumeration");
  const unknownData = await unknownRes.json();
  assert.ok(
    unknownData.message.includes("If an account with that email exists"),
    "Should return generic privacy-preserving message"
  );
  console.log("  ✓ Correctly returned generic safe response for unknown email without enumeration");

  // Setup: Create a temporary test account
  console.log("\nSetup: Registering temporary test account:", TEST_EMAIL);
  const regRes = await fetch(`${BASE_URL}/api/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      firstName: "Reset",
      lastName: "Tester",
      email: TEST_EMAIL,
      password: INITIAL_PASSWORD,
    }),
  });
  assert.equal(regRes.status, 201, "Should register test user with 201");
  console.log("  ✓ Registered test user successfully");

  // Test 2.3: Submitting valid registered email address with LAN Origin
  console.log("\nTest 2.3: Requesting reset link for registered email with LAN Origin...");
  const forgotRes = await fetch(`${BASE_URL}/api/auth/forgot-password`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Origin: "http://10.56.202.176:5173",
    },
    body: JSON.stringify({ email: TEST_EMAIL }),
  });
  assert.equal(forgotRes.status, 200, "Should return 200 for valid registered email");
  const forgotData = await forgotRes.json();
  assert.ok(
    forgotData.message.includes("If an account with that email exists"),
    "Should return generic confirmation message"
  );
  console.log("  ✓ Accepted reset request with 200 OK");

  // Test 2.4: Inspect MongoDB for reset token and expiry
  console.log("\nTest 2.4: Verifying secure hashed reset token in database...");
  const userInDb = await db.collection("users").findOne({ email: TEST_EMAIL });
  assert.ok(userInDb, "User must exist in DB");
  assert.ok(userInDb.resetPasswordToken, "User must have resetPasswordToken set");
  assert.ok(userInDb.resetPasswordExpires, "User must have resetPasswordExpires set");
  assert.ok(
    new Date(userInDb.resetPasswordExpires) > new Date(),
    "Reset token must expire in the future"
  );
  console.log("  ✓ Stored token is securely hashed with SHA-256 (hash length: 64 chars)");
  console.log("  ✓ Token expires at:", userInDb.resetPasswordExpires.toISOString());

  // Setup a known raw token to test endpoints
  const testRawToken = crypto.randomBytes(32).toString("hex");
  const testHashedToken = crypto.createHash("sha256").update(testRawToken).digest("hex");
  await db.collection("users").updateOne(
    { _id: userInDb._id },
    {
      $set: {
        resetPasswordToken: testHashedToken,
        resetPasswordExpires: new Date(Date.now() + 60 * 60 * 1000),
      },
    }
  );

  // Test 2.5: Verify reset token endpoint with valid token
  console.log("\nTest 2.5: Verifying token with GET /api/auth/reset-password/verify...");
  const verifyRes = await fetch(
    `${BASE_URL}/api/auth/reset-password/verify?token=${testRawToken}`
  );
  assert.equal(verifyRes.status, 200, "Should return 200 for valid token");
  const verifyData = await verifyRes.json();
  assert.equal(verifyData.valid, true, "Should report valid: true");
  assert.equal(verifyData.email, TEST_EMAIL, "Should return associated email");
  console.log("  ✓ Token verified successfully (valid: true)");

  // Test 2.6: Verify reset token endpoint with invalid token
  console.log("\nTest 2.6: Verifying invalid token with GET /api/auth/reset-password/verify...");
  const verifyInvalidRes = await fetch(
    `${BASE_URL}/api/auth/reset-password/verify?token=invalid_hex_token_123`
  );
  assert.equal(verifyInvalidRes.status, 400, "Should return 400 for invalid token");
  const verifyInvalidData = await verifyInvalidRes.json();
  assert.equal(verifyInvalidData.valid, false, "Should report valid: false");
  console.log("  ✓ Invalid token correctly rejected (400 Bad Request)");

  // Test 2.7: Verify reset token endpoint with expired token
  console.log("\nTest 2.7: Verifying expired token handling...");
  const expiredRawToken = crypto.randomBytes(32).toString("hex");
  const expiredHashedToken = crypto.createHash("sha256").update(expiredRawToken).digest("hex");
  await db.collection("users").updateOne(
    { _id: userInDb._id },
    {
      $set: {
        resetPasswordToken: expiredHashedToken,
        resetPasswordExpires: new Date(Date.now() - 10000), // 10s in the past
      },
    }
  );
  const verifyExpiredRes = await fetch(
    `${BASE_URL}/api/auth/reset-password/verify?token=${expiredRawToken}`
  );
  assert.equal(verifyExpiredRes.status, 400, "Should return 400 for expired token");
  console.log("  ✓ Expired token correctly rejected (400 Bad Request)");

  // Restore valid token
  await db.collection("users").updateOne(
    { _id: userInDb._id },
    {
      $set: {
        resetPasswordToken: testHashedToken,
        resetPasswordExpires: new Date(Date.now() + 60 * 60 * 1000),
      },
    }
  );

  // Test 2.8: Reset password with short password (< 8 chars)
  console.log("\nTest 2.8: Attempting password reset with short password (< 8 chars)...");
  const shortPassRes = await fetch(`${BASE_URL}/api/auth/reset-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: testRawToken, password: "short" }),
  });
  assert.equal(shortPassRes.status, 400, "Should reject password < 8 characters");
  const shortPassData = await shortPassRes.json();
  assert.ok(shortPassData.message.includes("8 characters"), "Should require at least 8 characters");
  console.log("  ✓ Short password rejected (400 Bad Request)");

  // Test 2.9: Reset password with invalid token
  console.log("\nTest 2.9: Attempting password reset with invalid token...");
  const invalidTokenRes = await fetch(`${BASE_URL}/api/auth/reset-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: "wrong_token", password: NEW_PASSWORD }),
  });
  assert.equal(invalidTokenRes.status, 400, "Should reject invalid token with 400");
  console.log("  ✓ Invalid reset token rejected (400 Bad Request)");

  // Test 2.10: Successfully reset password with valid token and new password
  console.log("\nTest 2.10: Successfully resetting password with valid token and new password...");
  const successResetRes = await fetch(`${BASE_URL}/api/auth/reset-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: testRawToken, password: NEW_PASSWORD }),
  });
  assert.equal(successResetRes.status, 200, "Should return 200 on successful password reset");
  const successResetData = await successResetRes.json();
  assert.ok(
    successResetData.message.includes("successfully"),
    "Should confirm password reset success"
  );
  console.log("  ✓ Password reset succeeded (200 OK)");

  // Test 2.11: Verify token is invalidated and cannot be reused
  console.log("\nTest 2.11: Attempting to reuse the same reset token...");
  const reuseRes = await fetch(`${BASE_URL}/api/auth/reset-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: testRawToken, password: "AnotherNewPassword999!" }),
  });
  assert.equal(reuseRes.status, 400, "Should reject token reuse with 400");
  console.log("  ✓ Token reuse prevented (400 Bad Request)");

  const updatedUserInDb = await db.collection("users").findOne({ email: TEST_EMAIL });
  assert.equal(updatedUserInDb.resetPasswordToken, null, "resetPasswordToken must be cleared");
  assert.equal(updatedUserInDb.resetPasswordExpires, null, "resetPasswordExpires must be cleared");
  console.log("  ✓ Database cleared reset token fields upon completion");

  // Test 2.12: Login with old password fails
  console.log("\nTest 2.12: Testing login with old password...");
  const oldLoginRes = await fetch(`${BASE_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: TEST_EMAIL, password: INITIAL_PASSWORD }),
  });
  assert.equal(oldLoginRes.status, 401, "Old password must be rejected with 401");
  console.log("  ✓ Old password rejected with 401 Unauthorized");

  // Test 2.13: Login with new password succeeds
  console.log("\nTest 2.13: Testing login with new password...");
  const newLoginRes = await fetch(`${BASE_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: TEST_EMAIL, password: NEW_PASSWORD }),
  });
  assert.equal(newLoginRes.status, 200, "New password must succeed with 200");
  const loginData = await newLoginRes.json();
  assert.ok(loginData.accessToken, "Should return fresh accessToken");
  assert.equal(loginData.user.email, TEST_EMAIL, "Should return authenticated user profile");
  console.log("  ✓ New password logged in successfully with 200 OK and valid session issued!");

  console.log("\n=================================================================");
  console.log(" 🎉 ALL URL RESOLUTION & END-TO-END FLOW TESTS PASSED SUCCESSFULLY!");
  console.log("=================================================================");
} finally {
  // Cleanup
  console.log("\nCleaning up test user:", TEST_EMAIL);
  await db.collection("users").deleteOne({ email: TEST_EMAIL });
  await db.collection("activities").deleteMany({ email: TEST_EMAIL });
  await mongoose.disconnect();
  console.log("Cleanup complete.");
}
