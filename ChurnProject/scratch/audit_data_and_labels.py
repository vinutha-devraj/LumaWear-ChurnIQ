import pandas as pd
import numpy as np

df = pd.read_csv("data/lumawear_churn_dataset.csv")

print("=== 1. DATASET SHAPE AND COLUMN INVENTORY ===")
print(f"Total Rows: {len(df):,}")
print(f"Total Columns: {len(df.columns)}")
print(f"Columns: {df.columns.tolist()}")

print("\n=== 2. TARGET (CHURN) AUDIT ===")
churn_counts = df['churn'].value_counts(dropna=False)
churn_props = df['churn'].value_counts(dropna=False, normalize=True)
print("Target value counts:")
for val, count in churn_counts.items():
    print(f"  churn = {val}: {count:,} ({churn_props[val]*100:.2f}%)")

print("\n=== 3. MISSING VALUES AND DATA TYPES ===")
null_counts = df.isnull().sum()
null_cols = null_counts[null_counts > 0]
if len(null_cols) == 0:
    print("  Zero missing values across all 24 columns in the dataset.")
else:
    print(null_cols)

print("\n=== 4. DUPLICATES AUDIT ===")
dup_rows = df.duplicated().sum()
dup_user_date = df.duplicated(subset=['user_id', 'as_of_date']).sum()
dup_features = df.duplicated(subset=[c for c in df.columns if c not in ['user_id', 'as_of_date']]).sum()
print(f"  Exact row duplicates: {dup_rows}")
print(f"  (user_id, as_of_date) pair duplicates: {dup_user_date}")
print(f"  Feature-vector duplicates across different users/dates: {dup_features}")

print("\n=== 5. CUSTOMER COHORT AND SNAPSHOT AUDIT ===")
n_users = df['user_id'].nunique()
print(f"  Unique customers (user_id): {n_users:,}")
rows_per_user = df.groupby('user_id').size()
print(f"  Rows per customer: min={rows_per_user.min()}, median={rows_per_user.median():.0f}, max={rows_per_user.max()}, mean={rows_per_user.mean():.2f}")

print("\n=== 6. CHURN DYNAMICS ACROSS SNAPSHOTS ===")
churn_per_user = df.groupby('user_id')['churn'].agg(
    n_snapshots='count',
    min_churn='min',
    max_churn='max',
    churn_sum='sum',
    churn_mean='mean'
)
always_active = (churn_per_user['max_churn'] == 0).sum()
always_churned = (churn_per_user['min_churn'] == 1).sum()
intermittent = ((churn_per_user['min_churn'] == 0) & (churn_per_user['max_churn'] == 1)).sum()
print(f"  Customers always non-churned (churn=0 across all snapshots): {always_active} ({always_active/n_users*100:.1f}%)")
print(f"  Customers always churned (churn=1 across all snapshots):     {always_churned} ({always_churned/n_users*100:.1f}%)")
print(f"  Customers with transitioning churn status across snapshots: {intermittent} ({intermittent/n_users*100:.1f}%)")

print("\n=== 7. REPRESENTATION OF ZERO-ORDER CUSTOMERS ===")
zero_order_count = (df['order_count'] == 0).sum()
min_order_count = df['order_count'].min()
print(f"  Rows with order_count == 0 in training CSV: {zero_order_count}")
print(f"  Minimum order_count in dataset: {min_order_count}")

print("\n=== 8. SUSPICIOUS PROXIES AND COLLINEARITY ===")
# Check exact or near-exact correlations
num_cols = df.select_dtypes(include=[np.number]).columns.drop('churn')
corr = df[num_cols].corr()
for i in range(len(num_cols)):
    for j in range(i+1, len(num_cols)):
        c1, c2 = num_cols[i], num_cols[j]
        r = corr.loc[c1, c2]
        if abs(r) >= 0.95:
            print(f"  Near-perfect collinearity: {c1:28} & {c2:28} -> r = {r:.4f}")

print("\n=== 9. TEMPORAL BOUNDS AND TIMING SANITY ===")
# Check if days_since_last_login or days_since_last_order exceed tenure_days
login_exceeds_tenure = (df['days_since_last_login'] > df['tenure_days']).sum()
order_exceeds_tenure = (df['days_since_last_order'] > df['tenure_days']).sum()
activity_exceeds_tenure = (df['days_since_last_activity'] > df['tenure_days']).sum()
orders30d_exceeds_total = (df['orders_30d'] > df['order_count']).sum()
spend30d_exceeds_total = (df['spend_30d'] > df['total_spend']).sum()
print(f"  Rows where days_since_last_login > tenure_days: {login_exceeds_tenure}")
print(f"  Rows where days_since_last_order > tenure_days: {order_exceeds_tenure}")
print(f"  Rows where days_since_last_activity > tenure_days: {activity_exceeds_tenure}")
print(f"  Rows where orders_30d > order_count: {orders30d_exceeds_total}")
print(f"  Rows where spend_30d > total_spend: {spend30d_exceeds_total}")
