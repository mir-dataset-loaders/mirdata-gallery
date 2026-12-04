"""Generate one YAML card per mirdata dataset.

The gallery's pipeline: the update-cards workflow runs it, and it runs the
same way from the command line on your machine (--local for stats from local
copies of the datasets).

Every run rebuilds the cheap fields (license, annotations, tasks, bibtex). The
LLM fields and the stats are recomputed only when needed: the summary when the
loader docstring or the card's tasks changed, the availability when the
loader's download links, DOWNLOAD_INFO or docstring changed, the stats when the
dataset index changed (recorded in the card: summary_hash, availability_hash
and stats.computed.index). The size is kept from the old card. Datasets whose
stats need a local run are listed at the end.

Usage:
    python scripts/generate_cards.py                     # every dataset -> cards/
    python scripts/generate_cards.py --dataset beatles   # just one
    python scripts/generate_cards.py --missing           # only datasets with no card yet
    python scripts/generate_cards.py --no-summary        # skip the LLM, keep old summaries and availability
    python scripts/generate_cards.py --force             # redo every summary and availability
    python scripts/generate_cards.py --output some/dir
    python scripts/generate_cards.py --no-stats          # skip the stats, keep old ones
    python scripts/generate_cards.py --force-stats       # recompute every dataset's stats
    python scripts/generate_cards.py --dataset tonas --local   # stats from ~/mir_datasets/tonas
"""

import argparse
import os
import shutil
import tempfile

import mirdata

import availability
import card_builder
import card_utils
import llm
import stats
import stats.to_card


def update_stats(ds, old, options):
    """(stats field, "new" or "kept" or "none") for one dataset.

    old is the old card ({} if none); options see generate(). With stats
    False the old stats are kept as they are (--no-stats).
    """
    old_stats = old.get("stats")
    if not options["stats"]:
        return old_stats, "kept" if old_stats else "none"
    if options["local"] and not os.path.isdir(
        os.path.join(options["datasets_dir"], ds.name)
    ):
        status = "kept (no local copy)" if old_stats else "none (no local copy)"
        return old_stats, status
    checksum = card_utils.index_checksum(ds)
    if not (options["force_stats"] or options["local"]) and stats.to_card.is_current(
        old_stats, checksum
    ):
        return (
            old_stats,
            "kept",
        )  # computed from this same index, and no flag asks for a rerun
    root = options["datasets_dir"] if options["local"] else options["fetch_root"]
    data_home = os.path.join(root, ds.name)
    try:
        result = stats.compute(ds.name, data_home, local=options["local"])
    finally:
        # A remote run fetched this dataset's files into fetch_root: delete them,
        # so the next dataset has the whole disk again. A local copy is kept.
        if not options["local"]:
            shutil.rmtree(data_home, ignore_errors=True)
    mode = "local" if options["local"] else "remote"
    new = stats.to_card.result_to_card_stats(result, mode, checksum)
    chosen = stats.to_card.choose(old_stats, new, checksum)
    return chosen, "new" if chosen is new else "kept (more complete than the new run)"


def update_summary(ds, old, tasks, options):
    """(summary, summary hash, "new" or "kept" or "none") for one card.

    The LLM runs only when summaries are on, the loader has a docstring, and
    the docstring or the tasks are new or changed (or with force_summary, or
    when the card has no summary yet); otherwise the old summary and its hash
    are kept. old is the old card ({} if none), whose summary_hash is the hash
    of the docstring and tasks its summary was made from; tasks are the new
    card's; options see generate(). The hash is None when the loader has no
    docstring.
    """
    summarize = options["summary"]
    old_summary, stored_hash = old.get("summary"), old.get("summary_hash")
    docstring = llm.loader_docstring(ds.name)
    current = card_utils.inputs_hash(docstring, ", ".join(tasks)) if docstring else None
    if (
        summarize
        and docstring
        and (options["force_summary"] or current != stored_hash or not old_summary)
    ):
        return llm.summary(ds.name, docstring, tasks), current, "new"
    if docstring or not summarize:
        return old_summary, stored_hash, "kept"
    return None, None, "none"  # the loader has no docstring (any more)


def update_availability(ds, old, options):
    """The availability field and its hash for one card.

    It is redone only when the LLM is on and the loader's download links,
    DOWNLOAD_INFO or docstring are new or changed (or with force_summary, or
    when the card has none yet); otherwise the old ones are kept, hand edits
    included.

    Args:
        ds (mirdata.core.Dataset): the initialized dataset
        old (dict): the old card ({} if none)
        options (dict): see generate()

    Returns:
        tuple: (availability, availability hash, "new" or "kept" or "none")

    """
    info = availability.collect_availability_info(ds)
    current = card_utils.inputs_hash(*info.values())
    old_value, stored_hash = old.get("availability"), old.get("availability_hash")
    if options["summary"] and (
        options["force_summary"] or current != stored_hash or not old_value
    ):
        return availability.get_availability(ds.name, info), current, "new"
    return old_value, stored_hash, "kept" if old_value else "none"


def generate(names, output_dir, options):
    """Write a card for each dataset name.

    Args:
        names (list): the mirdata dataset names
        output_dir (str): the card directory
        options (dict): summary, force_summary: each LLM field (summary,
            availability) is redone only when its hash is new or changed, or
            for every card with force_summary; with summary False the LLM never
            runs and each card keeps what it has (or gets null).
            stats, force_stats, local, datasets_dir, fetch_root: see
            update_stats(); stats False keeps every card's stats as they are.
            Remote runs use the limits in stats/remote.py. The size is always
            kept from the old card (null for a new card).

    Returns:
        tuple: (written, skipped): the names written, and {name: reason} for
            those skipped

    """
    os.makedirs(output_dir, exist_ok=True)
    written = []
    skipped = {}
    card_stats_by_name = {}  # name -> the card's stats, for the closing to-do list

    print(f"Scanning {len(names)} dataset(s) in mirdata...")
    for name in names:
        path = card_utils.card_path(output_dir, name)
        old = card_utils.read_card(path) or {}
        try:
            ds = mirdata.initialize(name)
            # Stats first: if they fail, the LLM has not been run for nothing.
            stats_field, stats_status = update_stats(ds, old, options)
            card = card_builder.build_card(ds, stats=stats_field)
            # The summary is made from the card's tasks, so it comes last.
            summary, summary_hash, summary_status = update_summary(
                ds, old, card["tasks"], options
            )
            card["summary"], card["summary_hash"] = summary, summary_hash
            card["availability"], card["availability_hash"], availability_status = (
                update_availability(ds, old, options)
            )
            # FIXME: Need to drop once mirdata's indexes have dataset_size_bytes; read size from the index then
            card["size"] = old.get("size")
        except ModuleNotFoundError as e:
            missing = str(e).replace("No module named ", "").strip("'")
            skipped[name] = f"missing library: {missing}"
            print(f"  [SKIP]  {name:30s} | needs: {missing}")
            continue
        except Exception as e:
            skipped[name] = str(e)
            print(f"  [ERROR] {name:30s} | {e}")
            continue

        card_utils.write_card(path, card)
        written.append(name)
        print(
            f"  [OK]    {name:30s} | annotations: {len(card['annotations'])}"
            f" | summary: {summary_status} | availability: {availability_status}"
            f" | stats: {stats_status}, {stats.to_card.status_line(stats_field)}"
        )
        card_stats_by_name[name] = stats_field

    print(f"\nDone. Written: {len(written)}, skipped: {len(skipped)}")
    card_utils.print_to_do(
        card_stats_by_name, "python scripts/generate_cards.py --local --dataset <name>"
    )
    return written, skipped


def main():
    parser = argparse.ArgumentParser(
        description="Generate dataset cards for the mirdata gallery."
    )
    parser.add_argument(
        "--output",
        default="cards",
        help="Directory for the YAML files (default: cards)",
    )
    parser.add_argument(
        "--dataset", default=None, help="Generate a single dataset only"
    )
    parser.add_argument(
        "--missing",
        action="store_true",
        help="Only datasets that have no card in the output directory yet",
    )
    parser.add_argument(
        "--no-summary",
        action="store_true",
        help="Skip the LLM (summary and availability); cards keep what they already have",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Redo every summary and availability even if their inputs are unchanged",
    )
    parser.add_argument(
        "--no-stats",
        action="store_true",
        help="Skip the stats; cards keep the stats they already have",
    )
    parser.add_argument(
        "--force-stats",
        action="store_true",
        help="Recompute the stats even if the dataset index is unchanged",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="compute the stats from local copies of the datasets, not the remotes",
    )
    parser.add_argument(
        "--datasets-dir",
        default=card_utils.DEFAULT_DATASETS_DIR,
        help="with --local: folder with one sub-folder per dataset (default: ~/mir_datasets)",
    )
    args = parser.parse_args()

    names = card_utils.select_datasets(mirdata.list_datasets(), args.dataset)
    if args.missing and not args.dataset:
        names = [
            n for n in names if not os.path.exists(card_utils.card_path(args.output, n))
        ]
        if not names:
            print("Every mirdata dataset already has a card.")
            return
        print(f"Datasets without a card: {', '.join(names)}")

    with tempfile.TemporaryDirectory(prefix="generate_cards_") as fetch_root:
        options = {
            "summary": not args.no_summary,
            "force_summary": args.force,
            "stats": not args.no_stats,
            "force_stats": args.force_stats,
            "local": args.local,
            "datasets_dir": args.datasets_dir,
            "fetch_root": fetch_root,
        }
        generate(names, args.output, options)


if __name__ == "__main__":
    main()
