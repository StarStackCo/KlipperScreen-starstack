# STARSTACK-ADDED: checks when the update progress page may open (FORK_CHANGES.md #66)
# Run: python tools/starstack/test_ss_updating.py   (GTK is faked: logic only, not layout)
import builtins
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

builtins._ = lambda s: s  # KlipperScreen installs gettext's _ at start-up
sys.modules["gi"] = MagicMock()
sys.modules["gi.repository"] = MagicMock()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from ks_includes import starstack as ss  # noqa: E402


def opens(*pages, updating=True, dialog="dialog"):
    screen = SimpleNamespace(
        _cur_panels=list(pages),
        panels={},
        state=SimpleNamespace(updating=updating),
        base_panel=SimpleNamespace(update_dialog=dialog),
        show_panel=MagicMock(),
    )
    assert ss.show_update_page(screen) is False  # an idle callback must not repeat
    return screen.show_panel.called


assert opens("ss_home")
assert opens("ss_settings", "ss_updates")
assert not opens("ss_home", updating=False)
assert not opens("ss_home", dialog=None)
assert not opens()  # nothing on screen yet
assert not opens("ss_home", "ss_updating")  # already open
assert not opens("ss_home", "ss_updating", "ss_dialog")  # STOP question over it
assert not opens("ss_home", "ss_dialog")
assert not opens("ss_stopped")
assert not opens("ss_starting")
assert not opens("ss_setup", "ss_network")

# The calls panels/base_panel.py makes on the dialog
base = MagicMock()
d = ss.UpdateDialog(base)
assert d.close_blocked
d.close_blocked = False  # 300 s without "complete"
d.close.set_visible.assert_called_with(True)
assert d.get_widget_for_response("ok") is d.close
for text, title in (("Klipper updated", "Update finished"), ("Error updating", "Update failed")):
    d.log.get_text.return_value = text
    d.set_response_sensitive("ok", True)
    d.title.set_text.assert_called_with(title)

print("update page OK")
