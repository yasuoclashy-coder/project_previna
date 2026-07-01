import joblib
import json
import os
import yaml
import pandas as pd
import logging
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Dict, Any, List, Optional
import uvicorn

# Configuração de logging seguro
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(
    title="API de Triagem Escolar",
    description="API para avaliação de risco baseada em modelo de Machine Learning.",
    version="1.0.0"
)

# Variáveis globais para os artefatos
modelo = None
features = []
thresholds = {}
recommendations = {}

@app.on_event("startup")
def carregar_artefatos():
    global modelo, features, thresholds, recommendations
    try:
        modelo = joblib.load('model.joblib')
        
        with open('feature_list.json', 'r') as f:
            features = json.load(f)
            
        with open('threshold.json', 'r') as f:
            thresholds = json.load(f)
            
        with open('recommendations.yml', 'r', encoding='utf-8') as f:
            recommendations = yaml.safe_load(f)
            
        logger.info("Artefatos carregados com sucesso (modelo, features, thresholds, recomendações).")
    except Exception as e:
        logger.error(f"Erro ao carregar artefatos: {e}")
        raise RuntimeError(f"Falha na inicialização da API devido à ausência de artefatos essenciais: {e}")

class FormularioAluno(BaseModel):
    student_id: str
    respostas: Dict[str, Any]

@app.get("/health")
def health_check():
    return {"status": "ok", "message": "API está rodando normalmente."}

@app.post("/predict")
def avaliar_risco(dados: FormularioAluno):
    try:
        logger.info(f"Recebida requisição de triagem.") # Não logamos student_id por segurança
        
        # Converte para DataFrame
        df_entrada = pd.DataFrame([dados.respostas])
        
        # Preenche features faltantes com 0 e garante a ordem
        for col in features:
            if col not in df_entrada.columns:
                df_entrada[col] = 0
        df_entrada = df_entrada[features]
        
        # Predição de probabilidade
        probabilidade = float(modelo.predict_proba(df_entrada)[0][1])
        
        # Classificação baseada nos thresholds
        risk_band = "baixo"
        if probabilidade >= thresholds.get("HIGH_RISK_THR", 0.7):
            risk_band = "alto"
        elif probabilidade >= thresholds.get("MOD_RISK_THR", 0.4):
            risk_band = "moderado"
            
        # Busca recomendação
        rec_data = recommendations.get(risk_band, {})
        
        logger.info(f"Triagem concluída com sucesso. Nível de risco gerado: {risk_band}")
        
        return {
            "student_id": dados.student_id,
            "risk_score": probabilidade,
            "risk_band": risk_band,
            "flags": [], # Pode ser expandido futuramente com SHAP ou feature importances
            "recommendations": rec_data
        }
        
    except Exception as e:
        logger.error(f"Erro durante a predição: {str(e)}")
        raise HTTPException(status_code=500, detail="Erro interno durante a predição.")

if __name__ == "__main__":
    uvicorn.run("api:app", host="127.0.0.1", port=8000, reload=True)