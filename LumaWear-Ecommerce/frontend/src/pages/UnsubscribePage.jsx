import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { CheckCircle2, Mail, ShieldCheck, ShieldAlert, Lock, UserCheck } from "lucide-react";
import { API_BASE_URL } from "../config/env";
import { useAuth } from "../context/AuthContext";

export default function UnsubscribePage() {
  const [searchParams] = useSearchParams();
  const { user } = useAuth();

  const token = (searchParams.get("token") || "").trim();
  const paramEmail = (searchParams.get("email") || "").trim();

  // Determine authorized email identity (either signed token or authenticated session)
  const verifiedEmail = paramEmail || user?.email || "";
  const isAuthorized = Boolean(token || user?.email);

  const [optOutConfirmed, setOptOutConfirmed] = useState(true);
  const [status, setStatus] = useState("idle"); // "idle" | "submitting" | "success" | "error"
  const [errorMessage, setErrorMessage] = useState("");

  const handleUnsubscribe = async (e) => {
    e.preventDefault();

    if (!isAuthorized) {
      setErrorMessage("An unsubscribe token or active account sign-in is required. Please use the personalized link found in your email.");
      setStatus("error");
      return;
    }

    if (!optOutConfirmed) {
      setErrorMessage("Please check the confirmation box below to opt out of marketing communications.");
      setStatus("error");
      return;
    }

    setStatus("submitting");
    setErrorMessage("");

    try {
      const response = await fetch(`${API_BASE_URL}/auth/unsubscribe`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
          token: token || undefined,
          email: verifiedEmail || undefined,
          marketingOptOut: true,
        }),
      });

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(data.message || "Failed to update email preferences.");
      }

      setStatus("success");
    } catch (err) {
      console.error("Unsubscribe request error:", err);
      setErrorMessage(err.message || "Unable to update email preferences. Please try again.");
      setStatus("error");
    }
  };

  return (
    <div className="mx-auto max-w-xl px-4 py-12 md:py-16">
      <div className="rounded-xl2 border border-sand bg-white p-6 shadow-sm md:p-8">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-sand/40 text-charcoal">
            <Mail size={20} />
          </div>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Notification Preferences</h1>
            <p className="text-xs text-charcoal/60">Manage your LumaWear email communications</p>
          </div>
        </div>

        {!isAuthorized ? (
          <div className="space-y-5">
            <div className="rounded-xl bg-amber-50 border border-amber-200 p-4 text-amber-900">
              <div className="flex items-start gap-3">
                <ShieldAlert size={20} className="mt-0.5 text-amber-600 flex-shrink-0" />
                <div>
                  <h2 className="text-sm font-semibold">Secure Direct Link Required</h2>
                  <p className="mt-1 text-xs text-amber-800 leading-relaxed">
                    To prevent unauthorized preference changes and protect customer privacy, email preferences require a cryptographically verified link from a LumaWear email, or an active account login.
                  </p>
                </div>
              </div>
            </div>

            <p className="text-xs text-charcoal/70 leading-relaxed">
              Please click the <strong>Notification Preferences</strong> or <strong>Unsubscribe</strong> link found at the bottom of any LumaWear email sent to you, or sign in to your customer account below.
            </p>

            <div className="flex flex-col gap-2.5 sm:flex-row pt-2">
              <Link
                to="/sign-in"
                className="focus-ring rounded-full bg-ink px-6 py-2.5 text-sm font-medium text-cream text-center transition hover:opacity-90"
              >
                Sign In to Account
              </Link>
              <Link
                to="/"
                className="focus-ring rounded-full border border-sand px-6 py-2.5 text-sm font-medium text-charcoal text-center hover:bg-cream/40 transition"
              >
                Return to Store
              </Link>
            </div>
          </div>
        ) : status === "success" ? (
          <div className="space-y-4">
            <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-4 text-emerald-900">
              <div className="flex items-start gap-3">
                <CheckCircle2 size={20} className="mt-0.5 text-emerald-600 flex-shrink-0" />
                <div>
                  <h2 className="text-sm font-semibold">Preferences Updated Successfully</h2>
                  <p className="mt-1 text-xs text-emerald-800">
                    <strong>{verifiedEmail || "Your account"}</strong> has been unsubscribed from all marketing, promotional, and retention emails.
                  </p>
                </div>
              </div>
            </div>

            <div className="rounded-xl bg-cream/60 border border-sand p-4 text-xs text-charcoal/75">
              <div className="flex items-start gap-2">
                <ShieldCheck size={16} className="mt-0.5 text-charcoal/60 flex-shrink-0" />
                <p>
                  You will continue to receive essential transactional emails such as order confirmations, shipping updates, and password resets.
                </p>
              </div>
            </div>

            <div className="pt-2 text-center">
              <Link
                to="/"
                className="focus-ring inline-block rounded-full bg-ink px-6 py-2.5 text-sm font-medium text-cream transition hover:opacity-90"
              >
                Return to LumaWear Store
              </Link>
            </div>
          </div>
        ) : (
          <form onSubmit={handleUnsubscribe} className="space-y-5">
            <p className="text-sm text-charcoal/75 leading-relaxed">
              We respect your inbox. You can opt out of promotional outreach below while retaining access to transactional order updates.
            </p>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label htmlFor="unsubscribe-email" className="block text-xs font-semibold uppercase tracking-wider text-charcoal/70">
                  Recipient Email
                </label>
                {token ? (
                  <span className="inline-flex items-center gap-1 text-[11px] text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200 font-medium">
                    <Lock size={10} /> Verified Recipient
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-[11px] text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded-full border border-indigo-200 font-medium">
                    <UserCheck size={10} /> Signed-In Account
                  </span>
                )}
              </div>
              <input
                id="unsubscribe-email"
                type="email"
                readOnly
                disabled
                value={verifiedEmail || "Verified Email Recipient"}
                className="focus-ring w-full rounded-lg border border-sand bg-sand/20 px-3.5 py-2.5 text-sm text-charcoal/80 cursor-not-allowed outline-none font-medium"
              />
              <p className="mt-1 text-[11px] text-charcoal/60">
                {token
                  ? "This link is cryptographically tied to this recipient and cannot be transferred."
                  : "Updating preferences for your currently signed-in account."}
              </p>
            </div>

            <div className="space-y-3 pt-1">
              <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-sand/70 p-3 hover:bg-cream/30 transition">
                <input
                  type="checkbox"
                  checked={optOutConfirmed}
                  onChange={(e) => setOptOutConfirmed(e.target.checked)}
                  className="mt-1 h-4 w-4 rounded border-sand text-ink focus:ring-ink"
                />
                <div>
                  <div className="text-sm font-medium">Opt out of all marketing & promotional communications</div>
                  <div className="text-xs text-charcoal/60">
                    Stop receiving seasonal collection previews, styling recommendations, and promotional discounts.
                  </div>
                </div>
              </label>

              <label className="flex items-start gap-3 rounded-lg border border-sand/40 bg-sand/15 p-3 opacity-80 cursor-not-allowed">
                <input
                  type="checkbox"
                  checked={true}
                  disabled
                  className="mt-1 h-4 w-4 rounded border-sand text-ink"
                />
                <div>
                  <div className="text-sm font-medium">Order Status & Security Updates (Required)</div>
                  <div className="text-xs text-charcoal/60">Order receipts, delivery tracking, and account security notifications.</div>
                </div>
              </label>
            </div>

            {status === "error" && errorMessage && (
              <p className="text-xs text-rose-600 bg-rose-50 border border-rose-200 rounded-lg p-2.5">
                {errorMessage}
              </p>
            )}

            {!optOutConfirmed && (
              <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-2">
                Please check the box above to confirm your opt-out preference.
              </p>
            )}

            <div className="flex flex-col gap-2.5 pt-2 sm:flex-row sm:items-center">
              <button
                type="submit"
                disabled={status === "submitting" || !optOutConfirmed}
                className="focus-ring rounded-full bg-ink px-6 py-2.5 text-sm font-medium text-cream transition hover:opacity-90 disabled:opacity-50 text-center"
              >
                {status === "submitting" ? "Updating..." : "Confirm Unsubscribe"}
              </button>

              <Link
                to="/"
                className="focus-ring rounded-full border border-sand px-5 py-2.5 text-sm font-medium text-charcoal/80 text-center hover:bg-cream/50 transition"
              >
                Cancel & Return
              </Link>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
