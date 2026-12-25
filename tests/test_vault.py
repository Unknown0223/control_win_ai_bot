"""API kalit config.json da ochiq turmasin."""
import json

from controlwin.config import Settings, data_dir


def test_saved_keys_are_not_written_into_config_json():
    Settings(provider="openai", keys={"openai": "maxfiy-kalit"}, speed="tez").save()
    raw = json.loads((data_dir() / "config.json").read_text("utf-8"))
    assert "maxfiy-kalit" not in json.dumps(raw)
    assert not raw.get("keys")
    loaded = Settings.load()
    assert loaded.keys.get("openai") == "maxfiy-kalit"
    assert loaded.speed == "tez"


def test_old_plaintext_keys_move_out_of_config_on_load():
    path = data_dir() / "config.json"
    path.write_text(json.dumps({"provider": "openai", "keys": {"openai": "eski-kalit"}, "speed": "tez"}), "utf-8")
    loaded = Settings.load()
    assert loaded.keys.get("openai") == "eski-kalit"
    raw = json.loads(path.read_text("utf-8"))
    assert "eski-kalit" not in json.dumps(raw)
    assert Settings.load().keys.get("openai") == "eski-kalit"
