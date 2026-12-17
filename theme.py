"""Sea-glass surfaces shared by both desktop views."""
from tkinter import ttk

TIDE = '#082b3a'
RAISE = '#174352'
WELL = '#06212d'
SHELL = '#e9faf3'
MIST = '#b9d9d4'
GLASS = '#6bd6c4'
SUN = '#f6c978'
INK = '#12313a'


def apply_theme(root, font, heading):
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('Ocean.TFrame', background=TIDE)
    style.configure('Title.TLabel', background=TIDE, foreground=SHELL, font=heading)
    style.configure('TButton', font=font, padding=(12, 8), background=RAISE,
                    foreground=SHELL, bordercolor=RAISE, lightcolor='#366272',
                    darkcolor=WELL, focuscolor=GLASS, relief='raised')
    style.map('TButton', background=[('pressed', WELL), ('active', '#23586a')],
              bordercolor=[('focus', GLASS)], relief=[('pressed', 'sunken')])
    style.configure('TMenubutton', font=font, padding=(10, 7), background=RAISE,
                    foreground=SHELL, arrowcolor=SHELL, bordercolor=RAISE,
                    lightcolor='#366272', darkcolor=WELL, relief='raised')
    style.map('TMenubutton', background=[('active', '#23586a')],
              bordercolor=[('focus', GLASS)])
    style.configure('TScrollbar', background=RAISE, troughcolor=WELL,
                    bordercolor=WELL, arrowcolor=MIST)
    style.configure('Glass.TFrame', background=MIST)
    style.configure('Glass.TLabel', background=MIST, foreground=INK, font=font)


def recess(frame):
    frame.configure(style='Ocean.TFrame', padding=4)
    style = ttk.Style(frame)
    style.configure('Well.TFrame', background=WELL, bordercolor=WELL,
                    lightcolor='#041b25', darkcolor='#245263', relief='sunken', borderwidth=3)
    frame.configure(style='Well.TFrame')
