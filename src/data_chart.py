"""The enrollment line chart, shared by the Data page and the digest. Code only: matplotlib, no model.

One line per state on ONE axis, a legend, the value written on each line's last point, and a different
(hollow) marker for preliminary reports. Blank or non-numeric cells are left out of the line, never drawn as zero.
Colors are the first four slots of a categorical palette checked for color-blind separation; a state keeps its
color for as long as it stays in the same position of the selection.
"""
import io

from src.data_query import FIXED_NOTE, period_label, shown

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]   # fixed order, never cycled: at most four states
INK, MUTED, GRID = "#191919", "#666666", "#ececec"
MAX_STATES = len(SERIES)


def series(result: dict) -> dict:
    """{state: [rows with a numeric value, in month order]} in the order the states were asked for."""
    out = {}
    for r in result["rows"]:
        out.setdefault(r["state"], [])
        if r["value"] is not None:
            out[r["state"]].append(r)
    return out


def end_labels(result: dict) -> list:
    """The text written at each line's last point (a test checks every number here is a cell in the file)."""
    return [f"{rows[-1]['state']} {shown(rows[-1])}" for rows in series(result).values() if rows]


def line_chart(result: dict, title: str = None, width: float = 10.5, height: float = 4.8) -> bytes:
    """PNG of the chart for one query result."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    data = series(result)
    if len(data) > MAX_STATES:
        raise ValueError(f"The chart shows at most {MAX_STATES} states.")
    months = sorted({r["period"] for r in result["rows"]})
    pos = {m: i for i, m in enumerate(months)}
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10.5})
    fig, ax = plt.subplots(figsize=(width, height))
    any_prelim = False
    for i, (state, rows) in enumerate(data.items()):
        color = SERIES[i]
        if not rows:
            continue
        xs, ys = [pos[r["period"]] for r in rows], [r["value"] for r in rows]
        if result["report"] == "both":   # two reports per month: markers only, so no line zig-zags between them
            ax.plot([], [], color=color, linewidth=2)
        else:
            ax.plot(xs, ys, color=color, linewidth=2, zorder=2)
        for r in rows:
            prelim = r["status"] != "updated"
            any_prelim = any_prelim or prelim
            ax.plot([pos[r["period"]]], [r["value"]], marker="o", markersize=6.5 if prelim else 5, linestyle="none", zorder=3,
                    markerfacecolor="white" if prelim else color, markeredgecolor=color, markeredgewidth=1.6)
        last = rows[-1]
        ax.annotate(f"{state} {shown(last)}", (pos[last["period"]], last["value"]), xytext=(9, 0), textcoords="offset points",
                    va="center", fontsize=10, color=INK)   # text stays ink; the colored line beside it carries identity
    names = {r["state"]: r["state_name"] for r in result["rows"]}
    handles = [Line2D([0], [0], color=SERIES[i], linewidth=2, label=f"{names.get(s, s)} ({s})") for i, s in enumerate(data)]
    handles.append(Line2D([0], [0], marker="o", linestyle="none", markerfacecolor=MUTED, markeredgecolor=MUTED, markersize=5, label="Updated report"))
    if any_prelim:
        handles.append(Line2D([0], [0], marker="o", linestyle="none", markerfacecolor="white", markeredgecolor=MUTED,
                              markeredgewidth=1.6, markersize=6.5, label="Preliminary report"))
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=min(len(handles), 6), frameon=False, fontsize=9.5)
    step = max(1, len(months) // 8)
    ax.set_xticks(range(0, len(months), step), [period_label(m) for m in months[::step]])
    ax.set_xlim(-0.5, len(months) - 1 + max(2.2, len(months) * 0.16))   # room for the labels at the line ends
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#d0d0d0")
    ax.tick_params(colors=MUTED, left=False)
    ax.set_ylabel("Reported count (axis does not start at zero)", color=MUTED)
    ax.set_title(title or f"{result['measure']['label']}, as reported by states", loc="left", color=INK, fontweight="bold")
    cit = result["citation"]
    fig.text(0.01, -0.07, FIXED_NOTE, fontsize=8.5, color=MUTED, ha="left", wrap=True)
    fig.text(0.01, -0.12, f"Source: {cit['title']}, {cit['publisher']}. Retrieved {cit['retrieved']}.", fontsize=8.5, color=MUTED, ha="left")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buf.getvalue()
