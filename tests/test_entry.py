from kicad_current_density import entry
from kicad_current_density import keys


def test_parse_number():
    assert entry.parse_number("2.5") == (2.5, "")
    assert entry.parse_number(" 1,5 ") == (1.5, "")
    assert entry.parse_number("+3") == (3.0, "")
    assert entry.parse_number("\u22124") == (-4.0, "")
    assert entry.parse_number("1e3") == (1000.0, "")
    for bad in ("", "abc", "1.2.3", "5 A", "--1", "nan", "inf"):
        assert entry.parse_number(bad)[0] is None, bad


def test_validate_range_messages():
    assert entry.validate_number("5", 0, 10, "X") == (5.0, "")
    v, msg = entry.validate_number("50", 0, 10, "X")
    assert v is None and "out of range" in msg and "0 to 10" in msg
    v, msg = entry.validate_number("abc", label="X")
    assert v is None and "not a number" in msg
    v, msg = entry.validate_number("", label="X")
    assert v is None and "enter a number" in msg


def test_tab_order():
    o = entry.FIELD_ORDER
    assert o == ["oz", "um", "temp", "plating", "j_disc", "c_cur", "c_dia", "target_dt"]
    assert entry.next_field(o, "oz") == "um"
    assert entry.next_field(o, "target_dt") == "oz"                 # wraps
    assert entry.next_field(o, "um", backwards=True) == "oz"
    assert entry.next_field(o, "oz", backwards=True) == "target_dt"
    assert entry.next_field(o, "c_cur", available=lambda n: n != "c_dia") == "target_dt"
    assert entry.next_field(o, "nope") is None


def test_enter_in_entry_field_commits_not_solves():
    assert keys.key_action(keys.ENTER, "entry") == "commit"
    assert keys.key_action(keys.ENTER, "other") == "solve"
    assert keys.key_action(keys.ENTER, "button") == ""


def test_shortcut_text_lists_the_real_keys():
    from kicad_current_density.docs_text import SHORTCUTS
    for k in ("F5", "Enter", "Esc", "Ctrl+1", "Ctrl+2", "Ctrl+P", "Ctrl+Z", "Ctrl+Y", "Alt+L", "Tab"):
        assert k in SHORTCUTS
