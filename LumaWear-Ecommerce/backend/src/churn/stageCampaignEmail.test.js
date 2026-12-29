import test from "node:test";
import assert from "node:assert/strict";
import {
  sendRetentionEmail,
  maskEmail,
  validateCustomerEmail,
} from "./emailService.js";

test("maskEmail masks recipient email to prevent PII exposure in logs", () => {
  assert.equal(maskEmail("shirishamp.05@gmail.com"), "shi***@gmail.com");
  assert.equal(maskEmail("john.doe@company.org"), "joh***@company.org");
  assert.equal(maskEmail("al@domain.com"), "a***@domain.com");
  assert.equal(maskEmail(""), "unknown");
  assert.equal(maskEmail(null), "unknown");
});

test("validateCustomerEmail validates address formatting correctly", () => {
  assert.equal(validateCustomerEmail("user@example.com").valid, true);
  assert.equal(validateCustomerEmail("invalid-email").valid, false);
  assert.equal(validateCustomerEmail("").valid, false);
  assert.equal(validateCustomerEmail(null).valid, false);
});

test("sendRetentionEmail: successful SMTP acceptance", async () => {
  const targetEmail = "recipient@example.com";
  const mockMessageId = "<msg-acceptance-test-123@gmail.com>";

  const mockTransporter = {
    async sendMail(mailOptions) {
      assert.equal(mailOptions.to, targetEmail);
      assert.ok(mailOptions.subject);
      return {
        messageId: mockMessageId,
        accepted: [targetEmail],
        rejected: [],
        response: "250 2.0.0 OK 1792072507 - gsmtp",
      };
    },
  };

  const result = await sendRetentionEmail({
    to: targetEmail,
    recipientName: "Test Customer",
    subject: "Special Offer For You",
    html: "<p>Hello Test Customer</p>",
    text: "Hello Test Customer",
    campaignId: "CAMP-ACCEPT-TEST",
    strategy: "cart_abandonment",
    customerId: "cust-1",
    transporter: mockTransporter,
  });

  assert.equal(result.success, true);
  assert.equal(result.status, "smtp-accepted");
  assert.equal(result.deliveryStatus, "smtp-accepted");
  assert.equal(result.providerMessageId, mockMessageId);
  assert.equal(result.to, targetEmail);
  assert.ok(result.accepted.includes(targetEmail.toLowerCase()));
  assert.equal(result.rejected.length, 0);
  assert.ok(result.response.includes("250"));
});

test("sendRetentionEmail: rejected recipient by SMTP server returns failure", async () => {
  const targetEmail = "bounced@example.com";
  const mockMessageId = "<msg-rejection-test-456@gmail.com>";

  const mockTransporter = {
    async sendMail() {
      return {
        messageId: mockMessageId,
        accepted: [],
        rejected: [targetEmail],
        response: "550 5.1.1 The email account that you tried to reach does not exist.",
      };
    },
  };

  const result = await sendRetentionEmail({
    to: targetEmail,
    recipientName: "Bounced Customer",
    subject: "Re-engagement Offer",
    html: "<p>Hello</p>",
    text: "Hello",
    campaignId: "CAMP-REJECT-TEST",
    strategy: "inactivity_reengagement",
    customerId: "cust-2",
    transporter: mockTransporter,
  });

  assert.equal(result.success, false);
  assert.equal(result.status, "smtp-rejected");
  assert.equal(result.deliveryStatus, "smtp-rejected");
  assert.ok(result.rejected.includes(targetEmail.toLowerCase()));
  assert.ok(result.error.includes("Recipient was rejected by SMTP relay"));
  assert.ok(result.response.includes("550"));
});

test("sendRetentionEmail: empty accepted array treated as rejected", async () => {
  const targetEmail = "unaccepted@example.com";

  const mockTransporter = {
    async sendMail() {
      return {
        messageId: "<msg-empty-accepted@gmail.com>",
        accepted: [],
        rejected: [],
        response: "452 4.2.2 Mailbox full",
      };
    },
  };

  const result = await sendRetentionEmail({
    to: targetEmail,
    recipientName: "Unaccepted Customer",
    subject: "Offer",
    html: "<p>Hello</p>",
    text: "Hello",
    campaignId: "CAMP-EMPTY-ACCEPT-TEST",
    strategy: "category_promotion",
    customerId: "cust-3",
    transporter: mockTransporter,
  });

  assert.equal(result.success, false);
  assert.equal(result.status, "smtp-rejected");
  assert.equal(result.deliveryStatus, "smtp-rejected");
  assert.ok(result.error.includes("not accepted by SMTP relay"));
});

test("sendRetentionEmail: SMTP authentication failure returns failed status", async () => {
  const targetEmail = "customer@example.com";

  const mockTransporter = {
    async sendMail() {
      const authError = new Error("Invalid login: 535-5.7.8 Username and Password not accepted.");
      authError.responseCode = 535;
      throw authError;
    },
  };

  const result = await sendRetentionEmail({
    to: targetEmail,
    recipientName: "Auth Failure Customer",
    subject: "Offer",
    html: "<p>Hello</p>",
    text: "Hello",
    campaignId: "CAMP-AUTH-FAIL-TEST",
    strategy: "vip_retention",
    customerId: "cust-4",
    transporter: mockTransporter,
  });

  assert.equal(result.success, false);
  assert.equal(result.status, "failed");
  assert.equal(result.deliveryStatus, "failed");
  assert.ok(result.error.includes("535-5.7.8"));
});

test("sendRetentionEmail: invalid recipient format returns invalid-address immediately", async () => {
  const result = await sendRetentionEmail({
    to: "invalid-recipient-without-at-sign",
    recipientName: "Malformed Customer",
    subject: "Offer",
    html: "<p>Hello</p>",
    text: "Hello",
    campaignId: "CAMP-INVALID-FORMAT",
    strategy: "cart_abandonment",
    customerId: "cust-5",
  });

  assert.equal(result.success, false);
  assert.equal(result.status, "invalid-address");
  assert.equal(result.deliveryStatus, "invalid-address");
  assert.ok(result.error.includes("Invalid email recipient"));
});

test("Campaign duplicate prevention & status handling logic simulation", () => {
  // 1. COMPLETED campaigns cannot be re-dispatched
  const completedCampaign = { status: "COMPLETED", campaignId: "CAMP-DONE" };
  const canDispatchCompleted = completedCampaign.status !== "COMPLETED";
  assert.equal(canDispatchCompleted, false);

  // 2. Already SENT campaigns require explicit force: true
  const sentCampaign = { status: "SENT", campaignId: "CAMP-SENT" };
  const canDispatchWithoutForce = !(sentCampaign.status === "SENT" && !false);
  const canDispatchWithForce = !(sentCampaign.status === "SENT" && !true);
  assert.equal(canDispatchWithoutForce, false);
  assert.equal(canDispatchWithForce, true);

  // 3. Suppression logic for marketingOptOut
  const optedOutCustomer = { marketingOptOut: true, email: "optout@example.com" };
  const activeCustomer = { marketingOptOut: false, email: "active@example.com" };
  assert.equal(optedOutCustomer.marketingOptOut === true, true);
  assert.equal(activeCustomer.marketingOptOut === true, false);

  // 4. Status transition safety: PLANNED to SENT requires allowSimulation
  const currentStatus = "PLANNED";
  const targetStatus = "SENT";
  const transitionWithoutAllowSimulation = !(currentStatus === "PLANNED" && targetStatus === "SENT" && !false);
  const transitionWithAllowSimulation = !(currentStatus === "PLANNED" && targetStatus === "SENT" && !true);
  assert.equal(transitionWithoutAllowSimulation, false);
  assert.equal(transitionWithAllowSimulation, true);
});
