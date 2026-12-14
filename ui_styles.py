"""Tema corporativo minimalista e componentes visuais para a interface SaaS."""
import html
import streamlit as st

SAAS_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

:root {
    --bg: #F8FAFC;
    --surface: #FFFFFF;
    --surface-subtle: #F1F5F9;
    --border: #E2E8F0;
    --border-strong: #CBD5E1;
    --text: #0F172A;
    --text-secondary: #475569;
    --muted: #64748B;
    --primary: #1D4ED8;
    --primary-hover: #1E40AF;
    --primary-soft: #EFF6FF;
    --success: #047857;
    --success-soft: #ECFDF5;
    --warn: #B45309;
    --warn-soft: #FFFBEB;
    --danger: #BE123C;
    --danger-soft: #FFF1F2;
}

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

.stApp {
    background-color: var(--bg);
}

/* Safe top padding so content is never clipped when the sidebar is collapsed */
.block-container {
    padding-top: 3.25rem !important;
    padding-bottom: 3rem !important;
    max-width: 1320px !important;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: var(--surface);
    border-right: 1px solid var(--border);
}

section[data-testid="stSidebar"] .block-container {
    padding-top: 1.5rem !important;
}

/* Cards (st.container(border=True, key="card_...")) */
div[data-testid="stVerticalBlockBorderWrapper"],
div[class*="st-key-card_"] {
    background-color: var(--surface) !important;
    border: 1px solid var(--border) !important;
    border-radius: 10px !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
}

/* Right-align theme selector inside Appearance card */
div.st-key-theme_toggle_right {
    display: flex !important;
    justify-content: flex-end !important;
    width: 100% !important;
}
div.st-key-theme_toggle_right [data-testid="stElementContainer"],
div.st-key-theme_toggle_right [data-testid="stButtonGroup"] {
    width: fit-content !important;
    margin-left: auto !important;
}

/* Metric cards */
div[data-testid="stMetric"] {
    background-color: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 0.85rem 1rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.02);
}

div[data-testid="stMetricLabel"] {
    font-size: 0.74rem !important;
    font-weight: 600 !important;
    color: var(--muted) !important;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}

div[data-testid="stMetricValue"] {
    font-size: 1.5rem !important;
    font-weight: 600 !important;
    color: var(--text) !important;
    font-variant-numeric: tabular-nums;
}

/* Buttons */
button[data-testid="stBaseButton-primary"] {
    background-color: var(--primary) !important;
    border: 1px solid var(--primary) !important;
    border-radius: 8px !important;
    font-weight: 500 !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
    transition: background-color 0.15s ease, border-color 0.15s ease;
}

button[data-testid="stBaseButton-primary"]:hover:not(:disabled) {
    background-color: var(--primary-hover) !important;
    border-color: var(--primary-hover) !important;
}

button[data-testid="stBaseButton-secondary"],
button[data-testid="stBaseButton-tertiary"] {
    border-radius: 8px !important;
    font-weight: 500 !important;
}

/* Tabs */
button[data-baseweb="tab"] {
    font-weight: 500 !important;
    font-size: 0.88rem !important;
    color: var(--muted) !important;
    padding: 0.55rem 0.9rem !important;
}

button[data-baseweb="tab"][aria-selected="true"] {
    color: var(--text) !important;
    font-weight: 600 !important;
}

div[data-baseweb="tab-highlight"] {
    background-color: var(--primary) !important;
    height: 2px !important;
}

/* Expanders */
details[data-testid="stExpander"] {
    background-color: var(--surface);
    border: 1px solid var(--border) !important;
    border-radius: 8px !important;
}

/* File uploader */
section[data-testid="stFileUploaderDropzone"] {
    background-color: #F8FAFC !important;
    border: 1.5px dashed var(--border-strong) !important;
    border-radius: 10px !important;
    padding: 1.2rem !important;
}

/* Hide "Press Enter to submit form" / "Press Enter to apply" hints while keeping Enter active */
div[data-testid="InputInstructions"] {
    display: none !important;
}

section[data-testid="stFileUploaderDropzone"]:hover {
    border-color: var(--primary) !important;
    background-color: var(--primary-soft) !important;
}

/* Editorial Light Page Header */
.page-header {
    padding-bottom: 1rem;
    margin-bottom: 1.25rem;
    border-bottom: 1px solid var(--border);
}
.page-breadcrumb {
    font-size: 0.74rem;
    font-weight: 600;
    color: var(--muted);
    letter-spacing: 0.04em;
    text-transform: uppercase;
    margin-bottom: 0.3rem;
}
.page-title {
    font-size: 1.55rem;
    font-weight: 700;
    color: var(--text);
    letter-spacing: -0.025em;
    margin: 0;
    line-height: 1.25;
}
.page-subtitle {
    font-size: 0.9rem;
    color: var(--text-secondary);
    margin: 0.3rem 0 0 0;
    line-height: 1.45;
}

/* Sidebar Brand (clean monochrome typographic mark) */
.sidebar-brand {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.15rem 0 0.95rem 0;
    border-bottom: 1px solid var(--border);
    margin-bottom: 1rem;
}
.sidebar-mark {
    width: 30px;
    height: 30px;
    border-radius: 7px;
    background-color: var(--text);
    color: #FFFFFF;
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}
.sidebar-brand-title {
    font-size: 0.92rem;
    font-weight: 600;
    color: var(--text);
    letter-spacing: -0.015em;
    margin: 0;
    line-height: 1.2;
}
.sidebar-brand-sub {
    font-size: 0.72rem;
    color: var(--muted);
    margin: 0.1rem 0 0 0;
}

.sidebar-section-label {
    font-size: 0.7rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
    margin: 1.05rem 0 0.45rem 0;
}

/* Status Chips */
.status-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.74rem;
    font-weight: 500;
    padding: 0.22rem 0.6rem;
    border-radius: 6px;
}
.status-chip-ok { background: var(--success-soft); color: var(--success); border: 1px solid #A7F3D0; }
.status-chip-warn { background: var(--warn-soft); color: var(--warn); border: 1px solid #FDE68A; }
.status-chip-danger { background: var(--danger-soft); color: var(--danger); border: 1px solid #FECDD3; }
.status-chip-info { background: var(--primary-soft); color: var(--primary); border: 1px solid #BFDBFE; }
.status-chip-neutral { background: var(--surface-subtle); color: var(--text-secondary); border: 1px solid var(--border); }

/* Section headers inside cards */
.section-eyebrow {
    font-size: 0.7rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
    margin-bottom: 0.2rem;
}
.section-heading {
    font-size: 1.02rem;
    font-weight: 600;
    color: var(--text);
    margin: 0 0 0.2rem 0;
    letter-spacing: -0.015em;
}
.section-desc {
    font-size: 0.84rem;
    color: var(--muted);
    margin: 0 0 0.85rem 0;
    line-height: 1.45;
}

/* Compact model summary row on Home */
.model-summary-item {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.5rem;
    padding: 0.52rem 0;
    border-bottom: 1px solid var(--border);
    font-size: 0.82rem;
}
.model-summary-item:last-child {
    border-bottom: none;
    padding-bottom: 0;
}
.model-summary-name {
    font-weight: 600;
    color: var(--text);
}
.model-summary-meta {
    font-size: 0.75rem;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
}

/* Context Banner (Objeto & Objetivo) */
.context-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 0.85rem;
    margin-bottom: 1.1rem;
}
.context-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-left: 3px solid var(--primary);
    border-radius: 8px;
    padding: 0.85rem 1rem;
}
.context-card-label {
    font-size: 0.7rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin-bottom: 0.28rem;
}
.context-card-body {
    font-size: 0.88rem;
    color: var(--text);
    line-height: 1.48;
}

/* Diagnostic item */
.diag-row {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.62rem 0.82rem;
    margin-bottom: 0.45rem;
}
.diag-row-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.2rem;
}
.diag-title {
    font-size: 0.86rem;
    font-weight: 600;
    color: var(--text);
}
.diag-obs {
    font-size: 0.8rem;
    color: var(--muted);
    line-height: 1.42;
}

/* Comparison cards */
.cmp-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 0.9rem 1.05rem;
    margin-bottom: 0.7rem;
}
.cmp-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.85rem;
    margin-top: 0.55rem;
}
@media (max-width: 768px) {
    .cmp-grid { grid-template-columns: 1fr; }
}
.cmp-box {
    background: #F8FAFC;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.68rem 0.82rem;
    font-size: 0.85rem;
    color: var(--text);
    line-height: 1.45;
}
.cmp-box-winner {
    background: var(--primary-soft);
    border-color: #93C5FD;
}
.cmp-box-label {
    font-size: 0.68rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin-bottom: 0.25rem;
}
.cmp-just {
    margin-top: 0.55rem;
    padding-top: 0.5rem;
    border-top: 1px solid var(--border);
    font-size: 0.82rem;
    color: var(--text-secondary);
}

/* Intro Callout */
.intro-callout {
    background: var(--surface-subtle);
    border-left: 3px solid var(--primary);
    border-radius: 6px;
    padding: 0.7rem 0.95rem;
    font-size: 0.9rem;
    font-weight: 500;
    color: var(--text);
    margin-bottom: 0.85rem;
}

/* Document ready summary bar */
.doc-ready-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.85rem;
    flex-wrap: wrap;
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.72rem 0.95rem;
    margin: 0.85rem 0 0.85rem 0;
}
.doc-ready-main {
    min-width: 0;
    flex: 1 1 240px;
}
.doc-ready-name {
    font-size: 0.86rem;
    font-weight: 600;
    color: var(--text);
    line-height: 1.35;
    word-break: break-word;
}
.doc-ready-meta {
    font-size: 0.77rem;
    color: var(--muted);
    margin-top: 0.18rem;
    font-variant-numeric: tabular-nums;
}

/* Tokenized SaaS Table (auto-adapts to Light & Dark modes) */
.saas-table-wrap {
    width: 100%;
    overflow-x: auto;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--surface);
}
table.saas-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.84rem;
    color: var(--text);
}
table.saas-table thead th {
    background: var(--surface-subtle);
    color: var(--muted);
    font-size: 0.72rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    text-align: left;
    padding: 0.65rem 0.85rem;
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
}
table.saas-table tbody td {
    padding: 0.7rem 0.85rem;
    border-bottom: 1px solid var(--border);
    color: var(--text);
    vertical-align: top;
    line-height: 1.45;
}
table.saas-table tbody tr:last-child td {
    border-bottom: none;
}
table.saas-table tbody tr:hover td {
    background: var(--surface-subtle);
}

/* Empty State */
.empty-state {
    background: var(--surface);
    border: 1px dashed var(--border-strong);
    border-radius: 10px;
    padding: 2rem 1.25rem;
    text-align: center;
}
.empty-state-title {
    font-size: 0.96rem;
    font-weight: 600;
    color: var(--text);
    margin: 0 0 0.2rem 0;
}
.empty-state-sub {
    font-size: 0.84rem;
    color: var(--muted);
    margin: 0;
}
</style>
"""


DARK_CSS = """
<style>
:root {
    --bg: #080E1A;
    --surface: #111827;
    --surface-sidebar: #0C1524;
    --surface-subtle: #1E293B;
    --border: #334155;
    --border-strong: #475569;
    --text: #F8FAFC;
    --text-secondary: #CBD5E1;
    --muted: #94A3B8;
    --primary: #3B82F6;
    --primary-hover: #2563EB;
    --primary-soft: rgba(59, 130, 246, 0.16);
    --success: #34D399;
    --success-soft: rgba(16, 185, 129, 0.15);
    --warn: #FBBF24;
    --warn-soft: rgba(245, 158, 11, 0.15);
    --danger: #FB7185;
    --danger-soft: rgba(244, 63, 94, 0.15);
}

.stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"] {
    background-color: var(--bg) !important;
    color: var(--text) !important;
}

/* Sidebar matches exact dark logo background (#0C1524) */
section[data-testid="stSidebar"] {
    background-color: var(--surface-sidebar) !important;
    border-right: 1px solid var(--border) !important;
}

section[data-testid="stSidebar"] * {
    color: var(--text);
}

/* Typography (avoid overriding buttons/badges/segmented controls) */
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6,
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li,
[data-testid="stWidgetLabel"] p,
[data-testid="stWidgetLabel"] label {
    color: var(--text) !important;
}

[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p {
    color: var(--muted) !important;
}

/* Cards, Metrics, Expanders, Dividers — crisp visible borders */
div[data-testid="stVerticalBlockBorderWrapper"],
div[class*="st-key-card_"],
div[data-testid="stMetric"],
details[data-testid="stExpander"] {
    background-color: var(--surface) !important;
    border: 1px solid var(--border) !important;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35) !important;
}

details[data-testid="stExpander"] summary,
details[data-testid="stExpander"] summary * {
    color: var(--text) !important;
}

hr, .page-header {
    border-color: var(--border) !important;
}

/* Segmented controls & Pills (React Aria ToggleButtonGroup in Streamlit 1.68) */
div[data-testid="stButtonGroup"] {
    background-color: transparent !important;
}

div[data-testid="stButtonGroup"] button[data-variant="segmented_control"],
div[data-testid="stButtonGroup"] button[data-variant="pills"],
button[data-testid="stBaseButton-segmented_control"],
button[data-testid="stBaseButton-pills"] {
    background-color: #0F172A !important;
    color: #94A3B8 !important;
    border-color: var(--border-strong) !important;
}

div[data-testid="stButtonGroup"] button[data-variant="segmented_control"] *,
div[data-testid="stButtonGroup"] button[data-variant="pills"] *,
button[data-testid="stBaseButton-segmented_control"] *,
button[data-testid="stBaseButton-pills"] * {
    color: #94A3B8 !important;
}

div[data-testid="stButtonGroup"] button[data-variant="segmented_control"]:hover,
div[data-testid="stButtonGroup"] button[data-variant="pills"]:hover,
button[data-testid="stBaseButton-segmented_control"]:hover,
button[data-testid="stBaseButton-pills"]:hover {
    background-color: #1E293B !important;
    color: #F8FAFC !important;
}

div[data-testid="stButtonGroup"] button[data-variant="segmented_control"]:hover *,
div[data-testid="stButtonGroup"] button[data-variant="pills"]:hover *,
button[data-testid="stBaseButton-segmented_control"]:hover *,
button[data-testid="stBaseButton-pills"]:hover * {
    color: #F8FAFC !important;
}

div[data-testid="stButtonGroup"] button[data-selected="true"],
div[data-testid="stButtonGroup"] button[aria-pressed="true"],
button[data-testid="stBaseButton-segmented_controlActive"],
button[data-testid="stBaseButton-pillsActive"] {
    background-color: #1D4ED8 !important;
    color: #FFFFFF !important;
    border-color: #3B82F6 !important;
    font-weight: 600 !important;
}

div[data-testid="stButtonGroup"] button[data-selected="true"] *,
div[data-testid="stButtonGroup"] button[aria-pressed="true"] *,
button[data-testid="stBaseButton-segmented_controlActive"] *,
button[data-testid="stBaseButton-pillsActive"] * {
    color: #FFFFFF !important;
}

/* Inputs, textareas, password eye button & selectboxes */
input, textarea,
div[data-baseweb="input"],
div[data-baseweb="input"] > div,
div[data-baseweb="base-input"],
div[data-baseweb="select"] > div {
    background-color: var(--surface-subtle) !important;
    color: var(--text) !important;
    border-color: var(--border-strong) !important;
}

/* Remove white background from password show/hide button & select chevron */
div[data-baseweb="input"] button,
div[data-baseweb="base-input"] button,
div[data-baseweb="select"] > div > div {
    background-color: transparent !important;
    color: var(--text-secondary) !important;
}

div[data-baseweb="input"] button svg,
div[data-baseweb="base-input"] button svg,
div[data-baseweb="select"] svg {
    fill: var(--text-secondary) !important;
    color: var(--text-secondary) !important;
}

input::placeholder, textarea::placeholder {
    color: var(--muted) !important;
    opacity: 1 !important;
}

div[data-baseweb="select"] span,
div[data-baseweb="select"] div {
    color: var(--text) !important;
}

/* Dropdown menus & Popovers */
div[data-baseweb="popover"] > div,
div[data-testid="stPopoverBody"],
ul[data-baseweb="menu"],
ul[role="listbox"] {
    background-color: var(--surface-subtle) !important;
    color: var(--text) !important;
    border: 1px solid var(--border-strong) !important;
}

li[data-baseweb="menu-item"],
li[role="option"] {
    background-color: transparent !important;
    color: var(--text) !important;
}

li[data-baseweb="menu-item"]:hover,
li[role="option"]:hover,
li[role="option"][aria-selected="true"] {
    background-color: #293548 !important;
    color: #FFFFFF !important;
}

/* Buttons */
button[data-testid="stBaseButton-primary"] {
    background-color: #1D4ED8 !important;
    border-color: #3B82F6 !important;
    color: #FFFFFF !important;
}
button[data-testid="stBaseButton-primary"] * {
    color: #FFFFFF !important;
}
button[data-testid="stBaseButton-primary"]:disabled {
    background-color: #1E293B !important;
    border-color: var(--border) !important;
    color: var(--muted) !important;
    opacity: 0.75 !important;
}
button[data-testid="stBaseButton-primary"]:disabled * {
    color: var(--muted) !important;
}

button[data-testid="stBaseButton-secondary"] {
    background-color: var(--surface-subtle) !important;
    color: var(--text) !important;
    border: 1px solid var(--border-strong) !important;
}
button[data-testid="stBaseButton-secondary"] * {
    color: var(--text) !important;
}
button[data-testid="stBaseButton-secondary"]:hover:not(:disabled) {
    background-color: #293548 !important;
    border-color: #64748B !important;
}

/* Tabs */
button[data-baseweb="tab"] {
    color: var(--muted) !important;
}
button[data-baseweb="tab"][aria-selected="true"] {
    color: var(--text) !important;
}

/* File uploader */
section[data-testid="stFileUploaderDropzone"] {
    background-color: var(--surface-subtle) !important;
    border: 1.5px dashed var(--border-strong) !important;
    color: var(--text) !important;
}
section[data-testid="stFileUploaderDropzone"]:hover {
    background-color: #253349 !important;
    border-color: var(--primary) !important;
}
section[data-testid="stFileUploaderDropzone"] span,
section[data-testid="stFileUploaderDropzone"] div,
div[data-testid="stFileUploaderDropzoneInstructions"] span {
    color: var(--text-secondary) !important;
}
section[data-testid="stFileUploaderDropzone"] small,
div[data-testid="stFileUploaderDropzoneInstructions"] small {
    color: var(--muted) !important;
}
div[data-testid="stFileUploaderFile"] * {
    color: var(--text) !important;
}

/* Progress bar & Status */
div[data-testid="stProgress"] p,
div[data-testid="stStatusWidget"] * {
    color: var(--text) !important;
}

/* Alerts (st.info, st.warning, st.success, st.error) */
div[data-testid="stAlertContainer"] {
    background-color: #172033 !important;
    border: 1px solid var(--border-strong) !important;
    border-left: 3.5px solid #3B82F6 !important;
    border-radius: 8px !important;
    color: var(--text) !important;
}
div[data-testid="stAlertContainer"] * {
    color: var(--text) !important;
}
div[data-testid="stAlert"] {
    border: none !important;
}
div[data-testid="stDataFrame"] {
    border: 1px solid var(--border) !important;
    border-radius: 8px;
}

/* Code blocks & JSON viewer */
pre, code, div[data-testid="stCode"],
div[data-testid="stJson"],
div[data-testid="stJson"] * {
    background-color: #0F172A !important;
    color: #E2E8F0 !important;
}

.cmp-box {
    background: var(--surface-subtle) !important;
    border-color: var(--border-strong) !important;
}
.cmp-box-winner {
    background: rgba(59, 130, 246, 0.14) !important;
    border-color: #3B82F6 !important;
}
.status-chip-ok { border-color: rgba(52, 211, 153, 0.35) !important; }
.status-chip-warn { border-color: rgba(251, 191, 36, 0.35) !important; }
.status-chip-danger { border-color: rgba(251, 113, 133, 0.35) !important; }
.status-chip-info { border-color: rgba(96, 165, 250, 0.35) !important; }
.status-chip-neutral { background: var(--surface-subtle) !important; color: var(--text-secondary) !important; border-color: var(--border-strong) !important; }

/* Dark logo blends seamlessly with dark sidebar (#0C1524) */
.sidebar-logo-wrap {
    background: #0C1524;
    border-radius: 10px;
    padding: 0.4rem 0.6rem;
}
</style>
"""


def inject_saas_styles(theme_mode: str = "light") -> None:
    st.markdown(SAAS_CSS, unsafe_allow_html=True)
    if theme_mode == "dark":
        st.markdown(DARK_CSS, unsafe_allow_html=True)


def render_page_header(breadcrumb: str, title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="page-header">
            <div class="page-breadcrumb">{html.escape(breadcrumb)}</div>
            <h1 class="page-title">{html.escape(title)}</h1>
            <p class="page-subtitle">{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_context_cards(objeto: str, objetivo: str) -> None:
    st.markdown(
        f"""
        <div class="context-grid">
            <div class="context-card">
                <div class="context-card-label">Objeto da Auditoria</div>
                <div class="context-card-body">{html.escape(objeto or "Não identificado no documento.")}</div>
            </div>
            <div class="context-card">
                <div class="context-card-label">Objetivo da Auditoria</div>
                <div class="context-card-body">{html.escape(objetivo or "Não identificado no documento.")}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_diagnostic_row(secao: str, status: str, observacao: str) -> None:
    chip_map = {
        "presente": ("status-chip-ok", "Presente"),
        "parcial": ("status-chip-warn", "Parcial"),
        "apenas referência": ("status-chip-info", "Apenas referência"),
        "ausente": ("status-chip-danger", "Ausente"),
    }
    chip_cls, label = chip_map.get(status, ("status-chip-neutral", status))
    st.markdown(
        f"""
        <div class="diag-row">
            <div class="diag-row-top">
                <span class="diag-title">{html.escape(secao)}</span>
                <span class="status-chip {chip_cls}">{html.escape(label)}</span>
            </div>
            <div class="diag-obs">{html.escape(observacao or "")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_comparison_card(index: int, line: dict) -> None:
    escolha = line.get("escolha", "")
    chip_map = {
        "gerado": ("status-chip-ok", "Recomendado: Gerado pela IA"),
        "documento": ("status-chip-info", "Recomendado: Documento"),
        "descartar": ("status-chip-danger", "Descartar"),
    }
    chip_cls, chip_label = chip_map.get(escolha, ("status-chip-neutral", str(escolha)))

    gen_cls = "cmp-box cmp-box-winner" if escolha == "gerado" else "cmp-box"
    doc_cls = "cmp-box cmp-box-winner" if escolha == "documento" else "cmp-box"

    item_gen = html.escape(line.get("item_gerado") or "— (apenas no documento)")
    item_doc = html.escape(line.get("item_documento") or "— (apenas na versão gerada)")
    just = html.escape(line.get("justificativa") or "")

    st.markdown(
        f"""
        <div class="cmp-card">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                <span style="font-size:0.76rem; font-weight:600; color:var(--muted);">PONTO #{index}</span>
                <span class="status-chip {chip_cls}">{html.escape(chip_label)}</span>
            </div>
            <div class="cmp-grid">
                <div class="{gen_cls}">
                    <div class="cmp-box-label">Gerado pela IA</div>
                    <div>{item_gen}</div>
                </div>
                <div class="{doc_cls}">
                    <div class="cmp-box-label">Documento Original</div>
                    <div>{item_doc}</div>
                </div>
            </div>
            <div class="cmp-just"><strong>Justificativa:</strong> {just}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_saas_table(data) -> None:
    """Renderiza uma tabela HTML responsiva usando variáveis CSS (funciona em Claro e Escuro)."""
    if hasattr(data, "to_dict"):
        records = data.to_dict(orient="records")
        columns = list(data.columns)
    elif isinstance(data, list) and data:
        records = data
        columns = list(data[0].keys())
    else:
        st.caption("Sem dados para exibir.")
        return

    ths = "".join(f"<th>{html.escape(str(col))}</th>" for col in columns)
    body_rows = []
    for row in records:
        tds = []
        for col in columns:
            val = row.get(col, "—")
            if col == "Tempo (s)" and isinstance(val, (int, float)):
                val_str = f"{val:.1f} s"
            elif val is None or val == "":
                val_str = "—"
            else:
                val_str = str(val)

            if col == "Status":
                cls = "status-chip-danger" if val_str.lower() == "erro" else "status-chip-ok"
                cell_html = f'<span class="status-chip {cls}">{html.escape(val_str)}</span>'
            else:
                cell_html = html.escape(val_str)
            tds.append(f"<td>{cell_html}</td>")
        body_rows.append(f"<tr>{''.join(tds)}</tr>")

    st.markdown(
        f"""
        <div class="saas-table-wrap">
            <table class="saas-table">
                <thead><tr>{ths}</tr></thead>
                <tbody>{''.join(body_rows)}</tbody>
            </table>
        </div>
        """,
        unsafe_allow_html=True,
    )
