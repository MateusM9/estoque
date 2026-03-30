from datetime import datetime, timedelta
import sqlite3
import numpy as np
from collections import Counter
import threading

local = threading.local()

class IAAnalise:
    def __init__(self, db_path='database/farmacia.db'):
        self.db_path = db_path
    
    def get_connection(self):
        if not hasattr(local, 'conn'):
            local.conn = sqlite3.connect(self.db_path)
            local.conn.row_factory = sqlite3.Row
        return local.conn
    
    def get_cursor(self):
        conn = self.get_connection()
        return conn.cursor()
    
    def fechar_conexao(self):
        if hasattr(local, 'conn'):
            local.conn.close()
            del local.conn
    
    def verificar_vencimentos(self, dias_antecedencia=30):
        """Verifica lotes próximos ao vencimento"""
        data_limite = (datetime.now() + timedelta(days=dias_antecedencia)).strftime('%Y-%m-%d')
        data_atual = datetime.now().strftime('%Y-%m-%d')
        
        cursor = self.get_cursor()
        cursor.execute('''
            SELECT l.id, m.nome, l.data_validade, l.quantidade, l.lote 
            FROM lotes l
            JOIN medicamentos m ON l.medicamento_id = m.id
            WHERE l.data_validade <= ? AND l.data_validade >= ? AND l.quantidade > 0
            ORDER BY l.data_validade
        ''', (data_limite, data_atual))
        
        return cursor.fetchall()
    
    def verificar_medicamentos_vencidos(self):
        """Verifica lotes já vencidos"""
        data_atual = datetime.now().strftime('%Y-%m-%d')
        
        cursor = self.get_cursor()
        cursor.execute('''
            SELECT l.id, m.nome, l.data_validade, l.quantidade, l.lote 
            FROM lotes l
            JOIN medicamentos m ON l.medicamento_id = m.id
            WHERE l.data_validade < ? AND l.quantidade > 0
            ORDER BY l.data_validade
        ''', (data_atual,))
        
        return cursor.fetchall()
    
    def verificar_estoque_baixo(self):
        """Verifica lotes com quantidade abaixo do mínimo"""
        cursor = self.get_cursor()
        cursor.execute('''
            SELECT l.id, m.nome, l.quantidade, l.quantidade_minima, l.lote
            FROM lotes l
            JOIN medicamentos m ON l.medicamento_id = m.id
            WHERE l.quantidade <= l.quantidade_minima AND l.quantidade > 0
            ORDER BY l.quantidade
        ''')
        
        return cursor.fetchall()
    
    def verificar_medicamentos_zerados(self):
        """Verifica lotes em falta (quantidade = 0)"""
        cursor = self.get_cursor()
        cursor.execute('''
            SELECT l.id, m.nome, l.quantidade_minima, l.lote
            FROM lotes l
            JOIN medicamentos m ON l.medicamento_id = m.id
            WHERE l.quantidade = 0
        ''')
        
        return cursor.fetchall()
    
    def analisar_movimentacao_lenta(self, dias_sem_movimento=90):
        """Identifica lotes com pouca movimentação"""
        data_limite = (datetime.now() - timedelta(days=dias_sem_movimento)).strftime('%Y-%m-%d')
        
        cursor = self.get_cursor()
        cursor.execute('''
            SELECT l.id, m.nome, l.quantidade, l.lote
            FROM lotes l
            JOIN medicamentos m ON l.medicamento_id = m.id
            WHERE l.quantidade > 0 
            AND NOT EXISTS (
                SELECT 1 FROM movimentacoes 
                WHERE lote_id = l.id 
                AND data_movimentacao > ?
            )
        ''', (data_limite,))
        
        return cursor.fetchall()
    
    def analisar_saida_acima_media(self, multiplicador=2):
        """Identifica lotes com saída acima da média"""
        data_limite = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
        
        cursor = self.get_cursor()
        cursor.execute('''
            SELECT lote_id, SUM(quantidade) as total_saida
            FROM movimentacoes 
            WHERE tipo = 'saida' AND data_movimentacao > ?
            GROUP BY lote_id
        ''', (data_limite,))
        
        saidas = cursor.fetchall()
        
        if saidas:
            medias = [s[1] for s in saidas]
            media_geral = np.mean(medias) if medias else 0
            desvio_padrao = np.std(medias) if medias else 0
            
            alertas = []
            for lote_id, total in saidas:
                if total > (media_geral + (desvio_padrao * multiplicador)):
                    cursor.execute('''
                        SELECT m.nome, l.quantidade, l.lote 
                        FROM lotes l
                        JOIN medicamentos m ON l.medicamento_id = m.id
                        WHERE l.id = ?
                    ''', (lote_id,))
                    resultado = cursor.fetchone()
                    if resultado:
                        nome, estoque_atual, lote = resultado
                        alertas.append((lote_id, nome, lote, total, estoque_atual))
            
            return alertas
        return []
    
    def prever_necessidade_reposicao(self):
        """Previsão simples de necessidade de reposição baseada em histórico"""
        alertas = []
        cursor = self.get_cursor()
        
        cursor.execute('''
            SELECT l.id, m.nome, l.quantidade, l.quantidade_minima, l.lote,
                   COALESCE(SUM(CASE WHEN mov.tipo = 'saida' THEN mov.quantidade ELSE 0 END), 0) as total_saidas
            FROM lotes l
            JOIN medicamentos m ON l.medicamento_id = m.id
            LEFT JOIN movimentacoes mov ON l.id = mov.lote_id 
                AND mov.data_movimentacao > date('now', '-30 days')
            WHERE l.quantidade > 0
            GROUP BY l.id
        ''')
        
        for lote in cursor.fetchall():
            id, nome, estoque, minimo, lote_num, saidas_30d = lote
            
            if saidas_30d > 0:
                dias_para_acabar = (estoque / saidas_30d) * 30 if saidas_30d > 0 else float('inf')
                
                if dias_para_acabar < 15:
                    alertas.append({
                        'medicamento': nome,
                        'lote': lote_num,
                        'estoque_atual': estoque,
                        'previsao_dias': round(dias_para_acabar, 1),
                        'motivo': 'Estoque do lote acabará em breve'
                    })
        
        return alertas
    
    def gerar_relatorio_completo(self):
        """Gera relatório completo com todos os alertas"""
        return {
            'vencendo': self.verificar_vencimentos(),
            'vencidos': self.verificar_medicamentos_vencidos(),
            'estoque_baixo': self.verificar_estoque_baixo(),
            'zerados': self.verificar_medicamentos_zerados(),
            'movimento_lento': self.analisar_movimentacao_lenta(),
            'saida_acima_media': self.analisar_saida_acima_media(),
            'previsao_reposicao': self.prever_necessidade_reposicao()
        }