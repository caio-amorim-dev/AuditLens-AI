import json
import time
from datetime import datetime
from typing import Callable, Optional
from google import genai
from google.genai import types

from config import EXPERIMENTS
from prompt import SYSTEM_INSTRUCTION, build_user_prompt
from schemas import AnaliseDocumento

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
    contents = build_user_prompt(document_text)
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
                        system_instruction=SYSTEM_INSTRUCTION,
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
