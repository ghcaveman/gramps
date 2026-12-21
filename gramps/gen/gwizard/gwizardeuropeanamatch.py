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
Identify persons named in Europeana cultural heritage items and records,
scoring how closely each matches a target Gramps person.

European catalogues write names in more ways than the Family Tree does, so
matching here allows for:

* the given name in another language ("Luigi" / "Louis" / "Ludwig") and
  traditional abbreviations ("Giobatta" for "Giovanni Battista"), see
  given_name_forms;
* catalogue order, surname first ("Rossi, Luigi" / "ROSSI Luigi");
* portrait/letter titles in several languages ("Ritratto di ...");
* the person's European home towns, by local and English name ("Genova" /
  "Genoa"), see european_towns.

A record that only shares the surname, or that is dated before the person
was born, is scored low rather than taken as the person.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import (
    RecordCandidate,
    RecordQuery,
    RecordScore,
    jaro_winkler,
    name_similarity,
    record_match_text,
    score_record,
    sounds_alike,
    year_range,
)

_ = glocale.translation.sgettext

MatchQuery = RecordQuery

__all__ = [
    "Candidate",
    "MatchQuery",
    "MatchResult",
    "best_match",
    "candidates_from_record",
    "european_towns",
    "extract_year_from_text",
    "given_name_forms",
    "has_european_place",
    "jaro_winkler",
    "match_reasons",
    "match_text",
    "name_similarity",
    "place_forms",
    "record_candidate",
    "same_given_name",
    "score_candidate",
    "sounds_alike",
]

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "esq", "md"}
_TITLES = {
    "mr",
    "mrs",
    "miss",
    "ms",
    "dr",
    "rev",
    "hon",
    "col",
    "gen",
    "capt",
    "judge",
    "sir",
    "lord",
    "lady",
    "sig",
    "sig.ra",
    "signor",
    "signora",
    "dott",
    "avv",
    "ing",
    "cav",
    "don",
    "donna",
    "mons",
    "m",
    "mme",
    "mlle",
    "herr",
    "frau",
}
_YEARS = re.compile(r"\b(1[4-9]\d\d|20\d\d)\b")
_YEAR_RANGE = re.compile(r"\b(1[4-9]\d\d|20\d\d)\s*[-–]\s*(1[4-9]\d\d|20\d\d)\b")

# A record that only names the surname cannot be scored above this: it
# could be any member of the family (or a firm, a street, a ship).
SURNAME_ONLY_CAP = 40.0

# A record naming someone of the family with another given name ("Isola,
# Giuseppe" for Angela Isola) is about that person: at most this.
OTHER_GIVEN_CAP = 15.0
# A record dated more than this many years before the person's birth is
# not about them; its score is multiplied by OLDER_RECORD_FACTOR.
OLDER_RECORD_MARGIN = 1
OLDER_RECORD_FACTOR = 0.4
# Points added (up to 100) when the record names one of the person's
# European towns.
PLACE_BONUS = 10.0

# Words that sit next to a surname in a title without being a given name.
_NOT_GIVEN = {
    "and",
    "by",
    "da",
    "dal",
    "dalla",
    "de",
    "degli",
    "dei",
    "del",
    "della",
    "der",
    "des",
    "di",
    "ditta",
    "druckerei",
    "editore",
    "litografia",
    "lithographie",
    "stabilimento",
    "tipografia",
    "typographie",
    "verlag",
    "du",
    "e",
    "et",
    "family",
    "famiglia",
    "famille",
    "familie",
    "fratelli",
    "fr.lli",
    "frères",
    "für",
    "il",
    "la",
    "le",
    "les",
    "lo",
    "of",
    "per",
    "the",
    "und",
    "van",
    "via",
    "von",
    "y",
}

# ------------------------------------------------------------
#
# Given names across European languages
#
# ------------------------------------------------------------
# Each group is one name in Italian, English, French, German, Spanish and
# Latin (church registers), plus traditional abbreviations. The first form
# is the one shown when the tree's form is not in the group.
_GIVEN_NAME_GROUPS: tuple[tuple[str, ...], ...] = (
    (
        "Giovanni Battista",
        "Giobatta",
        "Gio Batta",
        "Gio Battista",
        "Giambattista",
        "Giovan Battista",
        "Gian Battista",
        "Giovambattista",
        "John Baptist",
        "Jean-Baptiste",
        "Johann Baptist",
        "Juan Bautista",
        "Joannes Baptista",
    ),
    ("Giovanni", "John", "Jean", "Johann", "Johannes", "Juan", "Joannes", "Ioannes"),
    ("Giuseppe", "Joseph", "Josef", "José", "Josephus"),
    ("Luigi", "Louis", "Ludwig", "Luis", "Aloysius", "Aloisio", "Ludovicus"),
    ("Lodovico", "Ludovico", "Ludwig", "Louis", "Ludovicus"),
    ("Carlo", "Charles", "Karl", "Carl", "Carlos", "Carolus"),
    ("Stefano", "Stephen", "Steven", "Stéphane", "Étienne", "Stefan", "Stephanus"),
    ("Angelo", "Angel", "Ange", "Ángel", "Angelus"),
    ("Agostino", "Augustine", "Augustin", "Agustín", "Augustinus"),
    ("Antonio", "Anthony", "Antoine", "Anton", "Antonius"),
    ("Francesco", "Francis", "Frank", "François", "Franz", "Francisco", "Franciscus"),
    ("Giacomo", "Jacopo", "James", "Jacques", "Jakob", "Jacob", "Jacobus"),
    ("Pietro", "Peter", "Pierre", "Petrus", "Pedro"),
    ("Paolo", "Paul", "Pablo", "Paulus"),
    ("Bartolomeo", "Bartholomew", "Barthélemy", "Bartholomäus", "Bartholomaeus"),
    ("Emanuele", "Emmanuel", "Manuel", "Emanuel"),
    ("Enrico", "Henry", "Henri", "Heinrich", "Enrique", "Henricus"),
    ("Filippo", "Philip", "Philippe", "Philipp", "Felipe", "Philippus"),
    ("Leonardo", "Leonard", "Léonard", "Leonhard"),
    ("Mario", "Marius"),
    ("Roberto", "Robert", "Robertus"),
    ("Salvatore", "Salvator", "Sauveur"),
    ("Ottavio", "Octavius", "Octave", "Octavio"),
    ("Giacinto", "Hyacinth", "Hyacinthe", "Jacinto", "Hyacinthus"),
    ("Gabriele", "Gabriel"),
    ("Michele", "Michael", "Michel", "Miguel", "Michaelis"),
    ("Nicola", "Nicolò", "Niccolò", "Nicholas", "Nicolas", "Nikolaus", "Nicolaus"),
    ("Lorenzo", "Lawrence", "Laurence", "Laurent", "Lorenz", "Laurentius"),
    ("Domenico", "Dominic", "Dominique", "Domingo", "Dominicus"),
    ("Guglielmo", "William", "Guillaume", "Wilhelm", "Guillermo", "Guilielmus"),
    ("Federico", "Frederick", "Frédéric", "Friedrich", "Fridericus"),
    ("Alfonso", "Alphonse", "Alphonsus", "Alfons"),
    ("Sebastiano", "Sebastian", "Sébastien", "Sebastián", "Sebastianus"),
    ("Tommaso", "Thomas", "Tomás", "Thomasius"),
    ("Andrea", "Andrew", "André", "Andreas", "Andrés"),
    ("Matteo", "Matthew", "Matthieu", "Matthäus", "Mateo", "Matthaeus"),
    ("Vincenzo", "Vincent", "Vinzenz", "Vicente", "Vincentius"),
    ("Benedetto", "Benedict", "Benoît", "Benedikt", "Benedictus"),
    ("Gregorio", "Gregory", "Grégoire", "Gregor", "Gregorius"),
    ("Alessandro", "Alexander", "Alexandre", "Alejandro"),
    ("Edoardo", "Edward", "Édouard", "Eduard", "Eduardo"),
    ("Riccardo", "Richard", "Ricardo"),
    ("Raffaele", "Raphael", "Raphaël", "Rafael"),
    ("Maria", "Mary", "Marie", "María"),
    ("Caterina", "Catherine", "Katherine", "Catharina", "Katharina", "Catalina"),
    ("Francesca", "Frances", "Françoise", "Franziska", "Francisca"),
    (
        "Giuseppina",
        "Giuseppa",
        "Josephine",
        "Joséphine",
        "Josefina",
        "Josepha",
        "Josefa",
    ),
    ("Angela", "Angèle", "Ángela"),
    ("Angiolina", "Angelina"),
    ("Anna", "Anne", "Ann", "Ana"),
    ("Margherita", "Margaret", "Marguerite", "Margarete", "Margarita"),
    ("Elisabetta", "Elizabeth", "Élisabeth", "Elisabeth", "Isabel"),
    ("Teresa", "Theresa", "Thérèse", "Therese"),
    ("Giovanna", "Joan", "Jane", "Jeanne", "Johanna", "Juana"),
    ("Luigia", "Luisa", "Louise", "Luise", "Aloisia"),
    ("Carlotta", "Charlotte", "Carlota"),
    ("Rosa", "Rose"),
    ("Lucia", "Lucy", "Lucie", "Luzia"),
    ("Chiara", "Clare", "Claire", "Clara", "Klara"),
    ("Marianna", "Marianne", "Mariana"),
    ("Bianca", "Blanche"),
    ("Iolanda", "Yolanda", "Yolande", "Jolanda"),
    ("Silvia", "Sylvia", "Sylvie"),
)


def _norm(text: str) -> str:
    """Return text case-folded, without accents, dots or hyphens."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[.\-'’]", " ", text.casefold())
    return re.sub(r"\s+", " ", text).strip()


_GROUPS_BY_FORM: dict[str, list[tuple[str, ...]]] = {}
for _group in _GIVEN_NAME_GROUPS:
    for _form in _group:
        _GROUPS_BY_FORM.setdefault(_norm(_form), []).append(_group)


def given_name_forms(given: str, middle: str = "") -> list[str]:
    """
    Return the person's given name followed by its forms in other European
    languages (and traditional abbreviations), without duplicates.

    "Giovanni" + "Battista" is looked up as the double name first, so it
    yields "Giobatta", "John Baptist" and so on.
    """
    given = re.sub(r'["\'(].*$', "", str(given or "")).strip()
    middle_words = re.sub(r'["\'(].*$', "", str(middle or "")).split()
    if not given:
        return []
    base = given
    groups: list[tuple[str, ...]] = []
    if middle_words:
        double = f"{given} {middle_words[0]}"
        groups = _GROUPS_BY_FORM.get(_norm(double), [])
        if groups:
            base = double
    if not groups:
        groups = _GROUPS_BY_FORM.get(_norm(given), [])
    forms = [base]
    seen = {_norm(base)}
    for group in groups:
        for form in group:
            if _norm(form) not in seen:
                seen.add(_norm(form))
                forms.append(form)
    return forms


def same_given_name(first: str, second: str) -> bool:
    """Return True when two given names are the same name in any language."""
    a, b = _norm(first), _norm(second)
    if not a or not b:
        return False
    if a == b:
        return True
    return any(b in {_norm(f) for f in group} for group in _GROUPS_BY_FORM.get(a, []))


# ------------------------------------------------------------
#
# European places
#
# ------------------------------------------------------------
_EUROPEAN_COUNTRIES = {
    _norm(c)
    for c in (
        "Albania",
        "Andorra",
        "Austria",
        "Österreich",
        "Belgium",
        "Belgique",
        "België",
        "Bosnia",
        "Bulgaria",
        "Croatia",
        "Hrvatska",
        "Cyprus",
        "Czechia",
        "Czech Republic",
        "Bohemia",
        "Denmark",
        "Danmark",
        "England",
        "Scotland",
        "Wales",
        "Ireland",
        "Éire",
        "Northern Ireland",
        "United Kingdom",
        "UK",
        "Great Britain",
        "Britain",
        "Estonia",
        "Finland",
        "Suomi",
        "France",
        "Germany",
        "Deutschland",
        "Prussia",
        "Preußen",
        "Bavaria",
        "Bayern",
        "Greece",
        "Hellas",
        "Hungary",
        "Magyarország",
        "Iceland",
        "Italy",
        "Italia",
        "Kingdom of Sardinia",
        "Latvia",
        "Liechtenstein",
        "Lithuania",
        "Luxembourg",
        "Malta",
        "Monaco",
        "Montenegro",
        "Netherlands",
        "Nederland",
        "Holland",
        "Norway",
        "Norge",
        "Poland",
        "Polska",
        "Portugal",
        "Romania",
        "România",
        "San Marino",
        "Serbia",
        "Slovakia",
        "Slovenia",
        "Spain",
        "España",
        "Sweden",
        "Sverige",
        "Switzerland",
        "Schweiz",
        "Suisse",
        "Svizzera",
        "Ukraine",
        "Vatican City",
        "Austria-Hungary",
        "Alsace-Lorraine",
    )
}
# Italian regions and provinces (by name), so "Genova" or "Calabria" alone
# is recognised as Italian.
_ITALIAN_AREAS = {
    _norm(a)
    for a in (
        "Abruzzo",
        "Basilicata",
        "Calabria",
        "Campania",
        "Emilia-Romagna",
        "Friuli",
        "Lazio",
        "Liguria",
        "Lombardia",
        "Lombardy",
        "Marche",
        "Molise",
        "Piemonte",
        "Piedmont",
        "Puglia",
        "Apulia",
        "Sardegna",
        "Sardinia",
        "Sicilia",
        "Sicily",
        "Toscana",
        "Tuscany",
        "Trentino",
        "Umbria",
        "Valle d'Aosta",
        "Veneto",
        "Alessandria",
        "Asti",
        "Bergamo",
        "Bologna",
        "Brescia",
        "Cagliari",
        "Catania",
        "Cosenza",
        "Cuneo",
        "Firenze",
        "Florence",
        "Genova",
        "Genoa",
        "Imperia",
        "La Spezia",
        "Livorno",
        "Lucca",
        "Mantova",
        "Messina",
        "Milano",
        "Milan",
        "Napoli",
        "Naples",
        "Novara",
        "Padova",
        "Palermo",
        "Parma",
        "Pavia",
        "Piacenza",
        "Pisa",
        "Reggio Calabria",
        "Roma",
        "Rome",
        "Salerno",
        "Savona",
        "Torino",
        "Turin",
        "Trieste",
        "Venezia",
        "Venice",
        "Vercelli",
        "Verona",
    )
}
# English counties, often written without the country.
_ENGLISH_COUNTIES = {
    _norm(c)
    for c in (
        "Bedfordshire",
        "Berkshire",
        "Buckinghamshire",
        "Cambridgeshire",
        "Cheshire",
        "Cornwall",
        "Cumberland",
        "Derbyshire",
        "Devon",
        "Dorset",
        "Durham",
        "Essex",
        "Gloucestershire",
        "Hampshire",
        "Herefordshire",
        "Hertfordshire",
        "Kent",
        "Lancashire",
        "Leicestershire",
        "Lincolnshire",
        "Middlesex",
        "Norfolk",
        "Northamptonshire",
        "Northumberland",
        "Nottinghamshire",
        "Oxfordshire",
        "Shropshire",
        "Somerset",
        "Staffordshire",
        "Suffolk",
        "Surrey",
        "Sussex",
        "Warwickshire",
        "Westmorland",
        "Wiltshire",
        "Worcestershire",
        "Yorkshire",
    )
}
# Places outside Europe that share names with European towns ("Venice,
# Florida", "Rome, Georgia"): any of these after the first part makes
# the place non-European.
_NON_EUROPEAN = {
    _norm(c)
    for c in (
        "USA",
        "US",
        "U S A",
        "United States",
        "United States of America",
        "America",
        "British Colonial America",
        "Canada",
        "Mexico",
        "Australia",
        "New Zealand",
        "South Africa",
        "Argentina",
        "Brazil",
        "Uruguay",
        "Chile",
        "Alabama",
        "Alaska",
        "Arizona",
        "Arkansas",
        "California",
        "Colorado",
        "Connecticut",
        "Delaware",
        "Florida",
        "Georgia",
        "Hawaii",
        "Idaho",
        "Illinois",
        "Indiana",
        "Iowa",
        "Kansas",
        "Kentucky",
        "Louisiana",
        "Maine",
        "Maryland",
        "Massachusetts",
        "Michigan",
        "Minnesota",
        "Mississippi",
        "Missouri",
        "Montana",
        "Nebraska",
        "Nevada",
        "New Hampshire",
        "New Jersey",
        "New Mexico",
        "New York",
        "North Carolina",
        "North Dakota",
        "Ohio",
        "Oklahoma",
        "Oregon",
        "Pennsylvania",
        "Rhode Island",
        "South Carolina",
        "South Dakota",
        "Tennessee",
        "Texas",
        "Utah",
        "Vermont",
        "Virginia",
        "Washington",
        "West Virginia",
        "Wisconsin",
        "Wyoming",
        "District of Columbia",
        "AL",
        "AK",
        "AZ",
        "AR",
        "CA",
        "CO",
        "CT",
        "DE",
        "DC",
        "FL",
        "GA",
        "HI",
        "ID",
        "IL",
        "IN",
        "IA",
        "KS",
        "KY",
        "LA",
        "ME",
        "MD",
        "MA",
        "MI",
        "MN",
        "MS",
        "MO",
        "MT",
        "NE",
        "NV",
        "NH",
        "NJ",
        "NM",
        "NY",
        "NC",
        "ND",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VT",
        "VA",
        "WA",
        "WV",
        "WI",
        "WY",
    )
}
# Italian province codes as written after a town: "Camogli (GE)".
_ITALIAN_PROVINCE_CODES = set(
    "AG AL AN AO AP AQ AR AT AV BA BG BI BL BN BO BR BS BT BZ CA CB CE CH CL "
    "CN CO CR CS CT CZ EN FC FE FG FI FM FR GE GO GR IM IS KR LC LE LI LO LT "
    "LU MB MC ME MI MN MO MS MT NA NO NU OR PA PC PD PE PG PI PN PO PR PT PU "
    "PV PZ RA RC RE RG RI RM RN RO SA SI SO SP SR SS SU SV TA TE TN TO TP TR "
    "TS TV UD VA VB VC VE VI VR VT VV".split()
)
_PROVINCE_CODE = re.compile(r"\(([A-Z]{2})\)")
# Local and English names of the same town.
_PLACE_NAME_GROUPS: tuple[tuple[str, ...], ...] = (
    ("Genova", "Genoa", "Gênes", "Genua"),
    ("Torino", "Turin"),
    ("Milano", "Milan", "Mailand"),
    ("Napoli", "Naples", "Neapel"),
    ("Roma", "Rome", "Rom"),
    ("Firenze", "Florence", "Florenz"),
    ("Venezia", "Venice", "Venedig", "Venise"),
    ("Livorno", "Leghorn"),
    ("Padova", "Padua"),
    ("Mantova", "Mantua"),
    ("Sampierdarena", "San Pier d'Arena", "San Pier d’Arena"),
    ("Sicilia", "Sicily"),
    ("Sardegna", "Sardinia"),
    ("Athina", "Athens", "Athènes", "Athen"),
    ("Lefkosia", "Nicosia"),
    ("München", "Munich"),
    ("Köln", "Cologne"),
    ("Wien", "Vienna", "Vienne"),
    ("Praha", "Prague", "Prag"),
    ("Lisboa", "Lisbon", "Lisbonne"),
)
_PLACE_GROUP_BY_FORM = {
    _norm(form): group for group in _PLACE_NAME_GROUPS for form in group
}
# Place words that are not towns (cemetery chapels and the like).
_NOT_TOWN = re.compile(
    r"\b(cappella|cimitero|cemetery|chiesa|church|parrocchia|parish|ospedale|"
    r"hospital|same place|same house|battezz\w*)\b",
    re.IGNORECASE,
)


def _place_parts(place: str) -> list[str]:
    """Return the comma-separated parts of a place, without empty ones."""
    return [p.strip() for p in str(place or "").split(",") if p.strip()]


def _is_european(place: str) -> bool:
    """Return True when a place string is recognisably in Europe."""
    parts = _place_parts(place)
    for part in parts[1:]:
        plain = _norm(re.sub(r"\(.*?\)", " ", part))
        if plain in _NON_EUROPEAN or any(
            w in _NON_EUROPEAN for w in plain.split()[-1:]
        ):
            if plain not in _EUROPEAN_COUNTRIES:
                return False
    for code in _PROVINCE_CODE.findall(str(place or "")):
        if code in _ITALIAN_PROVINCE_CODES:
            return True
    for note in re.findall(r"\(([^)]*)\)", str(place or "")):
        if _norm(note) in _EUROPEAN_COUNTRIES:
            return True
    for part in _place_parts(place):
        plain = _norm(re.sub(r"\(.*?\)", " ", part))
        if plain in _EUROPEAN_COUNTRIES or plain in _ITALIAN_AREAS:
            return True
        if plain in _ENGLISH_COUNTIES:
            return True
        first_word = plain.split(" ")[0] if plain else ""
        if first_word in _ITALIAN_AREAS and first_word not in ("roma", "rome"):
            return True
    return False


def has_european_place(places: list[str]) -> bool:
    """Return True when any of the person's places is in Europe."""
    return any(_is_european(p) for p in places or [])


def european_towns(places: list[str]) -> list[str]:
    """
    Return the towns of the person's European places, most specific first:
    the first part of each place, without province codes or notes
    ("Camogli (GE)" -> "Camogli"; "Genova Nervi" -> that, then
    "Genova" and "Nervi"). Places that are only a country give no
    town.
    """
    towns: list[str] = []

    def add(town: str) -> None:
        """
        Add a town unless it is a country or already listed.
        """
        town = re.sub(r"\s+", " ", town).strip(" .,;:-")
        if (
            len(town) > 2
            and not _NOT_TOWN.search(town)
            and _norm(town) not in _EUROPEAN_COUNTRIES
            and _norm(town) not in {_norm(t) for t in towns}
        ):
            towns.append(town)

    for place in places or []:
        if not _is_european(place):
            continue
        parts = _place_parts(place)
        if not parts:
            continue
        first = parts[0].split("(")[0]
        first = _NOT_TOWN.split(first)[0]
        first = re.split(r"\bper\b", first)[0]
        add(first)
        words = first.split()
        if len(words) > 1 and _norm(words[0]) in _ITALIAN_AREAS:
            add(words[0])
            add(" ".join(words[1:]))
    return towns


def place_forms(town: str) -> list[str]:
    """Return a town's name followed by its other-language names."""
    group = _PLACE_GROUP_BY_FORM.get(_norm(town))
    if not group:
        return [town]
    return [town] + [f for f in group if _norm(f) != _norm(town)]


def _mentioned_town(text: str, towns: list[str]) -> str:
    """Return the first of the towns (in any language) the text names, or ''."""
    plain = _norm(text)
    for town in towns:
        for form in place_forms(town):
            if re.search(rf"\b{re.escape(_norm(form))}\b", plain):
                return town
    return ""


# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
@dataclass
class Candidate:
    """A person named in a Europeana item."""

    given: str = ""
    middle: str = ""
    surname: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    role: str = ""
    source: str = ""
    place: str = ""

    def display(self) -> str:
        """Return name formatted as 'Surname, Given Middle'."""
        given = " ".join(part for part in (self.given, self.middle) if part)
        if self.surname and given:
            return f"{self.surname}, {given}"
        return self.surname or given


# ------------------------------------------------------------
#
# MatchResult
#
# ------------------------------------------------------------
@dataclass
class MatchResult:
    """Confidence and details of a candidate match."""

    score: float = 0.0
    candidate: Candidate | None = None
    compared_years: bool = False
    note: str = ""
    reasons: list[str] = field(default_factory=list)
    place: str = ""


def _clean_words(text: str) -> list[str]:
    """Split text into words, removing honorifics and stray punctuation."""
    raw = [w.strip(".,'\"();:[]") for w in text.split()]
    cleaned: list[str] = []
    for w in raw:
        if not w or not any(c.isalpha() for c in w):
            continue
        low = w.casefold().strip(".")
        if low in _TITLES or low in _SUFFIXES:
            continue
        cleaned.append(w)
    return cleaned


def extract_year_from_text(text: str) -> int | None:
    """Return the first calendar year found in text."""
    match = _YEARS.search(text)
    return int(match.group(1)) if match else None


def _parse_candidate_from_words(
    words: list[str], role: str = "subject", source: str = "title"
) -> Candidate | None:
    """Build a Candidate from clean name tokens."""
    if not words or len(words) > 5:
        return None
    if len(words) == 1:
        return Candidate(surname=words[0], role=role, source=source)
    if len(words) == 2:
        return Candidate(given=words[0], surname=words[1], role=role, source=source)
    return Candidate(
        given=words[0],
        middle=" ".join(words[1:-1]),
        surname=words[-1],
        role=role,
        source=source,
    )


def _candidate_from_creator(creator: str) -> Candidate | None:
    """
    Build a Candidate from a creator, which catalogues usually write
    surname first ("Rossi, Luigi"); without a comma it is read given first.
    Dates in the creator ("Rossi, Luigi, 1880-1950") become life years.
    """
    years = _YEAR_RANGE.search(creator)
    text = _YEARS.sub(" ", _YEAR_RANGE.sub(" ", creator))
    cand: Candidate | None
    if "," in text:
        surname_part, given_part = text.split(",", 1)
        surname_words = _clean_words(surname_part)
        given_words = _clean_words(given_part)
        if not surname_words or not given_words or len(surname_words) > 3:
            return None
        cand = Candidate(
            given=given_words[0],
            middle=" ".join(given_words[1:3]),
            surname=" ".join(surname_words),
            role="creator",
            source="creator",
        )
    else:
        cand = _parse_candidate_from_words(
            _clean_words(text), role="creator", source="creator"
        )
    if cand is not None and years:
        cand.birth_year, cand.death_year = int(years.group(1)), int(years.group(2))
    return cand


_NAME_WORD = r"[A-ZÀ-ÖØ-Þ][\w'’\-]+"
_HEADLINE = re.compile(
    r"(?i:\b(?:portrait|photograph|photo|picture|painting|papers|letters?|"
    r"correspondence|memoirs?|biography|ritratto|fotografia|foto|lettera|"
    r"lettere|carteggio|memorie|biografia|portrait|photographie|lettre|"
    r"lettres|bildnis|porträt|brief|briefe|retrato|carta|cartas)\s+"
    r"(?:of|de|di|del|della|des|du|von|van|d'|d’)\s*)"
    rf"({_NAME_WORD}(?:\s+{_NAME_WORD}){{1,3}})"
)


# Words after which a capitalised word is a place, not a surname
# ("Isola di Capraia", "Fontana di Trevi", "Monte del Lago").
_PLACE_LINKS = r"(?:di|del|della|dello|dei|degli|delle|d'|d’|de|du|des|da|dal|dalla)"
# An initial before a surname ("G. Rossi").
_INITIAL = re.compile(r"\b([A-ZÀ-ÖØ-Þ])\.\s*$")
# A firm before a surname: a lithographer, printer or publisher ("lit.
# Isola", "Tipografia Rossi") is a business, not the person.
_FIRM = re.compile(
    r"(?i:\b(?:lit|lith|litog|litogr|tip|typ|stab|ed|edit|"
    r"litografia|lithographie|tipografia|typographie|stabilimento|"
    r"editore|editeur|éditeur|verlag|druck|druckerei)\.?\s*)$"
)


def _bare_surname_mentions(text: str, surname: str, given: str) -> int:
    """
    Count the places the surname may stand for the target alone: written
    with a capital, not part of a place name ("Isola di Capraia") and not
    after another person's initial ("G. Isola" for a target named Angela).
    Surnames that are also ordinary words ("isola", "fontana") are only
    counted where they look like a name.
    """
    count = 0
    pat = re.compile(rf"\b{re.escape(surname)}\b(?!\s+{_PLACE_LINKS}\b)", re.I)
    for match in pat.finditer(text):
        if not match.group(0)[0].isupper():
            continue
        before = text[: match.start()]
        if _FIRM.search(before):
            continue
        initial = _INITIAL.search(before)
        if initial and given and _norm(initial.group(1)) != _norm(given[:1]):
            continue
        count += 1
    return count


def _neighbour_given(text: str, surname: str, places: list[str] | None = None) -> str:
    """
    Return a given name written next to the surname in the text ("Angelo
    Rossi", "Rossi, Angelo", "ROSSI Angelo"), or '' when there is none.
    """
    pat = re.compile(
        rf"(?:\b({_NAME_WORD})\s+{re.escape(surname)}\b)"
        rf"|(?:\b{re.escape(surname)},?\s+({_NAME_WORD}))",
        re.IGNORECASE,
    )
    for match in pat.finditer(text):
        word = (match.group(1) or match.group(2) or "").strip()
        if not word or not word[0].isupper():
            continue
        low = word.casefold().strip(".")
        if low in _NOT_GIVEN or low in _TITLES or _norm(word) == _norm(surname):
            continue
        # "Isola, Genova": a town, not a given name.
        if any(
            _norm(word) == _norm(form)
            for town in places or []
            for form in place_forms(town)
        ):
            continue
        return word
    return ""


def candidates_from_record(
    parsed: dict[str, Any], query: RecordQuery | None = None
) -> list[Candidate]:
    """
    Extract candidate persons named in the Europeana item.

    Parses titles, creators, and descriptions. A name is only ever taken
    from the record: when the record shares just the target's surname, the
    candidate gets the given name written next to it, or none.
    """
    found: list[Candidate] = []
    seen: set[tuple[str, str, str]] = set()

    def add_candidate(cand: Candidate | None) -> None:
        """
        Add a candidate unless it has no name or is already found.
        """
        if cand is None:
            return
        key = (cand.given.casefold(), cand.middle.casefold(), cand.surname.casefold())
        if not any(key):
            return
        if key not in seen:
            seen.add(key)
            found.append(cand)

    title = str(parsed.get("title") or "")
    descriptions = [str(d) for d in (parsed.get("description") or []) if str(d).strip()]
    combined_text = f"{title} {' '.join(descriptions)}"

    yr_m = _YEAR_RANGE.search(combined_text)
    birth_yr = int(yr_m.group(1)) if yr_m else None
    death_yr = int(yr_m.group(2)) if yr_m else None

    countries = parsed.get("country") or []
    place_str = ", ".join(str(c) for c in countries if str(c).strip())

    # The target's own name, in any language and in either order.
    if query is not None:
        forms = given_name_forms(query.given, query.middle)
        for other in getattr(query, "other_givens", []) or []:
            forms += [f for f in given_name_forms(other) if f not in forms]
        for surname in query.surnames:
            surname = (surname or "").strip()
            if not surname:
                continue
            for form in forms:
                given_first = rf"\b{re.escape(form)}(?:\s+({_NAME_WORD}))?\s+{re.escape(surname)}\b"
                surname_first = rf"\b{re.escape(surname)},?\s+{re.escape(form)}\b"
                hit = re.search(given_first, combined_text, re.IGNORECASE)
                if hit is None:
                    hit = re.search(surname_first, combined_text, re.IGNORECASE)
                if hit is None:
                    continue
                middle = ""
                if hit.re.pattern == given_first and hit.groups() and hit.group(1):
                    if _norm(hit.group(1)) != _norm(surname):
                        middle = hit.group(1)
                add_candidate(
                    Candidate(
                        given=form.split()[0] if " " in form else form,
                        middle=middle
                        or (" ".join(form.split()[1:]) if " " in form else ""),
                        surname=surname,
                        birth_year=birth_yr,
                        death_year=death_yr,
                        role="subject",
                        source="match",
                        place=place_str,
                    )
                )
                break

    # "Portrait of Johann Sebastian Bach", "Ritratto di Luigi Rossi"
    for m in _HEADLINE.finditer(combined_text):
        words = _clean_words(m.group(1))
        headline_cand = _parse_candidate_from_words(
            words, role="subject", source="title"
        )
        if headline_cand:
            headline_cand.place = place_str
            if birth_yr:
                headline_cand.birth_year = birth_yr
            if death_yr:
                headline_cand.death_year = death_yr
            add_candidate(headline_cand)

    # Creators
    org_words = {
        "museum",
        "museo",
        "musée",
        "archive",
        "archives",
        "archivio",
        "library",
        "biblioteca",
        "bibliothèque",
        "nationale",
        "nazionale",
        "national",
        "rijksmuseum",
        "gallery",
        "galleria",
        "association",
        "associazione",
        "society",
        "società",
        "church",
        "chiesa",
        "department",
        "studio",
        "fratelli",
        "unknown",
        "anonimo",
        "anonymous",
        "ignoto",
    }
    for creator in parsed.get("creators") or []:
        if any(w.casefold() in org_words for w in _clean_words(creator)):
            continue
        c_cand = _candidate_from_creator(creator)
        if c_cand is not None and c_cand.given and c_cand.surname:
            c_cand.place = place_str
            add_candidate(c_cand)

    # Another person (or only the family) with the target's surname.
    if query is not None:
        for s in query.surnames:
            if not s or not re.search(rf"\b{re.escape(s)}\b", combined_text, re.I):
                continue
            neighbour = _neighbour_given(
                combined_text, s, european_towns(list(query.places or []))
            )
            if not neighbour and (
                # The record names someone else of the family ("Isola,
                # Giuseppe"): a bare "Isola" in it is most likely them.
                any(c.given and _norm(c.surname) == _norm(s) for c in found)
                or not _bare_surname_mentions(combined_text, s, query.given)
            ):
                continue
            add_candidate(
                Candidate(
                    given=neighbour,
                    surname=s,
                    birth_year=birth_yr,
                    death_year=death_yr,
                    role="surname" if not neighbour else "subject",
                    source="item",
                    place=place_str,
                )
            )

    return found


def record_candidate(
    candidate: Candidate, query: RecordQuery | None = None
) -> RecordCandidate:
    """
    Convert Candidate into the shared GWizard RecordCandidate model. With
    ``query``, a given name that is the target's in another language
    ("Louis" for "Luigi"), or one of the target's other first names, is
    written in the tree's form, so shared scoring counts it as the same name.
    """
    given = candidate.given
    middle = candidate.middle
    if query is not None and query.given and given:
        double = f"{given} {middle}".strip()
        tree_double = f"{query.given} {query.middle}".strip()
        if (
            middle
            and query.middle
            and same_given_name(double, tree_double)
            and _norm(double) != _norm(tree_double)
        ):
            given, middle = query.given, query.middle
        elif same_given_name(given, query.given) and _norm(given) != _norm(query.given):
            given = query.given
        elif not middle and same_given_name(given, tree_double):
            given, middle = query.given, query.middle
        elif any(
            same_given_name(given, other)
            for other in getattr(query, "other_givens", []) or []
        ):
            given = query.given
    return RecordCandidate(
        given=given,
        middle=middle,
        surnames=[candidate.surname] if candidate.surname else [],
        birth_years=year_range(candidate.birth_year),
        death_years=year_range(candidate.death_year),
        maiden_from_middle=True,
    )


def _item_year(parsed: dict[str, Any] | None) -> int | None:
    """Return the item's year, if the record has one."""
    if not parsed:
        return None
    year = parsed.get("year")
    try:
        return int(year) if year else None
    except (TypeError, ValueError):
        return None


def _record_text(parsed: dict[str, Any] | None) -> str:
    """Return the record's title, description and creators as one text."""
    if not parsed:
        return ""
    parts = [str(parsed.get("title") or "")]
    parts += [str(d) for d in parsed.get("description") or []]
    parts += [str(c) for c in parsed.get("creators") or []]
    parts += [str(p) for p in parsed.get("place_labels") or []]
    return " ".join(parts)


def _judge(
    query: RecordQuery, candidate: Candidate, parsed: dict[str, Any] | None
) -> MatchResult:
    """Score one candidate, with the reasons behind the score."""
    rec_cand = record_candidate(candidate, query)
    res: RecordScore = score_record(query, rec_cand)
    score = res.score
    reasons: list[str] = []
    if candidate.given and _norm(rec_cand.given) != _norm(candidate.given):
        found = " ".join(p for p in (candidate.given, candidate.middle) if p)
        reasons.append(_("%s is the same name") % found)
    if query.given and not candidate.given:
        score = min(score, SURNAME_ONLY_CAP)
        reasons.append(_("surname only"))
    elif query.given and not _same_person_given(query, rec_cand.given):
        score = min(score, OTHER_GIVEN_CAP)
        reasons.append(_("another given name"))
    item_year = _item_year(parsed)
    if (
        item_year
        and query.birth_year
        and item_year < query.birth_year - OLDER_RECORD_MARGIN
    ):
        score *= OLDER_RECORD_FACTOR
        reasons.append(_("record dated %d, before birth") % item_year)
    place = ""
    towns = european_towns(list(getattr(query, "places", []) or []))
    if towns and parsed is not None:
        place = _mentioned_town(_record_text(parsed), towns)
        if place and score > 0 and score > OTHER_GIVEN_CAP:
            score = min(100.0, score + PLACE_BONUS)
            reasons.append(_("names %s") % place)
    return MatchResult(
        round(score, 1), candidate, res.compared_years, reasons=reasons, place=place
    )


def _same_person_given(query: RecordQuery, given: str) -> bool:
    """
    Return True unless ``given`` is clearly another person's first name. An
    initial counts when its letter is right ("A." for Angela).
    """
    word = given.strip(".")
    names = [query.given, f"{query.given} {query.middle}".strip()]
    if len(word) == 1:
        return _norm(word) == _norm(query.given[:1])
    return any(same_given_name(word, name) for name in names)


def score_candidate(
    query: RecordQuery, candidate: Candidate, parsed: dict[str, Any] | None = None
) -> tuple[float, bool]:
    """
    Score candidate against the query (0.0 to 100.0). With ``parsed`` (the
    record), the record's date and places count too (see best_match).
    """
    result = _judge(query, candidate, parsed)
    return result.score, result.compared_years


def best_match(query: RecordQuery, parsed: dict[str, Any]) -> MatchResult:
    """
    Return the highest scoring match between target query and the record.

    Beyond the shared name and year scoring: a given name in another
    language counts as the same name, a record naming only the surname
    scores at most SURNAME_ONLY_CAP, one dated before the person's birth is
    marked down, and one naming the person's European town scores
    PLACE_BONUS more.
    """
    candidates = candidates_from_record(parsed, query=query)
    if not candidates:
        return MatchResult(0.0, None, False, _("No name recognized"))

    best = MatchResult(0.0, None, False)
    for cand in candidates:
        result = _judge(query, cand, parsed)
        if best.candidate is None or result.score > best.score:
            best = result
    return best


def match_reasons(result: MatchResult) -> str:
    """Return why a match scored as it did, for showing beside the record."""
    if result.candidate is None:
        return result.note
    parts = [_("Record names: %s") % result.candidate.display()]
    if not result.compared_years:
        parts.append(_("no dates to compare"))
    parts.extend(result.reasons)
    return "; ".join(parts)


def match_text(result: MatchResult) -> str:
    """Format match score for display."""
    if result.candidate is None:
        return result.note or "-"
    if result.score <= 0:
        return _("No match")
    pct = f"{int(round(result.score))}%"
    flags: list[str] = []
    if not result.candidate.given:
        flags.append(_("surname only"))
    elif not result.compared_years:
        flags.append(_("name only"))
    if result.place:
        flags.append(result.place)
    return f"{pct} ({', '.join(flags)})" if flags else pct
