"""Run both routes from the same synthetic sender/sequence schedule."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path

from experiment import Experiment, Pending
from peer import Proposal, digest, encode


class Route:
    def __init__(self, mediated):
        self.mediated = mediated
        self.now_ms = 0
        self.forwards = 0
        self.arrivals = []

    def clock(self):
        return self.now_ms / 1000

    def hop(self, msg):
        self.now_ms += 1
        # A local hop copies the wire representation across the boundary.
        return type(msg)(**json.loads(encode(asdict(msg))))

    def __call__(self, msg, recipient):
        sent = self.now_ms
        wire = self.hop(msg)
        if self.mediated:
            self.forwards += 1
            wire = self.hop(wire)
        receipt = recipient.recv(wire)
        self.arrivals.append(dict(sender=msg.sender, seq=msg.seq, digest=digest(asdict(msg)),
                                  sent_ms=sent, arrival_ms=self.now_ms, receipt=receipt))


def scenario(directory, mediated, split):
    route = Route(mediated)
    exp = Experiment(directory, clock=route.clock)
    proposal = Proposal(exp.topic, 1, "alpha", "beta", "users-v2.1")
    alternative = Proposal(exp.topic, 1, "alpha", "beta", "users-v2.2")
    # Both sides vote locally before either side sees its peer's vote.
    exp.send("alpha", 1, "proposal", proposal)
    exp.send("alpha", 2, "vote_ack", proposal)
    exp.send("beta", 1, "vote_ack", alternative if split else proposal)
    for sender, seq in [("alpha", 2), ("alpha", 1), ("alpha", 1), ("beta", 1)]:
        exp.deliver(sender, seq, route)
    try:
        exp.finalize("alpha", proposal)
    except Pending:
        if not split:
            raise
    state = exp.summary()
    if state["status"] == "effective":
        (directory / "handoff.md").write_text(exp.handoff(1), encoding="utf-8")
    return dict(state=state, intermediary_forwards=route.forwards, arrivals=route.arrivals)


def compare(directory):
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError("use an empty output directory for a fresh comparison")
    result = {}
    for name in ("mediated", "direct"):
        cases = {case: scenario(directory / name / case, name == "mediated", case == "split")
                 for case in ("agreement", "split")}
        result[name] = dict(cases=cases,
                            intermediary_forwards=sum(c["intermediary_forwards"] for c in cases.values()),
                            undecided=sum(c["state"]["status"] == "undecided" for c in cases.values()))
    (directory / "comparison.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="empty or new output directory")
    for route, data in compare(parser.parse_args().directory).items():
        print(f"{route}: {data['intermediary_forwards']} intermediary forwards, "
              f"{data['undecided']} undecided / {len(data['cases'])} topics")
