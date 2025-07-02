#!/usr/bin/env python3
"""
Data Fusion Bridge - Integrazione IBKR + OpenBB per sistema MultiAgentHFT

Questo modulo implementa la strategia ibrida per combinare:
- IBKR: Dati real-time e execution di qualità istituzionale  
- OpenBB: Dati macro-economici, news, sentiment, research

Architettura:
IBKR (C++) <-> DataFusionBridge (Python) <-> OpenBB (Python) -> ClickHouse
"""

import sys
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from enum import Enum

# Import dei nostri moduli
from integration_test import OpenBBConnector

class DataSource(Enum):
    """Identificazione della fonte dati"""
    IBKR = "ibkr"
    OPENBB = "openbb"
    FUSED = "fused"

@dataclass
class MarketDataPoint:
    """Struttura dati standardizzata per tutti i provider"""
    symbol: str
    timestamp: datetime
    source: DataSource
    data_type: str  # "price", "economic", "news", etc.
    data: Dict[str, Any]
    quality_score: float = 1.0
    
class IBKRConnectorMock:
    """
    Mock connector per l'interfaccia IBKR C++
    In produzione questo si collegherà al tuo IBKRHistoricalDataProvider
    """
    
    def __init__(self):
        self.connected = False
        logging.info("🏦 IBKR Mock Connector inizializzato")
    
    def connect(self):
        """Simula connessione al sistema IBKR C++"""
        # In produzione: chiamata al bridge C++/Python
        self.connected = True
        logging.info("✅ Connesso al sistema IBKR (mock)")
        return True
    
    def get_realtime_data(self, symbol: str) -> MarketDataPoint:
        """
        Simula recupero dati real-time da IBKR
        In produzione: bridge verso IBKRHistoricalDataProvider::downloadFromIBKR
        """
        if not self.connected:
            raise RuntimeError("IBKR not connected")
        
        # Mock data che simula quello che riceveresti da IBKR
        mock_data = {
            "bid": 150.25,
            "ask": 150.27,
            "last": 150.26,
            "volume": 1250000,
            "high": 151.50,
            "low": 149.80,
            "open": 150.10
        }
        
        return MarketDataPoint(
            symbol=symbol,
            timestamp=datetime.now(),
            source=DataSource.IBKR,
            data_type="realtime_quote",
            data=mock_data,
            quality_score=0.99  # IBKR ha qualità molto alta
        )
    
    def get_historical_data(self, symbol: str, days: int = 30) -> List[MarketDataPoint]:
        """
        Simula recupero dati storici da IBKR
        In produzione: bridge verso IBKRHistoricalDataProvider
        """
        if not self.connected:
            raise RuntimeError("IBKR not connected")
        
        logging.info(f"📊 Mock: Recuperando {days} giorni di dati storici IBKR per {symbol}")
        
        # Mock historical data
        data_points = []
        base_price = 150.0
        
        for i in range(days):
            date = datetime.now() - timedelta(days=days-i)
            price = base_price + (i * 0.5) + ((-1)**i * 2)  # Trend con volatilità
            
            mock_data = {
                "open": price,
                "high": price * 1.02,
                "low": price * 0.98,
                "close": price * 1.01,
                "volume": 1000000 + (i * 50000)
            }
            
            data_points.append(MarketDataPoint(
                symbol=symbol,
                timestamp=date,
                source=DataSource.IBKR,
                data_type="daily_ohlcv",
                data=mock_data,
                quality_score=0.99
            ))
        
        return data_points

class DataFusionBridge:
    """
    Modulo principale per la fusione dati IBKR + OpenBB
    """
    
    def __init__(self):
        self.ibkr = IBKRConnectorMock()
        self.openbb = OpenBBConnector()
        self.logger = self._setup_logging()
        
        self.logger.info("🔄 DataFusionBridge inizializzato")
    
    def _setup_logging(self):
        """Configura logging per il modulo"""
        logger = logging.getLogger("DataFusionBridge")
        logger.setLevel(logging.INFO)
        
        if not logger.handlers:
            handler = logging.StreamHandler(sys.stdout)
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)
        
        return logger
    
    def initialize(self):
        """Inizializza tutte le connessioni"""
        self.logger.info("🚀 Inizializzazione DataFusionBridge...")
        
        # Connetti IBKR
        if not self.ibkr.connect():
            raise RuntimeError("Impossibile connettersi a IBKR")
        
        # Test OpenBB
        if not self.openbb.test_connection():
            raise RuntimeError("Impossibile connettersi a OpenBB")
        
        self.logger.info("✅ Tutte le connessioni stabilite")
        return True
    
    def get_enriched_market_data(self, symbol: str) -> Dict[str, Any]:
        """
        Recupera e fonde dati da entrambe le fonti
        
        Returns:
            dict: Dati arricchiti con informazioni da IBKR e OpenBB
        """
        self.logger.info(f"📈 Recupero dati arricchiti per {symbol}")
        
        result = {
            "symbol": symbol,
            "timestamp": datetime.now().isoformat(),
            "sources": {}
        }
        
        try:
            # 1. Dati primary da IBKR (real-time + storici)
            self.logger.info("🏦 Recupero dati IBKR...")
            ibkr_realtime = self.ibkr.get_realtime_data(symbol)
            ibkr_historical = self.ibkr.get_historical_data(symbol, 7)
            
            result["sources"]["ibkr"] = {
                "realtime": ibkr_realtime.data,
                "historical_points": len(ibkr_historical),
                "last_historical": ibkr_historical[-1].data if ibkr_historical else None,
                "quality_score": ibkr_realtime.quality_score
            }
            
            # 2. Dati complementari da OpenBB
            self.logger.info("📊 Recupero dati OpenBB...")
            openbb_data = self.openbb.get_historical_data(symbol, "yfinance", 7)
            
            if openbb_data:
                result["sources"]["openbb"] = {
                    "provider": "yfinance",
                    "data_points": len(openbb_data['results']),
                    "last_price": openbb_data['results'][-1]['close'],
                    "metadata": openbb_data.get('extra', {})
                }
            
            # 3. Cross-validation
            validation = self._cross_validate_prices(
                ibkr_realtime.data['last'], 
                openbb_data['results'][-1]['close'] if openbb_data else None
            )
            result["validation"] = validation
            
            # 4. Fusion score
            result["fusion_quality"] = self._calculate_fusion_quality(result)
            
            self.logger.info(f"✅ Dati arricchiti pronti (quality: {result['fusion_quality']:.3f})")
            
        except Exception as e:
            self.logger.error(f"❌ Errore nel recupero dati: {e}")
            result["error"] = str(e)
        
        return result
    
    def _cross_validate_prices(self, ibkr_price: float, openbb_price: Optional[float]) -> Dict[str, Any]:
        """Cross-validation tra prezzi IBKR e OpenBB"""
        if openbb_price is None:
            return {"status": "no_openbb_data", "validated": False}
        
        diff_percent = abs(ibkr_price - openbb_price) / ibkr_price * 100
        
        validation = {
            "ibkr_price": ibkr_price,
            "openbb_price": openbb_price,
            "diff_percent": diff_percent,
            "validated": diff_percent < 1.0,  # Tolleranza 1%
            "status": "validated" if diff_percent < 1.0 else "divergence_detected"
        }
        
        if not validation["validated"]:
            self.logger.warning(f"⚠️ Divergenza prezzi rilevata: {diff_percent:.2f}%")
        
        return validation
    
    def _calculate_fusion_quality(self, result: Dict[str, Any]) -> float:
        """Calcola un punteggio di qualità per i dati fusi"""
        quality = 0.0
        
        # Base score da IBKR (fonte primaria)
        if "ibkr" in result["sources"]:
            quality += 0.7 * result["sources"]["ibkr"].get("quality_score", 0)
        
        # Bonus per validazione OpenBB
        if result.get("validation", {}).get("validated", False):
            quality += 0.2
        
        # Bonus per disponibilità dati OpenBB
        if "openbb" in result["sources"]:
            quality += 0.1
        
        return min(quality, 1.0)

def main():
    """Test del DataFusionBridge"""
    
    print("🔄 Test DataFusionBridge - Integrazione IBKR + OpenBB")
    print("=" * 60)
    
    # Inizializza bridge
    bridge = DataFusionBridge()
    
    try:
        # Setup
        bridge.initialize()
        
        # Test con diversi simboli
        symbols = ["AAPL", "MSFT", "GOOGL"]
        
        for symbol in symbols:
            print(f"\n📊 Test per {symbol}")
            print("-" * 30)
            
            enriched_data = bridge.get_enriched_market_data(symbol)
            
            # Mostra risultati
            print(f"✅ Quality Score: {enriched_data.get('fusion_quality', 0):.3f}")
            
            if "validation" in enriched_data:
                val = enriched_data["validation"]
                print(f"🔍 Validation: {val['status']}")
                if val.get("validated"):
                    print(f"   IBKR: ${val['ibkr_price']:.2f}")
                    print(f"   OpenBB: ${val['openbb_price']:.2f}")
                    print(f"   Diff: {val['diff_percent']:.2f}%")
            
            if enriched_data.get("error"):
                print(f"❌ Error: {enriched_data['error']}")
        
        print("\n✅ Test DataFusionBridge completato con successo!")
        
    except Exception as e:
        print(f"❌ Errore durante il test: {e}")
        return 1
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
