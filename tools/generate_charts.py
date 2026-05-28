"""
Generate all 7 chart PNGs from master_dataset.json.
All charts use the PE brand palette. Missing data renders as gray N/A bars.
Output: .tmp/charts/*.png
"""
import json
import os
from pathlib import Path

import click
import matplotlib
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

matplotlib.use("Agg")  # Non-interactive backend for headless rendering

# PE brand color palette
COLORS = {
    "target": "#1B3A6B",
    "comp1": "#4A90B8",
    "comp2": "#7DB5D0",
    "comp3": "#B0CFE0",
    "positive": "#16A34A",
    "negative": "#DC2626",
    "neutral": "#F59E0B",
    "na": "#E5E7EB",
    "red": "#DC2626",
    "yellow": "#F59E0B",
    "green": "#16A34A",
}
COMPANY_COLORS = [COLORS["target"], COLORS["comp1"], COLORS["comp2"], COLORS["comp3"]]

DPI = 150
FONT = "DejaVu Sans"


def _setup_style():
    plt.rcParams.update({
        "font.family": FONT,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.grid.axis": "x",
        "grid.alpha": 0.4,
        "grid.linewidth": 0.5,
        "figure.facecolor": "white",
        "axes.facecolor": "#FAFAFA",
    })


def _na_bar(ax, y, label="N/A"):
    ax.barh(y, 1, color=COLORS["na"], hatch="///", edgecolor="#9CA3AF", height=0.5)
    ax.text(0.5, y, label, ha="center", va="center", color="#6B7280", fontsize=9, style="italic")


def safe_plot(fn, *args, fallback_path: str, **kwargs) -> str:
    """Wrap chart function — on any failure write a placeholder PNG."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        print(f"[charts] {fn.__name__} failed ({e}) — writing placeholder")
        fig, ax = plt.subplots(figsize=(10, 4))
        ax.text(
            0.5, 0.5, f"Chart unavailable\n({type(e).__name__})",
            ha="center", va="center", transform=ax.transAxes,
            fontsize=14, color="#6B7280", style="italic",
        )
        ax.axis("off")
        fig.savefig(fallback_path, dpi=DPI, bbox_inches="tight")
        plt.close(fig)
        return fallback_path


def chart_headcount_comparison(companies: list[dict], output_dir: str) -> str:
    path = str(Path(output_dir) / "headcount_comparison.png")
    _setup_style()

    names = [c["company"].capitalize() for c in companies]
    headcounts = [c["metrics"].get("headcount") for c in companies]
    growths = [c["metrics"].get("yoy_growth_pct") for c in companies]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))
    fig.suptitle("Headcount & YoY Growth Comparison", fontsize=14, fontweight="bold", color="#1B3A6B", y=1.02)

    # Left: headcount bars
    y_pos = range(len(names))
    for i, (name, hc) in enumerate(zip(names, headcounts)):
        if hc:
            ax1.barh(i, hc, color=COMPANY_COLORS[i % 4], height=0.55)
            ax1.text(hc + hc * 0.01, i, f"{hc:,}", va="center", fontsize=9)
        else:
            _na_bar(ax1, i)
    ax1.set_yticks(list(y_pos))
    ax1.set_yticklabels(names)
    ax1.set_xlabel("Headcount")
    ax1.set_title("Current Headcount", fontsize=11, color="#374151")
    ax1.invert_yaxis()

    # Right: growth bars
    for i, (name, g) in enumerate(zip(names, growths)):
        if g is not None:
            color = COLORS["positive"] if g >= 0 else COLORS["negative"]
            ax2.barh(i, g, color=color, height=0.55)
            ax2.text(g + (0.3 if g >= 0 else -0.3), i, f"{g:+.1f}%", va="center", ha="left" if g >= 0 else "right", fontsize=9)
        else:
            _na_bar(ax2, i)
    ax2.set_yticks(list(y_pos))
    ax2.set_yticklabels(names)
    ax2.set_xlabel("YoY Growth (%)")
    ax2.set_title("YoY Headcount Growth", fontsize=11, color="#374151")
    ax2.axvline(0, color="#374151", linewidth=0.8)
    ax2.invert_yaxis()

    fig.tight_layout()
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[charts] Wrote {path}")
    return path


def chart_culture_radar(companies: list[dict], output_dir: str) -> str:
    path = str(Path(output_dir) / "culture_radar.png")
    _setup_style()

    categories = ["Culture", "Work-Life\nBalance", "Leadership", "Comp &\nBenefits", "Career\nOpps"]
    metric_keys = ["culture_rating", "work_life_rating", "leadership_rating", "comp_benefits_rating", "career_opps_rating"]
    N = len(categories)
    angles = np.linspace(0, 2 * np.pi, N, endpoint=False).tolist()
    angles += angles[:1]

    fig, ax = plt.subplots(figsize=(8, 8), subplot_kw=dict(polar=True))
    ax.set_facecolor("#FAFAFA")

    for i, co in enumerate(companies):
        m = co["metrics"]
        values = [m.get(k) or 0 for k in metric_keys]
        values += values[:1]
        label = co["company"].capitalize() + (" (TARGET)" if co.get("is_target") else "")
        lw = 2.5 if co.get("is_target") else 1.5
        ax.plot(angles, values, "o-", color=COMPANY_COLORS[i % 4], linewidth=lw, label=label)
        ax.fill(angles, values, color=COMPANY_COLORS[i % 4], alpha=0.08)

    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(categories, fontsize=10)
    ax.set_ylim(0, 5)
    ax.set_yticks([1, 2, 3, 4, 5])
    ax.set_yticklabels(["1", "2", "3", "4", "5"], fontsize=8, color="#9CA3AF")
    ax.set_title("Culture & Engagement Radar\n(Glassdoor Sub-Scores)", fontsize=13, fontweight="bold", color="#1B3A6B", pad=20)
    ax.legend(loc="upper right", bbox_to_anchor=(1.35, 1.15), fontsize=9)
    ax.grid(color="#D1D5DB", linestyle="--", linewidth=0.5)

    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[charts] Wrote {path}")
    return path


def chart_hiring_velocity(companies: list[dict], output_dir: str) -> str:
    path = str(Path(output_dir) / "hiring_velocity.png")
    _setup_style()

    all_depts = set()
    for co in companies:
        all_depts.update((co["metrics"].get("open_jobs_by_dept") or {}).keys())
    depts = sorted(all_depts - {"Other"}) + (["Other"] if "Other" in all_depts else [])

    if not depts:
        fig, ax = plt.subplots(figsize=(12, 5))
        ax.text(0.5, 0.5, "No hiring data available", ha="center", va="center", transform=ax.transAxes, fontsize=13, color="#6B7280")
        ax.axis("off")
        fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        return path

    dept_palette = plt.cm.Set3(np.linspace(0, 1, len(depts)))
    fig, ax = plt.subplots(figsize=(14, 6))
    fig.suptitle("Open Roles by Department", fontsize=14, fontweight="bold", color="#1B3A6B")

    x = np.arange(len(companies))
    width = 0.65
    bottoms = np.zeros(len(companies))

    for j, dept in enumerate(depts):
        vals = [
            (co["metrics"].get("open_jobs_by_dept") or {}).get(dept, 0)
            for co in companies
        ]
        ax.bar(x, vals, width, bottom=bottoms, label=dept, color=dept_palette[j])
        bottoms += np.array(vals)

    ax.set_xticks(x)
    ax.set_xticklabels([c["company"].capitalize() + ("\n(TARGET)" if c.get("is_target") else "") for c in companies])
    ax.set_ylabel("Open Roles")
    ax.legend(loc="upper right", fontsize=8, ncol=2)
    ax.grid(axis="y", alpha=0.4)

    fig.tight_layout()
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[charts] Wrote {path}")
    return path


def chart_ratings_heatmap(companies: list[dict], output_dir: str) -> str:
    path = str(Path(output_dir) / "ratings_heatmap.png")

    metrics = [
        ("Overall", "overall_rating"),
        ("Culture", "culture_rating"),
        ("Work-Life", "work_life_rating"),
        ("Leadership", "leadership_rating"),
        ("Comp & Benefits", "comp_benefits_rating"),
        ("Career Opps", "career_opps_rating"),
    ]
    labels, keys = zip(*metrics)
    company_names = [c["company"].capitalize() for c in companies]

    data = np.full((len(company_names), len(labels)), np.nan)
    for i, co in enumerate(companies):
        for j, key in enumerate(keys):
            v = co["metrics"].get(key)
            if v is not None:
                data[i, j] = float(v)

    fig, ax = plt.subplots(figsize=(11, max(4, len(company_names) * 1.2)))
    im = ax.imshow(data, cmap="RdYlGn", vmin=1, vmax=5, aspect="auto")

    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=30, ha="right", fontsize=10)
    ax.set_yticks(range(len(company_names)))
    ax.set_yticklabels(
        [n + (" ★" if companies[i].get("is_target") else "") for i, n in enumerate(company_names)],
        fontsize=10,
    )

    for i in range(len(company_names)):
        for j in range(len(labels)):
            val = data[i, j]
            txt = f"{val:.1f}" if not np.isnan(val) else "N/A"
            color = "white" if (not np.isnan(val) and (val < 2.5 or val > 4.2)) else "#1F2937"
            ax.text(j, i, txt, ha="center", va="center", fontsize=11, fontweight="bold", color=color)

    plt.colorbar(im, ax=ax, label="Score (1–5)", shrink=0.8)
    ax.set_title("Glassdoor Ratings Heatmap", fontsize=13, fontweight="bold", color="#1B3A6B", pad=15)

    fig.tight_layout()
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[charts] Wrote {path}")
    return path


def chart_leadership_tenure(companies: list[dict], target: str, output_dir: str) -> str:
    path = str(Path(output_dir) / "leadership_tenure.png")

    target_data = next((c for c in companies if c["company"] == target), None)
    leaders = (target_data["metrics"].get("leadership") or []) if target_data else []

    if not leaders:
        fig, ax = plt.subplots(figsize=(10, 4))
        ax.text(0.5, 0.5, "Leadership data not available\n(LinkedIn session cookie required)", ha="center", va="center", transform=ax.transAxes, fontsize=12, color="#6B7280")
        ax.axis("off")
        ax.set_title(f"{target.capitalize()} — C-Suite Leadership", fontsize=13, fontweight="bold", color="#1B3A6B")
        fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        return path

    import datetime as dt
    current_year = dt.datetime.now().year
    leaders_with_tenure = [l for l in leaders if l.get("tenure_start_year")]
    leaders_no_tenure = [l for l in leaders if not l.get("tenure_start_year")]

    fig, ax = plt.subplots(figsize=(12, max(4, len(leaders) * 0.6 + 2)))

    y_pos = 0
    for leader in leaders_with_tenure[:12]:
        start = int(leader["tenure_start_year"])
        duration = current_year - start
        bar_color = COLORS["target"] if y_pos == 0 else COLORS["comp1"]
        ax.barh(y_pos, duration, left=start, color=bar_color, height=0.6, alpha=0.85)
        ax.text(current_year + 0.2, y_pos, f"{leader['name']} — {leader['title']}", va="center", fontsize=9)
        y_pos += 1

    for leader in leaders_no_tenure[:5]:
        ax.text(current_year / 2, y_pos, f"{leader.get('name', 'Unknown')} — {leader.get('title', '')} (tenure N/A)", va="center", fontsize=9, color="#6B7280")
        y_pos += 1

    ax.set_xlabel("Year")
    ax.set_xlim(2005, current_year + 12)
    ax.set_yticks([])
    ax.set_title(f"{target.capitalize()} — C-Suite Tenure Timeline", fontsize=13, fontweight="bold", color="#1B3A6B")
    ax.grid(axis="x", alpha=0.3)
    ax.axvline(current_year, color="#DC2626", linewidth=1.2, linestyle="--", label="Today")
    ax.legend(fontsize=9)

    fig.tight_layout()
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[charts] Wrote {path}")
    return path


def chart_news_sentiment(companies: list[dict], output_dir: str) -> str:
    path = str(Path(output_dir) / "news_sentiment.png")
    _setup_style()

    names = [c["company"].capitalize() for c in companies]
    positives = []
    neutrals = []
    negatives = []

    for co in companies:
        nd = co["raw_data"].get("news") or {}
        sb = nd.get("sentiment_breakdown") or {}
        total = nd.get("article_count") or 1
        positives.append((sb.get("positive") or {}).get("pct") or 0)
        neutrals.append((sb.get("neutral") or {}).get("pct") or 0)
        negatives.append((sb.get("negative") or {}).get("pct") or 0)

    x = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(12, 5))

    ax.barh(x, positives, color=COLORS["positive"], label="Positive", height=0.55)
    ax.barh(x, neutrals, left=positives, color=COLORS["neutral"], label="Neutral", height=0.55)
    ax.barh(
        x, negatives,
        left=[p + n for p, n in zip(positives, neutrals)],
        color=COLORS["negative"], label="Negative", height=0.55,
    )

    ax.set_yticks(x)
    ax.set_yticklabels([n + ("\n(TARGET)" if companies[i].get("is_target") else "") for i, n in enumerate(names)])
    ax.set_xlabel("% of News Articles (Last 90 Days)")
    ax.set_title("News Sentiment Breakdown", fontsize=13, fontweight="bold", color="#1B3A6B")
    ax.legend(loc="lower right", fontsize=9)
    ax.invert_yaxis()

    fig.tight_layout()
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[charts] Wrote {path}")
    return path


def chart_scorecard(companies: list[dict], output_dir: str) -> str:
    path = str(Path(output_dir) / "scorecard.png")

    score_metrics = [
        ("Overall Glassdoor", "overall_rating"),
        ("CEO Approval %", "ceo_approval_pct"),
        ("YoY Headcount Growth", "yoy_growth_pct"),
        ("Hiring Ratio %", "hiring_ratio_pct"),
        ("Culture Score", "culture_rating"),
        ("Work-Life Balance", "work_life_rating"),
        ("Negative News %", "negative_news_pct"),
        ("Female Leadership % (est.)", "female_leadership_pct"),
    ]

    score_color_map = {"red": "#FEE2E2", "yellow": "#FEF3C7", "green": "#DCFCE7", None: "#F3F4F6"}
    score_text_color = {"red": "#991B1B", "yellow": "#92400E", "green": "#166534", None: "#6B7280"}

    col_labels = ["Metric"] + [
        c["company"].capitalize() + ("\n★ TARGET" if c.get("is_target") else "")
        for c in companies
    ]
    rows = []
    cell_colors = []

    for metric_label, metric_key in score_metrics:
        row = [metric_label]
        colors = [("#F9FAFB", "#1F2937")]
        for co in companies:
            val = co["metrics"].get(metric_key)
            score = co["scores"].get(metric_key)
            val_str = f"{val:.1f}" if isinstance(val, float) else (str(val) if val is not None else "N/A")
            if metric_key == "ceo_approval_pct" and val:
                val_str = f"{val:.0f}%"
            elif metric_key in ("yoy_growth_pct", "hiring_ratio_pct", "negative_news_pct", "female_leadership_pct") and val:
                val_str = f"{val:.1f}%"
            row.append(val_str)
            colors.append((score_color_map[score], score_text_color[score]))
        rows.append(row)
        cell_colors.append(colors)

    fig, ax = plt.subplots(figsize=(14, len(score_metrics) * 0.75 + 1.5))
    ax.axis("off")

    tbl = ax.table(
        cellText=rows,
        colLabels=col_labels,
        loc="center",
        cellLoc="center",
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(9.5)
    tbl.scale(1, 1.6)

    for (row, col), cell in tbl.get_celld().items():
        if row == 0:
            cell.set_facecolor("#1B3A6B")
            cell.set_text_props(color="white", fontweight="bold")
        elif col == 0:
            cell.set_facecolor("#F9FAFB")
            cell.set_text_props(ha="left", color="#1F2937")
            cell._loc = "left"
        else:
            data_row = row - 1
            data_col = col - 1
            if data_row < len(cell_colors) and data_col < len(cell_colors[data_row]):
                bg, fg = cell_colors[data_row][data_col]
                cell.set_facecolor(bg)
                cell.set_text_props(color=fg, fontweight="bold")
        cell.set_edgecolor("#E5E7EB")

    ax.set_title(
        "Competitive Scorecard — People & Culture Benchmarks",
        fontsize=13, fontweight="bold", color="#1B3A6B", pad=20, y=0.98,
    )

    legend_patches = [
        mpatches.Patch(color=score_color_map["green"], label="Green (Strong)"),
        mpatches.Patch(color=score_color_map["yellow"], label="Yellow (Monitor)"),
        mpatches.Patch(color=score_color_map["red"], label="Red (Risk)"),
        mpatches.Patch(color=score_color_map[None], label="N/A"),
    ]
    ax.legend(handles=legend_patches, loc="lower right", fontsize=8, frameon=True)

    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[charts] Wrote {path}")
    return path


def generate_all(dataset: dict, output_dir: str) -> dict[str, str]:
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    companies = dataset["companies"]
    target = dataset["target"]

    chart_paths = {}

    chart_paths["headcount"] = safe_plot(
        chart_headcount_comparison, companies, output_dir,
        fallback_path=str(Path(output_dir) / "headcount_comparison.png"),
    )
    chart_paths["radar"] = safe_plot(
        chart_culture_radar, companies, output_dir,
        fallback_path=str(Path(output_dir) / "culture_radar.png"),
    )
    chart_paths["hiring"] = safe_plot(
        chart_hiring_velocity, companies, output_dir,
        fallback_path=str(Path(output_dir) / "hiring_velocity.png"),
    )
    chart_paths["heatmap"] = safe_plot(
        chart_ratings_heatmap, companies, output_dir,
        fallback_path=str(Path(output_dir) / "ratings_heatmap.png"),
    )
    chart_paths["tenure"] = safe_plot(
        chart_leadership_tenure, companies, target, output_dir,
        fallback_path=str(Path(output_dir) / "leadership_tenure.png"),
    )
    chart_paths["news"] = safe_plot(
        chart_news_sentiment, companies, output_dir,
        fallback_path=str(Path(output_dir) / "news_sentiment.png"),
    )
    chart_paths["scorecard"] = safe_plot(
        chart_scorecard, companies, output_dir,
        fallback_path=str(Path(output_dir) / "scorecard.png"),
    )

    # Save chart index for PDF builder
    index_path = Path(output_dir) / "chart_index.json"
    with open(index_path, "w") as f:
        json.dump(chart_paths, f, indent=2)
    print(f"[charts] Wrote chart index: {index_path}")
    return chart_paths


@click.command()
@click.option("--data", required=True, help="Path to master_dataset.json")
@click.option("--output-dir", default=".tmp/charts", show_default=True)
def main(data: str, output_dir: str):
    with open(data, encoding="utf-8") as f:
        dataset = json.load(f)
    generate_all(dataset, output_dir)


if __name__ == "__main__":
    main()
