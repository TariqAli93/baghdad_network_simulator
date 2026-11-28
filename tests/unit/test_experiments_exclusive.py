"""New experiments are created exclusively: a new configuration never replaces a file that exists under its id (two
creations in the same second with the same name and random suffix); on a collision it is written under a new id."""

import json

import pytest

from bns.app import experiments as xp
from test_experiments import config


def test_a_new_experiment_never_replaces_an_existing_file(tmp_path):
    e = config()
    taken = xp.folder(tmp_path) / f"{e.experiment_id}.json"
    taken.parent.mkdir(parents=True)
    taken.write_text('{"keep": true}', encoding="utf-8")
    saved = xp.save_new(tmp_path, e)
    assert saved.experiment_id != e.experiment_id                         # written under a new id
    assert json.loads(taken.read_text(encoding="utf-8")) == {"keep": True}
    assert xp.load(tmp_path, saved.experiment_id) == saved
    assert saved.name == e.name and saved.stations == e.stations


def test_the_same_configuration_saved_twice_as_new_gives_two_experiments(tmp_path):
    e = config()
    a, b = xp.save_new(tmp_path, e), xp.save_new(tmp_path, e)
    assert a.experiment_id != b.experiment_id
    assert sorted(p.stem for p in xp.folder(tmp_path).glob("*.json")) == sorted([a.experiment_id, b.experiment_id])
    assert not list(xp.folder(tmp_path).glob("*.tmp"))                    # no staging file left behind


def test_duplicate_and_save_as_create_exclusively_with_their_origin(tmp_path):
    a = xp.save_new(tmp_path, config())
    c = xp.duplicate_new(tmp_path, a.experiment_id, "copy")
    s = xp.save_as_new(tmp_path, a, "6G at the same sites")
    assert c.origin == {"duplicated_from": a.experiment_id} and s.origin == {"saved_as_from": a.experiment_id}
    assert len({a.experiment_id, c.experiment_id, s.experiment_id}) == 3
    assert c.stations == a.stations == s.stations and c.created_utc <= c.modified_utc


def test_a_new_experiment_needs_a_name(tmp_path):
    with pytest.raises(ValueError):
        xp.save_new(tmp_path, config(name="  "))
