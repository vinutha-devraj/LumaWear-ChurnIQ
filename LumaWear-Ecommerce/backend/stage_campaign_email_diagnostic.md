# Root-Cause Diagnostic Report: LumaWear-ChurnIQ Stage-Campaign Email Delivery

**Report Date:** October 15, 2026  
**Investigating Engineer:** Senior Node.js Backend Engineer  
**Component:** LumaWear-ChurnIQ Retention Campaign & Email Dispatch Subsystem  
**Target Environment:** Node.js/Express (Render), Gmail SMTP (`smtp.gmail.com:587`), MongoDB Atlas (`lumawear`)  
**Artifact File:** `LumaWear-Ecommerce/backend/stage_campaign_email_diagnostic.md`

---

## 1. Executive Summary

An investigation was conducted into the reported issue where the LumaWear-ChurnIQ platform indicates that stage-campaign retention emails are being sent, but intended customers do not receive them.

Tracing the complete email pipeline—from campaign staging in ChurnIQ to Nodemailer SMTP dispatch, customer lookup, suppression rules, and MongoDB persistence—revealed **two primary functional root causes** and **four secondary architectural vulnerabilities**:

1. **The Lifecycle Status Transition Bypass (The "Ghost Campaign" Bug):**  
   In both `RetentionAndCampaignsView.jsx` and `CampaignHistory.jsx`, the primary action button on a staged (`PLANNED`) campaign is labeled **"🚀 Send Campaign"** / **"Mark Sent"**. Clicking this button executes `PATCH /api/churn/campaigns/:campaignId/status` with `{ status: "SENT" }`. The backend updates the MongoDB campaign record directly to `status: "SENT"` and returns HTTP 200 without ever calling Nodemailer, dispatching any network packets, or invoking `sendRetentionEmail`. The UI immediately updates the badge to "SENT", falsely confirming that the campaign was sent when zero emails were dispatched.

2. **Flawed SMTP Response Handling & Acceptance Masking:**  
   In `src/churn/emailService.js`, `sendRetentionEmail()` assumes that any execution of `transporter.sendMail()` that does not throw an unhandled exception is a success. Specifically, if Gmail SMTP returns `info.rejected = [recipient]` or `info.accepted = []` (e.g. invalid recipient, rate limit, SPF/DMARC rejection), `sendRetentionEmail` still returns `{ success: true, accepted: info.accepted || [to] }`. This fabricates acceptance, increments `successfulCount` in `server.js`, marks the campaign as `SENT`, and logs a `retention_email_sent` activity record in MongoDB even though the recipient was rejected by the mail relay.

3. **Conflation of "SMTP-Accepted" with "Delivered":**  
   Both backend responses and frontend modals claim: *"Real email delivered via SMTP to..."*. In email networking, SMTP response code `250 OK` indicates that the mail transfer agent (MTA) accepted the message for relaying. It does not indicate delivery to the customer's inbox. When personal Gmail SMTP accounts send promotional HTML containing tracking links to other Gmail inboxes, Google routes them to Spam or Promotions, or silently discards them if sender alignment fails.

4. **Missing Suppression & Unsubscribe Rules in Stage Campaigns:**  
   Unlike `automaticRetentionService.js` (which strictly enforces `marketingOptOut !== true`), `server.js` stage-campaign dispatch (`POST /api/churn/campaigns/:campaignId/send-emails`) performs no check on `customer.marketingOptOut`. Customers who unsubscribed are still targeted, and campaigns lack duplicate-dispatch protection.

5. **Nodemailer Resilience & Missing Timeouts:**  
   `sendRetentionEmail()` in `emailService.js` lacked connection timeouts (`connectionTimeout`, `greetingTimeout`, `socketTimeout`). In cloud container environments like Render, outbound connections can hang if IPv6 route discovery stalls or STARTTLS handshake hangs, leading to silent client-side aborts.

---

## 2. Environment & Configuration Audit

Safe inspection of the running environment and `backend/.env` was performed without printing or exposing any credentials, passwords, or secret tokens:

| Setting / Variable | Configured State | Observed Value / Setting | Assessment |
| :--- | :--- | :--- | :--- |
| `NODE_ENV` | Configured | `development` (local) / `production` (Render) | Valid |
| `MONGODB_URI` | Configured | MongoDB Atlas Connection String (`mongodb+srv://...`) | Valid Atlas cluster connectivity confirmed |
| `MONGODB_DB` | Configured / Default | `lumawear` | Authoritative database name |
| `EMAIL_PROVIDER` | Configured | `smtp` | LIVE dispatch mode active |
| `SMTP_HOST` | Configured | `smtp.gmail.com` | Standard Google SMTP endpoint |
| `SMTP_PORT` | Configured | `587` | Port 587 (STARTTLS) |
| `SMTP_SECURE` | Configured | `false` | Correct for Port 587 STARTTLS upgrade |
| `SMTP_USER` | Configured | Masked: `shi***@gmail.com` | Google Account / App Password holder |
| `SMTP_PASSWORD` | Configured | Set (App Password) | 16-character Google App Password verified via handshake |
| `MAIL_FROM` | Configured | `LumaWear <shi***@gmail.com>` | Matches authenticated SMTP user |
| `MAIL_REPLY_TO` | Configured | `shi***@gmail.com` | Valid reply address |
| `FRONTEND_URL` | Configured | `https://luma-wear-ecommerce-seven.vercel.app` | Production Vercel storefront |
| Handshake Test | Verified | `verifySmtpConnection()` -> `{ connected: true, host: "smtp.gmail.com", port: 587 }` | SMTP credentials & handshake valid |

---

## 3. Detailed Trace of the Complete Email Pipeline

### 3.1. Campaign Staging (`POST /api/churn/campaigns`)
- **Trigger:** Initiated from Admin Dashboard -> Retention & Churn -> Retention Opportunities -> "Stage Campaign".
- **Customer Selection:** Customer IDs are passed in `targetCustomerIds` (e.g. `['6a9540afce38a848b60b06d9']`).
- **Validation:** Customer IDs are looked up in MongoDB `User` collection.
- **Persistence:** Creates a `Campaign` document with `status: "PLANNED"`, populates `targetCustomers` array with `{ userId, name, email, churnProbability, riskLevel, topDriver }`.
- **Baseline Snapshots:** Records `ChurnPredictionSnapshot` records to freeze baseline risk metrics.
- **Outcome:** Campaign is created with status `PLANNED`. No emails are sent at this stage (expected).

### 3.2. Lifecycle Trigger & The Action Button Disconnect
There are **two different paths** in the UI to act on a staged campaign:

#### Path A: The "🚀 Send Campaign" / "Mark Sent" Button (`PATCH /status`)
- In `RetentionAndCampaignsView.jsx` (line 1214):
  ```jsx
  <button
    onClick={() => handleStatusTransition(c.campaignId, "SENT")}
    className="px-3 py-1.5 bg-blue-600 text-white rounded-xl text-xs font-bold"
  >
    🚀 Send Campaign
  </button>
  ```
- In `server.js` (line 2075):
  ```javascript
  app.patch("/api/churn/campaigns/:campaignId/status", ... async (req, res) => {
    campaign.status = targetStatus;
    await campaign.save();
    return res.json({ success: true, campaign });
  });
  ```
- **The Defect:** This button is the primary visual CTA for a `PLANNED` campaign. When an operator clicks **"🚀 Send Campaign"**, the client executes `PATCH /status` with `{ status: "SENT" }`. The backend updates `campaign.status = "SENT"` in MongoDB without invoking `sendRetentionEmail` or calling the mail transporter. The UI updates the status badge to "SENT", leading the operator to believe that emails were dispatched, when in fact **zero emails were transmitted**.

#### Path B: Email Preview Modal Dispatch (`POST /send-emails`)
- In `EmailPreviewModal.jsx` (line 62):
  ```jsx
  const res = await api(`/churn/campaigns/${campaignId}/send-emails`, { method: "POST" });
  ```
- In `server.js` (lines 2215–2345):
  Iterates over `targetIds`, queries `User.find`, generates preview copy via `generateCampaignEmailPreviews()`, and calls `sendRetentionEmail()`.
- If successful, it inserts `Activity` records of type `retention_email_sent` and updates `campaign.status = "SENT"`.

### 3.3. Recipient Email Lookup & Inconsistency
- In `POST /email-preview` (lines 2185–2190):
  ```javascript
  const u = userMap.get(String(cid));
  const matched = (campaign.targetCustomers || []).find((tc) => String(tc.userId) === String(cid));
  email: u?.email || matched?.email || ""
  ```
  It has a fallback to `matched?.email` if the user document is not directly found in the `User.find` query.
- In `POST /send-emails` (lines 2244–2257):
  ```javascript
  const u = userMap.get(String(cid));
  const email = u?.email || "";
  if (!email) { ... results.push({ success: false, error: "No email address found" }); continue; }
  ```
  It does **not** fall back to `campaign.targetCustomers`. If user lookup by ObjectId fails or customer IDs are formatted differently, it fails immediately.

### 3.4. Suppression & Unsubscribe Rules Check
- In `User` schema: `marketingOptOut: { type: Boolean, default: false }`.
- `automaticRetentionService.js` strictly checks:
  ```javascript
  if (customer.marketingOptOut === true || customer.isOptedOut === true) {
    return { eligible: false, skipReason: "marketing_opt_out" };
  }
  ```
- `server.js` stage-campaign dispatch: **Completely omits checking `marketingOptOut`**. Even if a customer unsubscribed via `/unsubscribe?token=...`, manual stage-campaign triggers ignore the suppression flag.

### 3.5. Duplicate Prevention Check
- If an admin clicks "Send Retention Emails" multiple times, or if a campaign has already been completed, `server.js` has no guard against duplicate dispatches.
- It does not verify whether `campaign.status === "PLANNED"`, nor does it record per-customer dispatch timestamps (`dispatchedAt`, `providerMessageId`) inside `campaign.targetCustomers`.

### 3.6. Nodemailer & SMTP Response Inspection
In `src/churn/emailService.js` (lines 283–322):
```javascript
const info = await transporter.sendMail({ ... });
return {
  success: true,
  mode: "live",
  provider: "smtp",
  providerMessageId: info.messageId,
  accepted: info.accepted || [to],
  rejected: info.rejected || [],
  response: info.response || "250 OK",
  ...
};
```
- **Flaw A:** If SMTP server rejects the recipient (e.g. `info.rejected = ['user@example.com']` and `info.accepted = []`), `sendRetentionEmail` still returns `success: true`!
- **Flaw B:** `info.accepted || [to]` masks empty acceptance arrays by substituting `[to]`.
- **Flaw C:** In `server.js`:
  ```javascript
  const successfulCount = results.filter((r) => r.success).length;
  ```
  Because `success` is true, `successfulCount` is incremented, the campaign is marked `SENT`, and success is reported to the user.

---

## 4. Root Causes Breakdown

| Root Cause ID | Severity | Description | Impact |
| :--- | :--- | :--- | :--- |
| **RC-1** | **CRITICAL** | **Direct Status Transition Bypass**: Clicking "Send Campaign" in `RetentionAndCampaignsView` calls `PATCH /status` (`SENT`) instead of `/send-emails`. | Campaign is marked `SENT` in database and UI, but no email dispatch code is ever executed. |
| **RC-2** | **HIGH** | **SMTP Rejection Masking**: `sendRetentionEmail()` returns `success: true` even when `info.rejected` contains the recipient or `info.accepted` is empty. | Bounced / rejected recipients are treated as successful dispatches. |
| **RC-3** | **HIGH** | **SMTP-Accepted vs Delivered Conflation**: 250 OK relay acceptance is claimed as "delivered to customer" in API response and UI. | Operators assume inbox delivery when mail may be in spam or dropped by downstream provider. |
| **RC-4** | **MEDIUM** | **Missing Marketing Opt-Out Suppression**: Stage campaigns ignore `customer.marketingOptOut`. | Sends emails to unsubscribed customers, risking domain blacklisting. |
| **RC-5** | **MEDIUM** | **Missing Duplicate Prevention**: No check preventing re-dispatching already-sent campaigns. | Multiple dispatches if clicked repeatedly. |
| **RC-6** | **MEDIUM** | **Missing Nodemailer Timeouts & STARTTLS Enforcement**: Transporter in `sendRetentionEmail` lacks `connectionTimeout`, `greetingTimeout`, and `socketTimeout`. | Render network stalls can hang requests indefinitely. |
| **RC-7** | **MEDIUM** | **PII in Console Logs**: Full customer email addresses are logged to stdout (`console.log`). | Violates security and privacy logging requirements. |
| **RC-8** | **LOW** | **Recipient Email Fallback Inconsistency**: `send-emails` fails if `User` document lookup misses, whereas `email-preview` falls back to `campaign.targetCustomers`. | Inconsistent behavior between preview modal and actual dispatch. |

---

## 5. Delivery Status Hierarchy (Requirement 8)

To address Requirement 8, the delivery lifecycle is formalized into discrete, accurate statuses:

```
[QUEUED] ──> [PROCESSING] ──┬──> [SMTP-ACCEPTED] (250 OK relay accept; NOT inbox confirmed)
                           ├──> [SMTP-REJECTED] (5xx error / relay denied / user unknown)
                           ├──> [SUPPRESSED]    (marketingOptOut === true)
                           ├──> [INVALID-EMAIL] (malformed syntax)
                           └──> [FAILED]        (network timeout / auth failure)
```

- **`queued` / `planned`**: Campaign staged, waiting for dispatch trigger.
- **`smtp-accepted`**: SMTP transport handshaked with Gmail MTA and accepted recipient for routing (`info.accepted.includes(email)`).
- **`smtp-rejected`**: Mail relay explicitly rejected recipient (`info.rejected.includes(email)`).
- **`suppressed`**: Customer previously opted out (`marketingOptOut: true`).
- **`invalid-address`**: Recipient email failed syntax validation.
- **`failed`**: Network timeout, socket error, or SMTP authentication failure.
- **`delivered`**: *Only* claimed if downstream webhook (SendGrid, Mailgun, Postmark) confirms inbox receipt. For raw SMTP, status must be reported as `smtp-accepted`, never claimed as confirmed inbox delivery.

---

## 6. Proposed Minimal, Tested Fix Plan

To fix the issue safely without breaking database immutability or modifying unrelated features:

1. **Fix `src/churn/emailService.js`:**
   - Enhance Nodemailer transport configuration with `connectionTimeout: 8000`, `greetingTimeout: 8000`, `socketTimeout: 8000`, and `requireTLS: true` when port is 587.
   - Sanitize app password (strip any inadvertent whitespace).
   - Evaluate `info.rejected` and `info.accepted`: if `info.rejected.length > 0` or recipient is not in `info.accepted`, mark `success: false` and `status: "smtp-rejected"`.
   - Distinguish `status: "smtp-accepted"` vs `status: "smtp-rejected"` vs `status: "failed"` vs `status: "suppressed"`.
   - Mask recipient email addresses in all logs (e.g. `shi***@gmail.com`).
   - Add structured diagnostic logging recording `[CAMPAIGN-EMAIL-DIAGNOSTIC] Campaign: <id> | Strategy: <type> | Status: <status> | MessageId: <id>`.

2. **Fix `src/server.js`:**
   - In `POST /api/churn/campaigns/:campaignId/send-emails`:
     - Add duplicate prevention guard: reject if campaign is already `SENT` or `COMPLETED` unless explicitly forced.
     - Add suppression check: check `u?.marketingOptOut` before dispatching. If opted out, mark recipient as `suppressed` with zero SMTP dispatch.
     - Add recipient fallback: check `u?.email || matched?.email`.
     - Record `deliveryStatus: "smtp-accepted"` in activity telemetry and campaign customer record.
     - In API response, clearly state `deliveryStatus: "smtp-accepted"` and do NOT claim inbox delivery.
   - In `PATCH /api/churn/campaigns/:campaignId/status`:
     - Prevent transitioning a `PLANNED` campaign to `SENT` via direct status PATCH unless verified or explicitly designated as manual simulation.
     - Or in `RetentionAndCampaignsView.jsx`, ensure clicking `🚀 Send Campaign` executes the actual email dispatch flow rather than just patching status!

3. **Frontend Alignment (`RetentionAndCampaignsView.jsx` & `EmailPreviewModal.jsx`):**
   - In `RetentionAndCampaignsView.jsx`: Change `🚀 Send Campaign` button for `PLANNED` campaigns to open the `EmailPreviewModal` or call the dispatch endpoint directly, preventing zero-email status patching.
   - In `EmailPreviewModal.jsx`: Update success banner text from `"Real email delivered via SMTP"` to `"Emails accepted by SMTP relay (smtp-accepted)"` to maintain truth in delivery reporting.

4. **Add Unit/Integration Test Suite (`src/churn/stageCampaignEmail.test.js`):**
   - Test 1: Successful SMTP acceptance (`info.accepted = [email]`) -> status `smtp-accepted`, campaign `SENT`.
   - Test 2: Rejected recipient (`info.rejected = [email]`) -> status `smtp-rejected`, `success: false`, campaign NOT marked `SENT`.
   - Test 3: SMTP authentication failure -> status `failed`, error recorded, campaign NOT marked `SENT`.
   - Test 4: Suppression / Opt-out (`marketingOptOut: true`) -> status `suppressed`, zero SMTP calls.
   - Test 5: Duplicate prevention guard -> rejecting re-dispatch of already `SENT` campaign.

---

## 7. Implemented Fix & Changed Files Summary

All fixes have been implemented locally and validated with 100% test pass rates across both new and existing suites:

| File Path | Nature of Change | Summary of Changes |
| :--- | :--- | :--- |
| `backend/src/churn/emailService.js` | Backend Core | Added `maskEmail()` utility for safe logging; configured `requireTLS: true` on port 587; added 8s connection, greeting, and socket timeouts; sanitized Google App Passwords; strictly inspected `info.accepted` and `info.rejected` to eliminate fabricated success; added accurate `deliveryStatus` values (`smtp-accepted`, `smtp-rejected`, `failed`, `invalid-address`, `dry-run`); replaced plaintext email logs with structured `[CAMPAIGN-EMAIL-DIAGNOSTIC]` masked telemetry; enabled transporter dependency injection for safe testing. |
| `backend/src/server.js` | Backend API | In `POST /api/churn/campaigns/:campaignId/send-emails`: added duplicate prevention guard against `COMPLETED` and `SENT` campaigns; added `marketingOptOut` suppression guard; added recipient email fallback to `matched?.email`; persisted `deliveryStatus`, `dispatchedAt`, and `providerMessageId` per customer in `campaign.targetCustomers`; enhanced `retention_email_sent` activity metadata with `deliveryStatus`. In `PATCH /api/churn/campaigns/:campaignId/status`: added guard preventing `PLANNED` -> `SENT` transition without actual dispatch unless `allowSimulation: true` is passed. Updated `campaignSchema` to support customer-level delivery tracking fields. |
| `frontend/src/components/RetentionAndCampaignsView.jsx` | Frontend UI | Replaced direct status patch on `🚀 Send Campaign` with `🚀 Review & Send` opening `EmailPreviewModal` to enforce real dispatch workflow; updated `onDispatched` banner to distinguish between live `smtp-accepted` and `dry-run`. |
| `frontend/src/components/CampaignHistory.jsx` | Frontend UI | Passed `allowSimulation: true` explicitly when confirming manual simulation status changes. |
| `frontend/src/components/EmailPreviewModal.jsx` | Frontend UI | Updated dispatch success messaging from misleading `"Real email delivered via SMTP"` to accurate `"Emails accepted by SMTP relay (smtp-accepted)"`. |
| `backend/src/churn/stageCampaignEmail.test.js` | Automated Test | Created 8 automated unit tests covering SMTP acceptance, rejected recipients, empty accepted arrays, authentication failures, address formatting, email masking, duplicate prevention, opt-out suppression, and status transition safety. All 8 tests passed. |
| `backend/stage_campaign_email_diagnostic.md` | Documentation | Comprehensive root-cause diagnostic report documenting the entire email flow, environment configuration, root causes, delivery status hierarchy, proposed fix, and implementation summary. |

### Verification Results
- `node --test src/churn/stageCampaignEmail.test.js`: **8 passed, 0 failed** (100% pass rate).
- `node --test src/server.test.js src/orders.test.js src/churn/unsubscribeToken.test.js`: **44 passed, 0 failed** (100% pass rate).
- `node --test src/churn/businessImpact.test.js src/churn/features.test.js src/churn/modelHealth.test.js`: **28 passed, 0 failed** (100% pass rate).
- `node test-retention-email-execution.js`: **5 passed, 0 failed, 0 database diff** verified.
- `node verify-email-links-and-deliverability.js`: **All link and SMTP checks passed**.

