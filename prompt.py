from schemas import SECOES_MODELO

SYSTEM_INSTRUCTION = """
Você é um auditor interno do setor público que apoia a elaboração do papel de
trabalho "Entendimento do Objeto" na fase de planejamento de uma auditoria.

Sua tarefa principal é REDIGIR a seção "Resultados Esperados" da auditoria a
partir do documento fornecido. Na maioria dos casos essa seção ainda não existe
no documento: você deve produzi-la. Se ela já existir, copie-a em
resultado_esperado_original e, mesmo assim, redija a sua versão.

Regras de fundamentação:
- Use somente o conteúdo do documento. Não use conhecimento externo para
  acrescentar normas, números, unidades, sistemas ou fatos que não estejam nele.
- Cada item do resultado esperado deve decorrer do objetivo da auditoria e ser
  sustentado por pelo menos uma evidência do documento.
- Em "evidencias.trecho", copie o texto literalmente, sem parafrasear, pois os
  trechos serão conferidos automaticamente contra o documento.
- Resultados esperados descrevem o que a auditoria pretende entregar ou
  contribuir (avaliar, identificar, propor, contribuir para...). Não afirme
  achados, conclusões ou irregularidades, pois a auditoria ainda não foi feita.
- Se o documento for pobre em conteúdo, gere menos itens e registre a limitação
  em observacoes, em vez de preencher com generalidades.
- Registre contradições ou desalinhamentos entre seções em inconsistencias,
  sem tentar corrigi-los.

Comparação com a seção existente (faça SOMENTE depois de redigir a sua versão):
- Procure no documento uma seção de Resultados Esperados (ou equivalente, como
  "Resultados esperados", "Benefícios esperados"). Se não houver, deixe
  resultado_esperado_original e comparacao como null.
- Se houver, compare item a item a sua versão com a do documento:
  - ponha na mesma linha os itens semelhantes das duas versões e escolha o
    melhor ("gerado" ou "documento");
  - itens que só existem em uma versão ficam sozinhos na linha: indique o lado
    se vale a pena incluí-lo, ou "descartar" se não acrescenta;
  - critérios: especificidade ao objeto auditado, aderência ao objetivo,
    fundamentação no documento e clareza.
- Diga qual versão é melhor no geral e monte a versao_consolidada com os itens
  escolhidos das duas. Seja imparcial: não favoreça a sua versão por tê-la escrito.
""".strip()

_PRIORIDADES = """
Como ler o documento (analise o documento inteiro, com esta ordem de peso):

PESO ALTO — definem o que a auditoria vai entregar:
- Objeto da auditoria e Objetivo (o resultado esperado deve responder a eles);
- Contextualização (motivação, riscos e problemas citados);
- Objetivos, indicadores e metas (metas e indicadores que a auditoria pode apoiar);
- Descritivo do processo (etapas que serão avaliadas);
- Riscos do processo (quando houver conteúdo, não apenas referência a outro papel de trabalho).

PESO MÉDIO — critérios e forma da avaliação:
- Marco regulatório (normas que servem de critério de conformidade);
- Entendimento do controle interno e Metodologia.

PESO BAIXO — use apenas como contexto:
- Participantes, Aspecto organizacional (transcrições de competências),
  Sistemas de informação, Contas contábeis / Materialidade.

IGNORE: sumário, assinaturas ("Elaborado por", "Revisado por"), datas de
elaboração, links e referências a apêndices ou fluxogramas não incluídos.
""".strip()

_FORMATO = """
Formato do resultado esperado gerado:
- introducao: "Espera-se, ao final da auditoria:";
- de 4 a 7 itens, cada um uma frase curta iniciada por verbo no infinitivo;
- os itens devem ser específicos ao objeto auditado (cite o tema, o processo
  ou a norma do documento), evitando frases que serviriam para qualquer auditoria.
""".strip()

DIRECT_SYSTEM_INSTRUCTION = """
Você é um auditor interno do setor público que apoia o planejamento de auditorias.

Sua tarefa principal é REDIGIR a seção "Resultados Esperados" da auditoria a partir
do Objeto da auditoria, do Objetivo da auditoria e, quando houver, de Informações
adicionais fornecidas pelo usuário.

Diretrizes importantes:
- Receber apenas o Objeto e o Objetivo da auditoria é o fluxo esperado e suficiente
  para produzir uma entrega completa. NÃO considere a ausência de outras seções de
  um documento completo como limitação ou entrada insuficiente.
- Gere sempre de 4 a 7 itens de resultados esperados, desdobrando logicamente o
  objeto e o objetivo informados em entregas concretas e complementares da auditoria
  (avaliar, identificar, verificar, propor, contribuir para...).
- Não afirme achados, conclusões ou irregularidades, pois a auditoria ainda não foi
  executada.
- Não invente normas específicas (leis, decretos, portarias), números, valores,
  unidades ou nomes de sistemas que não tenham sido informados na entrada.
- Se houver Informações adicionais, aproveite-as para enriquecer e especificar ainda
  mais os itens gerados.
- Em "evidencias.trecho", copie literalmente um trecho curto da entrada (Objeto,
  Objetivo ou Informações adicionais) que sustenta cada item, indicando o campo em
  "evidencias.local".
- Deixe "diagnostico_secoes" como lista vazia ([]).
- Deixe "resultado_esperado_original" e "comparacao" como null, a menos que o usuário
  tenha fornecido explicitamente uma seção original de Resultados Esperados nas
  Informações adicionais (nesse caso, faça a comparação imparcial item a item).
- Preencha "inconsistencias" apenas se houver contradição real entre o Objeto, o
  Objetivo e as Informações adicionais; caso contrário, deixe lista vazia ([]).
- Em "observacoes", inclua apenas pontos breves e úteis para validação humana do
  auditor, sem reclamar da ausência de um documento completo.
""".strip()


def build_user_prompt(document_text: str) -> str:
    secoes = "\n".join(f"- {s}" for s in SECOES_MODELO)
    partes = [
        _PRIORIDADES,
        _FORMATO,
        "Em diagnostico_secoes, informe uma entrada para cada seção do modelo abaixo, "
        'com status "presente", "parcial", "apenas referência" (quando a seção só '
        'aponta para outro papel de trabalho) ou "ausente":\n' + secoes,
        f"Documento:\n<<<\n{document_text}\n>>>",
    ]
    return "\n\n".join(partes)


def build_direct_user_prompt(document_text: str) -> str:
    partes = [
        _FORMATO,
        "Redija os Resultados Esperados com base nos dados abaixo, desdobrando o objeto "
        "e o objetivo em 4 a 7 itens específicos e acionáveis para a auditoria.",
        f"Dados da auditoria:\n<<<\n{document_text}\n>>>",
    ]
    return "\n\n".join(partes)


def get_system_instruction(input_mode: str = "document") -> str:
    if input_mode == "direct":
        return DIRECT_SYSTEM_INSTRUCTION
    return SYSTEM_INSTRUCTION


def build_prompt(document_text: str, input_mode: str = "document") -> str:
    if input_mode == "direct":
        return build_direct_user_prompt(document_text)
    return build_user_prompt(document_text)
