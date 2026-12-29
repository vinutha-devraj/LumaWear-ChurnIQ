# Production Deployment & Data Source Forensic Audit

**Date:** September 22, 2026  
**Auditor:** Antigravity Agentic Systems  
**Status:** Comprehensive Audit Complete — Root Cause Verified with Live Telemetry & Code Decompilation  

---

## Executive Summary

A forensic audit of the live deployed LumaWear system was executed across:
1. The **Vercel frontend production bundle** (`https://luma-wear-ecommerce-seven.vercel.app`).
2. The **Render production backend** (`https://lumawear-ecommerce-1.onrender.com`).
3. The **MongoDB Atlas production cluster** (`cluster0.1bbyxtd.mongodb.net`), databases `lumawear` and `test`.
4. The **local development environment** (`localhost:4000`, `mongodb://127.0.0.1:27017/lumawear`).

### The Core Findings

* **Finding 1: The deployed Vercel frontend is running legacy code that never persisted orders.**  
  Inspection of the deployed JavaScript bundle (`index-NoavHH5i.js`) proves that the checkout completion function (`placeOrder`) was programmed only to dispatch a telemetry event (`POST /api/activity` with `type: "order_placed"`) and redirect to `/order-confirmation`. **It never called any order creation endpoint.**
* **Finding 2: The deployed Render backend lacks order and churn endpoints.**  
  Probing `https://lumawear-ecommerce-1.onrender.com` proves `/api/orders` and `/api/churn/*` return **404 Not Found**. The deployed backend is an older build created before the Order persistence domain and ChurnIQ services were implemented.
* **Finding 3: Customer 360 does not exist on the deployed Vercel frontend.**  
  The deployed frontend on Vercel contains only a legacy 2-column Admin dashboard (`/admin/users` and `/admin/activity`). Customer 360, Churn Predictions, Retention Campaigns, and Model Health are present **only in the local codebase**.
* **Finding 4: Real production customers have checkout activities but 0 Order documents in MongoDB.**  
  Customers who registered and ordered through the live website (e.g. `shirishamp.05@gmail.com`, `thanushreekp22@gmail.com`, `shivrajshivu892003@gmail.com`) have `order_placed` entries in the `activities` collection, but **zero records in the `orders` collection**.

---

## 1. Vercel Deployment Inspection

| Property | Value / Status |
| :--- | :--- |
| **Production Domain** | `https://luma-wear-ecommerce-seven.vercel.app` |
| **Project Identifier** | `luma-wear-ecommerce-seven` |
| **Originating Commit Author** | `Shreyas M E <mrshreyu7@gmail.com>` (Commit `e14c2ab`) |
| **Connected Backend URL (in bundle)** | `https://lumawear-ecommerce-1.onrender.com/api` |
| **Bundled Asset** | `/assets/index-NoavHH5i.js` (Vite production bundle) |
| **Environment Variables Detected** | `VITE_API_BASE_URL` (baked into bundle as `https://lumawear-ecommerce-1.onrender.com/api`) |
| **CLI / Browser Automation Status** | Browser automation encountered Playwright driver installation constraints on host; Vercel CLI is currently logged out. All deployment metadata was extracted directly from live HTTP responses and decompiled bundle assets. |

---

## 2. Deployed Frontend Request Trace

```
[Customer Browser]
       │
       ▼
[Vercel Frontend: https://luma-wear-ecommerce-seven.vercel.app]
       │  (Calls API_BASE_URL: https://lumawear-ecommerce-1.onrender.com/api)
       ▼
[Render Backend: https://lumawear-ecommerce-1.onrender.com]
       │  (Connected to Atlas URI: cluster0.1bbyxtd.mongodb.net)
       ▼
[MongoDB Atlas: Database 'lumawear']
       ├── users (16 documents)
       ├── activities (8,156 documents)
       ├── orders (7 documents — generated via test scripts/local pipeline)
       ├── campaigns (26 documents)
       └── automaticretentionlogs (94 documents)
```

### Decompiled Frontend Route Table (from `index-NoavHH5i.js`):
* `/` (Home)
* `/shop` & `/shop/:productId`
* `/cart`
* `/checkout` (Legacy checkout that calls `logActivity` only)
* `/order-confirmation`
* `/account` (User profile)
* `/admin` (Legacy Admin Dashboard: only renders Users table and Recent Activity table)
* `/sign-in`, `/sign-up`, `/forgot-password`

> **Note:** The deployed frontend has **no routes or components** for Customer 360, Churn Risk Analysis, Retention Campaigns, Results Dashboard, or Model Health.

---

## 3. Deployed Backend Inspection

* **Hosting Platform:** Render (`https://lumawear-ecommerce-1.onrender.com`)
* **Service Status:** Active (`200 OK` on `/api/health`)
* **Reported Service Name:** `lumawear-backend`
* **Reported Environment:** `development`
* **Live Endpoint Verification:**
  * `GET /api/health` $\rightarrow$ `200 OK` (`{"ok":true,"service":"lumawear-backend","environment":"development"}`)
  * `GET /api/config` $\rightarrow$ `200 OK` (`{"storeName":"LumaWear","currency":"USD","shippingThreshold":75}`)
  * `POST /api/auth/login` $\rightarrow$ `401 Unauthorized` (Valid auth route; verifies user in Atlas)
  * `GET /api/admin/users` $\rightarrow$ `401 Unauthorized` (Protected route exists)
  * `GET /api/admin/activity` $\rightarrow$ `401 Unauthorized` (Protected route exists)
  * `POST /api/orders` $\rightarrow$ **`404 Not Found`** (Route does NOT exist on deployed backend)
  * `GET /api/churn/customer-360/:userId` $\rightarrow$ **`404 Not Found`** (Route does NOT exist on deployed backend)
  * `GET /api/churn/portfolio-summary` $\rightarrow$ **`404 Not Found`** (Route does NOT exist on deployed backend)

---

## 4. Environment Comparison: Local vs. Production

| Metric / Resource | Local Environment | Production (MongoDB Atlas) |
| :--- | :--- | :--- |
| **Frontend URL** | `http://localhost:5173` | `https://luma-wear-ecommerce-seven.vercel.app` |
| **Backend URL** | `http://localhost:4000` | `https://lumawear-ecommerce-1.onrender.com` |
| **MongoDB Cluster** | Local `127.0.0.1:27017` | Atlas `cluster0.1bbyxtd.mongodb.net` |
| **Database Name** | `lumawear` | `lumawear` |
| **Total Users** | 5 (2 admins, 3 customers) | 16 (1 admin, 15 customers) |
| **Total Orders** | 4 | 7 |
| **Total Activities** | 341 | 8,156 |
| **Campaigns** | 4 | 26 |
| **Customer 360 Support** | Fully Implemented & Tested | Missing on Render backend & Vercel frontend |
| **Order Persistence (`/api/orders`)** | Implemented in `server.js` | Missing on Render backend |

---

## 5. Forensic Customer Trace (Real Deployed Customers)

### Customer 1: `vinutha vinu` (`shivin1418@gmail.com`)
* **User ID:** `ObjectId('6a9540afce38a848b60b06d9')`
* **Created At:** `2026-08-31T08:52:00.036Z`
* **Orders in Atlas:** **2 Orders**
  * `LW-1788166453529-4B37` | Total: $76.00 | Status: `confirmed` | Created: `2026-08-31T08:54:13.540Z`
  * `LW-1788170317704-CQMS` | Total: $195.00 | Status: `confirmed` | Created: `2026-08-31T09:58:37.714Z`
  * **Cumulative Spend:** $271.00
  * **User ID Match:** `User._id.equals(Order.userId)` is **TRUE** (strict `ObjectId` equality).
* **Activities in Atlas:** **25 Activities**
  * `order_placed`: 2 (contains embedded `orderId` matching the Order documents above)
  * `cart_clear`: 2
  * `cart_add`: 3
  * `page_view`: 14
  * `auth_login`: 1, `auth_register`: 1
* **Customer 360 Metric Resolution (tested with local engine against Atlas):**
  * `orderCount`: 2
  * `totalSpend`: $271.00
  * `averageOrderValue`: $135.50
  * `orders`: 2 items displayed in ledger

---

### Customer 2: `Shirisha M P` (`shirishamp.05@gmail.com`)
* **User ID:** `ObjectId('6a736302d8ce3b5f49942eb9')`
* **Created At:** `2026-08-05T16:21:22.542Z`
* **Orders in Atlas:** **0 Orders** (`[]`)
* **Activities in Atlas:** **34 Activities**
  * `order_placed`: 1
    * `createdAt`: `2026-08-05T16:22:44.494Z`
    * `metadata`: `{"orderNumber": "LW-36749", "subtotal": 387, "shipping": 0, "discount": 31, "total": 356}`
    * `userAgent`: Android Chrome mobile
    * **No `orderId` in metadata!**
  * `cart_clear`: 1
  * `page_view`: 30 (including `/checkout` and `/order-confirmation`)
* **Why Customer 360 Shows 0:**
  * No `Order` document exists in the `orders` collection for this customer.
  * The activity reflects a successful frontend checkout flow on the deployed site, but because the deployed frontend only dispatched `logActivity` and never called `POST /api/orders`, **the order was never inserted into the `orders` collection**.

---

### Customer 3: `Thanushree K P` (`thanushreekp22@gmail.com`)
* **User ID:** `ObjectId('6a7365b6d8ce3b5f49942f34')`
* **Created At:** `2026-08-05T16:32:54.637Z`
* **Orders in Atlas:** **0 Orders**
* **Activities in Atlas:** **38 Activities**
  * `order_placed`: 2 (`LW-79671` for $152, `LW-30121` for $104)
  * **No `orderId` in metadata; 0 Order documents in `orders` collection.**

---

## 6. Activity vs. Order: The Missing Link

In the deployed bundle (`index-NoavHH5i.js`), the order completion logic is:

```javascript
// Decompiled from deployed production bundle (index-NoavHH5i.js):
p = () => {
  validateStep() && (
    logActivity({
      type: "order_placed",
      route: "/checkout",
      metadata: { orderNumber: randomLW, subtotal: r, shipping: l, discount: s, total: o }
    }),
    clearCart(),
    navigate("/order-confirmation", { state: { orderNumber: randomLW, email: form.email } })
  )
};
```

Notice that:
1. `logActivity` sends an HTTP `POST /api/activity`.
2. The activity is stored in the `activities` collection.
3. **No HTTP call is ever made to create an Order document.**
4. The deployed Render backend doesn't even have a `POST /api/orders` route to receive orders.

Contrast this with the **current local codebase** in [CheckoutPage.jsx](file:///c:/Users/vinus/OneDrive/Desktop/Majorproject/LumaWear-Ecommerce/frontend/src/pages/CheckoutPage.jsx#L80-L98):

```javascript
// Current local codebase (fully implemented):
const data = await api("/orders", {
  method: "POST",
  body: JSON.stringify({
    items: cartItems.map(({ productId, quantity }) => ({ productId, quantity })),
    email: form.email,
    name: `${form.firstName} ${form.lastName}`.trim(),
  }),
});
```

And in [server.js](file:///c:/Users/vinus/OneDrive/Desktop/Majorproject/LumaWear-Ecommerce/backend/src/server.js#L675-L695):
1. Calculates verified item pricing against catalog.
2. `Order.create(...)` $\rightarrow$ Persists into MongoDB `orders` collection.
3. `recordOrderPlacedActivity(order, req)` $\rightarrow$ Stores activity with `metadata.orderId = order._id`.

---

## 7. Customer 360 Verification in Production

When Customer 360 is evaluated against the real Atlas `lumawear` database:

| Customer | In Atlas `users`? | In Atlas `activities`? | In Atlas `orders`? | Customer 360 Display |
| :--- | :--- | :--- | :--- | :--- |
| `shivin1418@gmail.com` | Yes | Yes (25) | **Yes (2 orders, $271)** | **Orders: 2, Spend: $271, AOV: $135.50** |
| `shirishamp.05@gmail.com`| Yes | Yes (34) | **No (0 orders)** | Orders: 0, Spend: $0, AOV: $0 |
| `thanushreekp22@gmail.com`| Yes | Yes (38) | **No (0 orders)** | Orders: 0, Spend: $0, AOV: $0 |
| `shivrajshivu892003@gmail.com`| Yes | Yes (1744)| **No (0 orders)** | Orders: 0, Spend: $0, AOV: $0 |
| `naikkeerthi611@gmail.com`| Yes | Yes (1918)| **No (0 orders)** | Orders: 0, Spend: $0, AOV: $0 |
| `shreyasme16@gmail.com` | Yes | Yes (33) | **Yes (2 orders, $271)** | **Orders: 2, Spend: $271, AOV: $135.50** |
| `vaishnavics458@gmail.com`| Yes | Yes (21) | **Yes (1 order, $313.72)**| **Orders: 1, Spend: $313.72** |
| `mrvinayvini@gmail.com` | Yes | Yes (12) | **Yes (1 order, $76)** | **Orders: 1, Spend: $76** |
| `1bi23is112@bit-bangalore.edu.in`| Yes | Yes (28) | **Yes (1 order, $112)** | **Orders: 1, Spend: $112** |

### Where Data is Lost
For customers showing `Order Count = 0`: **the data was never written to the `orders` collection in the first place** due to the legacy checkout code on Vercel. The Customer 360 backend is not dropping the data; the `orders` collection in Atlas literally contains 0 order documents for those specific users.

---

## 8. Root Cause Analysis

### Primary Root Cause: Dual Deployment Desynchronization
1. **Frontend Desynchronization (Vercel):**  
   The deployed Vercel storefront is running a pre-churn build from August 2026. This build:
   - Does not have the `POST /api/orders` checkout flow (only logs an activity).
   - Does not contain the Customer 360 modal, Churn Analysis modal, or Retention Center.
   - Points its `API_BASE_URL` to an old Render backend (`https://lumawear-ecommerce-1.onrender.com/api`).
2. **Backend Desynchronization (Render):**  
   The deployed backend on Render:
   - Has no `/api/orders` route (returns 404).
   - Has no `/api/churn/*` routes (returns 404).
   - Cannot run XGBoost inference because the Python FastAPI service is not deployed on Render.
3. **Database State:**  
   The production database (`cluster0.1bbyxtd.mongodb.net/lumawear`) is intact and contains all 16 real user accounts and 8,156 real activities. However, because the deployed frontend never called an order persistence route, the transactions of customers like `shirishamp.05` exist only as telemetry strings (`order_placed`) and never became structured `Order` documents.

---

## 9. Proposed Safe Fix & Action Plan

### Step 1: Recover Historical Orders from Activity Telemetry (Zero Data Loss)
For customers whose checkouts occurred via the deployed site, their `order_placed` activity entries in Atlas contain full transactional payloads:
- `orderNumber` (e.g. `LW-36749`)
- `subtotal`
- `shipping`
- `discount`
- `total`
- `createdAt` timestamp
- `userId`

A deterministic, idempotent backfill script can create matching `Order` documents with status `"confirmed"` in the Atlas `orders` collection for each unpersisted `order_placed` activity. This restores full historical purchasing integrity without inventing or hardcoding data.

### Step 2: Update Vercel Frontend Deployment
Deploy the current `LumaWear-Ecommerce/frontend` codebase to Vercel so that:
- The checkout page uses `api("/orders", { method: "POST", ... })`.
- The Admin dashboard includes Customer 360, Churn Predictions, and Retention Campaigns.
- Environment variable `VITE_API_BASE_URL` points to the active, feature-complete backend.

### Step 3: Deploy Feature-Complete Backend & Churn Engine
The backend currently running on Render (`lumawear-ecommerce-1`) must be updated with the latest `server.js` (including `/api/orders` and `/api/churn/*`), and connected to the FastAPI ChurnIQ engine (or hosted where both services run).

---

## 10. ML Protection Confirmation
* `active_model.txt`: Preserved (`2b2147fd4057`)
* `schema.json`: Preserved
* 21-feature contract: Preserved intact
* XGBoost model & SHAP explainers: Unaltered
* Demo Mode & Automatic Retention Cooldowns: Protected
