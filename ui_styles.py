"""Estilos dos componentes HTML próprios da interface.

Regra: este arquivo NÃO estiliza componentes nativos do Streamlit (botões, inputs,
abas, tabelas, toasts, expanders, upload, alertas). Eles recebem as cores do tema
nativo definido em theme.py. Aqui só ficam layout e os blocos HTML próprios,
que usam variáveis CSS com uma paleta para cada modo.
"""
import html

import streamlit as st

# Paletas dos componentes próprios. Mesmas chaves nos dois modos.
TOKENS: dict[str, dict[str, str]] = {
    "light": {
        "surface": "#FFFFFF",
        "surface-subtle": "#F1F5F9",
        "border": "#BCC7D4",
        "border-strong": "#94A3B8",
        "text": "#0F172A",
        "text-secondary": "#334155",
        "muted": "#5B6B80",
        "accent": "#1D4ED8",
        "accent-soft": "#EFF6FF",
        "accent-border": "#93C5FD",
        "success-text": "#065F46",
        "success-bg": "#ECFDF5",
        "success-border": "#A7F3D0",
        "warn-text": "#92400E",
        "warn-bg": "#FFFBEB",
        "warn-border": "#FDE68A",
        "danger-text": "#9F1239",
        "danger-bg": "#FFF1F2",
        "danger-border": "#FECDD3",
        "info-text": "#1E40AF",
        "info-bg": "#EFF6FF",
        "info-border": "#BFDBFE",
        "neutral-text": "#334155",
        "neutral-bg": "#F1F5F9",
        "neutral-border": "#BCC7D4",
        "shadow": "0 1px 2px rgba(15, 23, 42, 0.05)",
        "logo-bg": "transparent",
    },
    "dark": {
        "surface": "#111A2E",
        "surface-subtle": "#18233A",
        "border": "#3A4A63",
        "border-strong": "#52637F",
        "text": "#E6EDF5",
        "text-secondary": "#CBD5E1",
        "muted": "#A3B1C6",
        "accent": "#7DB3FF",
        "accent-soft": "#16284A",
        "accent-border": "#3B82F6",
        "success-text": "#6EE7B7",
        "success-bg": "#0E2A24",
        "success-border": "#1F6B55",
        "warn-text": "#FCD34D",
        "warn-bg": "#2E2510",
        "warn-border": "#7A5E14",
        "danger-text": "#FDA4AF",
        "danger-bg": "#341521",
        "danger-border": "#8A2A43",
        "info-text": "#A5C8FF",
        "info-bg": "#16284A",
        "info-border": "#2F5BA8",
        "neutral-text": "#CBD5E1",
        "neutral-bg": "#18233A",
        "neutral-border": "#3A4A63",
        "shadow": "0 1px 2px rgba(0, 0, 0, 0.4)",
        "logo-bg": "#0C1524",
    },
}

BASE_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

/* Layout */
.block-container {
    padding-top: 3.25rem !important;
    padding-bottom: 3rem !important;
    padding-left: 2.25rem !important;
    padding-right: 2.25rem !important;
    max-width: 1680px !important;
}
section[data-testid="stSidebar"] .block-container {
    padding-top: 1.5rem !important;
    padding-left: 1rem !important;
    padding-right: 1rem !important;
}

/* Hide "Press Enter to submit/apply" hints (Enter keeps working) */
div[data-testid="InputInstructions"] {
    display: none !important;
}

/* Theme selector aligned to the far right of its card */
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

/* Metric cards — uniform height across all 4 cards */
div[data-testid="stMetric"] {
    background-color: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 0.85rem 1.05rem;
    min-height: 112px;
    height: 100%;
    display: flex;
    flex-direction: column;
    justify-content: center;
    box-shadow: var(--shadow);
}
div[data-testid="stMetricValue"] {
    font-size: 1.45rem !important;
    line-height: 1.25 !important;
    font-variant-numeric: tabular-nums;
}
div[data-testid="stMetricLabel"] p {
    font-size: 0.84rem !important;
}
div[data-testid="stMetricDelta"] {
    font-size: 0.82rem !important;
}

/* Page header */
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
    padding: 0 !important;
    line-height: 1.25;
}
.page-subtitle {
    font-size: 0.9rem;
    color: var(--text-secondary);
    margin: 0.3rem 0 0 0;
    line-height: 1.45;
}

/* Sidebar */
.sidebar-logo-row {
    display: flex;
    justify-content: center;
    padding: 0.25rem 0 1rem 0;
    border-bottom: 1px solid var(--border);
    margin-bottom: 1rem;
}
.sidebar-logo-wrap {
    background: var(--logo-bg);
    border-radius: 10px;
    padding: 0.35rem 0.5rem;
}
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
    background-color: var(--accent-border);
    color: #FFFFFF;
    font-size: 0.78rem;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}
.sidebar-brand-title {
    font-size: 0.92rem;
    font-weight: 600;
    color: var(--text);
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

/* Status chips */
.status-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.78rem;
    font-weight: 500;
    padding: 0.24rem 0.65rem;
    border-radius: 6px;
    border: 1px solid transparent;
    white-space: nowrap;
}
.status-chip-ok { background: var(--success-bg); color: var(--success-text); border-color: var(--success-border); }
.status-chip-warn { background: var(--warn-bg); color: var(--warn-text); border-color: var(--warn-border); }
.status-chip-danger { background: var(--danger-bg); color: var(--danger-text); border-color: var(--danger-border); }
.status-chip-info { background: var(--info-bg); color: var(--info-text); border-color: var(--info-border); }
.status-chip-neutral { background: var(--neutral-bg); color: var(--neutral-text); border-color: var(--neutral-border); }

/* Section headings inside cards */
.section-eyebrow {
    font-size: 0.75rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
    margin-bottom: 0.2rem;
}
.section-heading {
    font-size: 1.08rem;
    font-weight: 600;
    color: var(--text);
    margin: 0 0 0.22rem 0;
    letter-spacing: -0.015em;
}
.section-desc {
    font-size: 0.9rem;
    color: var(--muted);
    margin: 0 0 0.9rem 0;
    line-height: 1.48;
}
.section-desc code {
    color: var(--text);
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    border-radius: 4px;
    padding: 0.05rem 0.3rem;
}

/* Experiment header */
.exp-header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    margin-bottom: 0.85rem;
}
.exp-title {
    font-size: 1.05rem;
    font-weight: 600;
    color: var(--text);
}
.exp-meta {
    font-size: 0.82rem;
    color: var(--muted);
}
.exp-meta code {
    color: var(--text);
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    border-radius: 4px;
    padding: 0.05rem 0.3rem;
}

/* Active configuration list (Home) */
.model-summary-item {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.5rem;
    padding: 0.56rem 0;
    border-bottom: 1px solid var(--border);
    font-size: 0.88rem;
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
    font-size: 0.8rem;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
}

/* Document ready bar */
.doc-ready-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.85rem;
    flex-wrap: wrap;
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.78rem 1rem;
    margin: 0.85rem 0;
}
.doc-ready-main {
    min-width: 0;
    flex: 1 1 240px;
}
.doc-ready-name {
    font-size: 0.92rem;
    font-weight: 600;
    color: var(--text);
    line-height: 1.38;
    word-break: break-word;
}
.doc-ready-meta {
    font-size: 0.82rem;
    color: var(--muted);
    margin-top: 0.2rem;
    font-variant-numeric: tabular-nums;
}

/* Context cards (Objeto & Objetivo) — exact 50/50 grid matching columns below */
.context-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 1rem;
    margin-bottom: 1.15rem;
}
@media (max-width: 768px) {
    .context-grid { grid-template-columns: 1fr; }
}
.context-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-left: 3px solid var(--accent);
    border-radius: 8px;
    padding: 0.9rem 1.05rem;
}
.context-card-label {
    font-size: 0.75rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin-bottom: 0.3rem;
}
.context-card-body {
    font-size: 0.94rem;
    color: var(--text);
    line-height: 1.5;
}

/* Diagnostic rows */
.diag-row {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.7rem 0.9rem;
    margin-bottom: 0.5rem;
}
.diag-row-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.24rem;
}
.diag-title {
    font-size: 0.92rem;
    font-weight: 600;
    color: var(--text);
}
.diag-obs {
    font-size: 0.86rem;
    color: var(--muted);
    line-height: 1.45;
}

/* Comparison cards */
.cmp-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 0.9rem 1.05rem;
    margin-bottom: 0.7rem;
}
.cmp-index {
    font-size: 0.76rem;
    font-weight: 600;
    color: var(--muted);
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
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.75rem 0.9rem;
    font-size: 0.91rem;
    color: var(--text);
    line-height: 1.48;
}
.cmp-box-winner {
    background: var(--accent-soft);
    border-color: var(--accent-border);
}
.cmp-box-label {
    font-size: 0.73rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin-bottom: 0.28rem;
}
.cmp-just {
    margin-top: 0.6rem;
    padding-top: 0.55rem;
    border-top: 1px solid var(--border);
    font-size: 0.88rem;
    color: var(--text-secondary);
}
.cmp-just strong {
    color: var(--text);
}

/* Intro callout */
.intro-callout {
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    border-left: 3px solid var(--accent);
    border-radius: 6px;
    padding: 0.7rem 0.95rem;
    font-size: 0.9rem;
    font-weight: 500;
    color: var(--text);
    margin-bottom: 0.85rem;
}

/* Compact auditor assertiveness summary (Revisão & Exportação) */
.assert-summary {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.75rem;
    flex-wrap: wrap;
    margin: 0.25rem 0 0.45rem 0;
}
.assert-score {
    font-size: 1.65rem;
    font-weight: 700;
    color: var(--text);
    font-variant-numeric: tabular-nums;
    line-height: 1.15;
}
.assert-sub {
    font-size: 0.86rem;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
}
.assert-breakdown {
    font-size: 0.84rem;
    color: var(--text-secondary);
    padding: 0.5rem 0.75rem;
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    border-radius: 6px;
    margin-bottom: 0.7rem;
    font-variant-numeric: tabular-nums;
}

/* Empty state */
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
.empty-state-sub strong {
    color: var(--text);
}

/* Model attribution strip */
.model-context-strip {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    flex-wrap: wrap;
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 0.65rem 0.95rem;
    margin-bottom: 0.85rem;
    font-size: 0.86rem;
    color: var(--text-secondary);
}
.model-context-strip strong {
    color: var(--text);
}
.model-context-hint {
    font-size: 0.8rem;
    color: var(--muted);
}

/* Prominent next-step CTA card */
.cta-next-box {
    background: var(--accent-soft);
    border: 1px solid var(--accent-border);
    border-radius: 12px;
    padding: 1rem 1.15rem;
    margin-top: 1rem;
    margin-bottom: 0.5rem;
}
.cta-next-eyebrow {
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    color: var(--accent);
    margin-bottom: 0.2rem;
}
.cta-next-title {
    font-size: 1rem;
    font-weight: 700;
    color: var(--text);
    margin: 0 0 0.2rem 0;
}
.cta-next-desc {
    font-size: 0.84rem;
    color: var(--text-secondary);
    margin: 0;
}

/* Guided 3-step wizard indicator */
.wizard-steps {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.6rem;
    margin-bottom: 1.1rem;
}
.wizard-step {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.65rem 0.85rem;
    border-radius: 10px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--muted);
}
.wizard-step-active {
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--text);
}
.wizard-step-done {
    border-color: var(--success-border);
    background: var(--success-bg);
    color: var(--success-text);
}
.wizard-step-num {
    width: 1.55rem;
    height: 1.55rem;
    border-radius: 999px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 0.78rem;
    font-weight: 700;
    flex-shrink: 0;
    background: var(--surface-subtle);
    color: var(--muted);
    border: 1px solid var(--border);
}
.wizard-step-active .wizard-step-num {
    background: var(--accent);
    color: var(--surface);
    border-color: var(--accent);
}
.wizard-step-done .wizard-step-num {
    background: var(--success-text);
    color: var(--surface);
    border-color: var(--success-text);
}
.wizard-step-label {
    font-size: 0.84rem;
    font-weight: 600;
    line-height: 1.25;
}
.wizard-step-sub {
    font-size: 0.75rem;
    color: var(--muted);
    line-height: 1.25;
}
.wizard-step-active .wizard-step-sub {
    color: var(--text-secondary);
}
.wizard-step-done .wizard-step-sub {
    color: var(--success-text);
}

/* Highlighted result cards */
.results-lead {
    font-size: 0.96rem;
    font-weight: 600;
    color: var(--text-secondary);
    margin: 0.15rem 0 0.75rem 0;
}
.result-card-body {
    border-left: 3px solid var(--accent);
    padding-left: 0.8rem;
    margin-bottom: 0.5rem;
}
.result-card-num {
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    color: var(--accent);
    background: var(--accent-soft);
    border: 1px solid var(--accent-border);
    border-radius: 999px;
    padding: 0.12rem 0.5rem;
    margin-bottom: 0.45rem;
}
.result-card-text {
    font-size: 0.97rem;
    font-weight: 500;
    line-height: 1.5;
    color: var(--text);
    margin: 0;
}

/* Friendly post-analysis completion screen */
.completion-banner {
    background: var(--success-bg);
    border: 1px solid var(--success-border);
    border-radius: 12px;
    padding: 1.25rem 1.4rem;
    margin-bottom: 1rem;
}
.completion-banner-error {
    background: var(--danger-bg);
    border: 1px solid var(--danger-border);
}
.completion-eyebrow {
    font-size: 0.74rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    color: var(--success-text);
    margin-bottom: 0.25rem;
}
.completion-banner-error .completion-eyebrow {
    color: var(--danger-text);
}
.completion-title {
    font-size: 1.25rem;
    font-weight: 700;
    color: var(--text);
    margin: 0 0 0.25rem 0;
}
.completion-sub {
    font-size: 0.88rem;
    color: var(--text-secondary);
    margin: 0;
}

/* Model section header inside unified results */
.model-section-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    margin: 0.75rem 0 0.5rem 0;
    padding-bottom: 0.35rem;
    border-bottom: 1px solid var(--border);
}
.model-section-name {
    font-size: 0.94rem;
    font-weight: 700;
    color: var(--text);
}
.model-section-meta {
    font-size: 0.78rem;
    color: var(--muted);
}

/* Floating quick scroll buttons (top / bottom) */
.quick-scroll-nav {
    position: fixed;
    right: 1.4rem;
    bottom: 1.4rem;
    z-index: 999;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
}
.quick-scroll-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.3rem;
    padding: 0.45rem 0.75rem;
    border-radius: 999px;
    background: var(--surface);
    border: 1px solid var(--border-strong);
    color: var(--text) !important;
    text-decoration: none !important;
    font-size: 0.78rem;
    font-weight: 600;
    box-shadow: var(--shadow);
    transition: border-color 0.15s ease, background 0.15s ease;
}
.quick-scroll-btn:hover {
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent) !important;
}
"""


def _tokens_css(mode: str) -> str:
    tokens = TOKENS.get(mode, TOKENS["light"])
    lines = "\n".join(f"    --{name}: {value};" for name, value in tokens.items())
    return f":root {{\n{lines}\n}}"


def inject_saas_styles(theme_mode: str = "light") -> None:
    st.markdown(
        f"<style>\n{_tokens_css(theme_mode)}\n{BASE_CSS}\n</style>",
        unsafe_allow_html=True,
    )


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
                <span class="cmp-index">PONTO #{index}</span>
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
