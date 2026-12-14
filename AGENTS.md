# AGENTS.md — Guia para Agentes de IA e Contribuidores

Este documento descreve a arquitetura, convenções e regras críticas do **AuditLens AI** para orientar agentes de codificação e colaboradores.

## Visão Geral

Aplicação **Streamlit** em Python que lê o papel de trabalho **Entendimento do Objeto** (PDF pesquisável, DOCX ou texto colado), utiliza a API **Google Gemini** com saída estruturada (`response_schema` via Pydantic) para redigir a seção **Resultados Esperados**, verifica automaticamente as evidências literais no documento, permite avaliação humana (**Taxa de Assertividade**) e avaliação independente por outro modelo (**LLM-as-a-Judge**), além de exportar em **Word (`.docx`)**, **Markdown (`.md`)** e **JSON**.

## Mapa de Arquivos

| Arquivo / Pasta | Responsabilidade |
|---|---|
| `main.py` | Interface Streamlit: navegação (`Análise`, `Análises Salvas`, `Configurações`), execução em segundo plano (`threading` + `@st.fragment`), curadoria e painéis |
| `theme.py` | Paletas nativas de **Modo Claro** e **Modo Escuro** aplicadas via `streamlit.config` |
| `ui_styles.py` | Tokens CSS (`.light`/`.dark`) e componentes HTML próprios (sem sobrescrever widgets nativos do Streamlit) |
| `ai_processor.py` | Chamadas à API Gemini, retry automático para erros temporários (`503`/`429`), execução de experimentos e agente avaliador (`run_judge_evaluation`) |
| `schemas.py` | Schemas Pydantic (`AnaliseDocumento`, `AvaliacaoJuiz`) usados como `response_schema` |
| `prompt.py` | Instruções de sistema e prioridades de leitura das seções do documento |
| `evaluator.py` | Verificação literal de evidências, tabela comparativa e cálculo de assertividade do auditor |
| `exporter.py` | Geração de arquivos `.docx`, `.md` e texto simples pronto para cópia |
| `document_reader.py` | Extração de texto estruturado de PDF (PyMuPDF) e DOCX (`python-docx`) |
| `config.py` | Experimentos padrão (`EXPERIMENTS`) e modelos sugeridos (`SUGGESTED_MODELS`) |
| `assets/` | Logo clara (`auditlens-logo.png`), logo escura (`auditlens-logo-dark.png`) e favicon (`auditlens-favicon.png`) |
| `.streamlit/config.toml` | Configuração padrão de tema e `toolbarMode = "minimal"` |
| `.github/workflows/release.yml` | Valida sintaxe, atualiza a branch `production` e cria GitHub Release a cada tag `v*` |

## Regras Críticas (Não Quebrar)

### 1. Tema Claro / Escuro — Nunca usar hacks CSS em widgets nativos
- **Não** estilize widgets nativos do Streamlit (`st.dataframe`, `st.button`, `st.segmented_control`, `st.toast`, `st.expander`, `st.alert`, `st.file_uploader`, `st.json`) com overrides de cor em `ui_styles.py`.
- As cores nativas pertencem exclusivamente a `theme.py` e `.streamlit/config.toml`.
- Todo HTML próprio em `main.py` e `ui_styles.py` deve usar apenas variáveis CSS (`var(--text)`, `var(--muted)`, `var(--surface)`, `var(--border)`, etc.) — **nunca** cores hexadecimais fixas em HTML inline.
- Ao montar HTML dentro de `st.markdown(..., unsafe_allow_html=True)`, evite linhas em branco antes de tags indentadas (4+ espaços fazem o parser Markdown renderizar como bloco de código) e sempre escape dados dinâmicos com `html.escape()`.

### 2. Segurança de Credenciais (`GEMINI_API_KEY`)
- Ordem de resolução: `os.getenv("GEMINI_API_KEY")` → `st.secrets["GEMINI_API_KEY"]` → `.env` local → entrada manual do usuário.
- Se `GEMINI_API_KEY` já vier definida pelo ambiente/Secrets/`.env` (`_has_managed_api_key() == True`), **o campo de API Key não deve ser renderizado nem exposto na interface** de forma alguma.
- Nunca commite `.env`, `.streamlit/secrets.toml` ou `.streamlit/user_settings.json` (todos ignorados no `.gitignore`).

### 3. Isolamento Multiusuário na Nuvem (`_is_cloud_environment()`)
- Em ambiente compartilhado (Streamlit Community Cloud, Hugging Face Spaces ou `IS_CLOUD_DEPLOY=true`):
  - Nunca gravar chaves manuais nem configurações em disco compartilhado (`.streamlit/user_settings.json`).
  - Nunca gravar ou listar análises de outros usuários na pasta `resultados/` — manter em `st.session_state["cloud_saved_results"]` por sessão.
  - Nunca chamar `apply_native_theme()` globalmente na nuvem (pois `config.set_option` afeta todas as sessões simultâneas no servidor).

### 4. Execução em Segundo Plano
- A thread trabalhadora em `_start_background_analysis()` **nunca** deve chamar funções `st.*` diretamente (evita erros de `ScriptRunContext`). Toda comunicação com a UI passa pelo dicionário `job` protegido por `threading.Lock` e lido no fragmento `_poll_background_analysis()`.

### 5. Ícones e Visual
- Use **Google Material Symbols** nativos do Streamlit (`icon=":material/...:"`) em botões, badges e toasts em vez de emojis.

## Verificação e Testes

Antes de abrir Pull Request ou gerar release:

```powershell
# 1. Verificação de sintaxe em todos os módulos
.venv\Scripts\python.exe -m py_compile main.py ai_processor.py config.py document_reader.py evaluator.py exporter.py prompt.py schemas.py theme.py ui_styles.py

# 2. Smoke test da interface via AppTest
.venv\Scripts\python.exe -c "from streamlit.testing.v1 import AppTest; at = AppTest.from_file('main.py', default_timeout=20); at.run(); assert not at.exception, at.exception; print('OK')"
```

## Fluxo de Desenvolvimento e Deploy

1. Crie sempre uma branch a partir da `main` (`feat/...`, `fix/...`, `docs/...`) e abra PR para `main`.
2. O app em produção no Streamlit Community Cloud acompanha a branch **`production`**, que é atualizada automaticamente via `.github/workflows/release.yml` quando uma tag `v*` (ex.: `v1.0.1`, `v1.1.0`) é publicada (pelo terminal ou por **Releases → Draft a new release** no GitHub).
