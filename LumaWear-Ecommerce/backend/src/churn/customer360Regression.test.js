/**
 * churn/customer360Regression.test.js
 * Comprehensive regression test suite for Customer 360 data flow and metric consistency.
 */

import test from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import jwt from "jsonwebtoken";
import mongoose from "mongoose";

process.env.NODE_ENV = "test";
const { app, User, Order, Activity } = await import("../server.js");

const JWT_ACCESS_SECRET = process.env.JWT_ACCESS_SECRET || process.env.JWT_SECRET || "change-this-development-secret";

let server;
let baseUrl;
let adminUser;
let adminToken;

const createdUserIds = [];
const createdOrderIds = [];
const createdActivityIds = [];

function makeToken(user) {
  return jwt.sign({ sub: user._id.toString(), role: user.role, type: "access" }, JWT_ACCESS_SECRET, { expiresIn: "1h" });
}

test.before(async () => {
  if (mongoose.connection.readyState === 0) {
    await mongoose.connect(process.env.MONGODB_URI || "mongodb://127.0.0.1:27017/lumawear", {
      dbName: process.env.MONGODB_DB || "lumawear",
      serverSelectionTimeoutMS: 5000,
    });
  }

  adminUser = await User.findOne({ role: "admin" });
  if (!adminUser) {
    adminUser = await User.create({
      name: "Regression Admin",
      email: `admin-c360reg-${Date.now()}@lumawear.local`,
      salt: "salt",
      passwordHash: "hash",
      role: "admin",
    });
    createdUserIds.push(adminUser._id);
  }
  adminToken = makeToken(adminUser);

  await new Promise((resolve) => {
    server = http.createServer(app);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      baseUrl = `http://127.0.0.1:${port}`;
      resolve();
    });
  });
});

test.after(async () => {
  if (createdOrderIds.length > 0) {
    await Order.deleteMany({ _id: { $in: createdOrderIds } });
  }
  if (createdActivityIds.length > 0) {
    await Activity.deleteMany({ _id: { $in: createdActivityIds } });
  }
  if (createdUserIds.length > 0) {
    await User.deleteMany({ _id: { $in: createdUserIds } });
  }

  if (server) {
    await new Promise((resolve) => server.close(resolve));
  }
  if (mongoose.connection.readyState !== 0) {
    await mongoose.disconnect();
  }
});

test("Regression Case A: Customer with no orders has Order Count = 0, Lifetime Spend = $0, AOV = $0", async () => {
  const customerZero = await User.create({
    name: "Zero Orders Customer",
    email: `zero-orders-${Date.now()}@example.com`,
    salt: "salt",
    passwordHash: "hash",
    role: "customer",
  });
  createdUserIds.push(customerZero._id);

  const res = await fetch(`${baseUrl}/api/churn/customer-360/${customerZero._id}`, {
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  assert.equal(res.status, 200);
  const data = await res.json();

  assert.equal(data.success, true);
  assert.equal(data.businessMetrics.orderCount, 0);
  assert.equal(data.businessMetrics.totalSpend, 0);
  assert.equal(data.businessMetrics.averageOrderValue, 0);
  assert.equal(data.orders.length, 0);
});

test("Regression Case B: Customer with one order has Order Count = 1, Lifetime Spend = total, AOV = total", async () => {
  const customerOne = await User.create({
    name: "Single Order Customer",
    email: `single-order-${Date.now()}@example.com`,
    salt: "salt",
    passwordHash: "hash",
    role: "customer",
  });
  createdUserIds.push(customerOne._id);

  const order1 = await Order.create({
    userId: customerOne._id,
    orderNumber: `LW-REG-ONE-${Date.now()}`,
    items: [{ productId: "lw-001", productName: "Silk Blend Tee", category: "Tops", quantity: 1, unitPrice: 120, lineTotal: 120 }],
    subtotal: 120,
    shipping: 0,
    discount: 0,
    total: 120,
    status: "confirmed",
  });
  createdOrderIds.push(order1._id);

  const res = await fetch(`${baseUrl}/api/churn/customer-360/${customerOne._id}`, {
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  assert.equal(res.status, 200);
  const data = await res.json();

  assert.equal(data.success, true);
  assert.equal(data.businessMetrics.orderCount, 1);
  assert.equal(data.businessMetrics.totalSpend, 120);
  assert.equal(data.businessMetrics.averageOrderValue, 120);
  assert.equal(data.orders.length, 1);
  assert.equal(data.orders[0].orderNumber, order1.orderNumber);
  assert.equal(data.orders[0].total, 120);
});

test("Regression Case C: Customer with multiple orders has Order Count = N, Lifetime Spend = sum, AOV = sum / N", async () => {
  const customerMulti = await User.create({
    name: "Multi Order Customer",
    email: `multi-order-${Date.now()}@example.com`,
    salt: "salt",
    passwordHash: "hash",
    role: "customer",
  });
  createdUserIds.push(customerMulti._id);

  const orderA = await Order.create({
    userId: customerMulti._id,
    orderNumber: `LW-REG-MULTI-A-${Date.now()}`,
    items: [{ productId: "lw-001", productName: "Silk Blend Tee", category: "Tops", quantity: 2, unitPrice: 50, lineTotal: 100 }],
    subtotal: 100,
    shipping: 0,
    discount: 0,
    total: 100,
    status: "confirmed",
  });
  const orderB = await Order.create({
    userId: customerMulti._id,
    orderNumber: `LW-REG-MULTI-B-${Date.now()}`,
    items: [{ productId: "lw-002", productName: "Tailored Linen Trouser", category: "Pants", quantity: 1, unitPrice: 200, lineTotal: 200 }],
    subtotal: 200,
    shipping: 0,
    discount: 0,
    total: 200,
    status: "confirmed",
  });
  createdOrderIds.push(orderA._id, orderB._id);

  const res = await fetch(`${baseUrl}/api/churn/customer-360/${customerMulti._id}`, {
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  assert.equal(res.status, 200);
  const data = await res.json();

  assert.equal(data.success, true);
  assert.equal(data.businessMetrics.orderCount, 2);
  assert.equal(data.businessMetrics.totalSpend, 300);
  assert.equal(data.businessMetrics.averageOrderValue, 150);
  assert.equal(data.orders.length, 2);
});

test("Regression Case D: Customer with activities but NO orders shows activities and 0 purchase metrics", async () => {
  const customerActiveNoOrders = await User.create({
    name: "Active Browsing Customer",
    email: `browsing-only-${Date.now()}@example.com`,
    salt: "salt",
    passwordHash: "hash",
    role: "customer",
  });
  createdUserIds.push(customerActiveNoOrders._id);

  const act1 = await Activity.create({
    userId: customerActiveNoOrders._id,
    type: "page_view",
    route: "/shop",
    metadata: { title: "Shop" },
  });
  const act2 = await Activity.create({
    userId: customerActiveNoOrders._id,
    type: "product_viewed",
    route: "/shop/lw-001",
    metadata: { productId: "lw-001" },
  });
  createdActivityIds.push(act1._id, act2._id);

  const res = await fetch(`${baseUrl}/api/churn/customer-360/${customerActiveNoOrders._id}`, {
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  assert.equal(res.status, 200);
  const data = await res.json();

  assert.equal(data.success, true);
  assert.equal(data.businessMetrics.orderCount, 0);
  assert.equal(data.businessMetrics.totalSpend, 0);
  assert.equal(data.businessMetrics.averageOrderValue, 0);
  assert.equal(data.orders.length, 0);
  assert.equal(data.activities.length, 2);
});

test("Regression Case E: Customer A and Customer B orders and spending never mix", async () => {
  const custA = await User.create({
    name: "Customer Alpha",
    email: `cust-alpha-${Date.now()}@example.com`,
    salt: "salt",
    passwordHash: "hash",
    role: "customer",
  });
  const custB = await User.create({
    name: "Customer Beta",
    email: `cust-beta-${Date.now()}@example.com`,
    salt: "salt",
    passwordHash: "hash",
    role: "customer",
  });
  createdUserIds.push(custA._id, custB._id);

  const orderAlpha = await Order.create({
    userId: custA._id,
    orderNumber: `LW-REG-ALPHA-${Date.now()}`,
    items: [{ productId: "lw-001", productName: "Item Alpha", category: "Tops", quantity: 1, unitPrice: 500, lineTotal: 500 }],
    subtotal: 500,
    shipping: 0,
    discount: 0,
    total: 500,
    status: "confirmed",
  });
  const orderBeta = await Order.create({
    userId: custB._id,
    orderNumber: `LW-REG-BETA-${Date.now()}`,
    items: [{ productId: "lw-002", productName: "Item Beta", category: "Pants", quantity: 1, unitPrice: 75, lineTotal: 75 }],
    subtotal: 75,
    shipping: 0,
    discount: 0,
    total: 75,
    status: "confirmed",
  });
  createdOrderIds.push(orderAlpha._id, orderBeta._id);

  const resA = await fetch(`${baseUrl}/api/churn/customer-360/${custA._id}`, {
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  const dataA = await resA.json();
  assert.equal(dataA.businessMetrics.orderCount, 1);
  assert.equal(dataA.businessMetrics.totalSpend, 500);
  assert.equal(dataA.orders[0].orderNumber, orderAlpha.orderNumber);

  const resB = await fetch(`${baseUrl}/api/churn/customer-360/${custB._id}`, {
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  const dataB = await resB.json();
  assert.equal(dataB.businessMetrics.orderCount, 1);
  assert.equal(dataB.businessMetrics.totalSpend, 75);
  assert.equal(dataB.orders[0].orderNumber, orderBeta.orderNumber);
});

test("Regression Case F: Authenticated checkout associates order with User._id and reflects in Customer 360", async () => {
  const checkoutCust = await User.create({
    name: "Live Checkout Customer",
    email: `live-checkout-${Date.now()}@example.com`,
    salt: "salt",
    passwordHash: "hash",
    role: "customer",
  });
  createdUserIds.push(checkoutCust._id);
  const custToken = makeToken(checkoutCust);

  // 1. Authenticated customer places order via POST /api/orders
  const checkoutRes = await fetch(`${baseUrl}/api/orders`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${custToken}`,
    },
    body: JSON.stringify({
      items: [{ productId: "lw-001", quantity: 2 }],
      email: checkoutCust.email,
      name: checkoutCust.name,
    }),
  });

  assert.equal(checkoutRes.status, 201);
  const checkoutData = await checkoutRes.json();
  assert.ok(checkoutData.order);
  assert.ok(checkoutData.order.orderNumber);
  createdOrderIds.push(checkoutData.order.id);

  // Verify in MongoDB directly that order.userId === checkoutCust._id
  const dbOrder = await Order.findById(checkoutData.order.id);
  assert.ok(dbOrder);
  assert.equal(dbOrder.userId.toString(), checkoutCust._id.toString());
  assert.ok(dbOrder.total > 0);

  // 2. Customer 360 immediately retrieves this real order
  const c360Res = await fetch(`${baseUrl}/api/churn/customer-360/${checkoutCust._id}`, {
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  assert.equal(c360Res.status, 200);
  const c360Data = await c360Res.json();

  assert.equal(c360Data.success, true);
  assert.equal(c360Data.businessMetrics.orderCount, 1);
  assert.equal(c360Data.businessMetrics.totalSpend, dbOrder.total);
  assert.equal(c360Data.businessMetrics.averageOrderValue, dbOrder.total);
  assert.equal(c360Data.orders.length, 1);
  assert.equal(c360Data.orders[0].orderNumber, dbOrder.orderNumber);
});
