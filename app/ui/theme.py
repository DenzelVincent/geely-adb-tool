from __future__ import annotations

COLORS = {
    "bg": "#f3f4f6",
    "bg_dark": "#ffffff",
    "panel": "#ffffff",
    "border": "#d1d5db",
    "text": "#1f2937",
    "muted": "#6b7280",
    "accent": "#2563eb",
    "accent_light": "#3b82f6",
    "ok": "#16a34a",
    "warn": "#d97706",
    "error": "#dc2626",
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
    background: #f3f4f6;
}
QWidget {
    color: #1f2937;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#TopBar {
    background: #ffffff;
    border-bottom: 1px solid #e5e7eb;
}
QFrame#SideBar {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 12px;
}
QFrame#ContentPanel {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 12px;
}
QFrame#Card {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 10px;
}
QFrame#Banner {
    background: #ffffff;
    border-bottom: 1px solid #e5e7eb;
}
QFrame#LogPanel {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 12px;
}
QLabel#AppTitle {
    font-size: 17px;
    font-weight: 700;
    color: #111827;
}
QLabel#PageTitle {
    font-size: 20px;
    font-weight: 700;
    color: #111827;
}
QLabel#CardTitle {
    font-size: 15px;
    font-weight: 600;
    color: #111827;
}
QLabel#Muted {
    color: #6b7280;
    font-size: 12px;
}
QLabel#CodeBig {
    font-size: 34px;
    font-weight: 700;
    color: #2563eb;
    font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
    letter-spacing: 2px;
}
QLabel#CodeNext {
    font-size: 15px;
    color: #1d4ed8;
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
    color: #111827;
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
    background: #e5e7eb;
    color: #9ca3af;
    border: 1px solid #e5e7eb;
}
QPushButton#Secondary {
    background: #e5e7eb;
    color: #374151;
}
QPushButton#Secondary:hover {
    background: #d1d5db;
}
QPushButton#Danger {
    background: #dc2626;
    color: #ffffff;
}
QPushButton#Danger:hover {
    background: #b91c1c;
}
QPushButton#Small {
    padding: 4px 10px;
    font-size: 12px;
}
QPushButton#ModeButton {
    background: #f3f4f6;
    color: #6b7280;
    border: 1px solid #d1d5db;
    border-radius: 6px;
    padding: 6px 16px;
}
QPushButton#ModeButton:hover {
    background: #e5e7eb;
    color: #111827;
}
QPushButton#ModeButton:checked {
    background: #2563eb;
    color: #ffffff;
    border-color: #2563eb;
}
QPushButton#QuickChip {
    background: #f3f4f6;
    color: #374151;
    border: 1px solid #d1d5db;
    border-radius: 12px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 400;
}
QPushButton#QuickChip:hover {
    background: #e5e7eb;
    color: #111827;
}
QLineEdit, QComboBox, QPlainTextEdit, QTextEdit, QTextBrowser, QListWidget, QTableWidget {
    background: #ffffff;
    border: 1px solid #d1d5db;
    border-radius: 6px;
    padding: 5px 8px;
    color: #1f2937;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {
    border-color: #2563eb;
}
QComboBox QAbstractItemView {
    background: #ffffff;
    border: 1px solid #d1d5db;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}
QTableWidget {
    gridline-color: #e5e7eb;
    border-radius: 6px;
}
QTableWidget::item {
    padding: 5px 6px;
}
QTableWidget::item:selected, QListWidget::item:selected {
    background: #dbeafe;
    color: #111827;
}
QHeaderView::section {
    background: #f9fafb;
    color: #4b5563;
    border: none;
    border-bottom: 1px solid #e5e7eb;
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
    color: #374151;
}
QListWidget#NavList::item:selected {
    background: #dbeafe;
    color: #1d4ed8;
}
QListWidget#NavList::item:hover:!selected {
    background: #f3f4f6;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QSplitter::handle {
    background: #e5e7eb;
    width: 4px;
}
QProgressBar {
    border: none;
    border-radius: 4px;
    background: #e5e7eb;
    height: 10px;
    text-align: center;
    color: #374151;
    font-size: 11px;
}
QProgressBar::chunk {
    background: #2563eb;
    border-radius: 4px;
}
QCheckBox, QRadioButton {
    spacing: 7px;
}
QToolTip {
    background: #ffffff;
    color: #1f2937;
    border: 1px solid #d1d5db;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #cbd5e1;
    min-height: 24px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover {
    background: #94a3b8;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #cbd5e1;
    min-width: 24px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal:hover {
    background: #94a3b8;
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
