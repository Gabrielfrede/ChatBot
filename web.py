import json
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from time import monotonic

from main import ARQUIVO_AGENDA, PASTA, interpretar, ler_json, normalizar, planos_aceitos, registrar_reserva

PENDENTES = {}


def resposta(texto, opcoes=()):
    return {"texto": texto, "opcoes": list(opcoes)}


def opcao(rotulo, acao, valor=None):
    return {"rotulo": rotulo, "acao": acao, "valor": valor}


def horario(vaga):
    ano, mes, dia = vaga["data"].split("-")
    return f'{dia}/{mes}/{ano} às {vaga["hora"]}'


FUSO_CLINICA = timezone(timedelta(hours=-3))
JANELA_DIAS = 60


def limites():
    hoje = datetime.now(FUSO_CLINICA).date()
    return hoje, hoje + timedelta(days=JANELA_DIAS - 1)


def calendario(especialidade):
    inicio, fim = limites()
    return {
        **resposta(f"Escolha uma data de segunda a sexta para {especialidade}."),
        "calendario": {
            "especialidade": especialidade,
            "min": inicio.isoformat(),
            "max": fim.isoformat(),
        },
    }


def vagas_do_dia(agenda, especialidade, dia):
    existentes = {
        vaga["hora"]: vaga for vaga in agenda
        if vaga["especialidade"] == especialidade and vaga["data"] == dia.isoformat()
    }
    nomes = sorted({vaga["especialidade"] for vaga in agenda})
    indice = nomes.index(especialidade)
    agora = datetime.now(FUSO_CLINICA)
    for numero, minutos in enumerate(range(8 * 60, 18 * 60, 30)):
        hora, minuto = divmod(minutos, 60)
        if datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=FUSO_CLINICA) <= agora:
            continue
        texto_hora = f"{hora:02d}:{minuto:02d}"
        yield existentes.get(texto_hora) or {
            "id": dia.toordinal() * 10000 + indice * 20 + numero,
            "especialidade": especialidade,
            "data": dia.isoformat(),
            "hora": texto_hora,
            "status": "disponivel",
            "codigo_reserva": None,
        }


def obter_dia(valor):
    if not isinstance(valor, str):
        return None
    try:
        dia = date.fromisoformat(valor)
    except ValueError:
        return None
    inicio, fim = limites()
    if dia.isoformat() == valor and inicio <= dia <= fim and dia.weekday() < 5:
        return dia
    return None


def listar(agenda, especialidade, dia):
    vagas = [v for v in vagas_do_dia(agenda, especialidade, dia) if v["status"] == "disponivel"]
    resultado = calendario(especialidade)
    if not vagas:
        resultado["texto"] = "Não há vagas disponíveis nessa data. Escolha outro dia."
        return resultado
    resultado["texto"] = f"Horários de {especialidade} em {dia:%d/%m/%Y}. Escolha uma vaga."
    resultado["opcoes"] = [
        opcao(vaga["hora"], "selecionar", {
            "especialidade": especialidade, "data": dia.isoformat(), "hora": vaga["hora"],
        })
        for vaga in vagas
    ]
    return resultado


def formulario_paciente(vaga, token, erro=None):
    return {
        **resposta(f'Confira a consulta de {vaga["especialidade"]} em {horario(vaga)}. Preencha os dados para confirmar.'),
        "paciente": {"token": token, "erro": erro, "planos": list(planos_aceitos.values())},
    }


def validar_paciente(valor):
    campos = [valor.get(chave) for chave in ("nome", "cpf", "telefone")]
    if not all(isinstance(campo, str) for campo in campos):
        return None
    nome, cpf, telefone = (" ".join(campo.split()) for campo in campos)
    if not (3 <= len(nome) <= 100 and any(c.isalpha() for c in nome)):
        return None
    if not re.fullmatch(r"[0-9 .-]+", cpf) or not re.fullmatch(r"[0-9 ().-]+", telefone):
        return None
    cpf = re.sub(r"[^0-9]", "", cpf)
    telefone = re.sub(r"[^0-9]", "", telefone)
    if len(cpf) != 11 or len(telefone) not in {10, 11}:
        return None
    return {"nome": nome, "cpf": cpf, "telefone": telefone}


def atender(pedido):
    agenda = ler_json(ARQUIVO_AGENDA)
    especialidades = sorted({vaga["especialidade"] for vaga in agenda})
    acao, valor = pedido.get("acao"), pedido.get("valor")

    if acao == "mensagem" and isinstance(valor, str):
        tipo, dados = interpretar(normalizar(valor), agenda)
        if tipo == "responder":
            return resposta(dados)
        if dados:
            return calendario(dados)
        return resposta(
            "Qual especialidade você deseja?",
            [opcao(nome, "especialidade", nome) for nome in especialidades],
        )

    if acao == "especialidade" and valor in especialidades:
        return calendario(valor)

    if acao == "data" and isinstance(valor, dict):
        especialidade = valor.get("especialidade")
        if especialidade in especialidades:
            dia = obter_dia(valor.get("data"))
            if dia is None:
                resultado = calendario(especialidade)
                resultado["texto"] = "Escolha um dia útil dentro do período disponível."
                return resultado
            return listar(agenda, especialidade, dia)

    agora = monotonic()
    for token, (_, vence) in list(PENDENTES.items()):
        if vence <= agora:
            del PENDENTES[token]

    if acao == "selecionar" and isinstance(valor, dict):
        escolha = valor
    elif acao == "cancelar" and isinstance(valor, str):
        if PENDENTES.pop(valor, None) is None:
            return resposta("Essa escolha expirou ou já foi processada. Consulte as vagas novamente.")
        return resposta("Pedido encerrado. A vaga não foi reservada por você.")
    elif acao == "confirmar" and isinstance(valor, dict):
        token = valor.get("token")
        pendente = PENDENTES.get(token) if isinstance(token, str) else None
        if pendente is None:
            return resposta("Essa escolha expirou ou já foi processada. Consulte as vagas novamente.")
        escolha = pendente[0]
    else:
        return resposta("Escolha uma opção ou envie uma pergunta.")

    especialidade = escolha.get("especialidade")
    dia = obter_dia(escolha.get("data"))
    if especialidade not in especialidades or dia is None:
        return resposta("Essa data não está disponível. Consulte o calendário novamente.")

    vaga = next(
        (v for v in vagas_do_dia(agenda, especialidade, dia) if v["hora"] == escolha.get("hora")),
        None,
    )
    if vaga is None or vaga["status"] != "disponivel":
        alternativas = listar(agenda, especialidade, dia)
        alternativas["texto"] = "Esse horário não está mais disponível. " + alternativas["texto"]
        return alternativas

    if acao == "selecionar":
        token = secrets.token_urlsafe(24)
        PENDENTES[token] = (escolha, agora + 600)
        return formulario_paciente(vaga, token)

    paciente = validar_paciente(valor)
    if paciente is None:
        return formulario_paciente(vaga, token, "Revise o nome, o CPF de 11 dígitos e o telefone com DDD.")
    tipo = valor.get("tipo_atendimento")
    if tipo not in ("particular", "convenio"):
        return formulario_paciente(vaga, token, "Escolha Particular ou Convênio.")
    paciente["tipo_atendimento"] = tipo
    if tipo == "convenio":
        plano = valor.get("convenio")
        if plano not in planos_aceitos.values():
            return formulario_paciente(vaga, token, "Selecione um dos convênios aceitos.")
        paciente["convenio"] = plano

    if vaga not in agenda:
        agenda.append(vaga)
    codigo = registrar_reserva(agenda, vaga, paciente)
    PENDENTES.pop(token, None)
    modalidade = paciente.get("convenio", "Particular")
    return resposta(f"Consulta simulada confirmada para {horario(vaga)}. Atendimento: {modalidade}. Código {codigo}.")


class ClinicaHandler(BaseHTTPRequestHandler):
    def enviar(self, corpo, tipo, codigo=200):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        if self.path != "/":
            self.send_error(404)
            return
        self.enviar((PASTA / "index.html").read_bytes(), "text/html; charset=utf-8")

    def do_POST(self):
        if self.path != "/chat":
            self.send_error(404)
            return
        if self.headers.get_content_type() != "application/json":
            self.send_error(415)
            return
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
            if not 0 < tamanho <= 4096:
                raise ValueError
            pedido = json.loads(self.rfile.read(tamanho))
            if not isinstance(pedido, dict):
                raise ValueError
        except (ValueError, UnicodeError):
            self.send_error(400)
            return

        try:
            resultado = atender(pedido)
        except (OSError, ValueError):
            resultado = resposta("Não consegui acessar a agenda. Tente novamente.")
        self.enviar(json.dumps(resultado, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")


if __name__ == "__main__":
    porta_configurada = os.environ.get("PORT")
    porta = int(porta_configurada or "8000")
    host = "0.0.0.0" if porta_configurada else "127.0.0.1"
    with HTTPServer((host, porta), ClinicaHandler) as servidor:
        print(f"ClínicaBot disponível na porta {porta}", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
