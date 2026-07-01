import streamlit as st
import json
import requests

# Configuração da Página
st.set_page_config(page_title="Triagem Escolar", page_icon="📋", layout="centered")

st.title("Sistema de Triagem Escolar")

st.warning("""
**Aviso Legal (Disclaimer):** 
Este sistema é de uso exclusivo para **triagem e apoio pedagógico**. 
Os resultados fornecidos não constituem um diagnóstico médico ou psicológico. 
Em caso de risco elevado, o encaminhamento aos profissionais adequados é indispensável.
""")

# Carregar lista de features para gerar o formulário
@st.cache_data
def carregar_features():
    try:
        with open('feature_list.json', 'r') as f:
            return json.load(f)
    except Exception as e:
        st.error(f"Erro ao carregar lista de features: {e}")
        return []

features = carregar_features()

if features:
    with st.form("form_triagem"):
        st.subheader("Dados do Aluno")
        student_id = st.text_input("ID do Aluno", help="Insira apenas o ID ou matrícula. NÃO insira o nome do aluno para garantir o anonimato.")
        
        st.subheader("Questionário")
        st.write("Responda às questões abaixo de acordo com a avaliação do aluno.")
        
        # Dicionário de perguntas amigáveis
        perguntas = {
            "B01006": "Nos últimos 30 dias, você teve dificuldade para dormir?",
            "B01007": "Nos últimos 30 dias, você sentiu que não conseguia se concentrar?",
            "B01014": "Nos últimos 30 dias, você se sentiu muito triste?",
            "B01016": "Nos últimos 30 dias, você sentiu que a vida não valia a pena?",
            "B02011": "Nos últimos 30 dias, você se sentiu sem amigos ou sofreu bullying?",
            "B02013": "Nos últimos 30 dias, você sofreu alguma agressão física?",
            "B02028": "Alguém te tratou mal na escola?",
            "B02029": "Você faltou aulas por motivos de saúde ou insegurança?",
            "B02031": "Os professores foram compreensivos com você?",
            "B02041": "Você teve problemas de relacionamento com os pais/responsáveis?",
            "B02042": "Alguém na família sofreu com problemas financeiros graves?",
            "B04001": "Você costuma faltar aulas sem motivo?",
            "B04003": "Você usa transporte público para a escola?",
            "B04010": "Como você se sente com seu peso ou corpo?",
            "B04012": "Sente necessidade de dietas para emagrecer?",
            "B04013": "Faz exercícios para alterar o peso?",
            "B04014": "Usa remédios para mudar o peso?",
            "B04015": "Forçou vômito para perder peso?",
            "B04016": "Você toma laxantes para perder peso?",
            "B05009": "Você usou drogas ou substâncias ilícitas?",
            "B05011": "Alguém da família usa drogas?",
            "B06001": "Você costuma beber álcool?",
            "B07001": "Você tem fácil acesso a bebidas alcoólicas?",
            "B07002": "Você bebeu álcool nos últimos 30 dias?",
            "B07004": "Você já ficou embriagado?",
            "B07006": "Seus pais/responsáveis sabem se você bebe?",
            "B07008": "Você fumou cigarro nos últimos 30 dias?",
            "B07009": "Você já fumou narguilé?",
            "B07011": "Você já usou cigarro eletrônico (vape)?",
            "B07012": "Alguém fuma perto de você?",
            "B07013": "Seus pais/responsáveis fumam?",
            "B09001": "Você já teve relações sexuais?",
            "B09002": "Usou preservativo na última relação?",
            "B09004": "Você sabe como prevenir doenças sexualmente transmissíveis?",
            "B09005": "Você já sofreu assédio ou violência sexual?",
            "B09009": "Você já pensou em suicídio?",
            "B09018": "Você já tentou suicídio?",
            "B09019": "Você se automutilou?",
            "B12003": "Você sofre violência em casa?",
            "B12004": "Você presenciou violência doméstica?",
            "B12006": "Você tem medo de voltar para casa?",
            "B13006": "Você usa redes sociais mais de 4h por dia?",
            "TEMPODESLOC": "Qual é o tempo de deslocamento para a escola? (minutos)",
            "TEMPOEDFIS": "Qual é o tempo semanal em aulas de educação física? (minutos)",
            "TEMPOEXTRA": "Qual é o tempo diário de atividades extra-curriculares? (minutos)",
            "TEMPOTOTAL": "Qual o tempo total fora de casa por dia? (minutos)"
        }
        
        # Cria campos dinamicamente adequados para cada tipo de pergunta
        respostas = {}
        
        # Listas de opções personalizadas
        opcoes_freq = ["1 - Nunca", "2 - Raramente", "3 - Às vezes", "4 - Na maioria das vezes", "5 - Sempre", "99 - Não informado"]
        opcoes_sim_nao = ["1 - Sim", "2 - Não", "99 - Não informado"]
        opcoes_peso = ["1 - Muito magro(a)", "2 - Magro(a)", "3 - Normal", "4 - Gordo(a)", "5 - Muito gordo(a)", "99 - Não informado"]
        
        # Opções e mapeamento para as variáveis de tempo
        opcoes_desloc = ["Até 10 min", "10 a 20 min", "20 a 30 min", "30 a 60 min", "Mais de 60 min"]
        map_desloc = {"Até 10 min": 5.0, "10 a 20 min": 15.0, "20 a 30 min": 25.0, "30 a 60 min": 45.0, "Mais de 60 min": 90.0}

        opcoes_edfis = ["Sem aulas / Menos de 10 min", "10 a 30 min", "30 a 60 min", "60 a 120 min (1-2h)", "Mais de 120 min"]
        map_edfis = {"Sem aulas / Menos de 10 min": 5.0, "10 a 30 min": 20.0, "30 a 60 min": 45.0, "60 a 120 min (1-2h)": 90.0, "Mais de 120 min": 150.0}

        opcoes_extra = ["Nenhum / Menos de 10 min", "10 a 30 min", "30 a 60 min", "1 a 2h (90 min)", "Mais de 2h (150 min)"]
        map_extra = {"Nenhum / Menos de 10 min": 0.0, "10 a 30 min": 15.0, "30 a 60 min": 45.0, "1 a 2h (90 min)": 90.0, "Mais de 2h (150 min)": 150.0}

        opcoes_total = ["Até 4h (240 min)", "4 a 6h (300 min)", "6 a 8h (420 min)", "8 a 10h (540 min)", "Mais de 10h (660 min)"]
        map_total = {"Até 4h (240 min)": 240.0, "4 a 6h (300 min)": 300.0, "6 a 8h (420 min)": 420.0, "8 a 10h (540 min)": 540.0, "Mais de 10h (660 min)": 660.0}
        
        for feature in features:
            pergunta = perguntas.get(feature, f"Valor para {feature}")
            
            # Se for variável de tempo contínuo (minutos) mapeada para botões de rádio
            if feature == "TEMPODESLOC":
                escolha = st.radio(pergunta, options=opcoes_desloc, horizontal=True)
                respostas[feature] = map_desloc[escolha]
            elif feature == "TEMPOEDFIS":
                escolha = st.radio(pergunta, options=opcoes_edfis, horizontal=True)
                respostas[feature] = map_edfis[escolha]
            elif feature == "TEMPOEXTRA":
                escolha = st.radio(pergunta, options=opcoes_extra, horizontal=True)
                respostas[feature] = map_extra[escolha]
            elif feature == "TEMPOTOTAL":
                escolha = st.radio(pergunta, options=opcoes_total, horizontal=True)
                respostas[feature] = map_total[escolha]
            
            # Perguntas sobre percepção do corpo
            elif feature == "B04010":
                escolha = st.radio(pergunta, options=opcoes_peso, horizontal=True)
                respostas[feature] = float(escolha.split(" - ")[0])
                
            # Perguntas sobre frequência de sentimentos (Nos últimos 30 dias...)
            elif feature in ["B01006", "B01007", "B01014", "B01016"]:
                escolha = st.radio(pergunta, options=opcoes_freq, horizontal=True)
                respostas[feature] = float(escolha.split(" - ")[0])
                
            # Restante (Maioria é Sim/Não)
            else:
                escolha = st.radio(pergunta, options=opcoes_sim_nao, horizontal=True)
                respostas[feature] = float(escolha.split(" - ")[0])
            
        submitted = st.form_submit_button("Submeter para Triagem")
        
        if submitted:
            if not student_id.strip():
                st.error("O campo 'ID do Aluno' é obrigatório!")
            else:
                with st.spinner("Analisando dados..."):
                    payload = {
                        "student_id": student_id,
                        "respostas": respostas
                    }
                    
                    try:
                        response = requests.post("http://127.0.0.1:8000/predict", json=payload)
                        
                        if response.status_code == 200:
                            resultado = response.json()
                            risk_band = resultado.get("risk_band", "baixo")
                            
                            st.divider()
                            st.subheader("Resultado da Triagem")
                            
                            if risk_band == "baixo":
                                st.success("Risco Baixo")
                            elif risk_band == "moderado":
                                st.warning("Risco Moderado")
                            else:
                                st.error("Risco Alto")
                                
                            rec_data = resultado.get("recommendations", {})
                            st.write(f"**Título:** {rec_data.get('title', '')}")
                            st.write(f"**Recomendação:** {rec_data.get('recommendation', '')}")
                            st.info(f"Score calculado: {resultado.get('risk_score', 0):.4f}")
                            
                        else:
                            st.error(f"Erro na API: {response.text}")
                    except requests.exceptions.ConnectionError:
                        st.error("Falha ao conectar na API. Verifique se o backend (FastAPI) está rodando no porto 8000.")
