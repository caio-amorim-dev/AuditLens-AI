"""Tema nativo do Streamlit (claro/escuro) aplicado em tempo de execução.

O Streamlit envia o tema ao navegador a cada execução do script, a partir das
opções de configuração `theme.*`. Trocando essas opções e reexecutando, TODOS os
componentes nativos (botões, inputs, tabelas, toasts, expanders, upload, abas,
alertas, popovers) passam a usar a paleta escolhida, sem depender de CSS.
"""
from streamlit import config

# Mesmo conjunto de chaves nas duas paletas: ao trocar de modo, todas são sobrescritas.
NATIVE_THEMES: dict[str, dict[str, object]] = {
    "light": {
        "theme.base": "light",
        "theme.primaryColor": "#1D4ED8",
        "theme.backgroundColor": "#F8FAFC",
        "theme.secondaryBackgroundColor": "#EEF2F7",
        "theme.textColor": "#0F172A",
        "theme.linkColor": "#1D4ED8",
        "theme.borderColor": "#BCC7D4",
        "theme.showWidgetBorder": True,
        "theme.dataframeBorderColor": "#BCC7D4",
        "theme.dataframeHeaderBackgroundColor": "#EEF2F7",
        "theme.dataframeHeaderTextColor": "#334155",
        "theme.codeBackgroundColor": "#EEF2F7",
        "theme.codeTextColor": "#0F172A",
        "theme.sidebar.backgroundColor": "#FFFFFF",
        "theme.sidebar.secondaryBackgroundColor": "#EEF2F7",
        "theme.sidebar.textColor": "#0F172A",
        "theme.sidebar.borderColor": "#BCC7D4",
    },
    "dark": {
        "theme.base": "dark",
        "theme.primaryColor": "#3B82F6",
        "theme.backgroundColor": "#0B1220",
        "theme.secondaryBackgroundColor": "#18233A",
        "theme.textColor": "#E6EDF5",
        "theme.linkColor": "#7DB3FF",
        "theme.borderColor": "#3A4A63",
        "theme.showWidgetBorder": True,
        "theme.dataframeBorderColor": "#3A4A63",
        "theme.dataframeHeaderBackgroundColor": "#1C2840",
        "theme.dataframeHeaderTextColor": "#CBD5E1",
        "theme.codeBackgroundColor": "#18233A",
        "theme.codeTextColor": "#E6EDF5",
        "theme.sidebar.backgroundColor": "#0C1524",
        "theme.sidebar.secondaryBackgroundColor": "#18233A",
        "theme.sidebar.textColor": "#E6EDF5",
        "theme.sidebar.borderColor": "#3A4A63",
    },
}


def native_theme_matches(mode: str) -> bool:
    palette = NATIVE_THEMES.get(mode, NATIVE_THEMES["light"])
    return all(config.get_option(key) == value for key, value in palette.items())


def apply_native_theme(mode: str) -> bool:
    """Aplica a paleta nativa. Retorna True se algo mudou (exige st.rerun())."""
    if native_theme_matches(mode):
        return False
    palette = NATIVE_THEMES.get(mode, NATIVE_THEMES["light"])
    for key, value in palette.items():
        config.set_option(key, value)
    return True
