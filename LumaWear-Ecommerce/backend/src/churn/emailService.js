import "dotenv/config";
import crypto from "node:crypto";
import nodemailer from "nodemailer";
import { getStrategyEmailContent, getPublicStoreUrl } from "./retentionEmailTemplates.js";
import { generateUnsubscribeUrl } from "./unsubscribeToken.js";

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/**
 * Masks an email address for safe diagnostic logging without exposing PII.
 * Example: 'shirishamp.05@gmail.com' -> 'shi***@gmail.com'
 */
export function maskEmail(email = "") {
  if (!email || typeof email !== "string") return "unknown";
  const trimmed = email.trim();
  const [local, domain] = trimmed.split("@");
  if (!domain) return "***";
  const maskedLocal = local.length > 2 ? `${local.slice(0, 3)}***` : `${local.slice(0, 1)}***`;
  return `${maskedLocal}@${domain}`;
}

/**
 * Validates basic email formatting.
 */
export function validateCustomerEmail(email) {
  if (!email || typeof email !== "string") {
    return { valid: false, reason: "missing" };
  }
  const clean = email.trim();
  if (!clean) {
    return { valid: false, reason: "missing" };
  }
  if (!EMAIL_REGEX.test(clean)) {
    return { valid: false, reason: "invalid_format" };
  }
  return { valid: true, reason: null };
}

/**
 * Performs a comprehensive audit across all registered customers.
 */
export function auditCustomerEmails(customers = []) {
  const emailCounts = new Map();
  for (const c of customers) {
    const email = (c.email || "").trim().toLowerCase();
    if (email) {
      emailCounts.set(email, (emailCounts.get(email) || 0) + 1);
    }
  }

  let validFormat = 0;
  let invalidFormat = 0;
  let missingEmail = 0;
  let duplicateEmails = 0;

  const auditedCustomers = customers.map((c) => {
    const userId = String(c._id || c.id || c.userId);
    const email = (c.email || "").trim();
    const validation = validateCustomerEmail(email);
    const isCustomer = (c.role || "customer") === "customer";
    const occurrences = email ? emailCounts.get(email.toLowerCase()) || 0 : 0;
    const isDuplicate = occurrences > 1;

    if (validation.reason === "missing") missingEmail++;
    else if (validation.reason === "invalid_format") invalidFormat++;
    else if (validation.valid) validFormat++;

    if (isDuplicate) duplicateEmails++;

    return {
      userId,
      name: c.name || "Unknown Customer",
      email,
      role: c.role || "customer",
      isCustomer,
      hasEmail: Boolean(email),
      isValidFormat: validation.valid,
      validationReason: validation.reason,
      isDuplicate,
    };
  });

  return {
    totalCustomers: customers.length,
    validFormat,
    invalidFormat,
    missingEmail,
    duplicateEmails,
    customers: auditedCustomers,
  };
}

/**
 * Returns safe status information about the current email configuration.
 * Never exposes passwords or sensitive credentials.
 */
export function getEmailConfigurationStatus() {
  const user = process.env.SMTP_USER || process.env.EMAIL_USER || process.env.SMTP_EMAIL || "";
  const pass = process.env.SMTP_PASSWORD || process.env.EMAIL_PASSWORD || process.env.SMTP_PASS || "";
  const host = process.env.SMTP_HOST || process.env.EMAIL_HOST || (user.includes("@gmail.com") ? "smtp.gmail.com" : "");
  const port = Number(process.env.SMTP_PORT || process.env.EMAIL_PORT) || (host === "smtp.gmail.com" ? 465 : 587);
  const secure = process.env.SMTP_SECURE === "true" || port === 465;
  const rawProvider = (process.env.EMAIL_PROVIDER || "").toLowerCase().trim();
  const isSmtpConfigured = Boolean(user && pass);
  
  // If explicitly set to "smtp" or if credentials are fully configured
  const provider = rawProvider === "smtp" || (rawProvider !== "dry-run" && isSmtpConfigured) ? "smtp" : "dry-run";
  const mode = provider === "smtp" ? "live" : "dry-run";
  const emailFrom = process.env.MAIL_FROM || process.env.EMAIL_FROM || (user ? `LumaWear <${user}>` : "LumaWear Concierge <concierge@lumawear.com>");
  const replyTo = process.env.MAIL_REPLY_TO || process.env.EMAIL_REPLY_TO || user || emailFrom;
  const storeUrl = getPublicStoreUrl();

  return {
    mode,
    provider,
    smtpConfigured: isSmtpConfigured,
    smtpHost: host ? "configured" : "not configured",
    smtpHostName: host || (user.includes("@gmail.com") ? "smtp.gmail.com" : "none"),
    smtpPort: port,
    smtpSecure: secure,
    smtpUser: user ? "configured" : "not configured",
    smtpUserEmail: user ? `${user.slice(0, 3)}***@${user.split("@")[1] || ""}` : "not configured",
    smtpPassword: pass ? "configured" : "not configured",
    emailFrom,
    replyTo,
    storeUrl,
  };
}

/**
 * Tests the live SMTP connection.
 */
export async function verifySmtpConnection() {
  const status = getEmailConfigurationStatus();
  if (!status.smtpConfigured) {
    return {
      connected: false,
      error: "SMTP credentials not configured in backend/.env (add SMTP_USER and SMTP_PASSWORD)",
      status,
    };
  }

  const user = process.env.SMTP_USER || process.env.EMAIL_USER || process.env.SMTP_EMAIL || "";
  const pass = process.env.SMTP_PASSWORD || process.env.EMAIL_PASSWORD || process.env.SMTP_PASS || "";
  const host = status.smtpHostName;
  const port = status.smtpPort;
  const secure = status.smtpSecure;

  try {
    const transporter = nodemailer.createTransport({
      host,
      port,
      secure,
      auth: { user, pass },
      connectionTimeout: 8000,
      greetingTimeout: 8000,
      socketTimeout: 8000,
    });

    await transporter.verify();
    return {
      connected: true,
      host,
      port,
      user: status.smtpUserEmail,
      status,
    };
  } catch (err) {
    return {
      connected: false,
      error: err.message,
      host,
      port,
      status,
    };
  }
}

/**
 * Generates personalized email previews for a staged campaign and its target customers.
 */
export function generateCampaignEmailPreviews(campaign, targetCustomers = [], context = {}) {
  const strategy = campaign.campaignType || campaign.strategy || "cart_abandonment";
  const storeUrl = getPublicStoreUrl(context.storeUrl);
  const resolvedContext = {
    ...context,
    storeUrl,
  };

  const previews = targetCustomers.map((cust) => {
    const email = (cust.email || "").trim();
    const validation = validateCustomerEmail(email);
    const personalized = getStrategyEmailContent(strategy, cust, {
      ...resolvedContext,
      preferredCategory:
        cust.preferredCategory ||
        cust.preferred_order_category ||
        (cust.topDriver?.includes("Category") ? cust.topDriver.replace(/.*Category[:\s-]*/i, "").trim() : resolvedContext.preferredCategory),
    });

    return {
      customerId: String(cust._id || cust.id || cust.userId),
      customerName: cust.name || "Customer",
      email,
      emailValid: validation.valid,
      validationReason: validation.reason,
      strategy,
      strategyName: personalized.strategyName,
      subject: personalized.subject,
      textBody: personalized.text,
      htmlBody: personalized.html,
    };
  });

  const configStatus = getEmailConfigurationStatus();

  return {
    campaignId: campaign.campaignId,
    campaignName: campaign.name,
    strategy,
    storeUrl,
    recipientCount: previews.length,
    validRecipientCount: previews.filter((p) => p.emailValid).length,
    recipients: previews,
    emailConfig: configStatus,
  };
}

/**
 * Sends a retention strategy email via the configured provider.
 * Supports SMTP (with Gmail / custom SMTP host) and Dry-Run modes.
 * Accurately distinguishes between smtp-accepted, smtp-rejected, and failed statuses.
 */
export async function sendRetentionEmail({
  to,
  recipientName,
  subject,
  html,
  text,
  campaignId,
  strategy,
  customerId,
  transporter: customTransporter = null,
}) {
  const config = getEmailConfigurationStatus();
  const emailFrom = config.emailFrom;
  const replyTo = config.replyTo;
  const storeUrl = config.storeUrl;
  const validation = validateCustomerEmail(to);

  if (!validation.valid) {
    const errorMsg = `Invalid email recipient '${maskEmail(to)}' (${validation.reason})`;
    console.warn(`[CAMPAIGN-EMAIL-DIAGNOSTIC] Campaign: ${campaignId || "none"} | Recipient: ${maskEmail(to)} | Stage: validation | Status: invalid-address | Reason: ${validation.reason}`);
    return {
      success: false,
      status: "invalid-address",
      deliveryStatus: "invalid-address",
      error: errorMsg,
      mode: config.mode,
      provider: config.provider,
    };
  }

  const timestamp = new Date().toISOString();

  // DRY-RUN MODE: Logging only, zero network dispatch
  if (config.mode === "dry-run" || config.provider === "dry-run") {
    const messageId = `dry-run-${Date.now()}-${crypto.randomBytes(4).toString("hex")}`;
    console.log(`[CAMPAIGN-EMAIL-DIAGNOSTIC] Campaign: ${campaignId || "none"} | Recipient: ${maskEmail(to)} | Stage: dispatch | Provider: dry-run | Status: dry-run | MessageId: ${messageId}`);

    return {
      success: true,
      status: "dry-run",
      deliveryStatus: "dry-run",
      mode: "dry-run",
      provider: "dry-run",
      providerMessageId: messageId,
      accepted: [to],
      rejected: [],
      response: "250 OK (Dry-Run Simulated)",
      from: emailFrom,
      to,
      recipientName,
      subject,
      dispatchedAt: timestamp,
    };
  }

  // LIVE SMTP MODE
  if (config.provider === "smtp") {
    if (!config.smtpConfigured) {
      console.warn(`[CAMPAIGN-EMAIL-DIAGNOSTIC] Campaign: ${campaignId || "none"} | Recipient: ${maskEmail(to)} | Stage: dispatch | Status: failed | Reason: SMTP credentials not configured`);
      return {
        success: false,
        status: "failed",
        deliveryStatus: "failed",
        error: "Real email sending is not configured. Add SMTP_USER, SMTP_PASSWORD and required SMTP settings to backend/.env.",
        mode: "live",
        provider: "smtp",
      };
    }

    const user = process.env.SMTP_USER || process.env.EMAIL_USER || process.env.SMTP_EMAIL;
    const rawPass = process.env.SMTP_PASSWORD || process.env.EMAIL_PASSWORD || process.env.SMTP_PASS || "";
    const pass = rawPass.trim().replace(/\s+/g, "");
    const host = config.smtpHostName;
    const port = config.smtpPort;
    const secure = config.smtpSecure;

    try {
      const transportOptions = {
        host,
        port,
        secure,
        auth: { user, pass },
        connectionTimeout: 8000,
        greetingTimeout: 8000,
        socketTimeout: 8000,
      };
      if (port === 587) {
        transportOptions.requireTLS = true;
      }

      const transporter = customTransporter || nodemailer.createTransport(transportOptions);

      const messageRef = `${campaignId || "retention"}-${customerId || "cust"}-${Date.now()}@lumawear.com`;
      const unsubUrl = to ? generateUnsubscribeUrl(storeUrl, to) : `${storeUrl}/unsubscribe`;

      const info = await transporter.sendMail({
        from: emailFrom,
        to,
        replyTo,
        subject,
        text,
        html,
        headers: {
          "X-Entity-Ref-ID": messageRef,
          "List-Unsubscribe": `<mailto:${user}?subject=Unsubscribe>, <${unsubUrl}>`,
        },
      });

      const acceptedList = Array.isArray(info.accepted) ? info.accepted.map((e) => String(e).toLowerCase().trim()) : [];
      const rejectedList = Array.isArray(info.rejected) ? info.rejected.map((e) => String(e).toLowerCase().trim()) : [];
      const recipientLower = to.toLowerCase().trim();

      const isAccepted = acceptedList.includes(recipientLower) || (acceptedList.length > 0 && !rejectedList.includes(recipientLower));
      const isRejected = rejectedList.includes(recipientLower) || (acceptedList.length === 0 && rejectedList.length > 0);

      if (isRejected || !isAccepted) {
        const rejectReason = isRejected
          ? `Recipient was rejected by SMTP relay (${info.response || "550 Rejected"})`
          : `Recipient was not accepted by SMTP relay (${info.response || "No acceptance confirmation"})`;

        console.warn(`[CAMPAIGN-EMAIL-DIAGNOSTIC] Campaign: ${campaignId || "none"} | Recipient: ${maskEmail(to)} | Stage: dispatch | Provider: smtp | Status: smtp-rejected | MessageId: ${info.messageId || "none"} | Reason: ${rejectReason}`);

        return {
          success: false,
          status: "smtp-rejected",
          deliveryStatus: "smtp-rejected",
          error: rejectReason,
          mode: "live",
          provider: "smtp",
          providerMessageId: info.messageId || null,
          accepted: acceptedList,
          rejected: rejectedList.length > 0 ? rejectedList : [to],
          response: info.response || "Rejected",
          from: emailFrom,
          to,
          recipientName,
          subject,
          dispatchedAt: timestamp,
        };
      }

      console.log(`[CAMPAIGN-EMAIL-DIAGNOSTIC] Campaign: ${campaignId || "none"} | Recipient: ${maskEmail(to)} | Stage: dispatch | Provider: smtp | Status: smtp-accepted | MessageId: ${info.messageId} | ProviderResponse: ${info.response || "250 OK"}`);

      return {
        success: true,
        status: "smtp-accepted",
        deliveryStatus: "smtp-accepted",
        mode: "live",
        provider: "smtp",
        providerMessageId: info.messageId,
        accepted: acceptedList,
        rejected: rejectedList,
        response: info.response || "250 OK",
        from: emailFrom,
        to,
        recipientName,
        subject,
        dispatchedAt: timestamp,
      };
    } catch (sendError) {
      console.error(`[CAMPAIGN-EMAIL-DIAGNOSTIC] Campaign: ${campaignId || "none"} | Recipient: ${maskEmail(to)} | Stage: dispatch | Provider: smtp | Status: failed | Reason: ${sendError.message}`);
      return {
        success: false,
        status: "failed",
        deliveryStatus: "failed",
        error: `SMTP transmission failed: ${sendError.message}`,
        mode: "live",
        provider: "smtp",
      };
    }
  }

  return {
    success: false,
    status: "failed",
    deliveryStatus: "failed",
    error: `Unknown email provider: '${config.provider}'`,
    mode: config.mode,
    provider: config.provider,
  };
}

/**
 * Sends a password reset email via the configured provider (SMTP or Dry-Run).
 */
export async function sendPasswordResetEmail({
  to,
  recipientName = "Customer",
  resetUrl,
  expiresInMinutes = 60,
}) {
  const config = getEmailConfigurationStatus();
  const emailFrom = config.emailFrom;
  const replyTo = config.replyTo;
  const validation = validateCustomerEmail(to);

  if (!validation.valid) {
    return {
      success: false,
      error: `Invalid email recipient '${to}' (${validation.reason})`,
      mode: config.mode,
      provider: config.provider,
    };
  }

  const subject = "Reset your LumaWear password";
  const firstName = (recipientName || "Customer").split(" ")[0];

  const html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>${subject}</title>
</head>
<body style="margin: 0; padding: 0; background-color: #f7f6f2; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #1c1917;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f7f6f2; padding: 40px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" style="max-width: 520px; background-color: #ffffff; border-radius: 16px; border: 1px solid #e7e5e4; padding: 36px 32px; box-shadow: 0 4px 12px rgba(0, 0, 0, 0.05);">
          <tr>
            <td style="padding-bottom: 24px; text-align: center;">
              <h1 style="margin: 0; font-size: 24px; font-weight: 700; letter-spacing: -0.5px; color: #1c1917;">LumaWear</h1>
              <p style="margin: 4px 0 0 0; font-size: 12px; text-transform: uppercase; letter-spacing: 1.5px; color: #78716c;">Account Security</p>
            </td>
          </tr>
          <tr>
            <td style="font-size: 15px; line-height: 1.6; color: #44403c;">
              <p style="margin: 0 0 16px 0;">Hello ${firstName},</p>
              <p style="margin: 0 0 20px 0;">We received a request to reset the password for your LumaWear account. Click the button below to choose a new password:</p>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding: 12px 0 28px 0;">
              <a href="${resetUrl}" style="display: inline-block; background-color: #1c1917; color: #ffffff; text-decoration: none; font-size: 14px; font-weight: 600; padding: 14px 32px; border-radius: 9999px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">Reset Password</a>
            </td>
          </tr>
          <tr>
            <td style="font-size: 13px; line-height: 1.6; color: #78716c; border-top: 1px solid #f5f5f4; padding-top: 20px;">
              <p style="margin: 0 0 12px 0;">This password reset link will expire in <strong>${expiresInMinutes} minutes</strong>.</p>
              <p style="margin: 0 0 12px 0;">If the button above does not work, copy and paste this URL into your browser:</p>
              <p style="margin: 0 0 16px 0; word-break: break-all;"><a href="${resetUrl}" style="color: #0284c7; text-decoration: underline;">${resetUrl}</a></p>
              <p style="margin: 0; color: #a8a29e; font-size: 12px;">If you did not request a password reset, you can safely ignore this email. Your account password remains unchanged.</p>
            </td>
          </tr>
        </table>
        <table role="presentation" width="100%" style="max-width: 520px; margin-top: 20px; text-align: center;">
          <tr>
            <td style="font-size: 12px; color: #a8a29e;">
              &copy; ${new Date().getFullYear()} LumaWear. All rights reserved.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>`;

  const text = `Hello ${firstName},

We received a request to reset the password for your LumaWear account.

To reset your password, visit the link below:
${resetUrl}

This link is valid for ${expiresInMinutes} minutes.

If you did not request a password reset, you can safely ignore this email. Your account password remains unchanged.

— The LumaWear Team`;

  const timestamp = new Date().toISOString();

  // DRY-RUN MODE: Logging only
  if (config.mode === "dry-run" || config.provider === "dry-run") {
    const messageId = `dry-run-pwd-${Date.now()}-${crypto.randomBytes(4).toString("hex")}`;
    console.log(`[EMAIL DRY-RUN] Password reset link generated for ${recipientName} <${maskEmail(to)}> | MessageID: ${messageId}`);
    return {
      success: true,
      mode: "dry-run",
      provider: "dry-run",
      providerMessageId: messageId,
      from: emailFrom,
      to,
      recipientName,
      subject,
      resetUrl,
      dispatchedAt: timestamp,
    };
  }

  // LIVE SMTP MODE
  if (config.provider === "smtp") {
    if (!config.smtpConfigured) {
      console.warn(`[EMAIL LIVE SMTP WARNING] SMTP credentials not configured. Falling back to log output for ${maskEmail(to)}`);
      return {
        success: false,
        error: "SMTP credentials not configured in backend/.env (add SMTP_USER and SMTP_PASSWORD)",
        mode: "live",
        provider: "smtp",
      };
    }

    const user = process.env.SMTP_USER || process.env.EMAIL_USER || process.env.SMTP_EMAIL;
    const rawPass = process.env.SMTP_PASSWORD || process.env.EMAIL_PASSWORD || process.env.SMTP_PASS || "";
    const pass = rawPass.trim().replace(/\s+/g, "");
    const host = config.smtpHostName;
    const port = config.smtpPort;
    const secure = config.smtpSecure;

    try {
      const transportOptions = {
        host,
        port,
        secure,
        auth: { user, pass },
        connectionTimeout: 8000,
        greetingTimeout: 8000,
        socketTimeout: 8000,
      };
      if (port === 587) {
        transportOptions.requireTLS = true;
      }

      const transporter = nodemailer.createTransport(transportOptions);

      const info = await transporter.sendMail({
        from: emailFrom,
        to,
        replyTo,
        subject,
        text,
        html,
      });

      console.log(`[EMAIL PASSWORD RESET SMTP] Sent successfully to ${recipientName} <${maskEmail(to)}> | MessageID: ${info.messageId}`);

      return {
        success: true,
        mode: "live",
        provider: "smtp",
        providerMessageId: info.messageId,
        accepted: info.accepted || [to],
        rejected: info.rejected || [],
        response: info.response || "250 OK",
        from: emailFrom,
        to,
        recipientName,
        subject,
        dispatchedAt: timestamp,
      };
    } catch (sendError) {
      console.error(`[EMAIL PASSWORD RESET SMTP ERROR] Failed to send to ${maskEmail(to)}:`, sendError.message);
      return {
        success: false,
        error: `SMTP transmission failed: ${sendError.message}`,
        mode: "live",
        provider: "smtp",
      };
    }
  }

  return {
    success: false,
    error: `Unknown email provider: '${config.provider}'`,
    mode: config.mode,
    provider: config.provider,
  };
}

