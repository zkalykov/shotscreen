"""The look. Dark is the default and is drawn with Vela's greys: a #252525
ground, #2a2a2a cards, soft #323232 insets, off-white ink, one blue accent
for the primary action and a pink for "working" states. Light is the
same system in speedlist's greys. The crop canvas keeps its own dark ground
whatever the theme; the crop rectangle is drawn in the accent."""

from __future__ import annotations

LIGHT = dict(
    bg="#fbfbfc", panel="#ffffff", panel2="#f1f1f4", paneldeep="#e9e9ec",
    shell="#f5f5f5", shell2="#efefef", shelldeep="#ebebeb", shellline="#e8e8e8",
    soft="#f5f5f5", softdeep="#ebebeb",              # the grey insets inside a card
    border="#e9e9ec", border2="#f1f1f4", borderstrong="#dcdce0",
    text="#0b0b0d", ink2="#3c3c43", ink3="#71717a", ink4="#a1a1aa", ink5="#c7c7cd",
    onink="#ffffff",
    accent="#2563eb", accenthover="#1d4ed8", accentdim="#bfd3fb", onaccent="#ffffff",
    accentink="#1d4ed8", pink="#de4479", pinksoft="#fdeef3",
    danger="#de4479", dangersoft="#fdeef3",
    dim="rgba(0,0,0,0.35)",
)
DARK = dict(
    bg="#2f2f2f", panel="#2a2a2a", panel2="#333333", paneldeep="#3a3a3a",
    shell="#252525", shell2="#2b2b2b", shelldeep="#323232", shellline="#343434",
    soft="#323232", softdeep="#3c3c3c",
    border="#3a3a3a", border2="#333333", borderstrong="#4a4a4a",
    text="#f1f1f1", ink2="#d2d2d2", ink3="#9a9a9a", ink4="#797979", ink5="#595959",
    onink="#1c1c1c",
    accent="#3b82f6", accenthover="#4b8ef8", accentdim="#27406b", onaccent="#ffffff",
    accentink="#60a5fa", pink="#de4479", pinksoft="rgba(222,68,121,0.16)",
    danger="#de4479", dangersoft="rgba(222,68,121,0.16)",
    dim="rgba(0,0,0,0.55)",
)

CANVAS_BG = (28, 28, 30)       # the canvas ground, whatever the theme; the crop is drawn in the accent


def tokens_for(pref: str, system_dark: bool) -> dict:
    if pref == "light" or (pref == "system" and not system_dark):
        return LIGHT
    return DARK


def build_qss(t: dict) -> str:
    return f"""
    QWidget {{ font-size: 13px; color: {t['text']}; }}
    QMainWindow, QWidget#root, QWidget#sidebar {{ background: {t['shell']}; }}
    QToolTip {{ background: {t['text']}; color: {t['onink']}; border: none; padding: 4px 8px; font-size: 12px; }}

    /* sidebar */
    QLabel#brand {{ font-size: 15px; font-weight: 600; padding-left: 12px; }}
    QLabel#navgroup {{ color: {t['ink4']}; font-size: 12px; padding: 20px 12px 6px 12px; }}
    QFrame#nav {{ border-radius: 8px; border: none; background: transparent; }}
    QFrame#nav:hover {{ background: {t['shell2']}; }}
    QFrame#nav[on="true"] {{ background: {t['shelldeep']}; }}
    QLabel#navlabel {{ font-size: 14px; }}
    QFrame#sideline {{ background: {t['shellline']}; max-height: 1px; min-height: 1px; border: none; }}
    QLabel#sidename {{ font-size: 14px; font-weight: 600; }}
    QLabel#sidesub {{ font-size: 12px; color: {t['ink3']}; }}

    /* the page card */
    QFrame#card {{ background: {t['panel']}; border: 1px solid {t['shellline']}; border-radius: 12px; }}
    QFrame#titleline {{ border: none; border-bottom: 1px solid {t['border2']}; background: transparent; }}
    QLabel#title {{ font-size: 20px; font-weight: 600; }}
    QLabel#count {{ font-size: 14px; color: {t['ink4']}; }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}

    /* groups of rows */
    QFrame#group {{ background: {t['soft']}; border-radius: 12px; border: none; }}
    QFrame#row {{ border-radius: 8px; border: none; background: transparent; }}
    QFrame#row:hover {{ background: {t['softdeep']}; }}
    QLabel#rowlabel {{ font-size: 14px; }}
    QLabel#rowvalue {{ font-size: 14px; color: {t['ink3']}; }}

    /* buttons: pills */
    QPushButton#btn, QPushButton#primary, QPushButton#danger, QPushButton#ghost {{
        padding: 0 18px; border-radius: 18px; font-size: 14px; font-weight: 500; }}
    QPushButton#btn {{ background: {t['paneldeep']}; color: {t['text']}; border: 1px solid {t['border']}; }}
    QPushButton#btn:hover {{ background: {t['borderstrong']}; border-color: {t['borderstrong']}; }}
    QPushButton#btn:checked {{ border: 1px solid {t['accent']}; color: {t['text']}; }}
    QPushButton#btn:disabled {{ color: {t['ink4']}; background: {t['panel2']}; border-color: {t['border2']}; }}
    QPushButton#primary {{ background: {t['accent']}; color: {t['onaccent']}; border: 1px solid {t['accent']}; }}
    QPushButton#primary:hover {{ background: {t['accenthover']}; border-color: {t['accenthover']}; }}
    QPushButton#primary:disabled {{ background: {t['accentdim']}; border-color: {t['accentdim']}; color: {t['ink3']}; }}
    QPushButton#danger {{ background: {t['pink']}; color: #ffffff; border: 1px solid {t['pink']}; }}
    QPushButton#danger:hover {{ background: #e75b8b; border-color: #e75b8b; }}
    QPushButton#ghost {{ background: transparent; color: {t['ink2']}; border: 1px solid transparent; }}
    QPushButton#ghost:hover {{ background: {t['panel2']}; color: {t['text']}; }}
    QPushButton#ghost:disabled {{ color: {t['ink4']}; }}
    /* sizes: heights are set in code (Button); the id+attribute selectors outrank the id rules above */
    QPushButton#btn[pill="sm"], QPushButton#primary[pill="sm"], QPushButton#danger[pill="sm"], QPushButton#ghost[pill="sm"] {{
        padding: 0 14px; border-radius: 16px; font-size: 13px; }}
    QPushButton#btn[pill="lg"], QPushButton#primary[pill="lg"], QPushButton#danger[pill="lg"], QPushButton#ghost[pill="lg"] {{
        padding: 0 24px; border-radius: 26px; font-size: 16px; }}
    /* a small square-ish button that holds one glyph (− and +) */
    QPushButton#btn[pill="icon"], QPushButton#ghost[pill="icon"] {{ padding: 0; border-radius: 16px; font-size: 16px; }}
    QPushButton#seg {{ padding: 0 12px; border-radius: 14px; font-size: 13px;
        border: none; background: transparent; color: {t['ink2']}; }}
    QPushButton#seg:hover {{ background: {t['softdeep']}; }}
    QPushButton#seg:checked {{ background: {t['accent']}; color: {t['onaccent']}; }}
    QPushButton#round {{ border-radius: 15px; background: {t['soft']}; border: none; padding: 0; }}
    QPushButton#round:hover {{ background: {t['softdeep']}; }}

    /* fields (heights set in code) */
    QLineEdit#search {{ border-radius: 18px; padding: 0 12px 0 34px; background: {t['soft']}; border: none; font-size: 14px; }}
    QLineEdit#field {{ border-radius: 12px; padding: 0 16px; background: {t['soft']}; border: none; font-size: 15px; }}
    QLineEdit#search:focus, QLineEdit#field:focus {{ background: {t['softdeep']}; }}
    QLineEdit {{ selection-background-color: {t['accent']}; selection-color: {t['onaccent']}; }}

    /* the sheet a row opens */
    QWidget#overlay {{ background: {t['dim']}; }}
    QFrame#sheet {{ background: {t['panel']}; border-radius: 24px; border: 1px solid {t['borderstrong']}; }}
    QLabel#sheettitle {{ font-size: 20px; font-weight: 600; }}
    QLabel#sheetsub {{ font-size: 13px; color: {t['ink3']}; }}
    QFrame#cardbtn {{ min-height: 72px; border-radius: 12px; background: {t['soft']}; border: none; }}
    QFrame#cardbtn:hover {{ background: {t['softdeep']}; }}
    QFrame#cardbtn:disabled {{ background: {t['soft']}; }}
    QFrame#cardbtn[selected="true"] {{ background: {t['softdeep']}; }}
    QFrame#tile {{ min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; border-radius: 10px; background: {t['panel']}; }}
    QLabel#cardtitle {{ font-size: 15px; }}
    QLabel#cardsub {{ font-size: 13px; color: {t['ink3']}; }}
    QLabel#note {{ font-size: 13px; color: {t['ink3']}; }}
    QLabel#badge {{ font-size: 13px; padding: 0 12px; border-radius: 14px; background: {t['softdeep']}; }}

    /* hero */
    QFrame#disc {{ min-width: 80px; max-width: 80px; min-height: 80px; max-height: 80px; border-radius: 40px; background: {t['softdeep']}; }}
    QLabel#herotitle {{ font-size: 24px; font-weight: 600; }}
    QLabel#herosub {{ font-size: 15px; color: {t['ink3']}; }}

    /* empty state */
    QFrame#emptydisc {{ min-width: 72px; max-width: 72px; min-height: 72px; max-height: 72px; border-radius: 36px; background: {t['soft']}; }}
    QLabel#emptytitle {{ font-size: 20px; font-weight: 600; }}
    QLabel#emptysub {{ font-size: 15px; color: {t['ink3']}; }}

    /* status text and the Markdown preview */
    QLabel#status {{ font-size: 13px; color: {t['ink3']}; }}
    QLabel#filename {{ font-size: 13px; color: {t['ink2']}; }}
    QPlainTextEdit#preview, QTextEdit#preview {{ background: {t['soft']}; border-radius: 12px; border: none; padding: 12px;
        color: {t['ink2']}; selection-background-color: {t['accent']}; selection-color: {t['onaccent']}; }}
    QSplitter::handle {{ background: transparent; width: 10px; }}
    QPushButton#ghost:checked {{ background: {t['panel2']}; color: {t['text']}; }}
    QLabel#caption {{ font-size: 12px; color: {t['ink4']}; padding: 0 4px; }}
    QLabel#sectiontitle {{ font-size: 15px; font-weight: 600; }}
    QLabel#sectionsub {{ font-size: 13px; color: {t['ink3']}; }}

    /* quiet scrollbars */
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {t['ink5']}; border-radius: 4px; min-height: 24px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 0; }}
    QScrollBar::handle:horizontal {{ background: {t['ink5']}; border-radius: 4px; min-width: 24px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QProgressBar {{ background: {t['soft']}; border: none; border-radius: 3px; min-height: 6px; max-height: 6px; }}
    QProgressBar::chunk {{ background: {t['accent']}; border-radius: 3px; }}
    """
