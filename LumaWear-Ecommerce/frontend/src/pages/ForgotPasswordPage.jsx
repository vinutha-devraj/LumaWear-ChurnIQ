import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function ForgotPasswordPage() {
  const { forgotPassword } = useAuth();
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setSuccessMessage("");

    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      setError("Please enter your email address.");
      return;
    }
    if (!EMAIL_REGEX.test(trimmedEmail)) {
      setError("Please enter a valid email address (e.g. name@example.com).");
      return;
    }

    setSubmitting(true);
    try {
      const response = await forgotPassword(trimmedEmail);
      setSuccessMessage(
        response?.message ||
          "If an account exists with that email address, password reset instructions have been sent. Please check your inbox."
      );
    } catch (err) {
      setError(
        err.message || "Unable to process password reset request. Please check your network and try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-cream p-4">
      <section className="w-full max-w-md rounded-xl2 border border-sand bg-white p-6">
        <h1 className="text-2xl font-semibold">Reset password</h1>
        <p className="mt-1 text-sm text-charcoal/70">
          Enter your email and we'll send reset instructions.
        </p>

        {successMessage ? (
          <div className="mt-5 space-y-4">
            <div
              className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800"
              role="status"
            >
              <div className="flex items-start gap-2">
                <span className="text-emerald-600 font-bold">✓</span>
                <div>
                  <p className="font-medium">Reset instructions sent</p>
                  <p className="mt-1 text-xs text-emerald-700">{successMessage}</p>
                </div>
              </div>
            </div>

            <p className="text-xs text-charcoal/60">
              Did not receive an email? Check your spam folder or{" "}
              <button
                type="button"
                onClick={() => {
                  setSuccessMessage("");
                  setError("");
                }}
                className="font-medium text-ink underline hover:text-charcoal"
              >
                try another email address
              </button>
              .
            </p>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-5 space-y-4" noValidate>
            <div>
              <label htmlFor="resetEmail" className="text-sm font-medium">
                Email
              </label>
              <input
                id="resetEmail"
                type="email"
                required
                autoComplete="email"
                disabled={submitting}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@example.com"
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
              {submitting ? "Sending reset link…" : "Send reset link"}
            </button>
          </form>
        )}

        <Link
          to="/sign-in"
          className="focus-ring mt-4 inline-block rounded-sm text-sm text-charcoal/80 hover:text-ink hover:underline"
        >
          Back to sign in
        </Link>
      </section>
    </main>
  );
}
