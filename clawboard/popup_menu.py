"""Native popup menu ownership for the panel and its dialogs."""
import tkinter as tk

from clawboard.config import FONT
from clawboard.theme import T


def new_popup_menu(host, *, font=FONT, flat=True):
    """Retain at most one native popup per window, even after dismissal."""
    previous = getattr(host, '_clawboard_popup', None)
    if previous is not None:
        try:
            previous.destroy()
        except tk.TclError:
            pass
    appearance = dict(bd=0, relief='flat') if flat else {}
    menu = tk.Menu(host, tearoff=0, bg=T['panel'], fg=T['fg'], font=font,
                   activebackground=T['card_h'], activeforeground=T['fg'],
                   **appearance)
    host._clawboard_popup = menu
    return menu
