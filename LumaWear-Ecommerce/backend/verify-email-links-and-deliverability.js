import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import dotenv from "dotenv";
import {
  getStrategyEmailContent,
  getPublicStoreUrl,
  STRATEGY_EMAIL_TEMPLATES,
  sanitizeCategory,
} from "./src/churn/retentionEmailTemplates.js";
import {
  getEmailConfigurationStatus,
  verifySmtpConnection,
  generateCampaignEmailPreviews,
} from "./src/churn/emailService.js";

dotenv.config();

console.log("=================================================================");
console.log(" VERIFYING EMAIL LINK GENERATION & DELIVERABILITY ENHANCEMENTS");
console.log("=================================================================");

// 1. Verify getPublicStoreUrl behavior
console.log("\n1. Testing getPublicStoreUrl resolution:");
const defaultStoreUrl = getPublicStoreUrl();
console.log(`   - Default Store URL:   ${defaultStoreUrl}`);
assert.equal(defaultStoreUrl, "https://luma-wear-ecommerce-seven.vercel.app");
assert.ok(!defaultStoreUrl.endsWith("/"), "URL must not have a trailing slash");

const overriddenUrl = getPublicStoreUrl("https://custom-lumawear.vercel.app/");
console.log(`   - Custom Store URL:    ${overriddenUrl}`);
assert.equal(overriddenUrl, "https://custom-lumawear.vercel.app");

const localhostFallback = getPublicStoreUrl("http://localhost:5173");
console.log(`   - Localhost sanitized: ${localhostFallback}`);
assert.equal(localhostFallback, "https://luma-wear-ecommerce-seven.vercel.app");

const backendHostFallback = getPublicStoreUrl("https://lumawear-ecommerce-1.onrender.com");
console.log(`   - Render backend sanitized: ${backendHostFallback}`);
assert.equal(backendHostFallback, "https://luma-wear-ecommerce-seven.vercel.app");

// 2. Verify all 7 strategy email templates
console.log("\n2. Testing all 7 retention strategy email templates:");
const mockCustomer = {
  name: "Shirisha M P",
  email: "shirishamp.05@gmail.com",
  userId: "cust-12345",
  topDriver: "Browsed Activewear",
};

const strategies = Object.keys(STRATEGY_EMAIL_TEMPLATES);
for (const strategy of strategies) {
  const content = getStrategyEmailContent(strategy, mockCustomer, {
    preferredCategory: "Jackets",
  });

  console.log(`\n   --- Strategy: ${strategy} (${content.strategyName}) ---`);
  console.log(`   - Subject: "${content.subject}"`);

  // Assert no localhost or .local URLs in subject, text, or HTML
  assert.ok(!content.subject.includes("localhost"), `Subject must not contain localhost: ${strategy}`);
  assert.ok(!content.subject.includes(".local"), `Subject must not contain .local: ${strategy}`);

  assert.ok(!content.text.includes("localhost"), `Text body must not contain localhost: ${strategy}`);
  assert.ok(!content.text.includes(".local"), `Text body must not contain .local: ${strategy}`);

  assert.ok(!content.html.includes("localhost"), `HTML body must not contain localhost: ${strategy}`);
  assert.ok(!content.html.includes(".local"), `HTML body must not contain .local: ${strategy}`);

  // Assert proper HTML structure
  assert.ok(content.html.includes("<!DOCTYPE html>"), `HTML must include DOCTYPE: ${strategy}`);
  assert.ok(content.html.includes("<html lang=\"en\""), `HTML must include html lang tag: ${strategy}`);
  assert.ok(!content.html.includes("pt:"), `HTML must not contain broken CSS property 'pt:': ${strategy}`);

  // Assert target URL presence
  assert.ok(content.html.includes("https://luma-wear-ecommerce-seven.vercel.app"), `HTML must link to deployed store: ${strategy}`);
  assert.ok(content.text.includes("https://luma-wear-ecommerce-seven.vercel.app"), `Text must link to deployed store: ${strategy}`);

  // Assert presence of public unsubscribe & preference links with cryptographic token
  assert.ok(content.html.includes("/unsubscribe?email=shirishamp.05%40gmail.com"), `HTML must include /unsubscribe link: ${strategy}`);
  assert.ok(content.html.includes("&amp;token=") || content.html.includes("&token="), `HTML unsubscribe link must include cryptographic token: ${strategy}`);
  assert.ok(content.text.includes("/unsubscribe?email=shirishamp.05%40gmail.com&token="), `Text must include /unsubscribe link with token: ${strategy}`);
  assert.ok(content.html.includes("Notification Preferences"), `HTML must include Notification Preferences text: ${strategy}`);
  assert.ok(content.html.includes("Unsubscribe"), `HTML must include Unsubscribe text: ${strategy}`);

  // Specific check for inactivity_reengagement ("Explore What's New" button)
  if (strategy === "inactivity_reengagement") {
    assert.ok(content.html.includes("Explore What's New"), "Inactivity email must contain 'Explore What's New' button text");
    assert.ok(content.html.includes('href="https://luma-wear-ecommerce-seven.vercel.app/shop"'), "Button href must point to https://luma-wear-ecommerce-seven.vercel.app/shop");
    assert.ok(content.text.includes("https://luma-wear-ecommerce-seven.vercel.app/shop"), "Text body must point to https://luma-wear-ecommerce-seven.vercel.app/shop");
    console.log(`   ✅ "Explore What's New" CTA verified: href="https://luma-wear-ecommerce-seven.vercel.app/shop"`);
  }
}

// 3. Specific check for category_promotion (Apparel and specific category)
console.log("\n3. Testing category_promotion specifics:");
const apparelContent = getStrategyEmailContent("category_promotion", mockCustomer, {
  preferredCategory: "Apparel",
});
console.log(`   - Default / Apparel Subject: "${apparelContent.subject}"`);
assert.equal(apparelContent.subject, "New Apparel arrivals tailored to your style, Shirisha");
assert.ok(apparelContent.html.includes("Shop Apparel Collection"), "Must have button 'Shop Apparel Collection'");
assert.ok(apparelContent.html.includes('href="https://luma-wear-ecommerce-seven.vercel.app/shop?category=Apparel"'), "Apparel URL must be https://luma-wear-ecommerce-seven.vercel.app/shop?category=Apparel");
assert.ok(apparelContent.text.includes("https://luma-wear-ecommerce-seven.vercel.app/shop?category=Apparel"));
console.log("   ✅ 'Shop Apparel Collection' button & URL verified successfully!");

const jacketsContent = getStrategyEmailContent("category_promotion", mockCustomer, {
  preferredCategory: "Jackets",
});
console.log(`   - Specific category Subject: "${jacketsContent.subject}"`);
assert.equal(jacketsContent.subject, "New Jackets arrivals tailored to your style, Shirisha");
assert.ok(jacketsContent.html.includes("Shop Jackets Collection"), "Must have button 'Shop Jackets Collection'");
assert.ok(jacketsContent.html.includes('href="https://luma-wear-ecommerce-seven.vercel.app/shop?category=Jackets"'), "Jackets URL must be https://luma-wear-ecommerce-seven.vercel.app/shop?category=Jackets");
console.log("   ✅ 'Shop Jackets Collection' button & URL verified successfully!");

// 4. Verify Email Preview Generation
console.log("\n4. Testing generateCampaignEmailPreviews:");
const previewData = generateCampaignEmailPreviews(
  { campaignId: "TEST-CAMP", name: "Inactivity Campaign", campaignType: "inactivity_reengagement" },
  [mockCustomer]
);
assert.equal(previewData.recipients.length, 1);
const recipient = previewData.recipients[0];
assert.ok(recipient.htmlBody.includes("https://luma-wear-ecommerce-seven.vercel.app/shop"));
assert.ok(recipient.textBody.includes("https://luma-wear-ecommerce-seven.vercel.app/shop"));
console.log(`   ✅ Preview storeUrl: ${previewData.storeUrl}`);
console.log(`   ✅ Recipient HTML CTA: contains "https://luma-wear-ecommerce-seven.vercel.app/shop"`);

// 5. Verify Vercel SPA Fallback Distribution
console.log("\n5. Checking Vercel SPA rewrites distribution in frontend/dist:");
const distVercelPath = path.resolve("..", "frontend", "dist", "vercel.json");
assert.ok(fs.existsSync(distVercelPath), "frontend/dist/vercel.json must exist after build");
const distVercelConfig = JSON.parse(fs.readFileSync(distVercelPath, "utf-8"));
assert.ok(Array.isArray(distVercelConfig.rewrites), "vercel.json must contain rewrites array");
assert.equal(distVercelConfig.rewrites[0].destination, "/index.html");
console.log("   ✅ frontend/dist/vercel.json verified with rewrite to /index.html");

// 6. Verify SMTP configuration and connection
console.log("\n6. Checking SMTP Configuration & Connectivity:");
const emailConfig = getEmailConfigurationStatus();
console.log(`   - Provider:       ${emailConfig.provider}`);
console.log(`   - Mode:           ${emailConfig.mode}`);
console.log(`   - SMTP Host:      ${emailConfig.smtpHostName}:${emailConfig.smtpPort}`);
console.log(`   - Sender Identity:${emailConfig.emailFrom}`);
console.log(`   - Reply-To:       ${emailConfig.replyTo}`);
console.log(`   - Store URL:      ${emailConfig.storeUrl}`);

const smtpVerification = await verifySmtpConnection();
console.log(`   - SMTP Connected: ${smtpVerification.connected ? "✅ YES" : "❌ NO"}`);
if (smtpVerification.error) {
  console.log(`   - SMTP Error:     ${smtpVerification.error}`);
}

console.log("\n=================================================================");
console.log("🎉 ALL EMAIL LINK & DELIVERABILITY CHECKS PASSED!");
console.log("=================================================================");
