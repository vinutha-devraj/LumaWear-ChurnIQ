import jwt from "jsonwebtoken";
import { getPublicStoreUrl } from "./retentionEmailTemplates.js";

/**
 * Set of known development-default or insecure fallback secret values
 * that must never be permitted in production environments.
 */
export const KNOWN_INSECURE_DEV_SECRETS = new Set([
  "change-this-development-secret",
  "change-this-refresh-secret",
  "lumawear-secure-unsubscribe-secret-fallback-key-2026",
  "lumawear-dev-unsubscribe-secret",
  "secret",
  "secret123",
  "dev-secret",
  "development",
  "password",
  "123456",
  "ChangeMe123!",
]);

/**
 * Validates that all required secrets in production are set, non-empty,
 * and do not use insecure development defaults.
 * 
 * Never logs or reveals secret values in errors or output.
 * 
 * @param {object} env - Environment object (defaults to process.env)
 * @returns {{ valid: boolean }}
 */
export function validateProductionSecrets(env = process.env) {
  const isProduction = env.NODE_ENV === "production";
  if (!isProduction) {
    return { valid: true };
  }

  const errors = [];

  // 1. UNSUBSCRIBE_SECRET
  const unsubSecret = env.UNSUBSCRIBE_SECRET;
  if (!unsubSecret || typeof unsubSecret !== "string" || !unsubSecret.trim()) {
    errors.push("UNSUBSCRIBE_SECRET environment variable is required and cannot be empty in production.");
  } else if (KNOWN_INSECURE_DEV_SECRETS.has(unsubSecret.trim())) {
    errors.push("UNSUBSCRIBE_SECRET cannot use a known development-default secret in production.");
  }

  // 2. JWT_ACCESS_SECRET
  const accessSecret = env.JWT_ACCESS_SECRET || env.JWT_SECRET;
  if (!accessSecret || typeof accessSecret !== "string" || !accessSecret.trim()) {
    errors.push("JWT_ACCESS_SECRET (or JWT_SECRET) environment variable is required and cannot be empty in production.");
  } else if (KNOWN_INSECURE_DEV_SECRETS.has(accessSecret.trim())) {
    errors.push("JWT_ACCESS_SECRET cannot use a known development-default secret in production.");
  }

  // 3. JWT_REFRESH_SECRET
  const refreshSecret = env.JWT_REFRESH_SECRET || env.JWT_SECRET;
  if (!refreshSecret || typeof refreshSecret !== "string" || !refreshSecret.trim()) {
    errors.push("JWT_REFRESH_SECRET (or JWT_SECRET) environment variable is required and cannot be empty in production.");
  } else if (KNOWN_INSECURE_DEV_SECRETS.has(refreshSecret.trim())) {
    errors.push("JWT_REFRESH_SECRET cannot use a known development-default secret in production.");
  }

  if (errors.length > 0) {
    throw new Error(`[CONFIG ERROR] Production security check failed: ${errors.join(" ")}`);
  }

  return { valid: true };
}

/**
 * Retrieves the cryptographic secret used to sign and verify unsubscribe tokens.
 * In production: strictly requires a dedicated UNSUBSCRIBE_SECRET.
 * In development/test: uses UNSUBSCRIBE_SECRET if provided, or isolated dev fallback.
 * 
 * Never silently falls back to JWT secrets or hardcoded predictable defaults in production.
 * 
 * @param {object} env - Optional environment object (defaults to process.env)
 * @returns {string} The secret key
 */
export function getUnsubscribeSecret(env = process.env) {
  const isProduction = env.NODE_ENV === "production";
  const configuredSecret = env.UNSUBSCRIBE_SECRET;

  if (isProduction) {
    if (!configuredSecret || typeof configuredSecret !== "string" || !configuredSecret.trim()) {
      throw new Error("UNSUBSCRIBE_SECRET environment variable is missing or empty in production mode.");
    }
    const cleanSecret = configuredSecret.trim();
    if (KNOWN_INSECURE_DEV_SECRETS.has(cleanSecret)) {
      throw new Error("UNSUBSCRIBE_SECRET cannot use a known development-default secret in production.");
    }
    return cleanSecret;
  }

  // Non-production (development / test)
  if (configuredSecret && typeof configuredSecret === "string" && configuredSecret.trim()) {
    return configuredSecret.trim();
  }

  // Safe fallback restricted solely to local development and unit tests
  return (
    env.JWT_ACCESS_SECRET ||
    env.JWT_SECRET ||
    "lumawear-dev-unsubscribe-secret"
  );
}

/**
 * Generates a signed, time-limited, recipient-specific unsubscribe token.
 * 
 * @param {string} email - The customer's email address
 * @param {object} options - Optional configuration (e.g. expiresIn)
 * @param {object} env - Optional environment object (defaults to process.env)
 * @returns {string} Signed JWT token
 */
export function generateUnsubscribeToken(email, options = {}, env = process.env) {
  if (!email || typeof email !== "string" || !email.trim()) {
    throw new Error("A valid email string is required to generate an unsubscribe token.");
  }

  const normalizedEmail = email.trim().toLowerCase();
  const secret = getUnsubscribeSecret(env);
  const expiresIn = options.expiresIn || "30d";

  return jwt.sign(
    {
      sub: normalizedEmail,
      email: normalizedEmail,
      action: "unsubscribe",
      scope: "marketing_emails",
    },
    secret,
    {
      expiresIn,
      algorithm: "HS256",
    }
  );
}

/**
 * Cryptographically verifies an unsubscribe token.
 * 
 * @param {string} token - The raw JWT token
 * @param {object} env - Optional environment object (defaults to process.env)
 * @returns {{ valid: boolean, email?: string, reason?: string, expiresAt?: Date }}
 */
export function verifyUnsubscribeToken(token, env = process.env) {
  if (!token || typeof token !== "string" || !token.trim()) {
    return { valid: false, reason: "missing_token" };
  }

  const cleanToken = token.trim();
  const secret = getUnsubscribeSecret(env);

  try {
    const payload = jwt.verify(cleanToken, secret, { algorithms: ["HS256"] });
    if (!payload || payload.action !== "unsubscribe" || !payload.email) {
      return { valid: false, reason: "invalid_payload" };
    }

    return {
      valid: true,
      email: String(payload.email).trim().toLowerCase(),
      expiresAt: payload.exp ? new Date(payload.exp * 1000) : null,
    };
  } catch (err) {
    if (err.name === "TokenExpiredError") {
      return {
        valid: false,
        reason: "expired_token",
        expiredAt: err.expiredAt,
      };
    }
    return { valid: false, reason: "invalid_token" };
  }
}

/**
 * Generates a full, safe, trusted unsubscribe URL containing the signed token.
 * 
 * @param {string} storeUrl - Storefront base URL
 * @param {string} email - Customer's email
 * @param {object} options - Token options (e.g. expiresIn)
 * @param {object} env - Optional environment object (defaults to process.env)
 * @returns {string} URL pointing to /unsubscribe with email and token query params
 */
export function generateUnsubscribeUrl(storeUrl, email, options = {}, env = process.env) {
  const safeStoreUrl = getPublicStoreUrl(storeUrl);
  if (!email || typeof email !== "string" || !email.trim()) {
    return `${safeStoreUrl}/unsubscribe`;
  }

  const normalizedEmail = email.trim().toLowerCase();
  const token = generateUnsubscribeToken(normalizedEmail, options, env);
  return `${safeStoreUrl}/unsubscribe?email=${encodeURIComponent(normalizedEmail)}&token=${encodeURIComponent(token)}`;
}
