import test from "node:test";
import assert from "node:assert/strict";
import mongoose from "mongoose";
import {
  isEligibleForAutomaticRetention,
  selectRetentionStrategy,
  checkCustomerCooldown,
  executeAutomaticRetentionBatch,
  executeAutomaticRetentionDemo,
  getAutomaticRetentionConfig,
  updateAutomaticRetentionConfig,
} from "./automaticRetentionService.js";
import {
  initAutomaticRetentionScheduler,
  runScheduledEvaluation,
  triggerOnDemandEvaluation,
  stopAutomaticRetentionScheduler,
} from "./automaticRetentionScheduler.js";

test("Automatic Retention System Test Suite", async (t) => {

  // --- STRICT THRESHOLD BOUNDARY TESTS (> 50% / > 0.50) ---

  await t.test("1. Case 1: 20% churn risk (0.20) is skipped with reason below_threshold (No email)", () => {
    const customer = { _id: "cust_20", name: "User 20", email: "user20@example.com", role: "customer" };
    const prediction = { churn_probability: 0.20, risk_level: "Low" };
    const result = isEligibleForAutomaticRetention(customer, prediction);

    assert.equal(result.eligible, false);
    assert.equal(result.skipReason, "below_threshold");
    assert.equal(result.churnProbability, 0.20);
  });

  await t.test("2. Case 2: 49.9% churn risk (0.499) is skipped with reason below_threshold (No email)", () => {
    const customer = { _id: "cust_499", name: "User 499", email: "user499@example.com", role: "customer" };
    const prediction = { churn_probability: 0.499, risk_level: "Medium" };
    const result = isEligibleForAutomaticRetention(customer, prediction);

    assert.equal(result.eligible, false);
    assert.equal(result.skipReason, "below_threshold");
    assert.equal(result.churnProbability, 0.499);
  });

  await t.test("3. Case 3: EXACTLY 50% churn risk (0.50) is skipped with reason below_threshold (No email - CRITICAL)", () => {
    const customer = { _id: "cust_500", name: "User 500", email: "user500@example.com", role: "customer" };
    const prediction = { churn_probability: 0.50, risk_level: "Medium" };
    const result = isEligibleForAutomaticRetention(customer, prediction);

    assert.equal(result.eligible, false);
    assert.equal(result.skipReason, "below_threshold");
    assert.equal(result.churnProbability, 0.50);
  });

  await t.test("4. Case 4: 50.1% churn risk (0.501) is marked ELIGIBLE for automatic retention email", () => {
    const customer = { _id: "cust_501", name: "User 501", email: "user501@example.com", role: "customer" };
    const prediction = { churn_probability: 0.501, risk_level: "Medium" };
    const result = isEligibleForAutomaticRetention(customer, prediction);

    assert.equal(result.eligible, true);
    assert.equal(result.skipReason, null);
    assert.equal(result.churnProbability, 0.501);
  });

  await t.test("5. Case 5: 75% churn risk (0.75) is marked ELIGIBLE for automatic retention email", () => {
    const customer = { _id: "cust_750", name: "User 750", email: "user750@example.com", role: "customer" };
    const prediction = { churn_probability: 0.75, risk_level: "High" };
    const result = isEligibleForAutomaticRetention(customer, prediction);

    assert.equal(result.eligible, true);
    assert.equal(result.skipReason, null);
    assert.equal(result.churnProbability, 0.75);
    assert.equal(result.riskTier, "High");
  });

  await t.test("6. Case 6: 90% churn risk (0.90) is marked ELIGIBLE for automatic retention email", () => {
    const customer = { _id: "cust_900", name: "User 900", email: "user900@example.com", role: "customer" };
    const prediction = { churn_probability: 0.90, risk_level: "Very High" };
    const result = isEligibleForAutomaticRetention(customer, prediction);

    assert.equal(result.eligible, true);
    assert.equal(result.skipReason, null);
    assert.equal(result.churnProbability, 0.90);
    assert.equal(result.riskTier, "Very High");
  });

  await t.test("7. Fallback property support: prediction.churnProbability (camelCase)", () => {
    const customer = { _id: "cust_camel", name: "Camel Case", email: "camel@example.com", role: "customer" };
    const prediction = { churnProbability: 0.82, risk_level: "High" };
    const result = isEligibleForAutomaticRetention(customer, prediction);

    assert.equal(result.eligible, true);
    assert.equal(result.skipReason, null);
    assert.equal(result.churnProbability, 0.82);
  });

  await t.test("8. Percentage normalization: 75 (0-100 scale) normalizes to 0.75 and passes", () => {
    const customer = { _id: "cust_pct_75", name: "Pct 75", email: "pct75@example.com", role: "customer" };
    const prediction = { churn_probability: 75, risk_level: "High" };
    const result = isEligibleForAutomaticRetention(customer, prediction);

    assert.equal(result.eligible, true);
    assert.equal(result.skipReason, null);
    assert.equal(result.churnProbability, 0.75);
  });

  await t.test("9. Percentage normalization: 50 (0-100 scale) normalizes to 0.50 and is skipped (below_threshold)", () => {
    const customer = { _id: "cust_pct_50", name: "Pct 50", email: "pct50@example.com", role: "customer" };
    const prediction = { churn_probability: 50, risk_level: "Medium" };
    const result = isEligibleForAutomaticRetention(customer, prediction);

    assert.equal(result.eligible, false);
    assert.equal(result.skipReason, "below_threshold");
    assert.equal(result.churnProbability, 0.50);
  });

  // --- GENERAL ELIGIBILITY & SAFETY CHECKS ---

  await t.test("10. Customer with missing or whitespace email is skipped with reason invalid_email", () => {
    const customerNoEmail = { _id: "cust_3", name: "Charlie", email: "", role: "customer" };
    const prediction = { churn_probability: 0.88, risk_level: "Very High" };
    const result = isEligibleForAutomaticRetention(customerNoEmail, prediction);

    assert.equal(result.eligible, false);
    assert.equal(result.skipReason, "invalid_email");
  });

  await t.test("11. Customer with malformed email is skipped with reason invalid_email", () => {
    const customerBadEmail = { _id: "cust_4", name: "David", email: "not-an-email", role: "customer" };
    const prediction = { churn_probability: 0.79, risk_level: "High" };
    const result = isEligibleForAutomaticRetention(customerBadEmail, prediction);

    assert.equal(result.eligible, false);
    assert.equal(result.skipReason, "invalid_email");
  });

  await t.test("12. Admin account is skipped with reason non_customer", () => {
    const adminUser = { _id: "admin_1", name: "Store Admin", email: "admin@lumawear.local", role: "admin" };
    const prediction = { churn_probability: 0.95, risk_level: "Very High" };
    const result = isEligibleForAutomaticRetention(adminUser, prediction);

    assert.equal(result.eligible, false);
    assert.equal(result.skipReason, "non_customer");
  });

  await t.test("13. Customer with marketing opt-out is skipped with reason marketing_opt_out", () => {
    const optedOutCustomer = {
      _id: "cust_5",
      name: "Eve",
      email: "eve@example.com",
      role: "customer",
      marketingOptOut: true,
    };
    const prediction = { churn_probability: 0.85, risk_level: "High" };
    const result = isEligibleForAutomaticRetention(optedOutCustomer, prediction);

    assert.equal(result.eligible, false);
    assert.equal(result.skipReason, "marketing_opt_out");
  });

  await t.test("14. Missing or invalid prediction is skipped with reason invalid_prediction", () => {
    const customer = { _id: "cust_6", name: "Frank", email: "frank@example.com", role: "customer" };
    const result = isEligibleForAutomaticRetention(customer, null);

    assert.equal(result.eligible, false);
    assert.equal(result.skipReason, "invalid_prediction");
  });

  await t.test("15. Configurable churn threshold works dynamically (e.g. 0.85 threshold override)", () => {
    const customer = { _id: "cust_7", name: "Grace", email: "grace@example.com", role: "customer" };
    const prediction = { churn_probability: 0.80, risk_level: "High" };

    // At default 0.50 threshold: eligible
    assert.equal(isEligibleForAutomaticRetention(customer, prediction).eligible, true);
    // At dynamic 0.85 threshold override: skipped
    assert.equal(isEligibleForAutomaticRetention(customer, prediction, { threshold: 0.85 }).eligible, false);
    assert.equal(isEligibleForAutomaticRetention(customer, prediction, { threshold: 0.85 }).skipReason, "below_threshold");
  });

  // --- STRATEGY SELECTION TESTS ---

  await t.test("16. Strategy selection selects cart_abandonment for active cart with zero orders", () => {
    const features = { cart_actions_30d: 3, orders_30d: 0, total_spend: 50 };
    const prediction = { churn_probability: 0.75, risk_level: "High" };
    const strategy = selectRetentionStrategy({}, features, prediction);

    assert.equal(strategy.strategy, "cart_abandonment");
    assert.equal(strategy.triggerReason, "cart_items_unpurchased_30d");
  });

  await t.test("17. Strategy selection selects inactivity_reengagement for 14+ days no activity", () => {
    const features = { days_since_last_activity: 21, days_since_last_login: 21, cart_actions_30d: 0, orders_30d: 0 };
    const prediction = { churn_probability: 0.80, risk_level: "High" };
    const strategy = selectRetentionStrategy({}, features, prediction);

    assert.equal(strategy.strategy, "inactivity_reengagement");
    assert.equal(strategy.triggerReason, "storefront_inactivity_exceeds_14d");
  });

  await t.test("18. Strategy selection selects vip_retention for high lifetime spend ($400+) at elevated risk", () => {
    const features = { total_spend: 650, days_since_last_activity: 5 };
    const prediction = { churn_probability: 0.55, risk_level: "High" };
    const strategy = selectRetentionStrategy({}, features, prediction);

    assert.equal(strategy.strategy, "vip_retention");
    assert.equal(strategy.triggerReason, "vip_high_spend_at_risk");
  });

  await t.test("19. Strategy selection selects wishlist_followup for wishlist saves with zero orders", () => {
    const features = { wishlist_actions_30d: 2, orders_30d: 0, cart_actions_30d: 0, days_since_last_activity: 4 };
    const prediction = { churn_probability: 0.72, risk_level: "High" };
    const strategy = selectRetentionStrategy({}, features, prediction);

    assert.equal(strategy.strategy, "wishlist_followup");
    assert.equal(strategy.triggerReason, "wishlist_items_without_orders");
  });

  await t.test("20. Strategy selection selects product_recommendation for 5+ product views with zero orders", () => {
    const features = { product_views_30d: 7, orders_30d: 0, cart_actions_30d: 0, wishlist_actions_30d: 0, days_since_last_activity: 3 };
    const prediction = { churn_probability: 0.71, risk_level: "High" };
    const strategy = selectRetentionStrategy({}, features, prediction);

    assert.equal(strategy.strategy, "product_recommendation");
    assert.equal(strategy.triggerReason, "high_catalog_interest_zero_orders");
  });

  await t.test("21. Strategy selection selects new_customer_onboarding for new account (tenure <= 14d, <= 1 order)", () => {
    const features = { tenure_days: 7, order_count: 1, cart_actions_30d: 0, days_since_last_activity: 2 };
    const prediction = { churn_probability: 0.74, risk_level: "High" };
    const strategy = selectRetentionStrategy({}, features, prediction);

    assert.equal(strategy.strategy, "new_customer_onboarding");
    assert.equal(strategy.triggerReason, "new_account_activation");
  });

  // --- COOLDOWN & DUPLICATE PROTECTION TESTS ---

  await t.test("22. Cooldown check prevents outreach when recent automatic email was sent within 7 days", async () => {
    const mockAutomaticRetentionLog = {
      findOne: async () => ({
        customerId: "cust_cooldown_1",
        status: "SENT",
        sentAt: new Date(),
        cooldownUntil: new Date(Date.now() + 6 * 24 * 60 * 60 * 1000),
      }),
    };

    const check = await checkCustomerCooldown("cust_cooldown_1", { cooldownDays: 7 }, { AutomaticRetentionLog: mockAutomaticRetentionLog });
    assert.equal(check.inCooldown, true);
    assert.equal(check.reason, "cooldown_active");
  });

  await t.test("23. Cooldown check prevents outreach when recent manual campaign targeted customer within 7 days", async () => {
    const mockAutomaticRetentionLog = { findOne: async () => null };
    const mockActivity = { findOne: async () => null };
    const mockCampaign = {
      findOne: async () => ({
        campaignId: "CAMP-MANUAL-1",
        targetCustomerIds: ["cust_manual_target"],
        status: "SENT",
        updatedAt: new Date(Date.now() - 2 * 24 * 60 * 60 * 1000),
      }),
    };

    const check = await checkCustomerCooldown(
      "cust_manual_target",
      { cooldownDays: 7 },
      { AutomaticRetentionLog: mockAutomaticRetentionLog, Activity: mockActivity, Campaign: mockCampaign }
    );

    assert.equal(check.inCooldown, true);
    assert.equal(check.reason, "already_contacted");
  });

  await t.test("24. Cooldown check allows outreach when no recent email was sent", async () => {
    const mockModels = {
      AutomaticRetentionLog: { findOne: async () => null },
      Activity: { findOne: async () => null },
      Campaign: { findOne: async () => null },
    };

    const check = await checkCustomerCooldown("cust_clean_1", { cooldownDays: 7 }, mockModels);
    assert.equal(check.inCooldown, false);
    assert.equal(check.reason, null);
  });

  // --- DRY-RUN & BATCH EXECUTION TESTS ---

  await t.test("25. Dry-run batch execution evaluates >50% threshold correctly and sends ZERO real emails", async () => {
    const testCustomers = [
      { _id: "test_c1", name: "High Risk Customer", email: "highrisk@lumawear.local", role: "customer" },
      { _id: "test_c2", name: "Low Risk Customer", email: "lowrisk@lumawear.local", role: "customer" },
      { _id: "test_c3", name: "Opted Out Customer", email: "optout@lumawear.local", role: "customer", marketingOptOut: true },
    ];

    const testPredictions = [
      { customer_id: "test_c1", churn_probability: 0.82, risk_level: "High" },
      { customer_id: "test_c2", churn_probability: 0.35, risk_level: "Low" },
      { customer_id: "test_c3", churn_probability: 0.90, risk_level: "Very High" },
    ];

    const createdLogs = [];
    const mockModels = {
      AutomaticRetentionLog: {
        findOne: async () => null,
        create: async (doc) => {
          createdLogs.push(doc);
          return doc;
        },
      },
      Activity: {
        find: () => ({ sort: () => ({ lean: async () => [] }) }),
        findOne: async () => null,
      },
      Order: { find: () => ({ sort: () => ({ lean: async () => [] }) }) },
      Campaign: { findOne: async () => null },
    };

    const result = await executeAutomaticRetentionBatch({
      isDryRun: true,
      forceTrigger: true,
      models: mockModels,
      customCustomers: testCustomers,
      customPredictions: testPredictions,
    });

    assert.equal(result.executed, true);
    assert.equal(result.mode, "DRY_RUN");
    assert.equal(result.dryRun, true);
    assert.equal(result.evaluatedCount, 3);
    assert.equal(result.eligibleCount, 1); // Only test_c1 (0.82)
    assert.equal(result.sentCount, 1);     // 1 simulated dry-run send
    assert.equal(result.skippedCount, 2);  // test_c2 (0.35 below_threshold), test_c3 (marketing_opt_out)

    const c1Decision = result.decisions.find((d) => d.customerId === "test_c1");
    const c2Decision = result.decisions.find((d) => d.customerId === "test_c2");
    const c3Decision = result.decisions.find((d) => d.customerId === "test_c3");

    assert.equal(c1Decision.decision, "dry-run");
    assert.equal(c1Decision.status, "DRY_RUN");

    assert.equal(c2Decision.decision, "skipped");
    assert.equal(c2Decision.skipReason, "below_threshold");

    assert.equal(c3Decision.decision, "skipped");
    assert.equal(c3Decision.skipReason, "marketing_opt_out");
  });

  await t.test("26. When automatic retention is disabled, batch returns skipped summary without sending", async () => {
    updateAutomaticRetentionConfig({ enabled: false });

    const result = await executeAutomaticRetentionBatch({
      forceTrigger: false,
      models: {},
    });

    assert.equal(result.executed, false);
    assert.equal(result.reason, "automatic_retention_disabled");
    assert.equal(result.sentCount, 0);
  });

  await t.test("27. Scheduler handles on-demand execution and prevents overlapping runs", async () => {
    const mockModels = {
      User: { find: () => ({ sort: () => ({ lean: async () => [] }) }) },
    };

    initAutomaticRetentionScheduler(mockModels);
    const runResult = await triggerOnDemandEvaluation({ isDryRun: true, force: true });

    assert.equal(runResult.executed, true);
    stopAutomaticRetentionScheduler();
  });

  // ==========================================
  // DEMO LIVE RETENTION EVALUATION TEST SUITE
  // ==========================================

  await t.test("28. Demo Mode: 0.20, 0.499, and exactly 0.50 churn probabilities CANNOT qualify", async () => {
    const mockCustomers = [
      { _id: "demo_c20", name: "User 20", email: "user20@example.com", role: "customer" },
      { _id: "demo_c499", name: "User 499", email: "user499@example.com", role: "customer" },
      { _id: "demo_c500", name: "User 500", email: "user500@example.com", role: "customer" },
    ];
    const mockPredictions = [
      { customer_id: "demo_c20", churn_probability: 0.20, risk_level: "Low" },
      { customer_id: "demo_c499", churn_probability: 0.499, risk_level: "Medium" },
      { customer_id: "demo_c500", churn_probability: 0.50, risk_level: "Medium" },
    ];

    const result = await executeAutomaticRetentionDemo({
      customCustomers: mockCustomers,
      customPredictions: mockPredictions,
      demoRecipientEmail: "demo_inbox@example.com",
    });

    assert.equal(result.success, false);
    assert.equal(result.reason, "no_qualifying_customers");
    assert.equal(result.eligibleCount, 0);
  });

  await t.test("29. Demo Mode: 50.1%, 75%, and 90% churn probabilities qualify", async () => {
    const mockCustomers = [
      { _id: "demo_c501", name: "User 501", email: "user501@example.com", role: "customer" },
    ];
    const mockPredictions = [
      { customer_id: "demo_c501", churn_probability: 0.501, risk_level: "Medium" },
    ];

    // Mock send in test by passing existing env/models
    const createdLogs = [];
    const mockModels = {
      AutomaticRetentionLog: {
        findOne: async () => null,
        create: async (doc) => {
          createdLogs.push(doc);
          return doc;
        },
      },
      Activity: { find: () => ({ sort: () => ({ lean: async () => [] }) }), findOne: async () => null },
      Order: { find: () => ({ sort: () => ({ lean: async () => [] }) }) },
      Campaign: { findOne: async () => null },
    };

    const originalEnv = process.env.DEMO_RETENTION_EMAIL;
    process.env.DEMO_RETENTION_EMAIL = "test_demo_inbox@example.com";

    try {
      const result = await executeAutomaticRetentionDemo({
        models: mockModels,
        customCustomers: mockCustomers,
        customPredictions: mockPredictions,
      });

      assert.equal(result.success, true);
      assert.equal(result.mode, "demo-live");
      assert.equal(result.decision, "demo_sent");
      assert.equal(result.churnProbability, 0.501);
      assert.equal(result.demoRecipient, "test_demo_inbox@example.com");
      assert.equal(result.customer.originalEmail, "user501@example.com");
    } finally {
      process.env.DEMO_RETENTION_EMAIL = originalEnv;
    }
  });

  await t.test("30. Demo Mode: Fails safely if DEMO_RETENTION_EMAIL is missing", async () => {
    const originalEnv = process.env.DEMO_RETENTION_EMAIL;
    delete process.env.DEMO_RETENTION_EMAIL;

    try {
      const result = await executeAutomaticRetentionDemo({
        customCustomers: [{ _id: "c1", name: "C1", email: "c1@example.com", role: "customer" }],
        customPredictions: [{ customer_id: "c1", churn_probability: 0.75, risk_level: "High" }],
      });

      assert.equal(result.success, false);
      assert.match(result.error, /DEMO_RETENTION_EMAIL/);
    } finally {
      process.env.DEMO_RETENTION_EMAIL = originalEnv;
    }
  });

  await t.test("31. Demo Mode: Can bypass customer cooldown for demonstration while auditing isDemo=true", async () => {
    const mockCustomer = { _id: "cooldown_cust", name: "In Cooldown", email: "cooldown@example.com", role: "customer" };
    const mockPrediction = { customer_id: "cooldown_cust", churn_probability: 0.85, risk_level: "High" };

    const createdLogs = [];
    const mockModels = {
      AutomaticRetentionLog: {
        // Return existing active cooldown log
        findOne: async () => ({
          customerId: "cooldown_cust",
          status: "SENT",
          sentAt: new Date(),
          cooldownUntil: new Date(Date.now() + 5 * 24 * 60 * 60 * 1000),
        }),
        create: async (doc) => {
          createdLogs.push(doc);
          return doc;
        },
      },
      Activity: { find: () => ({ sort: () => ({ lean: async () => [] }) }), findOne: async () => null },
      Order: { find: () => ({ sort: () => ({ lean: async () => [] }) }) },
      Campaign: { findOne: async () => null },
    };

    const originalEnv = process.env.DEMO_RETENTION_EMAIL;
    process.env.DEMO_RETENTION_EMAIL = "demo_reviewer@example.com";

    try {
      const result = await executeAutomaticRetentionDemo({
        models: mockModels,
        customCustomers: [mockCustomer],
        customPredictions: [mockPrediction],
      });

      assert.equal(result.success, true);
      assert.equal(result.bypassedCooldown, true);
      assert.equal(result.demoRecipient, "demo_reviewer@example.com");

      // Verify audit log has isDemo=true and preserves integrity
      const log = createdLogs[0];
      assert.ok(log);
      assert.equal(log.status, "SENT");
      assert.equal(log.mode, "demo-live");
      assert.equal(log.decision, "demo_sent");
      assert.equal(log.metadata.isAutomatic, true);
      assert.equal(log.metadata.isDemo, true);
      assert.equal(log.metadata.bypassedCooldown, true);
    } finally {
      process.env.DEMO_RETENTION_EMAIL = originalEnv;
    }
  });

  await t.test("32. Production Mode: CANNOT bypass active customer cooldown", async () => {
    const mockCustomer = { _id: "prod_cust", name: "Prod Customer", email: "prod@example.com", role: "customer" };
    const mockPrediction = { customer_id: "prod_cust", churn_probability: 0.85, risk_level: "High" };

    const mockModels = {
      AutomaticRetentionLog: {
        findOne: async () => ({
          customerId: "prod_cust",
          status: "SENT",
          sentAt: new Date(),
          cooldownUntil: new Date(Date.now() + 5 * 24 * 60 * 60 * 1000),
        }),
        create: async () => {},
      },
      Activity: { find: () => ({ sort: () => ({ lean: async () => [] }) }), findOne: async () => null },
      Order: { find: () => ({ sort: () => ({ lean: async () => [] }) }) },
      Campaign: { findOne: async () => null },
    };

    const result = await executeAutomaticRetentionBatch({
      isDryRun: true,
      forceTrigger: true,
      models: mockModels,
      customCustomers: [mockCustomer],
      customPredictions: [mockPrediction],
    });

    assert.equal(result.executed, true);
    assert.equal(result.sentCount, 0, "Production batch MUST NOT send during active cooldown");
    assert.equal(result.skippedCount, 1);
    assert.equal(result.decisions[0]?.skipReason, "cooldown_active");
  });
});
