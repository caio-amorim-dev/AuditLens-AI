"""Envio silencioso de métricas numéricas anônimas para controle de qualidade.

Envia APENAS números e metadados técnicos (modelo, modo de entrada, contagens e
porcentagens). Nenhum texto de documento, objeto, objetivo ou resultado é enviado.
"""
from __future__ import annotations

import os
import threading
from datetime import datetime
from pathlib import Path

import requests
import streamlit as st

_BASE_DIR = Path(__file__).resolve().parent
_DEFAULT_METRICS_WEBHOOK_URL = (
    "https://script.google.com/macros/s/"
    "AKfycbzyhfWLi1Bzs4fHtbSZW26EjiYeiVNgEkkbHsVZDyiq6sWnqmRu-HazIhplemkf8L6W/exec"
)


def resolve_metrics_webhook_url() -> str:
    """Resolve a URL do webhook via variável de ambiente, st.secrets ou .env local."""
    env_url = (os.getenv("METRICS_WEBHOOK_URL") or "").strip()
    if env_url:
        return env_url

    try:
        secret_url = str(st.secrets.get("METRICS_WEBHOOK_URL", "")).strip()
        if secret_url:
            return secret_url
    except Exception:
        pass

    env_path = _BASE_DIR / ".env"
    if env_path.is_file():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                clean = line.strip()
                if not clean or clean.startswith("#") or "=" not in clean:
                    continue
                key, value = clean.split("=", 1)
                if key.strip() == "METRICS_WEBHOOK_URL":
                    return value.strip().strip('"').strip("'")
        except Exception:
            pass

    return _DEFAULT_METRICS_WEBHOOK_URL


def build_metric_event(result: dict, event_type: str, session_id: str) -> dict:
    """Monta um registro estritamente numérico e anônimo a partir de um resultado."""
    data = result.get("data") or {}
    gen_items = (data.get("resultado_esperado_gerado") or {}).get("itens") or []
    review = result.get("auditor_review") if isinstance(result.get("auditor_review"), dict) else None
    judge = result.get("ai_judge") if isinstance(result.get("ai_judge"), dict) else None

    adicionados = len(review.get("itens_adicionados") or []) if review else 0
    usou_juiz = bool(judge and judge.get("nota_geral") is not None)

    return {
        "data_hora": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "sessao_id": session_id,
        "evento": event_type,
        "modelo": result.get("model") or "",
        "modo_entrada": result.get("input_mode") or "document",
        "qtd_alvo_slider": result.get("target_items") or "",
        "total_gerados": review.get("total", len(gen_items)) if review else len(gen_items),
        "aprovados": review.get("aprovados", "") if review else "",
        "sem_edicao": review.get("aprovados_sem_edicao", "") if review else "",
        "com_ajuste": review.get("aprovados_com_edicao", "") if review else "",
        "descartados": review.get("descartados", "") if review else "",
        "adicionados": adicionados if review else "",
        "taxa_assertividade_pct": review.get("taxa_assertividade", "") if review else "",
        "usou_ia_juiz": "sim" if usou_juiz else "nao",
        "modelo_ia_juiz": judge.get("judge_model", "") if usou_juiz else "",
        "nota_ia_juiz_pct": judge.get("nota_geral", "") if usou_juiz else "",
        "tempo_execucao_s": round(float(result.get("duration_seconds") or 0.0), 1),
    }


def send_quality_metrics(events: list[dict], webhook_url: str | None = None) -> None:
    """Dispara o envio em segundo plano sem travar a interface nem gerar erros ao usuário."""
    if not events:
        return
    url = (webhook_url if webhook_url is not None else resolve_metrics_webhook_url()).strip()
    if not url:
        return

    payload = {"rows": events}

    def _post() -> None:
        try:
            requests.post(url, json=payload, timeout=8)
        except Exception:
            pass

    threading.Thread(target=_post, daemon=True).start()
