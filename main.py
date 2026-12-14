import base64
import copy
import hashlib
import html
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

import streamlit as st

from ai_processor import run_experiments, run_judge_evaluation
from config import EXPERIMENTS, SUGGESTED_MODELS
from document_reader import SUPPORTED_EXTENSIONS, read_document
from evaluator import check_evidences, compare_results, compute_auditor_assertiveness
from exporter import build_docx_export, build_markdown_export, build_plain_text_section
from ui_styles import (
    inject_saas_styles,
    render_comparison_card,
    render_context_cards,
    render_diagnostic_row,
    render_page_header,
)
from theme import apply_native_theme

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
LOGO_PATH = ASSETS_DIR / "auditlens-logo.png"
LOGO_DARK_PATH = ASSETS_DIR / "auditlens-logo-dark.png"
FAVICON_PATH = ASSETS_DIR / "auditlens-favicon.png"
DOCS_DIR = BASE_DIR / "documentos"
RESULTS_DIR = BASE_DIR / "resultados"
USER_SETTINGS_PATH = BASE_DIR / ".streamlit" / "user_settings.json"


@st.cache_data(show_spinner=False)
def _image_to_data_uri(path_str: str) -> str:
    path = Path(path_str)
    if not path.is_file():
        return ""
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"

_CHOICE_LABEL = {"gerado": "Gerado", "documento": "Documento", "descartar": "Descartar"}
_VERDICT_LABEL = {
    "gerado": "a versão **gerada pela IA**",
    "documento": "a versão **do documento**",
    "equivalentes": "as duas versões são **equivalentes**",
}
_STATUS_FILTER_MAP = {
    "Todas": None,
    "Ausente": "ausente",
    "Parcial": "parcial",
    "Apenas referência": "apenas referência",
    "Presente": "presente",
}


def _is_cloud_environment() -> bool:
    """Detecta execução em nuvem/servidor compartilhado (Streamlit Cloud, HF Spaces ou flag)."""
    if os.getenv("IS_CLOUD_DEPLOY", "").strip().lower() in ("1", "true", "yes"):
        return True
    if os.getenv("STREAMLIT_SHARING_MODE") or os.getenv("SPACE_ID"):
        return True
    return str(BASE_DIR).replace("\\", "/").startswith("/mount/src/")


def _load_default_api_key() -> tuple[str, str]:
    """Lê GEMINI_API_KEY na ordem: variável de ambiente → st.secrets → arquivo .env local."""
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key, "Ambiente"

    try:
        secret_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
        if secret_key:
            return secret_key, "Secrets"
    except Exception:
        pass

    env_path = BASE_DIR / ".env"
    if not env_path.is_file():
        return "", ""

    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() == "GEMINI_API_KEY":
            cleaned = value.strip().strip('"').strip("'")
            if cleaned:
                return cleaned, ".env"
    return "", ""


def _slugify(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "analise").strip()).strip("_")
    return clean[:48] or "analise"


def _list_local_documents() -> list[Path]:
    if not DOCS_DIR.is_dir():
        return []
    files = [
        p for p in DOCS_DIR.iterdir()
        if p.is_file() and p.suffix.lstrip(".").lower() in SUPPORTED_EXTENSIONS
    ]
    return sorted(files, key=lambda p: p.name.lower())


def _save_current_results_to_disk(results: list[dict], source_name: str) -> Path:
    """Salva ou atualiza a análise atual (na sessão em nuvem; em resultados/ no modo local)."""
    existing_name = st.session_state.get("loaded_from_history")
    if existing_name:
        filename = existing_name
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{stamp}_{_slugify(source_name)}.json"
        st.session_state["loaded_from_history"] = filename

    payload = {
        "arquivo_origem": source_name,
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "experimentos": results,
    }
    json_str = json.dumps(payload, ensure_ascii=False, indent=2)

    if _is_cloud_environment():
        store: dict = st.session_state.setdefault("cloud_saved_results", {})
        store[filename] = {
            "name": filename,
            "raw_text": json_str,
            "payload": copy.deepcopy(payload),
            "modified_str": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "size_kb": len(json_str.encode("utf-8")) / 1024,
        }
        return Path(filename)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = RESULTS_DIR / filename
    target_path.write_text(json_str, encoding="utf-8")
    return target_path


def _list_saved_results() -> list[Path]:
    if _is_cloud_environment() or not RESULTS_DIR.is_dir():
        return []
    files = [p for p in RESULTS_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".json"]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def _load_persisted_settings() -> dict:
    if _is_cloud_environment() or not USER_SETTINGS_PATH.is_file():
        return {}
    try:
        data = json.loads(USER_SETTINGS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_persisted_settings() -> None:
    if _is_cloud_environment():
        return
    try:
        USER_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        current_key = st.session_state.get("api_key", "").strip()
        default_key = st.session_state.get("api_default_key", "")
        payload = {
            "theme_mode": st.session_state.get("theme_mode", "light"),
            "experiments_config": st.session_state.get("experiments_config", copy.deepcopy(EXPERIMENTS)),
            "api_key": current_key if current_key != default_key else "",
        }
        USER_SETTINGS_PATH.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def _set_view(view: str) -> None:
    st.session_state["current_view"] = view
    st.query_params["page"] = view


def _has_managed_api_key() -> bool:
    """Retorna True se GEMINI_API_KEY estiver configurada no ambiente/Secrets/.env."""
    return bool(st.session_state.get("api_default_key", "").strip())


def _init_session_state() -> None:
    persisted = _load_persisted_settings()

    if "current_view" not in st.session_state:
        qp_view = st.query_params.get("page", "analysis")
        st.session_state["current_view"] = qp_view if qp_view in ("analysis", "history", "settings") else "analysis"
    if "theme_mode" not in st.session_state:
        saved_theme = persisted.get("theme_mode")
        st.session_state["theme_mode"] = saved_theme if saved_theme in ("light", "dark") else "light"
    if "api_default_key" not in st.session_state:
        default_key, default_origin = _load_default_api_key()
        st.session_state["api_default_key"] = default_key
        st.session_state["api_default_origin"] = default_origin
        if default_key:
            st.session_state["api_key"] = default_key
        else:
            saved_api_key = (persisted.get("api_key") or "").strip()
            st.session_state["api_key"] = saved_api_key
    if "experiments_config" not in st.session_state:
        saved_exps = persisted.get("experiments_config")
        if isinstance(saved_exps, list) and saved_exps and all(isinstance(e, dict) and "model" in e for e in saved_exps):
            st.session_state["experiments_config"] = saved_exps
        else:
            st.session_state["experiments_config"] = copy.deepcopy(EXPERIMENTS)
    if "config_version" not in st.session_state:
        st.session_state["config_version"] = 0
    if "run_id" not in st.session_state:
        st.session_state["run_id"] = 0
    if "show_input_panel" not in st.session_state:
        st.session_state["show_input_panel"] = True


def _get_api_origin() -> str:
    api_key = st.session_state.get("api_key", "").strip()
    if not api_key:
        return ""
    default_key = st.session_state.get("api_default_key", "")
    if default_key and api_key == default_key:
        return st.session_state.get("api_default_origin", ".env")
    return "Manual"


def _reset_experiments_config() -> None:
    st.session_state["experiments_config"] = copy.deepcopy(EXPERIMENTS)
    st.session_state["config_version"] += 1
    _save_persisted_settings()


def _render_sidebar() -> None:
    current_view = st.session_state["current_view"]

    with st.sidebar:
        is_dark = st.session_state.get("theme_mode") == "dark"
        active_logo = LOGO_DARK_PATH if (is_dark and LOGO_DARK_PATH.is_file()) else LOGO_PATH
        logo_uri = _image_to_data_uri(str(active_logo))
        if logo_uri:
            st.markdown(
                f"""
                <div class="sidebar-logo-row">
                    <div class="sidebar-logo-wrap">
                        <img src="{logo_uri}" alt="AuditLens AI" style="width:150px; max-width:100%; height:auto; display:block;" />
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                """
                <div class="sidebar-brand">
                    <div class="sidebar-mark">AD</div>
                    <div>
                        <p class="sidebar-brand-title">AuditLens AI</p>
                        <p class="sidebar-brand-sub">Auditoria Interna</p>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.markdown('<div class="sidebar-section-label">Navegação</div>', unsafe_allow_html=True)
        if st.button(
            "Análise",
            icon=":material/description:",
            width="stretch",
            type="primary" if current_view == "analysis" else "secondary",
            key="nav_analysis",
        ):
            if current_view != "analysis":
                _set_view("analysis")
                st.rerun()

        if st.button(
            "Análises Salvas",
            icon=":material/folder_open:",
            width="stretch",
            type="primary" if current_view == "history" else "secondary",
            key="nav_history",
        ):
            if current_view != "history":
                _set_view("history")
                st.rerun()

        if st.button(
            "Configurações",
            icon=":material/settings:",
            width="stretch",
            type="primary" if current_view == "settings" else "secondary",
            key="nav_settings",
        ):
            if current_view != "settings":
                _set_view("settings")
                st.rerun()


@st.dialog("Confirmar exclusão")
def _confirm_delete_saved_analysis(file_path: Path | None, file_name: str, display_name: str) -> None:
    st.markdown(f"Tem certeza que deseja excluir **{display_name}**?")
    st.caption(f"Arquivo: `{file_name}` · Esta ação não pode ser desfeita.")
    col_cancel, col_confirm = st.columns(2)
    with col_cancel:
        if st.button("Cancelar", width="stretch", type="secondary", key="confirm_del_cancel"):
            st.rerun()
    with col_confirm:
        if st.button(
            "Excluir",
            icon=":material/delete:",
            width="stretch",
            type="primary",
            key="confirm_del_ok",
        ):
            try:
                if _is_cloud_environment():
                    st.session_state.get("cloud_saved_results", {}).pop(file_name, None)
                elif file_path is not None:
                    file_path.unlink(missing_ok=True)
                if st.session_state.get("loaded_from_history") == file_name:
                    st.session_state.pop("loaded_from_history", None)
                st.session_state["pending_toast"] = (f"Análise removida: {file_name}", ":material/delete:")
                st.rerun()
            except Exception as exc:
                st.error(f"Não foi possível excluir: {exc}")


def _render_history_view() -> None:
    is_cloud = _is_cloud_environment()
    hdr_col, btn_col = st.columns([4, 1.2], vertical_alignment="bottom")
    with hdr_col:
        subtitle = (
            "Análises salvas nesta sessão (isoladas por usuário). Baixe o JSON ou importe um arquivo anterior abaixo."
            if is_cloud
            else "Reabra análises salvas na pasta resultados/ para consulta, comparação e exportação sem chamar a API novamente."
        )
        render_page_header(
            breadcrumb="Workspace / Histórico",
            title="Análises Salvas",
            subtitle=subtitle,
        )
    with btn_col:
        if st.button(
            "Voltar para Análise",
            icon=":material/arrow_back:",
            width="stretch",
            type="secondary",
            key="history_back_to_analysis",
        ):
            _set_view("analysis")
            st.rerun()

    with st.expander("Importar análise salva (.json)", expanded=False):
        imported_file = st.file_uploader(
            "Selecione um arquivo JSON exportado anteriormente",
            type=["json"],
            key="import_saved_json_uploader",
            label_visibility="collapsed",
        )
        if imported_file is not None:
            try:
                imp_text = imported_file.getvalue().decode("utf-8")
                imp_payload = json.loads(imp_text)
                if not isinstance(imp_payload, dict) or not isinstance(imp_payload.get("experimentos"), list):
                    raise ValueError("Arquivo JSON não possui a estrutura esperada ('experimentos').")
                if st.button("Abrir JSON importado no painel", icon=":material/open_in_new:", type="primary"):
                    st.session_state["results"] = imp_payload["experimentos"]
                    st.session_state["source_name"] = imp_payload.get("arquivo_origem") or imported_file.name
                    st.session_state["loaded_from_history"] = imported_file.name
                    st.session_state["run_id"] += 1
                    st.session_state["show_input_panel"] = False
                    _set_view("analysis")
                    st.session_state["pending_toast"] = (
                        f"Análise importada: {imported_file.name}",
                        ":material/folder_open:",
                    )
                    st.rerun()
            except Exception as exc:
                st.error(f"Não foi possível ler o JSON: {exc}")

    entries: list[dict] = []
    if is_cloud:
        cloud_store: dict = st.session_state.get("cloud_saved_results") or {}
        for item in reversed(list(cloud_store.values())):
            entries.append(
                {
                    "file_path": None,
                    "name": item["name"],
                    "raw_text": item["raw_text"],
                    "payload": item["payload"],
                    "parse_error": None,
                    "modified_str": item["modified_str"],
                    "size_kb": item["size_kb"],
                }
            )
    else:
        for file_path in _list_saved_results():
            raw_text = ""
            payload = None
            parse_error = None
            try:
                raw_text = file_path.read_text(encoding="utf-8")
                payload = json.loads(raw_text)
            except Exception as exc:
                parse_error = str(exc)
            stat = file_path.stat()
            entries.append(
                {
                    "file_path": file_path,
                    "name": file_path.name,
                    "raw_text": raw_text,
                    "payload": payload,
                    "parse_error": parse_error,
                    "modified_str": datetime.fromtimestamp(stat.st_mtime).strftime("%d/%m/%Y %H:%M"),
                    "size_kb": stat.st_size / 1024,
                }
            )

    if not entries:
        st.markdown(
            """
            <div class="empty-state">
                <div class="empty-state-title">Nenhuma análise salva encontrada</div>
                <p class="empty-state-sub">
                    Após executar uma análise na página inicial, clique em <strong>Salvar</strong> para arquivá-la aqui ou importe um JSON acima.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    location_label = "nesta sessão" if is_cloud else "em `resultados/`"
    st.caption(f"{len(entries)} análise(s) salva(s) {location_label}")

    for idx, entry in enumerate(entries):
        file_path = entry["file_path"]
        file_name = entry["name"]
        raw_text = entry["raw_text"]
        payload = entry["payload"]
        parse_error = entry["parse_error"]
        modified_str = entry["modified_str"]
        size_kb = entry["size_kb"]

        with st.container(border=True, key=f"card_hist_{idx}"):
            info_col, act1, act2, act3 = st.columns([3.2, 1, 1, 0.75], vertical_alignment="center")
            with info_col:
                if payload and isinstance(payload, dict):
                    doc_name = payload.get("arquivo_origem") or file_name
                    exps = payload.get("experimentos") or []
                    ok_exps = sum(1 for r in exps if isinstance(r, dict) and not r.get("error") and r.get("data"))
                    st.markdown(f"**{doc_name}**")
                    st.caption(
                        f"`{file_name}` · {modified_str} · {ok_exps}/{len(exps)} experimento(s) concluído(s) · {size_kb:.1f} KB"
                    )
                else:
                    st.markdown(f"**{file_name}**")
                    st.caption(f"Arquivo inválido: {parse_error or 'estrutura JSON inesperada'}")

            with act1:
                valid_list = isinstance(payload, dict) and isinstance(payload.get("experimentos"), list)
                if st.button(
                    "Abrir no painel",
                    icon=":material/open_in_new:",
                    type="primary",
                    width="stretch",
                    key=f"hist_open_{idx}",
                    disabled=not valid_list,
                ):
                    st.session_state["results"] = copy.deepcopy(payload["experimentos"])
                    st.session_state["source_name"] = payload.get("arquivo_origem") or file_name
                    st.session_state["loaded_from_history"] = file_name
                    st.session_state["run_id"] += 1
                    st.session_state["show_input_panel"] = False
                    _set_view("analysis")
                    st.session_state["pending_toast"] = (f"Análise carregada: {file_name}", ":material/folder_open:")
                    st.rerun()

            with act2:
                st.download_button(
                    "Baixar JSON",
                    icon=":material/download:",
                    data=raw_text or "{}",
                    file_name=file_name,
                    mime="application/json",
                    width="stretch",
                    key=f"hist_dl_{idx}",
                    disabled=not raw_text,
                )

            with act3:
                if st.button(
                    "Excluir",
                    icon=":material/delete:",
                    type="secondary",
                    width="stretch",
                    key=f"hist_del_{idx}",
                ):
                    display_label = (
                        (payload.get("arquivo_origem") or file_name)
                        if isinstance(payload, dict)
                        else file_name
                    )
                    _confirm_delete_saved_analysis(file_path, file_name, display_label)


def _render_settings_view() -> None:
    hdr_col, btn_col = st.columns([4, 1.2], vertical_alignment="bottom")
    with hdr_col:
        render_page_header(
            breadcrumb="Workspace / Configurações",
            title="Configurações",
            subtitle="Gerencie o acesso à API Google Gemini e ajuste os modelos e hiperparâmetros dos experimentos.",
        )
    with btn_col:
        if st.button(
            "Voltar para Análise",
            icon=":material/arrow_back:",
            width="stretch",
            type="secondary",
            key="back_to_analysis",
        ):
            _set_view("analysis")
            st.rerun()

    # --- Bloco 1: Acesso à API (oculto por completo quando GEMINI_API_KEY já vem do ambiente/Secrets/.env) ---
    if not _has_managed_api_key():
        with st.container(border=True, key="card_settings_api"):
            api_top_left, api_top_right = st.columns([3, 1.4], vertical_alignment="center")
            with api_top_left:
                api_desc = (
                    "Cada usuário informa sua própria chave Gemini — ela fica isolada apenas na sua sessão do navegador e nunca é gravada no servidor."
                    if _is_cloud_environment()
                    else "A chave é utilizada localmente. Se existir <code>GEMINI_API_KEY</code> no ambiente, em <code>st.secrets</code> ou no arquivo <code>.env</code>, ela é carregada automaticamente."
                )
                st.markdown(
                    f"""
                    <div class="section-eyebrow">Credenciais</div>
                    <div class="section-heading">Acesso à API Google Gemini</div>
                    <div class="section-desc">{api_desc}</div>
                    """,
                    unsafe_allow_html=True,
                )
            with api_top_right:
                api_status_slot = st.empty()

            with st.form("settings_api_key_form", border=False):
                inp_col, save_col = st.columns([3.6, 1], vertical_alignment="bottom")
                with inp_col:
                    typed_key = st.text_input(
                        "Google Gemini API Key",
                        value=st.session_state.get("api_key", ""),
                        type="password",
                        placeholder="AIza...",
                        key="settings_api_key_input",
                        help="Crie ou gerencie sua chave no Google AI Studio.",
                    )
                with save_col:
                    submitted_key = st.form_submit_button(
                        "Confirmar chave",
                        icon=":material/check:",
                        type="primary",
                        width="stretch",
                    )

            if submitted_key:
                cleaned_key = typed_key.strip()
                st.session_state["api_key"] = cleaned_key
                _save_persisted_settings()
                if cleaned_key:
                    st.toast("Chave API salva e confirmada com sucesso.", icon=":material/check_circle:")
                else:
                    st.toast("Chave API removida.", icon=":material/info:")

            current_key = st.session_state.get("api_key", "").strip()
            origin = _get_api_origin()
            if current_key:
                api_status_slot.markdown(
                    f'<div style="text-align:right;"><span class="status-chip status-chip-ok">● Conectada ({html.escape(origin)})</span></div>',
                    unsafe_allow_html=True,
                )
            else:
                api_status_slot.markdown(
                    '<div style="text-align:right;"><span class="status-chip status-chip-warn">● Chave pendente</span></div>',
                    unsafe_allow_html=True,
                )

        st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)

    # --- Bloco 2: Aparência ---
    with st.container(border=True, key="card_settings_appearance"):
        if _is_cloud_environment():
            st.markdown(
                """
                <div class="section-eyebrow">Interface</div>
                <div class="section-heading">Aparência</div>
                <div class="section-desc">
                    No ambiente web compartilhado, cada usuário pode escolher o tema de forma isolada pelo menu
                    <strong>⋮ → Settings → Theme</strong> no canto superior direito (salvo apenas no seu navegador).
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            app_left, app_right = st.columns([3, 1.4], vertical_alignment="center")
            with app_left:
                st.markdown(
                    """
                    <div class="section-eyebrow">Interface</div>
                    <div class="section-heading">Aparência</div>
                    <div class="section-desc">
                        Alterne entre o tema claro e o tema escuro para maior conforto visual durante a análise.
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with app_right:
                with st.container(key="theme_toggle_right"):
                    theme_options = ["Modo Claro", "Modo Escuro"]
                    current_label = "Modo Escuro" if st.session_state.get("theme_mode") == "dark" else "Modo Claro"
                    chosen_theme = st.segmented_control(
                        "Tema da interface",
                        options=theme_options,
                        default=current_label,
                        key="settings_theme_selector",
                        label_visibility="collapsed",
                    )
                    new_mode = "dark" if chosen_theme == "Modo Escuro" else "light"
                    if chosen_theme and new_mode != st.session_state.get("theme_mode"):
                        st.session_state["theme_mode"] = new_mode
                        _save_persisted_settings()
                        apply_native_theme(new_mode)
                        st.rerun()

    st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)

    # --- Bloco 3: Modelos e Parâmetros ---
    experiments_cfg: list[dict] = st.session_state["experiments_config"]
    cfg_ver = st.session_state["config_version"]

    sec_left, sec_right = st.columns([3.5, 1.3], vertical_alignment="bottom")
    with sec_left:
        models_header_slot = st.empty()
    with sec_right:
        if st.button(
            "Restaurar padrões",
            icon=":material/restart_alt:",
            width="stretch",
            type="secondary",
            key="reset_defaults_btn",
        ):
            _reset_experiments_config()
            st.toast("Configurações restauradas a partir de config.py.", icon=":material/restart_alt:")
            st.rerun()

    cols = st.columns(len(experiments_cfg), gap="medium")
    updated_experiments: list[dict] = []

    for idx, (col, exp) in enumerate(zip(cols, experiments_cfg)):
        short_title = f"Experimento {idx + 1}"
        with col:
            with st.container(border=True, key=f"card_settings_exp_{idx}"):
                enabled = st.toggle(
                    f"**{short_title}**",
                    value=bool(exp.get("enabled", True)),
                    key=f"cfg_enabled_{cfg_ver}_{idx}",
                )

                exp_name = st.text_input(
                    "Nome de exibição",
                    value=exp.get("name", short_title),
                    key=f"cfg_name_{cfg_ver}_{idx}",
                    disabled=not enabled,
                ).strip() or short_title

                current_model = exp.get("model", SUGGESTED_MODELS[0])
                model_options = list(dict.fromkeys(SUGGESTED_MODELS + [current_model])) + ["Personalizado..."]
                default_model_idx = model_options.index(current_model) if current_model in model_options else 0

                chosen_model = st.selectbox(
                    "Modelo Gemini",
                    options=model_options,
                    index=default_model_idx,
                    key=f"cfg_model_sel_{cfg_ver}_{idx}",
                    disabled=not enabled,
                )
                if chosen_model == "Personalizado...":
                    final_model = st.text_input(
                        "Identificador do modelo",
                        value=current_model,
                        placeholder="ex.: gemini-2.5-flash",
                        key=f"cfg_model_custom_{cfg_ver}_{idx}",
                        disabled=not enabled,
                    ).strip() or current_model
                else:
                    final_model = chosen_model

                temp = st.slider(
                    "Temperature",
                    min_value=0.0,
                    max_value=2.0,
                    value=min(max(float(exp.get("temperature", 0.2)), 0.0), 2.0),
                    step=0.05,
                    key=f"cfg_temp_{cfg_ver}_{idx}",
                    disabled=not enabled,
                    help="Valores baixos (0.1–0.2) geram texto mais conservador e fiel ao documento.",
                )
                top_p = st.slider(
                    "Top-p",
                    min_value=0.1,
                    max_value=1.0,
                    value=min(max(float(exp.get("top_p", 0.8)), 0.1), 1.0),
                    step=0.05,
                    key=f"cfg_top_p_{cfg_ver}_{idx}",
                    disabled=not enabled,
                    help="Nucleus sampling: controla a amplitude do conjunto de tokens considerados.",
                )

                updated_experiments.append(
                    {
                        "name": exp_name,
                        "model": final_model,
                        "temperature": round(temp, 2),
                        "top_p": round(top_p, 2),
                        "enabled": enabled,
                    }
                )

    if updated_experiments != st.session_state.get("experiments_config"):
        st.session_state["experiments_config"] = updated_experiments
        _save_persisted_settings()
    else:
        st.session_state["experiments_config"] = updated_experiments
    active_count = sum(1 for e in updated_experiments if e.get("enabled", True))
    models_header_slot.markdown(
        f"""
        <div class="section-eyebrow">Benchmark de Modelos</div>
        <div class="section-heading">
            Modelos e Parâmetros ({active_count}/{len(updated_experiments)} ativos)
        </div>
        <div class="section-desc">
            Configure individualmente cada experimento carregado de <code>config.py</code>. Desative os que não deseja executar.
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_document_input() -> tuple[str, str | None]:
    with st.container(border=True, key="card_home_input"):
        st.markdown(
            """
            <div class="section-eyebrow">Documento de Entrada</div>
            <div class="section-heading">Entendimento do Objeto</div>
            <div class="section-desc">
                Envie um PDF pesquisável ou DOCX, cole o conteúdo ou selecione um arquivo da pasta local.
            </div>
            """,
            unsafe_allow_html=True,
        )

        local_docs_available = bool(_list_local_documents())
        source_options = (
            ["Enviar arquivo", "Colar texto"]
            if (_is_cloud_environment() and not local_docs_available)
            else ["Enviar arquivo", "Colar texto", "Pasta documentos/"]
        )
        source = st.segmented_control(
            "Origem do documento",
            options=source_options,
            default="Enviar arquivo",
            label_visibility="collapsed",
        )
        source = source or "Enviar arquivo"

        full_text = ""
        source_name: str | None = None

        if source == "Enviar arquivo":
            uploaded = st.file_uploader(
                "Arraste ou selecione um arquivo PDF ou DOCX",
                type=list(SUPPORTED_EXTENSIONS),
                label_visibility="collapsed",
            )
            if uploaded:
                try:
                    full_text = read_document(uploaded.getvalue(), uploaded.name)
                except Exception as exc:
                    st.error(f"Erro ao ler o documento: {exc}")
                    return "", None
                if not full_text.strip():
                    st.warning(
                        "Não foi possível extrair texto. Este aplicativo não executa OCR; "
                        "utilize um PDF pesquisável, um DOCX ou cole o texto manualmente."
                    )
                    return "", None
                source_name = uploaded.name

        elif source == "Colar texto":
            pasted = st.text_area(
                "Cole o texto do Entendimento do Objeto",
                height=240,
                placeholder="OBJETO DA AUDITORIA: ...\nOBJETIVO: ...\n\nContextualização\n...",
                label_visibility="collapsed",
            )
            if pasted.strip():
                full_text = pasted.strip()
                source_name = "Texto colado"

        else:
            local_docs = _list_local_documents()
            if not local_docs:
                st.info(
                    "Nenhum arquivo PDF ou DOCX encontrado na pasta `documentos/`. "
                    "Adicione arquivos nessa pasta ou use **Enviar arquivo** / **Colar texto**."
                )
            else:
                selected_doc = st.selectbox(
                    "Selecione um documento da pasta documentos/",
                    options=local_docs,
                    format_func=lambda p: f"{p.name} ({p.stat().st_size / 1024:.1f} KB)",
                )
                if selected_doc:
                    try:
                        full_text = read_document(selected_doc.read_bytes(), selected_doc.name)
                    except Exception as exc:
                        st.error(f"Erro ao ler `{selected_doc.name}`: {exc}")
                        return "", None
                    if not full_text.strip():
                        st.warning(f"Não foi possível extrair texto de `{selected_doc.name}`.")
                        return "", None
                    source_name = selected_doc.name

        if source_name and full_text:
            word_count = len(full_text.split())
            char_str = f"{len(full_text):,}".replace(",", ".")
            word_str = f"{word_count:,}".replace(",", ".")
            st.markdown(
                f"""
                <div class="doc-ready-bar">
                    <div class="doc-ready-main">
                        <div class="doc-ready-name">{html.escape(source_name)}</div>
                        <div class="doc-ready-meta">{char_str} caracteres · ~{word_str} palavras</div>
                    </div>
                    <span class="status-chip status-chip-ok">● Pronto para análise</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            with st.expander("Prévia do texto que será enviado à IA", expanded=False):
                preview_limit = 15000
                st.text(full_text[:preview_limit])
                if len(full_text) > preview_limit:
                    st.caption(
                        f"Exibindo os primeiros {preview_limit:,} caracteres de {len(full_text):,} "
                        "(o texto completo será enviado à API)."
                    )

    return full_text, source_name


def _render_active_config_card(api_key: str, experiments_cfg: list[dict]) -> None:
    active_exps = [e for e in experiments_cfg if e.get("enabled", True)]
    origin = _get_api_origin()

    with st.container(border=True, key="card_home_active_cfg"):
        st.markdown(
            """
            <div class="section-eyebrow">Execução</div>
            <div class="section-heading">Configuração Ativa</div>
            """,
            unsafe_allow_html=True,
        )

        if api_key:
            st.markdown(
                f'<span class="status-chip status-chip-ok">● API conectada ({html.escape(origin)})</span>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<span class="status-chip status-chip-warn">● Chave API pendente</span>',
                unsafe_allow_html=True,
            )

        st.markdown("<div style='height:0.45rem'></div>", unsafe_allow_html=True)

        if not active_exps:
            st.warning("Nenhum experimento ativo. Ative ao menos um em Configurações.")
        else:
            rows_html = []
            for idx, exp in enumerate(active_exps, start=1):
                rows_html.append(
                    f"""
                    <div class="model-summary-item">
                        <div>
                            <div class="model-summary-name">{html.escape(exp['model'])}</div>
                            <div class="model-summary-meta">Exp {idx} · temp {exp['temperature']:.2f} · top_p {exp['top_p']:.2f}</div>
                        </div>
                        <span class="status-chip status-chip-neutral">Ativo</span>
                    </div>
                    """
                )
            st.markdown("".join(rows_html), unsafe_allow_html=True)

        st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)
        edit_btn_label = "Editar modelos" if _has_managed_api_key() else "Editar modelos e API"
        if st.button(
            edit_btn_label,
            icon=":material/tune:",
            width="stretch",
            type="secondary",
            key="home_edit_settings",
        ):
            _set_view("settings")
            st.rerun()


def _render_comparison_section(comparison: dict | None, original: str | None, key_prefix: str) -> None:
    if not comparison:
        st.markdown(
            """
            <div class="empty-state">
                <div class="empty-state-title">Seção original não encontrada no documento</div>
                <p class="empty-state-sub">
                    O documento analisado não possui uma seção prévia de Resultados Esperados para comparação lado a lado.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    verdict = comparison.get("melhor_no_geral")
    st.success(
        f"**Veredito geral:** {_VERDICT_LABEL.get(verdict, verdict)}. "
        f"{comparison.get('justificativa_geral', '')}"
    )

    view_mode = st.segmented_control(
        "Modo de visualização",
        options=["Cards lado a lado", "Tabela compacta"],
        default="Cards lado a lado",
        key=f"cmp_view_{key_prefix}",
        label_visibility="collapsed",
    )
    view_mode = view_mode or "Cards lado a lado"

    lines = comparison.get("linhas", [])
    if view_mode == "Cards lado a lado":
        for i, line in enumerate(lines, start=1):
            render_comparison_card(i, line)
    else:
        rows = [
            {
                "Gerado pela IA": line.get("item_gerado") or "—",
                "Documento": line.get("item_documento") or "—",
                "Escolha": _CHOICE_LABEL.get(line.get("escolha"), line.get("escolha")),
                "Justificativa": line.get("justificativa", ""),
            }
            for line in lines
        ]
        st.dataframe(
            rows,
            width="stretch",
            hide_index=True,
            column_config={
                "Gerado pela IA": st.column_config.TextColumn(width="large"),
                "Documento": st.column_config.TextColumn(width="large"),
                "Justificativa": st.column_config.TextColumn(width="large"),
            },
        )

    if comparison.get("versao_consolidada"):
        with st.container(border=True, key=f"card_cmp_cons_{key_prefix}"):
            st.markdown("##### Versão consolidada sugerida (melhores pontos das duas versões)")
            st.markdown("\n".join(f"- {item}" for item in comparison["versao_consolidada"]))

    if original:
        with st.expander("Ver texto original da seção no documento"):
            st.text(original)

    st.caption(
        "Nota metodológica: a comparação é feita pelo mesmo modelo que redigiu a versão da IA, "
        "que pode tender a favorecer o próprio texto. Sempre valide com julgamento profissional."
    )


def _render_revision_export_tab(
    result: dict,
    source_name: str,
    exp_idx: int,
    run_id: int,
) -> None:
    data = result["data"]
    generated = data["resultado_esperado_gerado"]
    comparison = data.get("comparacao") or {}
    consolidated = comparison.get("versao_consolidada") or []

    key_base = f"rev_{run_id}_{exp_idx}"
    base_options = ["Versão gerada pela IA"]
    if consolidated:
        base_options.append("Versão consolidada sugerida")

    col_edit, col_out = st.columns(2, gap="medium", vertical_alignment="top")

    selected_items: list[str] = []
    decisions: list[tuple[bool, str]] = []

    with col_edit:
        with st.container(border=True, key=f"card_rev_items_{key_base}"):
            st.markdown(
                """
                <div class="section-eyebrow">Curadoria do Auditor</div>
                <div class="section-heading">Edição dos Resultados Esperados</div>
                <div class="section-desc">
                    Marque os itens que deseja manter, ajuste a redação ou acrescente novos pontos.
                </div>
                """,
                unsafe_allow_html=True,
            )

            if len(base_options) > 1:
                chosen_base = st.segmented_control(
                    "Base inicial para revisão",
                    options=base_options,
                    default=base_options[0],
                    key=f"{key_base}_base",
                    label_visibility="collapsed",
                )
                chosen_base = chosen_base or base_options[0]
            else:
                chosen_base = base_options[0]

            base_slug = "cons" if chosen_base == "Versão consolidada sugerida" else "gen"
            default_items = consolidated if base_slug == "cons" else [it["texto"] for it in generated.get("itens", [])]

            intro_text = st.text_input(
                "Frase de abertura",
                value=generated.get("introducao", "Espera-se, ao final da auditoria:"),
                key=f"{key_base}_{base_slug}_intro",
            )

            st.caption("Itens propostos")
            for item_idx, text_val in enumerate(default_items):
                col_chk, col_txt = st.columns([0.08, 0.92], vertical_alignment="top")
                with col_chk:
                    keep = st.checkbox(
                        f"Incluir item {item_idx + 1}",
                        value=True,
                        key=f"{key_base}_{base_slug}_keep_{item_idx}",
                        label_visibility="collapsed",
                    )
                with col_txt:
                    est_height = max(68, min(160, 26 + (len(text_val) // 58 + 1) * 22))
                    edited = st.text_area(
                        f"Texto do item {item_idx + 1}",
                        value=text_val,
                        height=est_height,
                        key=f"{key_base}_{base_slug}_txt_{item_idx}",
                        label_visibility="collapsed",
                    )
                decisions.append((keep, edited))
                if keep and edited.strip():
                    selected_items.append(edited.strip())

            extra_item = st.text_input(
                "Adicionar item extra (opcional)",
                value="",
                placeholder="Digite um item complementar do auditor e pressione Enter...",
                key=f"{key_base}_{base_slug}_extra",
            ).strip()
            if extra_item:
                selected_items.append(extra_item)

    live_stats = compute_auditor_assertiveness(default_items, decisions)
    saved_review = result.get("auditor_review")

    with col_out:
        with st.container(border=True, key=f"card_rev_assert_{key_base}"):
            saved_badge = (
                f'<span class="status-chip status-chip-ok">● Registrada ({saved_review["taxa_assertividade"]:.0f}%)</span>'
                if saved_review and saved_review.get("total", 0) > 0
                else '<span class="status-chip status-chip-neutral">Não registrada</span>'
            )
            st.markdown(
                f"""
                <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                    <div class="section-eyebrow" style="margin-bottom:0;">Avaliação do Auditor</div>
                    {saved_badge}
                </div>
                <div class="assert-summary">
                    <span class="assert-score">{live_stats['taxa_assertividade']:.0f}%</span>
                    <span class="assert-sub">{live_stats['aprovados']} de {live_stats['total']} itens aprovados</span>
                </div>
                <div class="assert-breakdown">
                    <strong>{live_stats['aprovados_sem_edicao']}</strong> sem edição ({live_stats['taxa_sem_edicao']:.0f}%)
                    &nbsp;·&nbsp;
                    <strong>{live_stats['aprovados_com_edicao']}</strong> com ajuste
                    &nbsp;·&nbsp;
                    <strong>{live_stats['descartados']}</strong> descartado(s)
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button(
                "Registrar avaliação",
                icon=":material/fact_check:",
                width="stretch",
                type="primary",
                key=f"{key_base}_register_review",
                disabled=live_stats["total"] == 0,
            ):
                result["auditor_review"] = {
                    **live_stats,
                    "base": chosen_base,
                    "revisado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
                    "itens_finais": list(selected_items),
                }
                saved_path = _save_current_results_to_disk(
                    st.session_state.get("results", [result]),
                    source_name,
                )
                st.session_state["pending_toast"] = (
                    f"Avaliação registrada e salva ({live_stats['taxa_assertividade']:.0f}% · {saved_path.name}).",
                    ":material/fact_check:",
                )
                st.rerun()

        st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)

        # --- Card 2: Avaliação Independente (IA Juiz) ---
        with st.container(border=True, key=f"card_rev_judge_{key_base}"):
            judge_data = result.get("ai_judge")
            gen_model = result.get("model", "")
            preferred_judges = [m for m in ("gemini-2.5-pro", "gemini-2.5-flash", "gemini-3.6-flash") if m != gen_model]
            judge_options = list(dict.fromkeys(preferred_judges + SUGGESTED_MODELS))
            default_judge = judge_data.get("judge_model") if judge_data else judge_options[0]
            default_judge_idx = judge_options.index(default_judge) if default_judge in judge_options else 0

            judge_badge = (
                f'<span class="status-chip status-chip-ok">● {html.escape(judge_data.get("judge_model", "IA"))}</span>'
                if judge_data and judge_data.get("nota_geral") is not None
                else '<span class="status-chip status-chip-neutral">Sob demanda</span>'
            )
            st.markdown(
                f'<div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem; margin-bottom:0.35rem;">'
                f'<div class="section-eyebrow" style="margin-bottom:0;">Avaliação Independente (IA Juiz)</div>'
                f'{judge_badge}'
                f'</div>',
                unsafe_allow_html=True,
            )

            if judge_data and judge_data.get("nota_geral") is not None:
                c_esp = judge_data.get("especificidade", {})
                c_ade = judge_data.get("aderencia_objetivo", {})
                c_fun = judge_data.get("fundamentacao", {})
                c_cla = judge_data.get("clareza", {})
                st.markdown(
                    f'<div class="assert-summary">'
                    f'<span class="assert-score">{judge_data["nota_geral"]}%</span>'
                    f'<span class="assert-sub">Avaliado em {html.escape(judge_data.get("evaluated_at", ""))} ({judge_data.get("duration_seconds", 0):.1f}s)</span>'
                    f'</div>'
                    f'<div class="assert-breakdown">'
                    f'Especificidade <strong>{c_esp.get("nota", 0)}%</strong> · '
                    f'Aderência <strong>{c_ade.get("nota", 0)}%</strong> · '
                    f'Fundamentação <strong>{c_fun.get("nota", 0)}%</strong> · '
                    f'Clareza <strong>{c_cla.get("nota", 0)}%</strong>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                if judge_data.get("parecer_geral"):
                    st.write(judge_data["parecer_geral"])

                with st.expander("Ver detalhamento dos critérios", expanded=False):
                    for label_c, crit in (
                        ("Especificidade ao objeto", c_esp),
                        ("Aderência ao objetivo", c_ade),
                        ("Fundamentação e evidências", c_fun),
                        ("Clareza e redação", c_cla),
                    ):
                        nota_c = int(crit.get("nota", 0))
                        st.progress(min(max(nota_c, 0), 100) / 100, text=f"{label_c}: {nota_c}%")
                        if crit.get("justificativa"):
                            st.caption(crit["justificativa"])

                    if judge_data.get("pontos_fortes"):
                        st.markdown("**Pontos fortes**")
                        for pf in judge_data["pontos_fortes"]:
                            st.markdown(f"- {pf}")
                    if judge_data.get("pontos_melhoria"):
                        st.markdown("**Pontos de melhoria**")
                        for pm in judge_data["pontos_melhoria"]:
                            st.markdown(f"- {pm}")
            else:
                st.caption(
                    "Acione um modelo avaliador separado para dar uma nota de 0 a 100% em "
                    "especificidade, aderência ao objetivo, fundamentação e clareza (1 chamada extra à API)."
                )

            api_key_now = st.session_state.get("api_key", "").strip()
            j_col_sel, j_col_btn = st.columns([1.15, 1], vertical_alignment="bottom")
            with j_col_sel:
                selected_judge = st.selectbox(
                    "Modelo avaliador",
                    options=judge_options,
                    index=default_judge_idx,
                    key=f"{key_base}_judge_model",
                )
            with j_col_btn:
                btn_judge_label = "Reavaliar com IA" if judge_data else "Iniciar avaliação com IA"
                run_judge_clicked = st.button(
                    btn_judge_label,
                    icon=":material/psychology:",
                    width="stretch",
                    type="primary",
                    key=f"{key_base}_run_judge",
                    disabled=not api_key_now,
                )

            if not api_key_now:
                st.caption("Configure sua chave Gemini em **Configurações** para habilitar a avaliação com IA.")

            if run_judge_clicked and api_key_now:
                with st.spinner(f"Agente avaliador ({selected_judge}) revisando o experimento..."):
                    try:
                        judge_res = run_judge_evaluation(
                            result_data=data,
                            api_key=api_key_now,
                            judge_model=selected_judge,
                            evidence_check=result.get("evidence_check"),
                        )
                        result["ai_judge"] = judge_res
                        saved_path = _save_current_results_to_disk(
                            st.session_state.get("results", [result]),
                            source_name,
                        )
                        st.session_state["pending_toast"] = (
                            f"Avaliação com IA salva ({selected_judge}: {judge_res['nota_geral']}% · {saved_path.name}).",
                            ":material/psychology:",
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Falha na avaliação com IA ({selected_judge}): {exc}")

        st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)

        with st.container(border=True, key=f"card_rev_export_{key_base}"):
            st.markdown(
                """
                <div class="section-eyebrow">Entrega</div>
                <div class="section-heading">Prévia & Exportação</div>
                """,
                unsafe_allow_html=True,
            )

            include_notes = st.checkbox(
                "Incluir inconsistências e observações nos arquivos (.docx e .md)",
                value=True,
                key=f"{key_base}_include_notes",
            )

            plain_text = build_plain_text_section(intro_text, selected_items)
            md_text = build_markdown_export(
                source_name=source_name,
                experiment_name=result["experiment"],
                model_name=result.get("model", ""),
                data=data,
                intro_text=intro_text,
                selected_items=selected_items,
                include_notes=include_notes,
            )
            docx_bytes = build_docx_export(
                source_name=source_name,
                experiment_name=result["experiment"],
                model_name=result.get("model", ""),
                data=data,
                intro_text=intro_text,
                selected_items=selected_items,
                include_notes=include_notes,
            )

            st.code(plain_text or "(Nenhum item selecionado)", language="markdown")

            file_slug = _slugify(f"{source_name}_exp{exp_idx + 1}")
            st.download_button(
                "Baixar Word (.docx)",
                icon=":material/description:",
                data=docx_bytes,
                file_name=f"resultados_esperados_{file_slug}.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                type="primary",
                width="stretch",
                disabled=not selected_items,
            )
            col_md, col_json = st.columns(2, gap="small")
            with col_md:
                st.download_button(
                    "Markdown (.md)",
                    icon=":material/download:",
                    data=md_text,
                    file_name=f"resultados_esperados_{file_slug}.md",
                    mime="text/markdown",
                    width="stretch",
                    disabled=not selected_items,
                )
            with col_json:
                st.download_button(
                    "JSON",
                    icon=":material/download:",
                    data=json.dumps(result, ensure_ascii=False, indent=2),
                    file_name=f"experimento_{file_slug}.json",
                    mime="application/json",
                    width="stretch",
                )


def _render_experiment_tab(result: dict, source_name: str, exp_idx: int, run_id: int) -> None:
    params = result.get("parameters") or {}
    params_str = " · ".join(f"{k}={v}" for k, v in params.items()) or "padrão"

    saved_review = result.get("auditor_review")
    review_chip = (
        f'<span class="status-chip status-chip-info">Auditor: {saved_review["taxa_assertividade"]:.0f}% ({saved_review["aprovados"]}/{saved_review["total"]})</span>'
        if saved_review and saved_review.get("total", 0) > 0
        else ""
    )
    saved_judge = result.get("ai_judge")
    judge_chip = (
        f'<span class="status-chip status-chip-neutral">IA Juiz: {saved_judge["nota_geral"]}%</span>'
        if saved_judge and saved_judge.get("nota_geral") is not None
        else ""
    )
    status_cls = "status-chip-danger" if result.get("error") else "status-chip-ok"
    status_txt = "✕ Falha na execução" if result.get("error") else f"✓ Concluído em {result.get('duration_seconds', 0):.1f}s"
    status_chip = f'<span class="status-chip {status_cls}">{status_txt}</span>'

    st.markdown(
        f'<div class="exp-header">'
        f'<div>'
        f'<div class="exp-title">{html.escape(result["experiment"])}</div>'
        f'<div class="exp-meta">Modelo <code>{html.escape(result.get("model", ""))}</code> · Parâmetros: <code>{html.escape(params_str)}</code></div>'
        f'</div>'
        f'<div style="display:flex; align-items:center; gap:0.45rem; flex-wrap:wrap;">{review_chip}{judge_chip}{status_chip}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    if result.get("error"):
        err_text = str(result["error"])
        exec_time = result.get("executed_at")
        attempts = result.get("attempts", 1)
        meta_parts = []
        if exec_time:
            meta_parts.append(f"Executado às {exec_time}")
        if attempts > 1:
            meta_parts.append(f"{attempts} tentativas realizadas")
        if meta_parts:
            st.caption(" · ".join(meta_parts))

        if "503" in err_text or "UNAVAILABLE" in err_text:
            st.warning(
                "A API Gemini retornou **503 UNAVAILABLE** (pico temporário de demanda neste modelo). "
                "O app tentou automaticamente novamente sem sucesso. Aguarde alguns instantes ou selecione outro modelo "
                "(por exemplo, `gemini-2.5-flash`) na tela **Configurações**."
            )
        st.error(err_text)
        return

    data = result["data"]
    generated = data["resultado_esperado_gerado"]
    items = generated.get("itens", [])
    ev_check = result.get("evidence_check") or {}
    ev_total = ev_check.get("total", 0)
    ev_ver = ev_check.get("verificadas", 0)
    ev_pct = f"{(ev_ver / ev_total * 100):.0f}%" if ev_total else "—"

    diag_list = data.get("diagnostico_secoes", [])
    sec_present = sum(1 for s in diag_list if s.get("status") == "presente")
    sec_total = len(diag_list)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Itens Gerados", len(items))
    k2.metric("Evidências Verificadas", ev_pct, delta=f"{ev_ver}/{ev_total} trechos" if ev_total else None, delta_color="off")
    k3.metric("Seções Completas", f"{sec_present}/{sec_total}" if sec_total else "—")
    k4.metric("Tempo de Execução", f"{result.get('duration_seconds', 0):.1f}s")

    st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)

    diag_label = f"Diagnóstico ({sec_present}/{sec_total})" if sec_total else "Diagnóstico"
    tab_results, tab_diag, tab_compare, tab_export, tab_json = st.tabs(
        [
            "Resultados Esperados",
            diag_label,
            "Comparação × Original",
            "Revisão & Exportação",
            "JSON",
        ]
    )

    with tab_results:
        render_context_cards(data.get("objeto_da_auditoria", ""), data.get("objetivo", ""))

        col_items, col_notes = st.columns(2, gap="medium", vertical_alignment="top")
        with col_items:
            st.markdown("##### Resultados Esperados Gerados")
            intro = generated.get("introducao", "")
            if intro:
                st.markdown(f'<div class="intro-callout">{html.escape(intro)}</div>', unsafe_allow_html=True)

            for idx_item, item in enumerate(items, start=1):
                evidences = item.get("evidencias", [])
                total_item_ev = len(evidences)
                verified_item_ev = sum(1 for ev in evidences if ev.get("verificada"))

                with st.container(border=True, key=f"card_res_item_{run_id}_{exp_idx}_{idx_item}"):
                    st.markdown(f"**{idx_item}. {item['texto']}**")

                    meta_col1, meta_col2 = st.columns([1.2, 1], vertical_alignment="center")
                    with meta_col1:
                        if total_item_ev == 0:
                            st.badge("Sem evidências citadas", icon=":material/warning:", color="orange")
                        elif verified_item_ev == total_item_ev:
                            st.badge(
                                f"{verified_item_ev}/{total_item_ev} evidências verificadas",
                                icon=":material/check_circle:",
                                color="green",
                            )
                        elif verified_item_ev > 0:
                            st.badge(
                                f"{verified_item_ev}/{total_item_ev} verificadas ({total_item_ev - verified_item_ev} não encontrada)",
                                icon=":material/warning:",
                                color="orange",
                            )
                        else:
                            st.badge(
                                f"0/{total_item_ev} verificadas — conferir",
                                icon=":material/error:",
                                color="red",
                            )

                    with meta_col2:
                        with st.popover("Ver fundamentação", width="stretch"):
                            st.markdown("**Fundamentação**")
                            st.write(item.get("fundamentacao", ""))
                            if evidences:
                                st.markdown("**Evidências literais no documento**")
                                for ev in evidences:
                                    mark = (
                                        ":material/check_circle: verificada no texto"
                                        if ev.get("verificada")
                                        else ":material/warning: trecho não localizado literalmente"
                                    )
                                    st.markdown(f"> {ev.get('trecho', '')}  \n_{ev.get('local', '')}_ — {mark}")

        with col_notes:
            with st.container(border=True, key=f"card_inc_{run_id}_{exp_idx}"):
                st.markdown("##### Possíveis Inconsistências")
                issues = data.get("inconsistencias") or []
                if issues:
                    for issue in issues:
                        st.warning(issue)
                else:
                    st.caption("Nenhuma inconsistência explicitamente apontada pelo modelo.")

            st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)

            with st.container(border=True, key=f"card_obs_{run_id}_{exp_idx}"):
                st.markdown("##### Observações para Validação Humana")
                notes = data.get("observacoes") or []
                if notes:
                    for note in notes:
                        st.info(note)
                else:
                    st.caption("Nenhuma observação adicional registrada pelo modelo.")

    with tab_diag:
        if sec_total:
            ratio = sec_present / sec_total
            st.progress(ratio, text=f"Completude plena: {sec_present} de {sec_total} seções ({ratio * 100:.0f}%)")

        status_filter = st.pills(
            "Filtrar por status",
            options=list(_STATUS_FILTER_MAP.keys()),
            default="Todas",
            key=f"diag_filter_{run_id}_{exp_idx}",
            label_visibility="collapsed",
        )
        status_filter = status_filter or "Todas"
        target_status = _STATUS_FILTER_MAP[status_filter]

        filtered_diag = [
            sec for sec in diag_list
            if target_status is None or sec.get("status") == target_status
        ]
        if not filtered_diag:
            st.caption("Nenhuma seção encontrada para este filtro.")
        else:
            d_left, d_right = st.columns(2, gap="medium")
            for idx_sec, sec in enumerate(filtered_diag):
                target_col = d_left if idx_sec % 2 == 0 else d_right
                with target_col:
                    render_diagnostic_row(
                        secao=sec.get("secao", ""),
                        status=sec.get("status", ""),
                        observacao=sec.get("observacao", ""),
                    )

    with tab_compare:
        _render_comparison_section(
            comparison=data.get("comparacao"),
            original=data.get("resultado_esperado_original"),
            key_prefix=f"{run_id}_{exp_idx}",
        )

    with tab_export:
        _render_revision_export_tab(result=result, source_name=source_name, exp_idx=exp_idx, run_id=run_id)

    with tab_json:
        st.json(data)


def _render_results_dashboard(results: list[dict], source_name: str, run_id: int) -> None:
    show_input = st.session_state.get("show_input_panel", False)
    if show_input:
        st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)

    output_payload = {
        "arquivo_origem": source_name,
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "experimentos": results,
    }
    output_json_str = json.dumps(output_payload, ensure_ascii=False, indent=2)

    hdr_left, hdr_actions = st.columns([1.8, 1.2], gap="large", vertical_alignment="bottom")
    with hdr_left:
        st.markdown(
            f"""
            <div class="section-eyebrow">Painel Analítico</div>
            <div class="section-heading">
                Resultados da Análise — {html.escape(source_name or "Documento")}
            </div>
            """,
            unsafe_allow_html=True,
        )
    with hdr_actions:
        act_new, act_save, act_dl = st.columns(3, gap="small")
        with act_new:
            if st.button("Nova análise", icon=":material/add:", width="stretch", type="secondary"):
                st.session_state.pop("results", None)
                st.session_state.pop("source_name", None)
                st.session_state.pop("loaded_from_history", None)
                st.session_state.pop("active_doc_hash", None)
                if not _is_analysis_running():
                    st.session_state.pop("analysis_job", None)
                st.session_state["show_input_panel"] = True
                st.rerun()
        with act_save:
            if st.button("Salvar", icon=":material/save:", width="stretch", type="secondary"):
                target_path = _save_current_results_to_disk(results, source_name)
                st.toast(f"Salvo em resultados/{target_path.name}", icon=":material/save:")
        with act_dl:
            st.download_button(
                "Baixar JSON",
                icon=":material/download:",
                data=output_json_str,
                file_name=f"resultados_{_slugify(source_name)}.json",
                mime="application/json",
                width="stretch",
            )

    st.markdown("<div style='height:0.4rem'></div>", unsafe_allow_html=True)

    # Single top-level selector (no nested tabs, no duplicated KPI rows)
    selector_options = ["Visão Geral"]
    for idx, r in enumerate(results, start=1):
        model_short = r.get("model", f"Exp {idx}")
        suffix = " (Erro)" if r.get("error") else ""
        selector_options.append(f"Exp {idx} · {model_short}{suffix}")

    default_selection = selector_options[1] if len(results) == 1 else selector_options[0]
    selected_view = st.segmented_control(
        "Selecionar visão da análise",
        options=selector_options,
        default=default_selection,
        key=f"dashboard_scope_{run_id}",
        label_visibility="collapsed",
    )
    selected_view = selected_view or default_selection

    st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)

    if selected_view == "Visão Geral":
        total_exps = len(results)
        ok_results = [r for r in results if not r.get("error") and r.get("data")]
        total_time = sum(r.get("duration_seconds", 0.0) for r in results)

        best_ev_pct = None
        best_ev_detail = None
        for r in ok_results:
            ev = r.get("evidence_check") or {}
            if ev.get("total", 0) > 0:
                pct = ev["verificadas"] / ev["total"] * 100
                if best_ev_pct is None or pct > best_ev_pct:
                    best_ev_pct = pct
                    best_ev_detail = f"{ev['verificadas']}/{ev['total']} trechos"

        avg_present = None
        sec_total_ref = 0
        if ok_results:
            present_counts = [
                sum(1 for s in r["data"].get("diagnostico_secoes", []) if s.get("status") == "presente")
                for r in ok_results
            ]
            sec_total_ref = len(ok_results[0]["data"].get("diagnostico_secoes", []))
            avg_present = round(sum(present_counts) / len(present_counts))

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Experimentos Concluídos", f"{len(ok_results)}/{total_exps}")
        m2.metric(
            "Melhor Verificação de Evidências",
            f"{best_ev_pct:.0f}%" if best_ev_pct is not None else "—",
            delta=best_ev_detail,
            delta_color="off",
        )
        m3.metric(
            "Completude Média do Doc.",
            f"{avg_present}/{sec_total_ref}" if avg_present is not None and sec_total_ref else "—",
            delta="seções presentes" if sec_total_ref else None,
            delta_color="off",
        )
        m4.metric("Tempo Total", f"{total_time:.1f}s")

        st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)

        with st.container(border=True, key=f"card_overview_cmp_{run_id}"):
            st.markdown("##### Comparativo entre Experimentos")
            df_cmp = compare_results(results)
            st.dataframe(
                df_cmp,
                width="stretch",
                hide_index=True,
                column_config={
                    "Tempo (s)": st.column_config.NumberColumn(format="%.1f s"),
                },
            )
            st.caption(
                "**Evidências verificadas**: quantidade de trechos literais citados pela IA que foram confirmados no documento "
                "(percentuais baixos indicam risco de alucinação ou paráfrase excessiva)."
            )
    else:
        exp_idx = selector_options.index(selected_view) - 1
        _render_experiment_tab(
            result=results[exp_idx],
            source_name=source_name,
            exp_idx=exp_idx,
            run_id=run_id,
        )


def _start_background_analysis(
    full_text: str,
    source_name: str,
    doc_hash: str,
    api_key: str,
    active_experiments: list[dict],
) -> None:
    """Inicia a análise em thread em segundo plano, sobrevivendo à troca de tela."""
    experiments_snapshot = copy.deepcopy(active_experiments)
    job = {
        "status": "running",
        "source_name": source_name,
        "doc_hash": doc_hash,
        "total": len(experiments_snapshot),
        "progress": 0.0,
        "current_text": "Preparando envio do documento...",
        "logs": [],
        "results": None,
        "error": None,
        "notified": False,
        "lock": threading.Lock(),
    }

    def _worker() -> None:
        def _on_start(idx: int, total: int, exp: dict) -> None:
            with job["lock"]:
                job["progress"] = (idx - 1) / total
                job["current_text"] = f"Executando {idx}/{total}: {exp['model']}..."
                job["logs"].append(
                    f":material/hourglass_top: **[{idx}/{total}]** Iniciando **{exp['name']}** (`{exp['model']}`)..."
                )

        def _on_retry(
            idx: int,
            total: int,
            exp: dict,
            next_attempt: int,
            max_attempts: int,
            wait_seconds: int,
        ) -> None:
            with job["lock"]:
                job["progress"] = (idx - 1) / total
                job["current_text"] = (
                    f"Modelo ocupado — nova tentativa {next_attempt}/{max_attempts} em {wait_seconds}s..."
                )
                job["logs"].append(
                    f":material/sync: **[{idx}/{total}]** Modelo `{exp['model']}` sobrecarregado (503/429). "
                    f"Tentativa **{next_attempt}/{max_attempts}** em {wait_seconds}s..."
                )

        def _on_complete(idx: int, total: int, res: dict) -> None:
            if res.get("data"):
                res["evidence_check"] = check_evidences(res["data"], full_text)
                ev = res["evidence_check"]
                line = (
                    f":material/check_circle: **[{idx}/{total}]** **{res['experiment']}** concluído em "
                    f"**{res.get('duration_seconds', 0):.1f}s** — evidências verificadas: "
                    f"**{ev['verificadas']}/{ev['total']}**."
                )
            else:
                attempts = res.get("attempts", 1)
                line = (
                    f":material/error: **[{idx}/{total}]** **{res['experiment']}** falhou após "
                    f"{attempts} tentativa(s) ({res.get('duration_seconds', 0):.1f}s)."
                )
            with job["lock"]:
                job["progress"] = idx / total
                job["current_text"] = f"Progresso: {idx}/{total} concluídos"
                job["logs"].append(line)

        try:
            results = run_experiments(
                document_text=full_text,
                api_key=api_key,
                experiments=experiments_snapshot,
                on_experiment_start=_on_start,
                on_experiment_retry=_on_retry,
                on_experiment_complete=_on_complete,
            )
            with job["lock"]:
                job["results"] = results
                job["progress"] = 1.0
                job["status"] = "done"
        except Exception as exc:
            with job["lock"]:
                job["error"] = f"{type(exc).__name__}: {exc}"
                job["progress"] = 1.0
                job["status"] = "error"

    st.session_state.pop("results", None)
    st.session_state.pop("loaded_from_history", None)
    st.session_state["analysis_job"] = job
    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()


def _is_analysis_running() -> bool:
    job = st.session_state.get("analysis_job")
    if not job:
        return False
    with job["lock"]:
        return job["status"] == "running"


@st.fragment(run_every="1s")
def _poll_background_analysis(compact: bool = False) -> None:
    """Monitora a execução em segundo plano e notifica a conclusão em qualquer tela."""
    job = st.session_state.get("analysis_job")
    if not job:
        return

    with job["lock"]:
        status = job["status"]
        notified = job["notified"]
        source_name = job["source_name"]
        doc_hash = job["doc_hash"]
        total = job["total"]
        progress = job["progress"]
        current_text = job["current_text"]
        logs = list(job["logs"])
        results = job["results"]
        error = job["error"]

    if status == "running":
        if compact:
            with st.container(border=True, key="card_bg_running_banner"):
                st.markdown(f"**Análise em andamento em segundo plano** — `{source_name}`")
                st.progress(progress, text=current_text)
        else:
            with st.status(
                f"Executando {total} experimento(s) em segundo plano — {source_name}",
                expanded=True,
            ):
                st.progress(progress, text=current_text)
                for line in logs:
                    st.write(line)
        return

    if not notified:
        with job["lock"]:
            job["notified"] = True

        if status == "done" and results is not None:
            st.session_state["results"] = results
            st.session_state["source_name"] = source_name
            st.session_state["active_doc_hash"] = doc_hash
            st.session_state.pop("loaded_from_history", None)
            st.session_state["run_id"] += 1
            st.session_state["show_input_panel"] = False

            ok_count = sum(1 for r in results if not r.get("error"))
            if ok_count > 0:
                st.session_state["pending_toast"] = (
                    f"Análise finalizada ({ok_count}/{len(results)} experimento(s)) — {source_name}",
                    ":material/check_circle:",
                )
            else:
                st.session_state["pending_toast"] = (
                    f"Análise finalizada com erro — {source_name}",
                    ":material/error:",
                )
        else:
            st.session_state["pending_toast"] = (
                f"Falha ao executar análise: {error or 'erro desconhecido'}",
                ":material/error:",
            )

        st.rerun(scope="app")


def _render_analysis_view() -> None:
    api_key = st.session_state.get("api_key", "").strip()
    experiments_cfg = st.session_state["experiments_config"]
    active_experiments = [e for e in experiments_cfg if e.get("enabled", True)]
    is_running = _is_analysis_running()

    has_results = "results" in st.session_state
    show_input = (not has_results) or st.session_state.get("show_input_panel", True) or is_running

    if show_input:
        render_page_header(
            breadcrumb="Auditoria Interna / Entendimento do Objeto",
            title="Analisador de Documentos",
            subtitle="Redação fundamentada da seção Resultados Esperados, diagnóstico de completude e comparação de modelos.",
        )

        col_input, col_cfg = st.columns([1.8, 1], gap="large", vertical_alignment="top")
        with col_input:
            full_text, source_name = _render_document_input()

            doc_hash = ""
            if source_name and full_text:
                doc_hash = hashlib.sha256(f"{source_name}:{full_text}".encode("utf-8")).hexdigest()
                prev_hash = st.session_state.get("active_doc_hash")
                if prev_hash is not None and prev_hash != doc_hash and not is_running:
                    st.session_state.pop("results", None)
                    st.session_state.pop("loaded_from_history", None)
                    st.toast("Novo documento detectado — resultados anteriores limpos.", icon=":material/sync:")
                if not is_running:
                    st.session_state["active_doc_hash"] = doc_hash

                n_active = len(active_experiments)
                can_run = bool(api_key) and n_active > 0 and not is_running
                if is_running:
                    btn_label = "Análise em andamento em segundo plano..."
                elif n_active > 0:
                    btn_label = f"Executar análise ({n_active} experimento{'s' if n_active != 1 else ''})"
                else:
                    btn_label = "Ative ao menos 1 experimento em Configurações"

                st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)
                run_clicked = st.button(
                    btn_label,
                    icon=":material/hourglass_top:" if is_running else ":material/play_arrow:",
                    type="primary",
                    width="stretch",
                    disabled=not can_run,
                )
                if not api_key:
                    st.caption("Informe sua chave Gemini na tela **Configurações** para habilitar a execução.")
            else:
                run_clicked = False

        with col_cfg:
            _render_active_config_card(api_key=api_key, experiments_cfg=experiments_cfg)

        if run_clicked and source_name and full_text and not is_running:
            _start_background_analysis(
                full_text=full_text,
                source_name=source_name,
                doc_hash=doc_hash,
                api_key=api_key,
                active_experiments=active_experiments,
            )
            st.rerun()

    job = st.session_state.get("analysis_job")
    if job:
        with job["lock"]:
            needs_poll = job["status"] == "running" or not job["notified"]
            job_error = job["error"] if job["status"] == "error" else None
        if needs_poll:
            _poll_background_analysis(compact=False)
        elif job_error:
            st.error(f"Falha na análise: {job_error}")

    if "results" in st.session_state:
        _render_results_dashboard(
            results=st.session_state["results"],
            source_name=st.session_state.get("source_name") or "Documento",
            run_id=st.session_state["run_id"],
        )


def run_app() -> None:
    page_icon = str(FAVICON_PATH) if FAVICON_PATH.is_file() else ":material/description:"
    st.set_page_config(
        page_title="AuditLens AI — Analisador de Documentos",
        page_icon=page_icon,
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _init_session_state()
    theme_mode = "light" if _is_cloud_environment() else st.session_state.get("theme_mode", "light")
    if not _is_cloud_environment() and apply_native_theme(theme_mode):
        # O tema nativo só chega ao navegador na próxima execução do script.
        st.rerun()
    inject_saas_styles(theme_mode=theme_mode)

    pending_toast = st.session_state.pop("pending_toast", None)
    if pending_toast:
        msg, icon = pending_toast
        st.toast(msg, icon=icon)

    _render_sidebar()

    current_view = st.session_state["current_view"]
    if current_view != "analysis":
        job = st.session_state.get("analysis_job")
        if job:
            with job["lock"]:
                needs_poll = job["status"] == "running" or not job["notified"]
            if needs_poll:
                _poll_background_analysis(compact=True)

    if current_view == "settings":
        _render_settings_view()
    elif current_view == "history":
        _render_history_view()
    else:
        _render_analysis_view()


if __name__ == "__main__":
    run_app()
