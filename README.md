# AuditLens AI — Analisador de Documentos com IA

Aplicação Streamlit para apoio à elaboração do papel de trabalho **Entendimento do Objeto** na fase de planejamento de auditorias:

1. Lê documentos em **PDF pesquisável** (com numeração de páginas), **DOCX** (com títulos e tabelas), **texto colado** ou arquivos da pasta local `documentos/`.
2. Envia o documento inteiro à API Google Gemini, indicando quais seções têm maior peso na análise.
3. **Redige a seção Resultados Esperados**, com fundamentação e evidências literais verificadas automaticamente contra o texto do documento.
4. Faz um **diagnóstico das 14 seções do modelo** (*presente*, *parcial*, *apenas referência* ou *ausente*) e aponta possíveis inconsistências e observações para validação humana.
5. Executa até **três experimentos configuráveis** em segundo plano (com retry automático para erros temporários `503`/`429`) e compara os resultados.
6. Se o documento já tiver uma seção de Resultados Esperados, compara item a item a versão gerada com a original (em cards lado a lado ou tabela), aponta o veredito geral e sugere uma versão consolidada.
7. Permite revisar/editar os itens na aba **Revisão & Exportação**, calcular e registrar a **Taxa de Assertividade pelo Auditor** (aprovados sem edição, com ajuste e descartados) e acionar um **agente avaliador independente (*LLM-as-a-Judge*)** sob demanda (nota de 0 a 100% em 4 critérios fixos), com salvamento automático em `resultados/`.
8. Exporta o resultado revisado em **Word (`.docx`)**, **Markdown (`.md`)** ou **JSON**, além de salvar e reabrir análises em **Análises Salvas** (`resultados/`).
9. Possui tela dedicada de **Configurações** (API Key, **Modo Claro / Modo Escuro** nativo e ajuste de modelos, `temperature` e `top_p`) com persistência local automática.

## Requisitos

- Python 3.9 ou superior (recomendado 3.10+).
- Chave de API do Google Gemini (Free Tier ou pago).

## Instalação

No terminal, dentro desta pasta:

```bash
python -m venv .venv
```

Ative o ambiente virtual:

**Windows (PowerShell):**
```powershell
.venv\Scripts\Activate.ps1
```

**Windows (Prompt de Comando):**
```bat
.venv\Scripts\activate.bat
```

**Linux/macOS:**
```bash
source .venv/bin/activate
```

Instale as dependências:

```bash
pip install -r requirements.txt
```

## Executar

Opcionalmente, crie um arquivo `.env` a partir de `.env.example` para carregar a chave automaticamente:

```bash
cp .env.example .env
```

Preencha `GEMINI_API_KEY` no `.env` (ou informe a chave diretamente na tela **Configurações** do app).

Com o ambiente virtual ativado, execute:

```bash
streamlit run main.py
```

Abra o endereço local mostrado pelo Streamlit (normalmente `http://localhost:8501`).

### Navegação da interface

- **Análise**: envio de documento (upload, texto colado ou pasta `documentos/`), execução em segundo plano com acompanhamento em tempo real e **Painel Analítico** com seletor entre *Visão Geral* e cada experimento (*Resultados Esperados*, *Diagnóstico*, *Comparação × Original*, *Revisão & Exportação* e *JSON*).
- **Análises Salvas**: histórico local dos arquivos salvos em `resultados/`, permitindo reabrir no painel sem chamar a API novamente, baixar o JSON ou excluir com confirmação.
- **Configurações**: gerenciamento da `GEMINI_API_KEY`, alternância entre **Modo Claro** e **Modo Escuro**, ativação/desativação de cada experimento e ajuste de modelo, `temperature` e `top_p` (com botão para restaurar os padrões de `config.py`). As preferências são salvas localmente em `.streamlit/user_settings.json` (ignorado pelo Git).

## Estrutura

| Arquivo / Pasta | Função |
|---|---|
| `main.py` | Interface Streamlit (navegação, execução em segundo plano e painéis) |
| `theme.py` | Paletas nativas de Modo Claro e Modo Escuro do Streamlit |
| `ui_styles.py` | Layout, tokens CSS e componentes visuais próprios |
| `exporter.py` | Exportação dos resultados revisados em Word (`.docx`), Markdown (`.md`) e texto |
| `document_reader.py` | Leitura de PDF e DOCX |
| `prompt.py` | Instruções e prioridades de leitura do documento |
| `schemas.py` | Formato obrigatório das respostas (`AnaliseDocumento` e `AvaliacaoJuiz`) |
| `ai_processor.py` | Chamadas ao Gemini, retry automático (`503`/`429`), experimentos e agente avaliador (*LLM-as-a-Judge*) |
| `evaluator.py` | Tabela comparativa, verificação automática das evidências e cálculo da taxa de assertividade |
| `config.py` | Modelos sugeridos e parâmetros padrão dos experimentos |
| `assets/` | Logo (versões clara e escura) e favicon da aplicação |
| `.streamlit/config.toml` | Configuração padrão de tema e barra do Streamlit |

## Como o documento é lido

O documento inteiro é enviado, e o prompt indica o peso de cada parte:
- **Peso alto:** objeto, objetivo, contextualização, objetivos/indicadores/metas, descritivo do processo e riscos.
- **Peso médio:** marco regulatório, controle interno e metodologia.
- **Peso baixo (contexto):** participantes, aspecto organizacional, sistemas e contas contábeis.
- **Ignorado:** sumário, assinaturas, datas e links.

A resposta segue um formato fixo (`schemas.py`). Cada item do Resultado Esperado traz trechos copiados do documento como evidência, e o app confere se esses trechos existem de fato. A métrica **Evidências verificadas** indica quantos trechos foram confirmados literalmente; valores baixos sinalizam possível paráfrase excessiva ou invenção do modelo.

## Comparação com a seção existente

Depois de redigir a sua versão, o modelo procura no documento uma seção de Resultados Esperados. Se encontrar, monta a comparação ponto a ponto:

| Gerado pela IA | Documento | Escolha | Justificativa |
|---|---|---|---|
| item semelhante | item semelhante | o melhor dos dois | … |
| item só da IA | — | Gerado ou Descartar | … |
| — | item só do documento | Documento ou Descartar | … |

Em seguida indica qual versão é **melhor no geral** e sugere uma **versão consolidada** com os pontos escolhidos.
Limitação: a comparação é feita pelo mesmo modelo que gerou o texto, que pode tender a favorecer a própria versão.

## Os três experimentos padrão

Os valores iniciais ficam em `config.py` e podem ser ajustados a qualquer momento pela tela **Configurações**:
- `gemini-3.1-flash-lite` — temperature 0.1, top-p 0.8.
- `gemini-3.6-flash` — temperature 0.5, top-p 0.9.
- `gemini-3.5-flash-lite` — temperature 0.2, top-p 0.8.

A disponibilidade dos modelos e dos parâmetros pode variar conforme a versão da API e a conta. Se uma configuração falhar, o erro aparecerá apenas naquele experimento.

## Observações importantes

- Só o texto é enviado à IA; imagens são ignoradas. Não há OCR: PDFs que sejam apenas imagens precisam passar por OCR antes, ou o texto pode ser colado manualmente.
- O texto integral do documento é enviado à API. Considere confidencialidade, proteção de dados e políticas institucionais antes de usar documentos reais.
- Não coloque sua chave API no código-fonte, no Git ou em arquivos compartilhados.
- O Resultado Esperado gerado é uma **proposta** e deve ser revisado pelo auditor. As evidências servem para facilitar essa conferência.
- Documentos muito extensos podem exceder limites de contexto ou de requisição. Nesse caso, será necessário implementar divisão em blocos (chunking) e consolidação.
- A tabela comparativa é uma comparação simples (seções, itens e evidências), não uma avaliação automática de qualidade jurídica ou de auditoria.

## Deploy e Releases (Streamlit Community Cloud)

- **App publicado:** [auditlens-ai-app.streamlit.app](https://auditlens-ai-app.streamlit.app/)
- O projeto detecta automaticamente a execução em nuvem (Streamlit Community Cloud, Hugging Face Spaces ou `IS_CLOUD_DEPLOY=true`), garantindo **isolamento completo por sessão** (chaves de API manuais e análises salvas nunca são gravadas no disco compartilhado do servidor).
- Quando `GEMINI_API_KEY` está configurada no ambiente/Secrets, o campo de chave de API é **ocultado por completo** na interface. Se estiver vazia, cada visitante pode informar a própria chave com segurança na tela **Configurações**.

### Como funciona o deploy por tag
O app em produção acompanha a branch **`production`**, atualizada automaticamente pelo workflow [.github/workflows/release.yml](.github/workflows/release.yml) sempre que uma tag `v*` é publicada:

1. Faça o merge das alterações na `main`.
2. Crie uma nova release pela interface do GitHub (**Releases → Draft a new release → Create new tag `v1.0.1` on publish**) ou pelo terminal:
   ```powershell
   git checkout main
   git pull origin main
   git tag -a v1.0.1 -m "Descrição da versão"
   git push origin v1.0.1
   ```
3. O GitHub Actions valida a sintaxe, atualiza a branch `production`, cria a Release (caso ainda não exista) e o Streamlit Cloud publica automaticamente a nova versão.

## Personalização

Edite `prompt.py` para ajustar as instruções e prioridades e `schemas.py` para mudar o formato da resposta. Os modelos e parâmetros podem ser alterados diretamente pela tela **Configurações** ou ajustados como padrão em `config.py`. Para regras de arquitetura e contribuição, consulte [AGENTS.md](AGENTS.md).

## Licença

Distribuído sob a licença **MIT**. Veja [LICENSE](LICENSE) para mais detalhes.
