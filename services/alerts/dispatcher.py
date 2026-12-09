"""Releases alerts to the public (after an acknowledgement or a countdown) and delivers the SMS."""
import logging

from creator import site_filter
from messages import MAX_SMS_CHARS
from phone import mask_phone, normalize_phone
from providers import SendResult

log = logging.getLogger("sms")


def recipients(db, site_id):
    """Who gets the SMS of an alert at this site.

    - authority and admin users with a phone: always;
    - citizens with a phone who opted in (users.sms_opt_in, set by the SMS subscription endpoint).
      A citizen who also picked some sites (table subscriptions) only gets those sites; one who picked
      none gets every site. Opting out (sms_opt_in = false) always wins."""
    return db.query(
        """SELECT u.id, u.phone FROM users u
           WHERE u.phone IS NOT NULL AND btrim(u.phone) <> ''
             AND (u.role IN ('authority', 'admin')
                  OR (u.role = 'citizen' AND u.sms_opt_in
                      AND (EXISTS (SELECT 1 FROM subscriptions s WHERE s.user_id = u.id AND s.site_id = :site)
                           OR NOT EXISTS (SELECT 1 FROM subscriptions s WHERE s.user_id = u.id))))
           ORDER BY u.id""",
        site=site_id)


def release_alert(db, alert_id, expected_status, reason, s):
    """Hand an alert over for delivery: mark it 'sent' and queue one SMS per recipient.
    Returns the number of SMS queued, or None when the alert was already released (or changed)."""
    with db.transaction():
        # This single UPDATE is the lock: only one caller can ever win it for a given alert.
        alert = db.one(
            """UPDATE alerts SET status = 'sent', sms_sent_at = now(), release_reason = :reason
               WHERE id = :id AND status = :expected AND sms_sent_at IS NULL
               RETURNING id, site_id, message""",
            id=alert_id, expected=expected_status, reason=reason)
        if alert is None:
            return None
        queued = 0
        for person in recipients(db, alert["site_id"]):
            phone = normalize_phone(person["phone"], s.default_country_code)
            if phone is None:
                db.execute(
                    """INSERT INTO sms_log (alert_id, user_id, phone, body, status, last_error)
                       VALUES (:a, :u, :p, :b, 'failed', 'invalid phone number')
                       ON CONFLICT (alert_id, phone) DO NOTHING""",
                    a=alert["id"], u=person["id"], p=str(person["phone"]), b=(alert["message"] or "")[:MAX_SMS_CHARS])
                continue
            queued += db.execute(
                """INSERT INTO sms_log (alert_id, user_id, phone, body)
                   VALUES (:a, :u, :p, :b) ON CONFLICT (alert_id, phone) DO NOTHING""",
                a=alert["id"], u=person["id"], p=phone, b=(alert["message"] or "")[:MAX_SMS_CHARS])
    if queued == 0:
        log.warning("Alert #%s released (%s) but there is nobody to send it to", alert_id, reason)
    else:
        log.info("Alert #%s released (%s): %s SMS queued", alert_id, reason, queued)
    return queued


def release_due(db, s, site_ids=None):
    """1) acknowledged alerts, 2) pending critical alerts nobody answered, 3) expire old pending ones."""
    extra, params = site_filter(site_ids)
    done = {"released_ack": 0, "released_auto": 0, "expired": 0}

    for row in db.query(
            f"SELECT id FROM alerts WHERE status = 'acknowledged' AND sms_sent_at IS NULL {extra} ORDER BY id", **params):
        if release_alert(db, row["id"], "acknowledged", "acknowledged", s) is not None:
            done["released_ack"] += 1

    if s.auto_send_levels:
        for row in db.query(
                f"""SELECT id FROM alerts
                    WHERE status = 'pending' AND NOT needs_verification AND level = ANY(:levels)
                      AND created_at <= now() - interval '1 second' * :countdown {extra} ORDER BY id""",
                levels=sorted(s.auto_send_levels), countdown=s.countdown_seconds, **params):
            if release_alert(db, row["id"], "pending", "auto_timeout", s) is not None:
                done["released_auto"] += 1

    done["expired"] = db.execute(
        f"""UPDATE alerts SET status = 'dismissed'
            WHERE status = 'pending' AND created_at <= now() - interval '1 minute' * :expire {extra}""",
        expire=s.expire_minutes, **params)
    if done["expired"]:
        log.info("%s unanswered alert(s) dismissed", done["expired"])
    return done


def claim_sms(db, sms_id, s):
    """Lease: lock one SMS for a while, so two running services never send the same one.
    True only for the first caller. If the winner dies while sending, the row becomes due again
    when the lease ends."""
    return bool(db.execute(
        """UPDATE sms_log SET next_attempt_at = now() + interval '1 second' * :lease
           WHERE id = :id AND status = 'pending' AND next_attempt_at <= now()""",
        id=sms_id, lease=s.lease_seconds))


def deliver_due(db, provider, s, site_ids=None, limit=50):
    """Send the SMS that are due. Failed ones are retried later, with a growing delay."""
    extra, params = site_filter(site_ids, column="a.site_id")
    done = {"sent": 0, "retry": 0, "failed": 0}
    rows = db.query(
        f"""SELECT l.id, l.phone, l.body, l.attempts FROM sms_log l JOIN alerts a ON a.id = l.alert_id
            WHERE l.status = 'pending' AND l.next_attempt_at <= now() {extra}
            ORDER BY l.id LIMIT :limit""", limit=limit, **params)
    for row in rows:
        if not claim_sms(db, row["id"], s):
            continue                                  # another worker took it first
        try:
            result = provider.send(row["phone"], row["body"])
        except Exception as e:                        # a bug in a provider must not stop the others
            result = SendResult(False, error=f"provider crashed: {e}")
        attempts = row["attempts"] + 1

        if result.ok:
            db.execute(
                """UPDATE sms_log SET status = 'sent', sent_at = now(), attempts = :n, last_error = NULL,
                          provider = :p, provider_message_id = :m WHERE id = :id""",
                n=attempts, p=getattr(provider, "name", "?"), m=result.message_id, id=row["id"])
            done["sent"] += 1
        elif result.permanent or attempts >= s.max_attempts:
            db.execute(
                "UPDATE sms_log SET status = 'failed', attempts = :n, last_error = :e, provider = :p WHERE id = :id",
                n=attempts, e=(result.error or "")[:500], p=getattr(provider, "name", "?"), id=row["id"])
            done["failed"] += 1
            log.error("SMS to %s failed for good after %s attempt(s): %s",
                      mask_phone(row["phone"]), attempts, result.error)
        else:
            wait = s.retry_base_seconds * 2 ** (attempts - 1)
            db.execute(
                """UPDATE sms_log SET attempts = :n, last_error = :e, provider = :p,
                          next_attempt_at = now() + interval '1 second' * :wait WHERE id = :id""",
                n=attempts, e=(result.error or "")[:500], p=getattr(provider, "name", "?"), wait=wait, id=row["id"])
            done["retry"] += 1
            log.warning("SMS to %s failed (%s), retry in %s s", mask_phone(row["phone"]), result.error, wait)
    return done
