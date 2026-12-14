"""Exportação dos resultados revisados em texto simples, Markdown e DOCX."""
import io
from datetime import datetime

from docx import Document
from docx.shared import Pt, RGBColor


def build_plain_text_section(intro_text: str, selected_items: list[str]) -> str:
    lines = []
    if intro_text.strip():
        lines.append(intro_text.strip())
    for item in selected_items:
        clean = item.strip()
        if clean:
            lines.append(f"- {clean}")
    return "\n".join(lines)


def build_markdown_export(
    source_name: str,
    experiment_name: str,
    model_name: str,
    data: dict,
    intro_text: str,
    selected_items: list[str],
    include_notes: bool = True,
) -> str:
    generated_at = datetime.now().strftime("%d/%m/%Y %H:%M")
    parts = [
        "# Resultados Esperados — Papel de Trabalho (Entendimento do Objeto)",
        "",
        f"- **Documento de origem:** {source_name or 'Não informado'}",
        f"- **Experimento:** {experiment_name} (`{model_name}`)",
        f"- **Gerado em:** {generated_at}",
        "",
        "## Contexto da Auditoria",
        f"**Objeto:** {data.get('objeto_da_auditoria', '—')}",
        "",
        f"**Objetivo:** {data.get('objetivo', '—')}",
        "",
        "## Resultados Esperados",
    ]
    if intro_text.strip():
        parts.append(intro_text.strip())
        parts.append("")

    for item in selected_items:
        clean = item.strip()
        if clean:
            parts.append(f"- {clean}")

    if include_notes:
        inconsistencies = data.get("inconsistencias") or []
        observations = data.get("observacoes") or []
        if inconsistencies:
            parts.extend(["", "## Possíveis Inconsistências Apontadas"])
            parts.extend(f"- {issue}" for issue in inconsistencies)
        if observations:
            parts.extend(["", "## Observações para Validação Humana"])
            parts.extend(f"- {obs}" for obs in observations)

    return "\n".join(parts) + "\n"


def build_docx_export(
    source_name: str,
    experiment_name: str,
    model_name: str,
    data: dict,
    intro_text: str,
    selected_items: list[str],
    include_notes: bool = True,
) -> bytes:
    doc = Document()

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(11)

    title = doc.add_heading("Resultados Esperados — Entendimento do Objeto", level=1)
    for run in title.runs:
        run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    meta = doc.add_paragraph()
    meta_run = meta.add_run(
        f"Origem: {source_name or 'Não informado'}  |  "
        f"Modelo: {model_name} ({experiment_name})  |  "
        f"Gerado em: {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    )
    meta_run.font.size = Pt(9)
    meta_run.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

    doc.add_heading("Contexto da Auditoria", level=2)
    p_obj = doc.add_paragraph()
    p_obj.add_run("Objeto da auditoria: ").bold = True
    p_obj.add_run(data.get("objeto_da_auditoria") or "—")

    p_goal = doc.add_paragraph()
    p_goal.add_run("Objetivo: ").bold = True
    p_goal.add_run(data.get("objetivo") or "—")

    doc.add_heading("Resultados Esperados", level=2)
    if intro_text.strip():
        doc.add_paragraph(intro_text.strip())

    for item in selected_items:
        clean = item.strip()
        if clean:
            doc.add_paragraph(clean, style="List Bullet")

    if include_notes:
        inconsistencies = data.get("inconsistencias") or []
        observations = data.get("observacoes") or []
        if inconsistencies:
            doc.add_heading("Possíveis Inconsistências", level=2)
            for issue in inconsistencies:
                doc.add_paragraph(issue, style="List Bullet")
        if observations:
            doc.add_heading("Observações para Validação Humana", level=2)
            for obs in observations:
                doc.add_paragraph(obs, style="List Bullet")

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
