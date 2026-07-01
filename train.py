import os
import zipfile
import glob
import json
import re
import yaml
import requests
import joblib
import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split, StratifiedKFold
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import roc_auc_score, average_precision_score, precision_score, recall_score, f1_score, confusion_matrix, classification_report
# ==========================================
# 1. Configurações e Download de Dados
# ==========================================

URL_MICRODADOS_ZIP = "https://svs.aids.gov.br/daent/cgdnt/pense/microdados-PeNSE-2019-csv.zip"
URL_DIC_XLSX = "https://svs.aids.gov.br/daent/cgdnt/pense/dicionario-PeNSE-2019.xlsx"
URL_DIC_XLS = "https://svs.aids.gov.br/daent/cgdnt/pense/dicionario-PeNSE-2019.xls"

DATA_DIR = "pense_data"
os.makedirs(DATA_DIR, exist_ok=True)

def download(url: str, out_path: str, chunk_size: int = 1<<20):
    if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
        print(f"[ok] Já existe: {out_path}")
        return out_path
    print(f"[dl] Baixando: {url}")
    r = requests.get(url, stream=True, timeout=60)
    r.raise_for_status()
    with open(out_path, "wb") as f:
        for chunk in r.iter_content(chunk_size=chunk_size):
            if chunk:
                f.write(chunk)
    return out_path

# Baixar microdados
zip_path = os.path.join(DATA_DIR, "microdados_pense_2019_csv.zip")
download(URL_MICRODADOS_ZIP, zip_path)

# Extrair microdados
extract_dir = os.path.join(DATA_DIR, "extracted")
os.makedirs(extract_dir, exist_ok=True)
print("[ok] Extraindo microdados...")
with zipfile.ZipFile(zip_path, "r") as z:
    z.extractall(extract_dir)

csv_candidates = sorted(glob.glob(os.path.join(extract_dir, "**", "*.csv"), recursive=True), key=os.path.getsize, reverse=True)
csv_path = csv_candidates[0]
print(f"[ok] CSV selecionado: {csv_path}")

# Baixar dicionário
dic_path = os.path.join(DATA_DIR, "dicionario_pense_2019.xlsx")
try:
    download(URL_DIC_XLSX, dic_path)
except Exception as e:
    print(f"Falha ao baixar XLSX, tentando XLS: {e}")
    dic_path = os.path.join(DATA_DIR, "dicionario_pense_2019.xls")
    download(URL_DIC_XLS, dic_path)

# ==========================================
# 2. Carregamento Robusto do Dicionário
# ==========================================

QUESTION_KWS = ["últimos", "ultimos", "dias", "vezes", "frequência", "frequencia", "você", "voce", "com que frequência", "nos últimos", "nos ultimos"]

def _score_sheet_for_dictionary(df_sheet: pd.DataFrame) -> float:
    if df_sheet is None or df_sheet.empty:
        return -1e9
    txt_cols = [c for c in df_sheet.columns if df_sheet[c].dtype == object]
    if len(txt_cols) == 0:
        return -1e9
    
    sample_texts = []
    sub_df = df_sheet[txt_cols].head(200)
    for idx, row in sub_df.iterrows():
        row_str = " ".join(str(val).lower() for val in row.values)
        sample_texts.append(row_str)
        
    sample = pd.Series(sample_texts)
    kscore = sum(sample.str.contains(k, regex=False).mean() for k in QUESTION_KWS)
    lscore = sample.str.len().mean() / 100.0
    size_score = np.log1p(len(df_sheet)) / 10.0
    return float(kscore + lscore + size_score)

def _infer_header_row(df_raw: pd.DataFrame, max_rows: int = 25) -> int | None:
    best_i, best_score = None, -1e9
    for i in range(min(max_rows, len(df_raw))):
        row_values = df_raw.iloc[i].tolist()
        row_strs = [str(x).lower() for x in row_values]
        text = " ".join(row_strs)
        score = 0
        for k in ["vari", "var", "cód", "cod", "descr", "pergun", "item", "quest"]:
            if k in text:
                score += 1
        # penalizar linha com muitos nans
        nan_count = sum(1 for x in row_strs if x == 'nan' or x.strip() == '')
        score -= (nan_count / len(row_strs))
        if score > best_score:
            best_score, best_i = score, i
    return best_i if best_score >= 2 else None

def load_dictionary_robust(dic_path: str) -> pd.DataFrame:
    xls = pd.ExcelFile(dic_path)
    best_sheet, best_score, best_df = None, -1e9, None
    for sh in xls.sheet_names:
        try:
            raw = pd.read_excel(dic_path, sheet_name=sh, header=None)
        except Exception:
            continue
        header_row = _infer_header_row(raw)
        if header_row is not None:
            try:
                d = pd.read_excel(dic_path, sheet_name=sh, header=header_row)
            except Exception:
                d = pd.read_excel(dic_path, sheet_name=sh)
        else:
            d = pd.read_excel(dic_path, sheet_name=sh)
        sc = _score_sheet_for_dictionary(d)
        if sc > best_score:
            best_sheet, best_score, best_df = sh, sc, d
    if best_df is None:
        raise RuntimeError("Não foi possível carregar nenhuma aba do dicionário de dados.")
    print(f"[ok] Aba escolhida do dicionário: {best_sheet!r} (score={best_score:.2f}) | shape={best_df.shape}")
    return best_df.dropna(axis=1, how="all")

# ==========================================
# 3. Processamento de Dados e Alvo
# ==========================================

print("Carregando microdados PeNSE...")
for enc in ["utf-8", "latin-1", "cp1252"]:
    try:
        df = pd.read_csv(csv_path, encoding=enc, low_memory=False)
        print(f"[ok] Microdados carregados com encoding {enc}. Shape: {df.shape}")
        break
    except UnicodeDecodeError:
        continue

dic = load_dictionary_robust(dic_path)

df_cols = pd.Index(df.columns.astype(str))
var_scores = {c: float(dic[c].dropna().astype(str).str.strip().head(2000).isin(df_cols).mean() * 100.0 - dic[c].dropna().astype(str).str.strip().head(2000).str.len().mean()/50.0) for c in dic.columns}
var_col = max(var_scores, key=var_scores.get)

desc_scores = {c: float(dic[c].dropna().astype(str).str.lower().head(2000).str.len().mean()/50.0 + sum(dic[c].dropna().astype(str).str.lower().head(2000).str.contains(k, regex=False).mean() for k in QUESTION_KWS) * 5.0) for c in dic.columns}
desc_col = max(desc_scores, key=desc_scores.get)

dic["_var"] = dic[var_col].astype(str).str.strip()
dic["_desc"] = dic[desc_col].astype(str).str.strip().str.lower()
dic = dic[~dic["_var"].str.fullmatch(r"-?\d+(\.\d+)?", na=False)].copy()

# Encontrar variável alvo (tristeza/sofrimento psíquico)
def find_vars_all(keywords=None, regexes=None, top=50):
    mask = np.zeros(len(dic), dtype=bool)
    if keywords:
        for k in keywords:
            mask |= dic["_desc"].str.contains(str(k).lower(), na=False, regex=False)
    if regexes:
        for rx in regexes:
            mask |= dic["_desc"].str.contains(rx, na=False, regex=True)
    return dic.loc[mask, [var_col, desc_col]].dropna().head(top)

target_searches = [
    [r"\btrist", r"sentiu.*trist", r"muito.*trist", r"triste|tristeza"],
    [r"vida.*n[aã]o.*vale", r"n[aã]o.*vale.*pena"],
    [r"deprim", r"desanim", r"sem\s+esperan", r"sem\s+esperanç"]
]

y_var = None
for rx_list in target_searches:
    c = find_vars_all(regexes=rx_list, top=80)
    if len(c) > 0:
        for _, row in c.iterrows():
            cand = str(row[var_col]).strip()
            if cand in df.columns:
                y_var = cand
                break
        if y_var:
            break

if not y_var:
    raise RuntimeError("Não foi possível identificar a variável alvo automáticamente.")
print(f"[ok] Variável alvo selecionada: {y_var}")

# Filtrar Ensino Médio
grade_candidates = pd.concat([
    find_vars_all(keywords=["ano escolar"], top=20),
    find_vars_all(keywords=["série"], top=20),
    find_vars_all(keywords=["serie"], top=20),
    find_vars_all(keywords=["em que ano"], top=20),
    find_vars_all(keywords=["ensino médio"], top=20),
], axis=0).drop_duplicates()

grade_var = str(grade_candidates.iloc[0][var_col]).strip()
if grade_var not in df.columns:
    import difflib
    close = difflib.get_close_matches(grade_var, df.columns, n=1, cutoff=0.55)
    if close:
        grade_var = close[0]

s = pd.to_numeric(df[grade_var], errors="coerce")
vals = sorted(set(s.dropna().astype(int).unique().tolist()))[:50]
HIGH_SCHOOL_CODES = None
if set(range(1,8)).issuperset(vals) and len(vals) >= 5:
    HIGH_SCHOOL_CODES = {5, 6, 7}
elif set(range(1,4)).issuperset(vals):
    HIGH_SCHOOL_CODES = {1, 2, 3}
else:
    HIGH_SCHOOL_CODES = set(sorted(s.dropna().astype(int).unique().tolist())[-3:])

df_hs = df[df[grade_var].isin(HIGH_SCHOOL_CODES)].copy()
print(f"[ok] Registros Ensino Médio: {len(df_hs)} de {len(df)}")

# Criar Target Binário
def make_binary_target(series):
    s = pd.to_numeric(series, errors="coerce")
    if s.dropna().between(1, 5).mean() > 0.8:
        return (s >= 4).astype(int)
    if s.dropna().isin([1, 2]).mean() > 0.8:
        return (s == 1).astype(int)
    return (s >= s.quantile(0.8)).astype(int)

df_hs["y"] = make_binary_target(df_hs[y_var])
print("Distribuição da classe alvo:")
print(df_hs["y"].value_counts(normalize=True))

# ==========================================
# 4. Seleção e Limpeza de Features
# ==========================================

THEME_REGEX = {
    "sono": [r"\bsono\b", r"dorm", r"ins[oô]nia", r"acord", r"cansad", r"fadig"],
    "violencia_bullying": [r"viol", r"bullying", r"ameaç", r"ameac", r"agress", r"briga", r"humilh", r"zoaram", r"apanh", r"assedi"],
    "apoio_social_familia": [r"amig", r"fam[ií]l", r"famil", r"pais", r"m[aã]e", r"pai", r"respons[aá]vel", r"convers", r"apoio", r"preocup"],
    "atividade_fisica": [r"atividade\s+f[ií]sica", r"atividade\s+fisica", r"exerc", r"esporte", r"sedent", r"\bcaminh"],
    "substancias": [r"\b[aá]lcool\b", r"\balcool\b", r"bebida", r"cigar", r"tabaco", r"narguil", r"maconha", r"droga"],
    "alimentacao_rotina": [r"aliment", r"cafe\s+da\s+manha", r"refei", r"fruta", r"refrigerante", r"ultraprocess", r"rotina"],
    "tela_internet": [r"\btela\b", r"celular", r"internet", r"redes\s+sociais", r"videogame", r"tv", r"tempo\s+de\s+tela"],
    "escola_contexto": [r"escola", r"aula", r"falt", r"reprov", r"nota", r"estud", r"trabalh", r"trajeto"],
}

MENTAL_HEALTH_REGEX = [r"deprim", r"trist", r"vida.*n[aã]o.*vale", r"sem\s+esperan", r"ansios", r"preocup.*demais", r"solit"]

def dic_filter_by_regex(regex_list):
    mask = np.zeros(len(dic), dtype=bool)
    for rx in regex_list:
        mask |= dic["_desc"].str.contains(rx, na=False, regex=True)
    return dic.loc[mask, [var_col, desc_col]].dropna()

theme_vars = {}
for theme, rx_list in THEME_REGEX.items():
    cands = dic_filter_by_regex(rx_list)
    codes = [str(v).strip() for v in cands[var_col].tolist() if str(v).strip() in df_hs.columns]
    theme_vars[theme] = codes

selected_cols = sorted(set(sum(theme_vars.values(), [])))
selected_cols = [c for c in selected_cols if c not in {y_var, "y"}]

# Excluir saúde mental direta para evitar vazamento semântico
mh_cands = dic_filter_by_regex(MENTAL_HEALTH_REGEX)
mh_codes = set([str(v).strip() for v in mh_cands[var_col].tolist()])
selected_cols = [c for c in selected_cols if c not in mh_codes]

if len(selected_cols) < 30:
    print("[atenção] Poucas colunas temáticas. Usando fallback de todas as colunas.")
    selected_cols = [c for c in df_hs.columns if c not in {y_var, "y", grade_var, "ESCOLA", "TURMA", "UPA"}]

def is_id_like(series: pd.Series) -> bool:
    s = series.dropna().astype(str)
    if len(s) == 0:
        return False
    nunique = s.nunique()
    unique_ratio = nunique / len(s)
    alnum_ratio = s.str.contains(r"[A-Za-z].*\d|\d.*[A-Za-z]", regex=True).mean()
    avg_len = s.str.len().mean()
    return (unique_ratio > 0.50 and nunique > 200) or (alnum_ratio > 0.30 and avg_len > 6)

# Limpar alta cardinalidade
final_cols = []
for c in selected_cols:
    if c in df_hs.columns:
        if not is_id_like(df_hs[c]):
            final_cols.append(c)

X2 = df_hs[final_cols].copy()
y2 = df_hs["y"].astype(int).copy()

# Tipagem
cat_cols2 = []
num_cols2 = []
for c in X2.columns:
    s = X2[c]
    s_num = pd.to_numeric(s, errors="coerce")
    non_null = s.notna().sum()
    if non_null == 0:
        cat_cols2.append(c)
        continue
    success = s_num.notna().sum() / non_null
    if success >= 0.90:
        num_cols2.append(c)
        X2[c] = s_num
    else:
        cat_cols2.append(c)

print(f"[ok] Dataset de Modelagem pronto. Features: {X2.shape[1]} (Num: {len(num_cols2)}, Cat: {len(cat_cols2)})")

# ==========================================
# 5. Treinamento e Calibração
# ==========================================

def make_preprocess_onehot(cat_cols, num_cols):
    return ColumnTransformer(
        transformers=[
            ("cat", Pipeline(steps=[
                ("imputer", SimpleImputer(strategy="most_frequent")),
                ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=True))
            ]), cat_cols),
            ("num", Pipeline(steps=[
                ("imputer", SimpleImputer(strategy="median"))
            ]), num_cols),
        ],
        remainder="drop"
    )

def make_preprocess_ordinal(cat_cols, num_cols):
    return ColumnTransformer(
        transformers=[
            ("cat", Pipeline(steps=[
                ("imputer", SimpleImputer(strategy="most_frequent")),
                ("ord", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1))
            ]), cat_cols),
            ("num", Pipeline(steps=[
                ("imputer", SimpleImputer(strategy="median"))
            ]), num_cols),
        ],
        remainder="drop"
    )

def cv_eval(model, X, y, n_splits=5):
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    rocs, pras = [], []
    for train_idx, test_idx in skf.split(X, y):
        Xtr, Xte = X.iloc[train_idx], X.iloc[test_idx]
        ytr, yte = y.iloc[train_idx], y.iloc[test_idx]
        model.fit(Xtr, ytr)
        p = model.predict_proba(Xte)[:, 1]
        rocs.append(roc_auc_score(yte, p))
        pras.append(average_precision_score(yte, p))
    return float(np.mean(rocs)), float(np.mean(pras))

X2_train, X2_test, y2_train, y2_test = train_test_split(
    X2, y2, test_size=0.25, random_state=42, stratify=y2
)

# Pipeline LR
lr_pipe = Pipeline(steps=[
    ("preprocess", make_preprocess_onehot(cat_cols2, num_cols2)),
    ("clf", LogisticRegression(max_iter=400, class_weight="balanced"))
])

# Pipeline HGB
hgb_pipe = Pipeline(steps=[
    ("preprocess", make_preprocess_ordinal(cat_cols2, num_cols2)),
    ("clf", HistGradientBoostingClassifier(max_depth=6, learning_rate=0.08, max_iter=300, random_state=42))
])

print("Avaliando modelos...")
lr_roc, lr_pr = cv_eval(lr_pipe, X2_train, y2_train)
hgb_roc, hgb_pr = cv_eval(hgb_pipe, X2_train, y2_train)

print(f"Logistic Regression CV ROC-AUC: {lr_roc:.4f} | PR-AUC: {lr_pr:.4f}")
print(f"HistGradientBoosting CV ROC-AUC: {hgb_roc:.4f} | PR-AUC: {hgb_pr:.4f}")

if hgb_pr > lr_pr:
    best_pipe = hgb_pipe
    print("[ok] HistGradientBoosting selecionado como melhor modelo.")
else:
    best_pipe = lr_pipe
    print("[ok] Logistic Regression selecionado como melhor modelo.")

# Calibração
calibrated = CalibratedClassifierCV(best_pipe, method="sigmoid", cv=3)
calibrated.fit(X2_train, y2_train)

# ==========================================
# 6. Avaliação de Thresholds e Métricas
# ==========================================

proba_test = calibrated.predict_proba(X2_test)[:, 1]

test_roc = roc_auc_score(y2_test, proba_test)
test_pr = average_precision_score(y2_test, proba_test)

# Definir thresholds com base no Recall desejado
thresholds = np.linspace(0.05, 0.95, 19)
rows = []
for t in thresholds:
    p = (proba_test >= t).astype(int)
    rows.append({
        "threshold": float(t),
        "precision": precision_score(y2_test, p, zero_division=0),
        "recall": recall_score(y2_test, p, zero_division=0),
        "f1": f1_score(y2_test, p, zero_division=0)
    })

df_metrics = pd.DataFrame(rows)

# Seleção automática de limiares focando em Recall (Sensibilidade) elevado
# HIGH_RISK_THR: Limiar que entrega cerca de 70% de recall
# MOD_RISK_THR: Limiar que entrega cerca de 85% de recall
high_risk_thr = 0.50
mod_risk_thr = 0.35

for _, r in df_metrics.sort_values("threshold").iterrows():
    if r["recall"] <= 0.70:
        high_risk_thr = r["threshold"]
        break

for _, r in df_metrics.sort_values("threshold").iterrows():
    if r["recall"] <= 0.85:
        mod_risk_thr = r["threshold"]
        break

# Garantir ordem correta
if mod_risk_thr >= high_risk_thr:
    mod_risk_thr = max(0.05, high_risk_thr - 0.15)

print(f"[ok] Thresholds selecionados: Alto Risco = {high_risk_thr:.2f} | Risco Moderado = {mod_risk_thr:.2f}")

# ==========================================
# 7. Salvando Artefatos
# ==========================================

# Salvar modelo
print("[ok] Salvando model.joblib...")
joblib.dump(calibrated, 'model.joblib')

# Salvar lista de features
print("[ok] Salvando feature_list.json...")
with open('feature_list.json', 'w') as f:
    json.dump(list(X2.columns), f)

# Salvar threshold.json
print("[ok] Salvando threshold.json...")
with open('threshold.json', 'w') as f:
    json.dump({
        "HIGH_RISK_THR": float(high_risk_thr),
        "MOD_RISK_THR": float(mod_risk_thr)
    }, f)

# Salvar relatório de métricas final
metrics_summary = {
    "test_roc_auc": float(test_roc),
    "test_pr_auc": float(test_pr),
    "chosen_thresholds": {
        "HIGH_RISK_THR": float(high_risk_thr),
        "MOD_RISK_THR": float(mod_risk_thr)
    },
    "metrics_at_high_threshold": {
        "precision": float(df_metrics.loc[df_metrics["threshold"] == high_risk_thr, "precision"].values[0]) if len(df_metrics.loc[df_metrics["threshold"] == high_risk_thr]) > 0 else None,
        "recall": float(df_metrics.loc[df_metrics["threshold"] == high_risk_thr, "recall"].values[0]) if len(df_metrics.loc[df_metrics["threshold"] == high_risk_thr]) > 0 else None,
    },
    "metrics_at_mod_threshold": {
        "precision": float(df_metrics.loc[df_metrics["threshold"] == mod_risk_thr, "precision"].values[0]) if len(df_metrics.loc[df_metrics["threshold"] == mod_risk_thr]) > 0 else None,
        "recall": float(df_metrics.loc[df_metrics["threshold"] == mod_risk_thr, "recall"].values[0]) if len(df_metrics.loc[df_metrics["threshold"] == mod_risk_thr]) > 0 else None,
    }
}

with open('metrics.json', 'w') as f:
    json.dump(metrics_summary, f, indent=4)

print("[ok] Processo de treinamento finalizado e artefatos salvos com sucesso!")
