import re
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

# --------------------------------------------------------
# 1. Load raw benchmark text
# --------------------------------------------------------
with open("AllocationResult.txt", "r", encoding="utf-8") as f:
    text = f.read()

# --------------------------------------------------------
# 2. Regex parser (safe for incomplete blocks)
# --------------------------------------------------------
pattern = re.compile(
    r"\[(?P<label>Before|After[^\]]*):\s*(?P<check>[^\]]+)\]\s*"
    r"Allocated:\s*(?P<allocated>\d+)\s*bytes\s*"
    r"Freed:\s*(?P<freed>\d+)\s*bytes\s*"
    r"Net usage:\s*(?P<net>\d+)\s*bytes\s*"
    r"Avg time:\s*(?P<time>\d+)\s*μs",
    re.MULTILINE
)

records = []
for m in pattern.finditer(text):
    label = m.group("label").strip()
    records.append({
        "check": m.group("check").strip(),
        "variant": label,
        "kind": "After" if label.startswith("After") else "Before",
        "allocated": int(m.group("allocated")),
        "freed": int(m.group("freed")),
        "net": int(m.group("net")),
        "time_us": int(m.group("time")),
    })

df = pd.DataFrame(records)

# --------------------------------------------------------
# 3. Compute BEFORE/AFTER deltas
# --------------------------------------------------------
before = df[df["kind"] == "Before"].set_index("check")
rows = []

for _, row in df[df["kind"] == "After"].iterrows():
    check = row["check"]
    if check not in before.index:
        continue  # skip unmatched AFTER
    b = before.loc[check]

    rows.append({
        "check": check,
        "variant": row["variant"],
        "before_alloc": b["allocated"],
        "after_alloc": row["allocated"],
        "delta_alloc": row["allocated"] - b["allocated"],
        "before_time": b["time_us"],
        "after_time": row["time_us"],
        "delta_time": row["time_us"] - b["time_us"],
        "before_net": b["net"],
        "after_net": row["net"],
        "delta_net": row["net"] - b["net"],
    })

df_delta = pd.DataFrame(rows)

# --------------------------------------------------------
# 4. Scatter-plot calculations
# --------------------------------------------------------

# ΔMemory (%) = (after - before) / before * 100
df_delta["delta_alloc_pct"] = df_delta["delta_alloc"] / df_delta["before_alloc"].replace(0, pd.NA) * 100
df_delta["delta_alloc_pct"] = df_delta["delta_alloc_pct"].fillna(0)

# Keep ΔTime in microseconds (µs)
df_delta["delta_time_us"] = df_delta["delta_time"]

# Extract module name (bugprone, performance, abseil, etc.)
df_delta["module"] = df_delta["check"].str.split("-").str[0]


# --------------------------------------------------------
# 5. Create scatter plot with shaded memory-improvement zone
# --------------------------------------------------------
plt.figure(figsize=(12, 8))

sns.scatterplot(
    data=df_delta,
    x="delta_alloc_pct",
    y="delta_time_us",
    hue="module",
    s=120,
    alpha=0.9
)

# Zero reference lines
plt.axhline(0, color="black", linestyle="--", linewidth=1)
plt.axvline(0, color="black", linestyle="--", linewidth=1)

# Shade memory improvement zone (<0%)
ax = plt.gca()
xmin, xmax = ax.get_xlim()
ymin, ymax = ax.get_ylim()

plt.fill_betweenx(
    [ymin, ymax],
    xmin, 0,
    color="lightgrey",
    alpha=0.25,
    zorder=0
)

# Log scale for microseconds
plt.yscale("symlog", linthresh=1)   # 1 µs threshold works well

# Labels
plt.xlabel("Relative Change in Memory Usage (ΔMemory %)", fontsize=14)
plt.ylabel("Relative Change in Execution Time (ΔTime in µs, symlog scale)", fontsize=14)

plt.grid(True, linestyle="--", alpha=0.3)
plt.tight_layout()
plt.show()

# --------------------------------------------------------
# 6. Save table with ΔMemory (%) and ΔTime (µs)

df_delta["delta_memory_pct"] = df_delta["delta_alloc"] / df_delta["before_alloc"].replace(0, pd.NA) * 100
df_delta["delta_memory_pct"] = df_delta["delta_memory_pct"].fillna(0)

# Keep ΔTime in microseconds (µs)
df_delta["delta_time_us"] = df_delta["delta_time"]

# Create the table with exactly the required columns
table = df_delta[["check", "delta_memory_pct", "delta_time_us"]]

# Save to CSV
table.to_csv("memory_time_delta_table.csv", index=False)

print("Saved: memory_time_delta_table.csv")
print(table.head())


