from __future__ import annotations

COLORS = {
    "bg": "#111827",
    "bg_dark": "#0b1220",
    "panel": "#1f2937",
    "border": "#374151",
    "text": "#e5e7eb",
    "muted": "#9ca3af",
    "accent": "#3b82f6",
    "accent_light": "#60a5fa",
    "ok": "#22c55e",
    "warn": "#f59e0b",
    "error": "#ef4444",
}

STATE_COLORS = {
    "device": COLORS["ok"],
    "unauthorized": COLORS["warn"],
    "offline": COLORS["error"],
    "recovery": COLORS["accent_light"],
    "authorizing": COLORS["accent_light"],
}


def state_color(state: str | None) -> str:
    return STATE_COLORS.get(state or "", COLORS["muted"])

QSS = """
QMainWindow, QDialog {
    background: #111827;
}
QWidget {
    color: #e5e7eb;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#TopBar {
    background: #0f172a;
    border-bottom: 1px solid #1f2937;
}
QFrame#SideBar {
    background: #0f172a;
    border-right: 1px solid #1f2937;
}
QFrame#Card {
    background: #1f2937;
    border: 1px solid #374151;
    border-radius: 10px;
}
QFrame#Banner {
    background: #0f172a;
    border-bottom: 1px solid #1f2937;
}
QFrame#LogPanel {
    background: #0b1220;
    border-top: 1px solid #1f2937;
}
QLabel#AppTitle {
    font-size: 17px;
    font-weight: 700;
    color: #f9fafb;
}
QLabel#PageTitle {
    font-size: 20px;
    font-weight: 700;
    color: #f9fafb;
}
QLabel#CardTitle {
    font-size: 15px;
    font-weight: 600;
    color: #f3f4f6;
}
QLabel#Muted {
    color: #9ca3af;
    font-size: 12px;
}
QLabel#CodeBig {
    font-size: 34px;
    font-weight: 700;
    color: #60a5fa;
    font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
    letter-spacing: 2px;
}
QLabel#CodeNext {
    font-size: 15px;
    color: #93c5fd;
    font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
}
QLabel#StatusText {
    font-size: 13px;
    font-weight: 600;
}
QLabel#StatusDot {
    font-size: 16px;
    font-weight: 700;
}
QLabel#BigValue {
    font-size: 15px;
    font-weight: 600;
    color: #f3f4f6;
}
QPushButton {
    background: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background: #1d4ed8;
}
QPushButton:pressed {
    background: #1e40af;
}
QPushButton:disabled {
    background: #1b2432;
    color: #4b5563;
    border: 1px solid #2b3444;
}
QPushButton#Secondary {
    background: #374151;
    color: #e5e7eb;
}
QPushButton#Secondary:hover {
    background: #4b5563;
}
QPushButton#Danger {
    background: #b91c1c;
    color: #ffffff;
}
QPushButton#Danger:hover {
    background: #991b1b;
}
QPushButton#Small {
    padding: 4px 10px;
    font-size: 12px;
}
QPushButton#ModeButton {
    background: #1f2937;
    color: #9ca3af;
    border: 1px solid #374151;
    border-radius: 6px;
    padding: 6px 16px;
}
QPushButton#ModeButton:hover {
    background: #283548;
    color: #e5e7eb;
}
QPushButton#ModeButton:checked {
    background: #2563eb;
    color: #ffffff;
    border-color: #3b82f6;
}
QPushButton#QuickChip {
    background: #1f2937;
    color: #cbd5e1;
    border: 1px solid #374151;
    border-radius: 12px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 400;
}
QPushButton#QuickChip:hover {
    background: #374151;
    color: #ffffff;
}
QLineEdit, QComboBox, QPlainTextEdit, QTextEdit, QTextBrowser, QListWidget, QTableWidget {
    background: #0b1220;
    border: 1px solid #374151;
    border-radius: 6px;
    padding: 5px 8px;
    color: #e5e7eb;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {
    border-color: #3b82f6;
}
QComboBox QAbstractItemView {
    background: #0b1220;
    border: 1px solid #374151;
    selection-background-color: #2563eb;
}
QTableWidget {
    gridline-color: #1f2937;
    border-radius: 6px;
}
QTableWidget::item {
    padding: 5px 6px;
}
QTableWidget::item:selected, QListWidget::item:selected {
    background: #1e3a8a;
    color: #ffffff;
}
QHeaderView::section {
    background: #1f2937;
    color: #9ca3af;
    border: none;
    border-bottom: 1px solid #374151;
    padding: 6px;
    font-weight: 600;
}
QListWidget#NavList {
    background: transparent;
    border: none;
    outline: none;
}
QListWidget#NavList::item {
    padding: 10px 14px;
    border-radius: 6px;
    margin: 2px 8px;
    color: #cbd5e1;
}
QListWidget#NavList::item:selected {
    background: #1e3a8a;
    color: #ffffff;
}
QListWidget#NavList::item:hover:!selected {
    background: #1f2937;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QSplitter::handle {
    background: #1f2937;
    width: 4px;
}
QProgressBar {
    border: none;
    border-radius: 4px;
    background: #374151;
    height: 10px;
    text-align: center;
    color: #e5e7eb;
    font-size: 11px;
}
QProgressBar::chunk {
    background: #3b82f6;
    border-radius: 4px;
}
QCheckBox, QRadioButton {
    spacing: 7px;
}
QToolTip {
    background: #1f2937;
    color: #e5e7eb;
    border: 1px solid #374151;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #374151;
    min-height: 24px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover {
    background: #4b5563;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #374151;
    min-width: 24px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal:hover {
    background: #4b5563;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
    border: none;
    background: none;
}
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}
QPlainTextEdit#Terminal, QPlainTextEdit#LogText, QPlainTextEdit#MonoOutput {
    font-family: Consolas, "Cascadia Mono", "Microsoft YaHei UI", monospace;
    font-size: 12px;
}
"""
