"""The alert service. Run:  python main.py      (one single pass:  python main.py --once)"""
import argparse
import logging
import time

from config import load_settings
from creator import process_risk_states
from db import CONNECTION_ERRORS, Database
from dispatcher import deliver_due, release_due
from providers import make_provider

log = logging.getLogger("alerts")


def tick(db, provider, s):
    """One pass: new alerts, releases, deliveries."""
    return {
        **process_risk_states(db, s),
        **release_due(db, s),
        **deliver_due(db, provider, s),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="run a single pass and exit")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = load_settings()
    provider = make_provider(s)
    log.info("Alert service started (SMS provider: %s, auto-send levels: %s, countdown: %s s)",
             provider.name, ",".join(sorted(s.auto_send_levels)) or "none", s.countdown_seconds)

    db = None
    try:
        while True:
            try:
                if db is None:
                    db = Database(s)
                tick(db, provider, s)
            except CONNECTION_ERRORS:
                log.error("Database connection lost, reconnecting")
                if db:
                    db.close()
                db = None
            except Exception:
                log.exception("Unexpected error in the alert loop")
                if db:
                    db.close()
                db = None                        # start from a clean connection
            if args.once:
                break
            time.sleep(s.poll_seconds)
    except KeyboardInterrupt:
        log.info("Stopped")
    finally:
        if db:
            db.close()


if __name__ == "__main__":
    main()