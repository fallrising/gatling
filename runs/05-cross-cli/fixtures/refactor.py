import argparse
import json

from handoff import apply

parser = argparse.ArgumentParser()
parser.add_argument("--version", action="version", version="1.0")
parser.add_argument("--handoff", required=True)
args = parser.parse_args()
print(json.dumps({"result": apply(args.handoff)}))
