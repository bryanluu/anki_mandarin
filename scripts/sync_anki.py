#!/usr/bin/env python3
"""
Script: sync_anki.py
Purpose: Triggers a full sync with AnkiWeb directly from the terminal
         using AnkiConnect. Requires Anki Desktop to be open and running.

Usage:
    python scripts/sync_anki.py
"""
import json
import requests
import sys

ANKI_URL = "http://localhost:8765"

def main():
    print("Triggering AnkiWeb sync...")
    payload = {
        "action": "sync",
        "version": 6
    }
    
    try:
        response = requests.post(ANKI_URL, json=payload)
        result = response.json()
        
        if result.get("error"):
            print(f"❌ Sync failed: {result['error']}")
            sys.exit(1)
            
        # If successful, result['result'] is often None
        if result.get("result") is None:
            print("✅ Sync successful! (Collection is up to date)")
        else:
            print(f"✅ Sync successful: {result.get('result')}")
        
    except requests.exceptions.ConnectionError:
        print("❌ Error: Could not connect to AnkiConnect. Is Anki running on your Macbook?")
        sys.exit(1)

if __name__ == '__main__':
    main()
