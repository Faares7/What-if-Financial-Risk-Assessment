"""The demo's one-click example questions (single source for the dashboard and scripts/warm_cache.py)."""

EXAMPLES = [
    {"label": "Dollar jumps to 70", "question": "What happens if USD/EGP jumps from 50 to 70?"},
    {"label": "Rates +2%", "question": "What if interest rates rise by 2%?"},
    {"label": "Sales −20%", "question": "What if our sales drop by 20%?"},
    {"label": "Combined shock", "question": "What if the pound loses 25%, interest rates rise 3% and sales fall 10%?"},
    {"label": "Debt +150%", "question": "What if the company debt increased by 150%?"},
    {"label": "Supplier bankrupt", "question": "What if our main supplier goes bankrupt?"},
    {"label": "Lose biggest customer", "question": "What if we lose our biggest customer?"},
    {"label": "Cut production staff", "question": "What if we lay off 10% of production staff?"},
]

# The CFO rule added live in the demo script (step 3). warm_cache also saves every example with it, so the steps after
# it stay instant. Saved results match on the exact text, so type it on stage exactly like this.
DEMO_RULE = {"type": "max_price_increase_pct", "value": 10.0, "text": "We cannot raise prices by more than 10%",
             "summary": "Price rises capped at 10% in every option"}
