"""Run a single experiment on the dedicated, disposable kind cluster."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import time

import yaml
import experiment as case

CONTEXT = "kind-suffyan-labs"
NS = "sa-stateful-dns"
OWNER = "labs.suffyan.dev/project"
FILE = Path(__file__).with_name("lab.yaml")


def check(condition, detail):
    if not condition:
        raise ValueError(detail)
    print("PASS", detail, flush=True)


def validate():
    """Check the real manifest and prove the check detects a deliberate regression."""
    docs = list(yaml.safe_load_all(FILE.read_text()))
    objects = {}
    for doc in docs:
        key = doc["kind"] + "/" + doc["metadata"]["name"]
        if key in objects or "namespace" in doc["metadata"]:
            raise ValueError("Duplicate resource or fixed namespace: " + key)
        objects[key] = doc
    if not case.contract(objects):
        raise ValueError(case.RULE)
    check(True, case.RULE)
    broken = deepcopy(objects)
    case.regress(broken)
    check(not case.contract(broken), "Rejected the simulated regression")
    if hasattr(case, "examples"):
        case.examples(check)


class Cluster:
    """All operations use the lab context even if the active context changes."""

    def k(self, *args, data=None, reject=None):
        command = ["kubectl", "--context", CONTEXT, "-n", NS, *args]
        result = subprocess.run(
            command, input=data, text=True, capture_output=True, timeout=210
        )
        if reject is not None:
            if reject == "no" and result.stdout.strip().split(":")[0].strip() != "no":
                raise RuntimeError(
                    "Unexpected authorization response: "
                    + result.stdout
                    + result.stderr
                )
            if (
                not result.returncode
                or reject.lower() not in (result.stdout + result.stderr).lower()
            ):
                raise RuntimeError(
                    "Expected refusal: "
                    + reject
                    + " | "
                    + result.stdout
                    + result.stderr
                )
            print("Confirmed refusal:", reject)
        elif result.returncode:
            raise RuntimeError(" ".join(command) + "\n" + result.stdout + result.stderr)
        return result.stdout.strip()

    def obj(self, name, *args):
        return json.loads(self.k("get", name, *args, "-o", "json"))

    def patch(self, name, changes):
        self.k("patch", name, "--type=merge", "-p", json.dumps(changes))

    def inside(self, pod, *args):
        return self.k("exec", pod, "--", *args)

    def ready(self, *names):
        for name in names:
            if name.startswith("deployment/") or name.startswith("statefulset/"):
                self.k("rollout", "status", name, "--timeout=150s")
            else:
                goal = "Complete" if name.startswith("job/") else "Ready"
                self.k("wait", "--for=condition=" + goal, name, "--timeout=150s")

    def until(self, description, probe, seconds=120):
        end = time.monotonic() + seconds
        last = None
        while time.monotonic() < end:
            try:
                last = probe()
                if last:
                    check(True, description)
                    return
            except (RuntimeError, KeyError, IndexError) as exc:
                last = str(exc)
            time.sleep(2)
        raise TimeoutError(f"{description} | last observation: {last}")

    def clean(self):
        if not self.k("get", "namespace", NS, "--ignore-not-found", "-o", "name"):
            return
        labels = self.obj("namespace/" + NS)["metadata"].get("labels", {})
        if labels.get(OWNER) != NS:
            raise RuntimeError(
                "Refusing to delete a namespace without this lab's label"
            )
        print(self.k("delete", "namespace", NS, "--timeout=150s"))

    def start(self):
        print(self.k("create", "namespace", NS))
        self.k("label", "namespace", NS, OWNER + "=" + NS, *getattr(case, "LABELS", []))
        self.until("Default service account exists", lambda: self.obj("sa/default"))
        if hasattr(case, "prepare"):
            case.prepare(self)
        print(self.k("apply", "-f", str(FILE)))
        case.run(self, check)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["test", "run", "inspect", "clean"])
    action = parser.parse_args().operation
    cluster = Cluster()
    if action in ("run", "test"):
        validate()
    if action == "run":
        cluster.start()
        print("Inspect the result, then run python3 lab.py clean")
    elif action == "clean":
        cluster.clean()
    elif action == "inspect":
        print(cluster.k("get", "all,pvc,pdb,networkpolicy,quota", "-o", "wide"))
        print(cluster.k("get", "events", "--sort-by=.metadata.creationTimestamp"))
