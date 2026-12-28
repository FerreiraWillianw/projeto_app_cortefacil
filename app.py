import os
import psycopg2 
import random 
from datetime import datetime, timedelta 
from flask import Flask, jsonify, request, render_template
from flask_cors import CORS 
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
import requests

import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# 1. Carregar configurações
load_dotenv()
db_url = os.getenv("CONNECTION_STRING")
brevo_api_key = os.getenv("BREVO_API_KEY")
email_remetente = os.getenv("EMAIL_REMETENTE")

if not db_url or not brevo_api_key or not email_remetente:
    raise ValueError("Faltam variáveis no arquivo .env!")

app = Flask(__name__)
CORS(app)

cadastros_pendentes = {}
codigos_recuperacao = {}

# 2. Função de E-mail

# ==============================================================
# FUNÇÃO: ENVIAR E-MAIL COM CÓDIGO (COM TRAVA DE SEGURANÇA)
# ==============================================================
def enviar_email_codigo(destinatario, codigo, motivo="cadastro"):
    if motivo == "cadastro":
        assunto = "Seu código de verificação - CorteFácil"
        corpo = (
            f"Olá!\n\n"
            f"Você solicitou a criação de uma conta no CorteFácil.\n"
            f"Seu código de verificação é: {codigo}\n\n"
            f"Este código é válido por apenas 2 minutos.\n\n"
            f"Se não solicitou este código, ignore este e-mail."
        )
    else:
        assunto = "Recuperação de Senha - CorteFácil"
        corpo = (
            f"Olá!\n\n"
            f"Você solicitou a recuperação da sua senha no CorteFácil.\n"
            f"Seu código de segurança é: {codigo}\n\n"
            f"Se você não solicitou esta alteração, ignore este e-mail."
        )

    try:
        resposta = requests.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={
                "api-key": brevo_api_key,
                "accept": "application/json",
                "content-type": "application/json",
            },
            json={
                "sender": {"name": "CorteFácil", "email": email_remetente},
                "to": [{"email": destinatario}],
                "subject": assunto,
                "textContent": corpo,
            },
            timeout=10,
        )
        if resposta.status_code in (200, 201):
            return True
        print("Erro Brevo:", resposta.status_code, resposta.text)
        return False
    except Exception as e:
        print("Erro ao enviar e-mail:", e)
        return False

# ==============================================================
# ROTA PRINCIPAL: A PORTA DE ENTRADA DO SITE
# ==============================================================
@app.route('/')
def pagina_inicial():
    # O Python vai procurar este arquivo automaticamente dentro da pasta 'templates'
    return render_template('login.html')

@app.route('/painel')
def painel_barbeiro():
    return render_template('pagina_inicial.html')

@app.route('/cadastro', methods=['GET'])
def tela_cadastro():
    return render_template('cadastro.html')

@app.route('/agendar')
def tela_agendar():
    return render_template('agendar.html')

# ==============================================================
# ROTA: LOGIN
# ==============================================================
@app.route('/login', methods=['POST'])
def fazer_login():
    dados = request.get_json()
    email_digitado = dados.get('email')
    senha_digitada = dados.get('password')

    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # 1. Buscamos do banco se existe algum barbeiro com este e-mail
        # Pedimos para trazer o ID, o NOME e a SENHA (que está em hash)
        comando_sql = """
            SELECT
                id, nome, senha
            FROM
                barbeiros
            WHERE
                email = %s;
        """

        cursor.execute(comando_sql, (email_digitado,))

        # O fetchone() pega o primeiro resultado que encontrar.
        usuario = cursor.fetchone()

        cursor.close()
        conexao.close()

        # 2. Se o usuário for "None" (não encontrou nada no banco)
        # Ele retorna uma "Tupla" (uma lista fixa) parecida com isso: (1, 'William', 'pbkdf2:sha256...')
        if not usuario:
            return jsonify({"sucesso": False, "mensagem": "E-mail ou senha incorretos"}), 401

        # 3. Separamos os dados da Tupla nas suas respectivas variáveis
        id_banco = usuario[0]
        nome_banco = usuario[1]
        senha_hash_banco = usuario[2]

        # 4. Verificação da senha
        if check_password_hash(senha_hash_banco, senha_digitada):
            return jsonify({
                "sucesso": True,
                "mensagem": f"Bem-vindo, {nome_banco}!",
                "usuario": {
                    "id": id_banco,
                    "nome": nome_banco
                }
            }), 200
        else:
            return jsonify({
                "sucesso": False,
                "mensagem": "E-mail ou senha incorretos."
            }), 401

    except Exception as erro:
        print("ERRO NO LOGIN:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno no servidor!"}), 500


# ==============================================================
# ROTA 1: SOLICITAR O CÓDIGO
# ==============================================================
@app.route('/solicitar-codigo', methods=['POST'])
def solicitar_codigo():
    dados_recebidos = request.get_json()
    email_usuario = dados_recebidos.get('email')

    codigo_gerado = str(random.randint(100000, 999999))
    tempo_validade = datetime.now() + timedelta(minutes=2)

    # CORREÇÃO: Agora só guardamos o código e o tempo
    cadastros_pendentes[email_usuario] = {
        'codigo': codigo_gerado,
        'expira_em': tempo_validade
    }

    email_enviado = enviar_email_codigo(email_usuario, codigo_gerado)

    if email_enviado:
        return jsonify({"sucesso": True, "mensagem": "Código enviado! Verifique o seu e-mail."}), 200
    else:
        del cadastros_pendentes[email_usuario]
        return jsonify({"sucesso": False, "mensagem": "Erro ao tentar enviar o e-mail."}), 500

# ==============================================================
# ROTA 2: VALIDAR E GUARDAR NO BANCO (CORRIGIDA)
# ==============================================================
@app.route('/cadastro', methods=['POST'])
def fazer_cadastro():
    # CORREÇÃO: Pegamos TODOS os dados direto do Javascript aqui!
    dados = request.get_json()
    nome = dados.get('nome')
    email_usuario = dados.get('email')
    telefone = dados.get('telefone')
    senha = dados.get('password')
    codigo_digitado = dados.get('codigo')

    senha_criptografada = generate_password_hash(senha)

    registro = cadastros_pendentes.get(email_usuario)

    # Validações do Código
    if not registro:
        return jsonify({"sucesso": False, "mensagem": "Código não solicitado ou e-mail incorreto."}), 400
    
    if datetime.now() > registro['expira_em']:
        del cadastros_pendentes[email_usuario] 
        return jsonify({"sucesso": False, "mensagem": "O código expirou! Solicite um novo."}), 400
    
    if codigo_digitado != registro['codigo']:
        return jsonify({"sucesso": False, "mensagem": "Código incorreto. Tente novamente."}), 400

    # Se o código estiver certo, salvamos no banco
    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        comando_sql = """
            INSERT INTO barbeiros (nome, email, telefone, senha) 
            VALUES (%s, %s, %s, %s);
        """
        cursor.execute(comando_sql, (nome, email_usuario, telefone, senha_criptografada))
        conexao.commit()
        
        cursor.close()
        conexao.close()
        
        del cadastros_pendentes[email_usuario]

        return jsonify({"sucesso": True, "mensagem": "E-mail validado e conta criada com sucesso!"}), 201

    except psycopg2.errors.UniqueViolation:
        del cadastros_pendentes[email_usuario]
        return jsonify({"sucesso": False, "mensagem": "Este e-mail já está cadastrado."}), 409
    
    except Exception as erro:
        # Adicionamos este print para ver no terminal exatamente o que deu errado
        print("ERRO TÉCNICO NO BANCO:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro no servidor", "erro": str(erro)}), 500

# ==============================================================
# ROTA 4: SOLICITAR RECUPERAÇÃO DE SENHA
# ==============================================================
@app.route('/solicitar-recuperacao', methods=['POST'])
def solicitar_recuperacao():
    dados = request.get_json()
    email_digitado = dados.get('email')

    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # 1. Verifica se o e-mail existe no banco de dados
        comando_sql = "SELECT id, nome FROM barbeiros WHERE email = %s;"
        cursor.execute(comando_sql, (email_digitado,))
        usuario = cursor.fetchone()

        cursor.close()
        conexao.close()

        # 2. Se não existir, retornamos um erro, mas de forma genérica por segurança
        if not usuario:
            return jsonify({"sucesso": False, "mensagem": "Se este e-mail estiver registrado, receberá um código em breve."}), 200

        # 3. Se existir, geramos um código de 6 dígitos
        nome_barbeiro = usuario[1]
        codigo_gerado = str(random.randint(100000, 999999))

        # Guardamos o código na memória do Python, associado a este e-mail
        codigos_recuperacao[email_digitado] = codigo_gerado

        # 4. Lógica de envio de e-mail
        sucesso_email = enviar_email_codigo(email_digitado, codigo_gerado, motivo="recuperacao")

        if sucesso_email:
            return jsonify({"sucesso": True, "mensagem": "Código enviado com sucesso! Verifique o seu e-mail."}), 200
        else:
            # Se a internet cair e o e-mail não for, apagamos o código da memória
            # para não haver código fantasmas, e avisamos o utilizados
            del codigos_recuperacao[email_digitado]
            return jsonify({"sucesso": False, "mensagem": "Erro ao tentar enviar o e-mail. Tente novamente mais tarde."}), 500

    except Exception as erro:
        print("ERRO NA RECUPERAÇÃO:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno no servidor."}), 500

# ==============================================================
# ROTA 5: REDEFINIR A SENHA (ATUALIZAR O BANCO)
# ==============================================================
@app.route('/redefinir-senha', methods=['POST'])
def redefinir_senha():
    dados = request.get_json()
    email_digitado = dados.get('email')
    codigo_digitado = dados.get('codigo')
    nova_senha = dados.get('nova_senha')

    try:
        # 1. Verifica se o código bate com o que es´ta guardado na memória
        codigo_real = codigos_recuperacao.get(email_digitado)

        if not codigo_real or codigo_real != codigo_digitado:
            return jsonify({"sucesso": False, "mensagem": "Código inválido ou expirado."}), 400

        # 2. Se o código estiver certo, fazemos o Hash (criptografia) da nova senha
        senha_criptografada = generate_password_hash(nova_senha)

        # 3. Atualizamos a senha do barbeiro no banco de dados
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        comando_sql = "UPDATE barbeiros SET senha = %s WHERE email = %s;"
        cursor.execute(comando_sql, (senha_criptografada, email_digitado))
        conexao.commit()

        cursor.close()
        conexao.close()

        # 4. Removemos o código da memória (para não ser usado duas vezes por hackers)
        del codigos_recuperacao[email_digitado]

        return jsonify({"sucesso": True, "mensagem": "Senha alterada com sucesso! Agora pode fazer o login."}), 200
    
    except Exception as erro:
        print("ERRO AO REDEFINIR A SENHA:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno no servidor."}), 500

# ==============================================================
# ROTA 6: LISTAR BARBEIROS (PARA A PÁGINA DO CLIENTE)
# ==============================================================
@app.route('/api/barbeiros', methods=['GET'])
def listar_barbeiros():
    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # Buscamos apenas o ID e o Nome de todos os barbeiros
        comando_sql = "SELECT id, nome FROM barbeiros ORDER BY nome ASC;"
        cursor.execute(comando_sql)
        barbeiros_banco = cursor.fetchall()

        cursor.close()
        conexao.close()

        # Transformamos o resultado numa lista de dicionários para o Javascript entender
        lista_barbeiros = []
        for barbeiro in barbeiros_banco:
            lista_barbeiros.append({
                "id": barbeiro[0],
                "nome": barbeiro[1]
            })

        return jsonify({"sucesso": True, "barbeiros": lista_barbeiros}), 200

    except Exception as erro:
        print("ERRO AO BUSCAR BARBEIROS:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno no servidor."}), 500

# ==============================================================
# ROTA: BUSCAR DISPONIBILIDADE (AGORA COM DOIS TURNOS)
# ==============================================================
@app.route('/api/barbeiros/<int:barbeiro_id>/disponibilidade', methods=["GET"])
def buscar_disponibilidade(barbeiro_id):
    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # 1. SQL ATUALIZADO: Lemos as 5 colunas da nossa nova estrutura
        comando_sql = """
            SELECT dia_semana, turno1_inicio, turno1_fim, turno2_inicio, turno2_fim
            FROM disponibilidade_barbeiro
            WHERE barbeiro_id = %s
            ORDER BY dia_semana ASC;
        """

        cursor.execute(comando_sql, (barbeiro_id,))
        registros = cursor.fetchall()

        # 2. Busca as datas específicas bloqueadas (de hoje pra frente)
        cursor.execute("""
            SELECT id, TO_CHAR(data_bloqueada, 'YYYY-MM-DD'), TO_CHAR(data_bloqueada, 'DD/MM/YYYY'), COALESCE(motivo, '')
            FROM datas_bloqueadas
            WHERE barbeiro_id = %s AND data_bloqueada >= CURRENT_DATE
            ORDER BY data_bloqueada ASC;
        """, (barbeiro_id,))
        registros_bloqueios = cursor.fetchall();

        cursor.close()
        conexao.close()

        # 2. MONTAGEM DA LISTA
        dias_permitidos = []
        for reg in registros:
            
            # Tratamento de segurança para o Turno 2 (pode ser NULL/None se ele não trabalhar de tarde)
            t2_ini = str(reg[3]) if reg[3] is not None else None
            t2_fim = str(reg[4]) if reg[4] is not None else None

            # Construímos o pacote de dados para enviar ao JavaScript
            dias_permitidos.append({
                "dia_semana": reg[0],
                "turno1_inicio": str(reg[1]), # Turno 1 é obrigatório, convertemos direto
                "turno1_fim": str(reg[2]),
                "turno2_inicio": t2_ini,
                "turno2_fim": t2_fim
            })

        datas_bloqueadas = [b[1] for b in registros_bloqueios]
        bloqueios_detalhados = [
            {"id": b[0], "data": b[1], "data_br": b[2], "motivo": b[3]}
            for b in registros_bloqueios
        ]

        return jsonify({
            "sucesso": True, 
            "disponibilidade": dias_permitidos,
            "datas_bloqueadas": datas_bloqueadas,
            "bloqueios": bloqueios_detalhados
        }), 200

    except Exception as erro:
        print("ERRO AO BUSCAR DISPONIBILIDADE:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno no servidor ao ler horários."}), 500

# ==============================================================
# ROTA: GERAR HORÁRIOS DISPONÍVEIS (PULA O HORÁRIO DE ALMOÇO)
# ==============================================================
@app.route('/api/barbeiros/<int:barbeiro_id>/horarios', methods=['GET'])
def buscar_horarios(barbeiro_id):
    # O JavaScript vai enviar a data no final do link, ex: ?data=2026-10-13
    data_str = request.args.get('data') 

    if not data_str:
        return jsonify({"sucesso": False, "mensagem": "Data não informada."}), 400

    try:
        # 1. Converter a data de texto para um objeto que o Python entende
        data_obj = datetime.strptime(data_str, '%Y-%m-%d')
        
        # TRUQUE: O Python diz que Segunda é 0 e Domingo é 6. 
        # Convertendo para o padrão do JS (Domingo = 0)
        dia_semana = (data_obj.weekday() + 1) % 7 

        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # ==============================================================
        # NOVO BLOCO: TRAVA DE DATA BLOQUEADA (FERIADOS / FOLGAS)
        # ==============================================================
        cursor.execute("""
            SELECT 1 FROM datas_bloqueadas
            WHERE barbeiro_id = %s AND data_bloqueada = %s
        """, (barbeiro_id, data_str))

        if cursor.fetchone():
            cursor.close()
            conexao.close()
            return jsonify({"sucesso": True, "horarios": []}), 200
        # ==============================================================

        # 2. Buscar o horário de expediente (OS DOIS TURNOS) do barbeiro neste dia
        cursor.execute("""
            SELECT turno1_inicio, turno1_fim, turno2_inicio, turno2_fim
            FROM disponibilidade_barbeiro
            WHERE barbeiro_id = %s AND dia_semana = %s
        """, (barbeiro_id, dia_semana))
        
        expediente = cursor.fetchone()

        # Se não houver expediente (dia de folga), devolvemos a lista vazia
        if not expediente:
            cursor.close()
            conexao.close()
            return jsonify({"sucesso": True, "horarios": []}), 200

        # Desempacotamos as 4 colunas. (O Turno 2 pode vir como 'None')
        t1_inicio, t1_fim, t2_inicio, t2_fim = expediente

        # 3. Buscar os horários que JÁ ESTÃO OCUPADOS na tabela de agendamentos
        cursor.execute("""
            SELECT hora_agendamento
            FROM agendamentos
            WHERE barbeiro_id = %s 
              AND data_agendamento = %s 
              AND COALESCE(status, '') != 'cancelado'
        """, (barbeiro_id, data_str))
        ocupados_banco = cursor.fetchall()

        cursor.close()
        conexao.close()

        # Pegamos os resultados do banco e formatamos para texto "HH:MM"
        horarios_ocupados = []
        for ocupado in ocupados_banco:
            hora_formatada = ocupado[0].strftime('%H:%M')
            horarios_ocupados.append(hora_formatada)

        # 4. A FÁBRICA DE HORÁRIOS
        horarios_livres = []

        def gerar_intervalos_do_turno(inicio_banco, fim_banco):
            if not inicio_banco or not fim_banco:
                return
            
            hora_atual = datetime.combine(data_obj, inicio_banco)
            hora_final = datetime.combine(data_obj, fim_banco)

            while hora_atual < hora_final:
                hora_texto = hora_atual.strftime('%H:%M')
                
                if hora_texto not in horarios_ocupados:
                    horarios_livres.append(hora_texto)
                
                hora_atual += timedelta(minutes=60)

        # 5. LIGAMOS A MÁQUINA DUAS VEZES!
        gerar_intervalos_do_turno(t1_inicio, t1_fim)
        gerar_intervalos_do_turno(t2_inicio, t2_fim)

        return jsonify({"sucesso": True, "horarios": horarios_livres}), 200

    except Exception as erro:
        print("ERRO AO GERAR HORÁRIOS:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno no servidor."}), 500

# ==============================================================
# ROTA 9: SALVAR O AGENDAMENTO NO BANCO DE DADOS
# ==============================================================
@app.route('/api/agendar', methods=['POST'])
def criar_agendamento():
    # Recebemos os dados enviados pelo JavaScript
    dados = request.get_json()

    nome = dados.get('nome')
    telefone = dados.get('telefone')
    barbeiro_id = dados.get('barbeiro_id')
    data_agendamento = dados.get('data')
    hora_agendamento = dados.get('hora')

    # 1. Validação básica: garantir que nada chegou vazio
    if not all([nome, telefone, barbeiro_id, data_agendamento, hora_agendamento]):
        return jsonify({"sucesso": False, "mensagem": "Por favor, preencha todos os campos."}), 400

    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()
        
        # 2. Comando SQL para Inserir (Gravar) os dados na tabela agendamentos
        # O status e o criado_em são gerados automaticamente pelo banco!
        comando_sql = """
            INSERT INTO agendamentos (barbeiro_id, nome_cliente, telefone_cliente, data_agendamento, hora_agendamento)
            VALUES (%s, %s, %s, %s, %s)
        """

        # Executamos o comando substituindo os %s pelos dados reais
        cursor.execute(comando_sql, (barbeiro_id, nome, telefone, data_agendamento, hora_agendamento))

        # 3. Busca o telefone do barbeiro para o botão de Whatsapp no JS
        cursor.execute("SELECT telefone FROM barbeiros WHERE id = %s", (barbeiro_id,))
        resultado_barbeiro = cursor.fetchone()
        telefone_barbeiro = resultado_barbeiro[0] if resultado_barbeiro else ""

        conexao.commit() # O commit é o que realmente "salva" a alteração no banco
        
        cursor.close()
        conexao.close()

        return jsonify({
            "sucesso": True, 
            "mensagem": "Agendamento realizado com sucesso! Esperamos por você.",
            "telefone_barbeiro": telefone_barbeiro
            }), 201
        
    except Exception as erro:
        print("ERRO AO SALVAR AGENDAMENTO:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno ao tentar salvar o agendamento."}), 500

    
# ==============================================================
# ROTA 10: LISTAR AGENDAMENTOS DO BARBEIRO (COM FILTROS)
# ==============================================================
@app.route('/api/barbeiros/<int:barbeiro_id>/agendamentos', methods=['GET'])
def listar_agendamentos_barbeiro(barbeiro_id):
    # Lemos os filtros enviados pela URL pelo JavaScript
    filtro_data = request.args.get('data') 
    filtro_status = request.args.get('status')

    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # Começamos a montar o comando SQL e a lista de valores
        comando_sql = """
            SELECT id, nome_cliente, telefone_cliente, data_agendamento, hora_agendamento, status
            FROM agendamentos
            WHERE barbeiro_id = %s
        """
        valores = [barbeiro_id]

        # 1. Aplicar filtro de DATA
        if filtro_data:
            comando_sql += " AND data_agendamento = %s"
            valores.append(filtro_data)
        else:
            # Se não enviar data, por padrão busca de hoje para a frente
            comando_sql += " AND data_agendamento >= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date"

        # 2. Aplicar filtro de STATUS
        if filtro_status and filtro_status != 'todos':
            comando_sql += " AND status = %s"
            valores.append(filtro_status)
        else:
            # Se for 'todos', trazemos pendentes e concluídos (ocultamos cancelados por padrão)
            comando_sql += " AND status != 'cancelado'"

        # Finaliza o comando com a ordenação
        comando_sql += " ORDER BY data_agendamento ASC, hora_agendamento ASC;"

        # Executamos usando a lista de valores (transformada em tupla)
        cursor.execute(comando_sql, tuple(valores))
        registros = cursor.fetchall()
        
        cursor.close()
        conexao.close()

        agendamentos = []
        if registros:
            for reg in registros:
                agendamentos.append({
                    "id": reg[0],
                    "nome": reg[1],
                    "telefone": reg[2],
                    "data": str(reg[3]),
                    "hora": str(reg[4]),
                    "status": reg[5]
                })

        return jsonify({"sucesso": True, "agendamentos": agendamentos}), 200

    except Exception as erro:
        print(f"ERRO AO LISTAR AGENDAMENTOS: {erro}")
        return jsonify({"sucesso": False, "mensagem": "Erro interno no servidor."}), 500

# ==============================================================
# ROTA 11: ATUALIZAR STATUS DO AGENDAMENTO
# ==============================================================
@app.route('/api/agendamentos/<int:agendamento_id>/status', methods=['PUT'])
def atualizar_status_agendamento(agendamento_id):
    # 1. Abre o pacote JSON recebido do Fron-end
    dados = request.get_json()
    novo_status = dados.get('status')

    # Definimos quais os status são permitidos
    status_permitidos = ['concluido', 'cancelado', 'pendente']

    # Verificamos se o status enviado pelo JavaScript está fora da lista acima
    if novo_status not in status_permitidos:
        # Se for uma palavra estranha, paramos o código aqui e devolvemos um erro!
        return jsonify({"sucesso": False, "mensagem": "Status inválido!"}), 400

    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        sql = """
            UPDATE agendamentos
            SET status = %s
            WHERE id = %s
        """

        cursor.execute(sql, (novo_status, agendamento_id))

        # Salva a alteração permanentemente no banco
        conexao.commit()

        cursor.close()
        conexao.close()

        return jsonify({"sucesso": True, "mensagem": f"Agendamento alterado para {novo_status} com sucesso!"}), 200

    except Exception as erro:
        print("ERRO AO ATUALIZAR STATUS:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno ao atualizar status."}), 500

# ==============================================================
# ROTA: ATUALIZAR APENAS A DISPONIBILIDADE DO BARBEIRO
# ==============================================================
@app.route('/api/barbeiros/<int:barbeiro_id>/perfil', methods=['PUT'])
def atualizar_perfil(barbeiro_id):
    # 1. Recebemos apenas a disponibilidade do JavaScript
    dados = request.get_json()
    nova_disponibilidade = dados.get('disponibilidade', [])

    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # 2. Limpar a agenda antiga
        # Removemos todos os horários deste barbeiro para podermos inserir a nova configuração limpa
        comando_delete = "DELETE FROM disponibilidade_barbeiro WHERE barbeiro_id = %s"
        cursor.execute(comando_delete, (barbeiro_id,))

        # 3. Inserir a nova disponibilidade
        if nova_disponibilidade:
            comando_insert = """
                INSERT INTO disponibilidade_barbeiro (
                    barbeiro_id, dia_semana, 
                    turno1_inicio, turno1_fim, 
                    turno2_inicio, turno2_fim
                )
                VALUES (%s, %s, %s, %s, %s, %s)
            """

            for disp in nova_disponibilidade:

                # Pegamos os valores do Turno 2
                t2_ini = disp.get('turno2_inicio')
                t2_fim = disp.get('turno2_fim')
                
                # Se por acaso vier uma string vazia "", forçamos a virar None (NULL)
                if t2_ini == "": t2_ini = None
                if t2_fim == "": t2_fim = None

                cursor.execute(comando_insert, (
                    barbeiro_id, 
                    int(disp['dia_semana']), 
                    disp['turno1_inicio'],   
                    disp['turno1_fim'],      
                    t2_ini, # Passamos a nossa variável tratada
                    t2_fim  # Passamos a nossa variável tratada
                ))

        # 4. Guardamos as alterações
        conexao.commit()
        
        cursor.close()
        conexao.close()

        return jsonify({"sucesso": True, "mensagem": "Horários guardados com sucesso!"}), 200

    except Exception as erro:
        print(f"ERRO AO ATUALIZAR HORÁRIOS: {erro}")
        return jsonify({"sucesso": False, "mensagem": "Erro interno no servidor ao tentar guardar."}), 500

# ==============================================================
# ROTA 10: CONSULTAR AGENDAMENTOS FUTUROS DO CLIENTE
# ==============================================================
@app.route('/api/agendamentos/consultar', methods=["GET"])
def consultar_agendamentos_cliente():
    telefone = request.args.get('telefone', '').strip()

    if not telefone:
        return jsonify({"sucesso": False, "mensagem": "Telefone não informado."}), 400

    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # Usa o fuso de São Paulo para evitar diferenã de 3h em servidores na nuvem (UTC)
        comando_sql = """
            SELECT 
                a.id,
                TO_CHAR(a.data_agendamento, 'DD/MM/YYYY') AS data_formatada,
                TO_CHAR(a.hora_agendamento::time, 'HH24:MI') AS hora_formatada,
                b.nome AS nome_barbeiro
            FROM agendamentos a
            JOIN barbeiros b ON b.id = a.barbeiro_id
            WHERE a.telefone_cliente = %s
              AND COALESCE(a.status, '') <> 'cancelado'
              AND (
                  a.data_agendamento > (NOW() AT TIME ZONE 'America/Sao_Paulo')::date
                  OR (
                      a.data_agendamento = (NOW() AT TIME ZONE 'America/Sao_Paulo')::date
                      AND a.hora_agendamento::time >= (NOW() AT TIME ZONE 'America/Sao_Paulo')::time
                  )
              )
            ORDER BY a.data_agendamento ASC, a.hora_agendamento::time ASC
        """

        cursor.execute(comando_sql, (telefone,))
        registros = cursor.fetchall()

        cursor.close()
        conexao.close()

        agendamentos = []
        for item in registros:
            agendamentos.append({
                "id": item[0],
                "data": item[1],
                "hora": item[2],
                "barbeiro": item[3]
            })
        return jsonify({"sucesso": True, "agendamentos": agendamentos}), 200

    except Exception as erro:
        print("ERRO AO CONSULTAR AGENDAMENTOS:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro ao consultar horários."}), 500

# ==============================================================
# ROTA 12: CANCELAR AGENDAMENTO PELO CLIENTE
# ==============================================================
@app.route('/api/agendamentos/cancelar', methods=['POST'])
def cancelar_agendamento_cliente():
    dados = request.get_json()
    agendamento_id = dados.get('id')
    telefone = str(dados.get('telefone', '')).strip()

    if not agendamento_id or not telefone:
        return jsonify({"sucesso": False, "mensagem": "Dados incompletos para cancelar."}), 400

    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # Atualiza para 'cancelado' apenas se o ID pertencer ao telefone informado
        comando_sql = """
            UPDATE agendamentos
            SET status = 'cancelado'
            WHERE id = %s
              AND telefone_cliente = %s
              AND COALESCE(status, '') <> 'cancelado'
        """
        cursor.execute(comando_sql, (agendamento_id, telefone))
        linhas_afetadas = cursor.rowcount
        conexao.commit()

        cursor.close()
        conexao.close()

        if linhas_afetadas == 0:
            return jsonify({"sucesso": False, "mensagem": "Agendamento não encontrado ou já cancelado."}), 404

        return jsonify({"sucesso": True, "mensagem": "Horário cancelado com sucesso!"}), 200

    except Exception as erro:
        print("ERRO AO CANCELAR AGENDAMENTO:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno ao tentar cancelar o horário."}), 500

# ==============================================================
# ROTA: BLOQUEAR UMA DATA ESPECÍFICA
# ==============================================================
@app.route('/api/barbeiros/<int:barbeiro_id>/bloqueios', methods=['POST'])
def criar_bloqueio_data(barbeiro_id):
    dados = request.get_json()
    data_bloqueada = dados.get('data')
    motivo = (dados.get('motivo') or '').strip()

    if not data_bloqueada:
        return jsonify({"sucesso": False, "mensagem": "Selecione uma data para bloquear."}), 400

    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        # Verifica se já existem clientes marcados nesse dia para avisar o barbeiro
        cursor.execute("""
            SELECT COUNT(*) FROM agendamentos
            WHERE barbeiro_id = %s 
              AND data_agendamento = %s 
              AND COALESCE(status, '') = 'pendente'
        """, (barbeiro_id, data_bloqueada))
        qtd_clientes = cursor.fetchone()[0]

        cursor.execute("""
            INSERT INTO datas_bloqueadas (barbeiro_id, data_bloqueada, motivo)
            VALUES (%s, %s, %s)
        """, (barbeiro_id, data_bloqueada, motivo if motivo else None))

        conexao.commit()
        cursor.close()
        conexao.close()

        return jsonify({
            "sucesso": True,
            "mensagem": "Data bloqueada com sucesso!",
            "clientes_afetados": qtd_clientes
        }), 201

    except psycopg2.errors.UniqueViolation:
        return jsonify({"sucesso": False, "mensagem": "Esta data já está bloqueada."}), 409
    except Exception as erro:
        print("ERRO AO BLOQUEAR DATA:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno ao bloquear data."}), 500


# ==============================================================
# ROTA: REMOVER BLOQUEIO DE DATA (DESBLOQUEAR)
# ==============================================================
@app.route('/api/bloqueios/<int:bloqueio_id>', methods=['DELETE'])
def remover_bloqueio_data(bloqueio_id):
    try:
        conexao = psycopg2.connect(db_url)
        cursor = conexao.cursor()

        cursor.execute("DELETE FROM datas_bloqueadas WHERE id = %s", (bloqueio_id,))
        conexao.commit()

        cursor.close()
        conexao.close()

        return jsonify({"sucesso": True, "mensagem": "Data desbloqueada com sucesso!"}), 200
    except Exception as erro:
        print("ERRO AO REMOVER BLOQUEIO:", erro)
        return jsonify({"sucesso": False, "mensagem": "Erro interno ao desbloquear data."}), 500

# ==============================================================
# ROTA DE MONITORAMENTO (UPTIME ROBOT)
# ==============================================================
@app.route('/ping', methods=['GET'])
def ping():
    # Devolve apenas uma mensagem simples de texto e o código de sucesso HTTP 200
    return "Servidor online e operante!", 200

if __name__ == '__main__':
    app.run(debug=True, port=5000)