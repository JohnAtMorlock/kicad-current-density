import json
import os

from kicad_current_density import kicad_theme as kt

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "kicad_theme_user.json")


def test_parse_colours():
    assert kt.parse_colour("rgb(255, 255, 255)") == (255, 255, 255)
    assert kt.parse_colour("rgba(1, 2, 3, 0.5)") == (1, 2, 3)
    assert kt.parse_colour("#c83434") == (200, 52, 52)
    assert kt.parse_colour("rgb(300, 0, 0)") is None and kt.parse_colour("blue") is None and kt.parse_colour(5) is None


def test_fixture_theme():
    t = kt.parse_theme(json.load(open(FIX)))
    assert t["background"] == (255, 255, 255)
    assert t["copper"]["f"] == (200, 52, 52) and t["copper"]["b"] == (77, 127, 196)


def test_garbled_and_missing(tmp_path):
    assert kt.parse_theme({"board": {}}) is None and kt.parse_theme([]) is None
    assert kt.load_active_theme([])[0] is None
    d = tmp_path / "9.0"; (d / "colors").mkdir(parents=True)
    (d / "pcbnew.json").write_text(json.dumps({"appearance": {"color_theme": "mine"}}))
    assert kt.load_active_theme([str(d)])[0] is None                      # file missing
    (d / "colors" / "mine.json").write_text("{not json")
    assert kt.load_active_theme([str(d)])[0] is None                      # garbled
    (d / "pcbnew.json").write_text(json.dumps({"appearance": {"color_theme": "_builtin_default"}}))
    t, note = kt.load_active_theme([str(d)])
    assert t is None and "built-in" in note


def test_active_user_theme(tmp_path):
    d = tmp_path / "10.0"; (d / "colors").mkdir(parents=True)
    (d / "pcbnew.json").write_text(json.dumps({"appearance": {"color_theme": "user"}}))
    (d / "colors" / "user.json").write_text(open(FIX).read())
    t, note = kt.load_active_theme([str(d)])
    assert t["background"] == (255, 255, 255) and "user" in note
