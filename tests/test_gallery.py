import importlib.util
from pathlib import Path


GALLERY_PATH = Path(__file__).parents[1] / "docs" / "_ext" / "gallery.py"
SPEC = importlib.util.spec_from_file_location("gallery", GALLERY_PATH)
gallery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gallery)

try_it = gallery.try_it
try_it_plots = gallery.try_it_plots
render_card = gallery.render_card


def stats_with(**annotations):
    entries = {
        name: {"type": ann_type} for name, ann_type in annotations.items()
    }
    return {"annotations": {"annotations": entries}}


def test_render_card_uses_foldable_plot_admonitions():
    card = render_card(
        {
            "name": "beatles",
            "stats": stats_with(beats="BeatData"),
        },
        "beatles",
    )

    assert ".. admonition:: Meter distribution" in card
    assert ":class: dropdown" in card
    assert ".. admonition:: Tempo distribution" in card


def test_try_it_distribution_prefers_meter():
    stats = stats_with(beats="BeatData")
    code = try_it("beatles", stats)
    plots = try_it_plots(stats)

    assert "track.beats" in code
    assert [title for title, _ in plots] == ["Meter distribution", "Tempo distribution"]
    meter_code = plots[0][1]
    meter_lines = {line.strip() for line in meter_code.splitlines()}
    assert {
        "meters = []",
        "meter = max(lengths, key=lengths.count)",
        "meter_counts = {}",
        "plt.xticks(sorted(meter_counts))",
        "plt.bar(meter_counts.keys(), meter_counts.values())",
    }.issubset(meter_lines)


def test_try_it_distribution_uses_tempo_annotations():
    stats = stats_with(tempo="TempoData")
    plots = try_it_plots(stats)

    assert [title for title, _ in plots] == ["Tempo distribution"]
    assert "tempo = dataset.track(track_id).tempo" in plots[0][1]
    assert "tempos.extend(tempo.tempos)" in plots[0][1]
    assert 'plt.title("Tempo distribution")' in plots[0][1]
