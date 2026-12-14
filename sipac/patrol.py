#!/usr/bin/env python3
import argparse
import logging
import os
import sys
import time

import yaml
from dotenv import load_dotenv

from dispatch import CHANNELS
from score import score_item
from sources import collect
from store import Store

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
LOG = logging.getLogger("patrol")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-c", "--config", default="config.yaml")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    load_dotenv()
    with open(args.config, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    store = Store(cfg.get("database", "state.db"))

    enabled = [
        n
        for n, c in cfg["channels"].items()
        if c.get("enabled") and n in CHANNELS
    ]
    if not enabled:
        LOG.error("no hay canales activos")
        sys.exit(1)

    items = collect(cfg, store)
    LOG.info("recogidos %d candidatos", len(items))

    sent = 0
    budget = cfg.get("limits", {}).get("max_per_run", 12)
    delay = cfg.get("limits", {}).get("delay_seconds", 4)

    for it in sorted(
        items,
        key=lambda i: i.cvss + (40 if i.source == "CISA KEV" else 0),
        reverse=True,
    ):
        it.score = score_item(it, cfg)
        if it.score < cfg["filters"]["min_score"]:
            store.mark(it.uid, it.source)
            continue
        if sent >= budget:
            break

        if args.dry_run:
            LOG.info("[%3d] %s — %s", it.score, it.source, it.title)
            sent += 1
            continue

        sent_channels = []
        for name in enabled:
            try:
                CHANNELS[name](it, cfg["channels"][name], os.environ)
                LOG.info("%s -> %s (score %d)", name, it.title[:60], it.score)
                sent_channels.append(name)
            except Exception as e:
                LOG.warning("%s falló: %s", name, e)
            time.sleep(1)
        store.save_item(
            it,
            channels=sent_channels,
            status="published" if sent_channels else "failed",
        )
        store.mark(it.uid, it.source)
        sent += 1
        time.sleep(delay)

    store.prune(cfg.get("database_keep_days", 10))
    store.prune_items(int(cfg.get("max_age_days", 10)))
    LOG.info("enviados %d", sent)


if __name__ == "__main__":
    main()
