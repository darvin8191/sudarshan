"""D13: push.db and the owner's key: once only, the switches off until he turns them on, a phone's
address kept in the file and nowhere else, and a key that is made once and never replaced."""

from __future__ import annotations

import os
import sqlite3
import stat

import pytest
from owner_push_kit import NOW, Phone
from push_testkit import b64url, point

from sudarshan.push import VapidKeyError
from sudarshan.push.owner import contract as c
from sudarshan.push.owner import keys, migrate, migrations
from sudarshan.push.owner.store import (
    KEEP_MESSAGES_MS,
    REMOVED_MAX,
    PushStore,
    StoreError,
    TooManyDevices,
    VersionConflict,
    mark_of,
)

DAY = 86_400_000


@pytest.fixture
def store(tmp_path):
    made = PushStore(tmp_path / "state" / c.DB_FILENAME)
    yield made
    made.close()


def keep(store, phone: Phone, *, made_with="KEY-A", now=NOW, **more):
    return store.device_put(endpoint=phone.endpoint, p256dh=b64url(point(phone.key)),
                            auth=b64url(phone.secret), made_with=made_with, label="Chrome",
                            now=now, **more)  # fmt: skip


def test_every_kind_is_off_and_details_are_hidden_until_he_says_otherwise(store):
    assert store.settings() == {
        "kinds": dict.fromkeys([k.name for k in c.KINDS], False), "hide": True, "version": 1}  # fmt: skip
    after = store.settings_set(1, {"orders": True}, None)
    assert after["kinds"]["orders"] and not after["kinds"]["market"] and after["hide"]
    assert after["version"] == 2 and store.settings() == after
    with pytest.raises(VersionConflict):  # another screen's older page
        store.settings_set(1, {"market": True}, None)
    assert store.settings() == after
    assert store.settings_set(2, None, False)["hide"] is False


def test_a_kind_a_newer_release_knew_and_a_damaged_record_read_as_off(store):
    with sqlite3.connect(store.path) as raw:
        raw.execute("INSERT INTO meta VALUES ('settings', ?)",
                    ('{"kinds": {"orders": "yes", "later": true}, "hide": null, "version": 4}',))  # fmt: skip
    held = store.settings()
    assert held["kinds"] == dict.fromkeys([k.name for k in c.KINDS], False)
    assert held["hide"] is True and held["version"] == 4  # hidden unless he plainly said no
    with sqlite3.connect(store.path) as raw:
        raw.execute("UPDATE meta SET value = '{not json'")
    assert store.settings()["version"] == 1


def test_a_message_is_claimed_once_across_a_restart(tmp_path):
    path = tmp_path / c.DB_FILENAME
    first = PushStore(path)
    assert first.claim([("a", "orders"), ("b", "orders"), ("a", "orders")], NOW) == {"a", "b"}
    first.close()
    second = PushStore(path)
    assert second.claim([("a", "orders"), ("c", "market")], NOW + 1) == {"c"}
    # Forgotten only after longer than any message may live.
    assert KEEP_MESSAGES_MS >= 2 * max(kind.keep_s for kind in c.KINDS) * 1000
    assert second.prune(NOW + KEEP_MESSAGES_MS) == 0
    assert second.prune(NOW + KEEP_MESSAGES_MS + 2) == 3
    second.close()


def test_no_words_of_a_message_are_ever_in_the_file(store):
    store.claim([("order:1", "orders")], NOW)
    with sqlite3.connect(store.path) as raw:
        columns = [row[1] for row in raw.execute("PRAGMA table_info(message)")]
    assert columns == ["id", "kind", "taken_ms"]


def test_phones_are_added_kept_and_removed_by_their_marks(store):
    one, two = Phone(1), Phone(2)
    mark, new = keep(store, one)
    assert (mark, new) == (mark_of(one.endpoint), True) and c.mark_ok(mark)
    assert keep(store, one, now=NOW + 5) == (mark, False)  # the re-sync on every open
    (held,) = store.devices()
    assert (held.added_ms, held.seen_ms, held.failures) == (NOW, NOW + 5, 0)
    # The browser changed its subscription: the old one goes with the new one's arrival.
    fresh, new = keep(store, two, replaces=mark)
    assert new and [d.mark for d in store.devices()] == [fresh]
    assert store.device_remove(fresh) and not store.device_remove(fresh)
    assert store.devices() == []


def test_a_phone_the_owner_took_out_is_remembered_and_one_that_ended_is_not(store):
    """The app puts a phone back by itself when its subscription ended, never when he removed it."""
    one, two = keep(store, Phone(1))[0], keep(store, Phone(2))[0]
    store.device_remove(one, NOW)
    store.device_remove(two)  # the push service said it is gone
    store.device_remove("f" * 16, NOW)  # not in the list: nothing to remember
    assert store.removed() == [one] and store.devices() == []
    keep(store, Phone(1))  # he turned it on again there himself
    assert store.removed() == []
    for n in range(REMOVED_MAX + 3):
        store.device_remove(keep(store, Phone(n))[0], NOW + n)
    assert len(store.removed()) == REMOVED_MAX
    assert store.removed()[0] == mark_of(Phone(REMOVED_MAX + 2).endpoint), "the newest are kept"


def test_no_more_than_five_phones(store):
    for n in range(c.MAX_DEVICES):
        keep(store, Phone(n))
    with pytest.raises(TooManyDevices) as refused:
        keep(store, Phone(9))
    assert str(refused.value) == c.WORDS["too_many"] and len(store.devices()) == c.MAX_DEVICES
    keep(store, Phone(9), replaces=mark_of(Phone(0).endpoint))  # its own old one makes room


def test_a_phone_that_used_another_key_is_forgotten(store):
    keep(store, Phone(1), made_with="KEY-A")
    keep(store, Phone(2), made_with="KEY-B")
    assert store.drop_other_keys("KEY-B") == 1
    assert [d.mark for d in store.devices()] == [mark_of(Phone(2).endpoint)]


def test_what_reached_and_what_missed(store):
    phone = Phone()
    mark, _ = keep(store, phone)
    store.missed(mark)
    store.missed(mark)
    assert store.devices()[0].failures == 2
    store.reached(mark, "orders", NOW + 9)
    store.reached(mark, c.TEST, NOW + 10)  # a test is not a kind
    (held,) = store.devices()
    assert (held.failures, held.last_ok_ms) == (0, NOW + 10)
    assert store.last_sent() == {"orders": NOW + 9}


def test_an_address_is_in_no_repr_and_no_error(store, monkeypatch):
    phone = Phone()
    keep(store, phone)
    assert "SYNTH" not in repr(store.devices()[0]) and b64url(phone.secret) not in repr(
        store.devices()
    )
    store.engine.dispose()
    with sqlite3.connect(store.path) as raw:
        raw.execute("DROP TABLE device")
    with pytest.raises(StoreError) as refused:
        keep(store, phone)
    told = f"{refused.value} {refused.value.cause} {refused.value.__cause__} {refused.value.args}"
    assert "SYNTH" not in told and "no such table" in refused.value.cause
    assert str(refused.value) == c.WORDS["failed"]


def test_the_folder_and_the_file_are_his_alone(store):
    assert stat.S_IMODE(os.stat(store.path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(store.path.parent).st_mode) == 0o700


def test_a_record_a_newer_release_wrote_is_left_alone(tmp_path, capsys):
    path = tmp_path / c.DB_FILENAME
    PushStore(path).close()
    with sqlite3.connect(path) as raw:
        raw.execute(f"PRAGMA user_version = {migrations.LATEST + 1}")
    with pytest.raises(migrations.SchemaTooNew) as refused:
        PushStore(path)
    assert str(refused.value) == c.WORDS["store_newer"]
    assert migrate.main(["--status", "--path", str(path)]) == 2


def test_the_status_says_what_is_pending_and_makes_nothing(tmp_path, capsys):
    path = tmp_path / "none" / c.DB_FILENAME
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert "pending: [1]" in capsys.readouterr().out and not path.exists()
    assert migrate.main(["--path", str(path), "--port", "1"]) == 0
    assert "applied: [1]" in capsys.readouterr().out
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert "pending: none" in capsys.readouterr().out


# ---- the owner's key


def test_the_key_is_made_once_and_is_his_alone(tmp_path):
    first, made = keys.load(tmp_path / "state", "mailto:push@example.invalid")
    path = tmp_path / "state" / c.VAPID_PRIVATE
    assert made and stat.S_IMODE(path.stat().st_mode) == 0o600
    second, again = keys.load(tmp_path / "state", "mailto:push@example.invalid")
    assert not again and second.public_key == first.public_key and len(first.public_key) == 87
    other, _ = keys.load(tmp_path / "elsewhere", "mailto:push@example.invalid")
    assert other.public_key != first.public_key
    assert sorted(p.name for p in path.parent.iterdir()) == [c.VAPID_PRIVATE]  # no draft left


def test_a_key_that_cannot_be_read_is_never_replaced(tmp_path):
    path = tmp_path / c.VAPID_PRIVATE
    path.write_text("not a key")
    with pytest.raises(VapidKeyError) as refused:
        keys.load(tmp_path, "mailto:push@example.invalid")
    assert "not a key" not in str(refused.value) and path.read_text() == "not a key"


def test_two_starts_at_once_end_with_one_key(tmp_path, monkeypatch):
    """The second to finish finds the name taken and uses that key: never one over the other."""
    real, linked = os.link, []

    def link(source, target, **more):
        if not linked:
            linked.append(True)
            keys._make(tmp_path / c.VAPID_PRIVATE)  # the other start got there first
        return real(source, target, **more)

    monkeypatch.setattr(keys.os, "link", link)
    monkeypatch.setattr(keys.os, "getpid", iter(range(100, 200)).__next__)
    held, _ = keys.load(tmp_path, "mailto:push@example.invalid")
    monkeypatch.undo()
    assert keys.load(tmp_path, "mailto:push@example.invalid")[0].public_key == held.public_key
