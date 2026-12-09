"""
charts.py Charts of the Wohnort-Finder (work package 4)
AI note: Claude (Anthropic) helped us structuring the code and troubleshoot -> reviewed and adapted by the team
Colours and design match the design of the app, which was partly created with Claude.

All charts with matplotlib. Each function returns a figure,
app.py displays it with st.pyplot(). app.py makes the map directly with st.map().
"""

import matplotlib.pyplot as plt

# --- Colours: the same as in .streamlit/config.toml and style.css (Swiss graphic design) ---
PAPIER = "#ffffff"       # background
TINTE = "#111111"        # text
GRAU = "#6b6b6b"         # axes and secondary elements
LINIE = "#e0e0e0"        # grid lines
FARBE_ALLE = "#c8c8c8"   # all municipalities (subdued)
FARBE_TOP = "#d52b1e"    # your top municipalities (red)
FARBE_HEUTE = TINTE      # current home
# Black, grey and red differ in lightness, so also with colour vision deficiency
FARBEN_KOSTEN = {"Steuern": "#111111", "Miete": "#9a9a9a", "Pendeln": "#d52b1e"}


def stil():
    """Uniform look for all charts (applies to all figures afterwards)."""
    plt.rcParams["figure.facecolor"] = PAPIER
    plt.rcParams["axes.facecolor"] = PAPIER
    plt.rcParams["axes.edgecolor"] = LINIE
    plt.rcParams["axes.labelcolor"] = GRAU
    plt.rcParams["axes.spines.top"] = False
    plt.rcParams["axes.spines.right"] = False
    plt.rcParams["axes.grid"] = True
    plt.rcParams["grid.color"] = LINIE
    plt.rcParams["grid.linewidth"] = 0.6
    plt.rcParams["xtick.color"] = GRAU
    plt.rcParams["ytick.color"] = TINTE
    plt.rcParams["text.color"] = TINTE
    plt.rcParams["font.size"] = 10
    plt.rcParams["legend.frameon"] = False


stil()


def chf(betrag):
    """Amount as text with Swiss thousands separator, e.g. 11'400."""
    return f"{betrag:,.0f}".replace(",", "'")


def tausender(wert, position):
    """Axis label with thousands separator (for matplotlib FuncFormatter)."""
    return chf(wert)


def scatter_chart(df, heute_nr, top_nrs):
    """
    Scatter plot rent against taxes (lecturer's suggestion).

    Each point is a municipality. It shows: where taxes are low,
    rent is often high, and vice versa.
    """
    fig, ax = plt.subplots(figsize=(8, 4.5))

    # All municipalities small and subdued
    ax.scatter(df["miete_chf"], df["steuer_chf"], color=FARBE_ALLE, s=10, label="All municipalities")

    # The current home as a star
    heute = df[df["bfs_nr"] == heute_nr]
    ax.scatter(heute["miete_chf"], heute["steuer_chf"], color=FARBE_HEUTE, marker="*", s=220,
               edgecolors=PAPIER, linewidths=1, label="Today", zorder=3)

    # The best municipalities as red circles with their rank (1 to 5). Names would
    # overlap, because municipalities in the same canton often have the same estimated rent.
    # A small offset to the right prevents identical points from lying exactly on top of each other.
    versatz = 0
    for platz in range(len(top_nrs)):
        zeile = df[df["bfs_nr"] == top_nrs[platz]].iloc[0]
        x = zeile["miete_chf"] + versatz
        if platz == 0:
            ax.scatter(x, zeile["steuer_chf"], color=FARBE_TOP, s=230, edgecolors=PAPIER, linewidths=1.5,
                       label="Your top 5 (number = rank)", zorder=4)
        else:
            ax.scatter(x, zeile["steuer_chf"], color=FARBE_TOP, s=230, edgecolors=PAPIER, linewidths=1.5, zorder=4)
        ax.text(x, zeile["steuer_chf"], str(platz + 1), color=PAPIER, fontsize=8, fontweight="bold",
                ha="center", va="center", zorder=5)
        versatz = versatz + 35

    ax.set_xlabel("Rent (CHF per month, estimated)")
    ax.set_ylabel("Taxes (CHF per year)")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(tausender))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(tausender))
    ax.legend(loc="upper right")
    fig.tight_layout()
    return fig


def kosten_chart(df, heute_nr, top_nrs):
    """Stacked bars: taxes, rent and commuting for today and the top 5."""
    # First the current home, then rank 1 to 5
    namen = []
    steuern = []
    mieten = []
    pendeln = []
    for nr in [heute_nr] + top_nrs:
        zeile = df[df["bfs_nr"] == nr].iloc[0]
        if nr == heute_nr:
            namen.append(zeile["name"] + " (today)")
        else:
            namen.append(zeile["name"])
        steuern.append(zeile["steuer_chf"])
        mieten.append(12 * zeile["miete_chf"])
        pendeln.append(zeile["pendel_chf"])

    fig, ax = plt.subplots(figsize=(8, 3.6))
    # Stack bars on top of each other: "left" says where the next part starts.
    # A border in paper colour visibly separates the parts from each other.
    ax.barh(namen, steuern, height=0.6, color=FARBEN_KOSTEN["Steuern"], edgecolor=PAPIER,
            linewidth=2, label="Taxes")
    ax.barh(namen, mieten, height=0.6, left=steuern, color=FARBEN_KOSTEN["Miete"], edgecolor=PAPIER,
            linewidth=2, label="Rent")
    links = []
    totale = []
    for i in range(len(namen)):
        links.append(steuern[i] + mieten[i])
        totale.append(steuern[i] + mieten[i] + pendeln[i])
    ax.barh(namen, pendeln, height=0.6, left=links, color=FARBEN_KOSTEN["Pendeln"], edgecolor=PAPIER,
            linewidth=2, label="Commuting")

    # Total to the right of each bar
    for i in range(len(namen)):
        ax.text(totale[i] + 300, i, chf(totale[i]), va="center", fontsize=9)

    ax.invert_yaxis()   # today at the top, then rank 1, 2, 3 ...
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("CHF per year")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(tausender))
    ax.set_xlim(0, max(totale) * 1.12)   # space for the totals on the right
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3)
    fig.tight_layout()
    return fig


def gewichte_chart(gewichte):
    """
    Horizontal bars: what matters to the user, and in which direction?

    Parameters:
        gewichte: list from model.gewichte(), e.g.
                  [{"merkmal": "Taxes", "prozent": 20, "text": "Low taxes"}, ...]
    """
    # Most important at the top
    gewichte = sorted(gewichte, key=lambda g: g["prozent"], reverse=True)
    texte = []
    prozent = []
    for g in gewichte:
        texte.append(g["text"])
        prozent.append(g["prozent"])

    fig, ax = plt.subplots(figsize=(7, 2.2))
    ax.barh(texte, prozent, color=TINTE, height=0.55)
    for i in range(len(texte)):
        ax.text(prozent[i] + 1.5, i, f"{prozent[i]} %", va="center", fontsize=10)
    ax.set_xlim(0, 110)
    ax.invert_yaxis()
    ax.grid(visible=False)
    ax.spines["bottom"].set_visible(False)
    ax.set_xticks([])
    fig.tight_layout()
    return fig
