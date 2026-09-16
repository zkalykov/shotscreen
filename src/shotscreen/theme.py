"""The look: a neutral monochrome system, light or dark, no accent colour.
The tokens are the ones speedlist's settings page is drawn with (same greys
turned over for dark); the crop canvas keeps its own dark ground and cyan
selection whatever the theme."""

from __future__ import annotations

LIGHT = dict(
    bg="#fbfbfc", panel="#ffffff", panel2="#f1f1f4", paneldeep="#e9e9ec",
    shell="#f5f5f5", shell2="#efefef", shelldeep="#ebebeb", shellline="#e8e8e8",
    border="#e9e9ec", border2="#f1f1f4", borderstrong="#dcdce0",
    text="#0b0b0d", ink2="#3c3c43", ink3="#71717a", ink4="#a1a1aa", ink5="#c7c7cd",
    onink="#ffffff", danger="#dc2626", dangersoft="#fef2f2",
    dim="rgba(0,0,0,0.35)",
)
DARK = dict(
    bg="#121215", panel="#1a1a1f", panel2="#25252b", paneldeep="#2e2e35",
    shell="#0c0c0e", shell2="#17171b", shelldeep="#212128", shellline="#26262c",
    border="#2a2a31", border2="#222228", borderstrong="#3b3b44",
    text="#f4f4f5", ink2="#d4d4d8", ink3="#a1a1aa", ink4="#71717a", ink5="#52525b",
    onink="#0b0b0d", danger="#f87171", dangersoft="rgba(248,113,113,0.14)",
    dim="rgba(0,0,0,0.55)",
)

CANVAS_BG = (28, 28, 30)
CANVAS_SEL = (0, 200, 255)


def tokens_for(pref: str, system_dark: bool) -> dict:
    if pref == "dark" or (pref == "system" and system_dark):
        return DARK
    return LIGHT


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
    QFrame#group {{ background: {t['shell']}; border-radius: 12px; border: none; }}
    QFrame#row {{ min-height: 36px; max-height: 36px; border-radius: 8px; border: none;
        background: transparent; text-align: left; padding: 0 12px; }}
    QFrame#row:hover {{ background: {t['shelldeep']}; }}
    QFrame#row:disabled {{ background: transparent; }}
    QLabel#rowlabel {{ font-size: 14px; }}
    QLabel#rowvalue {{ font-size: 14px; color: {t['ink3']}; }}

    /* buttons: pills */
    QPushButton#btn, QPushButton#primary, QPushButton#danger, QPushButton#ghost {{
        min-height: 36px; max-height: 36px; padding: 0 18px; border-radius: 18px;
        font-size: 14px; font-weight: 500; }}
    QPushButton#btn {{ background: {t['bg']}; color: {t['ink2']}; border: 1px solid {t['border']}; }}
    QPushButton#btn:hover {{ background: {t['panel2']}; color: {t['text']}; border-color: {t['borderstrong']}; }}
    QPushButton#btn:disabled {{ color: {t['ink4']}; background: {t['bg']}; border-color: {t['border2']}; }}
    QPushButton#primary {{ background: {t['text']}; color: {t['onink']}; border: 1px solid {t['text']}; }}
    QPushButton#primary:hover {{ background: {t['ink2']}; border-color: {t['ink2']}; }}
    QPushButton#primary:disabled {{ background: {t['ink5']}; border-color: {t['ink5']}; color: {t['panel']}; }}
    QPushButton#danger {{ background: {t['panel']}; color: {t['danger']}; border: 1px solid {t['border']}; }}
    QPushButton#danger:hover {{ background: {t['dangersoft']}; }}
    QPushButton#ghost {{ background: transparent; color: {t['ink2']}; border: 1px solid transparent; }}
    QPushButton#ghost:hover {{ background: {t['panel2']}; color: {t['text']}; }}
    QPushButton#ghost:disabled {{ color: {t['ink4']}; }}
    QPushButton[size="sm"] {{ min-height: 32px; max-height: 32px; padding: 0 14px; border-radius: 16px; font-size: 13px; }}
    QPushButton[size="lg"] {{ min-height: 52px; max-height: 52px; padding: 0 24px; border-radius: 26px; font-size: 16px; }}
    QPushButton#seg {{ min-height: 28px; max-height: 28px; padding: 0 12px; border-radius: 14px; font-size: 13px;
        border: none; background: transparent; color: {t['ink2']}; }}
    QPushButton#seg:hover {{ background: {t['shelldeep']}; }}
    QPushButton#seg:checked {{ background: {t['text']}; color: {t['onink']}; }}
    QPushButton#round {{ min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px;
        border-radius: 15px; background: {t['shell']}; border: none; }}
    QPushButton#round:hover {{ background: {t['shelldeep']}; }}

    /* fields */
    QLineEdit#search {{ min-height: 36px; max-height: 36px; border-radius: 18px; padding: 0 12px 0 34px;
        background: {t['shell']}; border: none; font-size: 14px; }}
    QLineEdit#field {{ min-height: 44px; max-height: 44px; border-radius: 12px; padding: 0 16px;
        background: {t['shell']}; border: none; font-size: 15px; }}
    QLineEdit#search:focus, QLineEdit#field:focus {{ background: {t['shelldeep']}; }}
    QLineEdit {{ selection-background-color: {t['ink4']}; }}

    /* the sheet a row opens */
    QWidget#overlay {{ background: {t['dim']}; }}
    QFrame#sheet {{ background: {t['panel']}; border-radius: 24px; border: 1px solid {t['shellline']}; }}
    QLabel#sheettitle {{ font-size: 20px; font-weight: 600; }}
    QLabel#sheetsub {{ font-size: 13px; color: {t['ink3']}; }}
    QFrame#cardbtn {{ min-height: 72px; border-radius: 12px; background: {t['shell']}; border: none;
        text-align: left; padding: 12px 16px; }}
    QFrame#cardbtn:hover {{ background: {t['shelldeep']}; }}
    QFrame#cardbtn:disabled {{ background: {t['shell']}; }}
    QFrame#cardbtn[selected="true"] {{ background: {t['shelldeep']}; }}
    QFrame#cardstatic {{ min-height: 72px; border-radius: 12px; background: {t['shell']}; border: none; }}
    QFrame#tile {{ min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; border-radius: 10px; background: {t['panel']}; }}
    QLabel#cardtitle {{ font-size: 15px; }}
    QLabel#cardsub {{ font-size: 13px; color: {t['ink3']}; }}
    QLabel#note {{ font-size: 13px; color: {t['ink3']}; padding: 8px 4px 0 4px; }}
    QLabel#badge {{ font-size: 13px; padding: 0 12px; min-height: 28px; max-height: 28px; border-radius: 14px; background: {t['shelldeep']}; }}

    /* hero */
    QFrame#disc {{ min-width: 80px; max-width: 80px; min-height: 80px; max-height: 80px; border-radius: 40px; background: {t['shelldeep']}; }}
    QLabel#herotitle {{ font-size: 24px; font-weight: 600; }}
    QLabel#herosub {{ font-size: 15px; color: {t['ink3']}; }}

    /* empty state */
    QFrame#emptydisc {{ min-width: 72px; max-width: 72px; min-height: 72px; max-height: 72px; border-radius: 36px; background: {t['shell']}; }}
    QLabel#emptytitle {{ font-size: 20px; font-weight: 600; }}
    QLabel#emptysub {{ font-size: 15px; color: {t['ink3']}; }}

    /* status text and the Markdown preview */
    QLabel#status {{ font-size: 13px; color: {t['ink3']}; }}
    QLabel#filename {{ font-size: 13px; color: {t['ink2']}; }}
    QPlainTextEdit#preview {{ background: {t['shell']}; border-radius: 12px; border: none; padding: 12px;
        font-family: "SF Mono", Menlo, monospace; font-size: 12px; color: {t['ink2']}; }}
    QFrame#canvasframe {{ border-radius: 12px; background: rgb(28,28,30); border: none; }}

    /* quiet scrollbars */
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {t['ink5']}; border-radius: 4px; min-height: 24px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 0; }}
    QScrollBar::handle:horizontal {{ background: {t['ink5']}; border-radius: 4px; min-width: 24px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QProgressBar {{ background: {t['shell']}; border: none; border-radius: 3px; min-height: 6px; max-height: 6px; }}
    QProgressBar::chunk {{ background: {t['text']}; border-radius: 3px; }}
    """
