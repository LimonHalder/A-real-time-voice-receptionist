"""Verify your Groq key and list the chat models it can use. Run: python check_groq.py"""
import os

import httpx
from dotenv import load_dotenv

load_dotenv()
r = httpx.get("https://api.groq.com/openai/v1/models",
              headers={"Authorization": f"Bearer {os.getenv('GROQ_API_KEY')}"})
print("HTTP", r.status_code)
print(sorted(m["id"] for m in r.json()["data"]) if r.ok else r.text)
