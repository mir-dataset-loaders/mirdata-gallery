"""Sphinx extension: render the mirdata dataset gallery straight from the cards.

Usage in an .rst file::

    .. dataset-gallery:: ../cards

The argument is the directory holding one YAML card per dataset, relative to
the current document. Each card becomes a section, the dataset's panel: its
title, an overview (the summary), an "At a glance" box, the statistics (the
plots' data, which charts.js draws as SVG bar charts), and the BibTeX
citation. gallery.js arranges the sections into the filterable gallery,
the files in _static/css style them.

Every card is registered as a dependency of the page, and the directory is
snapshotted, so editing, adding or removing a card makes Sphinx re-read the
page on the next incremental build without needing ``-E``.
"""

import html
import json
import os
import textwrap

import yaml
from docutils import nodes
from docutils.statemachine import StringList, string2lines
from sphinx.util import logging
from sphinx.util.docutils import SphinxDirective
from sphinx.util.nodes import nested_parse_with_titles

logger = logging.getLogger(__name__)

# The plotted fields of each type, in order, with titles; a counts field not listed is not plotted
PLOT_FIELDS = {
    "audio": {"durations": "Track duration", "sample_rates": "Sample rate"},
    "BeatData": {
        "tempo_from_beats": "Tempo",
        "tempo_changes": "Tempo changes",
        "meter": "Meter",
        "meter_changes": "Meter changes",
    },
    "ChordData": {"labels": "Chords"},
    "EventData": {"events": "Events"},
    "F0Data": {"frequencies": "Pitch (F0)"},
    "Instrument": {"instruments": "Instruments"},
    "KeyData": {"keys": "Keys"},
    "LyricData": {"lyric_unit": "Lyric unit", "lyrics_per_track": "Lyrics per track"},
    "MultiF0Data": {"frequencies": "Pitches (multi-F0)", "polyphony": "Notes at once"},
    "NoteData": {"pitches": "Note pitch"},
    "SectionData": {
        "sections_per_annotation": "Sections per track",
        "section_interval_seconds": "Section length",
    },
    "TempoData": {"tempo": "Tempo"},
}

CIRCLE_FIELDS = {("ChordData", "labels"): "chords", ("KeyData", "keys"): "keys"}

# Counts of whole numbers: a bar per number below last, the rest in one "≥ last" bar (noun: hover, unit: axis)
NUMBER_FIELDS = {
    ("BeatData", "meter_changes"): {
        "last": 5,
        "noun": "change",
        "unit": "changes per track",
    },
}

HIDDEN_PLOT_TYPES = {"EventData", "EventDataExtended"}

# --- Card rendering ----------------------------------------------------------


def render_card(data, fallback_name):
    """Return the RST for one dataset card.

    The title, the panel as raw HTML, the BibTeX dropdown, and the "Try it
    with mirdata" code.
    """
    name = data.get("name", fallback_name)
    panel = "\n".join(
        [
            overview(data),
            at_a_glance(data),
            statistics(data.get("stats")),
            combine_facts(data),
        ]
    )
    card = f"""{name}
{'-' * len(name)}

.. raw:: html

{textwrap.indent(panel, "   ")}
"""

    bibtex = data.get("bibtex")
    if bibtex and bibtex.strip():
        indented_bibtex = textwrap.indent(bibtex.strip(), "      ")
        card += f"""
.. admonition:: BibTeX Citation
   :class: dropdown

   .. code-block:: bibtex

{indented_bibtex}
"""

    card += f"""
.. raw:: html

   <h3 class="panel-heading">Try it with mirdata</h3>

.. code-block:: python
   :class: try-mirdata
   :linenos:

{textwrap.indent(try_it(name, data.get("stats")), "   ")}
"""
    for title, plot_code in try_it_plots(data.get("stats")):
        indented_plot = textwrap.indent(plot_code, "      ")
        card += f"""
.. admonition:: {title}
   :class: dropdown

   .. code-block:: python
      :class: try-mirdata
      :linenos:

{indented_plot}
"""
    return card


def overview(data):
    summary = data.get("summary")
    text = (
        html.escape(summary)
        if summary
        else '<span class="panel-missing">No summary yet.</span>'
    )
    return (
        f'<h3 class="panel-heading">Overview</h3>\n<p class="panel-summary">{text}</p>'
    )


def at_a_glance(data):
    """The box of quick facts, with the annotation tags at the bottom.

    Args:
        data (dict): the card

    Returns:
        str: the box's HTML; "—" marks a missing value

    """
    stats = data.get("stats") or {}
    audio = stats.get("audio") or {}
    tracks = track_count(stats)
    tags = data.get("annotations") or []
    license_text = " ".join((data.get("license") or "").split())

    rows = [
        glance_row("Tracks", f"{tracks:,}" if tracks is not None else None),
        glance_row("Sample rate", ", ".join(audio.get("sample_rates") or {})),
        glance_row("Total duration", duration(audio.get("total_seconds"))),
        # gallery.js replaces the full text with its short license label
        glance_row(
            "License",
            license_text,
            f' data-license="{html.escape(license_text)}"',
        ),
        glance_row("Availability", availability_text(data.get("availability"))),
        glance_row("Size", size_text(data.get("size"))),
        glance_row("Tasks", ", ".join(data.get("tasks") or [])),
    ]
    rows = "\n".join(rows)
    tag_html = "\n".join(
        f'<code data-ann="{html.escape(t)}">{html.escape(t)}</code>' for t in tags
    )
    return f"""<div class="panel-box">
<div class="box-title">At a glance</div>
<div class="glance-grid">
{rows}
</div>
<div class="box-title">Annotation types</div>
<div class="glance-tags">
{tag_html or "—"}
</div>
</div>"""


def availability_text(labels):
    """The Availability row's value: "Audio: Not available · Annotations: Public".

    Args:
        labels (dict or None): the card's availability field

    Returns:
        str or None: the text; None when the card has no availability

    """
    if not labels:
        return None
    return " · ".join(
        f"{part.capitalize()}: {labels[part].capitalize()}"
        for part in ("audio", "annotations")
    )


def track_count(stats):
    """The number of tracks: the audio's count, else the annotations' (None when unknown)."""
    audio = stats.get("audio") or {}
    return audio.get("n_tracks", (stats.get("annotations") or {}).get("n_tracks"))


def combine_facts(data):
    """What Combine mode (combine-panel.js, combine.js) adds up from this card, as JSON on a hidden element.

    The numbers behind the At a glance rows (None where the row shows "—"),
    the tasks, and the notes the Statistics box shows.
    """
    stats = data.get("stats") or {}
    audio = stats.get("audio") or {}
    facts = {
        "tracks": track_count(stats),
        "seconds": audio.get("total_seconds") or None,
        "sample_rates": audio.get("sample_rates") or None,
        "size": data.get("size") or None,
        "tasks": data.get("tasks") or [],
        "notes": stats_notes(data.get("stats")),
    }
    return f'<div class="panel-facts" hidden data-facts="{html.escape(json.dumps(facts))}"></div>'


def glance_row(label, value, value_attributes=""):
    return (
        f'<div class="glance-row"><span class="glance-label">{label}</span>'
        f'<span class="glance-value"{value_attributes}>{html.escape(value or "—")}</span></div>'
    )


def duration(seconds):
    """The Total duration row's value: '123,537 hours', '6.7 hours' or '23.6 min'.

    Args:
        seconds (float or None): the total duration

    Returns:
        str or None: whole hours with commas from 1,000 hours up, hours with
            one decimal from one hour up, else minutes; None when unknown

    """
    if not seconds:
        return None
    hours = seconds / 3600
    if round(hours, 1) >= 1000:
        return f"{hours:,.0f} hours"
    if hours >= 1:
        return f"{hours:.1f} hours"
    return f"{seconds / 60:.1f} min"


SIZE_UNITS = ("B", "kB", "MB", "GB", "TB")


def size_text(size):
    """The Size row's value: '3.3 GB', in decimal units (1 kB = 1000 B).

    Args:
        size (int or None): the card's size field, in bytes

    Returns:
        str or None: the size in the largest unit that keeps it at 1 or more,
            with one decimal; None when the card has no size

    """
    if not size:
        return None
    for unit in SIZE_UNITS:
        if round(size, 1) < 1000 or unit == SIZE_UNITS[-1]:
            break
        size /= 1000
    return f"{size:.1f} {unit}"


def try_it(name, stats):
    """The "Try it with mirdata" code: get a track, then one line per annotation property the stats found.

    No download: it shows what a track gives access to. The lines are grouped
    by type (the order of the annotation tags), A–Z inside a type, each with
    its type as a comment, plus the part names (up to 6) when the
    property holds several annotations.
    Without stats, only the track.
    """
    lines = [
        "import mirdata",
        f'dataset = mirdata.initialize("{name}")',
        "track = dataset.choice_track()",
    ]
    entries = ((stats or {}).get("annotations") or {}).get("annotations") or {}
    access = sorted(
        (entry["type"], f"track.{prop}", list(entry.get("parts") or {}))
        for prop, entry in entries.items()
    )
    if access:
        width = max(len(code) for _, code, _ in access)
        lines.append("")
        for ann_type, code, parts in access:
            comment = ann_type
            if parts:
                more = ", …" if len(parts) > 6 else ""
                comment += f", one per: {', '.join(parts[:6])}{more}"
            lines.append(f"{code.ljust(width)}  # {comment}")
    return "\n".join(lines)


def try_it_plots(stats):
    """Foldable matplotlib examples for meter and tempo annotations."""
    if not stats:
        return []

    annotations = (stats.get("annotations") or {}).get("annotations") or {}
    entries = sorted(annotations.items())
    plots = []

    for prop, entry in entries:
        if entry.get("type") == "BeatData":
            meter_plot = [
                "import matplotlib.pyplot as plt",
                "meters = []",
                "for track_id in dataset.track_ids:",
                f"    beats = dataset.track(track_id).{prop}",
                "    if beats is None or beats.positions is None:",
                "        continue",
                "    if beats.position_unit != \"bar_index\":",
                "        continue",
                "    lengths = []",
                "    last = 0",
                "    for position in beats.positions:",
                "        position = int(position)",
                "        if position <= 0:",
                "            continue",
                "        if last and position <= last:",
                "            lengths.append(int(last))",
                "        last = position",
                "    if last:",
                "        lengths.append(int(last))",
                "    if lengths:",
                "        meter = max(lengths, key=lengths.count)",
                "        meters.append(meter)",
                "meter_counts = {}",
                "for meter in meters:",
                "    meter_counts[meter] = meter_counts.get(meter, 0) + 1",
                'plt.xticks(sorted(meter_counts))',
                'plt.bar(meter_counts.keys(), meter_counts.values())',
                'plt.xlabel("Meter (beats per bar)")',
                'plt.ylabel("Tracks")',
                'plt.title("Meter distribution")',
                "plt.show()",
            ]
            plots.append(("Meter distribution", "\n".join(meter_plot)))
            break

    for prop, entry in entries:
        if entry.get("type") == "TempoData":
            tempo_plot = [
                "import matplotlib.pyplot as plt",
                "tempos = []",
                "for track_id in dataset.track_ids:",
                f"    tempo = dataset.track(track_id).{prop}",
                "    if tempo is not None:",
                "        tempos.extend(tempo.tempos)",
                'plt.hist(tempos, bins=20)',
                'plt.xlabel("Tempo (BPM)")',
                'plt.ylabel("Annotations")',
                'plt.title("Tempo distribution")',
                "plt.show()",
            ]
            plots.append(("Tempo distribution", "\n".join(tempo_plot)))
            break

    for prop, entry in entries:
        if entry.get("type") == "BeatData" and not any(
            title == "Tempo distribution" for title, _ in plots
        ):
            tempo_plot = [
                "import matplotlib.pyplot as plt",
                "from statistics import median",
                "tempos = []",
                "for track_id in dataset.track_ids:",
                f"    beats = dataset.track(track_id).{prop}",
                "    if beats is None:",
                "        continue",
                "    times = beats.times",
                "    if times is None or len(times) < 2:",
                "        continue",
                "    gaps = [b - a for a, b in zip(times, times[1:])]",
                "    tempos.append(60 / median(gaps))",
                'plt.hist(tempos, bins=20)',
                'plt.xlabel("Tempo (BPM)")',
                'plt.ylabel("Tracks")',
                'plt.title("Tempo distribution")',
                "plt.show()",
            ]
            plots.append(("Tempo distribution", "\n".join(tempo_plot)))
            break
    return plots


def try_it_distribution(stats):
    """Compatibility wrapper: return the first annotation plot."""
    plots = try_it_plots(stats)
    return plots[0][1].splitlines() if plots else None



# --- Statistics --------------------------------------------------------------


def statistics(stats):
    """The Statistics box: status notes, then every plot."""
    out = ['<div class="panel-box">', '<div class="box-title">Statistics</div>']
    out.extend(note(text) for text in stats_notes(stats))
    plots = (
        ordered_plots(stats, with_beat_tempo=True)
        if stats and "error" not in stats
        else []
    )
    if plots:
        shown = ordered_plots(stats)  # the rest only Combine mode shows
        out.append(
            plot_grid(
                [p if p in shown else {**p, "combined_only": True} for p in plots]
            )
        )
    out.append("</div>")
    return "\n".join(out)


def stats_notes(stats):
    """The notes above the plots: no statistics, or not all of them, or nothing to plot."""
    if not stats:
        return ["No statistics yet."]
    if "error" in stats:
        return ["Statistics unavailable."]
    notes = status_notes(stats)
    if not ordered_plots(stats):
        notes.append("Nothing to plot yet.")
    return notes


def note(text):
    return f'<p class="stats-note">{html.escape(text)}</p>'


def status_notes(stats):
    """One line per part that is not ok: unavailable, or computed from fewer tracks."""
    notes = []
    for part, label in (("audio", "Audio"), ("annotations", "Annotation")):
        value = stats.get(part)
        if not value or value.get("status") == "ok":
            continue
        if value.get("status") == "error":
            notes.append(f"{label} statistics unavailable.")
            continue
        reason = (
            "some files need a local run"
            if value.get("status") == "needs_local"
            else "some files could not be read"
        )
        loaded, total = value.get("n_tracks_loaded"), value.get("n_tracks")
        if loaded is not None and total and loaded < total:
            notes.append(f"Computed from {loaded:,} of {total:,} tracks ({reason}).")
        else:
            notes.append(f"{label} statistics are incomplete ({reason}).")
    return notes


def ordered_plots(stats, with_beat_tempo=False):
    """Every grid, histogram, points and counts field to plot, in display order.

    The audio duration and sample rates come first, then the plots grouped by annotation type,
    A–Z. Inside a type, the entry (track property) with the most annotations
    comes first, then the others; each entry's plots in PLOT_FIELDS
    order. The circles (CIRCLE_FIELDS) come last, in the same order, on rows
    of their own. An annotated tempo (TempoData) replaces the tempo derived
    from beats, unless with_beat_tempo (Combine mode hides neither).
    """
    plots = []
    audio = stats.get("audio") or {}
    if is_grid(audio.get("durations")):
        plots.append(
            plot("durations", audio["durations"], "audio", audio.get("n_tracks"))
        )
    if is_counts(audio.get("sample_rates")):
        plots.append(
            plot("sample_rates", audio["sample_rates"], "audio", audio.get("n_tracks"))
        )

    by_type = {}
    entries = (stats.get("annotations") or {}).get("annotations") or {}
    entries = {
        prop: e for prop, e in entries.items() if e["type"] not in HIDDEN_PLOT_TYPES
    }
    annotated_tempo = any(
        e["type"] == "TempoData" and is_grid(e.get("tempo")) for e in entries.values()
    )
    skip = {"tempo_from_beats"} if annotated_tempo and not with_beat_tempo else set()
    for prop, entry in entries.items():
        entry_plots = annotation_plots(prop, entry, skip)
        if entry_plots:
            by_type.setdefault(entry["type"], []).append((prop, entry, entry_plots))

    for ann_type in sorted(by_type):
        candidates = by_type[ann_type]
        best = max(
            candidates, key=lambda c: c[1].get("n_annotations", 0)
        )  # first one wins a tie
        plots.extend(best[2])
        plots.extend(
            p
            for prop, _, entry_plots in candidates
            if prop != best[0]
            for p in entry_plots
        )
    return [p for p in plots if not p["circle"]] + [p for p in plots if p["circle"]]


def annotation_plots(prop, entry, skip=()):
    """The plots of one annotation entry, its grids, points and counts in PLOT_FIELDS order, but the fields in skip."""
    order = list(PLOT_FIELDS.get(entry["type"], {}))
    # counts only when PLOT_FIELDS names them: "parts" is counts too, but not a plot
    fields = [
        key
        for key, value in entry.items()
        if key not in skip
        and (is_grid(value) or is_points(value) or (key in order and is_counts(value)))
    ]
    fields.sort(key=lambda key: order.index(key) if key in order else len(order))
    return [
        plot(
            key,
            entry[key],
            f"{prop} · {entry['type']}",
            entry.get("n_tracks"),
            entry.get("n_annotations"),
            prop,
            entry["type"],
        )
        for key in fields
    ]


def is_grid(value):
    """{unit, width, counts: {bin start: count}}, scripts/stats/annotation_types.py's grid."""
    return (
        isinstance(value, dict)
        and set(value) == {"unit", "width", "counts"}
        and bool(value["counts"])
    )


def is_histogram(value):
    """{unit, edges, counts}: only the audio durations, added to the cards by hand."""
    return (
        isinstance(value, dict)
        and set(value) == {"unit", "edges", "counts"}
        and bool(value["counts"])
    )


def is_points(value):
    """{x: [...], y: [...]}, the i-th of each a point: Beats' tempo_changes {tempo, change}."""
    return (
        isinstance(value, dict)
        and len(value) == 2
        and all(isinstance(v, list) and v for v in value.values())
    )


def is_counts(value):
    """{label: count} with at least one count above 0."""
    return (
        isinstance(value, dict)
        and bool(value)
        and all(isinstance(v, int) for v in value.values())
        and any(value.values())
    )


def plot(
    field, data, source, n_tracks=None, n_annotations=None, prop=None, ann_type=None
):
    """What one plot needs: data is a grid, a histogram, points or counts. counted names what the bars (or dots) count, for the hover text.

    prop, type and field (None for the audio's) are what Combine mode matches
    the plots of several datasets by. circle names the rings of a field drawn
    as a circle (CIRCLE_FIELDS), whose labels count segments; numbers is how a
    counts field of whole numbers is drawn (NUMBER_FIELDS), or None.
    """
    circle = CIRCLE_FIELDS.get((ann_type, field))
    if is_grid(data):
        total = sum(data["counts"].values())
    elif is_histogram(data):
        total = sum(data["counts"])
    elif is_points(data):
        total = len(next(iter(data.values())))
    else:
        total = sum(data.values())
    if total == n_tracks:
        counted = "tracks"
    elif total == n_annotations:
        counted = "annotations"
    else:
        counted = "segments" if circle else "values"
    title = PLOT_FIELDS.get(ann_type or "audio", {}).get(field)
    if title is None:  # a field PLOT_FIELDS does not name: from its name
        words = (
            field.removesuffix("_histogram")
            .removesuffix("_per_annotation")
            .replace("_", " ")
        )
        title = words[:1].upper() + words[1:]
    return {
        "title": title,
        "source": source,
        "data": data,
        "counted": counted,
        "prop": prop,
        "type": ann_type,
        "field": field,
        "circle": circle,
        "numbers": NUMBER_FIELDS.get((ann_type, field)),
    }


def plot_grid(plots):
    """The grid of plots, empty: charts.js draws them in the page from its data-plots.

    data-plots is the plots as JSON; one marked combined_only is not drawn
    here, only in Combine mode.
    """
    data = [{**p, "data": page_data(p["data"])} for p in plots]
    return f'<div class="plot-grid" data-plots="{html.escape(json.dumps(data))}"></div>'


def page_data(data):
    """A plot's data as the page gets it: the counts of a counts field or a grid
    as [label, count] pairs, so number labels (meter, bin starts) stay numbers;
    points as {points: [[x, y], ...]}, a pair per point."""
    if is_grid(data):
        return {**data, "counts": list(data["counts"].items())}
    if is_histogram(data):
        return data
    if is_points(data):
        return {"points": [list(point) for point in zip(*data.values())]}
    return list(data.items())


# --- Directive ---------------------------------------------------------------


def _list_cards(cards_dir):
    return sorted(f for f in os.listdir(cards_dir) if f.endswith(".yaml"))


def _snapshot(cards_dir):
    """(filename, mtime) pairs for every card; used to detect added/removed cards."""
    try:
        names = _list_cards(cards_dir)
    except OSError:
        return None
    return tuple((f, os.path.getmtime(os.path.join(cards_dir, f))) for f in names)


class DatasetGallery(SphinxDirective):
    """``.. dataset-gallery:: <dir>`` — one section per YAML card in <dir>."""

    required_arguments = 1
    final_argument_whitespace = True

    def run(self):
        cards_arg = self.arguments[0]
        _, cards_dir = self.env.relfn2path(cards_arg)
        if not os.path.isdir(cards_dir):
            raise self.error(f"dataset-gallery: directory not found: {cards_dir}")

        # The page is built by this file: editing it re-renders the page too,
        # not only editing a card.
        self.env.note_dependency(os.path.abspath(__file__))

        # Same per-line normalisation (tab expansion, rstrip) Sphinx applies
        # when it reads an .rst file, so the output matches a file-based page.
        tab_width = self.state.document.settings.tab_width

        lines = []
        items = []  # (source, line) per line, so warnings point at the card file
        for fname in _list_cards(cards_dir):
            abs_path = os.path.join(cards_dir, fname)
            self.env.note_dependency(abs_path)

            with open(abs_path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}

            card = render_card(data, fname[:-5])
            card_lines = string2lines(card, tab_width, convert_whitespace=True) + [""]
            lines.extend(card_lines)
            items.extend((abs_path, i) for i in range(len(card_lines)))

        # Remember what we saw so env-get-outdated can detect added/removed cards.
        if not hasattr(self.env, "gallery_cards"):
            self.env.gallery_cards = {}
        self.env.gallery_cards[self.env.docname] = (cards_dir, _snapshot(cards_dir))

        node = nodes.section()
        node.document = self.state.document
        nested_parse_with_titles(self.state, StringList(lines, items=items), node)
        return node.children


# --- Environment hooks -------------------------------------------------------


def get_outdated_docs(app, env, added, changed, removed):
    stored = getattr(env, "gallery_cards", {})
    already = added | changed | removed
    return [
        docname
        for docname, (cards_dir, snap) in stored.items()
        if docname not in already and _snapshot(cards_dir) != snap
    ]


def purge_doc(app, env, docname):
    if hasattr(env, "gallery_cards"):
        env.gallery_cards.pop(docname, None)


def merge_info(app, env, docnames, other):
    if not hasattr(env, "gallery_cards"):
        env.gallery_cards = {}
    env.gallery_cards.update(getattr(other, "gallery_cards", {}))


def setup(app):
    app.add_directive("dataset-gallery", DatasetGallery)
    app.connect("env-get-outdated", get_outdated_docs)
    app.connect("env-purge-doc", purge_doc)
    app.connect("env-merge-info", merge_info)
    return {"version": "0.1", "parallel_read_safe": True, "parallel_write_safe": True}
