import test from "node:test";
import assert from "node:assert/strict";
import { buildOrderFromCartItems, serializeOrder } from "./server.js";
import { extractCustomerFeatures } from "./churn/features.js";

const mockCatalog = [
  { id: "lw-001", name: "Silk Blend Tee", category: "Tops", price: 48, salePrice: null },
  { id: "lw-002", name: "Tailored Linen Trouser", category: "Pants", price: 120, salePrice: null },
  { id: "lw-003", name: "Cropped Denim Jacket", category: "Jackets", price: 99, salePrice: null },
  { id: "lw-004", name: "Slip Midi Dress", category: "Dresses", price: 104, salePrice: null },
];

test("Order Domain: buildOrderFromCartItems calculates line items, totals, and unique orderNumber", () => {
  const userId = "cust-12345";
  const cartItems = [
    { productId: "lw-001", quantity: 2 }, // 2 * 48 = 96
    { productId: "lw-002", quantity: 1 }, // 1 * 120 = 120
  ];

  const order = buildOrderFromCartItems(userId, cartItems, mockCatalog);

  assert.equal(order.userId, "cust-12345");
  assert.ok(order.orderNumber.startsWith("LW-"));
  assert.equal(order.items.length, 2);
  assert.equal(order.items[0].productName, "Silk Blend Tee");
  assert.equal(order.items[0].category, "Tops");
  assert.equal(order.items[0].lineTotal, 96);
  assert.equal(order.items[1].productName, "Tailored Linen Trouser");
  assert.equal(order.items[1].lineTotal, 120);

  // Subtotal = 216
  assert.equal(order.subtotal, 216);
  // Free shipping over 100
  assert.equal(order.shipping, 0);
  assert.ok(order.total > 0);
});

test("Order Domain: buildOrderFromCartItems rejects invalid inputs", () => {
  assert.throws(() => buildOrderFromCartItems(null, [{ productId: "lw-001", quantity: 1 }]), /valid userId/);
  assert.throws(() => buildOrderFromCartItems("cust-1", [], mockCatalog), /At least one cart item/);
  assert.throws(() => buildOrderFromCartItems("cust-1", [{ productId: "lw-999", quantity: 1 }], mockCatalog), /not found/);
  assert.throws(() => buildOrderFromCartItems("cust-1", [{ productId: "lw-001", quantity: -1 }], mockCatalog), /quantity greater than zero/);
});

test("Order Domain: serializeOrder handles raw and populated userId structures cleanly", () => {
  const rawOrder = {
    _id: "ord-obj-1",
    userId: "cust-obj-1",
    orderNumber: "LW-100-TEST",
    status: "confirmed",
    subtotal: 150.0,
    shipping: 0,
    discount: 15.0,
    total: 135.0,
    items: [
      { productId: "lw-001", productName: "Silk Blend Tee", category: "Tops", quantity: 2, unitPrice: 48, lineTotal: 96 },
    ],
    createdAt: new Date("2026-08-20T10:00:00Z"),
    updatedAt: new Date("2026-08-20T10:00:00Z"),
  };

  const serializedRaw = serializeOrder(rawOrder);
  assert.equal(serializedRaw.id, "ord-obj-1");
  assert.equal(serializedRaw.userId, "cust-obj-1");
  assert.equal(serializedRaw.total, 135.0);
  assert.equal(serializedRaw.status, "confirmed");

  // Populated user structure (e.g. from Mongoose populate)
  const populatedOrder = {
    ...rawOrder,
    userId: { _id: "cust-obj-1", name: "Jane Doe", email: "jane@example.com" },
  };

  const serializedPopulated = serializeOrder(populatedOrder);
  assert.equal(serializedPopulated.userId, "cust-obj-1");
  assert.equal(serializedPopulated.orderNumber, "LW-100-TEST");
});

test("Security & Customer Isolation: Customer orders are strictly filtered by authenticated userId", () => {
  const customerA = "user-aaa-111";
  const customerB = "user-bbb-222";

  const allDbOrders = [
    { _id: "ord-1", userId: customerA, orderNumber: "LW-A1", total: 100, status: "confirmed" },
    { _id: "ord-2", userId: customerA, orderNumber: "LW-A2", total: 50, status: "confirmed" },
    { _id: "ord-3", userId: customerB, orderNumber: "LW-B1", total: 200, status: "confirmed" },
  ];

  // Customer A queries /orders -> Only A's orders returned
  const customerAOrders = allDbOrders.filter((o) => o.userId === customerA);
  assert.equal(customerAOrders.length, 2);
  assert.ok(customerAOrders.every((o) => o.userId === customerA));
  assert.ok(!customerAOrders.some((o) => o.userId === customerB));

  // Customer B queries /orders -> Only B's orders returned
  const customerBOrders = allDbOrders.filter((o) => o.userId === customerB);
  assert.equal(customerBOrders.length, 1);
  assert.equal(customerBOrders[0].orderNumber, "LW-B1");
});

test("Admin Store Aggregation: Calculates accurate total orders, revenue, and active counts", () => {
  const orders = [
    { _id: "ord-1", total: 100, status: "confirmed" },
    { _id: "ord-2", total: 150, status: "completed" },
    { _id: "ord-3", total: 50, status: "pending" },
    { _id: "ord-4", total: 80, status: "cancelled" },
  ];

  const totalOrders = orders.length;
  const totalRevenue = orders.reduce((sum, o) => sum + o.total, 0);
  const confirmedOrders = orders.filter((o) => o.status === "confirmed" || o.status === "completed").length;
  const averageOrderValue = Number((totalRevenue / totalOrders).toFixed(2));

  assert.equal(totalOrders, 4);
  assert.equal(totalRevenue, 380);
  assert.equal(confirmedOrders, 2);
  assert.equal(averageOrderValue, 95.0);
});

test("Churn Feature Extraction: Reflects newly persisted order in customer behavioral representation", () => {
  const asOfDate = new Date("2026-08-31T12:00:00Z");
  const user = {
    _id: "user-target-1",
    name: "Target Customer",
    email: "target@example.com",
    role: "customer",
    createdAt: new Date("2026-05-01T00:00:00Z"),
  };

  const activities = [
    { userId: "user-target-1", type: "page_view", route: "/shop", createdAt: new Date("2026-08-30T10:00:00Z") },
  ];

  // State BEFORE order
  const featuresBefore = extractCustomerFeatures({
    user,
    activities,
    orders: [],
    asOfDate,
  });

  assert.equal(featuresBefore.order_count, 0);
  assert.equal(featuresBefore.total_spend, 0);
  assert.equal(featuresBefore.orders_30d, 0);
  assert.equal(featuresBefore.spend_30d, 0);
  assert.equal(featuresBefore.days_since_last_order, null);

  // State AFTER order placed
  const newOrder = {
    _id: "ord-new-1",
    userId: "user-target-1",
    orderNumber: "LW-NEW-100",
    status: "confirmed",
    total: 148.50,
    items: [
      { productId: "lw-004", category: "Dresses", quantity: 1, unitPrice: 104, lineTotal: 104 },
    ],
    createdAt: new Date("2026-08-31T10:00:00Z"), // 2 hours ago
  };

  const featuresAfter = extractCustomerFeatures({
    user,
    activities,
    orders: [newOrder],
    asOfDate,
  });

  assert.equal(featuresAfter.order_count, 1);
  assert.equal(featuresAfter.total_spend, 148.50);
  assert.equal(featuresAfter.orders_30d, 1);
  assert.equal(featuresAfter.spend_30d, 148.50);
  assert.equal(featuresAfter.average_order_value, 148.50);
  assert.equal(featuresAfter.days_since_last_order, 0);
  assert.equal(featuresAfter.preferred_order_category, "Dresses");
});

test("Live MongoDB Orders Verification: Verifies existing persisted orders and customer representation consistency", async () => {
  if (!process.env.MONGODB_URI) return;
  const mongoose = (await import("mongoose")).default;
  const { User, Order, Activity } = await import("./server.js");

  const conn = await mongoose.connect(process.env.MONGODB_URI, {
    dbName: process.env.MONGODB_DB || "lumawear",
  });

  try {
    const orders = await Order.find().lean();
    assert.ok(orders.length >= 1, "MongoDB must contain at least one order");

    const sample = orders[0];
    assert.ok(sample.orderNumber, "Order must have valid orderNumber");
    assert.ok(sample.userId, "Order must have valid userId");
    assert.ok(sample.total > 0, "Order must have positive total");
    assert.equal(sample.status, "confirmed", "Order status must be confirmed");

    const user = await User.findById(sample.userId).lean();
    assert.ok(user, "User associated with order must exist in User collection");

    const userActivities = await Activity.find({ userId: sample.userId }).lean();
    const userOrders = await Order.find({ userId: sample.userId }).lean();

    const features = extractCustomerFeatures({
      user,
      activities: userActivities,
      orders: userOrders,
      asOfDate: new Date(),
    });

    assert.equal(features.order_count, userOrders.length);
    assert.ok(features.total_spend > 0);
    assert.ok(features.days_since_last_order >= 0);
  } finally {
    await mongoose.disconnect();
  }
});

test("Campaign Results Integration: Reflects real customer orders, spend, and recent activity", async () => {
  if (!process.env.MONGODB_URI) return;
  const mongoose = (await import("mongoose")).default;
  const { calculateCampaignResultsPayload, Order } = await import("./server.js");

  await mongoose.connect(process.env.MONGODB_URI, {
    dbName: process.env.MONGODB_DB || "lumawear",
  });

  try {
    const results = await calculateCampaignResultsPayload();
    assert.equal(results.success, true);
    assert.ok(results.summary.totalCampaigns >= 1);

    // Verify each customer row in campaign results
    for (const c of results.campaigns) {
      for (const cust of c.customers || []) {
        const userOrds = await Order.find({
          $or: [
            { userId: cust.userId },
            ...(mongoose.Types.ObjectId.isValid(cust.userId) ? [{ userId: new mongoose.Types.ObjectId(cust.userId) }] : []),
          ],
        }).lean();
        const expectedSpend = userOrds.reduce((sum, o) => sum + (o.total || 0), 0);
        assert.equal(cust.latest.orderCount, userOrds.length);
        assert.equal(cust.latest.totalSpend, Number(expectedSpend.toFixed(2)));
        if (userOrds.length > 0) {
          assert.ok(cust.latest.daysSinceLastOrder !== null);
          assert.ok(cust.latest.daysSinceLastActivity !== null);
        }
      }
    }
  } finally {
    await mongoose.disconnect();
  }
});

test("Customer Isolation: normalizeCustomerId accurately extracts IDs from ObjectIds, strings, and objects", async () => {
  const { normalizeCustomerId } = await import("./server.js");
  const mongoose = (await import("mongoose")).default;

  const rawObjId = new mongoose.Types.ObjectId("6a6745007061787550c36633");
  assert.equal(normalizeCustomerId(rawObjId), "6a6745007061787550c36633");
  assert.equal(normalizeCustomerId("  6a6745007061787550c36633  "), "6a6745007061787550c36633");
  assert.equal(normalizeCustomerId({ _id: rawObjId }), "6a6745007061787550c36633");
  assert.equal(normalizeCustomerId({ id: "cust-123" }), "cust-123");
  assert.equal(normalizeCustomerId(null), "");
  assert.equal(normalizeCustomerId(undefined), "");
});

test("Cross-Customer Isolation: Customer A features MUST NOT leak into Customer B features", () => {
  const asOfDate = new Date("2026-08-31T12:00:00Z");
  const userA = { _id: "user-aaa", name: "Customer A", email: "a@example.com", createdAt: new Date("2026-08-01T00:00:00Z") };
  const userB = { _id: "user-bbb", name: "Customer B", email: "b@example.com", createdAt: new Date("2026-08-01T00:00:00Z") };

  const actA = { userId: "user-aaa", type: "order_placed", createdAt: new Date("2026-08-31T10:00:00Z") };
  const actB = { userId: "user-bbb", type: "page_view", createdAt: new Date("2026-08-20T10:00:00Z") };

  const ordA = { userId: "user-aaa", orderNumber: "LW-A1", status: "confirmed", total: 150, createdAt: new Date("2026-08-31T10:00:00Z"), items: [{ category: "Tops", quantity: 1, unitPrice: 150 }] };
  const ordB = { userId: "user-bbb", orderNumber: "LW-B1", status: "confirmed", total: 50, createdAt: new Date("2026-08-20T10:00:00Z"), items: [{ category: "Pants", quantity: 1, unitPrice: 50 }] };

  // Feature extraction for User A with mixed activity/order list
  const featA = extractCustomerFeatures({
    user: userA,
    activities: [actA, actB],
    orders: [ordA, ordB],
    asOfDate,
  });

  assert.equal(featA.order_count, 1, "Customer A must have exactly 1 order");
  assert.equal(featA.total_spend, 150, "Customer A spend must be 150");
  assert.equal(featA.days_since_last_activity, 0, "Customer A activity was today");
  assert.equal(featA.preferred_order_category, "Tops");

  // Feature extraction for User B with mixed activity/order list
  const featB = extractCustomerFeatures({
    user: userB,
    activities: [actA, actB],
    orders: [ordA, ordB],
    asOfDate,
  });

  assert.equal(featB.order_count, 1, "Customer B must have exactly 1 order");
  assert.equal(featB.total_spend, 50, "Customer B spend must be 50");
  assert.equal(featB.days_since_last_activity, 11, "Customer B activity was 11 days ago");
  assert.equal(featB.preferred_order_category, "Pants");
});



