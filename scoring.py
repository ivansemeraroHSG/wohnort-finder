"""
scoring.py Total costs per municipality (work package 5)

The total costs are the basis of the ranking. They also apply as long as the
ML model is not yet trained (too few ratings).
"""

MONATE = 12


def gesamtkosten(df):
    """Costs in CHF per year: taxes + 12 monthly rents + commuting costs."""
    return df["steuer_chf"] + MONATE * df["miete_chf"] + df["pendel_chf"]
