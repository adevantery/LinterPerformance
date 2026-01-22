import pandas as pd
import matplotlib.pyplot as plt
import mplcursors

# -----------------------
# Load data
# -----------------------
CSV_FILE = "file_level_summary.csv"
df = pd.read_csv(CSV_FILE)

# Ensure numeric types
df["LOC"] = pd.to_numeric(df["LOC"], errors="coerce")
df["dependency_count"] = pd.to_numeric(df["dependency_count"], errors="coerce")
df["unique_check_count"] = pd.to_numeric(df["unique_check_count"], errors="coerce")

# -----------------------
# Filters
# -----------------------
df = df[df["unique_check_count"] >= 2]
df = df[df["dependency_count"] > 0]

# -----------------------
# Color mapping
# -----------------------
repos = df["repository_group"].unique()
cmap = plt.get_cmap("tab20")

color_map = {
    repo: cmap(i % cmap.N)
    for i, repo in enumerate(repos)
}
colors = df["repository_group"].map(color_map)

# -----------------------
# Bubble sizes (STRONG contrast)
# -----------------------
# 1 check  -> very small
# 2 checks -> clearly visible
# 4+       -> dominant
bubble_sizes = (df["unique_check_count"] ** 3) * 5

# -----------------------
# Plot
# -----------------------
plt.figure(figsize=(10, 6))

plt.scatter(
    df["LOC"],
    df["dependency_count"],
    s=bubble_sizes,
    color=colors,
    alpha=0.65,
    edgecolors="black",
    linewidths=0.4
)

cursor = mplcursors.cursor(hover=True)

@cursor.connect("add")
def on_add(sel):
    index = sel.index
    sel.annotation.set_text(
        df.iloc[index]["file_path"]
    )


# Log scales
plt.xscale("log")
plt.yscale("log")

# -----------------------
# Legend
# -----------------------
handles = [
    plt.Line2D(
        [], [],
        marker="o",
        linestyle="",
        markersize=8,
        markerfacecolor=color_map[repo],
        markeredgecolor="black",
        label=repo
    )
    for repo in repos
]

plt.legend(handles=handles, title="Repository", loc="upper left")

# -----------------------
# Labels & title
# -----------------------
plt.xlabel("Lines of Code (log scale)")
plt.ylabel("Number of Dependencies (log scale)")
plt.title(
    "File-Level Relationship Between Size, Dependencies,\n"
    "and Memory-Impactful Checks"
)

plt.grid(True, linestyle="--", alpha=0.4)
plt.tight_layout()
plt.show()
