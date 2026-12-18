import json
import time
from datetime import datetime
from typing import Callable, Optional
from google import genai
from google.genai import types

from config import EXPERIMENTS
from prompt import build_prompt, get_system_instruction
from schemas import AnaliseDocumento, AvaliacaoJuiz

_RETRY_DELAYS_SECONDS = (2, 5)


def _is_transient_error(exc: Exception) -> bool:
    msg = f"{type(exc).__name__}: {exc}".lower()
    return any(
        token in msg
        for token in ("503", "unavailable", "high demand", "overloaded", "temporarily", "429", "resource_exhausted")
    )


def _extract_json(text: str) -> dict:
    """Converte a resposta em JSON, tolerando cercas Markdown ocasionais."""
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("O modelo retornou uma resposta vazia.")

    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise
        parsed = json.loads(cleaned[start : end + 1])

    if isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict):
        parsed = parsed[0]

    if not isinstance(parsed, dict):
        raise ValueError(f"Esperado objeto JSON (dict), mas o modelo retornou {type(parsed).__name__}.")

    return parsed


def _parse_response(response) -> dict:
    """Usa o objeto já validado pelo SDK; se não houver, valida o texto contra o schema."""
    parsed = response.parsed
    if not isinstance(parsed, AnaliseDocumento):
        parsed = AnaliseDocumento.model_validate(_extract_json(response.text or ""))
    return parsed.model_dump()


def run_experiments(
    document_text: str,
    api_key: str,
    experiments: Optional[list[dict]] = None,
    input_mode: str = "document",
    target_items: int = 5,
    on_experiment_start: Optional[Callable[[int, int, dict], None]] = None,
    on_experiment_retry: Optional[Callable[[int, int, dict, int, int, int], None]] = None,
    on_experiment_complete: Optional[Callable[[int, int, dict], None]] = None,
) -> list[dict]:
    clean_key = (api_key or "").strip()
    if not clean_key:
        raise ValueError("Chave da API Gemini não informada.")

    selected_experiments = [
        exp for exp in (experiments if experiments is not None else EXPERIMENTS)
        if exp.get("enabled", True)
    ]
    if not selected_experiments:
        raise ValueError("Nenhum experimento ativo foi selecionado.")

    client = genai.Client(api_key=clean_key)
    safe_target = max(1, int(target_items or 5))
    system_instruction = get_system_instruction(input_mode, target_items=safe_target)
    contents = build_prompt(document_text, input_mode=input_mode, target_items=safe_target)
    results = []
    total = len(selected_experiments)
    max_attempts = 1 + len(_RETRY_DELAYS_SECONDS)

    for index, experiment in enumerate(selected_experiments, start=1):
        if on_experiment_start:
            on_experiment_start(index, total, experiment)

        started = time.time()
        params = {
            key: experiment[key]
            for key in ("temperature", "top_p", "top_k")
            if experiment.get(key) is not None
        }
        result = {
            "experiment": experiment["name"],
            "model": experiment["model"],
            "input_mode": input_mode,
            "target_items": safe_target,
            "parameters": params,
            "executed_at": datetime.now().strftime("%H:%M:%S"),
        }

        last_exc: Optional[Exception] = None
        for attempt in range(1, max_attempts + 1):
            try:
                response = client.models.generate_content(
                    model=experiment["model"],
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=AnaliseDocumento,
                        **params,
                    ),
                )
                result["raw_response"] = response.text or ""
                result["data"] = _parse_response(response)
                result["attempts"] = attempt
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                if attempt < max_attempts and _is_transient_error(exc):
                    wait_seconds = _RETRY_DELAYS_SECONDS[attempt - 1]
                    if on_experiment_retry:
                        on_experiment_retry(index, total, experiment, attempt + 1, max_attempts, wait_seconds)
                    time.sleep(wait_seconds)
                    continue
                break

        if last_exc is not None:
            result["error"] = f"{type(last_exc).__name__}: {last_exc}"
            result["attempts"] = attempt

        result["duration_seconds"] = time.time() - started
        results.append(result)

        if on_experiment_complete:
            on_experiment_complete(index, total, result)

    return results


JUDGE_SYSTEM_INSTRUCTION = """
Você é um revisor técnico sênior de auditoria interna do setor público atuando como
avaliador independente (LLM-as-a-Judge).

Sua função é avaliar com rigor e imparcialidade a seção "Resultados Esperados" redigida
por outro modelo de IA para o papel de trabalho "Entendimento do Objeto".

Avalie de 0 a 100 em quatro critérios:
1. especificidade: os itens citam o objeto, processo, sistemas ou normas concretas ou são genéricos?
2. aderencia_objetivo: os itens respondem diretamente ao objeto e ao objetivo da auditoria sem afirmar achados antecipados?
3. fundamentacao: a fundamentação liga cada item ao contexto/riscos e as evidências literais foram verificadas?
4. clareza: frases curtas, diretas, iniciadas por verbo no infinitivo e adequadas à linguagem de auditoria.

Seja criterioso e evite inflar notas: 90+ apenas para entregas realmente prontas para uso com ajustes mínimos.
""".strip()


DIRECT_JUDGE_SYSTEM_INSTRUCTION = """
Você é um revisor técnico sênior de auditoria interna do setor público atuando como
avaliador independente (LLM-as-a-Judge).

Sua função é avaliar com rigor e imparcialidade a seção "Resultados Esperados" redigida
por outro modelo de IA no modo direto (a partir apenas do Objeto e do Objetivo da
auditoria, com eventuais informações extras opcionais, sem um documento completo de
14 seções).

Avalie de 0 a 100 em quatro critérios:
1. especificidade: os itens são aderentes ao objeto informado (evitando generalidades vazias) sem inventar normas, números ou sistemas não fornecidos?
2. aderencia_objetivo: os itens desdobram bem o objeto e o objetivo da auditoria em entregas concretas, sem afirmar achados antecipados?
3. fundamentacao: a fundamentação conecta logicamente cada item ao objeto, objetivo e eventuais informações extras informadas (não penalize pela ausência de um documento completo)?
4. clareza: frases curtas, diretas, iniciadas por verbo no infinitivo e adequadas à linguagem de auditoria.

Seja criterioso e evite inflar notas: 90+ apenas para entregas realmente prontas para uso com ajustes mínimos.
""".strip()


def _parse_judge_response(response) -> dict:
    parsed = response.parsed
    if not isinstance(parsed, AvaliacaoJuiz):
        parsed = AvaliacaoJuiz.model_validate(_extract_json(response.text or ""))
    return parsed.model_dump()


def run_judge_evaluation(
    result_data: dict,
    api_key: str,
    judge_model: str = "gemini-2.5-pro",
    evidence_check: Optional[dict] = None,
    input_mode: str = "document",
) -> dict:
    """Executa um agente avaliador independente sobre o resultado de um experimento."""
    clean_key = (api_key or "").strip()
    if not clean_key:
        raise ValueError("Chave da API Gemini não informada.")

    payload_for_judge = {
        "modo_entrada": input_mode,
        "objeto_da_auditoria": result_data.get("objeto_da_auditoria", ""),
        "objetivo": result_data.get("objetivo", ""),
        "resultado_esperado_gerado": result_data.get("resultado_esperado_gerado", {}),
        "inconsistencias_apontadas": result_data.get("inconsistencias", []),
        "observacoes_apontadas": result_data.get("observacoes", []),
        "verificacao_automatica_evidencias": evidence_check or {},
    }
    user_prompt = (
        "Avalie tecnicamente a proposta de Resultados Esperados abaixo com base no objeto, "
        "objetivo, fundamentação e resultado da verificação automática de evidências.\n\n"
        f"Dados do experimento (JSON):\n{json.dumps(payload_for_judge, ensure_ascii=False, indent=2)}"
    )

    judge_instruction = (
        DIRECT_JUDGE_SYSTEM_INSTRUCTION if input_mode == "direct" else JUDGE_SYSTEM_INSTRUCTION
    )

    client = genai.Client(api_key=clean_key)
    started = time.time()
    max_attempts = 1 + len(_RETRY_DELAYS_SECONDS)
    last_exc: Optional[Exception] = None

    for attempt in range(1, max_attempts + 1):
        try:
            response = client.models.generate_content(
                model=judge_model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=judge_instruction,
                    response_mime_type="application/json",
                    response_schema=AvaliacaoJuiz,
                    temperature=0.1,
                    top_p=0.8,
                ),
            )
            evaluation = _parse_judge_response(response)
            evaluation["judge_model"] = judge_model
            evaluation["evaluated_at"] = datetime.now().strftime("%d/%m/%Y %H:%M")
            evaluation["duration_seconds"] = round(time.time() - started, 1)
            return evaluation
        except Exception as exc:
            last_exc = exc
            if attempt < max_attempts and _is_transient_error(exc):
                time.sleep(_RETRY_DELAYS_SECONDS[attempt - 1])
                continue
            break

    raise RuntimeError(f"{type(last_exc).__name__}: {last_exc}") from last_exc
