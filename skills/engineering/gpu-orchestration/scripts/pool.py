"""Cooperative GPU admission. Local SQLite, one trusted controller, no launcher."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time


def check(ok, message):
    if not ok:
        raise ValueError(message)


def label(value):
    check(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", value),
          "invalid identifier")
    return value


def integer(n, minimum=1):
    check(type(n) is int and minimum <= n < 2**53, "expected bounded integer")
    return n


def unique(pairs):
    result = {}
    for k, v in pairs:
        check(k not in result, "duplicate key: " + k)
        result[k] = v
    return result


def validate(config):
    check(isinstance(config, dict) and set(config) == {"hosts", "owners", "margin"},
          "expected hosts, owners, margin")
    integer(config["margin"])
    for section in ("hosts", "owners"):
        check(isinstance(config[section], dict) and config[section], "empty " + section)
        for key in config[section]:
            label(key)
    seen = set()
    for devices in config["hosts"].values():
        check(isinstance(devices, list) and devices, "missing devices")
        for device in devices:
            check(label(device) not in seen, "duplicate device")
            seen.add(device)
    for owner in config["owners"].values():
        check(isinstance(owner, dict) and set(owner) == {"rank", "until"}, "expected rank, until")
        integer(owner["rank"])
        integer(owner["until"])
    return config


def schedule(config, jobs, host, now, free, eta):
    """Earliest feasible slots, preserving every earlier booking. Times are seconds."""
    owners = config["owners"]
    devices = config["hosts"][host]
    check(len(free) == len(set(free)) and not set(free).intersection(eta), "conflicting snapshot")
    check(set(free).union(eta) <= set(devices), "wrong host or device")
    check(all(t > now for t in eta.values()), "stale ETA")
    available = {**eta, **dict.fromkeys(free, now)}
    slots = {d: [] for d in devices}
    pending = []
    results = {}
    for job in jobs:
        if job["host"] != host:
            continue
        if job["state"] == "held":
            # An estimate can protect a future start, never free a held device.
            for d in job["devices"]:
                available.pop(d, None)
                if job["end"] > now:
                    available[d] = max(job["end"], eta.get(d, 0))
        elif job["state"] == "ready":
            pending.append(job)
    # Input is in submission order. Python's stable sort preserves FIFO ties.
    for job in sorted(pending, key=lambda j: owners[j["owner"]]["rank"]):
        key = job["id"]
        duration = job["seconds"] + config["margin"]
        cutoff = min(job["until"], owners[job["owner"]]["until"])
        if now + duration > cutoff:
            results[key] = {"wait": "window too short"}
            continue
        eligible = [d for d in job["eligible"] if d in available]
        times = sorted({available[d] for d in eligible} |
                       {end for d in eligible for _, end in slots[d]})
        for start in times:
            end = start + duration
            if end > cutoff:
                break
            choices = [d for d in eligible if available[d] <= start and
                       all(end <= a or start >= b for a, b in slots[d])]
            if len(choices) >= job["count"]:
                selected = choices[:job["count"]]
                results[key] = dict(start=start, end=end, devices=selected)
                for d in selected:
                    slots[d].append((start, end))
                break

        if key not in results:
            results[key] = {"wait": "no confirmed joint window"}
            # A partial observation must not let a lower rank take the
            # only known free member of an unresolved gang.
            for d in eligible:
                available.pop(d)
    return results


def init(db, config):
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE pool (config TEXT NOT NULL)")
        db.execute("CREATE TABLE jobs (seq INTEGER PRIMARY KEY, id TEXT UNIQUE, body TEXT NOT NULL)")
        db.execute("INSERT INTO pool VALUES (?)", (json.dumps(config),))
    return config


def run(db, args, clock=time.time):
    op = args.action
    with db:
        db.execute("BEGIN" if op in ("status", "plan") else "BEGIN IMMEDIATE")
        now = int(clock())
        config = validate(json.loads(db.execute("SELECT config FROM pool").fetchone()[0]))
        owners = config["owners"]
        jobs = {k: json.loads(j) for k, j in db.execute("SELECT id,body FROM jobs ORDER BY seq")}
        if op == "status":
            visible = [j for j in jobs.values() if args.all or j["state"] not in ("done", "cancelled", "failed")]
            return dict(now=now, config=config, jobs=visible)
        if op in ("request", "plan"):
            check(args.host in config["hosts"], "unknown host")
        if op != "plan":
            check(args.owner in owners, "unknown owner")
            key = label(args.id)
            job = jobs.get(key)
        if op == "request":
            check(job is None, "id already used; inspect status --all")
            devices = config["hosts"][args.host]
            eligible = args.eligible or devices
            check(len(set(eligible)) == len(eligible) and set(eligible) <= set(devices),
                  "invalid eligible devices")
            check(integer(args.count) <= len(eligible), "not enough eligible devices")
            check(now + integer(args.seconds) + config["margin"] <= integer(args.until)
                  <= owners[args.owner]["until"], "outside owner or task window")
            job = dict(id=key, owner=args.owner, host=args.host, eligible=eligible,
                       count=args.count, seconds=args.seconds, until=args.until,
                       state="ready", submitted=now)
            db.execute("INSERT INTO jobs(id,body) VALUES (?,?)", (key, json.dumps(job)))
            return job
        if op != "plan":
            check(job and job["owner"] == args.owner, "wrong job or owner")
        if op in ("plan", "claim"):
            host = args.host if op == "plan" else job["host"]
            check(0 <= now - args.observed <= 30, "need a fresh controller observation")
            eta = unique(tuple(v.split("=", 1)) for v in args.eta)
            plan = schedule(config, jobs.values(), host, now, args.free,
                            {k: integer(int(v)) for k, v in eta.items()})
            if op == "plan":
                return dict(now=now, host=host, plan=plan)
            slot = plan.get(key, {})
            check(job["state"] == "ready" and slot.get("start") == now,
                  "wait or reconcile: " + json.dumps(slot))
            job.update(slot, state="held")
        elif op == "cancel":
            check(job["state"] == "ready", "only ready jobs can be cancelled")
            job.update(state="cancelled", closed=now)
        elif op == "release":
            check(job["state"] == "held" and args.verified_idle, "verify physical release first")
            job.update(state=args.outcome, closed=now)
        db.execute("UPDATE jobs SET body=? WHERE id=?", (json.dumps(job), key))
        return job


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("database", type=Path)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("init").add_argument("config", type=Path)
    commands.add_parser("status").add_argument("--all", action="store_true")
    for name in ("request", "plan", "claim", "cancel", "release"):
        sub = commands.add_parser(name)
        if name != "plan":
            sub.add_argument("owner")
            sub.add_argument("id")
        if name in ("plan", "request"):
            sub.add_argument("host")
        if name == "request":
            for flag in ("seconds", "until", "count"):
                sub.add_argument("--" + flag, required=True, type=int)
            sub.add_argument("--eligible", nargs="+")
        if name in ("plan", "claim"):
            sub.add_argument("--observed", type=int, required=True)
            sub.add_argument("--free", nargs="+", default=[])
            sub.add_argument("--eta", nargs="+", default=[])
        if name == "release":
            sub.add_argument("--verified-idle", action="store_true", required=True)
            sub.add_argument("--outcome", choices=["done", "failed"], required=True)
    return cli


def main():
    args = parser().parse_args()
    os.umask(0o077)
    if args.action == "init":
        config = validate(json.loads(args.config.read_text(), object_pairs_hook=unique))
        args.database.touch(exist_ok=False)
    mode = "ro" if args.action in ("plan", "status") else "rw"
    db = sqlite3.connect(args.database.absolute().as_uri() + "?mode=" + mode, uri=True)
    try:
        result = init(db, config) if args.action == "init" else run(db, args)
        print(json.dumps(result, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError) as exc:
        sys.exit(str(exc))
