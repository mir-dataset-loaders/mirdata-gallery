"""scripts/availability.py: the availability card field, with a stand-in model (no LLM is loaded)."""

import mirdata
import pytest

import llm
from availability import (
    collect_availability_info,
    download_info_label,
    get_availability,
    parse_answer,
)
import fake_dataset_loader
from fake_dataset_loader import DATA_HOME

INFO = {
    "links": "audio: audio.zip",
    "download_info_note": "Request access.",
    "description": "A dataset.",
}


class FakeModel:
    """Stands in for the LLM: replies with `reply` and records each question."""

    def __init__(self, reply):
        self.reply = reply
        self.questions = []

    def create_chat_completion(self, messages, **kwargs):
        self.questions.append(messages[-1]["content"])
        return {"choices": [{"message": {"content": self.reply}}]}


@pytest.fixture
def model(monkeypatch):
    """model(reply): makes llm.get_model() return a FakeModel with this reply."""

    def use(reply):
        fake = FakeModel(reply)
        monkeypatch.setattr(llm, "get_model", lambda: fake)
        return fake

    return use


# ----------------------------------------------------- collect_availability_info


def test_collect_availability_info(fake_remotes):
    ds = mirdata.initialize("fake_dataset", data_home=DATA_HOME)
    ds._download_info = "\n    Request access here.  \n"
    info = collect_availability_info(ds)
    links = "audio: audio.zip\nannotations: annotations.zip\nmetadata: metadata.csv"
    assert info["links"] == links, "links should be one 'key: filename' line per remote"
    download_info_note = info["download_info_note"]
    assert (
        download_info_note == "Request access here."
    ), "the DOWNLOAD_INFO should be tidied"
    docstring = llm.loader_docstring("fake_dataset")
    assert (
        info["description"] == docstring
    ), "description should be the loader docstring"


def test_collect_availability_info_missing(fake_mirdata, monkeypatch):
    monkeypatch.setattr(fake_dataset_loader, "__doc__", None)
    # no remotes, no DOWNLOAD_INFO
    ds = mirdata.initialize("fake_dataset", data_home=DATA_HOME)
    empty = {"links": "", "download_info_note": "", "description": ""}
    assert collect_availability_info(ds) == empty, "missing info should be empty"


# ------------------------------------------------------------------ parse_answer


def test_parse_answer():
    answer = "reason: The zip holds both.\n**Audio**: Yes.\nannotations: no"
    found = parse_answer(answer, ("yes", "no", "none"))
    expected = {"audio": "yes", "annotations": "no"}
    assert found == expected, "each part should be read, whatever its case or markdown"


def test_parse_answer_unknown():
    found = parse_answer("audio: maybe", ("yes", "no", "none"))
    expected = {"audio": "unknown", "annotations": "unknown"}
    assert (
        found == expected
    ), "a value not allowed, or a missing part, should be unknown"


# ----------------------------------------------------------- download_info_label


@pytest.mark.parametrize(
    "download_info_note, label",
    [
        ("Go to Zenodo and request access.", "on request"),
        ("The audio files are not available for download.", "not available"),
        ("The audio must be purchased from the label.", "not available"),
        ("Buy the CDs and rip them.", "not available"),
        ("Not available for free download, but upon request.", "on request"),
        ("Unzip the files into data_home.", "unknown"),
        ("", "unknown"),
    ],
)
def test_download_info_label(download_info_note, label):
    found = download_info_label(download_info_note)
    assert found == label, f"{download_info_note!r} should be {label}"


# -------------------------------------------------------------- get_availability


def test_get_availability_without_links(model):
    fake = model("audio: yes\nannotations: yes")
    found = get_availability("fake_dataset", {**INFO, "links": ""})
    assert fake.questions == [], "without download links the LLM should not be asked"
    expected = {"audio": "on request", "annotations": "on request"}
    assert found == expected, "every part should get DOWNLOAD_INFO's label"


@pytest.mark.parametrize(
    "reply, expected",
    [
        ("audio: yes\nannotations: yes", {"audio": "public", "annotations": "public"}),
        (
            "audio: none\nannotations: yes",
            {"audio": "not available", "annotations": "public"},
        ),
        (
            "audio: no\nannotations: yes",
            {"audio": "on request", "annotations": "public"},
        ),
        ("I cannot tell.", {"audio": "on request", "annotations": "on request"}),
    ],
)
def test_get_availability_with_links(model, reply, expected):
    fake = model(reply)
    found = get_availability("fake_dataset", INFO)
    assert len(fake.questions) == 1, "with download links the LLM should be asked once"
    assert "audio: audio.zip" in fake.questions[0], "the question should hold the links"
    assert found == expected, f"{reply!r} should give {expected}"
