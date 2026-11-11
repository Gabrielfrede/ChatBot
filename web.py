import json
import secrets
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from time import monotonic

from main import ARQUIVO_AGENDA, PASTA, interpretar, ler_json, normalizar, registrar_reserva

PENDENTES = {}


def resposta(texto, opcoes=()):
    return {"texto": texto, "opcoes": list(opcoes)}


def opcao(rotulo, acao, valor=None):
    return {"rotulo": rotulo, "acao": acao, "valor": valor}


def horario(vaga):
    ano, mes, dia = vaga["data"].split("-")
    return f'{dia}/{mes}/{ano} às {vaga["hora"]}'


def listar(agenda, especialidade):
    vagas = [
        vaga for vaga in agenda
        if vaga["especialidade"] == especialidade and vaga["status"] == "disponivel"
    ]
    if not vagas:
        return resposta(f"Não há vagas disponíveis para {especialidade}.")
    return resposta(
        f"Horários disponíveis para {especialidade}. Escolha uma vaga para continuar.",
        [opcao(horario(vaga), "selecionar", vaga["id"]) for vaga in vagas],
    )


def atender(pedido):
    agenda = ler_json(ARQUIVO_AGENDA)
    especialidades = sorted({vaga["especialidade"] for vaga in agenda})
    acao, valor = pedido.get("acao"), pedido.get("valor")

    if acao == "mensagem" and isinstance(valor, str):
        tipo, dados = interpretar(normalizar(valor), agenda)
        if tipo == "responder":
            return resposta(dados)
        if dados:
            return listar(agenda, dados)
        return resposta(
            "Qual especialidade você deseja?",
            [opcao(nome, "especialidade", nome) for nome in especialidades],
        )

    if acao == "especialidade" and valor in especialidades:
        return listar(agenda, valor)

    agora = monotonic()
    for token, (_, vence) in list(PENDENTES.items()):
        if vence <= agora:
            del PENDENTES[token]

    if acao == "selecionar" and type(valor) is int:
        vaga = next((v for v in agenda if v["id"] == valor), None)
        if vaga is None:
            return resposta("Essa vaga não existe.")
        if vaga["status"] != "disponivel":
            alternativas = listar(agenda, vaga["especialidade"])
            alternativas["texto"] = "Essa vaga já foi reservada. " + alternativas["texto"]
            return alternativas

        token = secrets.token_urlsafe(24)
        PENDENTES[token] = (valor, agora + 600)
        return resposta(
            f'Confirma a consulta simulada de {vaga["especialidade"]} em {horario(vaga)}?',
            [opcao("Confirmar reserva", "confirmar", token), opcao("Desistir", "cancelar", token)],
        )

    if acao in {"confirmar", "cancelar"} and isinstance(valor, str):
        pendente = PENDENTES.pop(valor, None)
        if pendente is None:
            return resposta("Essa escolha expirou ou já foi processada. Consulte as vagas novamente.")
        if acao == "cancelar":
            return resposta("Pedido encerrado. Nenhuma reserva foi registrada para este pedido.")
        vaga = next((v for v in agenda if v["id"] == pendente[0]), None)
        if vaga is None:
            return resposta("Essa vaga não existe mais. Consulte os horários novamente.")
        if vaga["status"] != "disponivel":
            alternativas = listar(agenda, vaga["especialidade"])
            alternativas["texto"] = "Essa vaga já foi reservada. " + alternativas["texto"]
            return alternativas
        codigo = registrar_reserva(agenda, vaga)
        return resposta(f"Consulta simulada confirmada. Código {codigo}.")

    return resposta("Escolha uma opção ou envie uma pergunta.")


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
    with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8000"))), ClinicaHandler) as servidor:
        print("ClínicaBot disponível em http://127.0.0.1:8000")
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
