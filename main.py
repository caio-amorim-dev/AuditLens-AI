import base64
import copy
import hashlib
import html
import json
import os
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path

import streamlit as st

from ai_processor import run_experiments, run_judge_evaluation
from config import EXPERIMENTS, SUGGESTED_MODELS
from document_reader import SUPPORTED_EXTENSIONS, read_document
from evaluator import check_evidences, compare_results, compute_auditor_assertiveness
from exporter import build_docx_export, build_markdown_export, build_plain_text_section
from telemetry import build_metric_event, send_quality_metrics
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
    if "anon_session_id" not in st.session_state:
        st.session_state["anon_session_id"] = uuid.uuid4().hex[:8]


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


def _extract_entry_title(payload: dict, fallback_name: str) -> str:
    """Retorna o título do card no histórico priorizando Objeto da auditoria -> Objetivo -> Origem."""
    exps = payload.get("experimentos") or []
    for r in exps:
        if isinstance(r, dict) and isinstance(r.get("data"), dict):
            obj = (r["data"].get("objeto_da_auditoria") or "").strip()
            if obj:
                return obj
    for r in exps:
        if isinstance(r, dict) and isinstance(r.get("data"), dict):
            goal = (r["data"].get("objetivo") or "").strip()
            if goal:
                return goal
    origin = (payload.get("arquivo_origem") or "").strip()
    if origin and origin.lower() != "texto colado":
        return origin
    return origin or fallback_name


def _extract_review_breakdown(result: dict) -> dict:
    """Extrai itens mantidos, editados, descartados e adicionados (compatível com JSONs antigos e novos)."""
    data = result.get("data") or {}
    generated_items = [
        (it.get("texto") or "").strip()
        for it in (data.get("resultado_esperado_gerado") or {}).get("itens", [])
        if (it.get("texto") or "").strip()
    ]
    review = result.get("auditor_review")
    if not isinstance(review, dict):
        return {
            "has_review": False,
            "generated_items": generated_items,
            "mantidos_sem_edicao": [],
            "editados": [],
            "descartados": [],
            "adicionados": [],
        }

    # Formato detalhado (novo)
    if any(
        k in review
        for k in ("itens_mantidos_sem_edicao", "itens_editados", "itens_descartados", "itens_adicionados")
    ):
        return {
            "has_review": True,
            "generated_items": generated_items,
            "mantidos_sem_edicao": list(review.get("itens_mantidos_sem_edicao") or []),
            "editados": list(review.get("itens_editados") or []),
            "descartados": list(review.get("itens_descartados") or []),
            "adicionados": list(review.get("itens_adicionados") or []),
        }

    # Fallback para JSONs salvos antes do formato detalhado
    final_items = [s.strip() for s in (review.get("itens_finais") or []) if isinstance(s, str) and s.strip()]
    gen_norm = {re.sub(r"\s+", " ", g.lower()): g for g in generated_items}
    final_norm = {re.sub(r"\s+", " ", f.lower()): f for f in final_items}

    mantidos = [g for k, g in gen_norm.items() if k in final_norm]
    descartados = [g for k, g in gen_norm.items() if k not in final_norm]
    adicionados = [f for k, f in final_norm.items() if k not in gen_norm]
    return {
        "has_review": True,
        "generated_items": generated_items,
        "mantidos_sem_edicao": mantidos,
        "editados": [],
        "descartados": descartados,
        "adicionados": adicionados,
    }


def _render_saved_entry_readonly_summary(
    payload: dict,
    file_name: str,
    entry_idx: int,
) -> None:
    """Exibe o resumo somente leitura de uma análise salva, com botão para retomar/editar."""
    exps = payload.get("experimentos") or []
    if not exps:
        st.caption("Nenhum experimento encontrado nesta análise.")
        return

    model_labels: list[str] = []
    seen_labels: dict[str, int] = {}
    default_idx: int | None = None
    first_ok_idx: int | None = None

    for idx_r, r in enumerate(exps):
        if not isinstance(r, dict):
            continue
        base = r.get("model") or f"Modelo {idx_r + 1}"
        if r.get("error"):
            base = f"{base} (Erro)"
        count = seen_labels.get(base, 0) + 1
        seen_labels[base] = count
        label = f"{base} ({count})" if count > 1 else base
        model_labels.append(label)

        has_eval = bool(r.get("auditor_review") or r.get("ai_judge"))
        if default_idx is None and has_eval and not r.get("error"):
            default_idx = len(model_labels) - 1
        if first_ok_idx is None and not r.get("error") and r.get("data"):
            first_ok_idx = len(model_labels) - 1

    if not model_labels:
        st.caption("Nenhum modelo válido nesta análise.")
        return

    chosen_default_idx = default_idx if default_idx is not None else (first_ok_idx or 0)
    if len(model_labels) > 1:
        selected_label = st.segmented_control(
            "Modelo salvo",
            options=model_labels,
            default=model_labels[chosen_default_idx],
            key=f"hist_summary_model_{entry_idx}",
            label_visibility="collapsed",
        )
        selected_label = selected_label or model_labels[chosen_default_idx]
        sel_idx = model_labels.index(selected_label)
    else:
        sel_idx = 0

    res = exps[sel_idx]
    if res.get("error") or not res.get("data"):
        st.error(f"Este modelo terminou com erro: {res.get('error') or 'sem dados'}")
        return

    data = res["data"]
    objeto = (data.get("objeto_da_auditoria") or "").strip()
    objetivo = (data.get("objetivo") or "").strip()
    if objeto or objetivo:
        render_context_cards(objeto, objetivo)

    # Avaliações (read-only)
    review = res.get("auditor_review")
    judge = res.get("ai_judge")
    ev_col1, ev_col2 = st.columns(2, gap="medium")
    with ev_col1:
        with st.container(border=True, key=f"hist_ro_aud_{entry_idx}_{sel_idx}"):
            if isinstance(review, dict) and review.get("total", 0) > 0:
                st.markdown(
                    f"""
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                        <div class="section-eyebrow" style="margin-bottom:0;">Avaliação do Auditor</div>
                        <span class="status-chip status-chip-ok">● Registrada</span>
                    </div>
                    <div class="assert-summary">
                        <span class="assert-score">{review['taxa_assertividade']:.0f}%</span>
                        <span class="assert-sub">{review.get('aprovados', 0)} de {review.get('total', 0)} itens aprovados</span>
                    </div>
                    <div class="assert-breakdown">
                        <strong>{review.get('aprovados_sem_edicao', 0)}</strong> sem edição
                        &nbsp;·&nbsp;
                        <strong>{review.get('aprovados_com_edicao', 0)}</strong> com ajuste
                        &nbsp;·&nbsp;
                        <strong>{review.get('descartados', 0)}</strong> descartado(s)
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    """
                    <div class="section-eyebrow" style="margin-bottom:0.25rem;">Avaliação do Auditor</div>
                    <div class="section-desc" style="margin:0;">Ainda não registrada para este modelo.</div>
                    """,
                    unsafe_allow_html=True,
                )

    with ev_col2:
        with st.container(border=True, key=f"hist_ro_judge_{entry_idx}_{sel_idx}"):
            if isinstance(judge, dict) and judge.get("nota_geral") is not None:
                j_model = html.escape(judge.get("judge_model", "IA"))
                st.markdown(
                    f"""
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                        <div class="section-eyebrow" style="margin-bottom:0;">Avaliação IA Juiz</div>
                        <span class="status-chip status-chip-info">● {j_model}</span>
                    </div>
                    <div class="assert-summary">
                        <span class="assert-score">{judge['nota_geral']}%</span>
                        <span class="assert-sub">{html.escape(judge.get('evaluated_at', ''))}</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if judge.get("parecer_geral"):
                    st.caption(judge["parecer_geral"])
            else:
                st.markdown(
                    """
                    <div class="section-eyebrow" style="margin-bottom:0.25rem;">Avaliação IA Juiz</div>
                    <div class="section-desc" style="margin:0;">Não executada para este modelo.</div>
                    """,
                    unsafe_allow_html=True,
                )

    # Detalhamento read-only dos itens (gerados, mantidos, editados, adicionados, descartados)
    breakdown = _extract_review_breakdown(res)
    st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)

    if breakdown["has_review"]:
        if breakdown["mantidos_sem_edicao"]:
            st.markdown("**Mantidos sem edição**")
            for item_txt in breakdown["mantidos_sem_edicao"]:
                st.markdown(f":material/check_circle: {item_txt}")

        if breakdown["editados"]:
            st.markdown("**Mantidos com ajuste do auditor**")
            for ed in breakdown["editados"]:
                st.markdown(f":material/edit: {ed.get('editado', '')}")
                if ed.get("original"):
                    st.caption(f"Original da IA: {ed['original']}")

        if breakdown["adicionados"]:
            st.markdown("**Incluídos pelo auditor**")
            for added_txt in breakdown["adicionados"]:
                st.markdown(f":material/add_circle: {added_txt}")

        if breakdown["descartados"]:
            st.markdown("**Desmarcados / descartados**")
            for disc_txt in breakdown["descartados"]:
                st.markdown(f":material/cancel: ~~{disc_txt}~~")
    else:
        st.markdown("**Resultados gerados pela IA** *(somente leitura · ainda não revisados)*")
        for idx_it, item_txt in enumerate(breakdown["generated_items"], start=1):
            st.markdown(f"**{idx_it}.** {item_txt}")

    st.markdown("<div style='height:0.45rem'></div>", unsafe_allow_html=True)
    if st.button(
        "Continuar / Editar na Análise",
        icon=":material/edit:",
        type="primary",
        width="stretch",
        key=f"hist_resume_{entry_idx}_{sel_idx}",
    ):
        st.session_state["results"] = copy.deepcopy(payload["experimentos"])
        st.session_state["source_name"] = payload.get("arquivo_origem") or file_name
        st.session_state["loaded_from_history"] = file_name
        st.session_state["run_id"] += 1
        st.session_state["show_input_panel"] = False
        st.session_state["show_completion_screen"] = False
        _set_view("analysis")
        st.session_state["pending_toast"] = (
            f"Análise retomada: {_extract_entry_title(payload, file_name)}",
            ":material/folder_open:",
        )
        st.rerun()


def _render_history_view() -> None:
    is_cloud = _is_cloud_environment()
    hdr_col, btn_col = st.columns([3.2, 1.4], vertical_alignment="bottom")
    with hdr_col:
        subtitle = (
            "Análises salvas nesta sessão (isoladas por usuário). Consulte o resumo, as avaliações ou retome na aba Análise."
            if is_cloud
            else "Consulte o resumo e as avaliações das análises salvas ou retome para editar e exportar."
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
                    st.session_state["show_completion_screen"] = False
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

    opened_file = st.session_state.get("history_opened_file")

    for idx, entry in enumerate(entries):
        file_path = entry["file_path"]
        file_name = entry["name"]
        raw_text = entry["raw_text"]
        payload = entry["payload"]
        parse_error = entry["parse_error"]
        modified_str = entry["modified_str"]
        size_kb = entry["size_kb"]
        valid_list = isinstance(payload, dict) and isinstance(payload.get("experimentos"), list)
        is_expanded = opened_file == file_name

        with st.container(border=True, key=f"card_hist_{idx}"):
            info_col, act_col = st.columns([2.8, 1.35], vertical_alignment="center")
            with info_col:
                if valid_list:
                    title_text = _extract_entry_title(payload, file_name)
                    exps = payload.get("experimentos") or []
                    ok_exps = sum(1 for r in exps if isinstance(r, dict) and not r.get("error") and r.get("data"))

                    # Badges de porcentagem em destaque logo no card
                    score_chips: list[str] = []
                    for r in exps:
                        if not isinstance(r, dict):
                            continue
                        m_name = html.escape(r.get("model") or "Modelo")
                        aud = r.get("auditor_review")
                        if isinstance(aud, dict) and aud.get("total", 0) > 0:
                            score_chips.append(
                                f'<span class="status-chip status-chip-ok">Auditor: {aud["taxa_assertividade"]:.0f}% · {m_name}</span>'
                            )
                        jdg = r.get("ai_judge")
                        if isinstance(jdg, dict) and jdg.get("nota_geral") is not None:
                            score_chips.append(
                                f'<span class="status-chip status-chip-info">IA Juiz: {jdg["nota_geral"]}% · {m_name}</span>'
                            )
                    if not score_chips:
                        score_chips.append('<span class="status-chip status-chip-neutral">Sem avaliação registrada</span>')

                    st.markdown(f"**{title_text}**")
                    st.markdown(
                        f'<div style="display:flex; flex-wrap:wrap; gap:0.4rem; margin:0.35rem 0 0.25rem 0;">{"".join(score_chips)}</div>',
                        unsafe_allow_html=True,
                    )
                    st.caption(f"{modified_str} · {ok_exps}/{len(exps)} modelo(s) concluído(s) · {size_kb:.1f} KB")
                else:
                    st.markdown(f"**{file_name}**")
                    st.caption(f"Arquivo inválido: {parse_error or 'estrutura JSON inesperada'}")

            with act_col:
                b_view, b_more = st.columns([1.45, 0.85], gap="small")
                with b_view:
                    if st.button(
                        "Fechar" if is_expanded else "Ver resumo",
                        icon=":material/expand_less:" if is_expanded else ":material/visibility:",
                        type="secondary" if is_expanded else "primary",
                        width="stretch",
                        key=f"hist_toggle_{idx}",
                        disabled=not valid_list,
                    ):
                        st.session_state["history_opened_file"] = None if is_expanded else file_name
                        st.rerun()
                with b_more:
                    with st.popover("Opções", icon=":material/more_horiz:", width="stretch"):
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
                        if st.button(
                            "Excluir",
                            icon=":material/delete:",
                            type="secondary",
                            width="stretch",
                            key=f"hist_del_{idx}",
                        ):
                            display_label = _extract_entry_title(payload, file_name) if valid_list else file_name
                            _confirm_delete_saved_analysis(file_path, file_name, display_label)

            if is_expanded and valid_list:
                st.divider()
                _render_saved_entry_readonly_summary(payload=payload, file_name=file_name, entry_idx=idx)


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


def _render_document_input(
    api_key: str,
    active_experiments: list[dict],
    is_running: bool,
) -> tuple[str, str | None, str, int, bool]:
    n_active = len(active_experiments)
    can_run = bool(api_key) and n_active > 0 and not is_running
    if is_running:
        btn_label = "Análise em andamento em segundo plano..."
    elif n_active > 0:
        btn_label = f"Executar análise ({n_active} experimento{'s' if n_active != 1 else ''})"
    else:
        btn_label = "Ative ao menos 1 experimento em Configurações"

    run_clicked = False

    with st.container(border=True, key="card_home_input"):
        st.markdown(
            """
            <div class="section-eyebrow">Documento de Entrada</div>
            <div class="section-heading">Entendimento do Objeto</div>
            <div class="section-desc">
                Preencha o objeto, o objetivo e informações extras da auditoria, envie um PDF pesquisável ou DOCX, ou selecione um arquivo da pasta local.
            </div>
            """,
            unsafe_allow_html=True,
        )

        local_docs_available = bool(_list_local_documents())
        source_options = (
            ["Colar texto", "Enviar arquivo"]
            if (_is_cloud_environment() and not local_docs_available)
            else ["Colar texto", "Enviar arquivo", "Pasta documentos/"]
        )
        source = st.segmented_control(
            "Origem do documento",
            options=source_options,
            default="Colar texto",
            label_visibility="collapsed",
        )
        source = source or "Colar texto"

        full_text = ""
        source_name: str | None = None
        input_mode = "direct" if source == "Colar texto" else "document"
        target_items = int(st.session_state.get("target_items_slider", 5))

        if source == "Colar texto":
            with st.form("form_colar_texto", border=False):
                objeto_input = st.text_area(
                    "1. Objeto da auditoria *",
                    value=st.session_state.get("pasted_objeto", ""),
                    height=90,
                    placeholder="Ex.: Processo de gestão de contratos de tecnologia da informação...",
                )
                objetivo_input = st.text_area(
                    "2. Objetivo da auditoria *",
                    value=st.session_state.get("pasted_objetivo", ""),
                    height=90,
                    placeholder="Ex.: Avaliar a conformidade e a eficiência dos controles internos aplicados...",
                )
                extra_input = st.text_area(
                    "3. Informações extras (opcional)",
                    value=st.session_state.get("pasted_extra", ""),
                    height=150,
                    placeholder="Cole contextualização, riscos, normas, metas, descritivo do processo ou qualquer outra informação relevante...",
                )
                target_items = st.slider(
                    "Quantidade base de resultados esperados",
                    min_value=1,
                    max_value=10,
                    value=target_items,
                    step=1,
                    key="target_items_slider",
                    help="Quantidade desejada como referência. Se não houver conteúdo pertinente para gerar todos, o modelo gerará o máximo adequado.",
                )
                submitted_run = st.form_submit_button(
                    btn_label,
                    icon=":material/hourglass_top:" if is_running else ":material/play_arrow:",
                    type="primary",
                    width="stretch",
                    disabled=not can_run,
                )

            if not api_key:
                st.caption("Informe sua chave Gemini na tela **Configurações** para habilitar a execução.")

            if submitted_run:
                st.session_state["pasted_objeto"] = objeto_input.strip()
                st.session_state["pasted_objetivo"] = objetivo_input.strip()
                st.session_state["pasted_extra"] = extra_input.strip()
                if not st.session_state["pasted_objeto"] or not st.session_state["pasted_objetivo"]:
                    st.warning(
                        "Preencha os campos obrigatórios **Objeto da auditoria** e **Objetivo da auditoria** para executar a análise."
                    )
                else:
                    run_clicked = True

            saved_objeto = (objeto_input if submitted_run else st.session_state.get("pasted_objeto", "")).strip()
            saved_objetivo = (objetivo_input if submitted_run else st.session_state.get("pasted_objetivo", "")).strip()
            saved_extra = (extra_input if submitted_run else st.session_state.get("pasted_extra", "")).strip()
            if saved_objeto and saved_objetivo:
                parts = [
                    f"OBJETO DA AUDITORIA:\n{saved_objeto}",
                    f"OBJETIVO DA AUDITORIA:\n{saved_objetivo}",
                ]
                if saved_extra:
                    parts.append(f"INFORMAÇÕES ADICIONAIS:\n{saved_extra}")
                full_text = "\n\n".join(parts)
                source_name = "Texto colado"

        elif source == "Enviar arquivo":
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
                    return "", None, input_mode, target_items, False
                if not full_text.strip():
                    st.warning(
                        "Não foi possível extrair texto. Este aplicativo não executa OCR; "
                        "utilize um PDF pesquisável, um DOCX ou cole o texto manualmente."
                    )
                    return "", None, input_mode, target_items, False
                source_name = uploaded.name

            st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)
            target_items = st.slider(
                "Quantidade base de resultados esperados",
                min_value=1,
                max_value=10,
                value=target_items,
                step=1,
                key="target_items_slider",
                help="Quantidade desejada como referência. Se não houver conteúdo pertinente para gerar todos, o modelo gerará o máximo adequado.",
            )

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
                        return "", None, input_mode, target_items, False
                    if not full_text.strip():
                        st.warning(f"Não foi possível extrair texto de `{selected_doc.name}`.")
                        return "", None, input_mode, target_items, False
                    source_name = selected_doc.name

            st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)
            target_items = st.slider(
                "Quantidade base de resultados esperados",
                min_value=1,
                max_value=10,
                value=target_items,
                step=1,
                key="target_items_slider",
                help="Quantidade desejada como referência. Se não houver conteúdo pertinente para gerar todos, o modelo gerará o máximo adequado.",
            )

        if source_name and full_text:
            word_count = len(full_text.split())
            char_str = f"{len(full_text):,}".replace(",", ".")
            word_str = f"{word_count:,}".replace(",", ".")
            name_html = (
                ""
                if input_mode == "direct"
                else f'<div class="doc-ready-name">{html.escape(source_name)}</div>'
            )
            st.markdown(
                f'<div class="doc-ready-bar">'
                f'<div class="doc-ready-main">'
                f'{name_html}'
                f'<div class="doc-ready-meta">{char_str} caracteres · ~{word_str} palavras</div>'
                f'</div>'
                f'<span class="status-chip status-chip-ok">● Pronto para análise</span>'
                f'</div>',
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

        if input_mode != "direct" and source_name and full_text:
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

    return full_text, source_name, input_mode, int(target_items), run_clicked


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
    step_key = f"{key_base}_wizard_step"
    draft_key = f"{key_base}_draft"

    base_options = ["Versão gerada pela IA"]
    if consolidated:
        base_options.append("Versão consolidada sugerida")

    if step_key not in st.session_state:
        st.session_state[step_key] = 1
    current_step = int(st.session_state[step_key])

    # Inicializa rascunho persistente entre etapas (sobrevive à troca de etapa do wizard)
    if draft_key not in st.session_state:
        default_gen_items = [it["texto"] for it in generated.get("itens", [])]
        st.session_state[draft_key] = {
            "chosen_base": base_options[0],
            "base_slug": "gen",
            "default_items": default_gen_items,
            "intro_text": generated.get("introducao", "Espera-se, ao final da auditoria:"),
            "decisions": [(True, txt) for txt in default_gen_items],
            "extra_item": "",
            "selected_items": list(default_gen_items),
        }
    draft = st.session_state[draft_key]

    # Indicador visual das 3 etapas
    steps_meta = [
        (1, "1. Revisar itens", "Manter, ajustar ou adicionar"),
        (2, "2. Avaliação", "Auditor e IA Juiz (opcional)"),
        (3, "3. Exportar entrega", "Prévia, Word e Markdown"),
    ]
    step_cards_html = []
    for s_num, s_title, s_sub in steps_meta:
        if s_num < current_step:
            cls = "wizard-step wizard-step-done"
            badge_txt = "✓"
        elif s_num == current_step:
            cls = "wizard-step wizard-step-active"
            badge_txt = str(s_num)
        else:
            cls = "wizard-step"
            badge_txt = str(s_num)
        step_cards_html.append(
            f'<div class="{cls}">'
            f'<span class="wizard-step-num">{badge_txt}</span>'
            f'<div><div class="wizard-step-label">{s_title}</div>'
            f'<div class="wizard-step-sub">{s_sub}</div></div>'
            f'</div>'
        )
    st.markdown(
        f'<div class="wizard-steps">{"".join(step_cards_html)}</div>',
        unsafe_allow_html=True,
    )

    def _register_auditor_review(current_draft: dict) -> tuple[dict, Path]:
        orig_items = current_draft["default_items"]
        decs = current_draft["decisions"]
        stats = compute_auditor_assertiveness(orig_items, decs)

        mantidos_sem_edicao: list[str] = []
        editados: list[dict] = []
        descartados: list[str] = []
        for orig_txt, (kept, edited_txt) in zip(orig_items, decs):
            clean_ed = (edited_txt or "").strip()
            if not kept or not clean_ed:
                descartados.append(orig_txt)
            elif re.sub(r"\s+", " ", clean_ed.lower()) == re.sub(r"\s+", " ", (orig_txt or "").strip().lower()):
                mantidos_sem_edicao.append(clean_ed)
            else:
                editados.append({"original": orig_txt, "editado": clean_ed})

        extra_val = (current_draft.get("extra_item") or "").strip()
        adicionados = [extra_val] if extra_val else []

        result["auditor_review"] = {
            **stats,
            "base": current_draft["chosen_base"],
            "revisado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "intro_final": current_draft.get("intro_text", ""),
            "itens_finais": list(current_draft["selected_items"]),
            "itens_mantidos_sem_edicao": mantidos_sem_edicao,
            "itens_editados": editados,
            "itens_descartados": descartados,
            "itens_adicionados": adicionados,
        }
        saved_path = _save_current_results_to_disk(
            st.session_state.get("results", [result]),
            source_name,
        )
        return stats, saved_path

    # ── ETAPA 1: Curadoria e edição dos itens ───────────────────────────
    if current_step == 1:
        with st.container(border=True, key=f"card_rev_items_{key_base}"):
            st.markdown(
                """
                <div class="section-heading" style="margin-bottom:0.75rem;">Revise e ajuste os Resultados Esperados</div>
                """,
                unsafe_allow_html=True,
            )

            if len(base_options) > 1:
                chosen_base = st.segmented_control(
                    "Base inicial para revisão",
                    options=base_options,
                    default=draft["chosen_base"] if draft["chosen_base"] in base_options else base_options[0],
                    key=f"{key_base}_base",
                    label_visibility="collapsed",
                )
                chosen_base = chosen_base or base_options[0]
            else:
                chosen_base = base_options[0]

            base_slug = "cons" if chosen_base == "Versão consolidada sugerida" else "gen"
            default_items = consolidated if base_slug == "cons" else [it["texto"] for it in generated.get("itens", [])]

            # Se mudou a base, reinicia as decisões do rascunho para a nova base
            if draft.get("base_slug") != base_slug:
                draft["chosen_base"] = chosen_base
                draft["base_slug"] = base_slug
                draft["default_items"] = default_items
                draft["decisions"] = [(True, txt) for txt in default_items]

            intro_text = st.text_input(
                "Frase de abertura (editável)",
                value=draft.get("intro_text", generated.get("introducao", "Espera-se, ao final da auditoria:")),
                icon=":material/edit:",
                placeholder="Digite a frase introdutória dos resultados esperados...",
                key=f"{key_base}_{base_slug}_intro",
            )

            st.caption("Itens propostos")
            decisions: list[tuple[bool, str]] = []
            selected_items: list[str] = []
            prev_decisions = draft.get("decisions") or [(True, txt) for txt in default_items]

            for item_idx, text_val in enumerate(default_items):
                init_keep, init_txt = (
                    prev_decisions[item_idx] if item_idx < len(prev_decisions) else (True, text_val)
                )
                col_chk, col_txt = st.columns([0.06, 0.94], vertical_alignment="top")
                with col_chk:
                    keep = st.checkbox(
                        f"Incluir item {item_idx + 1}",
                        value=init_keep,
                        key=f"{key_base}_{base_slug}_keep_{item_idx}",
                        label_visibility="collapsed",
                    )
                with col_txt:
                    est_height = max(68, min(140, 26 + (len(init_txt) // 78 + 1) * 22))
                    edited = st.text_area(
                        f"Texto do item {item_idx + 1}",
                        value=init_txt,
                        height=est_height,
                        key=f"{key_base}_{base_slug}_txt_{item_idx}",
                        label_visibility="collapsed",
                    )
                decisions.append((keep, edited))
                if keep and edited.strip():
                    selected_items.append(edited.strip())

            extra_item = st.text_input(
                "Adicionar item extra (opcional)",
                value=draft.get("extra_item", ""),
                placeholder="Digite um item complementar do auditor...",
                key=f"{key_base}_{base_slug}_extra",
            ).strip()
            if extra_item:
                selected_items.append(extra_item)

            # Atualiza o rascunho persistente
            draft["chosen_base"] = chosen_base
            draft["base_slug"] = base_slug
            draft["default_items"] = default_items
            draft["intro_text"] = intro_text
            draft["decisions"] = decisions
            draft["extra_item"] = extra_item
            draft["selected_items"] = selected_items

            st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)
            st.caption(f"{len(selected_items)} item(ns) selecionado(s) para a versão final.")
            if st.button(
                "Confirmar revisão e avançar para Avaliação",
                icon=":material/arrow_forward:",
                type="primary",
                width="stretch",
                key=f"{key_base}_step1_next",
                disabled=not selected_items,
            ):
                st.session_state[step_key] = 2
                st.rerun()

    # ── ETAPA 2: Avaliação do Auditor + Avaliação Independente (IA Juiz) ─
    elif current_step == 2:
        live_stats = compute_auditor_assertiveness(draft["default_items"], draft["decisions"])
        saved_review = result.get("auditor_review")

        col_aud, col_judge = st.columns(2, gap="medium", vertical_alignment="top")

        with col_aud:
            with st.container(border=True, key=f"card_rev_assert_{key_base}"):
                saved_badge = (
                    f'<span class="status-chip status-chip-ok">● Registrada ({saved_review["taxa_assertividade"]:.0f}%)</span>'
                    if saved_review and saved_review.get("total", 0) > 0
                    else '<span class="status-chip status-chip-neutral">Pendente</span>'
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
                    "Atualizar avaliação" if saved_review else "Registrar avaliação",
                    icon=":material/fact_check:",
                    width="stretch",
                    type="secondary",
                    key=f"{key_base}_register_review",
                    disabled=live_stats["total"] == 0,
                ):
                    stats, saved_path = _register_auditor_review(draft)
                    st.session_state["pending_toast"] = (
                        f"Avaliação registrada ({stats['taxa_assertividade']:.0f}% · {saved_path.name}).",
                        ":material/fact_check:",
                    )
                    st.rerun()

        with col_judge:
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
                    else '<span class="status-chip status-chip-neutral">Opcional</span>'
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
                        "Opcional: acione outro modelo para dar uma segunda opinião técnica de 0 a 100% "
                        "(1 chamada extra à API)."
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
                    btn_judge_label = "Reavaliar com IA" if judge_data else "Avaliar com IA"
                    run_judge_clicked = st.button(
                        btn_judge_label,
                        icon=":material/psychology:",
                        width="stretch",
                        type="secondary",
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
                                input_mode=result.get("input_mode", "document"),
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
        nav_back, nav_next = st.columns([1, 2], gap="medium")
        with nav_back:
            if st.button(
                "Voltar para revisão",
                icon=":material/arrow_back:",
                type="secondary",
                width="stretch",
                key=f"{key_base}_step2_back",
            ):
                st.session_state[step_key] = 1
                st.rerun()
        with nav_next:
            next_label = (
                "Avançar para Exportação"
                if saved_review
                else "Registrar avaliação e ir para Exportação"
            )
            if st.button(
                next_label,
                icon=":material/arrow_forward:",
                type="primary",
                width="stretch",
                key=f"{key_base}_step2_next",
            ):
                if live_stats["total"] > 0 and not saved_review:
                    _register_auditor_review(draft)
                st.session_state[step_key] = 3
                st.rerun()

    # ── ETAPA 3: Entrega, Prévia & Exportação ───────────────────────────
    else:
        intro_text = draft.get("intro_text", "")
        selected_items = draft.get("selected_items", [])

        with st.container(border=True, key=f"card_rev_export_{key_base}"):
            st.markdown(
                """
                <div class="section-heading" style="margin-bottom:0.5rem;">Prévia & Exportação</div>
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

        st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)
        nav3_back, nav3_edit = st.columns(2, gap="medium")
        with nav3_back:
            if st.button(
                "Voltar para Avaliação",
                icon=":material/arrow_back:",
                type="secondary",
                width="stretch",
                key=f"{key_base}_step3_back",
            ):
                st.session_state[step_key] = 2
                st.rerun()
        with nav3_edit:
            if st.button(
                "Editar itens novamente",
                icon=":material/edit:",
                type="secondary",
                width="stretch",
                key=f"{key_base}_step3_edit",
            ):
                st.session_state[step_key] = 1
                st.rerun()


def _render_experiment_tab(
    result: dict,
    source_name: str,
    exp_idx: int,
    run_id: int,
    total_models: int = 1,
) -> None:
    params = result.get("parameters") or {}
    params_str = " · ".join(f"{k}={v}" for k, v in params.items()) or "padrão"
    model_name = result.get("model", "Modelo")

    if result.get("error"):
        err_text = str(result["error"])
        exec_time = result.get("executed_at")
        attempts = result.get("attempts", 1)
        meta_parts = [f"Modelo: {model_name}"]
        if exec_time:
            meta_parts.append(f"Executado às {exec_time}")
        if attempts > 1:
            meta_parts.append(f"{attempts} tentativas realizadas")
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

    diag_list = data.get("diagnostico_secoes", [])
    sec_present = sum(1 for s in diag_list if s.get("status") == "presente")
    sec_total = len(diag_list)
    is_direct_mode = result.get("input_mode") == "direct" or (not diag_list)
    has_comparison = bool(data.get("comparacao") or data.get("resultado_esperado_original"))

    diag_label = f"Diagnóstico ({sec_present}/{sec_total})" if sec_total else "Diagnóstico"
    show_diag_tab = bool(sec_total) or not is_direct_mode
    show_compare_tab = has_comparison or not is_direct_mode

    issues = data.get("inconsistencias") or []
    notes = data.get("observacoes") or []
    obs_count = len(issues) + len(notes)
    obs_label = f"Observações ({obs_count})" if obs_count else "Observações"

    tab_labels = ["Resultados Esperados", "Revisão & Exportação"]
    if show_diag_tab:
        tab_labels.append(diag_label)
    if show_compare_tab:
        tab_labels.append("Comparação × Original")
    tab_labels.extend([obs_label, "JSON"])

    subtab_key = f"exp_subtabs_{run_id}_{exp_idx}"
    if subtab_key in st.session_state and st.session_state[subtab_key] not in tab_labels:
        st.session_state[subtab_key] = "Resultados Esperados"

    def _go_to_review_export() -> None:
        st.session_state[subtab_key] = "Revisão & Exportação"
        st.session_state[f"rev_{run_id}_{exp_idx}_wizard_step"] = 1

    tabs_map = dict(
        zip(
            tab_labels,
            st.tabs(tab_labels, key=subtab_key, on_change="rerun"),
        )
    )
    tab_results = tabs_map["Resultados Esperados"]
    tab_export = tabs_map["Revisão & Exportação"]
    tab_diag = tabs_map.get(diag_label)
    tab_compare = tabs_map.get("Comparação × Original")
    tab_obs = tabs_map[obs_label]
    tab_json = tabs_map["JSON"]

    with tab_results:
        intro = generated.get("introducao", "")
        if intro:
            st.markdown(f'<div class="results-lead">{html.escape(intro)}</div>', unsafe_allow_html=True)

        col_left, col_right = st.columns(2, gap="medium", vertical_alignment="top")
        for idx_item, item in enumerate(items, start=1):
            evidences = item.get("evidencias", [])
            total_item_ev = len(evidences)
            verified_item_ev = sum(1 for ev in evidences if ev.get("verificada"))
            target_col = col_left if idx_item % 2 == 1 else col_right

            with target_col:
                with st.container(border=True, key=f"card_res_item_{run_id}_{exp_idx}_{idx_item}"):
                    st.markdown(
                        f'<div class="result-card-body">'
                        f'<span class="result-card-num">{idx_item:02d}</span>'
                        f'<p class="result-card-text">{html.escape(item["texto"])}</p>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

                    with st.popover(
                        "Ver fundamentação",
                        type="tertiary",
                        icon=":material/info:",
                        width="content",
                    ):
                        st.markdown("**Fundamentação**")
                        st.write(item.get("fundamentacao", ""))
                        if total_item_ev == 0:
                            st.caption("Sem evidências literais citadas.")
                        else:
                            st.caption(f"Evidências verificadas no texto: {verified_item_ev}/{total_item_ev}")
                            for ev in evidences:
                                mark = (
                                    ":material/check_circle: verificada"
                                    if ev.get("verificada")
                                    else ":material/warning: não localizada literalmente"
                                )
                                st.markdown(f"> {ev.get('trecho', '')}  \n_{ev.get('local', '')}_ — {mark}")

        st.markdown(
            """
            <div class="cta-next-box">
                <div class="cta-next-eyebrow">Próximo passo</div>
                <div class="cta-next-title">Revisar, avaliar e exportar estes resultados</div>
                <div class="cta-next-desc">Selecione quais itens manter, faça ajustes de redação, registre sua avaliação e baixe o documento final.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.button(
            "Ir para Revisão e Exportação",
            icon=":material/arrow_forward:",
            type="primary",
            width="stretch",
            key=f"btn_goto_review_{run_id}_{exp_idx}",
            on_click=_go_to_review_export,
        )

        st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)
        with st.expander("Ver objeto e objetivo analisados", expanded=False):
            render_context_cards(data.get("objeto_da_auditoria", ""), data.get("objetivo", ""))

    if tab_diag is not None:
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

    if tab_compare is not None:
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

    with tab_obs:
        st.caption(
            f"Experimento: **{result['experiment']}** · Modelo: `{result.get('model', '')}` · "
            f"Parâmetros: `{params_str}` · Tempo: {result.get('duration_seconds', 0):.1f}s"
        )
        obs_col_left, obs_col_right = st.columns(2, gap="medium", vertical_alignment="top")
        with obs_col_left:
            with st.container(border=True, key=f"card_inc_{run_id}_{exp_idx}"):
                st.markdown("##### Possíveis Inconsistências")
                if issues:
                    for issue in issues:
                        st.warning(issue)
                else:
                    st.caption("Nenhuma inconsistência explicitamente apontada pelo modelo.")
        with obs_col_right:
            with st.container(border=True, key=f"card_obs_{run_id}_{exp_idx}"):
                st.markdown("##### Observações para Validação Humana")
                if notes:
                    for note in notes:
                        st.info(note)
                else:
                    st.caption("Nenhuma observação adicional registrada pelo modelo.")


def _render_completion_screen(results: list[dict], source_name: str) -> None:
    """Tela intermediária amigável exibida ao concluir uma nova análise."""
    ok_results = [r for r in results if not r.get("error") and r.get("data")]
    total_models = len(results)
    ok_count = len(ok_results)
    target_items = results[0].get("target_items") if results else None

    if ok_count > 0:
        banner_cls = "completion-banner"
        eyebrow = "Análise concluída"
        title = "Resultados gerados com sucesso!"
        target_part = f" · Base solicitada: {target_items} resultado(s)" if target_items else ""
        sub = f"{ok_count} de {total_models} modelo(s) concluído(s){target_part}."
    else:
        banner_cls = "completion-banner completion-banner-error"
        eyebrow = "Análise finalizada"
        title = "Não foi possível gerar os resultados"
        sub = "Todos os modelos selecionados retornaram erro. Você pode visualizar os detalhes abaixo ou tentar novamente."

    st.markdown(
        f"""
        <div class="{banner_cls}">
            <div class="completion-eyebrow">{eyebrow}</div>
            <div class="completion-title">{title}</div>
            <div class="completion-sub">{html.escape(sub)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    first_data = ok_results[0]["data"] if ok_results else {}
    objeto = (first_data.get("objeto_da_auditoria") or st.session_state.get("pasted_objeto") or "").strip()
    objetivo = (first_data.get("objetivo") or st.session_state.get("pasted_objetivo") or "").strip()

    with st.container(border=True, key="card_completion_summary"):
        st.markdown(
            """
            <div class="section-eyebrow">Entrada analisada</div>
            <div class="section-heading" style="margin-bottom:0.6rem;">Resumo do que foi enviado</div>
            """,
            unsafe_allow_html=True,
        )
        if objeto or objetivo:
            render_context_cards(objeto, objetivo)
        else:
            st.caption(f"Documento de origem: **{source_name or 'Não informado'}**")

        extra_txt = st.session_state.get("pasted_extra", "").strip()
        if extra_txt and source_name == "Texto colado":
            with st.expander("Ver informações extras enviadas", expanded=False):
                st.write(extra_txt)

    st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)
    col_go, col_new = st.columns([2.2, 1], gap="medium")
    with col_go:
        if st.button(
            "Visualizar resultados",
            icon=":material/visibility:",
            type="primary",
            width="stretch",
            key="btn_completion_view_results",
        ):
            st.session_state["show_completion_screen"] = False
            st.rerun()
    with col_new:
        if st.button(
            "Nova análise",
            icon=":material/add:",
            type="secondary",
            width="stretch",
            key="btn_completion_new_analysis",
        ):
            st.session_state.pop("results", None)
            st.session_state.pop("source_name", None)
            st.session_state.pop("loaded_from_history", None)
            st.session_state.pop("active_doc_hash", None)
            st.session_state["show_completion_screen"] = False
            st.session_state["show_input_panel"] = True
            st.rerun()


def _build_unique_model_labels(results: list[dict]) -> list[str]:
    labels: list[str] = []
    seen: dict[str, int] = {}
    for idx, r in enumerate(results, start=1):
        base = r.get("model") or f"Modelo {idx}"
        if r.get("error"):
            base = f"{base} (Erro)"
        count = seen.get(base, 0) + 1
        seen[base] = count
        labels.append(f"{base} ({count})" if count > 1 else base)
    return labels


def _render_model_result_cards(result: dict, exp_idx: int, run_id: int, show_intro: bool = True) -> None:
    if result.get("error") or not result.get("data"):
        err_text = str(result.get("error") or "Sem dados retornados.")
        if "503" in err_text or "UNAVAILABLE" in err_text:
            st.warning(
                "A API Gemini retornou **503 UNAVAILABLE** (pico temporário de demanda neste modelo). "
                "Tente novamente em alguns instantes ou altere o modelo em **Configurações**."
            )
        st.error(err_text)
        return

    data = result["data"]
    generated = data["resultado_esperado_gerado"]
    items = generated.get("itens", [])

    if show_intro:
        intro = generated.get("introducao", "")
        if intro:
            st.markdown(f'<div class="results-lead">{html.escape(intro)}</div>', unsafe_allow_html=True)

    col_left, col_right = st.columns(2, gap="medium", vertical_alignment="top")
    for idx_item, item in enumerate(items, start=1):
        evidences = item.get("evidencias", [])
        total_item_ev = len(evidences)
        verified_item_ev = sum(1 for ev in evidences if ev.get("verificada"))
        target_col = col_left if idx_item % 2 == 1 else col_right

        with target_col:
            with st.container(border=True, key=f"card_res_item_{run_id}_{exp_idx}_{idx_item}"):
                st.markdown(
                    f'<div class="result-card-body">'
                    f'<span class="result-card-num">{idx_item:02d}</span>'
                    f'<p class="result-card-text">{html.escape(item["texto"])}</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                with st.popover(
                    "Ver fundamentação",
                    type="tertiary",
                    icon=":material/info:",
                    width="content",
                ):
                    st.markdown("**Fundamentação**")
                    st.write(item.get("fundamentacao", ""))
                    if total_item_ev == 0:
                        st.caption("Sem evidências literais citadas.")
                    else:
                        st.caption(f"Evidências verificadas no texto: {verified_item_ev}/{total_item_ev}")
                        for ev in evidences:
                            mark = (
                                ":material/check_circle: verificada"
                                if ev.get("verificada")
                                else ":material/warning: não localizada literalmente"
                            )
                            st.markdown(f"> {ev.get('trecho', '')}  \n_{ev.get('local', '')}_ — {mark}")


def _render_unified_revision_export_tab(results: list[dict], source_name: str, run_id: int) -> None:
    """Wizard de 3 etapas unificado reunindo os resultados gerados por todos os modelos."""
    ok_entries = [
        (idx, r)
        for idx, r in enumerate(results)
        if not r.get("error") and isinstance(r.get("data"), dict)
    ]
    if not ok_entries:
        st.info("Nenhum modelo concluiu com sucesso para revisar ou exportar.")
        return

    model_labels = _build_unique_model_labels(results)
    key_base = f"rev_unified_{run_id}"
    step_key = f"{key_base}_wizard_step"
    draft_key = f"{key_base}_draft"

    if step_key not in st.session_state:
        st.session_state[step_key] = 1
    current_step = int(st.session_state[step_key])

    first_gen = ok_entries[0][1]["data"].get("resultado_esperado_gerado") or {}

    if draft_key not in st.session_state:
        per_model_init: dict[int, dict] = {}
        all_selected_init: list[str] = []
        for idx, r in ok_entries:
            gen_items = [
                (it.get("texto") or "").strip()
                for it in (r["data"].get("resultado_esperado_gerado") or {}).get("itens", [])
                if (it.get("texto") or "").strip()
            ]
            per_model_init[idx] = {
                "label": model_labels[idx],
                "default_items": gen_items,
                "decisions": [(True, txt) for txt in gen_items],
            }
            all_selected_init.extend(gen_items)
        st.session_state[draft_key] = {
            "intro_text": first_gen.get("introducao", "Espera-se, ao final da auditoria:"),
            "per_model": per_model_init,
            "extra_item": "",
            "selected_items": all_selected_init,
        }
    draft = st.session_state[draft_key]

    # Stepper das 3 etapas
    steps_meta = [
        (1, "1. Revisar itens", "Manter, ajustar ou adicionar"),
        (2, "2. Avaliação", "Auditor e IA Juiz (opcional)"),
        (3, "3. Exportar entrega", "Prévia, Word e Markdown"),
    ]
    step_cards_html = []
    for s_num, s_title, s_sub in steps_meta:
        if s_num < current_step:
            cls = "wizard-step wizard-step-done"
            badge_txt = "✓"
        elif s_num == current_step:
            cls = "wizard-step wizard-step-active"
            badge_txt = str(s_num)
        else:
            cls = "wizard-step"
            badge_txt = str(s_num)
        step_cards_html.append(
            f'<div class="{cls}">'
            f'<span class="wizard-step-num">{badge_txt}</span>'
            f'<div><div class="wizard-step-label">{s_title}</div>'
            f'<div class="wizard-step-sub">{s_sub}</div></div>'
            f'</div>'
        )
    st.markdown(
        f'<div class="wizard-steps">{"".join(step_cards_html)}</div>',
        unsafe_allow_html=True,
    )

    def _register_all_auditor_reviews(current_draft: dict) -> tuple[dict, Path]:
        all_orig: list[str] = []
        all_decs: list[tuple[bool, str]] = []
        extra_val = (current_draft.get("extra_item") or "").strip()
        adicionados = [extra_val] if extra_val else []

        for idx, r in ok_entries:
            m_draft = current_draft["per_model"].get(idx)
            if not m_draft:
                continue
            orig_items = m_draft["default_items"]
            decs = m_draft["decisions"]
            all_orig.extend(orig_items)
            all_decs.extend(decs)
            m_stats = compute_auditor_assertiveness(orig_items, decs)

            mantidos_sem_edicao: list[str] = []
            editados: list[dict] = []
            descartados: list[str] = []
            m_selected: list[str] = []
            for orig_txt, (kept, edited_txt) in zip(orig_items, decs):
                clean_ed = (edited_txt or "").strip()
                if not kept or not clean_ed:
                    descartados.append(orig_txt)
                else:
                    m_selected.append(clean_ed)
                    if re.sub(r"\s+", " ", clean_ed.lower()) == re.sub(r"\s+", " ", (orig_txt or "").strip().lower()):
                        mantidos_sem_edicao.append(clean_ed)
                    else:
                        editados.append({"original": orig_txt, "editado": clean_ed})

            r["auditor_review"] = {
                **m_stats,
                "base": "Revisão unificada",
                "revisado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
                "intro_final": current_draft.get("intro_text", ""),
                "itens_finais": m_selected + adicionados,
                "itens_mantidos_sem_edicao": mantidos_sem_edicao,
                "itens_editados": editados,
                "itens_descartados": descartados,
                "itens_adicionados": adicionados,
            }

        overall_stats = compute_auditor_assertiveness(all_orig, all_decs)
        saved_path = _save_current_results_to_disk(results, source_name)
        anon_sid = st.session_state.get("anon_session_id", "anon")
        metric_events = [
            build_metric_event(r, event_type="avaliacao_auditor", session_id=anon_sid)
            for _, r in ok_entries
        ]
        send_quality_metrics(metric_events)
        return overall_stats, saved_path

    # ── ETAPA 1: Curadoria de todos os resultados gerados ───────────────
    if current_step == 1:
        with st.container(border=True, key=f"card_rev_items_{key_base}"):
            st.markdown(
                """
                <div class="section-heading" style="margin-bottom:0.75rem;">Revise e ajuste os Resultados Esperados</div>
                """,
                unsafe_allow_html=True,
            )

            intro_text = st.text_input(
                "Frase de abertura (editável)",
                value=draft.get("intro_text", first_gen.get("introducao", "Espera-se, ao final da auditoria:")),
                icon=":material/edit:",
                placeholder="Digite a frase introdutória dos resultados esperados...",
                key=f"{key_base}_intro",
            )

            selected_items: list[str] = []
            for pos, (idx, _r) in enumerate(ok_entries):
                m_draft = draft["per_model"][idx]
                m_label = m_draft["label"]
                default_items = m_draft["default_items"]
                prev_decisions = m_draft.get("decisions") or [(True, txt) for txt in default_items]

                if len(ok_entries) > 1:
                    st.markdown(
                        f'<div class="model-section-header">'
                        f'<span class="model-section-name">{html.escape(m_label)}</span>'
                        f'<span class="model-section-meta">{len(default_items)} item(ns) gerado(s)</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.caption("Itens propostos")

                new_decisions: list[tuple[bool, str]] = []
                for item_idx, text_val in enumerate(default_items):
                    init_keep, init_txt = (
                        prev_decisions[item_idx] if item_idx < len(prev_decisions) else (True, text_val)
                    )
                    col_chk, col_txt = st.columns([0.06, 0.94], vertical_alignment="top")
                    with col_chk:
                        keep = st.checkbox(
                            f"Incluir item {idx + 1}.{item_idx + 1}",
                            value=init_keep,
                            key=f"{key_base}_m{idx}_keep_{item_idx}",
                            label_visibility="collapsed",
                        )
                    with col_txt:
                        est_height = max(68, min(140, 26 + (len(init_txt) // 78 + 1) * 22))
                        edited = st.text_area(
                            f"Texto do item {idx + 1}.{item_idx + 1}",
                            value=init_txt,
                            height=est_height,
                            key=f"{key_base}_m{idx}_txt_{item_idx}",
                            label_visibility="collapsed",
                        )
                    new_decisions.append((keep, edited))
                    if keep and edited.strip():
                        selected_items.append(edited.strip())

                m_draft["decisions"] = new_decisions
                if pos < len(ok_entries) - 1:
                    st.markdown("<div style='height:0.25rem'></div>", unsafe_allow_html=True)

            extra_item = st.text_input(
                "Adicionar item extra (opcional)",
                value=draft.get("extra_item", ""),
                placeholder="Digite um item complementar do auditor...",
                key=f"{key_base}_extra",
            ).strip()
            if extra_item:
                selected_items.append(extra_item)

            draft["intro_text"] = intro_text
            draft["extra_item"] = extra_item
            draft["selected_items"] = selected_items

            st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)
            st.caption(f"{len(selected_items)} item(ns) selecionado(s) para a versão final.")
            if st.button(
                "Confirmar revisão e avançar para Avaliação",
                icon=":material/arrow_forward:",
                type="primary",
                width="stretch",
                key=f"{key_base}_step1_next",
                disabled=not selected_items,
            ):
                st.session_state[step_key] = 2
                st.rerun()

    # ── ETAPA 2: Avaliação do Auditor (por modelo + geral) e IA Juiz ────
    elif current_step == 2:
        all_orig: list[str] = []
        all_decs: list[tuple[bool, str]] = []
        per_model_stats: list[tuple[str, dict]] = []
        for idx, _r in ok_entries:
            m_draft = draft["per_model"][idx]
            m_stats = compute_auditor_assertiveness(m_draft["default_items"], m_draft["decisions"])
            per_model_stats.append((m_draft["label"], m_stats))
            all_orig.extend(m_draft["default_items"])
            all_decs.extend(m_draft["decisions"])

        overall_stats = compute_auditor_assertiveness(all_orig, all_decs)
        any_saved_review = any(
            isinstance(r.get("auditor_review"), dict) and r["auditor_review"].get("total", 0) > 0
            for _, r in ok_entries
        )

        col_aud, col_judge = st.columns(2, gap="medium", vertical_alignment="top")

        with col_aud:
            with st.container(border=True, key=f"card_rev_assert_{key_base}"):
                saved_badge = (
                    f'<span class="status-chip status-chip-ok">● Registrada ({overall_stats["taxa_assertividade"]:.0f}%)</span>'
                    if any_saved_review
                    else '<span class="status-chip status-chip-neutral">Pendente</span>'
                )
                st.markdown(
                    f"""
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                        <div class="section-eyebrow" style="margin-bottom:0;">Avaliação do Auditor</div>
                        {saved_badge}
                    </div>
                    <div class="assert-summary">
                        <span class="assert-score">{overall_stats['taxa_assertividade']:.0f}%</span>
                        <span class="assert-sub">{overall_stats['aprovados']} de {overall_stats['total']} itens aprovados</span>
                    </div>
                    <div class="assert-breakdown">
                        <strong>{overall_stats['aprovados_sem_edicao']}</strong> sem edição ({overall_stats['taxa_sem_edicao']:.0f}%)
                        &nbsp;·&nbsp;
                        <strong>{overall_stats['aprovados_com_edicao']}</strong> com ajuste
                        &nbsp;·&nbsp;
                        <strong>{overall_stats['descartados']}</strong> descartado(s)
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                if len(per_model_stats) > 1:
                    st.caption("Assertividade por modelo:")
                    for m_lbl, ms in per_model_stats:
                        st.markdown(
                            f"- **{m_lbl}**: **{ms['taxa_assertividade']:.0f}%** "
                            f"({ms['aprovados']}/{ms['total']} aprovados · {ms['descartados']} descartado(s))"
                        )

                if st.button(
                    "Atualizar avaliação" if any_saved_review else "Registrar avaliação",
                    icon=":material/fact_check:",
                    width="stretch",
                    type="secondary",
                    key=f"{key_base}_register_review",
                    disabled=overall_stats["total"] == 0,
                ):
                    stats, saved_path = _register_all_auditor_reviews(draft)
                    st.session_state["pending_toast"] = (
                        f"Avaliação registrada ({stats['taxa_assertividade']:.0f}% · {saved_path.name}).",
                        ":material/fact_check:",
                    )
                    st.rerun()

        with col_judge:
            with st.container(border=True, key=f"card_rev_judge_{key_base}"):
                if len(ok_entries) > 1:
                    ok_labels = [model_labels[idx] for idx, _ in ok_entries]
                    target_model_lbl = st.selectbox(
                        "Modelo a avaliar com IA",
                        options=ok_labels,
                        key=f"{key_base}_judge_target_model",
                    )
                    target_idx, target_res = ok_entries[ok_labels.index(target_model_lbl)]
                else:
                    target_idx, target_res = ok_entries[0]

                judge_data = target_res.get("ai_judge")
                gen_model = target_res.get("model", "")
                preferred_judges = [m for m in ("gemini-2.5-pro", "gemini-2.5-flash", "gemini-3.6-flash") if m != gen_model]
                judge_options = list(dict.fromkeys(preferred_judges + SUGGESTED_MODELS))
                default_judge = judge_data.get("judge_model") if judge_data else judge_options[0]
                default_judge_idx = judge_options.index(default_judge) if default_judge in judge_options else 0

                judge_badge = (
                    f'<span class="status-chip status-chip-ok">● {html.escape(judge_data.get("judge_model", "IA"))}</span>'
                    if judge_data and judge_data.get("nota_geral") is not None
                    else '<span class="status-chip status-chip-neutral">Opcional</span>'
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
                else:
                    st.caption(
                        "Opcional: acione outro modelo para dar uma segunda opinião técnica de 0 a 100% "
                        "(1 chamada extra à API)."
                    )

                api_key_now = st.session_state.get("api_key", "").strip()
                j_col_sel, j_col_btn = st.columns([1.15, 1], vertical_alignment="bottom")
                with j_col_sel:
                    selected_judge = st.selectbox(
                        "Modelo avaliador",
                        options=judge_options,
                        index=default_judge_idx,
                        key=f"{key_base}_judge_model_{target_idx}",
                    )
                with j_col_btn:
                    btn_judge_label = "Reavaliar com IA" if judge_data else "Avaliar com IA"
                    run_judge_clicked = st.button(
                        btn_judge_label,
                        icon=":material/psychology:",
                        width="stretch",
                        type="secondary",
                        key=f"{key_base}_run_judge_{target_idx}",
                        disabled=not api_key_now,
                    )

                if not api_key_now:
                    st.caption("Configure sua chave Gemini em **Configurações** para habilitar a avaliação com IA.")

                if run_judge_clicked and api_key_now:
                    with st.spinner(f"Agente avaliador ({selected_judge}) revisando {gen_model}..."):
                        try:
                            judge_res = run_judge_evaluation(
                                result_data=target_res["data"],
                                api_key=api_key_now,
                                judge_model=selected_judge,
                                evidence_check=target_res.get("evidence_check"),
                                input_mode=target_res.get("input_mode", "document"),
                            )
                            target_res["ai_judge"] = judge_res
                            saved_path = _save_current_results_to_disk(results, source_name)
                            anon_sid = st.session_state.get("anon_session_id", "anon")
                            send_quality_metrics(
                                [build_metric_event(target_res, event_type="avaliacao_ia_juiz", session_id=anon_sid)]
                            )
                            st.session_state["pending_toast"] = (
                                f"Avaliação com IA salva ({selected_judge}: {judge_res['nota_geral']}% · {saved_path.name}).",
                                ":material/psychology:",
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Falha na avaliação com IA ({selected_judge}): {exc}")

        st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)
        nav_back, nav_next = st.columns([1, 2], gap="medium")
        with nav_back:
            if st.button(
                "Voltar para revisão",
                icon=":material/arrow_back:",
                type="secondary",
                width="stretch",
                key=f"{key_base}_step2_back",
            ):
                st.session_state[step_key] = 1
                st.rerun()
        with nav_next:
            next_label = (
                "Avançar para Exportação"
                if any_saved_review
                else "Registrar avaliação e ir para Exportação"
            )
            if st.button(
                next_label,
                icon=":material/arrow_forward:",
                type="primary",
                width="stretch",
                key=f"{key_base}_step2_next",
            ):
                if overall_stats["total"] > 0 and not any_saved_review:
                    _register_all_auditor_reviews(draft)
                st.session_state[step_key] = 3
                st.rerun()

    # ── ETAPA 3: Entrega, Prévia & Exportação ───────────────────────────
    else:
        intro_text = draft.get("intro_text", "")
        selected_items = draft.get("selected_items", [])
        ref_res = ok_entries[0][1]
        ref_data = ref_res["data"]
        models_used = ", ".join(r.get("model", "") for _, r in ok_entries)

        with st.container(border=True, key=f"card_rev_export_{key_base}"):
            st.markdown(
                """
                <div class="section-heading" style="margin-bottom:0.5rem;">Prévia & Exportação</div>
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
                experiment_name="Seleção consolidada" if len(ok_entries) > 1 else ref_res["experiment"],
                model_name=models_used,
                data=ref_data,
                intro_text=intro_text,
                selected_items=selected_items,
                include_notes=include_notes,
            )
            docx_bytes = build_docx_export(
                source_name=source_name,
                experiment_name="Seleção consolidada" if len(ok_entries) > 1 else ref_res["experiment"],
                model_name=models_used,
                data=ref_data,
                intro_text=intro_text,
                selected_items=selected_items,
                include_notes=include_notes,
            )

            st.code(plain_text or "(Nenhum item selecionado)", language="markdown")

            file_slug = _slugify(source_name or "auditoria")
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
                    data=json.dumps(results, ensure_ascii=False, indent=2),
                    file_name=f"resultados_{file_slug}.json",
                    mime="application/json",
                    width="stretch",
                )

        st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)
        nav3_back, nav3_edit = st.columns(2, gap="medium")
        with nav3_back:
            if st.button(
                "Voltar para Avaliação",
                icon=":material/arrow_back:",
                type="secondary",
                width="stretch",
                key=f"{key_base}_step3_back",
            ):
                st.session_state[step_key] = 2
                st.rerun()
        with nav3_edit:
            if st.button(
                "Editar itens novamente",
                icon=":material/edit:",
                type="secondary",
                width="stretch",
                key=f"{key_base}_step3_edit",
            ):
                st.session_state[step_key] = 1
                st.rerun()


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

    st.markdown('<div id="results-top-anchor"></div>', unsafe_allow_html=True)
    hdr_left, hdr_actions = st.columns([1.45, 1.15], gap="medium", vertical_alignment="bottom")
    with hdr_left:
        st.markdown(
            """
            <div class="section-eyebrow">Painel Analítico</div>
            <div class="section-heading">Resultados da Análise</div>
            """,
            unsafe_allow_html=True,
        )
    with hdr_actions:
        act_new, act_more = st.columns([1.35, 1], gap="small")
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
        with act_more:
            with st.popover("Opções", icon=":material/more_horiz:", width="stretch"):
                if st.button("Salvar no histórico", icon=":material/save:", width="stretch", type="secondary"):
                    target_path = _save_current_results_to_disk(results, source_name)
                    st.toast(f"Salvo em resultados/{target_path.name}", icon=":material/save:")
                st.download_button(
                    "Baixar JSON completo",
                    icon=":material/download:",
                    data=output_json_str,
                    file_name=f"resultados_{_slugify(source_name)}.json",
                    mime="application/json",
                    width="stretch",
                )

    st.markdown("<div style='height:0.25rem'></div>", unsafe_allow_html=True)

    ok_results = [r for r in results if not r.get("error") and r.get("data")]
    model_labels = _build_unique_model_labels(results)

    has_diag = any(bool((r.get("data") or {}).get("diagnostico_secoes")) for r in ok_results)
    has_compare = any(
        bool((r.get("data") or {}).get("comparacao") or (r.get("data") or {}).get("resultado_esperado_original"))
        for r in ok_results
    )
    total_obs_count = sum(
        len((r.get("data") or {}).get("inconsistencias") or [])
        + len((r.get("data") or {}).get("observacoes") or [])
        for r in ok_results
    )
    obs_label = f"Observações ({total_obs_count})" if total_obs_count else "Observações"

    tab_labels = ["Resultados Esperados", "Revisão & Exportação", "Visão Geral"]
    if has_diag:
        tab_labels.append("Diagnóstico")
    if has_compare:
        tab_labels.append("Comparação × Original")
    tab_labels.extend([obs_label, "JSON"])

    tabs_key = f"dashboard_tabs_{run_id}"
    if tabs_key in st.session_state and st.session_state[tabs_key] not in tab_labels:
        st.session_state[tabs_key] = "Resultados Esperados"

    def _go_to_review_export() -> None:
        st.session_state[tabs_key] = "Revisão & Exportação"
        st.session_state[f"rev_unified_{run_id}_wizard_step"] = 1

    tabs_map = dict(
        zip(
            tab_labels,
            st.tabs(tab_labels, key=tabs_key, on_change="rerun"),
        )
    )

    # ── ABA 1: RESULTADOS ESPERADOS (todos os modelos ou filtro direto por modelo) ─
    with tabs_map["Resultados Esperados"]:
        if len(results) > 1:
            filter_options = ["Todos os modelos"] + model_labels
            filter_key = f"res_display_mode_{run_id}"
            if filter_key in st.session_state and st.session_state[filter_key] not in filter_options:
                st.session_state[filter_key] = "Todos os modelos"
            selected_filter = st.segmented_control(
                "Filtrar resultados por modelo",
                options=filter_options,
                default="Todos os modelos",
                key=filter_key,
                label_visibility="collapsed",
            )
            selected_filter = selected_filter or "Todos os modelos"
            if selected_filter == "Todos os modelos":
                selected_indices = list(range(len(results)))
            else:
                selected_indices = [model_labels.index(selected_filter)]
        else:
            selected_indices = [0]

        for pos, idx in enumerate(selected_indices):
            r = results[idx]
            r_items = (r.get("data") or {}).get("resultado_esperado_gerado", {}).get("itens", [])
            if len(results) > 1:
                status_meta = "Erro na execução" if r.get("error") else f"{len(r_items)} item(ns)"
                st.markdown(
                    f'<div class="model-section-header">'
                    f'<span class="model-section-name">{html.escape(model_labels[idx])}</span>'
                    f'<span class="model-section-meta">{html.escape(status_meta)}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            _render_model_result_cards(result=r, exp_idx=idx, run_id=run_id, show_intro=(pos == 0 or len(selected_indices) == 1))
            if pos < len(selected_indices) - 1:
                st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)

        if ok_results:
            st.markdown(
                """
                <div class="cta-next-box">
                    <div class="cta-next-eyebrow">Próximo passo</div>
                    <div class="cta-next-title">Revisar, avaliar e exportar estes resultados</div>
                    <div class="cta-next-desc">Selecione os melhores itens entre os modelos, ajuste a redação, registre sua avaliação e baixe o documento final.</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.button(
                "Ir para Revisão e Exportação",
                icon=":material/arrow_forward:",
                type="primary",
                width="stretch",
                key=f"btn_goto_review_unified_{run_id}",
                on_click=_go_to_review_export,
            )

            first_data = ok_results[0]["data"]
            st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)
            with st.expander("Ver objeto e objetivo analisados", expanded=False):
                render_context_cards(first_data.get("objeto_da_auditoria", ""), first_data.get("objetivo", ""))

    # ── ABA 2: REVISÃO & EXPORTAÇÃO (unificada para todos os modelos) ───
    with tabs_map["Revisão & Exportação"]:
        _render_unified_revision_export_tab(results=results, source_name=source_name, run_id=run_id)

    # ── ABA 3: VISÃO GERAL ──────────────────────────────────────────────
    with tabs_map["Visão Geral"]:
        total_exps = len(results)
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

        is_direct_overview = (
            bool(ok_results)
            and all(r.get("input_mode") == "direct" for r in ok_results)
            and not sec_total_ref
        )
        avg_items = (
            round(
                sum(len(r["data"].get("resultado_esperado_gerado", {}).get("itens", [])) for r in ok_results)
                / len(ok_results),
                1,
            )
            if ok_results
            else None
        )

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Experimentos Concluídos", f"{len(ok_results)}/{total_exps}")
        m2.metric(
            "Melhor Verificação de Evidências",
            f"{best_ev_pct:.0f}%" if best_ev_pct is not None else "—",
            delta=best_ev_detail,
            delta_color="off",
        )
        if is_direct_overview:
            m3.metric(
                "Média de Itens Gerados",
                f"{avg_items:.1f}" if avg_items is not None else "—",
                delta="modo direto",
                delta_color="off",
            )
        else:
            m3.metric(
                "Completude Média do Doc.",
                f"{avg_present}/{sec_total_ref}" if avg_present is not None and sec_total_ref else "—",
                delta="seções presentes" if sec_total_ref else None,
                delta_color="off",
            )
        m4.metric("Tempo Total", f"{total_time:.1f}s")

        st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)

        st.markdown("##### Desempenho por Modelo")
        for ov_idx, r in enumerate(results, start=1):
            r_params = r.get("parameters") or {}
            r_params_str = " · ".join(f"{k}={v}" for k, v in r_params.items()) or "padrão"
            r_review = r.get("auditor_review")
            r_review_chip = (
                f'<span class="status-chip status-chip-info">Auditor: {r_review["taxa_assertividade"]:.0f}% ({r_review["aprovados"]}/{r_review["total"]})</span>'
                if r_review and r_review.get("total", 0) > 0
                else ""
            )
            r_judge = r.get("ai_judge")
            r_judge_chip = (
                f'<span class="status-chip status-chip-neutral">IA Juiz: {r_judge["nota_geral"]}%</span>'
                if r_judge and r_judge.get("nota_geral") is not None
                else ""
            )
            r_status_cls = "status-chip-danger" if r.get("error") else "status-chip-ok"
            r_status_txt = (
                "✕ Falha na execução"
                if r.get("error")
                else f"✓ Concluído em {r.get('duration_seconds', 0):.1f}s"
            )
            r_status_chip = f'<span class="status-chip {r_status_cls}">{r_status_txt}</span>'

            with st.container(border=True, key=f"card_overview_model_{run_id}_{ov_idx}"):
                st.markdown(
                    f'<div class="exp-header">'
                    f'<div>'
                    f'<div class="exp-title">{html.escape(r["experiment"])}</div>'
                    f'<div class="exp-meta">Modelo <code>{html.escape(r.get("model", ""))}</code> · Parâmetros: <code>{html.escape(r_params_str)}</code></div>'
                    f'</div>'
                    f'<div style="display:flex; align-items:center; gap:0.45rem; flex-wrap:wrap;">{r_review_chip}{r_judge_chip}{r_status_chip}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                if r.get("error"):
                    st.error(str(r["error"]))
                else:
                    r_data = r.get("data") or {}
                    r_items = r_data.get("resultado_esperado_gerado", {}).get("itens", [])
                    r_ev = r.get("evidence_check") or {}
                    r_ev_total = r_ev.get("total", 0)
                    r_ev_ver = r_ev.get("verificadas", 0)
                    r_ev_pct = f"{(r_ev_ver / r_ev_total * 100):.0f}%" if r_ev_total else "—"
                    r_diag = r_data.get("diagnostico_secoes", [])
                    r_sec_present = sum(1 for s in r_diag if s.get("status") == "presente")
                    r_sec_total = len(r_diag)

                    if r_sec_total:
                        mk1, mk2, mk3, mk4 = st.columns(4)
                        mk1.metric("Itens Gerados", len(r_items))
                        mk2.metric(
                            "Evidências Verificadas",
                            r_ev_pct,
                            delta=f"{r_ev_ver}/{r_ev_total} trechos" if r_ev_total else None,
                            delta_color="off",
                        )
                        mk3.metric("Seções Completas", f"{r_sec_present}/{r_sec_total}")
                        mk4.metric("Tempo de Execução", f"{r.get('duration_seconds', 0):.1f}s")
                    else:
                        mk1, mk2, mk3 = st.columns(3)
                        mk1.metric("Itens Gerados", len(r_items))
                        mk2.metric(
                            "Evidências Verificadas",
                            r_ev_pct,
                            delta=f"{r_ev_ver}/{r_ev_total} trechos" if r_ev_total else None,
                            delta_color="off",
                        )
                        mk3.metric("Tempo de Execução", f"{r.get('duration_seconds', 0):.1f}s")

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

    # ── ABA OPCIONAL: DIAGNÓSTICO (modo documento) ──────────────────────
    if "Diagnóstico" in tabs_map:
        with tabs_map["Diagnóstico"]:
            diag_entries = [
                (i, r)
                for i, r in enumerate(results)
                if not r.get("error") and (r.get("data") or {}).get("diagnostico_secoes")
            ]
            if len(diag_entries) > 1:
                d_lbls = [model_labels[i] for i, _ in diag_entries]
                sel_d = st.selectbox("Modelo", options=d_lbls, key=f"diag_model_sel_{run_id}")
                d_idx, d_res = diag_entries[d_lbls.index(sel_d)]
            else:
                d_idx, d_res = diag_entries[0]
            diag_list = d_res["data"].get("diagnostico_secoes", [])
            sec_present = sum(1 for s in diag_list if s.get("status") == "presente")
            sec_total = len(diag_list)
            if sec_total:
                ratio = sec_present / sec_total
                st.progress(ratio, text=f"Completude plena: {sec_present} de {sec_total} seções ({ratio * 100:.0f}%)")
            status_filter = st.pills(
                "Filtrar por status",
                options=list(_STATUS_FILTER_MAP.keys()),
                default="Todas",
                key=f"diag_filter_{run_id}_{d_idx}",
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

    # ── ABA OPCIONAL: COMPARAÇÃO × ORIGINAL (modo documento) ────────────
    if "Comparação × Original" in tabs_map:
        with tabs_map["Comparação × Original"]:
            cmp_entries = [
                (i, r)
                for i, r in enumerate(results)
                if not r.get("error")
                and ((r.get("data") or {}).get("comparacao") or (r.get("data") or {}).get("resultado_esperado_original"))
            ]
            if len(cmp_entries) > 1:
                c_lbls = [model_labels[i] for i, _ in cmp_entries]
                sel_c = st.selectbox("Modelo", options=c_lbls, key=f"cmp_model_sel_{run_id}")
                c_idx, c_res = cmp_entries[c_lbls.index(sel_c)]
            else:
                c_idx, c_res = cmp_entries[0]
            _render_comparison_section(
                comparison=c_res["data"].get("comparacao"),
                original=c_res["data"].get("resultado_esperado_original"),
                key_prefix=f"{run_id}_{c_idx}",
            )

    # ── ABA OBSERVAÇÕES ─────────────────────────────────────────────────
    with tabs_map[obs_label]:
        for idx, r in enumerate(results):
            if r.get("error") or not r.get("data"):
                continue
            r_data = r["data"]
            r_issues = r_data.get("inconsistencias") or []
            r_notes = r_data.get("observacoes") or []
            if len(ok_results) > 1:
                st.markdown(
                    f'<div class="model-section-header">'
                    f'<span class="model-section-name">{html.escape(model_labels[idx])}</span>'
                    f'<span class="model-section-meta">{len(r_issues)} inconsistência(s) · {len(r_notes)} observação(ões)</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            obs_col_left, obs_col_right = st.columns(2, gap="medium", vertical_alignment="top")
            with obs_col_left:
                with st.container(border=True, key=f"card_inc_u_{run_id}_{idx}"):
                    st.markdown("##### Possíveis Inconsistências")
                    if r_issues:
                        for issue in r_issues:
                            st.warning(issue)
                    else:
                        st.caption("Nenhuma inconsistência explicitamente apontada pelo modelo.")
            with obs_col_right:
                with st.container(border=True, key=f"card_obs_u_{run_id}_{idx}"):
                    st.markdown("##### Observações para Validação Humana")
                    if r_notes:
                        for note in r_notes:
                            st.info(note)
                    else:
                        st.caption("Nenhuma observação adicional registrada pelo modelo.")

    # ── ABA JSON ────────────────────────────────────────────────────────
    with tabs_map["JSON"]:
        st.json(output_payload)

    st.markdown(
        """
        <div id="results-bottom-anchor"></div>
        <div class="quick-scroll-nav" aria-label="Navegação rápida">
            <a class="quick-scroll-btn" href="#results-top-anchor" title="Ir para o topo">↑ Topo</a>
            <a class="quick-scroll-btn" href="#results-bottom-anchor" title="Ir para o final">↓ Final</a>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _start_background_analysis(
    full_text: str,
    source_name: str,
    doc_hash: str,
    api_key: str,
    active_experiments: list[dict],
    input_mode: str = "document",
    target_items: int = 5,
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
                input_mode=input_mode,
                target_items=target_items,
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
            st.session_state["show_completion_screen"] = True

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
            full_text, source_name, input_mode, target_items, run_clicked = _render_document_input(
                api_key=api_key,
                active_experiments=active_experiments,
                is_running=is_running,
            )

            doc_hash = ""
            if source_name and full_text:
                doc_hash = hashlib.sha256(f"{input_mode}:{source_name}:{full_text}".encode("utf-8")).hexdigest()
                prev_hash = st.session_state.get("active_doc_hash")
                if prev_hash is not None and prev_hash != doc_hash and not is_running:
                    st.session_state.pop("results", None)
                    st.session_state.pop("loaded_from_history", None)
                    st.toast("Novo documento detectado — resultados anteriores limpos.", icon=":material/sync:")
                if not is_running:
                    st.session_state["active_doc_hash"] = doc_hash

        with col_cfg:
            _render_active_config_card(api_key=api_key, experiments_cfg=experiments_cfg)

        if run_clicked and source_name and full_text and not is_running:
            _start_background_analysis(
                full_text=full_text,
                source_name=source_name,
                doc_hash=doc_hash,
                api_key=api_key,
                active_experiments=active_experiments,
                input_mode=input_mode,
                target_items=target_items,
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
        if st.session_state.get("show_completion_screen", False):
            _render_completion_screen(
                results=st.session_state["results"],
                source_name=st.session_state.get("source_name") or "Documento",
            )
        else:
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
