"""Integer economy. Orders are fixed buyer authorizations at one point per unit."""
from copy import deepcopy

AGENTS = tuple(range(10))
QUOTA = 2


def scenario(*, hand_count=False):
    accounts, orders = [], []
    for seller in AGENTS:
        gatherer = seller < 5
        item = "raw" if gatherer else "goods"
        if hand_count:
            raw = int(gatherer)
            goods = int(not gatherer and seller < 7)
        else:
            raw = 1 if gatherer else 2
            goods = 0
        accounts.append({"raw": raw, "goods": goods, "points": 8})
        orders.append({"seller": seller, "buyer": (seller + 5) % 10, "item": item,
                       "units": 1 if hand_count else 2, "due": 1 if hand_count else 2})
    return {"accounts": accounts, "orders": orders, "shocks": {} if hand_count else {1: 1}}


class Economy:
    def __init__(self, fixture):
        self.accounts = deepcopy(fixture["accounts"])
        self.orders = deepcopy(fixture["orders"])
        self.shocks = fixture["shocks"].copy()
        self.filled = [0] * len(self.orders)
        self.receipts = set()
        self.total_points = sum(account["points"] for account in self.accounts)

    def view(self, tick, tick_seed, agent):
        return {"tick": tick, "tick_seed": tick_seed, "agent_id": agent,
                "accounts": deepcopy(self.accounts), "orders": deepcopy(self.orders),
                "filled": self.filled.copy(), "shock": self.shocks.get(tick, 0), "quota": QUOTA}

    def settle(self, tick, agent, proposal, action_no):
        if action_no > QUOTA:
            return "rejected", {"reason": "quota"}
        if not isinstance(proposal, dict):
            return "rejected", {"reason": "invalid action"}
        kind = proposal.get("action")
        account = self.accounts[agent]
        if kind == "wait":
            return kind, {}
        if kind == "gather" and agent < 5:
            units = 1 + self.shocks.get(tick, 0)
            account["raw"] += units
            return kind, {"units": units}
        if kind == "process" and agent >= 5 and account["raw"] >= 1:
            account["raw"] -= 1
            account["goods"] += 1
            return kind, {"units": 1}
        if kind != "trade":
            return "rejected", {"reason": "illegal action or insufficient inputs"}
        order_id, units, receipt = (proposal.get(k) for k in ("order", "units", "receipt"))
        if (type(order_id) is not int or not 0 <= order_id < len(self.orders)
                or type(units) is not int or units < 1 or not isinstance(receipt, str) or not receipt):
            return "rejected", {"reason": "invalid trade"}
        try:
            receipt.encode("utf-8")
        except UnicodeEncodeError:
            return "rejected", {"reason": "invalid receipt encoding"}
        if (agent, receipt) in self.receipts:
            return "rejected", {"reason": "replayed receipt", "receipt": receipt}
        order = self.orders[order_id]
        buyer = self.accounts[order["buyer"]]
        item = order["item"]
        if (agent != order["seller"] or tick > order["due"]
                or units + self.filled[order_id] > order["units"]):
            return "rejected", {"reason": "unauthorized or closed order", "order": order_id}
        if account[item] < units or buyer["points"] < units:
            return "rejected", {"reason": "insufficient stock or funds", "order": order_id}
        account[item] -= units
        buyer[item] += units
        buyer["points"] -= units
        account["points"] += units
        self.filled[order_id] += units
        self.receipts.add((agent, receipt))
        return "trade", {"order": order_id, "buyer": order["buyer"], "item": item,
                         "units": units, "points": units, "receipt": receipt}

    def check(self):
        if (sum(a["points"] for a in self.accounts) != self.total_points
                or any(n < 0 for a in self.accounts for n in a.values())):
            raise ValueError("economy invariant violated")
