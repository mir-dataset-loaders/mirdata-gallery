"""What every card in cards/ must look like: the format the gallery page is built from.

check_card() and check_stats() hold the rules, one assert each, and run on every
committed card. Edit this file when the format changes.
"""

import os
import re

import pytest

import card_utils

CARDS_DIR = os.path.join(os.path.dirname(__file__), "..", "cards")
CARD_FILES = sorted(f for f in os.listdir(CARDS_DIR) if f.endswith(".yaml"))

FIELDS = [
    "name",
    "summary",
    "annotations",
    "tasks",
    "availability",
    "size",
    "stats",
    "summary_hash",
    "availability_hash",
    "bibtex",
    "license",
]
# The card's annotations field: mirdata's annotation types plus a few labels
# that are not classes. Each one has a colour in docs/_static/css/type-colours.css.
CARD_TYPES = {
    "BeatData",
    "ChordData",
    "EventData",
    "EventDataExtended",
    "F0Data",
    "Genre",
    "Instrument",
    "KeyData",
    "LyricData",
    "MultiF0Data",
    "NoteData",
    "SectionData",
    "TempoData",
}
# The card's tasks field: the tasks of the annotation types, plus Source
# Separation for a multitrack loader. Combine mode merges them by name.
CARD_TASKS = {
    "Beat Tracking",
    "Chord Recognition",
    "Instrument Recognition",
    "Key Estimation",
    "Lyrics Transcription",
    "Lyrics-to-Audio Alignment",
    "Melody Extraction",
    "Multi-pitch Estimation",
    "Music Structure Analysis",
    "Music Transcription",
    "Source Separation",
    "Tempo Estimation",
}
STATUSES = {"ok", "incomplete", "needs_local", "error"}
AVAILABILITY_PARTS = {"audio", "annotations"}
AVAILABILITY_LABELS = {"public", "on request", "not available", "unknown"}
MODES = {"remote", "local"}
NAME = re.compile(r"[a-z0-9_]+")
SHA256 = re.compile(r"[0-9a-f]{64}")
SAMPLE_RATE = re.compile(r"\d+(\.\d+)?k")
GRID_KEYS = {"unit", "width", "counts"}
CRASHED_PART = {"status", "error"}
DATASET_ERROR = {"computed", "error"}
STATS_KEYS = {"computed", "audio", "annotations"}
AUDIO_FIELDS = {
    "status",
    "problems",
    "n_tracks",
    "n_audio_files",
    "total_seconds",
    "sample_rates",
    "durations",
}
ANNOTATION_FIELDS = {
    "status",
    "problems",
    "n_tracks",
    "n_tracks_loaded",
    "tracks_with",
    "annotations",
    "skipped",
    "n_missing_files",
    "track_errors",
    "annotation_errors",
}
# The fields of an annotation entry, by type, besides type, n_tracks,
# n_annotations and the optional parts.
COUNTS, GRID, POINTS = "counts", "grid", "points"
ENTRY_FIELDS = {
    "BeatData": {
        "tempo_from_beats": GRID,
        "tempo_changes": POINTS,
        "meter": COUNTS,
        "meter_changes": COUNTS,
    },
    "ChordData": {"labels": COUNTS, "qualities": COUNTS},
    "EventData": {"events": COUNTS},
    "EventDataExtended": {"events": COUNTS},
    "F0Data": {"frequencies": GRID},
    "Instrument": {"instruments": COUNTS},
    "KeyData": {"keys": COUNTS, "modes": COUNTS},
    "LyricData": {"lyric_unit": COUNTS, "lyrics_per_track": GRID},
    "MultiF0Data": {"frequencies": GRID, "polyphony": COUNTS},
    "NoteData": {"pitches": GRID},
    "SectionData": {"sections_per_annotation": GRID, "section_interval_seconds": GRID},
    "TempoData": {"tempo": GRID},
}


def is_count(value):
    """A whole number >= 0 (and not True or False, which are ints in Python)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def check_text(text, field):
    assert isinstance(text, str) and text.strip(), f"{field} should be non-empty text"
    trailing = [line for line in text.splitlines() if line != line.rstrip()]
    assert not trailing, f"{field}: no line should end in spaces (breaks the | style)"


def check_counts(value, where):
    assert isinstance(value, dict), f"{where} should be {{label: count}}"
    whole = all(is_count(n) for n in value.values())
    assert whole, f"{where} should count whole numbers >= 0"


def check_annotation_errors(value):
    """Check a card's annotation_errors field.

    Args:
        value (dict): {property: {"n_tracks", "logs"}}, each log an
            {"error", "n_tracks"}, with the log counts adding up to n_tracks

    """
    assert isinstance(value, dict), "annotation_errors should be {property: errors}"
    for prop, failed in value.items():
        where = f"annotation_errors {prop}"
        keys = isinstance(failed, dict) and set(failed) == {"n_tracks", "logs"}
        assert keys, f"{where} should hold n_tracks and logs"
        assert is_count(failed["n_tracks"]), f"{where} n_tracks should be a count"
        for message in failed["logs"]:
            keys = set(message) == {"error", "n_tracks"}
            assert keys, f"{where}: each log should hold error and n_tracks"
            text = isinstance(message["error"], str) and message["error"].strip()
            assert text, f"{where}: each error should be non-empty text"
            assert is_count(message["n_tracks"]), f"{where}: each n_tracks a count"
        total = sum(message["n_tracks"] for message in failed["logs"])
        adds_up = total == failed["n_tracks"]
        assert adds_up, f"{where}: the log counts should add up to n_tracks"


def check_grid(value, where):
    if value is None:
        return  # no values to count, e.g. no track with two beats
    assert set(value) == GRID_KEYS, f"{where} should be {{unit, width, counts}}"
    assert isinstance(value["unit"], str), f"{where} unit should be text"
    width = value["width"]
    positive = isinstance(width, (int, float)) and width > 0
    assert positive, f"{where} width should be a number > 0"
    starts = list(value["counts"])
    increasing = all(a < b for a, b in zip(starts, starts[1:]))
    assert increasing, f"{where} bins should be sorted, lowest first"
    on_grid = all(abs(s / width - round(s / width)) < 1e-9 for s in starts)
    assert on_grid, f"{where} bins should start on multiples of the width"
    filled = all(is_count(n) and n > 0 for n in value["counts"].values())
    assert filled, f"{where} counts should be whole numbers > 0 (empty bins left out)"


def check_points(value, where):
    if value is None:
        return  # no values to plot, e.g. no track with two beats
    two = isinstance(value, dict) and len(value) == 2
    assert two, f"{where} should be two lists, {{x: [...], y: [...]}}"
    lists = list(value.values())
    filled = all(isinstance(v, list) and v for v in lists)
    assert filled, f"{where} should hold two non-empty lists"
    numbers = all(
        isinstance(n, (int, float)) and not isinstance(n, bool)
        for v in lists
        for n in v
    )
    assert numbers, f"{where} lists should be numbers"
    paired = len(lists[0]) == len(lists[1])
    assert (
        paired
    ), f"{where} lists should be the same length: the i-th of each is a point"


def check_entry(prop, entry):
    where = f"annotations.{prop}"
    ann_type = entry.get("type")
    assert ann_type in ENTRY_FIELDS, f"{where} type should be a mirdata annotation type"
    fields = ENTRY_FIELDS[ann_type]
    expected = {"type", "n_tracks", "n_annotations", *fields}
    has_fields = set(entry) - {"parts"} == expected
    assert has_fields, f"{where} should have the fields of {ann_type}"
    assert is_count(entry["n_tracks"]), f"{where} n_tracks should be a count"
    enough = entry["n_annotations"] >= entry["n_tracks"]
    assert enough, f"{where} should have at least one annotation per track"
    if "parts" in entry:
        check_counts(entry["parts"], f"{where}.parts")
    checks = {COUNTS: check_counts, GRID: check_grid, POINTS: check_points}
    for field, kind in fields.items():
        checks[kind](entry[field], f"{where}.{field}")


def check_part(part, value, fields):
    assert value.get("status") in STATUSES, f"{part} status should be one of {STATUSES}"
    if value["status"] == "error":
        only_error = set(value) == CRASHED_PART
        assert only_error, f"a crashed {part} should hold only status and error"
        return False
    assert set(value) == fields, f"{part} should have exactly its fields"
    problems = value["problems"]
    assert isinstance(problems, list), f"{part} problems should be a list"
    needs_local = value["status"] == "needs_local"
    matches = needs_local == bool(problems)
    assert matches, f"{part} should be needs_local exactly when it has problems"
    return True


def check_card(card, name):
    """The rules for the card's fields; check_stats() has those of its stats field."""
    assert list(card) == FIELDS, f"a card should have exactly {FIELDS}, in this order"
    assert card["name"] == name, "name should be the file name without .yaml"
    assert NAME.fullmatch(name), "name should be lowercase letters, digits and _"
    check_text(card["license"], "license")
    types = card["annotations"]
    assert isinstance(types, list), "annotations should be a list (empty when none)"
    unknown = set(types) - CARD_TYPES
    assert not unknown, f"annotations should only use known types, not {unknown}"
    in_order = types == sorted(set(types))
    assert in_order, "annotations should be sorted, without duplicates"
    tasks = card["tasks"]
    assert isinstance(tasks, list), "tasks should be a list (empty when none)"
    unknown = set(tasks) - CARD_TASKS
    assert not unknown, f"tasks should only use known names, not {unknown}"
    in_order = tasks == sorted(set(tasks))
    assert in_order, "tasks should be sorted, without duplicates"
    check_text(card["bibtex"], "bibtex")
    assert re.search(
        r"^\s*@\w+\s*\{", card["bibtex"], re.M
    ), "bibtex should hold at least one BibTeX entry"
    check_text(card["summary"], "summary")
    hashed = str(card["summary_hash"])
    assert SHA256.fullmatch(hashed), "summary_hash should be a SHA-256"
    labels = card["availability"]
    assert isinstance(labels, dict), "availability should be a dict"
    parts = set(labels)
    assert parts == AVAILABILITY_PARTS, "availability should have audio and annotations"
    unknown = set(labels.values()) - AVAILABILITY_LABELS
    assert not unknown, f"availability should only use known labels, not {unknown}"
    size = card["size"]
    # null until the card gets a size: a new card starts with none
    is_bytes = type(size) is int and size > 0
    assert size is None or is_bytes, "size should be a positive number of bytes, or null"
    hashed = str(card["availability_hash"])
    assert SHA256.fullmatch(hashed), "availability_hash should be a SHA-256"
    assert isinstance(card["stats"], dict), "stats should be computed"


def check_durations(audio):
    """total_seconds, sample_rates and durations: all null when the index has none."""
    seconds, rates, durations = (
        audio["total_seconds"],
        audio["sample_rates"],
        audio["durations"],
    )
    if seconds is None:
        none = rates is None and durations is None
        assert none, "total_seconds, sample_rates and durations should be null together"
        return
    positive = isinstance(seconds, (int, float)) and seconds >= 0
    assert positive, "total_seconds should be a number >= 0"
    assert seconds == round(seconds, 1), "total_seconds should have one decimal at most"
    check_counts(rates, "sample_rates")
    labelled = all(SAMPLE_RATE.fullmatch(label) for label in rates)
    assert labelled, "sample_rates should be labelled like 44.1k"
    assert durations is not None, "durations should not be null when there is a total"
    check_grid(durations, "durations")
    same = sum(rates.values()) == sum(durations["counts"].values())
    assert same, "sample_rates and durations should count the same tracks"
    within = sum(rates.values()) <= audio["n_tracks"]
    assert within, "no more tracks should have a duration than there are"


def check_stats(stats):
    computed = stats.get("computed") or {}
    assert computed.get("mode") in MODES, f"computed.mode should be one of {MODES}"
    index = computed.get("index")
    assert isinstance(index, str), "computed.index should be the index checksum"
    if "error" in stats:
        only_error = set(stats) == DATASET_ERROR
        assert only_error, "a dataset error should hold only computed and the error"
        return
    assert set(stats) == STATS_KEYS, "stats should hold computed, audio and annotations"

    audio = stats["audio"]
    if check_part("audio", audio, AUDIO_FIELDS):
        assert is_count(audio["n_tracks"]), "audio n_tracks should be a count"
        assert is_count(audio["n_audio_files"]), "audio n_audio_files should be a count"
        check_durations(audio)

    ann = stats["annotations"]
    if check_part("annotations", ann, ANNOTATION_FIELDS):
        for key in ("n_tracks", "n_tracks_loaded", "n_missing_files"):
            assert is_count(ann[key]), f"annotations {key} should be a count"
        failed = ann["track_errors"]
        keys = isinstance(failed, dict) and set(failed) == {"n_tracks", "logs"}
        assert keys, "track_errors should hold n_tracks and logs"
        loaded = ann["n_tracks_loaded"] <= ann["n_tracks"]
        assert loaded, "no more tracks should load than there are"
        check_counts(ann["tracks_with"], "tracks_with")
        check_annotation_errors(ann["annotation_errors"])
        assert isinstance(ann["skipped"], dict), "skipped should be {property: why}"
        for prop, entry in ann["annotations"].items():
            check_entry(prop, entry)


@pytest.mark.parametrize("filename", CARD_FILES)
def test_card(filename):
    card = card_utils.read_card(os.path.join(CARDS_DIR, filename))
    check_card(card, filename.removesuffix(".yaml"))


@pytest.mark.parametrize("filename", CARD_FILES)
def test_card_stats(filename):
    card = card_utils.read_card(os.path.join(CARDS_DIR, filename))
    check_stats(card["stats"])
