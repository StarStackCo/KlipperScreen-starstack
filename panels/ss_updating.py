# STARSTACK-ADDED: update progress beside the rail, so STOP stays reachable (FORK_CHANGES.md #66)
# Shows ks_includes.starstack.UpdateDialog, which replaces upstream's full-screen update dialog
# (hook #65). Opened by starstack.show_update_page(), never directly.
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from ks_includes import starstack as ss
from ks_includes.screen_panel import ScreenPanel


class Panel(ScreenPanel):
    def __init__(self, screen, title, **kwargs):
        super().__init__(screen, title)
        dialog = screen.base_panel.update_dialog
        if dialog is None:  # rebuilt after the update was closed
            return
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True)
        card.get_style_context().add_class("ss-dialog")
        for widget in (dialog.title, dialog.note, dialog.scroll, dialog.close):
            if widget.get_parent():  # the page is rebuilt when Klipper restarts mid-update
                widget.get_parent().remove(widget)
            card.pack_start(widget, widget is dialog.scroll, True, 0)
        page = ss.page_box()
        page.pack_start(card, True, True, 0)
        self.content.add(page)
        self.content.show_all()

    def back(self):
        return True  # only its Close button leaves
