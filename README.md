# <img src="docs/img/mirdata.png" width="48" align="absbottom"> Mirdata Gallery

[![CI](https://github.com/mir-dataset-loaders/mirdata-gallery/actions/workflows/ci.yml/badge.svg)](https://github.com/mir-dataset-loaders/mirdata-gallery/actions/workflows/ci.yml)
[![Docs](https://github.com/mir-dataset-loaders/mirdata-gallery/actions/workflows/pages.yml/badge.svg)](https://github.com/mir-dataset-loaders/mirdata-gallery/actions/workflows/pages.yml)
[![License](https://img.shields.io/github/license/mir-dataset-loaders/mirdata-gallery)](LICENSE)

**Mirdata Gallery** is an interactive web page for exploring the datasets in
[mirdata](https://github.com/mir-dataset-loaders/mirdata) before you download them.
You can search and filter datasets by annotation type, task or license, see each
one's size, duration and license at a glance, and explore charts of its annotations,
on their own or compared with other datasets.

**→ [Open the Gallery](https://mir-dataset-loaders.github.io/mirdata-gallery/)**

## How it works

- Each dataset has one YAML card in `cards/`, built from its mirdata loader and index.
  Summaries are written by an LLM from the loader's docstring.
- A Sphinx extension turns the cards into the gallery page.
- A GitHub Actions workflow rebuilds the cards from the latest mirdata and
  opens a pull request when something changed.

## About the data

The gallery shows information and statistics about each dataset. It doesn't host
any audio or annotations. Each dataset keeps its own license, so check it with the
dataset's owners before you use the data.

## Contributing

- **Missing a dataset?** Add its loader to [mirdata](https://github.com/mir-dataset-loaders/mirdata). The gallery picks it up on the next card update.
- **Something wrong on a card?** Please [open an issue](https://github.com/mir-dataset-loaders/mirdata-gallery/issues).
