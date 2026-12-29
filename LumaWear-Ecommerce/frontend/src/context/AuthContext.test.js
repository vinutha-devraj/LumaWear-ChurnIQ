import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const authContextSource = await readFile(new URL("./AuthContext.jsx", import.meta.url), "utf8");
const forgotPasswordPageSource = await readFile(new URL("../pages/ForgotPasswordPage.jsx", import.meta.url), "utf8");
const resetPasswordPageSource = await readFile(new URL("../pages/ResetPasswordPage.jsx", import.meta.url), "utf8");
const appSource = await readFile(new URL("../App.jsx", import.meta.url), "utf8");

test("AuthContext: exports forgotPassword, resetPassword, and verifyResetToken methods", () => {
  assert.match(authContextSource, /const forgotPassword = async/);
  assert.match(authContextSource, /request\("\/auth\/forgot-password"/);
  assert.match(authContextSource, /const resetPassword = async/);
  assert.match(authContextSource, /request\("\/auth\/reset-password"/);
  assert.match(authContextSource, /const verifyResetToken = async/);
  assert.match(authContextSource, /request\(`\/auth\/reset-password\/verify/);
  assert.match(authContextSource, /forgotPassword,/);
  assert.match(authContextSource, /resetPassword,/);
  assert.match(authContextSource, /verifyResetToken,/);
});

test("ForgotPasswordPage: handles submit with validation, loading state, error display, and success messaging", () => {
  assert.match(forgotPasswordPageSource, /useAuth/);
  assert.match(forgotPasswordPageSource, /forgotPassword/);
  assert.match(forgotPasswordPageSource, /onSubmit=\{handleSubmit\}/);
  assert.match(forgotPasswordPageSource, /event\.preventDefault\(\)/);
  assert.match(forgotPasswordPageSource, /EMAIL_REGEX/);
  assert.match(forgotPasswordPageSource, /setSubmitting\(true\)/);
  assert.match(forgotPasswordPageSource, /disabled=\{submitting\}/);
  assert.match(forgotPasswordPageSource, /Sending reset link…/);
  assert.match(forgotPasswordPageSource, /role="alert"/);
  assert.match(forgotPasswordPageSource, /role="status"/);
  assert.match(forgotPasswordPageSource, /Reset instructions sent/);
});

test("ResetPasswordPage: handles token verification, password mismatch validation, loading states, and success navigation", () => {
  assert.match(resetPasswordPageSource, /useSearchParams/);
  assert.match(resetPasswordPageSource, /verifyResetToken/);
  assert.match(resetPasswordPageSource, /resetPassword/);
  assert.match(resetPasswordPageSource, /minLength=\{8\}/);
  assert.match(resetPasswordPageSource, /password !== confirmPassword/);
  assert.match(resetPasswordPageSource, /Passwords do not match/);
  assert.match(resetPasswordPageSource, /Invalid or expired link/);
  assert.match(resetPasswordPageSource, /Password updated successfully/);
  assert.match(resetPasswordPageSource, /Proceed to sign in/);
});

test("App: declares routes for both /forgot-password and /reset-password", () => {
  assert.match(appSource, /path="\/forgot-password"\s+element=\{<ForgotPasswordPage \/>\}/);
  assert.match(appSource, /path="\/reset-password"\s+element=\{<ResetPasswordPage \/>\}/);
});
