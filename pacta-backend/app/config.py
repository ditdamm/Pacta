"""Configuracion de la aplicacion Pacta."""
import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    PORT = int(os.getenv("PORT", 5000))
    DEBUG = os.getenv("FLASK_ENV", "development") == "development"

    SUPABASE_URL = os.getenv("SUPABASE_URL", "")
    SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")

    SOLANA_RPC_URL = os.getenv("SOLANA_RPC_URL", "")
    SOLANA_RPC_TIMEOUT = float(os.getenv("SOLANA_RPC_TIMEOUT", "15"))
    TREASURY_PUBLIC_KEY = os.getenv("TREASURY_PUBLIC_KEY", "")
    TREASURY_PRIVATE_KEY = os.getenv("TREASURY_PRIVATE_KEY", "")
    USDC_MINT = os.getenv("USDC_MINT", "")
    USE_MOCK_SOLANA = os.getenv(
        "USE_MOCK_SOLANA", os.getenv("SOLANA_MOCK", "true")
    ).lower() == "true"
