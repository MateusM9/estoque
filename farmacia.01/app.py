from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from database.database import Database
from utils.ia_analise import IAAnalise
import hashlib
from datetime import datetime
import os

app = Flask(__name__, 
            template_folder='templates',
            static_folder='static')
app.secret_key = 'sua_chave_secreta_aqui_mude_isso'

db = Database()
ia = IAAnalise()

# Rota de Login
@app.route('/')
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        usuario = request.form['usuario']
        senha = request.form['senha']
        
        resultado = db.verificar_login(usuario, senha)
        
        if resultado:
            session['user_id'] = resultado[0]
            session['user_nome'] = resultado[1]
            session['user_nivel'] = resultado[3]
            return redirect(url_for('dashboard'))
        else:
            return render_template('login.html', erro='Usuário ou senha inválidos')
    
    return render_template('login.html')

# Rota de Logout
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# Dashboard Principal
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Buscar alertas da IA
    alertas = ia.gerar_relatorio_completo()
    
    # Estatísticas gerais
    cursor = db.get_cursor()
    cursor.execute("SELECT COUNT(*) FROM medicamentos")
    total_medicamentos = cursor.fetchone()[0]
    
    cursor.execute("SELECT SUM(quantidade) FROM lotes")
    total_itens = cursor.fetchone()[0] or 0
    
    cursor.execute("SELECT COUNT(*) FROM lotes WHERE quantidade <= quantidade_minima AND quantidade > 0")
    estoque_baixo = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM lotes WHERE quantidade = 0")
    zerados = cursor.fetchone()[0]
    
    return render_template('dashboard.html', 
                         nome=session['user_nome'],
                         nivel=session['user_nivel'],
                         alertas=alertas,
                         total_medicamentos=total_medicamentos,
                         total_itens=total_itens,
                         estoque_baixo=estoque_baixo,
                         zerados=zerados)

# Listar Medicamentos
@app.route('/medicamentos')
def medicamentos():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    cursor = db.get_cursor()
    # Buscar todos os medicamentos
    cursor.execute('''
        SELECT id, codigo_barras, nome, fabricante, categoria, localizacao
        FROM medicamentos 
        ORDER BY nome
    ''')
    medicamentos = cursor.fetchall()
    
    # Buscar todos os lotes
    cursor.execute('''
        SELECT id, medicamento_id, lote, quantidade, quantidade_minima, data_validade
        FROM lotes
        ORDER BY medicamento_id, data_validade
    ''')
    lotes = cursor.fetchall()
    
    return render_template('medicamentos.html', 
                         medicamentos=medicamentos,
                         lotes=lotes,
                         nome=session['user_nome'])

# API para buscar lotes de um medicamento
@app.route('/api/lotes/<int:medicamento_id>')
def api_lotes(medicamento_id):
    if 'user_id' not in session:
        return jsonify({'erro': 'Não autorizado'}), 401
    
    cursor = db.get_cursor()
    cursor.execute('''
        SELECT id, lote, quantidade, data_validade, quantidade_minima
        FROM lotes 
        WHERE medicamento_id = ?
        ORDER BY data_validade
    ''', (medicamento_id,))
    
    lotes = cursor.fetchall()
    
    return jsonify([{
        'id': l[0],
        'lote': l[1],
        'quantidade': l[2],
        'validade': l[3],
        'minimo': l[4]
    } for l in lotes])

# Rota de Cadastro (aceita GET e POST)
@app.route('/cadastrar', methods=['GET', 'POST'])
def cadastrar():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        try:
            cursor = db.get_cursor()
            conn = db.get_connection()
            
            # 1. Inserir o medicamento
            cursor.execute('''
                INSERT INTO medicamentos (
                    codigo_barras, nome, principio_ativo, fabricante, 
                    categoria, localizacao
                ) VALUES (?, ?, ?, ?, ?, ?)
            ''', (
                request.form.get('codigo', ''),
                request.form['nome'],
                request.form.get('principio', ''),
                request.form.get('fabricante', ''),
                request.form.get('categoria', ''),
                request.form.get('localizacao', '')
            ))
            
            medicamento_id = cursor.lastrowid
            
            # 2. Inserir os lotes
            lote_count = 0
            for key, value in request.form.items():
                if key.startswith('lote_numero_'):
                    index = key.split('_')[2]
                    
                    lote_numero = request.form.get(f'lote_numero_{index}')
                    validade = request.form.get(f'lote_validade_{index}')
                    quantidade = int(request.form.get(f'lote_quantidade_{index}', 0))
                    minimo = int(request.form.get(f'lote_minimo_{index}', 10))
                    preco_compra = float(request.form.get(f'lote_preco_compra_{index}', 0) or 0)
                    preco_venda = float(request.form.get(f'lote_preco_venda_{index}', 0) or 0)
                    
                    cursor.execute('''
                        INSERT INTO lotes (
                            medicamento_id, lote, quantidade, quantidade_minima,
                            data_validade, preco_compra, preco_venda
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ''', (medicamento_id, lote_numero, quantidade, minimo, validade, preco_compra, preco_venda))
                    
                    # Registrar movimentação de entrada para este lote
                    lote_id = cursor.lastrowid
                    if quantidade > 0:
                        cursor.execute('''
                            INSERT INTO movimentacoes (lote_id, medicamento_id, tipo, quantidade, usuario_id, observacao)
                            VALUES (?, ?, 'entrada', ?, ?, 'Entrada inicial do lote')
                        ''', (lote_id, medicamento_id, quantidade, session['user_id']))
                    
                    lote_count += 1
            
            conn.commit()
            
            # Mensagem de sucesso
            if lote_count > 1:
                mensagem = f'Medicamento cadastrado com {lote_count} lotes com sucesso!'
            else:
                mensagem = 'Medicamento cadastrado com sucesso!'
            
            return render_template('cadastrar_medicamento.html', 
                                 nome=session['user_nome'],
                                 sucesso=mensagem)
            
        except Exception as e:
            return render_template('cadastrar_medicamento.html', 
                                 nome=session['user_nome'],
                                 erro=str(e))
    
    # GET - mostra o formulário
    return render_template('cadastrar_medicamento.html', nome=session['user_nome'])

# Adicionar lote a um medicamento existente
@app.route('/adicionar_lote/<int:medicamento_id>', methods=['GET', 'POST'])
def adicionar_lote(medicamento_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    cursor = db.get_cursor()
    
    if request.method == 'POST':
        try:
            lote_numero = request.form['lote_numero']
            validade = request.form['validade']
            quantidade = int(request.form['quantidade'])
            minimo = int(request.form.get('minimo', 10))
            preco_compra = float(request.form.get('preco_compra', 0) or 0)
            preco_venda = float(request.form.get('preco_venda', 0) or 0)
            
            cursor.execute('''
                INSERT INTO lotes (medicamento_id, lote, quantidade, quantidade_minima,
                                   data_validade, preco_compra, preco_venda)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (medicamento_id, lote_numero, quantidade, minimo, validade, preco_compra, preco_venda))
            
            lote_id = cursor.lastrowid
            if quantidade > 0:
                cursor.execute('''
                    INSERT INTO movimentacoes (lote_id, medicamento_id, tipo, quantidade, usuario_id, observacao)
                    VALUES (?, ?, 'entrada', ?, ?, 'Adição de novo lote')
                ''', (lote_id, medicamento_id, quantidade, session['user_id']))
            
            db.get_connection().commit()
            return redirect(url_for('medicamentos'))
            
        except Exception as e:
            return render_template('adicionar_lote.html', 
                                 medicamento_id=medicamento_id,
                                 erro=str(e),
                                 nome=session['user_nome'])
    
    # Buscar nome do medicamento
    cursor.execute("SELECT nome FROM medicamentos WHERE id = ?", (medicamento_id,))
    medicamento = cursor.fetchone()
    
    return render_template('adicionar_lote.html', 
                         medicamento_id=medicamento_id,
                         medicamento_nome=medicamento[0] if medicamento else 'Desconhecido',
                         nome=session['user_nome'])

# Movimentações
@app.route('/movimentacoes', methods=['GET', 'POST'])
def movimentacoes():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        try:
            lote_id = request.form['lote_id']
            tipo = request.form['tipo']
            quantidade = int(request.form['quantidade'])
            observacao = request.form.get('observacao', '')
            
            cursor = db.get_cursor()
            
            # Verificar quantidade disponível
            cursor.execute("SELECT medicamento_id, quantidade FROM lotes WHERE id = ?", (lote_id,))
            lote = cursor.fetchone()
            
            if not lote:
                return jsonify({'erro': 'Lote não encontrado'}), 400
            
            medicamento_id = lote[0]
            quantidade_atual = lote[1]
            
            if tipo == 'saida' and quantidade > quantidade_atual:
                return jsonify({'erro': f'Quantidade insuficiente no lote. Disponível: {quantidade_atual}'}), 400
            
            # Registrar movimentação
            cursor.execute('''
                INSERT INTO movimentacoes (lote_id, medicamento_id, tipo, quantidade, usuario_id, observacao)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (lote_id, medicamento_id, tipo, quantidade, session['user_id'], observacao))
            
            # Atualizar estoque do lote
            if tipo == 'entrada':
                cursor.execute('''
                    UPDATE lotes 
                    SET quantidade = quantidade + ? 
                    WHERE id = ?
                ''', (quantidade, lote_id))
            else:
                cursor.execute('''
                    UPDATE lotes 
                    SET quantidade = quantidade - ? 
                    WHERE id = ? AND quantidade >= ?
                ''', (quantidade, lote_id, quantidade))
            
            db.get_connection().commit()
            return jsonify({'sucesso': True})
            
        except Exception as e:
            return jsonify({'erro': str(e)}), 400
    
    # Buscar medicamentos para o select
    cursor = db.get_cursor()
    cursor.execute("SELECT id, nome FROM medicamentos ORDER BY nome")
    medicamentos = cursor.fetchall()
    
    # Buscar últimas movimentações
    cursor.execute('''
        SELECT m.nome, l.lote, mov.tipo, mov.quantidade, mov.data_movimentacao, u.nome, mov.observacao
        FROM movimentacoes mov
        JOIN medicamentos m ON mov.medicamento_id = m.id
        JOIN lotes l ON mov.lote_id = l.id
        JOIN usuarios u ON mov.usuario_id = u.id
        ORDER BY mov.data_movimentacao DESC
        LIMIT 50
    ''')
    movimentacoes = cursor.fetchall()
    
    return render_template('movimentacoes.html', 
                         medicamentos=medicamentos,
                         movimentacoes=movimentacoes,
                         nome=session['user_nome'])

# API para buscar lotes de um medicamento (para o select)
@app.route('/api/medicamento_lotes/<int:medicamento_id>')
def api_medicamento_lotes(medicamento_id):
    if 'user_id' not in session:
        return jsonify({'erro': 'Não autorizado'}), 401
    
    cursor = db.get_cursor()
    cursor.execute('''
        SELECT id, lote, quantidade, data_validade 
        FROM lotes 
        WHERE medicamento_id = ? AND quantidade > 0
        ORDER BY data_validade
    ''', (medicamento_id,))
    
    lotes = cursor.fetchall()
    
    return jsonify([{
        'id': l[0],
        'lote': l[1],
        'quantidade': l[2],
        'validade': l[3]
    } for l in lotes])

# Movimentar lote específico
@app.route('/movimentar_lote/<int:lote_id>', methods=['GET', 'POST'])
def movimentar_lote(lote_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    cursor = db.get_cursor()
    
    if request.method == 'POST':
        try:
            tipo = request.form['tipo']
            quantidade = int(request.form['quantidade'])
            observacao = request.form.get('observacao', '')
            
            cursor.execute("SELECT medicamento_id, quantidade FROM lotes WHERE id = ?", (lote_id,))
            lote = cursor.fetchone()
            
            if not lote:
                return render_template('movimentar_lote.html', erro='Lote não encontrado')
            
            medicamento_id = lote[0]
            quantidade_atual = lote[1]
            
            if tipo == 'saida' and quantidade > quantidade_atual:
                return render_template('movimentar_lote.html', 
                                     lote_id=lote_id,
                                     erro=f'Quantidade insuficiente. Disponível: {quantidade_atual}',
                                     nome=session['user_nome'])
            
            # Registrar movimentação
            cursor.execute('''
                INSERT INTO movimentacoes (lote_id, medicamento_id, tipo, quantidade, usuario_id, observacao)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (lote_id, medicamento_id, tipo, quantidade, session['user_id'], observacao))
            
            # Atualizar estoque do lote
            if tipo == 'entrada':
                cursor.execute('UPDATE lotes SET quantidade = quantidade + ? WHERE id = ?', (quantidade, lote_id))
            else:
                cursor.execute('UPDATE lotes SET quantidade = quantidade - ? WHERE id = ?', (quantidade, lote_id))
            
            db.get_connection().commit()
            return redirect(url_for('medicamentos'))
            
        except Exception as e:
            return render_template('movimentar_lote.html', 
                                 lote_id=lote_id,
                                 erro=str(e),
                                 nome=session['user_nome'])
    
    # GET - mostrar formulário
    cursor.execute('''
        SELECT l.id, l.lote, l.quantidade, l.data_validade, m.nome, m.id
        FROM lotes l
        JOIN medicamentos m ON l.medicamento_id = m.id
        WHERE l.id = ?
    ''', (lote_id,))
    
    lote = cursor.fetchone()
    
    if not lote:
        return "Lote não encontrado", 404
    
    return render_template('movimentar_lote.html',
                         lote_id=lote_id,
                         lote=lote,
                         nome=session['user_nome'])

# Relatórios da IA
@app.route('/relatorios')
def relatorios():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    alertas = ia.gerar_relatorio_completo()
    
    return render_template('relatorios.html', 
                         alertas=alertas,
                         nome=session['user_nome'])

# API para dados do dashboard
@app.route('/api/dashboard/dados')
def api_dashboard():
    if 'user_id' not in session:
        return jsonify({'erro': 'Não autorizado'}), 401
    
    cursor = db.get_cursor()
    
    cursor.execute('''
        SELECT categoria, COUNT(*) as total 
        FROM medicamentos 
        GROUP BY categoria
    ''')
    categorias = cursor.fetchall()
    
    cursor.execute('''
        SELECT strftime('%Y-%m', data_movimentacao) as mes,
               SUM(CASE WHEN tipo = 'entrada' THEN quantidade ELSE 0 END) as entradas,
               SUM(CASE WHEN tipo = 'saida' THEN quantidade ELSE 0 END) as saidas
        FROM movimentacoes
        GROUP BY mes
        ORDER BY mes DESC
        LIMIT 6
    ''')
    movimentos = cursor.fetchall()
    
    return jsonify({
        'categorias': [{'nome': c[0] or 'Sem categoria', 'total': c[1]} for c in categorias],
        'movimentos': [{'mes': m[0], 'entradas': m[1] or 0, 'saidas': m[2] or 0} for m in movimentos]
    })

# Fechar conexão após cada requisição
@app.teardown_appcontext
def close_database(error):
    db.fechar_conexao()
    ia.fechar_conexao()

if __name__ == '__main__':
    app.run(debug=True)