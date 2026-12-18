"""Métricas para comparar os experimentos.

1. Diagnóstico das seções: quantas o modelo considerou presentes, parciais ou ausentes.
2. Verificação de evidências: confere se cada trecho citado pelo modelo existe
   de fato no documento. Mede invenção (alucinação) sem nova chamada à API.
"""
import re
import unicodedata

import pandas as pd


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _evidence_found(trecho: str, normalized_document: str) -> bool:
    trecho_norm = _normalize(trecho)
    if not trecho_norm:
        return False
    if trecho_norm in normalized_document:
        return True
    # Tolera reticências ou cortes: aceita se todos os fragmentos de 4+ palavras existirem.
    fragments = [f for f in re.split(r"\s*(?:\.\.\.|…)\s*", trecho or "") if len(f.split()) >= 4]
    return bool(fragments) and all(_normalize(f) in normalized_document for f in fragments)


def check_evidences(data: dict, document_text: str) -> dict:
    """Marca cada evidência com `verificada` (True/False) e devolve o resumo."""
    normalized_document = _normalize(document_text)
    total = found = 0
    for item in data.get("resultado_esperado_gerado", {}).get("itens", []):
        for evidence in item.get("evidencias", []):
            ok = _evidence_found(evidence.get("trecho", ""), normalized_document)
            evidence["verificada"] = ok
            total += 1
            found += ok
    return {"total": total, "verificadas": found}


def compute_auditor_assertiveness(original_items: list[str], decisions: list[tuple[bool, str]]) -> dict:
    """Calcula a taxa de assertividade a partir da revisão do auditor.

    `decisions` é uma lista paralela a `original_items` contendo `(mantido, texto_editado)`.
    Um item mantido com texto não vazio conta como aprovado (sem edição ou com ajuste);
    um item desmarcado ou esvaziado conta como descartado.
    """
    total = len(original_items)
    aprovados_sem_edicao = 0
    aprovados_com_edicao = 0
    descartados = 0

    for original, (kept, edited) in zip(original_items, decisions):
        clean_edited = (edited or "").strip()
        if not kept or not clean_edited:
            descartados += 1
        elif _normalize(clean_edited) == _normalize(original):
            aprovados_sem_edicao += 1
        else:
            aprovados_com_edicao += 1

    aprovados = aprovados_sem_edicao + aprovados_com_edicao
    taxa_assertividade = round((aprovados / total) * 100, 1) if total else 0.0
    taxa_sem_edicao = round((aprovados_sem_edicao / total) * 100, 1) if total else 0.0

    return {
        "total": total,
        "aprovados": aprovados,
        "aprovados_sem_edicao": aprovados_sem_edicao,
        "aprovados_com_edicao": aprovados_com_edicao,
        "descartados": descartados,
        "taxa_assertividade": taxa_assertividade,
        "taxa_sem_edicao": taxa_sem_edicao,
    }


def compare_results(results: list[dict]) -> pd.DataFrame:
    has_sections = any(
        bool((r.get("data") or {}).get("diagnostico_secoes"))
        for r in results
    )
    has_comparison = any(
        bool((r.get("data") or {}).get("comparacao"))
        for r in results
    )
    is_direct_only = (
        bool(results)
        and all(r.get("input_mode") == "direct" for r in results)
        and not has_sections
    )

    rows = []
    for result in results:
        data = result.get("data") or {}
        status = [s.get("status") for s in data.get("diagnostico_secoes", [])]
        items = data.get("resultado_esperado_gerado", {}).get("itens", [])
        ev = result.get("evidence_check", {})
        review = result.get("auditor_review")
        judge = result.get("ai_judge")
        params = result.get("parameters") or {}
        if review and review.get("total", 0) > 0:
            assertiveness_str = f"{review['taxa_assertividade']:.0f}% ({review['aprovados']}/{review['total']})"
        else:
            assertiveness_str = "Não revisado" if data else "—"
        if judge and judge.get("nota_geral") is not None:
            judge_str = f"{judge['nota_geral']}% ({judge.get('judge_model', 'IA')})"
        else:
            judge_str = "Não avaliado" if data else "—"

        row = {
            "Experimento": result["experiment"],
            "Modelo": result.get("model", ""),
            "Parâmetros": ", ".join(f"{k}={v}" for k, v in params.items()) or "—",
        }
        if not is_direct_only:
            row["Seções presentes"] = status.count("presente")
            row["Parciais / só referência"] = status.count("parcial") + status.count("apenas referência")
            row["Ausentes"] = status.count("ausente")
        row["Itens gerados"] = len(items)
        row["Evidências verificadas"] = f"{ev['verificadas']}/{ev['total']}" if ev else "—"
        row["Assertividade (auditor)"] = assertiveness_str
        row["Nota IA (juiz)"] = judge_str
        if not is_direct_only or has_comparison:
            row["Melhor no geral"] = (
                (data.get("comparacao") or {}).get("melhor_no_geral", "sem seção original")
                if data
                else "—"
            )
        row["Tempo (s)"] = round(result.get("duration_seconds", 0), 1)
        row["Status"] = "Erro" if result.get("error") else "Concluído"
        rows.append(row)
    return pd.DataFrame(rows)
