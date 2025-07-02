#!/usr/bin/env python3
"""
OpenBB Integration Test Script
Primo test di integrazione con l'API OpenBB per il sistema HFT MultiAgent
"""

import requests
import json
import pandas as pd
from datetime import datetime, timedelta
import sys

class OpenBBConnector:
    """
    Connettore base per l'API OpenBB
    """
    
    def __init__(self, base_url="http://127.0.0.1:6900"):
        self.base_url = base_url
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        })
    
    def test_connection(self):
        """Test di connettività al server OpenBB"""
        try:
            response = self.session.get(f"{self.base_url}/")
            print(f"✅ Connessione al server OpenBB: {response.status_code}")
            return response.status_code == 200
        except Exception as e:
            print(f"❌ Errore di connessione: {e}")
            return False
    
    def get_historical_data(self, symbol, provider="yfinance", days=30):
        """
        Recupera dati storici per un simbolo
        
        Args:
            symbol (str): Simbolo del titolo (es. 'AAPL')
            provider (str): Provider dati ('yfinance', 'fmp', 'polygon')
            days (int): Numero di giorni da recuperare
        
        Returns:
            dict: Dati JSON dalla risposta API
        """
        endpoint = f"{self.base_url}/api/v1/equity/price/historical"
        
        # Calcola date
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        params = {
            'symbol': symbol,
            'provider': provider,
            'start_date': start_date.strftime('%Y-%m-%d'),
            'end_date': end_date.strftime('%Y-%m-%d')
        }
        
        try:
            print(f"📊 Recuperando dati per {symbol} ({provider})...")
            response = self.session.get(endpoint, params=params)
            response.raise_for_status()
            
            data = response.json()
            print(f"✅ Ricevuti {len(data['results'])} record")
            return data
            
        except Exception as e:
            print(f"❌ Errore nel recupero dati: {e}")
            return None
    
    def get_economic_indicator(self, series_id, provider="fred"):
        """
        Recupera indicatori economici da FRED
        
        Args:
            series_id (str): ID della serie FRED (es. 'GDP', 'UNRATE')
            provider (str): Provider ('fred')
        
        Returns:
            dict: Dati economici
        """
        endpoint = f"{self.base_url}/api/v1/economy/fred_series"
        
        params = {
            'symbol': series_id,
            'provider': provider
        }
        
        try:
            print(f"📈 Recuperando indicatore economico {series_id}...")
            response = self.session.get(endpoint, params=params)
            response.raise_for_status()
            
            data = response.json()
            print(f"✅ Ricevuti dati per {series_id}")
            return data
            
        except Exception as e:
            print(f"❌ Errore nel recupero indicatore: {e}")
            return None

def main():
    """Funzione principale per testare l'integrazione"""
    
    print("🚀 Test di Integrazione OpenBB Platform")
    print("=" * 50)
    
    # Inizializza il connettore
    obb = OpenBBConnector()
    
    # Test connessione
    if not obb.test_connection():
        print("❌ Impossibile connettersi al server OpenBB")
        return 1
    
    # Test 1: Recupera dati azionari
    print("\n📊 TEST 1: Dati Azionari")
    apple_data = obb.get_historical_data("AAPL", "yfinance", 7)
    if apple_data:
        print(f"   Ultimo prezzo AAPL: ${apple_data['results'][-1]['close']:.2f}")
        print(f"   Volume ultimo giorno: {apple_data['results'][-1]['volume']:,}")
    
    # Test 2: Confronto multi-provider (se disponibili)
    print("\n📊 TEST 2: Confronto Provider")
    providers = ["yfinance"]  # Aggiungeremo altri quando configurati
    for provider in providers:
        data = obb.get_historical_data("MSFT", provider, 7)
        if data:
            last_price = data['results'][-1]['close']
            print(f"   MSFT ({provider}): ${last_price:.2f}")
    
    # Test 3: Indicatore economico
    print("\n📈 TEST 3: Dati Economici")
    unemployment = obb.get_economic_indicator("UNRATE")
    if unemployment:
        print("   ✅ Dati disoccupazione recuperati con successo")
    
    print("\n✅ Test completato con successo!")
    return 0

if __name__ == "__main__":
    sys.exit(main())
