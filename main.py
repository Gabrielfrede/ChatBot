import json
import re
import unicodedata
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

PASTA = Path(__file__).resolve().parent
ARQUIVO_AGENDA = PASTA / "agenda.json"


def normalizar(texto):
    texto = unicodedata.normalize("NFD", texto.casefold())
    texto = "".join(letra for letra in texto if not unicodedata.combining(letra))
    return " ".join(texto.split()).rstrip("?!.").rstrip()


def ler_json(caminho):
    # utf-8-sig também aceita arquivos salvos com marcador UTF-8.
    with caminho.open(encoding="utf-8-sig") as arquivo:
        return json.load(arquivo)


def mostrar_vagas(agenda, especialidade):
    vagas = [
        vaga for vaga in agenda
        if normalizar(vaga["especialidade"]) == normalizar(especialidade)
        and vaga["status"] == "disponivel"
    ]

    if not vagas:
        print(f"ClínicaBot: Não há vagas disponíveis para {especialidade}.")

    for vaga in vagas:
        ano, mes, dia = vaga["data"].split("-")
        print(f'  {vaga["id"]} - {dia}/{mes}/{ano} às {vaga["hora"]}')

    return vagas


def identificar_especialidade(mensagem, agenda):
    especialidades = {vaga["especialidade"] for vaga in agenda}
    encontradas = [
        nome for nome in especialidades
        if re.search(rf"\b{re.escape(normalizar(nome))}\b", mensagem)
    ]
    if len(encontradas) == 1:
        return encontradas[0]
    return None


def agendar(agenda, especialidade=None):
    if especialidade is None:
        especialidades = {
            normalizar(vaga["especialidade"]): vaga["especialidade"]
            for vaga in agenda
        }
        print("ClínicaBot: Qual especialidade você deseja?")
        print("Opções:", ", ".join(especialidades.values()))
        escolha = normalizar(input("Você: "))
        especialidade = especialidades.get(escolha)

        if especialidade is None:
            print("ClínicaBot: Especialidade não encontrada. Agendamento encerrado.")
            return

    print(f"ClínicaBot: Vagas de {especialidade}:")
    vagas = mostrar_vagas(agenda, especialidade)
    if not vagas:
        return

    vagas_por_id = {str(vaga["id"]): vaga for vaga in vagas}
    numero = input("Digite o número da vaga: ").strip()
    vaga = vagas_por_id.get(numero)

    while vaga is None:
        vaga_ocupada = any(
            str(horario["id"]) == numero
            and horario["especialidade"] == especialidade
            and horario["status"] == "reservado"
            for horario in agenda
        )
        if not vaga_ocupada:
            print("ClínicaBot: Essa vaga não está disponível para a especialidade.")
            return

        print("ClínicaBot: Essa vaga já foi reservada. Escolha outra vaga disponível.")
        mostrar_vagas(agenda, especialidade)
        numero = normalizar(input("Digite outro número ou 'cancelar': "))
        if numero == "cancelar":
            print("ClínicaBot: Agendamento encerrado.")
            return
        vaga = vagas_por_id.get(numero)

    ano, mes, dia = vaga["data"].split("-")
    print(f'ClínicaBot: Confirma {vaga["especialidade"]} '
          f'no dia {dia}/{mes}/{ano} às {vaga["hora"]}?')
    confirmacao = normalizar(input("Digite sim para confirmar: "))

    if confirmacao not in {"sim", "confirmo"}:
        print("ClínicaBot: Agendamento encerrado. A vaga continua disponível.")
        return

    codigo = registrar_reserva(agenda, vaga)
    print(f"ClínicaBot: Consulta simulada confirmada. Código {codigo}.")


def registrar_reserva(agenda, vaga, paciente=None):
    codigo = f'C{vaga["id"]:03d}'
    dados = {"status": "reservado", "codigo_reserva": codigo}
    if paciente is not None:
        dados["paciente"] = paciente
    atualizada = [
        dict(item, **dados)
        if item["id"] == vaga["id"] else item
        for item in agenda
    ]

    temporario = ARQUIVO_AGENDA.with_suffix(".tmp")
    temporario.write_text(
        json.dumps(atualizada, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporario.replace(ARQUIVO_AGENDA)
    vaga.update(dados)
    return codigo


faq = ler_json(PASTA / "faq.json")
agenda = ler_json(ARQUIVO_AGENDA)
resposta_convenios = next(item["resposta"] for item in faq if item["intencao"] == "convenios")
# A FAQ atual usa nomes no formato "Plano Alfa" e "Plano Beta".
planos_aceitos = {
    normalizar(nome): nome
    for nome in re.findall(r"\bPlano [\w-]+", resposta_convenios)
}
entradas = {
    normalizar(pergunta): item
    for item in faq
    for pergunta in item["perguntas"]
}
perguntas_base = list(entradas)
vetorizador = TfidfVectorizer(ngram_range=(1, 2))
vetores_base = vetorizador.fit_transform(perguntas_base)

LIMIAR_SIMILARIDADE = 0.45


def buscar_item(mensagem):
    item_exato = entradas.get(mensagem)
    if item_exato is not None:
        return item_exato

    vetor_mensagem = vetorizador.transform([mensagem])
    pontuacoes = cosine_similarity(vetor_mensagem, vetores_base)[0]
    melhor_indice = int(pontuacoes.argmax())

    if pontuacoes[melhor_indice] < LIMIAR_SIMILARIDADE:
        return None

    melhor_pergunta = perguntas_base[melhor_indice]
    return entradas[melhor_pergunta]

def responder_consulta_direta(mensagem):
    if re.fullmatch(r"(?:qual (?:e )?o |quero saber o )?horario", mensagem):
        return "Você quer saber o horário de funcionamento ou os horários disponíveis para consulta?"

    if re.fullmatch(r"(?:quero saber sobre |gostaria de saber sobre )?(?:o )?atendimento", mensagem):
        return "Você quer informações sobre a clínica, consultar vagas ou marcar uma consulta?"

    consulta_plano = re.fullmatch(
        r"(?:(?:a clinica|voces) )?(?:aceitam?|atende(?:m)? (?:com|pelo)) "
        r"(?:(?:o|meu) )?plano ([\w-]+)(?: (?:e aceito|na clinica))?"
        r"|(?:o )?plano ([\w-]+) e aceito",
        mensagem,
    )
    if consulta_plano:
        nome = next(grupo for grupo in consulta_plano.groups() if grupo is not None)
        if nome != "de":  # "plano de saúde" é uma pergunta geral.
            plano = f"plano {nome}"
            if plano in planos_aceitos:
                return f"Sim, aceitamos {planos_aceitos[plano]} nesta simulação."
            return f"O Plano {nome.capitalize()} não consta na lista de convênios aceitos. {resposta_convenios}"

    return None


SAUDACAO = re.compile(r"(?:oi+|ola|e ai|bom dia|boa tarde|boa noite|tudo bem)\b")
CUMPRIMENTOS = {"bom dia": "Bom dia", "boa tarde": "Boa tarde", "boa noite": "Boa noite"}


def separar_saudacao(mensagem):
    resposta = "Olá"
    teve_saudacao = False
    while inicio := SAUDACAO.match(mensagem):
        teve_saudacao = True
        resposta = CUMPRIMENTOS.get(inicio.group(), resposta)
        mensagem = mensagem[inicio.end():].lstrip(" ,.!?;:-")
    return (resposta + "!" if teve_saudacao else ""), mensagem


def interpretar(mensagem, agenda):
    saudacao, pergunta = separar_saudacao(mensagem)
    if saudacao and not pergunta:
        return "responder", f"{saudacao} Como posso te ajudar hoje?"

    if re.fullmatch(r"(?:(?:muito )?obrigad[oa]|valeu|agradeco|brigad[oa])", pergunta):
        return "responder", "De nada! Se precisar de mais alguma coisa, estou por aqui."
    if re.fullmatch(r"(?:tchau|ate logo|ate mais|ate a proxima)", pergunta):
        return "responder", "Até mais! Se precisar, é só voltar."

    acao, valor = interpretar_pergunta(pergunta, agenda)
    if saudacao and acao == "responder":
        valor = f"{saudacao} {valor}"
    return acao, valor


def interpretar_pergunta(mensagem, agenda):
    if mensagem == "agendar":
        return "agendar", None
    resposta = responder_consulta_direta(mensagem)
    if resposta is not None:
        return "responder", resposta

    especialidade = identificar_especialidade(mensagem, agenda)
    pedido_direto = re.match(
        r"(?:(?:eu )?(?:quero|gostaria de|preciso|posso) )?(?:agendar|marcar|reservar)\b",
        mensagem,
    )
    if especialidade and pedido_direto:
        return "agendar", especialidade

    item = buscar_item(mensagem)
    if item is None:
        return "responder", "Pode reformular? Para agendar, digite 'agendar'."
    if "resposta" in item:
        return "responder", item["resposta"]
    if item.get("acao") == "consultar_vagas":
        return "consultar", especialidade
    return "agendar", especialidade


def executar_terminal():
    print("Olá! Eu sou o ClínicaBot. Digite 'sair' para encerrar.")
    while True:
        mensagem = normalizar(input("Você: "))
        if mensagem == "sair":
            break
        acao, valor = interpretar(mensagem, agenda)
        if acao == "responder":
            print("ClínicaBot:", valor)
        elif acao == "agendar":
            agendar(agenda, valor)
        elif valor:
            print(f"ClínicaBot: Vagas de {valor}:")
            mostrar_vagas(agenda, valor)
        else:
            print("ClínicaBot: Digite 'agendar' e escolha uma especialidade.")


if __name__ == "__main__":
    executar_terminal()
