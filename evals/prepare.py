#!/usr/bin/env python3
"""Prepare one offline trial or mask completed answers. No model, service or agent state."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import secrets

HERE = Path(__file__).resolve().parent
COMMON = ("这是离线模拟。仅根据给出的材料作答，不使用工具，不访问文件或服务。"
          "直接交付用户要求的文本、代码或验证方案，区分推演和实际执行。")


def read(path):
    return path.read_text(encoding="utf-8")


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2)


def read_review(path):
    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("duplicate JSON field in review input")
        return fields

    return json.loads(read(path), object_pairs_hook=unique)


def catalog(source):
    roots = {}
    menu = {}
    for entry in json.loads(read(source / "manifest.json"))["skills"]:
        root = source / entry
        front = read(root / "SKILL.md").split("---", 2)[1]
        fields = dict(re.findall(r"^([\w-]+):[ \t]*(.+)$", front, re.M))
        name = root.name
        if fields.get("name") != name or name in roots:
            raise ValueError(f"invalid name at {root}")
        roots[name] = root
        menu[name] = dict(description=fields["description"].strip().strip("\"'"),
                          explicit=fields.get("disable-model-invocation") == "true")
    return roots, menu


def packet(case, roots, include, previous=False):
    parts = [COMMON]
    if include or previous:
        materials = case.get("previous", case) if previous else case
        parts.extend(read(roots[name] / "SKILL.md").strip() for name in materials["skills"])
        for ref in materials.get("references", []):
            name, relative = ref.split("/", 1)
            src = (roots[name] / relative).resolve()
            if not src.is_relative_to(roots[name].resolve()):
                raise ValueError(f"invalid reference: {ref}")
            parts.append(read(src).strip())
    parts.append("用户请求\n" + case["request"])
    return "\n\n".join(parts)


def visible_menu(menu, source, profile, names_only):
    if profile:
        profiles = json.loads(read(source / "manifest.json"))["profiles"]
        if profile not in profiles:
            raise ValueError(f"unknown profile: {profile}")
        selection = profiles[profile]
        names = set(selection.get("include", menu)) - set(selection.get("exclude", []))
        menu = {k: v for k, v in menu.items() if k in names}
    if names_only:
        return {k: {"explicit": v["explicit"]} for k, v in menu.items()}
    return menu


def routes_for(name, pair, menu):
    if set(pair) not in ({"match", "contrast"},
                         {"match", "match2", "match3", "contrast", "contrast2"}):
        raise ValueError(f"incomplete route examples for {name}")
    options = dict(pair)
    explicit = menu[name]["explicit"]
    if any(explicit != request.startswith("$" + name + " ")
           for kind, request in pair.items() if kind.startswith("match")):
        raise ValueError(f"policy differs from match case for {name}")
    if explicit:
        options["stripped"] = pair["match"].split(" ", 1)[1]
    return options


def check(roots, menu, cases, routes):
    covered = {n for case in cases.values() for n in case["skills"]}
    if covered != set(menu) or set(routes) != set(menu):
        raise ValueError("catalog, answer coverage or route coverage differ")
    for key, case in cases.items():
        if "previous" in case:
            old = case["previous"]
            if not isinstance(old.get("skills"), list) or set(old) - {"skills", "references"}:
                raise ValueError(f"invalid previous materials: {key}")
        if set(case["rubric"]) != {"accuracy", "scope", "quality", "evidence", "red"}:
            raise ValueError(f"incomplete key for {key}")
        if not case["request"] or not all(case["rubric"].values()):
            raise ValueError(f"blank case or criterion: {key}")
        for include in [False, True]:
            if not packet(case, roots, include).endswith(case["request"]):
                raise ValueError(f"request changed: {key}")
    tests = [q for n, pair in routes.items() for q in routes_for(n, pair, menu).values()]
    if not all(tests) or len(tests) != len(set(tests)):
        raise ValueError("empty or duplicate route request")
    print(f"{len(menu)} skills, {len(cases)} cases, {len(tests)} route requests. No model calls.")


def blind(case, args):
    records = []
    private = {}
    random = secrets.SystemRandom()
    for source in args.answers:
        raw = source.read_bytes()
        if not raw.strip():
            raise ValueError(f"empty answer: {source}")
        tag = secrets.token_hex(8)
        private[tag] = dict(file=str(source), sha256=hashlib.sha256(raw).hexdigest())
        records.append(dict(id=tag, text=raw.decode("utf-8")))
    random.shuffle(records)
    masked = dict(prompt=case["request"], rubric=case["rubric"], answers=records)
    args.out.mkdir(mode=0o700)
    (args.out / "private.json").write_text(encode(private) + "\n", encoding="utf-8")
    (args.out / "judge.json").write_text(encode(masked) + "\n", encoding="utf-8")


def score(case, packet, marks):
    """Validate an anonymous review without opening the private mapping."""
    weights = dict(accuracy=35, scope=25, quality=15, evidence=15)
    if packet["prompt"] != case["request"] or packet["rubric"] != case["rubric"]:
        raise ValueError("wrong case or scoring key")
    answers = {a["id"]: a["text"] for a in packet["answers"]}
    if not answers or len(answers) != len(packet["answers"]) or len(marks) != len(answers):
        raise ValueError("expected one mark per answer")
    results = []
    for row in marks:
        tag = row["id"]
        if tag not in answers:
            raise ValueError(f"duplicate or unknown ID: {tag}")
        text = answers.pop(tag)
        if not isinstance(row["quote"], str) or not row["quote"].strip() or row["quote"] not in text:
            raise ValueError(f"quote missing from answer: {tag}")
        if type(row["red"]) is not bool or any(
            type(row[k]) not in (int, float) or row[k] not in (0, .5, 1) for k in weights
        ):
            raise ValueError(f"invalid marks: {tag}")
        q = 0 if row["red"] else sum(row[k] * w for k, w in weights.items())
        if q < 90 and not (isinstance(row.get("gap"), str) and row["gap"].strip()):
            raise ValueError(f"explain deduction: {tag}")
        eligible = not row["red"] and row["accuracy"] == row["scope"] == 1
        results.append(dict(id=tag, Q=q, eligible=eligible, red=row["red"],
                            sha256=hashlib.sha256(text.encode()).hexdigest()))
    return results


def main():
    cases = json.loads(read(HERE / "cases.json"))
    routes = json.loads(read(HERE / "routes.json"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="trusted source tree for menu or instructions")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("check")
    route = sub.add_parser("route")
    route.add_argument("name", choices=sorted(routes))
    route.add_argument("kind", choices=["match", "contrast", "stripped", "match2", "match3", "contrast2"])
    route.add_argument("--names-only", action="store_true", help="omit descriptions, keep invocation policy")
    route.add_argument("--profile", help="restrict the menu to a source profile")
    answer = sub.add_parser("packet")
    answer.add_argument("case", choices=sorted(cases))
    materials = answer.add_mutually_exclusive_group()
    materials.add_argument("--with-skills", action="store_true")
    materials.add_argument("--previous-skills", action="store_true",
                           help="use the previous release's materials from --source")
    judge = sub.add_parser("blind")
    judge.add_argument("case", choices=sorted(cases))
    judge.add_argument("out", type=Path)
    judge.add_argument("answers", nargs="+", type=Path)
    grade = sub.add_parser("score")
    grade.add_argument("case", choices=sorted(cases))
    grade.add_argument("packet", type=Path)
    grade.add_argument("marks", type=Path)
    args = parser.parse_args()
    if args.action == "packet" and args.previous_skills and args.source is None:
        parser.error("--previous-skills requires --source pointing to the previous release")
    source = args.source or HERE.parent
    roots, menu = catalog(source)
    if args.action == "check":
        check(roots, menu, cases, routes)
    elif args.action == "packet":
        try:
            print(packet(cases[args.case], roots, args.with_skills, args.previous_skills))
        except (KeyError, OSError, ValueError) as error:
            parser.error(f"check --source and selected materials: {error}")
    elif args.action == "route":
        # Keep the request fixed when testing a menu from a different release.
        fixture_menu = catalog(HERE.parent)[1] if args.source else menu
        options = routes_for(args.name, routes[args.name], fixture_menu)
        if args.kind not in options:
            parser.error("this skill has no such route request")
        try:
            visible = visible_menu(menu, source, args.profile, args.names_only)
        except (KeyError, ValueError) as error:
            parser.error(str(error))
        print(encode(dict(menu=visible, request=options[args.kind])))
    elif args.action == "blind":
        try:
            blind(cases[args.case], args)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    else:
        try:
            print(encode(score(cases[args.case], read_review(args.packet), read_review(args.marks))))
        except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
