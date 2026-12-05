#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026  Kevin White
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

"""
Compare ways of using a person's U.S. state in DPLA searches, on people from
a GEDCOM file, before changing the record source.

For each chosen person the same name search is run several ways (see
STRATEGIES) and each result is judged with the DPLA addon's own matching and
confidence code (gwizarddplamatch). The report says, per way, how many people
got a likely match, how many matches were new compared with the plain search,
and how confident they were; the CSV lists every person and way with the best
record, so the matches can be checked by eye.

Run from the root of the gwizard_dpla_merge repo, with DPLA_API_KEY set:

    python featuredocs/devnotes/dpla/compare_state_searches.py TREE.ged \\
        --out C:/gramps_dev/_FamilyTreeResearch/dpla_state_test

``--dry-run`` shows the searches without sending them. Every DPLA answer is
kept in OUT/raw, so ``--offline`` can judge them again (after a change to the
matching code) without sending any request. Each person costs one
request per way (five by default); ``--limit`` (default 40) caps the people.
The report names people from the tree: keep --out outside the repo.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import argparse
import csv
import json
import os
import random
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable

_REPO = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)
if os.path.isdir(os.path.join(_REPO, "build", "share")):
    os.environ.setdefault("GRAMPS_RESOURCES", os.path.join(_REPO, "build", "share"))

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizarddplamatch import (
    MAX_QUERY_CHARS,
    best_match,
    dpla_confidence,
    dpla_name_query,
    extract_us_states,
    query_names,
    search_window,
)
from gramps.gen.gwizard.gwizarddplamerge import DplaCatalogInterface
from gramps.gen.gwizard.gwizarddplausage import KIND_SEARCH
from gramps.plugins.tool.gwizarddplaquerybuilder import skip_reason

# A record at or above this confidence counts as a likely match (the record
# source's min_score).
MIN_CONFIDENCE = 70.0
ROWS = 20


# ------------------------------------------------------------
#
# Reading the GEDCOM
#
# ------------------------------------------------------------
@dataclass
class GedPerson:
    """What the comparison needs about one person in the GEDCOM."""

    xref: str
    name: str = ""
    sex: str = ""
    birth: int | None = None
    death: int | None = None
    places: list[str] = field(default_factory=list)
    fams: list[str] = field(default_factory=list)


def read_gedcom(path: str) -> tuple[dict[str, GedPerson], dict[str, dict[str, str]]]:
    """Return the people and the families (husband, wife) of a GEDCOM."""
    people: dict[str, GedPerson] = {}
    families: dict[str, dict[str, str]] = {}
    person: GedPerson | None = None
    family: dict[str, str] | None = None
    event = ""
    with open(path, encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            match = re.match(
                r"\s*(\d+)\s+(@[^@]+@\s+)?(\S+)\s?(.*)", line.rstrip("\r\n")
            )
            if not match:
                continue
            level, xref, tag, value = (
                int(match.group(1)),
                (match.group(2) or "").strip(),
                match.group(3),
                match.group(4).strip(),
            )
            if level == 0:
                person = family = None
                if tag == "INDI":
                    person = people.setdefault(xref, GedPerson(xref))
                elif tag == "FAM":
                    family = families.setdefault(xref, {})
                continue
            if family is not None and level == 1 and tag in ("HUSB", "WIFE"):
                family[tag] = value
            if person is None:
                continue
            if level == 1:
                event = tag
                if tag == "NAME" and not person.name:
                    person.name = value
                elif tag == "SEX":
                    person.sex = value
                elif tag == "FAMS":
                    person.fams.append(value)
            elif level == 2 and tag == "DATE":
                years = re.findall(r"\b(1[5-9]\d\d|20\d\d)\b", value)
                if years:
                    year = int(years[0])
                    if event in ("BIRT", "CHR", "BAPM") and person.birth is None:
                        person.birth = year
                    elif event in ("DEAT", "BURI") and person.death is None:
                        person.death = year
            elif level == 2 and tag == "PLAC" and value:
                person.places.append(value)
    return people, families


def _surname(name: str) -> str:
    """Return the /surname/ of a GEDCOM name."""
    match = re.search(r"/([^/]*)/", name)
    return match.group(1).strip() if match else ""


def record_query(
    person: GedPerson, people: dict[str, GedPerson], families: dict[str, dict[str, str]]
) -> RecordQuery:
    """Return the RecordQuery the scan would build for a GEDCOM person."""
    given = person.name.split("/")[0].split()
    surnames = [_surname(person.name)] if _surname(person.name) else []
    if person.sex == "F":
        for fam in person.fams:
            husband = people.get(families.get(fam, {}).get("HUSB", ""))
            if husband and _surname(husband.name) not in ("", *surnames):
                surnames.append(_surname(husband.name))
    return RecordQuery(
        given=given[0] if given else "",
        middle=" ".join(given[1:]),
        surnames=surnames,
        birth_year=person.birth,
        death_year=person.death,
        gender={"M": "male", "F": "female"}.get(person.sex, ""),
        places=list(dict.fromkeys(person.places)),
    )


# ------------------------------------------------------------
#
# Search strategies
#
# ------------------------------------------------------------
def _name_query(query: RecordQuery, room: int = MAX_QUERY_CHARS) -> str:
    """Return the name search, trimmed to ``room`` characters by whole parts."""
    text = dpla_name_query(query_names(query))
    while len(text) > room and " OR " in text:
        text = text[: text.rindex(" OR ")]
    return text


def _years(query: RecordQuery) -> dict[str, str]:
    """Return the year filters the record source uses."""
    window = search_window(query)
    if window is None:
        return {}
    return {
        "sourceResource.date.after": f"{window[0]:04d}",
        "sourceResource.date.before": f"{window[1]:04d}",
    }


def plain(query: RecordQuery, state: str) -> dict[str, str]:
    """The DPLA column today: name and years, no state."""
    return {"q": _name_query(query), **_years(query)}


def plain_no_years(query: RecordQuery, state: str) -> dict[str, str]:
    """Name only: shows what the year filter costs."""
    return {"q": _name_query(query)}


def state_field(query: RecordQuery, state: str) -> dict[str, str]:
    """The DPLA + State column today: DPLA's normalized state field."""
    return {
        "q": _name_query(query),
        **_years(query),
        "sourceResource.spatial.state": state,
    }


def spatial_any(query: RecordQuery, state: str) -> dict[str, str]:
    """The state in any place field (place names too, not just the state)."""
    return {"q": _name_query(query), **_years(query), "sourceResource.spatial": state}


def state_word(query: RecordQuery, state: str) -> dict[str, str]:
    """The state as a word anywhere in the record (titles, subjects, places)."""
    suffix = f' AND "{state}"'
    name = _name_query(query, MAX_QUERY_CHARS - len(suffix) - 2)
    return {"q": f"({name}){suffix}", **_years(query)}


STRATEGIES: dict[str, Callable[[RecordQuery, str], dict[str, str]]] = {
    "plain": plain,
    "plain_no_years": plain_no_years,
    "state_field": state_field,
    "spatial_any": spatial_any,
    "state_word": state_word,
}


# ------------------------------------------------------------
#
# Running the searches
#
# ------------------------------------------------------------
@dataclass
class Outcome:
    """One person searched one way."""

    total: int = 0
    shown: int = 0
    matches: list[tuple[float, str, str, str]] = field(default_factory=list)
    error: str = ""

    def best(self) -> tuple[float, str, str, str]:
        """Return (confidence, id, title, url) of the best match."""
        return max(self.matches) if self.matches else (0.0, "", "", "")


def search(client: DplaCatalogInterface, params: dict[str, str]) -> dict[str, Any]:
    """Send one DPLA search; raise RuntimeError with DPLA's message on failure."""
    full: dict[str, str] = {
        "api_key": client.api_key,
        "page_size": str(ROWS),
        "page": "1",
        **params,
    }
    resp = client.session.get(
        f"{client.base_url}{client.ITEMS_ENDPOINT}",
        headers=client.headers,
        params=full,
        timeout=client.timeout,
        verify=client.verify_ssl,
    )
    client.usage.record(KIND_SEARCH, resp.status_code, resp.headers)
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:160]}")
    return resp.json()


def judge(query: RecordQuery, response: dict[str, Any]) -> Outcome:
    """Score every record of a response with the addon's matching code."""
    outcome = Outcome(total=int(response.get("count") or 0))
    for hit in DplaCatalogInterface.extract_hits(response):
        outcome.shown += 1
        parsed = DplaCatalogInterface.parse_record(hit)
        result = best_match(query, parsed)
        if result.candidate is None:
            continue
        confidence = dpla_confidence(query, parsed, result)
        if confidence >= MIN_CONFIDENCE:
            outcome.matches.append(
                (
                    confidence,
                    str(parsed.get("id") or ""),
                    str(parsed.get("title") or ""),
                    str(parsed.get("web_url") or ""),
                )
            )
    return outcome


def _raw_path(raw_dir: str, person: GedPerson, way: str) -> str:
    """Return the file a DPLA answer is kept in."""
    return os.path.join(raw_dir, f"{person.xref.strip('@')}_{way}.json")


def judge_saved(
    raw_dir: str, person: GedPerson, way: str, query: RecordQuery
) -> Outcome:
    """Judge a kept DPLA answer again; a missing one is reported as an error."""
    path = _raw_path(raw_dir, person, way)
    try:
        with open(path, encoding="utf-8") as handle:
            return judge(query, json.load(handle))
    except (OSError, ValueError) as err:
        return Outcome(error=f"no saved answer: {err}")


def choose_people(
    people: dict[str, GedPerson],
    families: dict[str, dict[str, str]],
    limit: int,
    seed: int,
) -> list[tuple[GedPerson, RecordQuery, str]]:
    """
    Return the people the record source would search who have a U.S. state,
    as (person, query, state), a random ``limit`` of them (all with 0).
    """
    chosen = []
    for person in people.values():
        query = record_query(person, people, families)
        states = extract_us_states(query.places)
        if not states or skip_reason(query):
            continue
        chosen.append((person, query, states[0]))
    chosen.sort(key=lambda item: item[0].xref)
    if limit and len(chosen) > limit:
        chosen = random.Random(seed).sample(chosen, limit)
    return chosen


def write_report(
    out_dir: str,
    chosen: list[tuple[GedPerson, RecordQuery, str]],
    results: dict[tuple[str, str], Outcome],
) -> str:
    """Write summary.txt and details.csv; return the summary text."""
    os.makedirs(out_dir, exist_ok=True)
    lines = [
        f"People compared: {len(chosen)} (each has a U.S. state and would be "
        "searched by the DPLA record source)",
        f"A match is a record at or above {MIN_CONFIDENCE:.0f}% confidence.",
        "",
        f"{'way':<16}{'people w/ match':>16}{'matches':>9}{'new vs plain':>14}"
        f"{'avg best %':>12}{'avg found':>11}{'errors':>8}",
    ]
    for name in STRATEGIES:
        found = [results[(p.xref, name)] for p, _q, _s in chosen]
        ok = [o for o in found if not o.error]
        with_match = [o for o in ok if o.matches]
        new = 0
        for person, _query, _state in chosen:
            base = {m[1] for m in results[(person.xref, "plain")].matches}
            new += sum(
                1 for m in results[(person.xref, name)].matches if m[1] not in base
            )
        avg_best = (
            sum(o.best()[0] for o in with_match) / len(with_match) if with_match else 0
        )
        avg_total = sum(o.total for o in ok) / len(ok) if ok else 0
        lines.append(
            f"{name:<16}{len(with_match):>16}{sum(len(o.matches) for o in ok):>9}"
            f"{new:>14}{avg_best:>12.0f}{avg_total:>11.1f}"
            f"{len(found) - len(ok):>8}"
        )
    errors = Counter(
        results[(p.xref, n)].error.split(":")[0]
        for p, _q, _s in chosen
        for n in STRATEGIES
        if results[(p.xref, n)].error
    )
    if errors:
        lines += ["", "Errors: " + ", ".join(f"{k} x{v}" for k, v in errors.items())]
    lines += [
        "",
        "new vs plain: matches the plain search did not find for that person.",
        "avg found: DPLA's count of items for the search, before matching.",
        "Check details.csv by eye: a high confidence is only the addon's guess.",
    ]
    summary = "\n".join(lines)
    with open(os.path.join(out_dir, "summary.txt"), "w", encoding="utf-8") as handle:
        handle.write(summary + "\n")
    with open(
        os.path.join(out_dir, "details.csv"), "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "person",
                "birth",
                "death",
                "state",
                "way",
                "dpla_found",
                "matches",
                "best_confidence",
                "best_title",
                "best_url",
                "error",
            ]
        )
        for person, query, state in chosen:
            for name in STRATEGIES:
                outcome = results[(person.xref, name)]
                conf, _ident, title, url = outcome.best()
                writer.writerow(
                    [
                        person.name.replace("/", ""),
                        query.birth_year or "",
                        query.death_year or "",
                        state,
                        name,
                        outcome.total,
                        len(outcome.matches),
                        f"{conf:.0f}" if outcome.matches else "",
                        title,
                        url,
                        outcome.error,
                    ]
                )
    return summary


def main(argv: list[str] | None = None) -> int:
    """Run the comparison."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("gedcom", help="GEDCOM file of the Family Tree")
    parser.add_argument("--out", default="dpla_state_test", help="report folder")
    parser.add_argument("--limit", type=int, default=40, help="people (0 = all)")
    parser.add_argument("--seed", type=int, default=1, help="sample seed")
    parser.add_argument("--delay", type=float, default=1.0, help="seconds between")
    parser.add_argument("--dry-run", action="store_true", help="show, do not send")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="judge the answers kept in OUT/raw again, sending nothing",
    )
    args = parser.parse_args(argv)

    people, families = read_gedcom(args.gedcom)
    chosen = choose_people(people, families, args.limit, args.seed)
    requests_needed = len(chosen) * len(STRATEGIES)
    print(
        f"{len(chosen)} people, {len(STRATEGIES)} ways each: "
        f"{requests_needed} DPLA requests."
    )
    if args.dry_run:
        for person, query, state in chosen[:3]:
            print(f"\n{person.name.replace('/', '')} ({state})")
            for name, build in STRATEGIES.items():
                params = build(query, state)
                print(f"  {name:<15} q={params['q']!r} ({len(params['q'])} chars)")
                extra = {k: v for k, v in params.items() if k != "q"}
                if extra:
                    print(f"  {'':<15} {extra}")
        return 0

    raw_dir = os.path.join(args.out, "raw")
    results: dict[tuple[str, str], Outcome] = {}
    if args.offline:
        # Judge exactly the people whose answers were kept, even if the
        # rules for choosing people have changed since.
        kept = {name.split("_")[0] for name in os.listdir(raw_dir)}
        chosen = [
            item
            for item in choose_people(people, families, 0, args.seed)
            if item[0].xref.strip("@") in kept
        ]
        for person, query, _state in chosen:
            for name in STRATEGIES:
                results[(person.xref, name)] = judge_saved(raw_dir, person, name, query)
        print(write_report(args.out, chosen, results))
        print(f"Report: {os.path.abspath(args.out)}")
        return 0

    client = DplaCatalogInterface()
    if not client.api_key:
        print("DPLA_API_KEY is not set.")
        return 1
    os.makedirs(raw_dir, exist_ok=True)
    print(f"Before: {client.usage.summary_text()}")
    for number, (person, query, state) in enumerate(chosen, 1):
        print(f"[{number}/{len(chosen)}] {person.xref}")
        for name, build in STRATEGIES.items():
            try:
                response = search(client, build(query, state))
                with open(
                    _raw_path(raw_dir, person, name), "w", encoding="utf-8"
                ) as handle:
                    json.dump(response, handle)
                results[(person.xref, name)] = judge(query, response)
            except (RuntimeError, OSError, ValueError) as err:
                results[(person.xref, name)] = Outcome(error=str(err))
            time.sleep(args.delay)
    print()
    print(write_report(args.out, chosen, results))
    print(f"\nAfter: {client.usage.summary_text()}")
    print(f"Report: {os.path.abspath(args.out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
