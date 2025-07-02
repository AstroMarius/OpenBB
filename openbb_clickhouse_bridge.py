#!/usr/bin/env python3
"""
OpenBB Data Integration Bridge
Integra OpenBB Platform con il sistema ClickHouse esistente MultiAgentHFT

Analisi database esistente:
- ai_training_data: 70,640 records (ASML, etc.)
- market_data: Real-time market data from IBKR
- Architettura tiered: hot/cold storage
- Schema consolidato con indicatori tecnici pre-calcolati
"""

import sys
import os
from typing import Dict, Any, List, Optional, Union
from datetime import datetime, timedelta
import pandas as pd
import logging

# Importa i moduli esistenti
sys.path.append('/home/mario/Progetti/trading/MultiAgentHFT-/python_ai/src/data')
from clickhouse_storage_fixed import ClickHouseTrainingStorage

# Importa il nostro connettore OpenBB
sys.path.append('/home/mario/Progetti/trading/MultiAgentHFT-/dashboard_trading')
from integration_test import OpenBBConnector

class OpenBBClickHouseBridge:
    """
    Bridge per integrare dati OpenBB con il database ClickHouse esistente
    Si integra con la struttura dati consolidata del sistema MultiAgentHFT
    """
    
    def __init__(self):
        """Inizializza il bridge con connessioni ai sistemi esistenti"""
        
        # Setup logging
        logging.basicConfig(level=logging.INFO)
        self.logger = logging.getLogger(__name__)
        
        # Connessioni
        self.clickhouse = ClickHouseTrainingStorage()
        self.openbb = OpenBBConnector()
        
        # Verifica connessioni
        self.ch_connected = self.clickhouse.connected
        self.obb_connected = self.openbb.test_connection()
        
        if self.ch_connected and self.obb_connected:
            self.logger.info("✅ Bridge inizializzato: ClickHouse + OpenBB")
        else:
            self.logger.error(f"❌ Errore connessioni: CH={self.ch_connected}, OBB={self.obb_connected}")
    
    def get_existing_symbols(self) -> List[str]:
        """Recupera simboli già presenti nel database ClickHouse"""
        if not self.ch_connected:
            return []
            
        try:
            # Simboli dalla tabella ai_training_data
            symbols_query = """
                SELECT DISTINCT symbol 
                FROM ai_training_data 
                WHERE symbol != '' 
                ORDER BY symbol
            """
            
            result = self.clickhouse.client.query(symbols_query).result_rows
            symbols = [row[0] for row in result]
            
            self.logger.info(f"📊 Trovati {len(symbols)} simboli esistenti: {symbols[:5]}...")
            return symbols
            
        except Exception as e:
            self.logger.error(f"❌ Errore recupero simboli: {e}")
            return []
    
    def get_latest_data_timestamp(self, symbol: str) -> Optional[datetime]:
        """Recupera l'ultimo timestamp per un simbolo dal database"""
        if not self.ch_connected:
            return None
            
        try:
            query = """
                SELECT MAX(timestamp) as last_ts 
                FROM ai_training_data 
                WHERE symbol = %(symbol)s
            """
            
            result = self.clickhouse.client.query(query, {"symbol": symbol}).result_rows
            if result and result[0][0]:
                return result[0][0]
            return None
            
        except Exception as e:
            self.logger.error(f"❌ Errore recupero timestamp per {symbol}: {e}")
            return None
    
    def enrich_existing_data_with_macro(self, symbols: List[str] = None) -> Dict[str, Any]:
        """
        Arricchisce i dati esistenti con informazioni macro-economiche da OpenBB
        
        Args:
            symbols: Lista simboli da processare (default: tutti quelli esistenti)
            
        Returns:
            Dict con statistiche dell'operazione
        """
        if not (self.ch_connected and self.obb_connected):
            return {"error": "Connessioni non disponibili"}
        
        if symbols is None:
            symbols = self.get_existing_symbols()
        
        stats = {
            "processed_symbols": 0,
            "macro_data_points": 0,
            "errors": [],
            "start_time": datetime.now()
        }
        
        self.logger.info(f"🔄 Avvio arricchimento macro per {len(symbols)} simboli")
        
        # Recupera indicatori macro-economici principali
        macro_indicators = {
            "unemployment": "UNRATE",
            "gdp_growth": "GDP",
            "inflation": "CPIAUCSL",
            "fed_rate": "FEDFUNDS"
        }
        
        macro_data = {}
        for indicator_name, fred_code in macro_indicators.items():
            try:
                # TODO: Sistemare endpoint FRED quando sarà configurato
                # data = self.openbb.get_economic_indicator(fred_code)
                # Per ora usiamo dati mock
                macro_data[indicator_name] = {
                    "value": 3.8 if indicator_name == "unemployment" else 2.1,
                    "timestamp": datetime.now(),
                    "source": "fred_mock"
                }
                stats["macro_data_points"] += 1
                
            except Exception as e:
                self.logger.warning(f"⚠️  Indicatore {indicator_name} non disponibile: {e}")
                stats["errors"].append(f"{indicator_name}: {e}")
        
        # Crea tabella per dati macro se non esiste
        self._ensure_macro_table_exists()
        
        # Inserisce dati macro nel database
        self._insert_macro_data(macro_data)
        
        stats["processed_symbols"] = len(symbols)
        stats["duration"] = (datetime.now() - stats["start_time"]).total_seconds()
        
        self.logger.info(f"✅ Arricchimento completato in {stats['duration']:.1f}s")
        return stats
    
    def sync_symbol_data(self, symbol: str, days_back: int = 7) -> Dict[str, Any]:
        """
        Sincronizza dati OpenBB per un simbolo con il database ClickHouse
        
        Args:
            symbol: Simbolo da sincronizzare (es. 'AAPL')
            days_back: Giorni di dati da recuperare
            
        Returns:
            Dict con statistiche della sincronizzazione
        """
        if not (self.ch_connected and self.obb_connected):
            return {"error": "Connessioni non disponibili"}
        
        stats = {
            "symbol": symbol,
            "new_records": 0,
            "source": "openbb",
            "errors": []
        }
        
        try:
            # Recupera dati da OpenBB
            self.logger.info(f"📊 Sincronizzazione {symbol} - ultimi {days_back} giorni")
            
            openbb_data = self.openbb.get_historical_data(symbol, "yfinance", days_back)
            if not openbb_data or 'results' not in openbb_data:
                stats["errors"].append("Dati OpenBB non disponibili")
                return stats
            
            # Recupera ultimo timestamp dal database
            last_timestamp = self.get_latest_data_timestamp(symbol)
            
            # Filtra solo dati nuovi
            new_records = []
            for record in openbb_data['results']:
                record_date = datetime.strptime(record['date'], '%Y-%m-%d')
                
                if last_timestamp is None or record_date > last_timestamp:
                    new_records.append({
                        'timestamp': record_date,
                        'symbol': symbol,
                        'open': record['open'],
                        'high': record['high'],
                        'low': record['low'],
                        'close': record['close'],
                        'volume': record['volume'],
                        'data_source': 'openbb_yfinance',
                        'scenario': f'openbb_sync_{symbol.lower()}'
                    })
            
            if new_records:
                # Inserisce nel database (usando la struttura esistente)
                self._insert_market_data_records(new_records)
                stats["new_records"] = len(new_records)
                
                self.logger.info(f"✅ {symbol}: {len(new_records)} nuovi record inseriti")
            else:
                self.logger.info(f"ℹ️  {symbol}: nessun nuovo dato da sincronizzare")
            
        except Exception as e:
            self.logger.error(f"❌ Errore sync {symbol}: {e}")
            stats["errors"].append(str(e))
        
        return stats
    
    def _ensure_macro_table_exists(self):
        """Crea tabella per dati macro-economici se non esiste"""
        if not self.ch_connected:
            return
            
        create_table_sql = """
        CREATE TABLE IF NOT EXISTS macro_economic_data
        (
            timestamp           DateTime64(6),
            indicator_name      String,
            indicator_code      String,
            value              Float64,
            source             String DEFAULT 'openbb',
            created_at         DateTime64(6) DEFAULT now64(6)
        )
        ENGINE = MergeTree()
        PARTITION BY toYYYYMM(timestamp)
        ORDER BY (indicator_name, timestamp)
        SETTINGS index_granularity = 8192
        """
        
        try:
            self.clickhouse.client.command(create_table_sql)
            self.logger.info("✅ Tabella macro_economic_data verificata")
        except Exception as e:
            self.logger.error(f"❌ Errore creazione tabella macro: {e}")
    
    def _insert_macro_data(self, macro_data: Dict[str, Any]):
        """Inserisce dati macro-economici nel database"""
        if not self.ch_connected or not macro_data:
            return
            
        try:
            records = []
            for indicator_name, data in macro_data.items():
                records.append({
                    'timestamp': data['timestamp'],
                    'indicator_name': indicator_name,
                    'indicator_code': indicator_name.upper(),
                    'value': data['value'],
                    'source': data.get('source', 'openbb')
                })
            
            if records:
                self.clickhouse.client.insert('macro_economic_data', records)
                self.logger.info(f"✅ Inseriti {len(records)} record macro-economici")
                
        except Exception as e:
            self.logger.error(f"❌ Errore inserimento dati macro: {e}")
    
    def _insert_market_data_records(self, records: List[Dict[str, Any]]):
        """Inserisce record di mercato nella tabella ai_training_data esistente"""
        if not self.ch_connected or not records:
            return
            
        try:
            # Adatta i record alla struttura esistente ai_training_data
            formatted_records = []
            for record in records:
                formatted_record = {
                    'created_date': record['timestamp'].date(),
                    'timestamp': record['timestamp'],
                    'scenario': record['scenario'],
                    'symbol': record['symbol'],
                    'open': record['open'],
                    'high': record['high'],
                    'low': record['low'],
                    'close': record['close'],
                    'volume': record['volume'],
                    'log_return': 0.0,  # Calcoleremo dopo
                    'data_source': record['data_source'],
                    'model_version': 'openbb_v1.0',
                    'feature_count': 0,  # Calcoleremo dopo
                    'is_training': 0,  # Nuovi dati non sono per training
                    'is_validation': 0,
                    'is_test': 0,
                    # Tutti gli indicatori tecnici a 0.0 - saranno calcolati dopo
                    'sma_5': 0.0, 'sma_20': 0.0, 'sma_50': 0.0,
                    'ema_12': 0.0, 'ema_26': 0.0,
                    'macd': 0.0, 'macd_signal': 0.0, 'macd_histogram': 0.0,
                    'rsi': 50.0,
                    'bb_middle': 0.0, 'bb_upper': 0.0, 'bb_lower': 0.0, 'bb_position': 0.5,
                    'volume_sma': 0.0, 'volume_ratio': 1.0,
                    'momentum_5': 0.0, 'momentum_20': 0.0,
                    'volatility_5': 0.0, 'volatility_20': 0.0,
                    'true_range': 0.0, 'atr': 0.0,
                    'future_return_1': 0.0, 'future_return_5': 0.0, 'future_return_20': 0.0
                }
                formatted_records.append(formatted_record)
            
            self.clickhouse.client.insert('ai_training_data', formatted_records)
            self.logger.info(f"✅ Inseriti {len(formatted_records)} record in ai_training_data")
            
        except Exception as e:
            self.logger.error(f"❌ Errore inserimento record mercato: {e}")
    
    def get_integration_status(self) -> Dict[str, Any]:
        """Restituisce lo stato dell'integrazione"""
        status = {
            "timestamp": datetime.now(),
            "clickhouse_connected": self.ch_connected,
            "openbb_connected": self.obb_connected,
            "existing_symbols": [],
            "total_records": 0,
            "macro_table_exists": False
        }
        
        if self.ch_connected:
            try:
                # Conta record esistenti
                count_result = self.clickhouse.client.query("SELECT COUNT(*) FROM ai_training_data").result_rows
                status["total_records"] = count_result[0][0] if count_result else 0
                
                # Simboli esistenti
                status["existing_symbols"] = self.get_existing_symbols()
                
                # Verifica tabella macro
                tables = self.clickhouse.client.query("SHOW TABLES").result_rows
                status["macro_table_exists"] = any('macro_economic_data' in str(table) for table in tables)
                
            except Exception as e:
                status["error"] = str(e)
        
        return status

def main():
    """Test del bridge di integrazione"""
    print("🚀 Test OpenBB-ClickHouse Integration Bridge")
    print("=" * 60)
    
    # Inizializza bridge
    bridge = OpenBBClickHouseBridge()
    
    # Status check
    status = bridge.get_integration_status()
    print(f"\\n📊 STATUS INTEGRAZIONE:")
    print(f"  ClickHouse: {'✅' if status['clickhouse_connected'] else '❌'}")
    print(f"  OpenBB: {'✅' if status['openbb_connected'] else '❌'}")
    print(f"  Record esistenti: {status['total_records']:,}")
    print(f"  Simboli: {len(status['existing_symbols'])} ({status['existing_symbols'][:3]}...)")
    
    if status['clickhouse_connected'] and status['openbb_connected']:
        print("\\n🔄 Test sincronizzazione simbolo AAPL...")
        sync_result = bridge.sync_symbol_data("AAPL", days_back=3)
        print(f"  Risultato: {sync_result}")
        
        print("\\n🌍 Test arricchimento dati macro...")
        macro_result = bridge.enrich_existing_data_with_macro(['AAPL'])
        print(f"  Risultato: {macro_result}")
    
    print("\\n✅ Test completato!")

if __name__ == "__main__":
    main()
