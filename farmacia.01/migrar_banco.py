import sqlite3
import os

print("="*50)
print("INICIANDO MIGRAÇÃO DO BANCO DE DADOS")
print("="*50)

# Conectar ao banco existente
conn = sqlite3.connect('database/farmacia.db')
cursor = conn.cursor()

# 1. Verificar se a coluna lote_id já existe
cursor.execute("PRAGMA table_info(movimentacoes)")
colunas_existentes = [coluna[1] for coluna in cursor.fetchall()]

print(f"\n📋 Colunas existentes na tabela movimentacoes: {colunas_existentes}")

if 'lote_id' in colunas_existentes:
    print("✅ Coluna lote_id já existe! Migração não necessária.")
else:
    print("🔄 Iniciando migração...")
    
    # 2. Verificar se a tabela medicamentos tem as colunas antigas
    cursor.execute("PRAGMA table_info(medicamentos)")
    colunas_med = [coluna[1] for coluna in cursor.fetchall()]
    
    if 'quantidade' in colunas_med:
        print("   → Detectado banco antigo. Migrando dados...")
        
        # Criar tabela de lotes
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS lotes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                medicamento_id INTEGER NOT NULL,
                lote TEXT NOT NULL,
                quantidade INTEGER DEFAULT 0,
                quantidade_minima INTEGER DEFAULT 10,
                data_validade DATE NOT NULL,
                data_entrada DATE DEFAULT CURRENT_DATE,
                preco_compra REAL,
                preco_venda REAL
            )
        ''')
        
        # Migrar dados dos medicamentos para lotes
        print("   → Migrando dados para lotes...")
        cursor.execute('''
            INSERT INTO lotes (medicamento_id, lote, quantidade, quantidade_minima, data_validade, preco_compra, preco_venda)
            SELECT id, 
                   COALESCE(lote, 'LOTE_PADRAO'),
                   quantidade,
                   quantidade_minima,
                   data_validade,
                   preco_compra,
                   preco_venda
            FROM medicamentos
            WHERE quantidade IS NOT NULL
        ''')
        
        # Remover colunas antigas da tabela medicamentos
        print("   → Atualizando estrutura da tabela medicamentos...")
        
        # Criar tabela temporária sem as colunas antigas
        cursor.execute('''
            CREATE TABLE medicamentos_nova (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                codigo_barras TEXT UNIQUE,
                nome TEXT NOT NULL,
                principio_ativo TEXT,
                fabricante TEXT,
                categoria TEXT,
                preco_compra REAL,
                preco_venda REAL,
                localizacao TEXT,
                data_cadastro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Copiar dados para a nova tabela
        cursor.execute('''
            INSERT INTO medicamentos_nova (id, codigo_barras, nome, principio_ativo, fabricante, categoria, preco_compra, preco_venda, localizacao, data_cadastro)
            SELECT id, codigo_barras, nome, principio_ativo, fabricante, categoria, preco_compra, preco_venda, localizacao, data_cadastro
            FROM medicamentos
        ''')
        
        # Substituir tabela antiga
        cursor.execute("DROP TABLE medicamentos")
        cursor.execute("ALTER TABLE medicamentos_nova RENAME TO medicamentos")
        
        # Adicionar coluna lote_id na movimentacoes se não existir
        if 'lote_id' not in colunas_existentes:
            print("   → Adicionando coluna lote_id na tabela movimentacoes...")
            cursor.execute("ALTER TABLE movimentacoes ADD COLUMN lote_id INTEGER")
            
            # Atualizar movimentacoes com lote_id
            cursor.execute('''
                UPDATE movimentacoes 
                SET lote_id = (
                    SELECT id FROM lotes 
                    WHERE lotes.medicamento_id = movimentacoes.medicamento_id 
                    LIMIT 1
                )
            ''')
        
        # Adicionar medicamento_id na movimentacoes se não existir
        if 'medicamento_id' not in colunas_existentes:
            cursor.execute("ALTER TABLE movimentacoes ADD COLUMN medicamento_id INTEGER")
            cursor.execute('''
                UPDATE movimentacoes 
                SET medicamento_id = (
                    SELECT medicamento_id FROM lotes 
                    WHERE lotes.id = movimentacoes.lote_id
                )
            ''')
        
        conn.commit()
        print("\n" + "="*50)
        print("✅ MIGRAÇÃO CONCLUÍDA COM SUCESSO!")
        print("="*50)
        
        # Mostrar resultados
        cursor.execute("SELECT COUNT(*) FROM medicamentos")
        print(f"   - Medicamentos: {cursor.fetchone()[0]}")
        cursor.execute("SELECT COUNT(*) FROM lotes")
        print(f"   - Lotes: {cursor.fetchone()[0]}")
        cursor.execute("SELECT COUNT(*) FROM movimentacoes")
        print(f"   - Movimentações: {cursor.fetchone()[0]}")
        
    else:
        print("   → Banco já está na nova estrutura!")
        print("   → Nenhuma migração necessária.")

conn.close()
print("\n✅ Banco de dados migrado! Reinicie o servidor e teste.")