"""Needs: docker compose up -d and the migration 004_alerts_sms.sql applied."""
from dataclasses import replace

import pytest

from conftest import BAD_PHONE, PHONES, acknowledge, add_state, age_alert, alerts_of, queued_phones
from creator import process_risk_states
from dispatcher import claim_sms, deliver_due, release_alert, release_due
from main import tick
from providers import SendResult


# ======================= creating alerts =======================
def test_confirmed_state_creates_a_pending_alert(db, s, world):
    site = world["site"]
    add_state(db, site, "warning", 0.9)
    assert process_risk_states(db, s, [site]) == {"created": 1, "verification": 0, "dismissed": 0}
    (a,) = alerts_of(db, site)
    assert (a["level"], a["status"], a["needs_verification"]) == ("warning", "pending", False)
    assert "TEST-Alert site" in a["message"] and "WARNING" in a["message"]
    assert a["recommended_action"].startswith("Avoid the area")
    assert a["confidence"] == pytest.approx(0.9)
    assert a["sms_sent_at"] is None


def test_normal_level_creates_nothing(db, s, world):
    add_state(db, world["site"], "normal", 0.9)
    assert process_risk_states(db, s, [world["site"]])["created"] == 0
    assert alerts_of(db, world["site"]) == []


@pytest.mark.parametrize("confidence", [0.2, 0.59, None])
def test_low_or_missing_confidence_needs_verification(db, s, world, confidence):
    add_state(db, world["site"], "critical", confidence)
    assert process_risk_states(db, s, [world["site"]]) == {"created": 0, "verification": 1, "dismissed": 0}
    (a,) = alerts_of(db, world["site"])
    assert a["needs_verification"] is True
    assert a["recommended_action"].startswith("VERIFY ON SITE")


def test_confidence_exactly_at_the_limit_is_trusted(db, s, world):
    add_state(db, world["site"], "watch", s.min_confidence)
    assert process_risk_states(db, s, [world["site"]])["created"] == 1


def test_same_state_polled_again_makes_no_second_alert(db, s, world):
    add_state(db, world["site"], "warning", 0.9)
    for _ in range(3):
        process_risk_states(db, s, [world["site"]])
    assert len(alerts_of(db, world["site"])) == 1


def test_escalation_makes_a_new_alert_but_not_the_other_way(db, s, world):
    site = world["site"]
    add_state(db, site, "warning", 0.9)
    process_risk_states(db, s, [site])
    add_state(db, site, "critical", 0.9)
    process_risk_states(db, s, [site])
    assert [a["level"] for a in alerts_of(db, site)] == ["warning", "critical"]
    add_state(db, site, "warning", 0.9)            # the water went down a little
    process_risk_states(db, s, [site])
    assert len(alerts_of(db, site)) == 2


def test_repeated_doubtful_states_make_one_verification_alert(db, s, world):
    for _ in range(3):
        add_state(db, world["site"], "critical", 0.3)
        process_risk_states(db, s, [world["site"]])
    assert len(alerts_of(db, world["site"])) == 1


def test_a_confirmed_state_replaces_the_verification_alert(db, s, world):
    site = world["site"]
    add_state(db, site, "critical", 0.3)
    process_risk_states(db, s, [site])
    add_state(db, site, "critical", 0.95)           # the sensor recovered and confirms the danger
    assert process_risk_states(db, s, [site])["created"] == 1
    verification, confirmed = alerts_of(db, site)
    assert verification["status"] == "dismissed"
    assert (confirmed["status"], confirmed["needs_verification"]) == ("pending", False)


def test_a_verified_alert_prevents_a_second_public_alert(db, s, world):
    site = world["site"]
    add_state(db, site, "critical", 0.3)
    process_risk_states(db, s, [site])
    acknowledge(db, alerts_of(db, site)[0]["id"])   # an authority checked on site
    add_state(db, site, "critical", 0.95)
    process_risk_states(db, s, [site])
    assert len(alerts_of(db, site)) == 1


def test_old_states_are_ignored(db, s, world):
    add_state(db, world["site"], "critical", 0.9, age_minutes=s.state_max_age_minutes + 15)
    process_risk_states(db, s, [world["site"]])
    assert alerts_of(db, world["site"]) == []


def test_only_the_newest_state_counts(db, s, world):
    add_state(db, world["site"], "critical", 0.9, age_minutes=10)
    add_state(db, world["site"], "normal", 0.9, age_minutes=1)
    process_risk_states(db, s, [world["site"]])
    assert alerts_of(db, world["site"]) == []


def test_back_to_normal_dismisses_pending_alerts(db, s, world):
    site = world["site"]
    add_state(db, site, "warning", 0.9, age_minutes=5)
    process_risk_states(db, s, [site])
    add_state(db, site, "normal", 0.9)
    assert process_risk_states(db, s, [site])["dismissed"] == 1
    assert alerts_of(db, site)[0]["status"] == "dismissed"


def test_normal_from_a_doubtful_sensor_dismisses_nothing(db, s, world):
    site = world["site"]
    add_state(db, site, "critical", 0.9, age_minutes=5)
    process_risk_states(db, s, [site])
    add_state(db, site, "normal", 0.1)               # a dead sensor proves nothing
    assert process_risk_states(db, s, [site])["dismissed"] == 0
    assert alerts_of(db, site)[0]["status"] == "pending"


def test_normal_does_not_touch_alerts_already_sent(db, s, world):
    site = world["site"]
    add_state(db, site, "critical", 0.9, age_minutes=5)
    process_risk_states(db, s, [site])
    acknowledge(db, alerts_of(db, site)[0]["id"])
    release_due(db, s, [site])
    add_state(db, site, "normal", 0.9)
    process_risk_states(db, s, [site])
    assert alerts_of(db, site)[0]["status"] == "sent"


def test_template_from_the_database_is_used(db, s, world):
    old = db.one("SELECT body FROM message_templates WHERE level = 'watch'")
    db.execute("UPDATE message_templates SET body = 'CUSTOM {site} {level}' WHERE level = 'watch'")
    try:
        add_state(db, world["site"], "watch", 0.9)
        process_risk_states(db, s, [world["site"]])
        assert alerts_of(db, world["site"])[0]["message"] == "CUSTOM TEST-Alert site WATCH"
    finally:
        db.execute("UPDATE message_templates SET body = :b WHERE level = 'watch'", b=old["body"])


# ======================= releasing alerts =======================
def make_alert(db, s, world, level="warning", confidence=0.9, age_minutes=0):
    add_state(db, world["site"], level, confidence)
    process_risk_states(db, s, [world["site"]])
    alert = alerts_of(db, world["site"])[-1]
    if age_minutes:
        age_alert(db, alert["id"], age_minutes)
    return alert["id"]


def test_acknowledged_alert_is_released_to_the_right_people(db, s, world):
    alert_id = make_alert(db, s, world)
    acknowledge(db, alert_id)
    assert release_due(db, s, [world["site"]])["released_ack"] == 1

    (a,) = alerts_of(db, world["site"])
    assert (a["status"], a["release_reason"]) == ("sent", "acknowledged") and a["sms_sent_at"] is not None
    rows = queued_phones(db, alert_id)
    assert rows[PHONES["authority"]]["status"] == "pending"
    assert rows[PHONES["subscriber"]]["status"] == "pending"
    assert PHONES["everywhere"] in rows                         # opted in and picked no site: every site
    assert PHONES["stranger"] not in rows                       # never opted in
    assert PHONES["elsewhere"] not in rows                      # opted in, but only for another site
    assert PHONES["withdrawn"] not in rows                      # picked this site, then opted out
    assert rows[BAD_PHONE]["status"] == "failed" and rows[BAD_PHONE]["last_error"] == "invalid phone number"
    assert rows[PHONES["subscriber"]]["body"] == a["message"]


def test_recipients_follow_the_opt_in_rules(db, world):
    from dispatcher import recipients
    site, other = world["site"], db.one("SELECT id FROM sites WHERE name = 'TEST-Other site'")["id"]
    phones = lambda sid: {r["phone"] for r in recipients(db, sid)}
    here = phones(site)
    assert {PHONES["authority"], PHONES["subscriber"], PHONES["everywhere"]} <= here
    assert not here & {PHONES["stranger"], PHONES["elsewhere"], PHONES["withdrawn"]}
    there = phones(other)
    assert {PHONES["authority"], PHONES["everywhere"], PHONES["elsewhere"]} <= there
    assert not there & {PHONES["subscriber"], PHONES["stranger"], PHONES["withdrawn"]}


def test_a_citizen_who_opts_out_stops_receiving_sms(db, world):
    from dispatcher import recipients
    assert PHONES["subscriber"] in {r["phone"] for r in recipients(db, world["site"])}
    db.execute("UPDATE users SET sms_opt_in = FALSE, sms_opt_out_at = now() WHERE id = :u", u=world["users"]["subscriber"])
    assert PHONES["subscriber"] not in {r["phone"] for r in recipients(db, world["site"])}


def test_staff_do_not_need_to_opt_in(db, world):
    from dispatcher import recipients
    assert PHONES["authority"] in {r["phone"] for r in recipients(db, world["site"])}


def test_an_alert_is_released_only_once(db, s, world):
    alert_id = make_alert(db, s, world)
    acknowledge(db, alert_id)
    release_due(db, s, [world["site"]])
    count = len(queued_phones(db, alert_id))
    assert release_due(db, s, [world["site"]]) == {"released_ack": 0, "released_auto": 0, "expired": 0}
    assert release_alert(db, alert_id, "acknowledged", "acknowledged", s) is None
    assert len(queued_phones(db, alert_id)) == count


def test_an_alert_nobody_acknowledged_is_not_sent_if_it_is_only_a_warning(db, s, world):
    alert_id = make_alert(db, s, world, "warning", age_minutes=s.countdown_seconds / 60 + 5)
    assert release_due(db, s, [world["site"]])["released_auto"] == 0
    assert queued_phones(db, alert_id) == {}
    assert alerts_of(db, world["site"])[0]["status"] == "pending"


def test_critical_alert_is_sent_automatically_after_the_countdown(db, s, world):
    alert_id = make_alert(db, s, world, "critical", age_minutes=s.countdown_seconds / 60 + 1)
    assert release_due(db, s, [world["site"]])["released_auto"] == 1
    assert alerts_of(db, world["site"])[0]["release_reason"] == "auto_timeout"
    assert PHONES["subscriber"] in queued_phones(db, alert_id)


def test_critical_alert_waits_during_the_countdown(db, s, world):
    alert_id = make_alert(db, s, world, "critical", age_minutes=0.5)
    assert release_due(db, s, [world["site"]])["released_auto"] == 0
    assert queued_phones(db, alert_id) == {}


def test_a_doubtful_critical_alert_is_never_sent_automatically(db, s, world):
    alert_id = make_alert(db, s, world, "critical", confidence=0.2, age_minutes=s.countdown_seconds / 60 + 5)
    assert release_due(db, s, [world["site"]])["released_auto"] == 0
    assert queued_phones(db, alert_id) == {}


def test_acknowledging_a_verification_alert_releases_the_public_sms(db, s, world):
    alert_id = make_alert(db, s, world, "critical", confidence=0.2)
    acknowledge(db, alert_id)
    release_due(db, s, [world["site"]])
    assert PHONES["subscriber"] in queued_phones(db, alert_id)


def test_auto_send_levels_are_configurable(db, s, world):
    both = replace(s, auto_send_levels=frozenset({"warning", "critical"}))
    make_alert(db, both, world, "warning", age_minutes=both.countdown_seconds / 60 + 1)
    assert release_due(db, both, [world["site"]])["released_auto"] == 1
    none = replace(s, auto_send_levels=frozenset())
    cid = make_alert(db, none, world, "critical", age_minutes=none.countdown_seconds / 60 + 1)
    assert release_due(db, none, [world["site"]])["released_auto"] == 0
    assert queued_phones(db, cid) == {}


def test_unanswered_alerts_expire(db, s, world):
    make_alert(db, s, world, "warning", age_minutes=s.expire_minutes + 1)
    assert release_due(db, s, [world["site"]])["expired"] == 1
    assert alerts_of(db, world["site"])[0]["status"] == "dismissed"


def test_a_critical_alert_is_sent_before_it_can_expire(db, s, world):
    alert_id = make_alert(db, s, world, "critical", age_minutes=s.expire_minutes + 1)
    done = release_due(db, s, [world["site"]])
    assert done["released_auto"] == 1 and done["expired"] == 0
    assert queued_phones(db, alert_id)


def test_nothing_is_sent_to_nobody_but_the_alert_is_still_closed(db, s, world):
    db.execute("DELETE FROM subscriptions WHERE site_id = :s", s=world["site"])
    db.execute("UPDATE users SET phone = NULL WHERE email LIKE 'test-%@alerts.test'")
    # other real users with phones may exist in the dev database: only check that nothing breaks
    alert_id = make_alert(db, s, world)
    acknowledge(db, alert_id)
    assert release_due(db, s, [world["site"]])["released_ack"] == 1
    assert not set(queued_phones(db, alert_id)) & set(PHONES.values())


# ======================= delivering SMS =======================
def released(db, s, world, level="warning"):
    alert_id = make_alert(db, s, world, level)
    acknowledge(db, alert_id)
    release_due(db, s, [world["site"]])
    return alert_id


def test_due_sms_are_sent_and_logged(db, s, world, provider):
    alert_id = released(db, s, world)
    done = deliver_due(db, provider, s, [world["site"]])
    assert done["sent"] >= 2 and done["failed"] == 0
    rows = queued_phones(db, alert_id)
    for who in ("authority", "subscriber"):
        row = rows[PHONES[who]]
        assert row["status"] == "sent" and row["attempts"] == 1
        assert row["provider"] == "mock" and row["provider_message_id"].startswith("mock-")
        assert row["sent_at"] is not None
    assert (PHONES["subscriber"], alerts_of(db, world["site"])[0]["message"]) in provider.sent
    assert PHONES["stranger"] not in dict(provider.sent)
    assert BAD_PHONE not in dict(provider.sent)                 # invalid numbers never reach the provider


def test_nothing_is_sent_twice(db, s, world, provider):
    released(db, s, world)
    deliver_due(db, provider, s, [world["site"]])
    count = len(provider.sent)
    assert deliver_due(db, provider, s, [world["site"]]) == {"sent": 0, "retry": 0, "failed": 0}
    assert len(provider.sent) == count


def test_a_temporary_failure_is_retried_later(db, s, world, provider):
    alert_id = released(db, s, world)
    only_me = {PHONES["authority"]}
    db.execute("DELETE FROM sms_log WHERE alert_id = :a AND phone <> :p", a=alert_id, p=PHONES["authority"])
    provider.fail_next = [SendResult(False, error="provider is busy")]

    assert deliver_due(db, provider, s, [world["site"]]) == {"sent": 0, "retry": 1, "failed": 0}
    row = queued_phones(db, alert_id)[PHONES["authority"]]
    assert row["status"] == "pending" and row["attempts"] == 1 and row["last_error"] == "provider is busy"
    wait = db.one("SELECT extract(epoch FROM next_attempt_at - now()) AS w FROM sms_log WHERE id = :i", i=row["id"])["w"]
    assert 0 < wait <= s.retry_base_seconds

    assert deliver_due(db, provider, s, [world["site"]])["sent"] == 0          # not due yet
    db.execute("UPDATE sms_log SET next_attempt_at = now() WHERE id = :i", i=row["id"])
    assert deliver_due(db, provider, s, [world["site"]])["sent"] == 1
    row = queued_phones(db, alert_id)[PHONES["authority"]]
    assert row["status"] == "sent" and row["attempts"] == 2 and row["last_error"] is None


def test_the_delay_between_retries_grows(db, s, world, provider):
    alert_id = released(db, s, world)
    db.execute("DELETE FROM sms_log WHERE alert_id = :a AND phone <> :p", a=alert_id, p=PHONES["authority"])
    waits = []
    for _ in range(2):
        provider.fail_next = [SendResult(False, error="busy")]
        deliver_due(db, provider, s, [world["site"]])
        row = queued_phones(db, alert_id)[PHONES["authority"]]
        waits.append(db.one("SELECT extract(epoch FROM next_attempt_at - now()) AS w FROM sms_log WHERE id = :i",
                            i=row["id"])["w"])
        db.execute("UPDATE sms_log SET next_attempt_at = now() WHERE id = :i", i=row["id"])
    assert waits[0] == pytest.approx(s.retry_base_seconds, abs=3)
    assert waits[1] == pytest.approx(2 * s.retry_base_seconds, abs=3)


def test_it_gives_up_after_the_maximum_number_of_attempts(db, s, world, provider):
    alert_id = released(db, s, world)
    db.execute("DELETE FROM sms_log WHERE alert_id = :a AND phone <> :p", a=alert_id, p=PHONES["authority"])
    for attempt in range(1, s.max_attempts + 1):
        provider.fail_next = [SendResult(False, error="down")]
        deliver_due(db, provider, s, [world["site"]])
        db.execute("UPDATE sms_log SET next_attempt_at = now() WHERE alert_id = :a", a=alert_id)
    row = queued_phones(db, alert_id)[PHONES["authority"]]
    assert row["status"] == "failed" and row["attempts"] == s.max_attempts and row["last_error"] == "down"
    assert deliver_due(db, provider, s, [world["site"]])["sent"] == 0


def test_a_permanent_failure_is_not_retried(db, s, world, provider):
    alert_id = released(db, s, world)
    provider.permanent_numbers = {PHONES["authority"]}
    deliver_due(db, provider, s, [world["site"]])
    row = queued_phones(db, alert_id)[PHONES["authority"]]
    assert row["status"] == "failed" and row["attempts"] == 1
    assert queued_phones(db, alert_id)[PHONES["subscriber"]]["status"] == "sent"   # the others still get theirs


def test_a_provider_that_crashes_does_not_stop_the_others(db, s, world):
    alert_id = released(db, s, world)

    class Crashing:
        name = "crashing"
        calls = 0

        def send(self, to, body):
            Crashing.calls += 1
            if Crashing.calls == 1:
                raise RuntimeError("bug in the provider")
            return SendResult(True, message_id="ok")

    done = deliver_due(db, Crashing(), s, [world["site"]])
    assert done["retry"] >= 1 and done["sent"] >= 1
    assert "provider crashed" in " ".join(r["last_error"] or "" for r in queued_phones(db, alert_id).values())


def test_only_one_worker_can_claim_an_sms(db, s, world):
    alert_id = released(db, s, world)
    sms_id = queued_phones(db, alert_id)[PHONES["authority"]]["id"]
    assert claim_sms(db, sms_id, s) is True
    assert claim_sms(db, sms_id, s) is False          # already leased by the first worker
    db.execute("UPDATE sms_log SET next_attempt_at = now() - interval '1 second' WHERE id = :i", i=sms_id)
    assert claim_sms(db, sms_id, s) is True           # a crashed worker's lease runs out: claimable again


def test_a_sent_sms_cannot_be_claimed(db, s, world, provider):
    alert_id = released(db, s, world)
    deliver_due(db, provider, s, [world["site"]])
    sms_id = queued_phones(db, alert_id)[PHONES["authority"]]["id"]
    db.execute("UPDATE sms_log SET next_attempt_at = now() - interval '1 second' WHERE id = :i", i=sms_id)
    assert claim_sms(db, sms_id, s) is False          # status is 'sent', not 'pending'


def test_a_row_being_sent_cannot_be_picked_up_again(db, s, world):
    alert_id = released(db, s, world)
    # keep exactly two SMS in the queue, so the test is exact
    db.execute("DELETE FROM sms_log WHERE alert_id = :a AND phone NOT IN (:p1, :p2)",
               a=alert_id, p1=PHONES["authority"], p2=PHONES["subscriber"])
    first, second = [r["phone"] for r in db.query("SELECT phone FROM sms_log WHERE alert_id = :a ORDER BY id", a=alert_id)]
    inner_sent = []

    class Inner:
        name = "inner"

        def send(self, to, body):
            inner_sent.append(to)
            return SendResult(True, message_id="inner")

    class Outer:
        name = "outer"
        sent = []

        def send(self, to, body):
            # while this SMS is "in flight", a second worker looks for due messages
            deliver_due(db, Inner(), s, [world["site"]])
            Outer.sent.append(to)
            return SendResult(True, message_id="outer")

    deliver_due(db, Outer(), s, [world["site"]], limit=1)
    assert Outer.sent == [first]          # the first SMS was sent by the first worker only...
    assert inner_sent == [second]         # ...the second worker could only take the OTHER one
    rows = queued_phones(db, alert_id)
    assert rows[first]["status"] == rows[second]["status"] == "sent"
    assert rows[first]["attempts"] == rows[second]["attempts"] == 1


# ======================= the whole chain =======================
def test_full_chain_from_risk_state_to_sms(db, s, world, provider):
    site = world["site"]
    add_state(db, site, "critical", 0.95)

    first = tick_for(db, provider, s, site)
    assert first["created"] == 1 and first["released_auto"] == 0 and provider.sent == []   # countdown running

    age_alert(db, alerts_of(db, site)[0]["id"], s.countdown_seconds / 60 + 1)               # nobody answered
    second = tick_for(db, provider, s, site)
    assert second["released_auto"] == 1 and second["sent"] >= 2
    texts = dict(provider.sent)
    assert PHONES["authority"] in texts and PHONES["subscriber"] in texts and PHONES["stranger"] not in texts
    assert "CRITICAL" in texts[PHONES["subscriber"]]
    assert alerts_of(db, site)[0]["status"] == "sent"


def tick_for(db, provider, s, site):
    """main.tick() for one test site only (the real one looks at every site)."""
    return {**process_risk_states(db, s, [site]), **release_due(db, s, [site]),
            **deliver_due(db, provider, s, [site])}


def test_main_tick_is_callable(db, s, provider):
    assert set(tick(db, provider, s)) >= {"created", "verification", "dismissed", "released_ack",
                                          "released_auto", "expired", "sent", "retry", "failed"}
