"""Turns the newest risk state of each site into alerts (and cleans up stale ones).

The risk engine writes risk_states. This service READS that table every few seconds instead of
listening to MQTT: a message sent while this service was restarting would be lost, a database row is not.
"""
import logging

from messages import (DEFAULT_TEMPLATES, LEVEL_RANK, RECOMMENDED_ACTION, render_template,
                      utcnow, verification_note)

log = logging.getLogger("alerts")

RANK_SQL = "CASE level WHEN 'watch' THEN 1 WHEN 'warning' THEN 2 WHEN 'critical' THEN 3 ELSE 0 END"


def site_filter(site_ids, column="site_id"):
    """SQL fragment + parameters limiting a query to some sites (used by the tests)."""
    if site_ids is None:
        return "", {}
    return f" AND {column} = ANY(:site_ids)", {"site_ids": list(site_ids)}


def latest_states(db, s, site_ids=None):
    extra, params = site_filter(site_ids)
    return db.query(
        f"""SELECT DISTINCT ON (site_id) id, site_id, time, level, confidence
            FROM risk_states
            WHERE time > now() - interval '1 minute' * :age {extra}
            ORDER BY site_id, time DESC, id DESC""",
        age=s.state_max_age_minutes, **params)


def is_low_confidence(confidence, s):
    """A missing confidence counts as low: we never warn the public on data of unknown quality."""
    return confidence is None or confidence < s.min_confidence


def recent_ranks(db, site_id, s):
    """Highest alert level raised recently for the site: (any alert, confirmed alerts only).
    An alert is confirmed when it is a normal one, or when an authority acknowledged a verification one."""
    row = db.one(
        f"""SELECT COALESCE(max(r), 0) AS any_rank,
                   COALESCE(max(r) FILTER (WHERE NOT needs_verification OR status IN ('acknowledged', 'sent')), 0)
                       AS confirmed_rank
            FROM (SELECT needs_verification, status, {RANK_SQL} AS r
                  FROM alerts
                  WHERE site_id = :site AND status <> 'dismissed'
                    AND created_at > now() - interval '1 minute' * :cooldown) a""",
        site=site_id, cooldown=s.cooldown_minutes)
    return row["any_rank"], row["confirmed_rank"]


def create_alert(db, state, s):
    """Insert the alert for a risk state. Return its id."""
    site = db.one("SELECT name FROM sites WHERE id = :id", id=state["site_id"])
    name = site["name"] if site else f"site {state['site_id']}"
    template = db.one("SELECT body FROM message_templates WHERE level = :l", l=state["level"])
    body = template["body"] if template else DEFAULT_TEMPLATES[state["level"]]
    low = is_low_confidence(state["confidence"], s)
    action = RECOMMENDED_ACTION[state["level"]]
    if low:
        action = verification_note(state["confidence"]) + " " + action
    row = db.one(
        """INSERT INTO alerts (site_id, level, message, recommended_action, status, confidence, needs_verification)
           VALUES (:site, :level, :msg, :action, 'pending', :conf, :low) RETURNING id""",
        site=state["site_id"], level=state["level"],
        msg=render_template(body, name, state["level"], state["time"] or utcnow()),
        action=action, conf=state["confidence"], low=low)
    return row["id"]


def process_risk_states(db, s, site_ids=None):
    """One pass over the newest state of every site. Returns what happened, for logs and tests."""
    done = {"created": 0, "verification": 0, "dismissed": 0}
    for state in latest_states(db, s, site_ids):
        level, rank = state["level"], LEVEL_RANK[state["level"]]
        low = is_low_confidence(state["confidence"], s)

        if rank == 0:
            # Back to normal AND we trust the sensor: pending alerts are out of date.
            # A normal state from a doubtful sensor proves nothing, so it dismisses nothing.
            if not low:
                done["dismissed"] += db.execute(
                    "UPDATE alerts SET status = 'dismissed' WHERE site_id = :site AND status = 'pending'",
                    site=state["site_id"])
            continue

        any_rank, confirmed_rank = recent_ranks(db, state["site_id"], s)
        if (any_rank if low else confirmed_rank) >= rank:
            continue                                       # already alerted at this level or higher

        with db.transaction():
            alert_id = create_alert(db, state, s)
            if not low:
                # a confirmed alert makes older "please verify" alerts of this site useless
                db.execute(
                    f"""UPDATE alerts SET status = 'dismissed'
                        WHERE site_id = :site AND status = 'pending' AND needs_verification
                          AND id <> :id AND {RANK_SQL} <= :rank""",
                    site=state["site_id"], id=alert_id, rank=rank)
        done["verification" if low else "created"] += 1
        log.info("Alert #%s: site %s level %s (%s)", alert_id, state["site_id"], level,
                 "needs verification" if low else "confirmed")
    return done