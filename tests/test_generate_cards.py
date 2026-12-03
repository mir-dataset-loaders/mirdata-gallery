"""scripts/generate_cards.py, run end to end through main() like the workflow runs it.

mirdata knows only fake_dataset here, its remotes are on the fake server, and
llm.summary and availability.get_availability are stand-ins that record their
calls (no model is loaded).
"""

import os
import sys
import tempfile

import mirdata
import pytest

import availability
import card_builder
import card_utils
import fake_dataset_loader
import generate_cards
import llm
from fake_dataset_loader import RESOURCES

LOCAL_COPIES = os.path.join(RESOURCES, "mir_datasets")  # holds fake_dataset/
NEW_DOCSTRING = "A new docstring."
TASKS = ["Beat Tracking", "Chord Recognition"]  # fake_dataset's beats and chords


@pytest.fixture(autouse=True)
def llm_calls(monkeypatch):
    """llm.summary replaced by a stand-in; the list holds the (name, docstring, tasks) of each call."""
    calls = []

    def summary(name, docstring, tasks):
        calls.append((name, docstring, tasks))
        return f"Summary of {name}."

    monkeypatch.setattr(llm, "summary", summary)
    return calls


@pytest.fixture(autouse=True)
def availability_calls(monkeypatch):
    """availability.get_availability replaced by a stand-in; the list holds the (name, info) of each call."""
    calls = []

    def stand_in(name, info):
        calls.append((name, info))
        return {"audio": "public", "annotations": "public"}

    monkeypatch.setattr(availability, "get_availability", stand_in)
    return calls


@pytest.fixture
def run(fake_remotes, tmp_path, monkeypatch):
    """run(*flags): generate_cards.main() with these flags; returns fake_dataset's card or None."""
    monkeypatch.setattr(mirdata, "DATASETS", ["fake_dataset"])
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))  # the fetch folder
    cards = tmp_path / "cards"

    def run(*flags):
        argv = ["generate_cards.py", "--output", str(cards), *flags]
        monkeypatch.setattr(sys, "argv", argv)
        generate_cards.main()
        return card_utils.read_card(str(cards / "fake_dataset.yaml"))

    return run


def edit_card(tmp_path, change):
    """Change the written card in place, as if an older run had written it."""
    path = str(tmp_path / "cards" / "fake_dataset.yaml")
    card = card_utils.read_card(path)
    change(card)
    card_utils.write_card(path, card)


def older_index(card):
    card["stats"]["computed"]["index"] = "an older index"


# ----------------------------------------------------------- first run, rerun


def test_generate_cards(run, llm_calls, fake_remotes, tmp_path):
    card = run()
    docstring = llm.loader_docstring("fake_dataset")
    one_call = [("fake_dataset", docstring, TASKS)]
    assert (
        llm_calls == one_call
    ), "the LLM should run once, on the loader docstring and the card's tasks"
    summary = "Summary of fake_dataset."
    assert card["summary"] == summary, "summary should be the LLM's answer"
    hashed = card_utils.inputs_hash(docstring, ", ".join(TASKS))
    assert card["summary_hash"] == hashed, "the hash should be of the docstring and tasks"

    stats = card["stats"]
    checksum = fake_dataset_loader.INDEXES["1.0"].remote.checksum
    computed = {"mode": "remote", "index": checksum}
    assert stats["computed"] == computed, "stats should record the mode and index"
    assert fake_remotes.requests, "the stats should come from the remotes"
    leftovers = os.listdir(tmp_path / "tmp")
    assert leftovers == [], "the fetched files should be deleted after the run"


def test_generate_cards_rerun(run, llm_calls, fake_remotes):
    first = run()
    llm_calls.clear()
    fake_remotes.requests.clear()
    second = run()
    assert llm_calls == [], "unchanged docstring and tasks should not run the LLM again"
    requests = fake_remotes.requests
    assert requests == [], "stats from the same index should not be computed again"
    assert second == first, "nothing changed, so the card should not change"


# ------------------------------------------------------- what triggers a redo


def test_generate_cards_docstring_changed(run, llm_calls, fake_remotes, monkeypatch):
    first = run()
    llm_calls.clear()
    fake_remotes.requests.clear()
    monkeypatch.setattr(fake_dataset_loader, "__doc__", NEW_DOCSTRING)
    card = run()
    assert len(llm_calls) == 1, "a changed docstring should run the LLM again"
    hashed = card_utils.inputs_hash(NEW_DOCSTRING, ", ".join(TASKS))
    assert card["summary_hash"] == hashed, "the hash should be of the new docstring"
    assert fake_remotes.requests == [], "the stats should not be computed again"
    assert card["stats"] == first["stats"], "the stats should be kept"


def test_generate_cards_tasks_changed(run, llm_calls, monkeypatch):
    run()
    llm_calls.clear()
    monkeypatch.setitem(card_builder.TASKS, "ChordData", ["Chord Estimation"])
    card = run()
    new_tasks = ["Beat Tracking", "Chord Estimation"]
    docstring = llm.loader_docstring("fake_dataset")
    one_call = [("fake_dataset", docstring, new_tasks)]
    assert llm_calls == one_call, "changed tasks should run the LLM again, on the new tasks"
    hashed = card_utils.inputs_hash(docstring, ", ".join(new_tasks))
    assert card["summary_hash"] == hashed, "the hash should be of the new tasks"


def test_generate_cards_index_changed(run, llm_calls, fake_remotes, tmp_path):
    first = run()
    edit_card(tmp_path, older_index)
    llm_calls.clear()
    fake_remotes.requests.clear()
    card = run()
    assert fake_remotes.requests, "stats from another index should be computed again"
    assert (
        card["stats"] == first["stats"]
    ), "the recomputed stats should carry the current index"
    assert llm_calls == [], "the summary should not be redone"


def test_generate_cards_force(run, llm_calls, fake_remotes):
    run()
    llm_calls.clear()
    fake_remotes.requests.clear()
    run("--force")
    assert len(llm_calls) == 1, "--force should redo the summary"
    assert fake_remotes.requests == [], "--force should not recompute the stats"

    llm_calls.clear()
    run("--force-stats")
    assert fake_remotes.requests, "--force-stats should recompute current stats"
    assert llm_calls == [], "--force-stats should not redo the summary"


def test_generate_cards_no_docstring(run, llm_calls, monkeypatch):
    monkeypatch.setattr(fake_dataset_loader, "__doc__", None)
    card = run()
    assert llm_calls == [], "a loader without a docstring should not run the LLM"
    assert card["summary"] is None, "without a docstring, summary should be null"
    assert (
        card["summary_hash"] is None
    ), "without a docstring, summary_hash should be null"


# --------------------------------------------- flags that switch parts off


def test_generate_cards_no_summary(run, llm_calls, monkeypatch):
    card = run("--no-summary")
    assert llm_calls == [], "--no-summary should never run the LLM"
    assert card["summary"] is None, "a new card should get no summary"

    first = run()
    llm_calls.clear()
    monkeypatch.setattr(fake_dataset_loader, "__doc__", NEW_DOCSTRING)
    card = run("--no-summary")
    assert (
        llm_calls == []
    ), "--no-summary should not run the LLM, even for a new docstring"
    assert card["summary"] == first["summary"], "the old summary should be kept"
    old_hash = first["summary_hash"]
    assert card["summary_hash"] == old_hash, "the old summary's hash should be kept"


def test_generate_cards_no_stats(run, fake_remotes, tmp_path):
    card = run("--no-stats")
    assert fake_remotes.requests == [], "--no-stats should send no request"
    assert card["stats"] is None, "a new card should get no stats"

    run()
    edit_card(tmp_path, older_index)
    fake_remotes.requests.clear()
    card = run("--no-stats")
    assert fake_remotes.requests == [], "--no-stats should not recompute old stats"
    index = card["stats"]["computed"]["index"]
    assert index == "an older index", "the old stats should be kept as they are"


def test_generate_cards_local(run, fake_remotes, tmp_path):
    empty = tmp_path / "no_copies"
    empty.mkdir()
    card = run("--local", "--datasets-dir", str(empty))
    assert card["stats"] is None, "a new card without a local copy should get no stats"

    card = run("--local", "--datasets-dir", LOCAL_COPIES)
    stats = card["stats"]
    assert stats["computed"]["mode"] == "local", "--local should read the local copy"
    assert stats["annotations"]["status"] == "ok", (
        "--local should read the dataset's folder inside --datasets-dir,"
        " so nothing is missing"
    )
    assert fake_remotes.requests == [], "--local should send no request"

    again = run("--local", "--datasets-dir", str(empty))
    assert again["stats"] == stats, "without a local copy, the old stats should be kept"


def test_generate_cards_missing(run, llm_calls, monkeypatch):
    card = run("--missing")
    assert card is not None, "--missing should write a dataset that has no card"
    llm_calls.clear()
    monkeypatch.setattr(fake_dataset_loader, "__doc__", NEW_DOCSTRING)
    again = run("--missing")  # a plain run would redo the summary now
    assert llm_calls == [], "--missing should not touch a dataset that has a card"
    assert again == card, "--missing should leave existing cards as they are"


# --------------------------------------------------- keeping the better stats


def test_generate_cards_keeps_more_complete(run, fake_remotes):
    local = run("--local", "--datasets-dir", LOCAL_COPIES)
    fake_remotes.failures["annotations.zip"] = "404"
    card = run("--force-stats")
    assert fake_remotes.requests, "the remote run should have been tried"
    assert card["stats"] == local["stats"], (
        "a remote run that ends needs_local should not replace"
        " local ok stats of the same index"
    )


@pytest.mark.parametrize("problem", ["missing library", "loader error"])
def test_generate_cards_broken_dataset(run, monkeypatch, tmp_path, problem):
    monkeypatch.setattr(mirdata, "DATASETS", ["fake_dataset", "broken_dataset"])
    if problem == "loader error":
        initialize = mirdata.initialize

        def initialize_or_fail(name, *args, **kwargs):
            if name == "broken_dataset":
                raise RuntimeError("loader bug")
            return initialize(name, *args, **kwargs)

        monkeypatch.setattr(mirdata, "initialize", initialize_or_fail)
    # without the patch, broken_dataset has no loader module: ModuleNotFoundError
    card = run()
    assert card is not None, "the other datasets should still get their card"
    broken = tmp_path / "cards" / "broken_dataset.yaml"
    assert not broken.exists(), f"a dataset with a {problem} should be skipped"


# ------------------------------------------------------------------ availability

ANSWER = {"audio": "public", "annotations": "public"}  # the stand-in's answer


def drop_availability(card):
    """A card from before the availability field."""
    del card["availability"], card["availability_hash"]


def test_generate_cards_availability(run, availability_calls):
    card = run()
    ds = mirdata.initialize("fake_dataset")
    one_call = [("fake_dataset", availability.collect_availability_info(ds))]
    assert availability_calls == one_call, "availability should be asked once, on the loader's info"
    assert card["availability"] == ANSWER, "availability should be the answer"
    hashed = card_utils.inputs_hash(*one_call[0][1].values())
    assert card["availability_hash"] == hashed, "the hash should be of the loader's info"


def test_generate_cards_availability_rerun(run, availability_calls):
    first = run()
    availability_calls.clear()
    second = run()
    assert availability_calls == [], "unchanged loader info should not ask again"
    assert second["availability"] == first["availability"], "availability should be kept"


def test_generate_cards_availability_hand_edit(run, availability_calls, tmp_path):
    run()
    edit_card(tmp_path, lambda card: card["availability"].update(audio="on request"))
    availability_calls.clear()
    card = run()
    assert availability_calls == [], "a hand edit alone should not ask again"
    assert card["availability"]["audio"] == "on request", "the hand edit should be kept"


def test_generate_cards_availability_missing(run, availability_calls, tmp_path):
    run()
    edit_card(tmp_path, drop_availability)
    availability_calls.clear()
    card = run()
    assert len(availability_calls) == 1, "a card without availability should be asked"
    assert card["availability"] == ANSWER, "the card should get availability"


@pytest.mark.parametrize("change", ["links", "download_info", "docstring"])
def test_generate_cards_availability_changed(
    run, availability_calls, monkeypatch, change
):
    first = run()
    availability_calls.clear()
    if change == "links":
        monkeypatch.delitem(fake_dataset_loader.REMOTES, "metadata")
    elif change == "download_info":
        monkeypatch.setattr(fake_dataset_loader, "DOWNLOAD_INFO", "Request access.")
    else:
        monkeypatch.setattr(fake_dataset_loader, "__doc__", NEW_DOCSTRING)
    card = run()
    assert len(availability_calls) == 1, f"changed {change} should ask again"
    hashed = card_utils.inputs_hash(*availability_calls[0][1].values())
    assert card["availability_hash"] == hashed, "the hash should be of the new info"
    assert hashed != first["availability_hash"], f"changed {change} should change the hash"


def test_generate_cards_availability_force(run, availability_calls):
    run()
    availability_calls.clear()
    run("--force")
    assert len(availability_calls) == 1, "--force should redo availability"


def test_generate_cards_availability_no_summary(run, availability_calls, monkeypatch):
    card = run("--no-summary")
    assert availability_calls == [], "--no-summary should not ask"
    assert card["availability"] is None, "a new card should get no availability"
    assert card["availability_hash"] is None, "a new card should get no hash"

    first = run()
    availability_calls.clear()
    monkeypatch.setattr(fake_dataset_loader, "__doc__", NEW_DOCSTRING)
    card = run("--no-summary")
    assert availability_calls == [], "--no-summary should not ask, even for a new docstring"
    assert card["availability"] == first["availability"], "the old availability should be kept"
    old_hash = first["availability_hash"]
    assert card["availability_hash"] == old_hash, "the old hash should be kept"


# -------------------------------------------------------------------------- size


# FIXME: Need to drop once mirdata's indexes have dataset_size_bytes; read size from the index then
def test_generate_cards_size_kept(run, tmp_path):
    first = run()
    assert first["size"] is None, "a new card should have no size"
    edit_card(tmp_path, lambda card: card.update(size=123))
    card = run()
    assert card["size"] == 123, "a size already on the card should be kept"
