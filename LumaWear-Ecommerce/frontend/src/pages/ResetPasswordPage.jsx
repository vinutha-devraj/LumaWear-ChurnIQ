import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";
  const navigate = useNavigate();
  const { resetPassword, verifyResetToken } = useAuth();

  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);
  const [verifying, setVerifying] = useState(Boolean(token));
  const [tokenInvalid, setTokenInvalid] = useState(!token);

  useEffect(() => {
    let active = true;
    if (!token) {
      setVerifying(false);
      setTokenInvalid(true);
      return;
    }

    verifyResetToken(token)
      .then(() => {
        if (active) {
          setTokenInvalid(false);
        }
      })
      .catch((err) => {
        if (active) {
          setTokenInvalid(true);
          setError(
            err.message || "This password reset link is invalid, expired, or has already been used."
          );
        }
      })
      .finally(() => {
        if (active) setVerifying(false);
      });

    return () => {
      active = false;
    };
  }, [token]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    if (!token) {
      setError("Password reset token is missing. Please request a new link.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setSubmitting(true);
    try {
      await resetPassword({ token, password });
      setSuccess(true);
    } catch (err) {
      setError(
        err.message || "Unable to reset password. Please request a new reset link."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-cream p-4">
      <section className="w-full max-w-md rounded-xl2 border border-sand bg-white p-6">
        <h1 className="text-2xl font-semibold">Set new password</h1>
        <p className="mt-1 text-sm text-charcoal/70">
          Create a strong password of at least 8 characters.
        </p>

        {verifying ? (
          <div className="mt-6 flex flex-col items-center justify-center py-6 text-sm text-charcoal/70">
            <span className="mb-2 h-6 w-6 animate-spin rounded-full border-2 border-sand border-t-ink"></span>
            Verifying reset link…
          </div>
        ) : success ? (
          <div className="mt-5 space-y-4">
            <div
              className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800"
              role="status"
            >
              <div className="flex items-start gap-2">
                <span className="text-emerald-600 font-bold">✓</span>
                <div>
                  <p className="font-medium">Password updated successfully</p>
                  <p className="mt-1 text-xs text-emerald-700">
                    Your password has been changed. You can now sign in with your new password.
                  </p>
                </div>
              </div>
            </div>

            <button
              type="button"
              onClick={() => navigate("/sign-in", { replace: true })}
              className="focus-ring w-full rounded-full bg-ink px-5 py-2 text-sm font-medium text-cream"
            >
              Proceed to sign in
            </button>
          </div>
        ) : tokenInvalid ? (
          <div className="mt-5 space-y-4">
            <div className="rounded-lg bg-red-50 p-4 text-sm text-red-700" role="alert">
              <p className="font-medium">Invalid or expired link</p>
              <p className="mt-1 text-xs text-red-600">
                {error || "This password reset link is invalid, expired, or has already been used."}
              </p>
            </div>

            <Link
              to="/forgot-password"
              className="focus-ring inline-block w-full text-center rounded-full bg-ink px-5 py-2 text-sm font-medium text-cream"
            >
              Request a new reset link
            </Link>

            <div className="text-center">
              <Link
                to="/sign-in"
                className="focus-ring text-sm text-charcoal/80 hover:text-ink hover:underline"
              >
                Back to sign in
              </Link>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            <div>
              <label htmlFor="newPassword" className="text-sm font-medium">
                New password
              </label>
              <input
                id="newPassword"
                type="password"
                required
                minLength={8}
                disabled={submitting}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 8 characters"
                className="focus-ring mt-1 w-full rounded-lg border border-sand px-3 py-2 text-sm disabled:bg-sand/30"
              />
            </div>

            <div>
              <label htmlFor="confirmPassword" className="text-sm font-medium">
                Confirm new password
              </label>
              <input
                id="confirmPassword"
                type="password"
                required
                minLength={8}
                disabled={submitting}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter new password"
                className="focus-ring mt-1 w-full rounded-lg border border-sand px-3 py-2 text-sm disabled:bg-sand/30"
              />
            </div>

            {error && (
              <p className="rounded-lg bg-red-50 p-3 text-sm text-red-700" role="alert">
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="focus-ring w-full rounded-full bg-ink px-5 py-2 text-sm font-medium text-cream disabled:opacity-60 transition-opacity"
            >
              {submitting ? "Resetting password…" : "Reset password"}
            </button>

            <Link
              to="/sign-in"
              className="focus-ring mt-4 inline-block rounded-sm text-sm text-charcoal/80 hover:text-ink hover:underline"
            >
              Back to sign in
            </Link>
          </form>
        )}
      </section>
    </main>
  );
}
