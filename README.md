# Sistema de Triagem Escolar e Apoio Pedagógico

Este projeto é uma solução de ponta a ponta desenvolvida para a avaliação e triagem de risco de sofrimento psíquico/sintomas depressivos em estudantes do Ensino Médio. A ferramenta utiliza um modelo de Machine Learning calibrado com os microdados públicos da pesquisa **PeNSE 2019 (IBGE)**.

> [!WARNING]
> **Aviso de Escopo e Ética:** Este sistema é de uso exclusivo para apoio pedagógico e triagem primária. Os resultados gerados são probabilísticos e baseados em autorrelatos, **não constituindo diagnóstico médico ou psicológico**. Em casos de risco elevado, o encaminhamento imediato aos profissionais especializados e à rede local de saúde (UBS/CAPS) é indispensável.

---

## 📁 Estrutura do Projeto

* **`train.py`**: Script de treinamento reprodutível do modelo de Machine Learning. Ele automatiza o download dos dados da PeNSE, filtra o Ensino Médio, seleciona as variáveis temáticas, treina o classificador e exporta os artefatos.
* **`api.py`**: Backend desenvolvido em **FastAPI** que carrega o modelo em memória e disponibiliza endpoints de predição e monitoramento de saúde.
* **`app.py`**: Frontend web desenvolvido em **Streamlit** que carrega dinamicamente as perguntas do modelo e apresenta a interface para preenchimento e exibição de resultados.
* **`recommendations.yml`**: Arquivo de configurações com os protocolos de acolhimento e recomendações mapeadas por nível de risco.
* **`feature_list.json`**: Lista das perguntas técnicas esperadas pelo modelo de inferência.
* **`threshold.json`**: Limiares de classificação de probabilidade para definição de risco baixo, moderado e alto.
* **`model.joblib`**: O pipeline completo do modelo treinado e calibrado pronto para uso na API.
* **`metrics.json`**: Relatório gerado pós-treino contendo as principais métricas de desempenho (ROC-AUC, PR-AUC, Precisão/Recall) do modelo atual.

---

##  Como Executar Localmente

### 1. Preparação do Ambiente
Certifique-se de ter o Python instalado. Clone o repositório, navegue até a pasta do projeto e instale as dependências listadas:
```bash
pip install -r requirements.txt
```

### 2. Executar o Treinamento do Modelo (Opcional)
Caso queira reconstruir o modelo, atualizar as features ou re-treinar a partir dos dados brutos da PeNSE 2019:
```bash
python train.py
```
*Esse script baixará e extrairá automaticamente os microdados públicos da PeNSE (~118 MB), executará o pipeline e sobrescreverá os arquivos `model.joblib`, `feature_list.json` e `threshold.json` na raiz.*

### 3. Iniciar a API Backend (FastAPI)
Para colocar o motor de inferência no ar:
```bash
python api.py
```
*(Alternativa: `uvicorn api:app --reload`)*  
A API estará disponível no endereço: `http://127.0.0.1:8000`

### 4. Iniciar a Interface Web (Streamlit)
Com a API rodando, abra outro terminal na pasta do projeto e inicie a interface do usuário:
```bash
python -m streamlit run app.py
```
A página abrirá automaticamente no navegador em `http://localhost:8501`.

---

## 📊 Métricas do Modelo Atual
O modelo atualmente em produção foi selecionado via validação cruzada (**HistGradientBoosting** com calibração de probabilidade Sigmoide), obtendo as seguintes métricas no conjunto de testes (*holdout*):

* **ROC-AUC:** `0.8587`
* **PR-AUC:** `0.7724`
* **Limiar Risco Moderado (Recall ~85%):** Threshold `0.25`
* **Limiar Risco Alto (Recall ~67%):** Threshold `0.45`

*Para detalhes de precisão e distribuição de predições, consulte o arquivo `metrics.json`.*
