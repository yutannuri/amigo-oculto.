
import os
import re
import json
import uuid
import hmac
import hashlib
import secrets
import urllib.request
import urllib.error

from datetime import datetime

import psycopg
from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY")

DATABASE_URL = os.getenv("DATABASE_URL")
GOOGLE_SCRIPT_URL = os.getenv("GOOGLE_SCRIPT_URL")
CHAVE_ADMIN = os.getenv("CHAVE_ADMIN")


# =====================================
# BANCO DE DADOS
# =====================================

def conectar_banco():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL não configurada.")

    return psycopg.connect(DATABASE_URL)


def criar_banco():
    with conectar_banco() as conexao:
        conexao.execute("""
            CREATE TABLE IF NOT EXISTS sorteios (
                id TEXT PRIMARY KEY,
                chave_admin_hash TEXT NOT NULL,
                participantes TEXT NOT NULL,
                resultados TEXT NOT NULL,
                status TEXT NOT NULL,
                criado_em TEXT NOT NULL
            )
        """)

        conexao.execute("""
            CREATE TABLE IF NOT EXISTS envios (
                sorteio_id TEXT NOT NULL,
                email TEXT NOT NULL,
                enviado BOOLEAN NOT NULL DEFAULT FALSE,
                PRIMARY KEY (sorteio_id, email),
                FOREIGN KEY (sorteio_id)
                    REFERENCES sorteios(id)
            )
        """)


# =====================================
# VALIDAÇÃO
# =====================================

def validar_participantes(lista):
    if not isinstance(lista, list) or len(lista) < 2:
        return None, "Cadastre pelo menos dois participantes."

    if len(lista) > 100:
        return None, "O limite é de 100 participantes."

    participantes = []
    emails = set()

    for pessoa in lista:
        if not isinstance(pessoa, dict):
            return None, "Participante inválido."

        nome = pessoa.get("nome")
        email = pessoa.get("email")

        if not isinstance(nome, str) or not isinstance(email, str):
            return None, "Nome ou e-mail inválido."

        nome = nome.strip()
        email = email.strip().lower()

        if not nome or len(nome) > 100:
            return None, "Nome inválido."

        if len(email) > 254 or not re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+", email
        ):
            return None, "E-mail inválido."

        if email in emails:
            return None, "Existem e-mails repetidos."

        emails.add(email)

        participantes.append({
            "nome": nome,
            "email": email
        })

    return participantes, None


# =====================================
# SORTEIO
# =====================================

def realizar_sorteio(participantes):
    destinatarios = participantes.copy()
    gerador = secrets.SystemRandom()

    while True:
        gerador.shuffle(destinatarios)

        if all(
            pessoa["email"] != amigo["email"]
            for pessoa, amigo in zip(participantes, destinatarios)
        ):
            break

    return {
        pessoa["email"]: amigo
        for pessoa, amigo in zip(participantes, destinatarios)
    }


# =====================================
# ENVIO DE E-MAIL PELO GOOGLE APPS SCRIPT
# =====================================

def enviar_email(nome, email, amigo):
    if not GOOGLE_SCRIPT_URL or not CHAVE_ADMIN:
        raise RuntimeError(
            "Configuração do Google Apps Script incompleta."
        )

    dados = {
        "token": CHAVE_ADMIN,
        "nome": nome,
        "email": email,
        "amigo": amigo["nome"]
    }

    payload = json.dumps(dados).encode("utf-8")

    requisicao = urllib.request.Request(
        GOOGLE_SCRIPT_URL,
        data=payload,
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(requisicao, timeout=30) as resposta:
        retorno = json.loads(
            resposta.read().decode("utf-8")
        )

    if not isinstance(retorno, dict) or not retorno.get("sucesso"):
        erro = (
            retorno.get("erro", "Falha no envio do e-mail.")
            if isinstance(retorno, dict)
            else "Resposta inválida do serviço de e-mail."
        )
        raise RuntimeError(erro)


# =====================================
# PROCESSAR ENVIOS PENDENTES
# =====================================

def processar_envios(sorteio_id):
    with conectar_banco() as conexao:
        registro = conexao.execute("""
            SELECT participantes, resultados
            FROM sorteios
            WHERE id = %s
        """, (sorteio_id,)).fetchone()

        if not registro:
            return jsonify({
                "erro": "Sorteio não encontrado."
            }), 404

        participantes = json.loads(registro[0])
        resultados = json.loads(registro[1])

        nomes = {
            pessoa["email"]: pessoa["nome"]
            for pessoa in participantes
        }

        pendentes = conexao.execute("""
            SELECT email
            FROM envios
            WHERE sorteio_id = %s AND enviado = FALSE
        """, (sorteio_id,)).fetchall()

    for (email,) in pendentes:
        try:
            enviar_email(
                nomes[email],
                email,
                resultados[email]
            )

            with conectar_banco() as conexao:
                conexao.execute("""
                    UPDATE envios
                    SET enviado = TRUE
                    WHERE sorteio_id = %s AND email = %s
                """, (sorteio_id, email))

        except Exception:
            app.logger.exception(
                "Falha ao enviar um e-mail."
            )
            continue

    with conectar_banco() as conexao:
        restantes = conexao.execute("""
            SELECT COUNT(*)
            FROM envios
            WHERE sorteio_id = %s AND enviado = FALSE
        """, (sorteio_id,)).fetchone()[0]

        if restantes == 0:
            conexao.execute("""
                UPDATE sorteios
                SET status = 'concluido'
                WHERE id = %s
            """, (sorteio_id,))

    if restantes == 0:
        return jsonify({
            "sucesso": True,
            "mensagem": "Todos os e-mails foram aceitos pelo serviço de envio."
        }), 200

    return jsonify({
        "sucesso": False,
        "mensagem": "Existem e-mails pendentes.",
        "pendentes": restantes
    }), 207


# =====================================
# PÁGINA PRINCIPAL
# =====================================

@app.route("/")
def inicio():
    return render_template("index.html")


# =====================================
# CRIAR NOVO SORTEIO
# =====================================

@app.route("/api/sorteios", methods=["POST"])
def criar_sorteio():
    dados = request.get_json(silent=True) or {}

    participantes, erro = validar_participantes(
        dados.get("participantes", [])
    )

    if erro:
        return jsonify({"erro": erro}), 400

    sorteio_id = str(uuid.uuid4())
    chave_admin = secrets.token_urlsafe(32)

    chave_hash = hashlib.sha256(
        chave_admin.encode()
    ).hexdigest()

    resultados = realizar_sorteio(participantes)

    try:
        with conectar_banco() as conexao:
            conexao.execute("""
                INSERT INTO sorteios
                (id, chave_admin_hash, participantes,
                 resultados, status, criado_em)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                sorteio_id,
                chave_hash,
                json.dumps(participantes),
                json.dumps(resultados),
                "pendente",
                datetime.now().isoformat()
            ))

            with conexao.cursor() as cursor:
                cursor.executemany("""
                    INSERT INTO envios
                    (sorteio_id, email, enviado)
                    VALUES (%s, %s, FALSE)
                """, [
                    (sorteio_id, pessoa["email"])
                    for pessoa in participantes
                ])

    except psycopg.Error:
        app.logger.exception("Erro ao registrar sorteio.")
        return jsonify({
            "erro": "Não foi possível registrar o sorteio."
        }), 500

    resultado, status = processar_envios(sorteio_id)

    resposta = resultado.get_json()
    resposta["sorteio_id"] = sorteio_id
    resposta["chave_admin"] = chave_admin

    return jsonify(resposta), status


# =====================================
# REENVIAR E-MAILS PENDENTES
# =====================================

@app.route("/api/sorteios/<sorteio_id>/reenvio", methods=["POST"])
def reenvio(sorteio_id):
    chave = request.headers.get("X-Admin-Key", "")

    if not chave:
        return jsonify({
            "erro": "Autorização necessária."
        }), 401

    with conectar_banco() as conexao:
        registro = conexao.execute("""
            SELECT chave_admin_hash
            FROM sorteios
            WHERE id = %s
        """, (sorteio_id,)).fetchone()

    if not registro:
        return jsonify({
            "erro": "Sorteio não encontrado."
        }), 404

    chave_hash = hashlib.sha256(chave.encode()).hexdigest()

    if not hmac.compare_digest(chave_hash, registro[0]):
        return jsonify({
            "erro": "Autorização inválida."
        }), 401

    return processar_envios(sorteio_id)


# =====================================
# INICIALIZAÇÃO
# =====================================

criar_banco()

if __name__ == "__main__":
    app.run(debug=True)
