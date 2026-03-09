import sqlite3
import pandas as pd
import os
import glob
from datetime import datetime

class SQLiteConcatenator:
    """
    Concatena múltiplos bancos SQLite do mesmo ativo, removendo duplicatas
    """
    
    def __init__(self, pasta_base, simbolo='WINJ26'):
        self.pasta_base = pasta_base
        self.simbolo = simbolo
        self.arquivos_encontrados = []
        self.estatisticas = {}
        
    def encontrar_bancos(self):
        """
        Procura por todos os arquivos .db e .sqlite na pasta
        """
        print("="*70)
        print(f"🔍 PROCURANDO BANCOS SQLITE PARA {self.simbolo}")
        print("="*70)
        
        # Padrões de busca
        padroes = [
            f"*{self.simbolo}*.db",
            f"*{self.simbolo}*.sqlite",
            "*.db",
            "*.sqlite"
        ]
        
        for padrao in padroes:
            arquivos = glob.glob(os.path.join(self.pasta_base, padrao))
            for arq in arquivos:
                if arq not in self.arquivos_encontrados:
                    self.arquivos_encontrados.append(arq)
        
        # Ordenar por data de modificação
        self.arquivos_encontrados.sort(key=lambda x: os.path.getmtime(x))
        
        print(f"\n📁 Bancos encontrados: {len(self.arquivos_encontrados)}")
        for i, arq in enumerate(self.arquivos_encontrados, 1):
            tamanho = os.path.getsize(arq) / (1024*1024)
            data_mod = datetime.fromtimestamp(os.path.getmtime(arq))
            print(f"  {i:2d}. {os.path.basename(arq)} ({tamanho:.1f} MB) - {data_mod.strftime('%d/%m/%Y %H:%M')}")
        
        return self.arquivos_encontrados
    
    def analisar_estrutura(self, arquivo):
        """
        Analisa a estrutura de um banco SQLite
        """
        try:
            conn = sqlite3.connect(arquivo)
            cursor = conn.cursor()
            
            # Verificar tabelas
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tabelas = cursor.fetchall()
            
            estrutura = {}
            for tabela in tabelas:
                nome_tabela = tabela[0]
                cursor.execute(f"PRAGMA table_info({nome_tabela})")
                colunas = cursor.fetchall()
                
                # Contar registros
                cursor.execute(f"SELECT COUNT(*) FROM {nome_tabela}")
                total = cursor.fetchone()[0]
                
                # Verificar período
                cursor.execute(f"SELECT MIN(TIME_MSC), MAX(TIME_MSC) FROM {nome_tabela}")
                min_time, max_time = cursor.fetchone()
                
                if min_time and max_time:
                    min_dt = datetime.fromtimestamp(min_time/1000)
                    max_dt = datetime.fromtimestamp(max_time/1000)
                else:
                    min_dt = max_dt = None
                
                estrutura[nome_tabela] = {
                    'colunas': [c[1] for c in colunas],
                    'registros': total,
                    'periodo': (min_dt, max_dt)
                }
            
            conn.close()
            return estrutura
            
        except Exception as e:
            print(f"  ⚠️ Erro ao analisar {arquivo}: {e}")
            return None
    
    def diagnosticar_bancos(self):
        """
        Diagnostica todos os bancos encontrados
        """
        print("\n" + "="*70)
        print("📊 DIAGNÓSTICO DOS BANCOS")
        print("="*70)
        
        self.estruturas = {}
        
        for arquivo in self.arquivos_encontrados:
            nome = os.path.basename(arquivo)
            print(f"\n🔎 Analisando: {nome}")
            
            estrutura = self.analisar_estrutura(arquivo)
            if estrutura:
                self.estruturas[arquivo] = estrutura
                
                for tabela, info in estrutura.items():
                    print(f"  📋 Tabela: {tabela}")
                    print(f"     Colunas: {', '.join(info['colunas'])}")
                    print(f"     Registros: {info['registros']:,}")
                    if info['periodo'][0]:
                        print(f"     Período: {info['periodo'][0].strftime('%d/%m/%Y %H:%M')} "
                              f"a {info['periodo'][1].strftime('%d/%m/%Y %H:%M')}")
        
        return self.estruturas
    
    def padronizar_colunas(self, df):
        """
        Padroniza colunas para o formato consistente
        """
        # Mapeamento de possíveis nomes de colunas
        mapeamento = {
            'SYMBOL': 'SYMBOL',
            'symbol': 'SYMBOL',
            'TIME_MSC': 'TIME_MSC',
            'time_msc': 'TIME_MSC',
            'timestamp': 'TIME_MSC',
            'LAST': 'LAST',
            'last': 'LAST',
            'price': 'LAST',
            'BID': 'BID',
            'bid': 'BID',
            'ASK': 'ASK',
            'ask': 'ASK',
            'VOLUME': 'VOLUME',
            'volume': 'VOLUME',
            'vol': 'VOLUME'
        }
        
        # Renomear colunas existentes
        colunas_existentes = {}
        for col in df.columns:
            if col in mapeamento:
                colunas_existentes[col] = mapeamento[col]
        
        df = df.rename(columns=colunas_existentes)
        
        # Garantir colunas obrigatórias
        colunas_obrigatorias = ['SYMBOL', 'TIME_MSC', 'LAST', 'VOLUME']
        colunas_opcionais = ['BID', 'ASK']
        
        for col in colunas_obrigatorias:
            if col not in df.columns:
                if col == 'SYMBOL':
                    df[col] = self.simbolo
                elif col == 'VOLUME':
                    df[col] = 1
                else:
                    df[col] = 0
        
        for col in colunas_opcionais:
            if col not in df.columns:
                df[col] = df['LAST']  # Usar LAST como fallback
        
        return df
    
    def concatenar_bancos(self, arquivo_saida=None):
        """
        Concatena todos os bancos em um único arquivo
        """
        if not self.arquivos_encontrados:
            print("❌ Nenhum arquivo encontrado!")
            return None
        
        if arquivo_saida is None:
            arquivo_saida = os.path.join(self.pasta_base, f"{self.simbolo}_CONSOLIDADO.db")
        
        print("\n" + "="*70)
        print("🔄 CONCATENANDO BANCOS DE DADOS")
        print("="*70)
        
        # Conectar ao banco de saída
        conn_out = sqlite3.connect(arquivo_saida)
        cursor_out = conn_out.cursor()
        
        # Criar tabela padronizada
        cursor_out.execute("""
            CREATE TABLE IF NOT EXISTS TICKS (
                SYMBOL TEXT,
                TIME_MSC INTEGER PRIMARY KEY,
                LAST REAL,
                BID REAL,
                ASK REAL,
                VOLUME INTEGER
            )
        """)
        
        total_inseridos = 0
        total_duplicatas = 0
        total_arquivos = len(self.arquivos_encontrados)
        
        for i, arquivo in enumerate(self.arquivos_encontrados, 1):
            nome = os.path.basename(arquivo)
            print(f"\n📄 Processando {i}/{total_arquivos}: {nome}")
            
            try:
                # Conectar ao banco de origem
                conn_in = sqlite3.connect(arquivo)
                
                # Descobrir tabelas
                cursor_in = conn_in.cursor()
                cursor_in.execute("SELECT name FROM sqlite_master WHERE type='table'")
                tabelas = cursor_in.fetchall()
                
                for tabela in tabelas:
                    nome_tabela = tabela[0]
                    
                    # Ler dados
                    df = pd.read_sql_query(f"SELECT * FROM {nome_tabela}", conn_in)
                    
                    if len(df) == 0:
                        continue
                    
                    print(f"  📊 Tabela {nome_tabela}: {len(df):,} registros")
                    
                    # Padronizar colunas
                    df = self.padronizar_colunas(df)
                    
                    # Garantir que TIME_MSC é único (remover duplicatas no próprio arquivo)
                    df = df.drop_duplicates(subset=['TIME_MSC'], keep='first')
                    
                    # Inserir em lotes
                    batch_size = 10000
                    total_arquivo = 0
                    duplicatas_arquivo = 0
                    
                    for start in range(0, len(df), batch_size):
                        batch = df.iloc[start:start+batch_size]
                        
                        for _, row in batch.iterrows():
                            try:
                                cursor_out.execute("""
                                    INSERT OR IGNORE INTO TICKS 
                                    (SYMBOL, TIME_MSC, LAST, BID, ASK, VOLUME)
                                    VALUES (?, ?, ?, ?, ?, ?)
                                """, (
                                    str(row['SYMBOL']),
                                    int(row['TIME_MSC']),
                                    float(row['LAST']),
                                    float(row['BID']),
                                    float(row['ASK']),
                                    int(row['VOLUME'])
                                ))
                                
                                if cursor_out.rowcount > 0:
                                    total_arquivo += 1
                                else:
                                    duplicatas_arquivo += 1
                                    
                            except Exception as e:
                                print(f"    ⚠️ Erro ao inserir: {e}")
                        
                        # Commit a cada lote
                        conn_out.commit()
                    
                    total_inseridos += total_arquivo
                    total_duplicatas += duplicatas_arquivo
                    
                    print(f"    ✅ Inseridos: {total_arquivo:,} novos registros")
                    if duplicatas_arquivo > 0:
                        print(f"    ⏭️  Duplicatas ignoradas: {duplicatas_arquivo:,}")
                
                conn_in.close()
                
            except Exception as e:
                print(f"  ❌ Erro ao processar {nome}: {e}")
        
        # Estatísticas finais
        cursor_out.execute("SELECT COUNT(*) FROM TICKS")
        total_final = cursor_out.fetchone()[0]
        
        cursor_out.execute("SELECT MIN(TIME_MSC), MAX(TIME_MSC) FROM TICKS")
        min_time, max_time = cursor_out.fetchone()
        
        if min_time and max_time:
            min_dt = datetime.fromtimestamp(min_time/1000)
            max_dt = datetime.fromtimestamp(max_time/1000)
        
        print("\n" + "="*70)
        print("✅ CONCATENAÇÃO CONCLUÍDA!")
        print("="*70)
        print(f"\n📁 Arquivo gerado: {arquivo_saida}")
        print(f"📊 Total de registros: {total_final:,}")
        print(f"📅 Período: {min_dt.strftime('%d/%m/%Y %H:%M')} a {max_dt.strftime('%d/%m/%Y %H:%M')}")
        print(f"📈 Registros inseridos: {total_inseridos:,}")
        print(f"⏭️  Duplicatas removidas: {total_duplicatas:,}")
        
        # Estatísticas por símbolo
        cursor_out.execute("SELECT SYMBOL, COUNT(*) FROM TICKS GROUP BY SYMBOL")
        por_simbolo = cursor_out.fetchall()
        if len(por_simbolo) > 0:
            print(f"\n🏷️  Registros por símbolo:")
            for simbolo, count in por_simbolo:
                print(f"   {simbolo}: {count:,}")
        
        conn_out.close()
        
        # Salvar log
        self.salvar_log(arquivo_saida, total_final, min_dt, max_dt)
        
        return arquivo_saida
    
    def salvar_log(self, arquivo_saida, total, data_ini, data_fim):
        """
        Salva log da operação
        """
        log_file = os.path.join(self.pasta_base, "concatenacao_log.txt")
        
        with open(log_file, 'a', encoding='utf-8') as f:
            f.write(f"\n{'='*50}\n")
            f.write(f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}\n")
            f.write(f"Arquivos processados: {len(self.arquivos_encontrados)}\n")
            f.write(f"Arquivo gerado: {os.path.basename(arquivo_saida)}\n")
            f.write(f"Total registros: {total:,}\n")
            f.write(f"Período: {data_ini.strftime('%d/%m/%Y')} a {data_fim.strftime('%d/%m/%Y')}\n")
            
            f.write("Arquivos fonte:\n")
            for arq in self.arquivos_encontrados:
                f.write(f"  - {os.path.basename(arq)}\n")
        
        print(f"\n📝 Log salvo em: {log_file}")

def main():
    print("="*70)
    print("🔄 CONCATENADOR DE BANCOS SQLITE - MINI ÍNDICE")
    print("   Remove duplicatas e padroniza estrutura")
    print("="*70)
    
    # Solicitar pasta
    pasta = input("\n📁 Pasta com os bancos SQLite: ").strip('"').strip("'")
    
    if not os.path.exists(pasta):
        print("❌ Pasta não encontrada!")
        return
    
    simbolo = input("🏷️  Símbolo (Enter para WINJ26): ").strip() or "WINJ26"
    
    # Criar concatenador
    conc = SQLiteConcatenator(pasta, simbolo)
    
    # Encontrar bancos
    bancos = conc.encontrar_bancos()
    
    if not bancos:
        print("❌ Nenhum banco SQLite encontrado!")
        return
    
    # Perguntar se quer diagnosticar
    diag = input("\n🔍 Executar diagnóstico detalhado? (S/N) [S]: ").strip().upper() != 'N'
    if diag:
        conc.diagnosticar_bancos()
    
    # Perguntar nome do arquivo de saída
    saida = input(f"\n💾 Nome do arquivo de saída [WINJ26_CONSOLIDADO.db]: ").strip()
    if not saida:
        saida = "WINJ26_CONSOLIDADO.db"
    
    if not saida.endswith('.db'):
        saida += '.db'
    
    arquivo_saida = os.path.join(pasta, saida)
    
    # Confirmar concatenação
    print(f"\n⚠️  Serão processados {len(bancos)} arquivos")
    print(f"   Arquivo de saída: {arquivo_saida}")
    
    confirma = input("\n▶️  Iniciar concatenação? (S/N) [S]: ").strip().upper() != 'N'
    
    if confirma:
        arquivo_final = conc.concatenar_bancos(arquivo_saida)
        
        if arquivo_final:
            print("\n" + "="*70)
            print("✅ PROCESSO CONCLUÍDO COM SUCESSO!")
            print("="*70)
            print(f"\n📁 Arquivo consolidado: {arquivo_final}")
            print("\nAgora você pode usar este arquivo no conversor MT5!")

if __name__ == "__main__":
    main()