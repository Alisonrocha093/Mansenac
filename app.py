"""
Gerenciador de OS & Relatórios IA  —  duas bases correlacionadas (OrdemServico + MaoDeObra)

• OrdemServico.csv  : 1 linha por OS (dashboard, painel das unidades, NLP, pesquisa, relatórios de IA e chat).
• MaoDeObra.csv     : 1 linha por apontamento de manutentor em uma OS (horas trabalhadas).
• SolicitacaoServico.csv : 1 linha por solicitação (SS) aberta pelo usuário; cada SS pode originar uma OS.
  Ligada às OS por  SolicitacaoServico[Column1.idOrdemservico] = OrdemServico[Column1.idOrdemServico]
  (cria as colunas SS_* na OS: solicitante, local, data da solicitação, status da SS, prazos solicitação→OS→finalização).
  A base de solicitações é opcional (sem ela o app abre normalmente).
• As bases de OS e mão de obra são ligadas por   MaoDeObra[Column1.idOrdemServico] = OrdemServico[Column1.idOrdemServico].
  Os apontamentos são AGREGADOS por OS antes da junção (1 OS continua sendo 1 linha → contagens e KPIs não inflam).
• As unidades do Senac vêm da coluna  OrdemServico[Column1.unidade]  agrupadas pelo NOME FINAL (ex.: "TERREO ESCOLA TÉCNICA" → "ESCOLA TÉCNICA"; a mão de obra herda a unidade da OS).
• Fontes de dados (a ordem vale para CADA arquivo):
    1) arquivo enviado na barra lateral (apenas usuários com acesso total "*")
    2) link de compartilhamento do OneDrive/SharePoint em st.secrets (BASE_OS_URL / BASE_MO_URL)
    3) arquivo local (OrdemServico.csv / MaoDeObra.csv) na pasta do app
  A base de mão de obra é opcional: sem ela o app abre normalmente, só com as OS.
• OrdemServicoManutentoresPrevistos.csv (BASE_PREV_URL) e OrdemServicoMaquinaEquipamento.csv (BASE_MAQ_URL):
  opcionais, ligadas por idOrdemServico. Criam as colunas PREV_* (previsto x executado) e MAQ_* (equipamento,
  histórico e recorrência). O nome do equipamento é DEDUZIDO do campo "maquina" das solicitações.

Segredos (.streamlit/secrets.toml):
    GROQ_API_KEY = "..."
    BASE_OS_URL  = "https://.../OrdemServico.csv"     # link "Compartilhar" do OneDrive/SharePoint
    BASE_MO_URL  = "https://.../MaoDeObra.csv"        # idem (opcional)
    BASE_SS_URL  = "https://.../SolicitacaoServico.csv"  # idem (opcional)
    BASE_PREV_URL = "https://.../OrdemServicoManutentoresPrevistos.csv"  # idem (opcional)
    BASE_MAQ_URL  = "https://.../OrdemServicoMaquinaEquipamento.csv"     # idem (opcional)
    [ONEDRIVE_GRAPH]   tenant_id / client_id / client_secret   # opcional: só para links restritos à organização
    [SENHA_APP]    usuario = "senha inicial"
    [PERMISSOES]   usuario = ["*"]  ou  ["HOTEL", "CEP ZONA NORTE"]   # nomes iguais aos da coluna unidade
    [SENHAS_STORAGE] github_token / repo / path / branch               # opcional (senhas persistentes)
"""
import os
import io
import hmac
import hashlib
import secrets as _pysecrets
import re
import time
import json
import base64
import unicodedata
from html import escape as _esc
import requests
import numpy as np
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from groq import Groq
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans
from plotly.subplots import make_subplots


# ==========================================
# CONFIGURAÇÃO DA PÁGINA (STREAMLIT)
# ==========================================
st.set_page_config(
    page_title="Gerenciador de OS & Relatórios IA",
    page_icon="🛠️",
    layout="wide"
)

st.markdown("""
    <style>
    /* ---------- Tema escuro executivo ---------- */
    :root {
        --bg: #0B1220; --surface: #111A2E; --surface-2: #16213A;
        --border: #243049; --text: #E2E8F0; --text-2: #CBD5E1; --muted: #94A3B8;
        --accent: #60A5FA;
    }
    .stApp, [data-testid="stAppViewContainer"] { background: var(--bg); color: var(--text); }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stSidebar"] { background: #0E1628; border-right: 1px solid var(--border); }
    h1, h2, h3, h4, h5, h6 { color: #F1F5F9 !important; }
    p, li, label, [data-testid="stWidgetLabel"], [data-testid="stCaptionContainer"] { color: var(--text-2); }
    hr { border-color: var(--border) !important; }
    [data-baseweb="input"], [data-baseweb="input"] input, [data-baseweb="select"] > div,
    [data-baseweb="textarea"], textarea {
        background-color: var(--surface) !important; color: var(--text) !important; border-color: var(--border) !important;
    }
    [data-testid="stExpander"] { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; }
    [data-testid="stChatMessage"] { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; }

    /* ---------- Componentes que ficavam brancos ---------- */
    button p { color: inherit !important; }
    [data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"],
    [data-testid="stBaseButton-minimal"], .stDownloadButton button {
        background: var(--surface-2) !important; color: var(--text) !important; border: 1px solid var(--border) !important;
    }
    [data-testid="stBaseButton-secondary"]:hover, [data-testid="stBaseButton-secondaryFormSubmit"]:hover {
        border-color: var(--accent) !important; color: #fff !important;
    }
    [data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {
        background: #2563EB !important; color: #fff !important; border: 1px solid #3B82F6 !important;
    }
    /* ---------- Avisos: cor própria por tipo, destacada do fundo ---------- */
    [data-testid="stAlert"] { background: transparent !important; border: 0 !important; }
    [data-testid="stAlertContainer"] {
        background: #1E3A8A !important; border: 1px solid #60A5FA; border-left: 6px solid #60A5FA;
        border-radius: 10px; box-shadow: 0 4px 14px rgba(0,0,0,.45);
    }
    [data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {
        background: #14532D !important; border-color: #4ADE80;
    }
    [data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {
        background: #713F12 !important; border-color: #FACC15;
    }
    [data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {
        background: #7F1D1D !important; border-color: #F87171;
    }
    [data-testid="stAlert"] * { color: #FFFFFF !important; }

    /* ---------- Dicas (tooltips) e janelas de diálogo ---------- */
    [data-baseweb="tooltip"] > div, [data-testid="stTooltipContent"] { background: #25365C !important; }
    [data-baseweb="tooltip"] > div { border: 1px solid #60A5FA; border-radius: 8px; }
    [data-testid="stTooltipContent"], [data-testid="stTooltipContent"] * { color: #FFFFFF !important; }
    [data-testid="stDialog"] [role="dialog"] { background: #1B2A4A !important; border: 1px solid #60A5FA; }
    [data-testid="stDialog"] [role="dialog"] * { color: #F1F5F9; }
    [data-baseweb="select"] * { color: var(--text) !important; }
    [data-baseweb="popover"], [data-baseweb="popover"] > div, [data-baseweb="menu"], [data-baseweb="popover"] ul {
        background: var(--surface) !important;
    }
    [data-baseweb="popover"] li, [data-baseweb="popover"] li * { color: var(--text) !important; background: transparent !important; }
    [data-baseweb="popover"] li:hover, [data-baseweb="popover"] li[aria-selected="true"] { background: var(--surface-2) !important; }
    /* ---------- Botões de navegação (abas) ---------- */
    /* Barra de abas fixa no topo (não rola com a página) */
    [data-testid="stHeader"] { background: var(--bg) !important; }
    .st-key-nav_abas,
    [data-testid="stLayoutWrapper"]:has(> .st-key-nav_abas),
    [data-testid="stElementContainer"]:has(> .st-key-nav_abas) {
        position: sticky; top: 3.75rem; z-index: 999;
    }
    .st-key-nav_abas { background: var(--bg); padding: 8px 0 10px; border-bottom: 1px solid var(--border); }
    .st-key-nav_abas button { min-height: 3.6rem; border-radius: 12px; }
    .st-key-nav_abas button p, .st-key-nav_abas button span { font-size: 1.1rem !important; font-weight: 700 !important; }

    /* ---------- Setinha do menu lateral (abrir/fechar) ---------- */
    [data-testid="stSidebarCollapseButton"] button, [data-testid="stExpandSidebarButton"],
    [data-testid="stExpandSidebarButton"] button, [data-testid="stSidebarCollapsedControl"] button,
    [data-testid="collapsedControl"] button {
        background: var(--surface-2) !important; border: 1px solid var(--accent) !important;
        border-radius: 8px !important; color: #F1F5F9 !important; opacity: 1 !important;
    }
    [data-testid="stSidebarCollapseButton"] *, [data-testid="stExpandSidebarButton"] *,
    [data-testid="stSidebarCollapsedControl"] *, [data-testid="collapsedControl"] * {
        color: #F1F5F9 !important; fill: #F1F5F9 !important; opacity: 1 !important;
    }
    [data-testid="stSidebarCollapseButton"] button:hover, [data-testid="stExpandSidebarButton"]:hover,
    [data-testid="stSidebarCollapsedControl"] button:hover { background: var(--accent) !important; }
    [data-testid="stExpander"] summary svg { fill: #F1F5F9 !important; color: #F1F5F9 !important; }

    /* ---------- Tabelas em Markdown (respostas do chat e relatórios) ---------- */
    [data-testid="stMarkdownContainer"] table { border-collapse: collapse; background: var(--surface); }
    [data-testid="stMarkdownContainer"] th, [data-testid="stMarkdownContainer"] td {
        color: var(--text) !important; background: transparent !important;
        border: 1px solid #334155 !important; padding: 8px 12px !important;
    }
    [data-testid="stMarkdownContainer"] thead th {
        background: var(--surface-2) !important; color: #F1F5F9 !important; font-weight: 700;
    }
    [data-testid="stMarkdownContainer"] tbody tr:nth-child(even) td { background: rgba(255,255,255,.03) !important; }

    input::placeholder, textarea::placeholder { color: #7C8AA5 !important; }
    [data-testid="stFileUploaderDropzone"] { background: var(--surface) !important; border: 1px dashed var(--border) !important; }
    [data-testid="stFileUploaderDropzone"] * { color: var(--text-2) !important; }
    [data-testid="stForm"] { border-color: var(--border) !important; }
    [data-testid="stExpander"] summary, [data-testid="stExpander"] summary * { color: var(--text) !important; }
    code { background: var(--surface-2) !important; color: #BFDBFE !important; }

    /* ---------- Cabeçalho da página ---------- */
    .main-header { font-size: 2.2rem; color: #F1F5F9; font-weight: 700; margin-bottom: 0px; letter-spacing: -.01em; }
    .sub-header  { font-size: 1.1rem; color: var(--muted); margin-bottom: 20px; }

    /* ---------- Faixa executiva (hero) ---------- */
    .hero {
        background: linear-gradient(135deg, #0F2A5C 0%, #1D4ED8 100%);
        padding: 22px 28px; border-radius: 14px; color: #fff;
        display: flex; justify-content: space-between; align-items: center; gap: 16px;
        margin-bottom: 18px; border: 1px solid rgba(96,165,250,.35);
        box-shadow: 0 6px 22px rgba(0,0,0,.45);
    }
    .hero-title { font-size: 1.6rem; font-weight: 700; line-height: 1.2; }
    .hero-sub   { font-size: .95rem; opacity: .85; margin-top: 4px; }
    .hero-badge {
        background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.35);
        padding: 8px 16px; border-radius: 999px; font-weight: 600; white-space: nowrap;
    }

    /* ---------- Cards de KPI ---------- */
    .kpi-card {
        background: var(--surface); border: 1px solid var(--border); border-left: 5px solid var(--accent);
        border-radius: 12px; padding: 14px 16px; height: 100%; min-height: 112px; box-sizing: border-box;
        display: flex; flex-direction: column; justify-content: space-between; overflow: hidden;
        box-shadow: 0 2px 8px rgba(0,0,0,.35);
        transition: transform .15s ease, box-shadow .15s ease, border-color .15s ease;
    }
    .kpi-card:hover { transform: translateY(-2px); box-shadow: 0 8px 20px rgba(0,0,0,.5); background: var(--surface-2); }
    .kpi-title { font-size: .72rem; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); font-weight: 600; line-height: 1.25; }
    .kpi-value { font-size: clamp(1.25rem, 1.7vw, 1.65rem); font-weight: 700; margin: 6px 0 4px; line-height: 1.15; white-space: nowrap; }
    .kpi-sub   { font-size: .78rem; color: var(--muted); min-height: 1.1em; line-height: 1.3; }
    .kpi-delta { font-weight: 600; margin-left: 4px; }

    /* Grade simétrica: todas as linhas com o mesmo nº de cards, mesma largura e mesma altura */
    .kpi-wrap { container-type: inline-size; width: 100%; }
    .kpi-grid {
        display: grid; gap: 12px; margin-bottom: 6px;
        grid-template-columns: repeat(var(--cols, 4), minmax(0, 1fr));
        grid-auto-rows: 1fr;
    }
    @container (max-width: 980px) { .kpi-grid { grid-template-columns: repeat(var(--cols-sm, 2), minmax(0, 1fr)); } }
    @container (max-width: 520px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }

    /* ---------- Seções e títulos de gráficos ---------- */
    .section-title {
        font-size: 1.05rem; font-weight: 700; color: #F1F5F9;
        margin: 28px 0 6px; padding-bottom: 6px; border-bottom: 2px solid var(--border);
    }
    .chart-title { font-size: 1.25rem; font-weight: 700; color: var(--text); margin: 8px 0 0; }
    .chart-note  { font-size: .95rem; color: #7C8AA5; margin: 0 0 4px; }

    /* ---------- Destaques automáticos ---------- */
    .insights { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 10px; margin: 14px 0 4px; }
    .chip {
        background: rgba(96,165,250,.12); border: 1px solid rgba(96,165,250,.35); color: #BFDBFE;
        padding: 9px 14px; border-radius: 12px; font-size: .82rem; line-height: 1.35;
        display: flex; align-items: center; justify-content: center; text-align: center; min-height: 42px;
    }

    /* ---------- Barra lateral compacta ---------- */
    [data-testid="stSidebar"] > div:first-child { padding-top: 0.5rem; padding-bottom: 0.5rem; }
    /* nada na barra lateral pode "encolher" e sobrepor o item seguinte; se faltar altura, a barra rola */
    [data-testid="stSidebar"] [data-testid="stSidebarContent"],
    [data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { overflow-y: auto; }
    [data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *,
    [data-testid="stSidebar"] [data-testid="stElementContainer"],
    [data-testid="stSidebar"] [data-testid="stHeading"] { flex-shrink: 0 !important; }
    [data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: 0.2rem !important; }
    [data-testid="stSidebar"] hr { margin-top: 0.4rem !important; margin-bottom: 0.4rem !important; }

    /* ---------- Sidebar enxuta ---------- */
    [data-testid="stSidebar"] h1 { font-size: 1.25rem !important; margin: 0 0 .3rem !important; padding: 0 !important; }
    [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 {
        font-size: .95rem !important; font-weight: 700 !important; line-height: 1.5 !important;
        margin: 0 !important; padding: .55rem 0 .25rem !important; letter-spacing: .02em; color: #F1F5F9;
    }
    [data-testid="stSidebar"] label p { font-size: .8rem !important; color: var(--muted) !important; }
    [data-testid="stSidebar"] .stButton > button { padding: .25rem .6rem; border-radius: 8px; font-size: .85rem; min-height: 0; }
    [data-testid="stSidebar"] [data-testid="stExpander"] { border-radius: 8px; }
    [data-testid="stSidebar"] hr { opacity: .35; }

    footer { visibility: hidden; }

    /* ---------- Responsivo ---------- */
    @media (max-width: 768px) {
        .main-header { font-size: 1.5rem !important; }
        .sub-header  { font-size: 1rem !important; margin-bottom: 10px; }
        .hero { flex-direction: column; align-items: flex-start; }
        .hero-title { font-size: 1.25rem; }
        .kpi-value { font-size: 1.35rem; }
        h1 { font-size: 1.5rem !important; }
        h2 { font-size: 1.25rem !important; }
        h3 { font-size: 1.1rem !important; }
        [data-testid="stHorizontalBlock"] { flex-direction: column !important; }
        .stSelectbox, .stTextInput, .stFileUploader { width: 100% !important; }
        .stDataFrame { width: 100% !important; overflow-x: auto !important; }
    }
    </style>
""", unsafe_allow_html=True)
# ==========================================
# SISTEMA DE LOGIN MÚLTIPLO (CAIXA REDUZIDA)
# ==========================================
ARQ_SENHAS = "senhas_usuarios.json"   # fallback local (some quando o Streamlit Cloud reinicia/redeploya)
MIN_SENHA = 8


# --- Armazenamento persistente das senhas (somente hash) num repositório PRIVADO do GitHub ---
# Configure em .streamlit/secrets.toml (ou em Settings > Secrets no Streamlit Cloud):
#   [SENHAS_STORAGE]
#   github_token = "ghp_xxx"            # token com permissão Contents: Read and write
#   repo         = "usuario/app-senhas" # repositório PRIVADO, DIFERENTE do repo do app
#   path         = "senhas_usuarios.json"
#   branch       = "main"
def _cfg_remoto():
    try:
        if hasattr(st, "secrets") and "SENHAS_STORAGE" in st.secrets:
            cfg = dict(st.secrets["SENHAS_STORAGE"])
            if cfg.get("github_token") and cfg.get("repo"):
                return cfg
    except Exception:
        pass
    return None


def _gh_request(metodo, cfg, **kw):
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{cfg.get('path', ARQ_SENHAS)}"
    headers = {
        "Authorization": f"Bearer {cfg['github_token']}",
        "Accept": "application/vnd.github+json",
    }
    return requests.request(metodo, url, headers=headers, timeout=15, **kw)


def _gh_ler(cfg):
    """Retorna (dados, sha). Arquivo inexistente -> ({}, None). Qualquer outra falha levanta erro
    (nunca devolve {} em caso de falha, para não reabilitar as senhas iniciais por engano)."""
    r = _gh_request("GET", cfg, params={"ref": cfg.get("branch", "main")})
    if r.status_code == 404:
        return {}, None
    if r.status_code != 200:
        raise RuntimeError(f"GitHub respondeu {r.status_code} ao ler as senhas.")
    j = r.json()
    texto = base64.b64decode(j["content"]).decode("utf-8").strip()
    return (json.loads(texto) if texto else {}), j["sha"]


def _gh_gravar(cfg, dados):
    conteudo = base64.b64encode(
        json.dumps(dados, ensure_ascii=False, indent=2).encode("utf-8")
    ).decode("ascii")
    for tentativa in range(2):
        _, sha = _gh_ler(cfg)
        corpo = {
            "message": "Atualiza senhas de usuários",
            "content": conteudo,
            "branch": cfg.get("branch", "main"),
        }
        if sha:
            corpo["sha"] = sha
        r = _gh_request("PUT", cfg, json=corpo)
        if r.status_code in (200, 201):
            return
        if r.status_code in (409, 422) and tentativa == 0:
            continue  # alguém gravou ao mesmo tempo; relê o sha e tenta de novo
        raise RuntimeError(f"GitHub respondeu {r.status_code} ao gravar as senhas.")


def _hash_senha(senha, salt=None):
    salt = salt or _pysecrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()
    return {"salt": salt, "hash": h}


def _ler_senhas():
    cfg = _cfg_remoto()
    if cfg:
        return _gh_ler(cfg)[0]
    try:
        with open(ARQ_SENHAS, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _gravar_senhas(dados):
    cfg = _cfg_remoto()
    if cfg:
        _gh_gravar(cfg, dados)
        return
    tmp = ARQ_SENHAS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(tmp, ARQ_SENHAS)


def _senhas_iniciais():
    try:
        if hasattr(st, "secrets") and "SENHA_APP" in st.secrets:
            return dict(st.secrets["SENHA_APP"])
    except Exception:
        pass
    return {}


def _conferir_login(usuario, senha):
    """Retorna (ok, primeiro_acesso). Quem já definiu senha pessoal só entra com ela;
    a senha inicial do secrets vale apenas até a primeira troca."""
    salvas = _ler_senhas()
    if usuario in salvas:
        reg = salvas[usuario]
        calc = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(reg["salt"]), 200_000).hex()
        return hmac.compare_digest(calc, reg["hash"]), False
    iniciais = _senhas_iniciais()
    if usuario in iniciais:
        return hmac.compare_digest(str(senha), str(iniciais[usuario])), True
    return False, False


def _definir_nova_senha(usuario, nova, confirmacao):
    """Valida e grava a nova senha. Retorna mensagem de erro, ou None se deu certo."""
    if len(nova) < MIN_SENHA:
        return f"A senha deve ter pelo menos {MIN_SENHA} caracteres."
    if nova != confirmacao:
        return "A confirmação não confere com a nova senha."
    if hmac.compare_digest(nova, str(_senhas_iniciais().get(usuario, "\0"))):
        return "A nova senha não pode ser igual à senha inicial."
    try:
        dados = _ler_senhas()
        dados[usuario] = _hash_senha(nova)
        _gravar_senhas(dados)
    except Exception as e:
        return f"Não foi possível salvar a nova senha: {e}"
    return None


def verificar_autenticacao():
    if "autenticado" not in st.session_state:
        st.session_state.autenticado = False
        st.session_state.usuario_atual = ""
    if "precisa_trocar_senha" not in st.session_state:
        st.session_state.precisa_trocar_senha = False

    # --- Primeiro acesso: troca de senha obrigatória antes de liberar o painel ---
    if st.session_state.autenticado and st.session_state.precisa_trocar_senha:
        _, col_centro, _ = st.columns([1, 1.2, 1])
        with col_centro:
            st.markdown("## 🔑 Defina sua senha")
            st.info("Este é o seu primeiro acesso. Crie uma senha pessoal para continuar.")
            with st.form("form_troca_senha"):
                nova = st.text_input(f"Nova senha (mínimo {MIN_SENHA} caracteres)", type="password")
                conf = st.text_input("Confirme a nova senha", type="password")
                salvar = st.form_submit_button("Salvar e entrar", use_container_width=True)
                if salvar:
                    erro = _definir_nova_senha(st.session_state.usuario_atual, nova, conf)
                    if erro:
                        st.error(f"❌ {erro}")
                    else:
                        st.session_state.precisa_trocar_senha = False
                        st.rerun()
            if st.button("Cancelar e sair", key="cancelar_troca"):
                st.session_state.autenticado = False
                st.session_state.usuario_atual = ""
                st.session_state.precisa_trocar_senha = False
                st.rerun()
        return False

    if not st.session_state.autenticado:
        col_esq, col_centro, col_dir = st.columns([1, 1.2, 1])

        with col_centro:
            st.markdown("## 🔐 Autenticação")
            st.markdown("Insira suas credenciais para acessar o painel.")

            with st.form("form_login"):
                usuario_input = st.text_input("Usuário").strip()
                senha_input = st.text_input("Senha", type="password")
                submit = st.form_submit_button("Entrar", use_container_width=True)

                if submit:
                    try:
                        ok, primeiro_acesso = _conferir_login(usuario_input, senha_input)
                    except Exception as e:
                        st.error(f"❌ Não foi possível consultar as senhas salvas: {e}")
                        return False
                    if ok:
                        st.session_state.autenticado = True
                        st.session_state.usuario_atual = usuario_input
                        st.session_state.precisa_trocar_senha = primeiro_acesso
                        st.rerun()
                    else:
                        st.error("❌ Usuário ou senha incorretos.")
        return False
    return True


if not verificar_autenticacao():
    st.stop()

# ==========================================
# FONTE DE DADOS: OrdemServico.csv (BASE ÚNICA PARA TODAS AS UNIDADES)
# ==========================================
ARQUIVO_PADRAO = "OrdemServico.csv"
ARQUIVO_PADRAO_MO = "MaoDeObra.csv"
ARQUIVO_PADRAO_SS = "SolicitacaoServico.csv"
ARQUIVO_PADRAO_PREV = "OrdemServicoManutentoresPrevistos.csv"
ARQUIVO_PADRAO_MAQ = "OrdemServicoMaquinaEquipamento.csv"
CACHE_TTL = 1800

# --- 2ª base: MaoDeObra.csv (1 linha = 1 apontamento de um manutentor em uma OS) ---
COLUNAS_CSV_MO = {
    "ID_APONT": "id",
    "INICIO": "dataInicio",
    "TERMINO": "dataTermino",
    "MINUTOS": "minutosAlocados",
    "MANUTENTOR": "manutentor",
    "ID": "idOrdemServico",      # chave de ligação com OrdemServico[Column1.idOrdemServico]
}
PREFIXO_CSV_MO = "MaoDeObra[Column1."
COLUNAS_OBRIGATORIAS_MO = ["ID", "MANUTENTOR"]

# --- 3ª base: SolicitacaoServico.csv (1 linha = 1 solicitação de serviço; pode originar 1 OS) ---
COLUNAS_CSV_SS = {
    "ID_SS": "id",
    "CODIGO_SS": "codigo",
    "SINTOMA_SS": "sintoma",
    "PRIORIDADE_SS": "prioridade",
    "STATUS_SS": "status",
    "OBSERVACAO_SS": "observacao",
    "TIPO_MANUT_SS": "tipoManutencao",
    "LOCAL_SS": "maquina",
    "SOLICITANTE_SS": "solicitante",
    "ID": "idOrdemservico",      # chave de ligação com OrdemServico[Column1.idOrdemServico]
    "TIPO_FALHA_SS": "tipoFalha",
    "DATA_SS": "dataCadastro",
}
PREFIXO_CSV_SS = "SolicitacaoServico[Column1."
COLUNAS_OBRIGATORIAS_SS = ["ID"]
# colunas que a integração cria em cada OS (SS_QTD = 0 quando a OS não nasceu de uma solicitação)
COLUNAS_SS_NA_OS = ["SS_QTD", "SS_CODIGO", "SS_STATUS", "SS_DATA", "SS_SOLICITANTE", "SS_LOCAL", "SS_SINTOMA",
                    "SS_PRIORIDADE", "SS_TIPO_MANUTENCAO", "SS_TIPO_FALHA", "SS_OBSERVACAO",
                    "SS_DIAS_ATE_ABERTURA", "SS_DIAS_ATE_FINALIZACAO"]
COLUNAS_TEXTO_SS = ["SS_OBSERVACAO", "SS_LOCAL", "SS_SOLICITANTE"]   # entram na pesquisa textual e no chat
# Apontamento acima deste limite (em minutos) é tratado como esquecido aberto / erro de lançamento
# e NÃO entra no total de horas (na base atual: 35 apontamentos inflavam o total em ~60%).
LIMITE_MIN_APONTAMENTO = 720   # 12 horas seguidas
VISAO_GERAL = "VISÃO GERAL"

# nome interno do app  ->  nome da coluna no CSV (sem o prefixo OrdemServico[Column1. ... ])
COLUNAS_CSV = {
    "ID": "idOrdemServico",
    "CÓDIGO": "codigoOrdemServio",
    "STATUS": "status",
    "TIPO DE MANUTENÇÃO": "tipoManutencao",
    "SOLICITANTE": "solicitante",
    "ABERTO EM": "dataAbertura",
    "EXEC. PREVISTA": "dataExecucaoPrevista",
    "UNIDADE": "unidade",
    "PRIORIDADE": "prioridade",
    "TIPO DE FALHA": "tipoFalha",
    "FINALIZAÇÃO": "dataFinalizacao",
    "SINTOMA": "sintoma",
    "CAUSA DO DEFEITO": "causaDefeito",
    "SOLUÇÃO DO DEFEITO": "solucaoDefeito",
    "OBSERVAÇÃO ABERTURA": "observacaoAbertura",
    "PLANO DE MANUTENÇÃO": "nomePlanoManutencao",
    "CANCELADO EM": "dataCancelamento",
}
PREFIXO_CSV = "OrdemServico[Column1."
COLUNAS_OBRIGATORIAS = ["STATUS", "ABERTO EM", "UNIDADE", "TIPO DE MANUTENÇÃO"]
COLUNAS_DATA = ["ABERTO EM", "EXEC. PREVISTA", "FINALIZAÇÃO", "CANCELADO EM"]
COLUNAS_TEXTO = ["STATUS", "TIPO DE MANUTENÇÃO", "SOLICITANTE", "UNIDADE", "PRIORIDADE", "TIPO DE FALHA",
                 "SINTOMA", "CAUSA DO DEFEITO", "SOLUÇÃO DO DEFEITO", "OBSERVAÇÃO ABERTURA",
                 "PLANO DE MANUTENÇÃO"]

# ---------- AGRUPAMENTO DAS OS POR UNIDADE (pelo NOME FINAL) ----------
# No CSV, a coluna unidade traz "setor + unidade" (ex.: "HOTEL 1º ANDAR HOTEL BARREIRA ROXA",
# "TERREO ESCOLA TÉCNICA", "TÉRREO CEP ALECRIM"). A unidade de verdade é o NOME FINAL do texto:
# o app compara o final do nome com a lista abaixo (a mais longa primeiro) e agrupa tudo na unidade.
# O texto original continua disponível na coluna "LOCAL / SETOR".
# Para criar uma nova unidade agrupável, basta incluir o nome final aqui.
UNIDADES_FINAIS = [
    "ESCOLA TÉCNICA MOSSORÓ",
    "HOTEL BARREIRA ROXA",
    "ESCOLA BARREIRA ROXA",
    "ESCOLA TÉCNICA",
    "CEP ZONA NORTE",
    "CEP ZONA SUL",
    "CEP ALECRIM",
    "CEP ASSÚ",
    "CEP CAICÓ",
]

# Nomes que não terminam com o nome da unidade (exceções manuais): "nome no CSV" -> "unidade"
UNIDADE_ALIAS = {
    "HOTEL ESCOLA - SENAC - BARREIRA ROXA": "HOTEL BARREIRA ROXA",
    "ÁREA INTERNA JARDIM": "HOTEL BARREIRA ROXA",   # OS abertas por "ALISON HOTEL" (plano de quadros elétricos)
}

# Colunas de custo são OPCIONAIS (o CSV atual não as possui). Se existirem, os gráficos de custo aparecem.
ALIAS_EXTRAS = {
    "codigoordemservico": "CÓDIGO",
    "custocommateriais": "CUSTO COM MATERIAIS", "customateriais": "CUSTO COM MATERIAIS",
    "maodeobraexterna": "MÃO DE OBRA EXTERNA", "customaodeobraexterna": "MÃO DE OBRA EXTERNA",
    "customaoobraexterna": "MÃO DE OBRA EXTERNA",
}

def _norm(txt) -> str:
    """minúsculas e sem acentos (para 'manutenção' casar com 'manutencao')."""
    t = unicodedata.normalize("NFKD", str(txt))
    return "".join(ch for ch in t if not unicodedata.combining(ch)).lower().strip()

def agrupar_unidade(nome):
    """'HOTEL 1º ANDAR HOTEL BARREIRA ROXA' -> 'HOTEL BARREIRA ROXA' (agrupa pelo nome final da unidade).
    Sem correspondência, devolve o próprio nome (ex.: 'CARRETA DE INFORMATICA')."""
    if not isinstance(nome, str):
        return nome
    n = " ".join(nome.split())
    if n in UNIDADE_ALIAS:
        return UNIDADE_ALIAS[n]
    chave = " ".join(_norm(n).split())
    for u in sorted(UNIDADES_FINAIS, key=len, reverse=True):
        if chave.endswith(" ".join(_norm(u).split())):
            return u
    m = re.search(r"\bCEP\s+\S.*$", n.upper())      # qualquer outra "CEP <nome>" nova
    return m.group(0).strip() if m else n


def formatar_moeda_br(valor):
    try:
        val_str = f"{float(valor):,.2f}"
        val_str = val_str.replace(",", "X").replace(".", ",").replace("X", ".")
        return f"R$ {val_str}"
    except Exception:
        return "R$ 0,00"

def limpar_coluna_monetaria(serie):
    if serie is None:
        return pd.Series([0.0])

    if serie.dtype in ['float64', 'int64']:
        return serie.fillna(0.0)

    def converter_valor(val):
        if pd.isna(val):
            return 0.0
        val_str = str(val).strip()
        val_limpo = re.sub(r'[^\d,.-]', '', val_str)
        if not val_limpo or val_limpo in ['-', '.', ',']:
            return 0.0

        try:
            if '.' in val_limpo and ',' in val_limpo:
                val_limpo = val_limpo.replace('.', '').replace(',', '.')
            elif ',' in val_limpo:
                val_limpo = val_limpo.replace(',', '.')
            return float(val_limpo)
        except Exception:
            return 0.0

    return serie.apply(converter_valor).astype(float).fillna(0.0)



def _chave(txt) -> str:
    return re.sub(r"[^a-z0-9]", "", _norm(txt))


MAPA_COLUNAS = {}
for _canon, _orig in COLUNAS_CSV.items():
    MAPA_COLUNAS[_chave(_orig)] = _canon
    MAPA_COLUNAS[_chave(_canon)] = _canon
MAPA_COLUNAS.update(ALIAS_EXTRAS)


def _nome_coluna_csv(c) -> str:
    """'OrdemServico[Column1.status]' -> 'status' (também aceita nomes simples)."""
    c = str(c).strip().lstrip("\ufeff")
    m = re.search(r"\[(?:[^\].]*\.)?([^\]]+)\]\s*$", c)
    return m.group(1).strip() if m else c


def grupo_status(s):
    s = _norm(s)
    if any(t in s for t in ["conclu", "fechad", "encerrad", "finaliz"]):
        return "Concluídas"
    if "cancel" in s:
        return "Canceladas"
    if any(t in s for t in ["program", "planejad"]):
        return "Programadas"
    return "Pendentes / Abertas"   # PENDENTE, EM_ESPERA, EM_EXECUCAO ...


def _limpar_texto(serie):
    s = serie.astype(str).str.strip()
    return s.where(~s.str.upper().isin(["", "N/A", "NAN", "NONE", "NAT", "NULL"]))


def _parse_data(serie):
    """Datas do CSV vêm em ISO (2026-01-21T16:11:39 ou com milissegundos); cai para dd/mm/aaaa se preciso."""
    if pd.api.types.is_datetime64_any_dtype(serie):
        return serie
    s = _limpar_texto(serie)
    r = pd.to_datetime(s, errors="coerce", format="ISO8601")
    falta = r.isna() & s.notna()
    if falta.any():
        r2 = pd.to_datetime(s[falta], errors="coerce", dayfirst=True, format="mixed")
        r = r.where(~falta, r2)
    return r


def _decodificar(conteudo: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return conteudo.decode(enc)
        except UnicodeDecodeError:
            continue
    return conteudo.decode("latin-1", errors="replace")


def ler_arquivo_os(conteudo: bytes, nome: str = "") -> pd.DataFrame:
    """Lê CSV (vírgula, ponto e vírgula ou tab) ou Excel, tudo como texto (a tipagem é feita depois)."""
    if nome.lower().endswith((".xlsx", ".xls")) or conteudo[:2] == b"PK":
        return pd.read_excel(io.BytesIO(conteudo))
    texto = _decodificar(conteudo)
    primeira = texto.split("\n", 1)[0]
    sep = max([",", ";", "\t"], key=primeira.count)
    return pd.read_csv(io.StringIO(texto), sep=sep, dtype=str)


def caminho_local_existente(nome_arquivo=ARQUIVO_PADRAO):
    pastas = []
    try:
        pastas.append(os.path.dirname(os.path.abspath(__file__)))
    except NameError:
        pass
    pastas.append(os.getcwd())
    for p in pastas:
        c = os.path.join(p, nome_arquivo)
        if os.path.exists(c):
            return c
    return None


# ---------- Download de arquivos compartilhados (OneDrive / SharePoint) ----------
_UA = {"User-Agent": "Mozilla/5.0"}
_HOSTS_MS = ("1drv.ms", "onedrive.live.com", "sharepoint.com", "sharepoint.us")


def _eh_html(conteudo: bytes) -> bool:
    """Link sem permissão devolve a página de login/visualização (HTML) em vez do arquivo."""
    return conteudo.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] == b"<"


def _codificar_share(url: str) -> str:
    """Formato 'u!<base64url>' exigido pelas APIs de shares do OneDrive/Graph."""
    return "u!" + base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii").rstrip("=")


def _token_graph():
    """Token de aplicativo do Azure AD (opcional) — só para links restritos à organização."""
    try:
        cfg = dict(st.secrets["ONEDRIVE_GRAPH"]) if hasattr(st, "secrets") and "ONEDRIVE_GRAPH" in st.secrets else None
    except Exception:
        cfg = None
    if not cfg or not all(cfg.get(k) for k in ("tenant_id", "client_id", "client_secret")):
        return None
    r = requests.post(
        f"https://login.microsoftonline.com/{cfg['tenant_id']}/oauth2/v2.0/token",
        data={"grant_type": "client_credentials", "client_id": cfg["client_id"],
              "client_secret": cfg["client_secret"], "scope": "https://graph.microsoft.com/.default"},
        timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def baixar_arquivo_compartilhado(url: str):
    """Baixa o arquivo de um link de compartilhamento. Retorna (bytes, erro).
    Tenta, em ordem: download direto (?download=1), API de shares e, se houver credenciais
    em [ONEDRIVE_GRAPH], a Microsoft Graph API (links restritos à organização)."""
    url = url.strip()
    host = re.sub(r"^https?://", "", url).split("/")[0].lower()
    eh_ms = any(host == h or host.endswith("." + h) for h in _HOSTS_MS)
    if not eh_ms:
        candidatos = [(url, {})]
    else:
        enc = _codificar_share(url)
        direto = url if "download=1" in url else url + ("&" if "?" in url else "?") + "download=1"
        api_pessoal = f"https://api.onedrive.com/v1.0/shares/{enc}/root/content"
        api_sharepoint = f"https://{host}/_api/v2.0/shares/{enc}/driveitem/content"
        if host in ("1drv.ms", "onedrive.live.com"):
            candidatos = [(api_pessoal, {}), (direto, {})]
        else:
            candidatos = [(direto, {}), (api_sharepoint, {})]
        try:
            token = _token_graph()
        except Exception:
            token = None
        if token:
            candidatos.append((f"https://graph.microsoft.com/v1.0/shares/{enc}/driveItem/content",
                               {"Authorization": f"Bearer {token}"}))
    erros = []
    for link, extra in candidatos:
        try:
            r = requests.get(link, headers={**_UA, **extra}, timeout=90, allow_redirects=True)
        except Exception as e:
            erros.append(type(e).__name__)
            continue
        if r.status_code != 200:
            erros.append(f"HTTP {r.status_code}")
            continue
        if _eh_html(r.content):
            erros.append("o link devolveu uma página de login/visualização (sem permissão de download)")
            continue
        return r.content, None
    return None, "; ".join(dict.fromkeys(erros)) or "sem resposta"


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def _geracao_sync():
    """Marca única compartilhada pelas 5 bases: entra na chave do cache de TODAS, então elas expiram e são
    baixadas de novo JUNTAS (antes cada base tinha o seu próprio relógio de 30 min e podiam ficar defasadas)."""
    return time.time()


# --- Cópia local das bases: evita baixar do SharePoint a cada abertura do app ---
PASTA_CACHE = ".cache_bases"
VALIDADE_CACHE = 4 * 60 * 60   # segundos; depois disso a base é baixada de novo


def _arquivo_cache(rotulo, url):
    return os.path.join(PASTA_CACHE, f"{rotulo}_{hashlib.sha256(url.encode()).hexdigest()[:16]}.pkl")


def _baixar_com_copia(rotulo, url):
    """Usa a cópia salva se ainda for válida; senão baixa. Se o download falhar, usa a última cópia."""
    arq = _arquivo_cache(rotulo, url)
    salvo, quando = None, None
    try:
        salvo = pd.read_pickle(arq)
        mtime = os.path.getmtime(arq)
        quando = salvo.attrs.get("baixado_em")
        if time.time() - mtime < VALIDADE_CACHE:
            return salvo, "cópia salva no app", quando
    except Exception:
        pass
    conteudo, erro = baixar_arquivo_compartilhado(url)
    if erro:
        if salvo is not None:
            return salvo, "cópia salva no app (SharePoint indisponível)", quando
        raise RuntimeError(f"Não foi possível baixar a base {rotulo} do link compartilhado ({erro}).")
    df = ler_arquivo_os(conteudo, url.split("?")[0])
    df.attrs["baixado_em"] = agora = pd.Timestamp.now()
    try:
        os.makedirs(PASTA_CACHE, exist_ok=True)
        df.to_pickle(arq + ".tmp")
        os.replace(arq + ".tmp", arq)
    except OSError:
        pass   # sem permissão de escrita: segue só com o cache em memória
    return df, "OneDrive/SharePoint (link compartilhado)", agora


@st.cache_resource(ttl=CACHE_TTL, max_entries=20, show_spinner="Carregando as bases (OS e mão de obra)...")
def _carregar_base_cache(rotulo, url, arquivo_bytes, nome_arquivo, caminho_local, mtime, sync=0):
    """Lê UMA das bases (rotulo = 'OS' ou 'MO'). Erros são levantados (assim NÃO ficam em cache por 30 min).
    Retorna (df_bruto, origem, carregado_em); df_bruto=None quando nenhuma fonte foi configurada."""
    agora = pd.Timestamp.now()
    if arquivo_bytes is not None:
        return ler_arquivo_os(arquivo_bytes, nome_arquivo), f"arquivo enviado ({nome_arquivo})", agora
    if url:
        return _baixar_com_copia(rotulo, url)
    if caminho_local:
        with open(caminho_local, "rb") as f:
            return ler_arquivo_os(f.read(), caminho_local), f"arquivo local ({os.path.basename(caminho_local)})", agora
    return None, "", agora


def carregar_base(rotulo, url, arquivo_bytes, nome_arquivo, caminho_local, mtime, sync=0):
    """Retorna (df_bruto, origem, erro, carregado_em)."""
    try:
        df, origem, quando = _carregar_base_cache(rotulo, url, arquivo_bytes, nome_arquivo, caminho_local, mtime, sync)
        return df, origem, None, quando
    except Exception as e:
        return None, "", str(e), None


def _limpar_bases():
    try:
        for nome in os.listdir(PASTA_CACHE):
            os.utime(os.path.join(PASTA_CACHE, nome), (0, 0))
    except OSError:
        pass
    _carregar_base_cache.clear()
    _geracao_sync.clear()   # nova geração: todas as bases são relidas juntas


carregar_base.clear = _limpar_bases   # mantém os botões "Recarregar" funcionando


def padronizar_base(df_bruto: pd.DataFrame) -> pd.DataFrame:
    """Renomeia as colunas OrdemServico[Column1.xxx] para os nomes internos e converte os tipos."""
    d = df_bruto.copy()
    ren, usados = {}, set()
    for c in d.columns:
        base = _nome_coluna_csv(c)
        canon = MAPA_COLUNAS.get(_chave(base))
        if canon and canon not in usados:
            ren[c] = canon
            usados.add(canon)
        else:
            ren[c] = base.upper()
    d = d.rename(columns=ren)

    faltando = [c for c in COLUNAS_OBRIGATORIAS if c not in d.columns]
    if faltando:
        esperado = ", ".join(f"{PREFIXO_CSV}{COLUNAS_CSV[c]}]" for c in faltando)
        raise ValueError(f"colunas obrigatórias ausentes: {esperado}. Colunas encontradas: {list(df_bruto.columns)}")

    for c in COLUNAS_CSV:
        if c not in d.columns:
            d[c] = pd.NaT if c in COLUNAS_DATA else np.nan

    for c in COLUNAS_TEXTO:
        d[c] = _limpar_texto(d[c])
    for c in ["STATUS", "TIPO DE MANUTENÇÃO", "UNIDADE", "PRIORIDADE"]:
        d[c] = d[c].str.upper()
    d["UNIDADE"] = d["UNIDADE"].str.replace(r"\s+", " ", regex=True).str.strip()   # "CEP  ZONA NORTE" = "CEP ZONA NORTE"
    d["LOCAL / SETOR"] = d["UNIDADE"]                       # texto original (ex.: "HOTEL 1º ANDAR HOTEL BARREIRA ROXA")
    d["UNIDADE"] = d["UNIDADE"].map(agrupar_unidade)         # unidade pelo nome final (ex.: "HOTEL BARREIRA ROXA")
    d["UNIDADE"] = d["UNIDADE"].fillna("SEM UNIDADE")
    d["STATUS"] = d["STATUS"].fillna("NÃO INFORMADO")
    d["TIPO DE MANUTENÇÃO"] = d["TIPO DE MANUTENÇÃO"].fillna("NÃO INFORMADO")

    for c in COLUNAS_DATA:
        d[c] = _parse_data(d[c])
    for c in ["ID", "CÓDIGO"]:
        d[c] = pd.to_numeric(d[c], errors="coerce").astype("Int64")

    # Chave de ligação: 1 número de OS = 1 linha. Repetições do mesmo número receberiam DE NOVO a mão de obra,
    # solicitação, previstos e equipamento agregados por esse número (horas e contagens dobrados).
    com_id = d["ID"].notna()
    d = (pd.concat([d[com_id].drop_duplicates(subset=["ID"], keep="first"), d[~com_id]])
         .sort_index().reset_index(drop=True))

    d["CUSTO_MAT"] = (limpar_coluna_monetaria(d["CUSTO COM MATERIAIS"]).values
                      if "CUSTO COM MATERIAIS" in d.columns else 0.0)
    d["CUSTO_MOE"] = (limpar_coluna_monetaria(d["MÃO DE OBRA EXTERNA"]).values
                      if "MÃO DE OBRA EXTERNA" in d.columns else 0.0)
    d["CUSTO_TOT"] = d["CUSTO_MAT"] + d["CUSTO_MOE"]
    return d


# ==========================================
# MÃO DE OBRA (2ª base) E LIGAÇÃO COM AS OS
# ==========================================
def padronizar_mao_de_obra(df_bruto: pd.DataFrame) -> pd.DataFrame:
    """MaoDeObra[Column1.xxx] -> colunas internas. 1 linha = 1 apontamento de um manutentor em uma OS."""
    d = df_bruto.copy()
    mapa = {_chave(v): k for k, v in COLUNAS_CSV_MO.items()}
    d = d.rename(columns={c: mapa.get(_chave(_nome_coluna_csv(c)), _nome_coluna_csv(c).upper()) for c in d.columns})

    faltando = [c for c in COLUNAS_OBRIGATORIAS_MO if c not in d.columns]
    if faltando:
        esperado = ", ".join(f"{PREFIXO_CSV_MO}{COLUNAS_CSV_MO[c]}]" for c in faltando)
        raise ValueError(f"colunas obrigatórias ausentes na base de mão de obra: {esperado}. "
                         f"Colunas encontradas: {list(df_bruto.columns)}")
    for c in COLUNAS_CSV_MO:
        if c not in d.columns:
            d[c] = np.nan

    d["MANUTENTOR"] = (_limpar_texto(d["MANUTENTOR"]).str.upper().str.replace(r"\s+", " ", regex=True)
                       .str.strip().fillna("NÃO INFORMADO"))
    d["INICIO"] = _parse_data(d["INICIO"])
    d["TERMINO"] = _parse_data(d["TERMINO"])
    d["ID"] = pd.to_numeric(d["ID"], errors="coerce").astype("Int64")
    d["ID_APONT"] = pd.to_numeric(d["ID_APONT"], errors="coerce").astype("Int64")
    d["MINUTOS"] = pd.to_numeric(d["MINUTOS"], errors="coerce")
    # sem minutos mas com início e término: calcula a duração
    calc = ((d["TERMINO"] - d["INICIO"]).dt.total_seconds() / 60).round()
    d["MINUTOS"] = d["MINUTOS"].fillna(calc)

    d = d.dropna(subset=["ID"])
    d = d.drop_duplicates(subset=["ID", "MANUTENTOR", "INICIO", "TERMINO"], keep="first")   # duplicados exatos

    d["AP_EM_ANDAMENTO"] = d["MINUTOS"].isna()                      # sem término: ainda aberto
    d["AP_ANOMALO"] = d["MINUTOS"] > LIMITE_MIN_APONTAMENTO          # esquecido aberto / erro de lançamento
    d["MINUTOS_VALIDOS"] = d["MINUTOS"].where(~d["AP_ANOMALO"]).fillna(0).clip(lower=0)
    d["HORAS"] = d["MINUTOS_VALIDOS"] / 60
    d["MES_REF"] = d["INICIO"].dt.to_period("M").dt.to_timestamp()
    return d.reset_index(drop=True)


COLS_OS_NO_APONT = ["ID", "CÓDIGO", "UNIDADE", "STATUS", "STATUS_GRUPO", "TIPO DE MANUTENÇÃO", "PRIORIDADE",
                    "CATEGORIA_NLP", "TIPO DE FALHA", "PLANO DE MANUTENÇÃO", "ABERTO EM", "FINALIZAÇÃO"]


def integrar_mao_de_obra(os_df: pd.DataFrame, ap: pd.DataFrame):
    """Liga as duas bases pela chave ID (= idOrdemServico). Retorna (os_df, apontamentos_enriquecidos).
    • os_df : as OS + colunas MO_* (apontamentos AGREGADOS por OS → continua 1 linha por OS, nada se duplica)
    • ap_enr: cada apontamento + atributos da OS (unidade, categoria, tipo...) → análises por manutentor"""
    g = ap.groupby("ID")
    gn = ap[ap["MANUTENTOR"] != "NÃO INFORMADO"].groupby("ID")["MANUTENTOR"]   # apontamento sem nome conta horas, mas não é "um manutentor"
    agg = pd.DataFrame({
        "MO_MINUTOS": g["MINUTOS_VALIDOS"].sum(),
        "MO_APONTAMENTOS": g.size(),
        "MO_QTD_MANUTENTORES": gn.nunique(),
        "MO_MANUTENTORES": gn.agg(lambda s: "; ".join(sorted(s.unique()))),
        "MO_PRIMEIRO_INICIO": g["INICIO"].min(),
        "MO_ULTIMO_TERMINO": g["TERMINO"].max(),
    }).reset_index()

    d = os_df.merge(agg, on="ID", how="left")
    d["MO_MINUTOS"] = d["MO_MINUTOS"].fillna(0.0)
    d["MO_HORAS"] = d["MO_MINUTOS"] / 60   # valor exato; arredonda-se só na exibição
    d["MO_APONTAMENTOS"] = d["MO_APONTAMENTOS"].fillna(0).astype(int)
    d["MO_QTD_MANUTENTORES"] = d["MO_QTD_MANUTENTORES"].fillna(0).astype(int)

    os_unico = os_df.dropna(subset=["ID"]).drop_duplicates("ID")[[c for c in COLS_OS_NO_APONT if c in os_df.columns]]
    e = ap.merge(os_unico, on="ID", how="left", indicator=True)
    e["VINCULADA"] = e["_merge"] == "both"
    e = e.drop(columns="_merge")
    e["UNIDADE"] = e["UNIDADE"].fillna("SEM OS VINCULADA")
    return d, e


def padronizar_solicitacao(df_bruto: pd.DataFrame) -> pd.DataFrame:
    """SolicitacaoServico[Column1.xxx] -> colunas internas. 1 linha = 1 solicitação de serviço."""
    d = df_bruto.copy()
    mapa = {_chave(v): k for k, v in COLUNAS_CSV_SS.items()}
    d = d.rename(columns={c: mapa.get(_chave(_nome_coluna_csv(c)), _nome_coluna_csv(c).upper()) for c in d.columns})

    faltando = [c for c in COLUNAS_OBRIGATORIAS_SS if c not in d.columns]
    if faltando:
        esperado = ", ".join(f"{PREFIXO_CSV_SS}{COLUNAS_CSV_SS[c]}]" for c in faltando)
        raise ValueError(f"colunas obrigatórias ausentes na base de solicitações: {esperado}. "
                         f"Colunas encontradas: {list(df_bruto.columns)}")
    for c in COLUNAS_CSV_SS:
        if c not in d.columns:
            d[c] = np.nan

    for c in ["OBSERVACAO_SS", "LOCAL_SS", "SOLICITANTE_SS"]:
        d[c] = _limpar_texto(d[c])
    for c in ["STATUS_SS", "PRIORIDADE_SS", "TIPO_MANUT_SS", "SINTOMA_SS", "TIPO_FALHA_SS"]:
        d[c] = _limpar_texto(d[c]).str.upper()
    d["DATA_SS"] = _parse_data(d["DATA_SS"])
    for c in ["ID", "ID_SS", "CODIGO_SS"]:
        d[c] = pd.to_numeric(d[c], errors="coerce").astype("Int64")

    # duplicados exatos (mesmo id de solicitação)
    tem_id = d["ID_SS"].notna()
    d = pd.concat([d[tem_id].drop_duplicates(subset=["ID_SS"], keep="first"), d[~tem_id]]).sort_index()
    return d[list(COLUNAS_CSV_SS)].reset_index(drop=True)


def _colunas_ss_vazias(d: pd.DataFrame) -> pd.DataFrame:
    """OS sem base de solicitações: cria as colunas SS_* vazias (o resto do app não precisa tratar a ausência)."""
    d["SS_QTD"] = 0
    for c in ["SS_CODIGO", "SS_STATUS", "SS_SOLICITANTE", "SS_LOCAL", "SS_SINTOMA", "SS_PRIORIDADE",
              "SS_TIPO_MANUTENCAO", "SS_TIPO_FALHA", "SS_OBSERVACAO"]:
        d[c] = None
    d["SS_DATA"] = pd.NaT
    d["SS_DIAS_ATE_ABERTURA"] = np.nan
    d["SS_DIAS_ATE_FINALIZACAO"] = np.nan
    return d


def integrar_solicitacoes(os_df: pd.DataFrame, ss: pd.DataFrame):
    """Liga as solicitações às OS pela chave ID (= idOrdemServico). Retorna (os_df, ss_enriquecidas).
    • os_df : as OS + colunas SS_* (solicitações AGREGADAS por OS → continua 1 linha por OS, nada se duplica)
    • ss_enr: cada solicitação + atributos da OS (unidade, status, categoria...) → análises a partir da solicitação"""
    vinc = ss.dropna(subset=["ID"]).sort_values(["ID", "DATA_SS"])
    g = vinc.groupby("ID")
    agg = pd.DataFrame({
        "SS_QTD": g.size(),
        "SS_CODIGO": g["CODIGO_SS"].agg(lambda s: "; ".join(s.dropna().astype(str).unique()) or None),
        "SS_STATUS": g["STATUS_SS"].last(),
        "SS_DATA": g["DATA_SS"].min(),
        "SS_SOLICITANTE": g["SOLICITANTE_SS"].first(),
        "SS_LOCAL": g["LOCAL_SS"].first(),
        "SS_SINTOMA": g["SINTOMA_SS"].first(),
        "SS_PRIORIDADE": g["PRIORIDADE_SS"].first(),
        "SS_TIPO_MANUTENCAO": g["TIPO_MANUT_SS"].first(),
        "SS_TIPO_FALHA": g["TIPO_FALHA_SS"].first(),
        "SS_OBSERVACAO": g["OBSERVACAO_SS"].first(),
    }).reset_index()

    d = os_df.merge(agg, on="ID", how="left")
    d["SS_QTD"] = d["SS_QTD"].fillna(0).astype(int)
    # prazos a partir da solicitação (só valores >= 0)
    ate_ab = (d["ABERTO EM"] - d["SS_DATA"]).dt.total_seconds() / 86400
    d["SS_DIAS_ATE_ABERTURA"] = ate_ab.where(ate_ab >= 0)
    ate_fim = (d["FINALIZAÇÃO"] - d["SS_DATA"]).dt.total_seconds() / 86400
    d["SS_DIAS_ATE_FINALIZACAO"] = ate_fim.where(ate_fim >= 0)

    os_unico = os_df.dropna(subset=["ID"]).drop_duplicates("ID")[[c for c in COLS_OS_NO_APONT if c in os_df.columns]]
    e = ss.merge(os_unico, on="ID", how="left", indicator=True)
    e["VINCULADA"] = (e["_merge"] == "both") & e["ID"].notna()
    e = e.drop(columns="_merge")
    e["UNIDADE"] = e["UNIDADE"].where(e["VINCULADA"]).fillna("SEM OS VINCULADA")
    return d, e


# ==========================================
# MANUTENTORES PREVISTOS (4ª base) E MÁQUINAS/EQUIPAMENTOS (5ª base)
# ==========================================
def _padronizar_par(df_bruto, coluna_csv, destino, rotulo):
    """Bases de 2 colunas (idOrdemServico + valor), sem linhas vazias ou repetidas."""
    mapa = {_chave("idOrdemServico"): "ID", _chave(coluna_csv): destino}
    d = df_bruto.rename(columns={c: mapa.get(_chave(_nome_coluna_csv(c)), c) for c in df_bruto.columns})
    if "ID" not in d.columns or destino not in d.columns:
        raise ValueError(f"colunas ausentes na base de {rotulo}: idOrdemServico e {coluna_csv}")
    d = d[["ID", destino]].copy()
    d["ID"] = pd.to_numeric(d["ID"], errors="coerce").astype("Int64")
    if destino == "ID_MAQUINA":
        num = pd.to_numeric(d[destino], errors="coerce").astype("Int64")
        d[destino] = num.astype(str).where(num.notna())
    else:
        d[destino] = _limpar_texto(d[destino]).str.upper().str.replace(r"\s+", " ", regex=True).str.strip()
    return d.dropna().drop_duplicates().reset_index(drop=True)


def _mapa_nomes(*series):
    """Nome de manutentor escrito de formas diferentes (JOSÉ / JOSE) nas bases de mão de obra e de previstos
    vira UMA grafia só (a acentuada; empate: a mais frequente). Chave = nome sem acento."""
    cont = {}
    for s in series:
        if s is None:
            continue
        for n, q in s.dropna().astype(str).value_counts().items():
            c = cont.setdefault(_norm(n), {})
            c[n] = c.get(n, 0) + int(q)
    return {k: max(v, key=lambda n: (n.upper() != _norm(n).upper(), v[n], n)) for k, v in cont.items()}


def _juntar(s):
    return "; ".join(sorted(set(s.dropna().astype(str)))) or None


def integrar_previstos(d, prev):
    """Cria PREV_* e compara quem estava previsto com quem apontou horas."""
    d["PREV_MANUTENTORES"] = d["ID"].map(prev.groupby("ID")["MANUTENTOR_PREVISTO"].agg(_juntar))
    d["PREV_QTD"] = d["ID"].map(prev.groupby("ID").size()).fillna(0).astype(int)

    def situacao(previstos, executores, tem_mo):
        p = set(previstos.split("; ")) if isinstance(previstos, str) else set()
        e = set(executores.split("; ")) if isinstance(executores, str) else set()
        e.discard("NÃO INFORMADO")
        if not p:
            return "Sem previsão"
        if not tem_mo:
            return None
        if not e:
            return "Sem apontamento"
        p_n, e_n = {_norm(x) for x in p}, {_norm(x) for x in e}
        if p_n == e_n:
            return "Conforme previsto"
        if p_n < e_n:
            return "Previstos + apoio extra"
        if p_n & e_n:
            return "Parte dos previstos"
        return "Somente não previstos"

    tem_mo = bool((d["MO_APONTAMENTOS"] > 0).any())
    d["PREV_SITUACAO"] = [situacao(p, e, tem_mo) for p, e in zip(d["PREV_MANUTENTORES"], d["MO_MANUTENTORES"])]
    return d


def integrar_maquinas(d, maq):
    """Cria MAQ_* (agregadas por OS, sem duplicar linhas): nome deduzido, histórico e recorrência."""
    base = d.drop_duplicates("ID")[["ID", "SS_LOCAL", "STATUS_GRUPO", "TIPO DE MANUTENÇÃO", "ABERTO EM"]]
    m = maq.merge(base, on="ID", how="inner")
    if m.empty:
        raise ValueError("nenhum idOrdemServico da base de equipamentos existe na base de OS")

    # Nome: só OS com UM equipamento; vale o local da SS que for maioria (>= 60%) para aquele ID
    unicas = m[m.groupby("ID")["ID_MAQUINA"].transform("size") == 1].dropna(subset=["SS_LOCAL"])
    nomes = {}
    for idm, serie in unicas.groupby("ID_MAQUINA")["SS_LOCAL"]:
        vc = serie.value_counts()
        if vc.iloc[0] / vc.sum() >= 0.6:
            nomes[idm] = f"{vc.index[0]} (ID {idm})"
    m["MAQUINA"] = m["ID_MAQUINA"].map(nomes).fillna("ID " + m["ID_MAQUINA"])

    validas = m[m["STATUS_GRUPO"] != "Canceladas"]
    corretivas = validas[validas["TIPO DE MANUTENÇÃO"].str.contains("CORRETIVA", na=False)]
    m["_HIST"] = m["ID_MAQUINA"].map(validas.groupby("ID_MAQUINA").size()).fillna(0)
    m["_CORR"] = m["ID_MAQUINA"].map(corretivas.groupby("ID_MAQUINA").size()).fillna(0)
    c = corretivas.sort_values(["ID_MAQUINA", "ABERTO EM", "ID"]).copy()
    c["_INT"] = c.groupby("ID_MAQUINA")["ABERTO EM"].diff().dt.total_seconds() / 86400

    g = m.groupby("ID")
    d["MAQ_IDS"] = d["ID"].map(g["ID_MAQUINA"].agg(_juntar))
    d["MAQUINA"] = d["ID"].map(g["MAQUINA"].agg(_juntar))
    d["MAQ_QTD"] = d["ID"].map(g.size()).fillna(0).astype(int)
    d["MAQ_OS_HISTORICO"] = d["ID"].map(g["_HIST"].max())
    d["MAQ_CORRETIVAS_HISTORICO"] = d["ID"].map(g["_CORR"].max())
    d["MAQ_DIAS_DESDE_CORRETIVA"] = d["ID"].map(c.groupby("ID")["_INT"].min())
    return d


def qualidade_integracao_ss(n_linhas_ss, ss, os_df):
    """Diagnóstico da ligação SS ↔ OS (mostrado só a quem tem acesso total)."""
    sem_id = int(ss["ID"].isna().sum())
    orf = ss[~ss["VINCULADA"] & ss["ID"].notna()]
    return {
        "linhas_ss": int(n_linhas_ss), "solicitacoes": len(ss), "descartados": int(n_linhas_ss - len(ss)),
        "sem_os": sem_id, "orfaos": len(orf),
        "os_com_ss": int((os_df["SS_QTD"] > 0).sum()), "os_total": len(os_df),
        "vinculadas": int(ss["VINCULADA"].sum()),
    }


def qualidade_integracao(n_linhas_mo, ap, os_df):
    """Diagnóstico da ligação entre as duas bases (mostrado só a quem tem acesso total)."""
    orf = ap[~ap["VINCULADA"]]
    anom = ap[ap["AP_ANOMALO"]]
    conc = os_df[os_df["STATUS_GRUPO"] == "Concluídas"]
    return {
        "linhas_mo": int(n_linhas_mo), "descartados": int(n_linhas_mo - len(ap)), "apontamentos": len(ap),
        "orfaos": len(orf), "os_orfas": int(orf["ID"].nunique()),
        "anomalos": len(anom), "h_desc": float(anom["MINUTOS"].sum() / 60),
        "andamento": int(ap["AP_EM_ANDAMENTO"].sum()),
        "os_com_mo": int((os_df["MO_APONTAMENTOS"] > 0).sum()), "os_total": len(os_df),
        "conc": len(conc), "conc_sem_mo": int((conc["MO_APONTAMENTOS"] == 0).sum()),
    }


# ==========================================
# MÓDULO DE NLP & CLASSIFICAÇÃO DE TEXTO
# ==========================================
# Regras de classificação (categoria, palavras-chave) — a 1ª categoria que casar vence
REGRAS_NLP = [
    ("Hidráulica / Saneamento", [
        "vazamento", "vazando", "vaza", "água", "agua", "cano", "tubulação", "tubulacao", "tubo", "esgoto",
        "ralo", "torneira", "registro", "válvula", "valvula", "hydra", "descarga", "bacia sanitária",
        "vaso sanitário", "vaso sanitario", "pia", "chuveiro", "bebedouro", "caixa d'água", "caixa dagua",
        "reservatório", "reservatorio", "caixa dagua", "bomba d'água", "bomba dagua", "boia",
        "boia de nível", "pressão da água", "pressao da agua", "entupimento", "entupido",
        "infiltração hidráulica", "infiltracao hidraulica"]),
    ("Elétrica", [
        "lâmpada", "lampada", "iluminação", "iluminacao", "luminária", "luminaria", "tomada", "interruptor",
        "disjuntor", "quadro elétrico", "quadro eletrico", "painel elétrico", "painel eletrico", "fio",
        "cabo elétrico", "cabo eletrico", "curto circuito", "curto-circuito", "falta de energia",
        "sem energia", "queda de energia", "energia elétrica", "energia eletrica", "contator", "relé",
        "rele", "fusível", "fusivel", "barramento", "aterramento", "dr", "dps", "inversor",
        "distribuição elétrica", "distribuicao eletrica", "subestação", "transformador", "poste", "cabo pp"]),
    ("Climatização / Refrigeração", [
        "ar condicionado", "ar-condicionado", "split", "cassete", "vrf", "vrv", "climatização",
        "climatizacao", "refrigeração", "refrigeracao", "evaporadora", "condensadora", "compressor",
        "gás refrigerante", "gas refrigerante", "fluido refrigerante", "serpentina", "filtro do ar",
        "filtro de ar", "temperatura do ambiente", "não gela", "nao gela", "não refrigera", "nao refrigera",
        "geladeira", "freezer", "frigobar", "bebedouro refrigerado", "ventilador", "exaustor", "exaustão",
        "exaustao"]),
    ("Civil / Edificações", [
        "parede", "reboco", "alvenaria", "argamassa", "cimento", "concreto", "piso", "revestimento",
        "cerâmica", "ceramica", "azulejo", "forro", "teto", "telhado", "cobertura", "calha", "rufo",
        "fachada", "infiltração", "infiltracao", "trinca", "rachadura", "fissura", "porta", "janela",
        "batente", "fechadura", "dobradiça", "dobradica", "vidro", "umidade", "espelho", "divisória",
        "divisoria", "drywall", "granito", "mármore", "marcenaria", "carpintaria", "serralheria"]),
    ("Pintura / acabamento", [
        "acabamento", "tinta", "massa corrida", "massa acrílica", "pintura", "textura", "gesso", "mofo"]),
    ("Mecânica", [
        "motor", "redutor", "engrenagem", "rolamento", "correia", "polia", "eixo", "acoplamento", "bucha",
        "mancal", "corrente mecânica", "lubrificação", "lubrificante", "graxa", "óleo", "oleo",
        "vibração mecânica", "vibracao mecanica", "desgaste mecânico", "desgaste mecanico", "mecânica",
        "mecanica", "pneumática", "pneumatica", "compressor de ar", "cilindro pneumático", "atuador",
        "válvula pneumática", "valvula pneumatica"]),
    ("Equipamentos", [
        "equipamento", "máquina", "maquina", "forno", "microondas", "micro-ondas", "cafeteira",
        "liquidificador", "televisão", "televisao", "tv", "projetor", "datashow", "impressora", "scanner",
        "computador", "monitor", "notebook", "desktop", "equipamento de cozinha", "equipamento industrial",
        "equipamento técnico", "equipamento tecnico"]),
    ("Elevadores / Transporte Vertical", [
        "elevador", "elevadores", "cabina", "cabine do elevador", "porta do elevador", "comando do elevador",
        "painel do elevador", "nivelamento do elevador", "ascensor", "plataforma elevatória",
        "plataforma elevatoria"]),
    ("Prevenção e Combate a Incêndio", [
        "extintor", "hidrante", "sprinkler", "sprinklers", "alarme de incêndio", "alarme de incendio",
        "detector de fumaça", "detector de fumaca", "central de incêndio", "central de incendio",
        "mangueira de incêndio", "mangueira de incendio", "brigada", "bomba de incêndio",
        "bomba de incendio", "sistema de incêndio", "sistema de incendio", "porta corta-fogo",
        "porta corta fogo", "iluminação de emergência", "iluminacao de emergencia", "saída de emergência",
        "saida de emergencia"]),
    ("SPDA / Aterramento", [
        "spda", "para-raios", "para raios", "pára-raios", "captor", "descida do spda",
        "malha de aterramento", "malha de terra", "haste de aterramento", "aterramento predial",
        "equipotencialização", "equipotencializacao", "dps", "proteção contra descargas",
        "descarga atmosférica", "descarga atmosferica"]),
    ("Telecomunicações / TI", [
        "internet", "wi-fi", "wifi", "rede", "cabeamento estruturado", "cabo de rede", "ponto de rede",
        "rack", "switch", "roteador", "access point", "ap", "fibra óptica", "fibra optica", "conector rj45",
        "patch panel", "telefonia", "telefone", "ramal", "cftv", "câmera", "camera", "controle de acesso",
        "catraca", "interfone"]),
    ("Gás / GLP", [
        "gás", "gas", "glp", "gn", "botijão", "botijao", "central de gás", "central de gas",
        "tubulação de gás", "tubulacao de gas", "vazamento de gás", "vazamento de gas", "regulador de gás",
        "regulador de gas"]),
    ("Cozinha / Gastronomia", [
        "cozinha industrial", "fogão industrial", "fogao industrial", "forno industrial", "coifa",
        "exaustão de cozinha", "exaustao de cozinha", "fritadeira", "chapa", "caldeirão", "caldeirao",
        "câmara fria", "camara fria", "bancada refrigerada", "processador de alimentos",
        "lavadora de louças", "lavadora de loucas"]),
    ("Piscina / Tratamento de Água", [
        "piscina", "casa de máquinas da piscina", "casa de maquinas da piscina", "filtro da piscina",
        "bomba da piscina", "clorador", "dosador de cloro", "tratamento da piscina", "aspiração da piscina",
        "aspiracao da piscina"]),
    ("Paisagismo / Áreas Externas", [
        "jardim", "jardinagem", "grama", "gramado", "árvore", "arvore", "poda", "paisagismo", "canteiro",
        "irrigação", "irrigacao", "plantio", "mato", "vegetação", "vegetacao"]),
    ("Limpeza / Conservação", [
        "limpeza", "higienização", "higienizacao", "lavagem", "desinfecção", "desinfeccao", "sanitização",
        "sanitizacao", "lixo", "resíduo", "residuo", "entulho", "sujeira", "conservação", "conservacao",
        "dedetização", "dedetizacao", "pragas", "insetos", "baratas", "cupins"]),
    ("Hotelaria / Hospedagem", [
        "hóspede", "hospede", "hóspedes", "hospedes", "quarto", "quartos", "suíte", "suite", "apartamento",
        "hospedagem", "hotel", "hotelaria", "frigobar do quarto", "tv do quarto", "cama", "colchão",
        "colchao", "enxoval", "rouparia"]),
    ("Acessibilidade", [
        "acessibilidade", "pessoa com deficiência", "pessoa com deficiencia", "pcd", "rampa", "corrimão",
        "corrimao", "piso tátil", "piso tatil", "banheiro acessível", "banheiro acessivel", "barra de apoio",
        "plataforma acessível", "plataforma acessivel"]),
    ("Mobiliário", [
        "cadeira", "mesa", "armário", "armario", "gaveta", "estante", "balcão", "balcao", "banco",
        "mobiliário", "mobiliario", "móvel", "movel", "escrivaninha", "arquivo", "prateleira"]),
    ("Segurança Patrimonial", [
        "segurança patrimonial", "seguranca patrimonial", "alarme", "sensor de presença",
        "sensor de presenca", "cerca elétrica", "cerca eletrica", "portão eletrônico", "portao eletronico",
        "fechamento eletrônico", "fechamento eletronico"]),
]

# Quando o texto não casa nenhuma regra, usa a "tipoFalha" (disciplina) informada na OS
CATEGORIA_POR_TIPO_FALHA = {
    "CÍVIL": "Civil / Edificações", "CIVIL": "Civil / Edificações",
    "ELÉTRICA": "Elétrica", "ELETRICA": "Elétrica",
    "MECÂNICA": "Mecânica", "MECANICA": "Mecânica",
    "AUTOMAÇÃO": "Equipamentos", "AUTOMACAO": "Equipamentos",
    "CALDEIRARIA": "Mecânica", "USINAGEM": "Mecânica", "BALANCEAMENTO": "Mecânica",
    "T.I": "Telecomunicações / TI", "TI": "Telecomunicações / TI",
}
STOP_PT = ['de', 'a', 'o', 'que', 'e', 'do', 'da', 'em', 'um', 'para', 'com', 'na', 'por', 'os', 'as', 'no', 'dos', 'das']


def _compilar_regras():
    saida = []
    for cat, termos in REGRAS_NLP:
        partes = []
        for t in dict.fromkeys(str(x).lower() for x in termos):
            # termos curtos ("dr", "tv", "ap", "gn"...) só valem como palavra inteira (evita "hidráulica" -> "dr")
            partes.append(r"\b" + re.escape(t) + r"\b" if len(t) <= 3 else re.escape(t))
        saida.append((cat, re.compile("|".join(partes))))
    return saida


REGRAS_COMPILADAS = _compilar_regras()


def classificar_texto_nlp(df: pd.DataFrame, coluna_texto: str) -> pd.DataFrame:
    df_cls = df.copy()
    if coluna_texto not in df_cls.columns:
        return df_cls

    textos = df_cls[coluna_texto].fillna("").astype(str).str.lower()
    cat = pd.Series(np.nan, index=df_cls.index, dtype="object")

    for nome, rx in REGRAS_COMPILADAS:
        livre = cat.isna()
        if not livre.any():
            break
        achou = textos[livre].str.contains(rx, na=False)
        cat.loc[achou[achou].index] = nome

    if "TIPO DE FALHA" in df_cls.columns:
        via_tipo = df_cls["TIPO DE FALHA"].map(lambda x: CATEGORIA_POR_TIPO_FALHA.get(str(x).strip().upper()))
        cat = cat.where(cat.notna(), via_tipo)

    cat = cat.fillna("Outros / Diversos")

    # O que sobrou em "Outros" é agrupado por similaridade de texto (TF-IDF + KMeans) e nomeado pelos termos mais fortes
    try:
        mask = (cat == "Outros / Diversos") & (textos.str.strip() != "")
        if mask.sum() > 10:
            vec = TfidfVectorizer(max_features=500, stop_words=STOP_PT)
            X = vec.fit_transform(textos[mask])
            k = min(3, max(1, int(mask.sum() / 10)))
            if k > 1:
                km = KMeans(n_clusters=k, random_state=42, n_init=10).fit(X)
                termos = np.array(vec.get_feature_names_out())
                nomes = {i: "Outros (" + ", ".join(termos[np.argsort(km.cluster_centers_[i])[::-1][:2]]) + ")"
                         for i in range(k)}
                cat.loc[mask] = [nomes[c] for c in km.labels_]
    except Exception:
        pass

    df_cls["CATEGORIA_NLP"] = cat
    return df_cls


@st.cache_data(ttl=CACHE_TTL, show_spinner="Preparando as bases (datas, status, classificação NLP e mão de obra)...")
def preparar_base(chave, _df_bruto: pd.DataFrame, _df_bruto_mo=None, _df_bruto_ss=None,
                  _df_bruto_prev=None, _df_bruto_maq=None):
    """Padroniza o CSV e cria TODAS as colunas auxiliares usadas por dashboard, painel, pesquisa e chat.
    Retorna (OS, apontamentos_MO, solicitacoes_SS, erro_ss, extras). Só a base de OS é obrigatória."""
    df_bruto, df_bruto_mo, df_bruto_ss = _df_bruto, _df_bruto_mo, _df_bruto_ss
    df_bruto_prev, df_bruto_maq = _df_bruto_prev, _df_bruto_maq
    d = padronizar_base(df_bruto)
    hoje = pd.Timestamp.today().normalize()

    mapa = {s: grupo_status(s) for s in d["STATUS"].dropna().unique()}
    d["STATUS_GRUPO"] = d["STATUS"].map(mapa).fillna("Pendentes / Abertas")

    d["MES_REF"] = d["ABERTO EM"].dt.to_period("M").dt.to_timestamp()
    d["ANO_MES"] = d["ABERTO EM"].dt.strftime("%Y-%m")
    d["ANO"] = d["ABERTO EM"].dt.year
    d["MES"] = d["ABERTO EM"].dt.month

    # Tempo de atendimento = previsto -> finalização (só valores >= 0, como no app original)
    dias = (d["FINALIZAÇÃO"] - d["EXEC. PREVISTA"]).dt.total_seconds() / 86400
    d["TEMPO_DIAS"] = dias.where(dias >= 0)
    # Tempo de resolução = abertura -> finalização
    res = (d["FINALIZAÇÃO"] - d["ABERTO EM"]).dt.total_seconds() / 86400
    d["TEMPO_RESOLUCAO_DIAS"] = res.where(res >= 0)

    # Atrasada = OS PENDENTE / ABERTA com execução prevista já vencida (as Programadas não entram na conta)
    pendente = d["STATUS_GRUPO"] == "Pendentes / Abertas"
    d["ATRASADA"] = pendente & (d["EXEC. PREVISTA"] < hoje)
    d["DIAS_ATRASO"] = (hoje - d["EXEC. PREVISTA"]).dt.days.where(d["ATRASADA"])
    d["IDADE_DIAS"] = (hoje - d["ABERTO EM"]).dt.days.where(d["STATUS_GRUPO"] == "Pendentes / Abertas")

    # Classificação NLP: observação de abertura + nome do plano (checklists/roteiros quase não têm observação)
    d["TEXTO_NLP"] = d["OBSERVAÇÃO ABERTURA"].fillna("") + " " + d["PLANO DE MANUTENÇÃO"].fillna("")
    d = classificar_texto_nlp(d, "TEXTO_NLP")

    # Nomes de manutentor: as duas bases (mão de obra e previstos) passam a usar a MESMA grafia
    par_prev, erro_prev_pad = None, None
    if df_bruto_prev is not None and len(df_bruto_prev):
        try:
            par_prev = _padronizar_par(df_bruto_prev, "manutentor", "MANUTENTOR_PREVISTO", "manutentores previstos")
        except Exception as e:
            erro_prev_pad = e   # reportado no laço dos extras (a base de previstos é ignorada, como antes)
    ap_pad = padronizar_mao_de_obra(df_bruto_mo) if (df_bruto_mo is not None and len(df_bruto_mo)) else None
    _mapa = _mapa_nomes(ap_pad["MANUTENTOR"] if ap_pad is not None else None,
                        par_prev["MANUTENTOR_PREVISTO"] if par_prev is not None else None)
    if ap_pad is not None:
        ap_pad["MANUTENTOR"] = ap_pad["MANUTENTOR"].map(lambda n: _mapa.get(_norm(n), n))
        ap_pad = ap_pad.drop_duplicates(subset=["ID", "MANUTENTOR", "INICIO", "TERMINO"], keep="first").reset_index(drop=True)
    if par_prev is not None:
        par_prev["MANUTENTOR_PREVISTO"] = par_prev["MANUTENTOR_PREVISTO"].map(lambda n: _mapa.get(_norm(n), n))
        par_prev = par_prev.drop_duplicates().reset_index(drop=True)

    # Mão de obra: liga a 2ª base (MaoDeObra.csv) pela chave ID (= idOrdemServico)
    ap = None
    if ap_pad is not None:
        d, ap = integrar_mao_de_obra(d, ap_pad)
    else:
        d["MO_MINUTOS"] = 0.0
        d["MO_HORAS"] = 0.0
        d["MO_APONTAMENTOS"] = 0
        d["MO_QTD_MANUTENTORES"] = 0
        d["MO_MANUTENTORES"] = None
        d["MO_PRIMEIRO_INICIO"] = pd.NaT
        d["MO_ULTIMO_TERMINO"] = pd.NaT

    # Solicitações de serviço: liga a 3ª base (SolicitacaoServico.csv) pela chave ID (= idOrdemServico)
    ss, erro_ss = None, None
    if df_bruto_ss is not None and len(df_bruto_ss):
        try:
            d, ss = integrar_solicitacoes(d, padronizar_solicitacao(df_bruto_ss))
        except Exception as e:
            ss, erro_ss = None, str(e)
    if ss is None:
        d = _colunas_ss_vazias(d)
    # -------------------------------------------------
    # SOLICITANTE EFETIVO DA ORDEM DE SERVIÇO
    # Prioriza o solicitante da OS.
    # Se estiver vazio, utiliza o solicitante da SS vinculada.
    # -------------------------------------------------
    if "SOLICITANTE" not in d.columns:
        d["SOLICITANTE"] = None

    d["SOLICITANTE"] = (
        d["SOLICITANTE"]
        .replace(r"^\s*$", np.nan, regex=True)
    )

    if "SS_SOLICITANTE" in d.columns:
        d["SOLICITANTE"] = d["SOLICITANTE"].fillna(
            d["SS_SOLICITANTE"]
        )

    d["SOLICITANTE"] = d["SOLICITANTE"].fillna("Não informado")
    # Previstos e equipamentos (opcionais)
    for c in ["PREV_MANUTENTORES", "PREV_SITUACAO", "MAQ_IDS", "MAQUINA"]:
        d[c] = None
    d["PREV_QTD"] = 0
    d["MAQ_QTD"] = 0
    for c in ["MAQ_OS_HISTORICO", "MAQ_CORRETIVAS_HISTORICO", "MAQ_DIAS_DESDE_CORRETIVA"]:
        d[c] = np.nan
    extras = {"erros": [], "orfaos": {}}
    for bruto, col, destino, rotulo, integrar in [
            (df_bruto_prev, "manutentor", "MANUTENTOR_PREVISTO", "manutentores previstos", integrar_previstos),
            (df_bruto_maq, "idMaquina", "ID_MAQUINA", "equipamentos", integrar_maquinas)]:
        if bruto is None or not len(bruto):
            continue
        try:
            if destino == "MANUTENTOR_PREVISTO":
                if erro_prev_pad is not None:
                    raise erro_prev_pad
                par = par_prev
            else:
                par = _padronizar_par(bruto, col, destino, rotulo)
            d = integrar(d.copy(), par)
            extras["orfaos"][rotulo] = int((~par["ID"].isin(d["ID"])).sum())
        except Exception as e:
            extras["erros"].append(f"Base de {rotulo} ignorada: {e}")
    # Texto completo (sem acentos, minúsculo) para pesquisa e chat (inclui os manutentores)
    texto = pd.Series("", index=d.index)
    for c in COLUNAS_TEXTO + ["CATEGORIA_NLP", "MO_MANUTENTORES"] + COLUNAS_TEXTO_SS + ["PREV_MANUTENTORES", "MAQUINA"]:
        texto = texto + " " + d[c].fillna("").astype(str)
    d["TEXTO_COMPLETO"] = texto.map(_norm)
    return d, ap, ss, erro_ss, extras


def exportar_formato_csv(d: pd.DataFrame) -> bytes:
    """Devolve as OS no MESMO formato do arquivo de entrada (OrdemServico[Column1.xxx])."""
    cols = [c for c in COLUNAS_CSV if c in d.columns]
    out = d[cols].copy()
    for c in COLUNAS_DATA:
        if c in out.columns:
            out[c] = out[c].dt.strftime("%Y-%m-%dT%H:%M:%S")
    out.columns = [f"{PREFIXO_CSV}{COLUNAS_CSV[c]}]" for c in cols]
    return out.to_csv(index=False).encode("utf-8-sig")


@st.cache_data(show_spinner=False, max_entries=5)
def exportar_excel(d: pd.DataFrame) -> bytes:
    """Planilha Excel formatada: colunas separadas e ajustadas, cabeçalho, filtro e bordas."""
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "OS detalhadas"
    lado = Side(style="thin", color="BFBFBF")
    borda = Border(left=lado, right=lado, top=lado, bottom=lado)

    larguras = []
    for j, col in enumerate(d.columns, start=1):
        cab = ws.cell(row=1, column=j, value=str(col))
        cab.font = Font(name="Arial", bold=True, color="FFFFFF")
        cab.fill = PatternFill("solid", fgColor="1F3864")
        cab.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cab.border = borda

        maior = 0
        for i, v in enumerate(d[col].tolist(), start=2):
            formato, tam = None, 0
            if pd.api.types.is_scalar(v) and pd.isna(v):
                v = None
            elif isinstance(v, pd.Timestamp):
                v = v.to_pydatetime().replace(tzinfo=None)
                formato, tam = "dd/mm/yyyy hh:mm", 16
            elif isinstance(v, (bool, np.bool_)):
                v = "Sim" if v else "Não"
                tam = 3
            elif isinstance(v, (int, float, np.integer, np.floating)):
                v = v.item() if isinstance(v, np.generic) else v
                if str(col).startswith("CUSTO"):
                    formato = 'R$ #,##0.00'
                elif isinstance(v, float):
                    formato = "#,##0.00"
                tam = len(f"{v:,.2f}") + (3 if str(col).startswith("CUSTO") else 0)
            else:
                v = ILLEGAL_CHARACTERS_RE.sub("", str(v))[:32767]
                tam = max((len(t) for t in v.split("\n")), default=0)
            cel = ws.cell(row=i, column=j, value=v)
            if isinstance(v, str):
                cel.data_type = "s"   # texto iniciado por "=" não vira fórmula
            if formato:
                cel.number_format = formato
            cel.font = Font(name="Arial", size=10)
            cel.alignment = Alignment(vertical="top", wrap_text=True)
            cel.border = borda
            maior = max(maior, tam)

        largura = min(max(maior, len(str(col))) + 3, 60)
        larguras.append(largura)
        ws.column_dimensions[get_column_letter(j)].width = largura

    # altura das linhas conforme o texto que precisa quebrar
    for i in range(2, ws.max_row + 1):
        linhas = 1
        for j, largura in enumerate(larguras, start=1):
            v = ws.cell(row=i, column=j).value
            if isinstance(v, str):
                linhas = max(linhas, sum(1 + len(t) // int(largura) for t in v.split("\n")))
        ws.row_dimensions[i].height = 15 * min(linhas, 8)

    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:1"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ==========================================
# CONFIGURAÇÃO DA IA (GROQ)
# ==========================================
def obter_modelo_ativo(client, api_key: str) -> str:
    if not api_key:
        return "llama-3.1-8b-instant"
    try:
        modelos_disponiveis = client.models.list()
        for m in modelos_disponiveis.data:
            m_id = m.id.lower()
            if "llama-3.1-8b" in m_id or "8b" in m_id:
                return m.id
        for m in modelos_disponiveis.data:
            m_id = m.id.lower()
            if any(nome in m_id for nome in ["llama-3.1", "qwen"]) and not any(ign in m_id for ign in ["guard", "safeguard", "whisper", "vision", "embed", "gpt-oss"]):
                return m.id
    except Exception:
        pass
    return "llama-3.1-8b-instant"



def _top_dict(serie, n=8):
    s = serie.dropna().astype(str)
    s = s[s.str.strip() != ""]
    return s.value_counts().head(n).to_dict() if len(s) else {}


def gerar_relatorio_ia(termo: str, df_filtrado: pd.DataFrame, api_key: str) -> str:
    if not api_key:
        return "⚠️ Chave da Groq não configurada! Insira sua chave na barra lateral."
    try:
        client = Groq(api_key=api_key)
    except Exception as e:
        return f"❌ Erro ao inicializar o cliente Groq: {e}"

    modelo_ativo = obter_modelo_ativo(client, api_key)

    # Relatos reais: observação de abertura; se não houver, usa o nome do plano de manutenção
    obs = df_filtrado["OBSERVAÇÃO ABERTURA"].dropna().astype(str)
    obs = obs.map(lambda t: re.sub(r"\s+", " ", t).strip().lower()[:140])
    obs = obs[obs != ""]
    if obs.empty:
        obs = df_filtrado["PLANO DE MANUTENÇÃO"].dropna().astype(str).str.lower().str.slice(0, 140)

    top_falhas = obs.value_counts().head(15).reset_index()
    top_falhas.columns = ["Descricao_Falha", "Frequencia"]
    ranking_texto = "\n".join(f"- {r['Descricao_Falha']} (Ocorrências: {r['Frequencia']})"
                              for _, r in top_falhas.iterrows())

    contexto = [f"Status: {_top_dict(df_filtrado['STATUS_GRUPO'])}",
                f"Tipos de manutenção: {_top_dict(df_filtrado['TIPO DE MANUTENÇÃO'])}",
                f"Prioridades: {_top_dict(df_filtrado['PRIORIDADE'])}",
                f"Categorias (NLP): {_top_dict(df_filtrado['CATEGORIA_NLP'])}",
                f"Planos de manutenção mais frequentes: {_top_dict(df_filtrado['PLANO DE MANUTENÇÃO'], 6)}",
                f"Tipo de falha: {_top_dict(df_filtrado['TIPO DE FALHA'])}",
                f"Sintomas: {_top_dict(df_filtrado['SINTOMA'])}",
                f"Causas do defeito: {_top_dict(df_filtrado['CAUSA DO DEFEITO'])}",
                f"Soluções aplicadas: {_top_dict(df_filtrado['SOLUÇÃO DO DEFEITO'])}"]
    if df_filtrado["UNIDADE"].nunique() > 1:
        contexto.append(f"Unidades: {_top_dict(df_filtrado['UNIDADE'], 10)}")
    n_atr = int(df_filtrado["ATRASADA"].sum())
    contexto.append(f"OS atrasadas (pendentes com execução prevista vencida): {n_atr}")
    if df_filtrado["TEMPO_RESOLUCAO_DIAS"].notna().any():
        contexto.append(f"Tempo médio de resolução (abertura→finalização): {df_filtrado['TEMPO_RESOLUCAO_DIAS'].mean():.1f} dias")
    if df_filtrado["CUSTO_TOT"].sum() > 0:
        contexto.append(f"Custo total: {formatar_moeda_br(df_filtrado['CUSTO_TOT'].sum())}")
    if "MO_HORAS" in df_filtrado.columns and df_filtrado["MO_HORAS"].sum() > 0:
        contexto.append(f"Mão de obra apontada: {df_filtrado['MO_HORAS'].sum():.1f} h em "
                        f"{int((df_filtrado['MO_APONTAMENTOS'] > 0).sum())} OS; manutentores que mais atuaram: "
                        f"{df_filtrado['MO_MANUTENTORES'].dropna().str.split('; ').explode().value_counts().head(6).to_dict()}")
    contexto_txt = "\n".join(contexto)

    prompt = f"""Você é um especialista em manutenção de Ordens de Serviço (OS) de uma rede de unidades do Senac (escolas, hotel e unidades móveis).
Foram encontrados {len(df_filtrado)} registros no total para a pesquisa '{termo.upper()}'.

Panorama dos registros encontrados:
{contexto_txt}

Abaixo está o ranking real dos relatos e descrições registrados nas OS:
{ranking_texto}

Escreva um relatório executivo detalhado em português contendo:
1. Resumo dos Principais Problemas Relatados (Inclua obrigatoriamente uma tabela em Markdown com colunas 'Descrição da Falha / Problema' e 'Frequência')
2. Análise das unidades, planos de manutenção e categorias mais afetados por esses chamados
3. Padrões ou Causas Recorrentes baseados nos relatos reais, sintomas, causas e soluções
4. Recomendações e Ações Preventivas direcionadas a esses problemas
Use somente os dados fornecidos; não invente números."""

    try:
        response = client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model=modelo_ativo,
            temperature=0.2,
            max_tokens=1200,
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"❌ Erro ao gerar relatório com a IA: {e}"


# ==========================================
# CHAT INTELIGENTE (PLANO DE CONSULTA + PANDAS + BUSCA PRECISA)
# ==========================================
def obter_modelo_chat(client) -> str:
    """Prefere um modelo maior (melhor para planejar consultas); cai para o 8b."""
    try:
        ids = [m.id for m in client.models.list().data]
        for preferido in ["llama-3.3-70b-versatile", "llama-3.1-70b-versatile"]:
            if preferido in ids:
                return preferido
    except Exception:
        pass
    return obter_modelo_ativo(client, "ok")


COLUNAS_OCULTAS_IA = ("TEXTO_NLP", "TEXTO_COMPLETO", "ID", "MES_REF", "CANCELADO EM",
                      "MO_MINUTOS", "MO_PRIMEIRO_INICIO", "MO_ULTIMO_TERMINO")


def preparar_df_chat(df: pd.DataFrame) -> pd.DataFrame:
    """A base já vem pronta de preparar_base(); aqui só se garante o texto pesquisável."""
    d = df.copy()
    if "TEXTO_COMPLETO" not in d.columns:
        texto = pd.Series("", index=d.index)
        for c in COLUNAS_TEXTO:
            if c in d.columns:
                texto = texto + " " + d[c].fillna("").astype(str)
        d["TEXTO_COMPLETO"] = texto.map(_norm)
    return d


def descrever_esquema(d: pd.DataFrame, ignorar=(), max_chars: int = 300) -> str:
    """Resumo das colunas (nome, tipo e valores possíveis) para a IA planejar a consulta."""
    linhas = []
    for col in d.columns:
        if col in ignorar or col in COLUNAS_OCULTAS_IA or col.startswith("CUSTO") and d[col].sum() == 0:
            continue
        serie = d[col]
        if pd.api.types.is_datetime64_any_dtype(serie):
            tipo = "data"
            exemplo = f"de {serie.min():%d/%m/%Y} até {serie.max():%d/%m/%Y}" if serie.notna().any() else "vazia"
        elif pd.api.types.is_bool_dtype(serie):
            tipo = "booleano"
            exemplo = "valores: True, False"
        elif pd.api.types.is_numeric_dtype(serie):
            tipo = "número"
            exemplo = f"min {serie.min():.2f} | max {serie.max():.2f}" if serie.notna().any() else "vazia"
        else:
            tipo = "texto"
            nun = serie.nunique(dropna=True)
            if nun <= 25:
                exemplo = "valores: " + ", ".join(map(str, serie.dropna().unique()[:25]))
            else:
                exemplo = f"{nun} valores distintos, ex.: " + ", ".join(map(str, serie.dropna().unique()[:3]))
        linhas.append(f"- {col} ({tipo}): {str(exemplo)[:max_chars]}")
    return "\n".join(linhas)


FONTES_CHAT_ROTULO = {"os": "OS", "mao_de_obra": "apontamentos", "solicitacoes": "solicitações",
                      "previstos": "previsões", "equipamentos": "vínculos OS-equipamento"}
FONTES_CHAT_DESC = {
    "previstos": "manutentores previstos (1 linha por OS x manutentor previsto; APONTOU diz se ele lançou horas)",
    "equipamentos": "equipamentos (1 linha por OS x equipamento; nome deduzido das solicitações)",
    "os": "ordens de serviço (1 linha por OS; já traz o resumo da solicitação SS_* e da mão de obra MO_*)",
    "mao_de_obra": "apontamentos de mão de obra (1 linha por apontamento de manutentor; dados da OS cruzados pela chave idOrdemServico)",
    "solicitacoes": "solicitações de serviço (1 linha por SS; dados da OS cruzados pela chave idOrdemServico)",
}
_OCULTAS_FONTE = {
    "mao_de_obra": {"MINUTOS", "MINUTOS_VALIDOS", "ID_APONT", "MES_REF", "AP_EM_ANDAMENTO", "VINCULADA"},
    "solicitacoes": {"ID_SS", "VINCULADA"},
}


def _anexar_dados_os(base: pd.DataFrame, d: pd.DataFrame, extras: list) -> pd.DataFrame:
    """Traz para a tabela de apontamentos/solicitações colunas da OS (chave ID), sem duplicar linhas."""
    cols = ["ID"] + [c for c in extras if c in d.columns and c not in base.columns]
    if len(cols) == 1:
        return base
    return base.merge(d.dropna(subset=["ID"]).drop_duplicates("ID")[cols], on="ID", how="left")


def montar_fontes_chat(d: pd.DataFrame, df_ap=None, df_ss=None) -> dict:
    """Tabelas que o chat pode consultar, já CRUZADAS com os dados da OS:
    • os            : 1 linha por OS (com SS_* e MO_* agregados)
    • mao_de_obra   : 1 linha por apontamento (manutentor, horas) + dados da OS e da solicitação
    • solicitacoes  : 1 linha por solicitação (solicitante, equipamento/local) + dados da OS e da mão de obra"""
    fontes = {"os": d}

    if df_ap is not None and len(df_ap):
        ap = _anexar_dados_os(df_ap.copy(), d, [
            "SINTOMA", "CAUSA DO DEFEITO", "SOLUÇÃO DO DEFEITO", "OBSERVAÇÃO ABERTURA", "SOLICITANTE",
            "EXEC. PREVISTA", "ATRASADA", "TEMPO_RESOLUCAO_DIAS", "CUSTO_TOT", "SS_LOCAL", "SS_SOLICITANTE",
            "SS_CODIGO", "TEXTO_COMPLETO"])
        ap["ANO_MES"] = ap["INICIO"].dt.strftime("%Y-%m")          # nesta fonte o mês é o do apontamento
        if "TEXTO_COMPLETO" in ap.columns:
            ap["TEXTO_COMPLETO"] = (ap["TEXTO_COMPLETO"].fillna("") + " " + ap["MANUTENTOR"].fillna("").map(_norm))
        else:
            ap["TEXTO_COMPLETO"] = ap["MANUTENTOR"].fillna("").map(_norm)
        fontes["mao_de_obra"] = ap

    if df_ss is not None and len(df_ss):
        ss = _anexar_dados_os(df_ss.copy(), d, [
            "SINTOMA", "CAUSA DO DEFEITO", "SOLUÇÃO DO DEFEITO", "OBSERVAÇÃO ABERTURA", "EXEC. PREVISTA",
            "ATRASADA", "TEMPO_RESOLUCAO_DIAS", "CUSTO_TOT", "MO_HORAS", "MO_MANUTENTORES",
            "SS_DIAS_ATE_ABERTURA", "SS_DIAS_ATE_FINALIZACAO", "TEXTO_COMPLETO"])
        ss["ANO_MES"] = ss["DATA_SS"].dt.strftime("%Y-%m")         # nesta fonte o mês é o da solicitação
        txt = pd.Series("", index=ss.index)
        for c in ["STATUS_SS", "SINTOMA_SS", "OBSERVACAO_SS", "TIPO_MANUT_SS", "LOCAL_SS", "SOLICITANTE_SS", "TIPO_FALHA_SS"]:
            if c in ss.columns:
                txt = txt + " " + ss[c].fillna("").astype(str)
        if "TEXTO_COMPLETO" in ss.columns:
            txt = txt + " " + ss["TEXTO_COMPLETO"].fillna("")
        ss["TEXTO_COMPLETO"] = txt.map(_norm)
        fontes["solicitacoes"] = ss

    if "PREV_MANUTENTORES" in d.columns and d["PREV_MANUTENTORES"].notna().any():
        p = d[d["PREV_MANUTENTORES"].notna()].copy()
        p["MANUTENTOR_PREVISTO"] = p["PREV_MANUTENTORES"].str.split("; ")
        p = p.explode("MANUTENTOR_PREVISTO").reset_index(drop=True)
        if df_ap is not None and len(df_ap):
            horas = df_ap.groupby(["ID", "MANUTENTOR"])["HORAS"].sum()
            chaves = pd.MultiIndex.from_frame(p[["ID", "MANUTENTOR_PREVISTO"]])
            p["APONTOU"] = chaves.isin(horas.index)
            p["HORAS_DO_PREVISTO"] = horas.reindex(chaves).fillna(0).values
        fontes["previstos"] = p

    if "MAQ_IDS" in d.columns and d["MAQ_IDS"].notna().any():
        m = d[d["MAQ_IDS"].notna()].copy()
        # MAQ_IDS e MAQUINA são listas ordenadas separadamente: o par é refeito pelo ID
        nomes = dict(zip(m.loc[m["MAQ_QTD"] == 1, "MAQ_IDS"], m.loc[m["MAQ_QTD"] == 1, "MAQUINA"]))
        for rotulo in m["MAQUINA"].str.split("; ").explode().dropna().unique():
            achado = re.search(r"\(ID (\d+)\)$", rotulo)
            if achado:
                nomes[achado.group(1)] = rotulo
        m["ID_MAQUINA"] = m["MAQ_IDS"].str.split("; ")
        m = m.explode("ID_MAQUINA").reset_index(drop=True)
        m["NOME_EQUIPAMENTO"] = m["ID_MAQUINA"].map(nomes).fillna("ID " + m["ID_MAQUINA"])
        fontes["equipamentos"] = m
    return fontes


def descrever_esquemas(d: pd.DataFrame, fontes: dict) -> str:
    """Esquema da tabela de OS (completo) + das demais fontes (só as colunas próprias, para poupar tokens)."""
    partes = [descrever_esquema(d)]
    for nome, tab in fontes.items():
        if nome == "os":
            continue
        comuns = [c for c in tab.columns if c in d.columns]
        ignorar = set(comuns) | _OCULTAS_FONTE.get(nome, set())
        visiveis = [c for c in comuns if c not in COLUNAS_OCULTAS_IA]
        partes.append(
            f"\n=== FONTE {nome}: {FONTES_CHAT_DESC[nome]} ===\n"
            f"Colunas próprias desta fonte:\n{descrever_esquema(tab, ignorar=ignorar, max_chars=160)}\n"
            f"Também tem, com os mesmos valores das OS: {', '.join(visiveis)}")
    return "\n".join(partes)


def montar_estatisticas_globais(d: pd.DataFrame, ap=None, topo: int = 10) -> str:
    partes = [f"Total de registros: {len(d)}"]

    if "ABERTO EM" in d.columns and d["ABERTO EM"].notna().any():
        partes.append(f"Período (abertura): {d['ABERTO EM'].min():%d/%m/%Y} até {d['ABERTO EM'].max():%d/%m/%Y}")

    for rotulo, col in [("Unidades", "UNIDADE"), ("Status", "STATUS"), ("Grupo de status", "STATUS_GRUPO"),
                        ("Tipos de manutenção", "TIPO DE MANUTENÇÃO"), ("Prioridades", "PRIORIDADE"),
                        ("Categorias NLP", "CATEGORIA_NLP"), ("Tipo de falha", "TIPO DE FALHA"),
                        ("Sintomas", "SINTOMA"), ("Causas", "CAUSA DO DEFEITO"),
                        ("Soluções", "SOLUÇÃO DO DEFEITO"), ("Planos de manutenção", "PLANO DE MANUTENÇÃO"),
                        ("Solicitantes", "SOLICITANTE")]:
        if col in d.columns:
            r = d[col].value_counts().head(topo).to_dict()
            if r:
                partes.append(f"Top {rotulo}: {r}")

    if "ATRASADA" in d.columns:
        partes.append(f"OS atrasadas (pendentes com execução prevista vencida): {int(d['ATRASADA'].sum())}")
    if "CUSTO_TOT" in d.columns and d["CUSTO_TOT"].sum() > 0:
        partes.append(f"Custo total de materiais: {formatar_moeda_br(d['CUSTO_MAT'].sum())}")
        partes.append(f"Custo total de mão de obra externa: {formatar_moeda_br(d['CUSTO_MOE'].sum())}")
        partes.append(f"Custo total geral: {formatar_moeda_br(d['CUSTO_TOT'].sum())}")
    if "TEMPO_DIAS" in d.columns and d["TEMPO_DIAS"].notna().any():
        partes.append(f"Tempo médio de atendimento (previsto→finalização): {d['TEMPO_DIAS'].mean():.1f} dias")
    if "TEMPO_RESOLUCAO_DIAS" in d.columns and d["TEMPO_RESOLUCAO_DIAS"].notna().any():
        partes.append(f"Tempo médio de resolução (abertura→finalização): {d['TEMPO_RESOLUCAO_DIAS'].mean():.1f} dias")
    if "ANO_MES" in d.columns:
        partes.append(f"OS por mês: {d['ANO_MES'].value_counts().sort_index().tail(24).to_dict()}")

    if "MO_HORAS" in d.columns and d["MO_HORAS"].sum() > 0:
        com = d["MO_APONTAMENTOS"] > 0
        partes.append(f"Horas totais de mão de obra apontadas: {d['MO_HORAS'].sum():.1f} h em {int(com.sum())} OS "
                      f"(média de {d.loc[com, 'MO_HORAS'].mean():.1f} h por OS com apontamento)")
        for rotulo, col in [("Horas de mão de obra por unidade", "UNIDADE"),
                            ("Horas de mão de obra por categoria", "CATEGORIA_NLP"),
                            ("Horas de mão de obra por tipo de manutenção", "TIPO DE MANUTENÇÃO")]:
            r = d.groupby(col)["MO_HORAS"].sum().sort_values(ascending=False).head(topo).round(1)
            partes.append(f"{rotulo}: {r.to_dict()}")
        if ap is not None and len(ap):
            top = (ap.groupby("MANUTENTOR").agg(horas=("HORAS", "sum"), n_os=("ID", "nunique"))
                   .sort_values("horas", ascending=False).head(topo + 5))
            partes.append("Horas por manutentor (exato, por apontamento): "
                          + str({k: f"{v['horas']:.1f} h em {v['n_os']} OS" for k, v in top.iterrows()}))

    if "SS_QTD" in d.columns and (d["SS_QTD"] > 0).any():
        com = d["SS_QTD"] > 0
        partes.append(f"OS originadas de solicitação de serviço (SS): {int(com.sum())} de {len(d)} "
                      f"({com.mean() * 100:.1f}%); as demais (planos, checklists, roteiros) não têm SS")
        for rotulo, col in [("Solicitantes das SS (nº de OS)", "SS_SOLICITANTE"), ("Status das SS (nº de OS)", "SS_STATUS"),
                            ("Locais mais citados nas SS (nº de OS)", "SS_LOCAL")]:
            r = d.loc[com, col].value_counts().head(topo).to_dict()
            if r:
                partes.append(f"{rotulo}: {r}")
        if d["SS_DIAS_ATE_ABERTURA"].notna().any():
            partes.append(f"Tempo médio solicitação→abertura da OS: {d['SS_DIAS_ATE_ABERTURA'].mean():.1f} dias")
        if d["SS_DIAS_ATE_FINALIZACAO"].notna().any():
            partes.append(f"Tempo médio solicitação→finalização da OS: {d['SS_DIAS_ATE_FINALIZACAO'].mean():.1f} dias")

    return "\n".join(partes)


def _extrair_json(texto: str) -> dict:
    try:
        texto = re.sub(r"```(?:json)?", "", texto).strip()
        ini, fim = texto.find("{"), texto.rfind("}")
        return json.loads(texto[ini:fim + 1])
    except Exception:
        return {}



def planejar_consulta(client, modelo, pergunta, esquema, historico) -> dict:
    """A IA converte a pergunta em um plano estruturado (não executa nada)."""
    hist_txt = "\n".join(f"{m['role']}: {m['content'][:300]}" for m in (historico or [])[-4:])
    metricas = [c for c in ("TEMPO_DIAS", "TEMPO_RESOLUCAO_DIAS", "DIAS_ATRASO", "IDADE_DIAS",
                            "CUSTO_TOT", "CUSTO_MAT", "CUSTO_MOE",
                            "MO_HORAS", "MO_APONTAMENTOS", "MO_QTD_MANUTENTORES", "HORAS", "HORAS_DO_PREVISTO",
                            "PREV_QTD", "MAQ_QTD", "MAQ_DIAS_DESDE_CORRETIVA") if f"- {c} (" in esquema]
    regras_fontes = ""
    if "=== FONTE " in esquema:
        regras_fontes = """
- FONTES: o campo "fonte" escolhe a tabela consultada. "os" (padrão): 1 linha por OS; já traz o resumo dos outros bancos (SS_* = solicitação que originou a OS; MO_HORAS e MO_MANUTENTORES = mão de obra total da OS). "mao_de_obra": 1 linha por APONTAMENTO de manutentor (use para horas, produtividade, quem atuou em quê, manutentor x unidade/categoria/tipo; a coluna de horas é HORAS). "solicitacoes": 1 linha por SOLICITAÇÃO (use para volume de pedidos, solicitantes, equipamento/local = LOCAL_SS, sintomas, recorrência por equipamento, tempo da solicitação até a OS). Escolha a fonte cuja unidade de contagem responde à pergunta; na dúvida, use "os".
- Em "mao_de_obra" e "solicitacoes", metrica "contagem" conta apontamentos/solicitações; para contar OS DISTINTAS use metrica "contagem_os". Horas: metrica "soma" com coluna_metrica "HORAS" (fonte mao_de_obra).
- Para CRUZAR bancos, use agrupar_por com colunas dos dois lados na mesma fonte (ex.: fonte mao_de_obra com agrupar_por ["MANUTENTOR","CATEGORIA_NLP"]; fonte solicitacoes com agrupar_por ["UNIDADE","LOCAL_SS"]). Filtros e busca_todas também enxergam os dados da OS em qualquer fonte.
- Equipamento: se existir a fonte "equipamentos", use-a para recorrência (agrupar_por ["NOME_EQUIPAMENTO"], metrica contagem_os); senão use "solicitacoes" com LOCAL_SS.
- Quem estava PREVISTO: fonte "previstos" (MANUTENTOR_PREVISTO, APONTOU). Quem EXECUTOU: fonte "mao_de_obra". Previsto x executado por OS: PREV_SITUACAO."""
    prompt = f"""Hoje é {pd.Timestamp.today():%d/%m/%Y}.
Você converte perguntas sobre uma base de Ordens de Serviço (OS) de manutenção das unidades do Senac em um plano de consulta JSON.

COLUNAS DISPONÍVEIS:
{esquema}

CONVERSA RECENTE (para entender perguntas de continuação):
{hist_txt or '(vazia)'}

PERGUNTA ATUAL: {pergunta}

Responda APENAS com JSON neste formato (use somente colunas listadas acima):
{{
  "modo": "listar",
  "fonte": "os",
  "busca_todas": [["ar condicionado", "ar-condicionado", "split"], ["hotel"]],
  "filtros": [{{"coluna": "STATUS_GRUPO", "op": "igual", "valor": "Concluídas"}}],
  "ordenar_por": "FINALIZAÇÃO",
  "ordem": "desc",
  "limite": 3,
  "agrupar_por": [],
  "metrica": "contagem",
  "coluna_metrica": null
}}

Regras:
- modo "listar": a pergunta pede registros específicos (última/primeira/mais recente, quais OS, quando foi, o que foi feito, detalhes de um equipamento/local). Retorna as OS ordenadas.
- modo "agregar": a pergunta pede contagem, soma, média, ranking ou evolução (use agrupar_por, metrica, coluna_metrica).
- busca_todas: lista de CONCEITOS; TODOS precisam aparecer no texto da OS (E). Cada conceito é uma lista de sinônimos (OU). Escreva sem acentos e em minúsculas. Use só as palavras essenciais, curtas e simples (ex.: "ar condicionado", "vazamento", "bomba").
- Unidade/escola/hotel: prefira filtro {{"coluna": "UNIDADE", "op": "contem", "valor": "mossoro"}} (valores de UNIDADE estão listados acima). Se a pergunta citar uma unidade, NÃO a coloque em busca_todas.
- Perguntas "feita/realizada/executada/concluída/finalizada": adicione filtro STATUS_GRUPO igual "Concluídas". "pendente/aberta": "Pendentes / Abertas". "programada": "Programadas". "cancelada": "Canceladas". "atrasada/vencida": filtro ATRASADA igual "True".
- Tipo de manutenção (TIPO DE MANUTENÇÃO): CORRETIVA PROGRAMADA, CORRETIVA EMERGENCIAL, CHECKLIST, ROTEIRO, MELHORIA. Prioridade: ALTA, MEDIA, BAIXA.
- "última/mais recente": ordenar_por = FINALIZAÇÃO (se concluída) ou ABERTO EM, ordem "desc", limite 3. "primeira/mais antiga": ordem "asc". "próximas/programadas para": ordenar_por EXEC. PREVISTA, ordem "asc".
- op permitidos: igual, diferente, contem, em, maior, menor, entre (valor = [inicio, fim]; datas AAAA-MM-DD).
- metrica: contagem, soma, media, max ou min; se não for contagem, informe coluna_metrica numérica ({', '.join(metricas) or 'nenhuma disponível'}).
- agrupar_por: no máximo 2 colunas (ANO_MES para evolução mensal, STATUS_GRUPO, CATEGORIA_NLP, UNIDADE, TIPO DE MANUTENÇÃO, PLANO DE MANUTENÇÃO, SOLICITANTE etc.).
- Mão de obra: MO_HORAS = horas totais apontadas na OS (soma de todos os manutentores); MO_MANUTENTORES = nomes de quem atuou; MO_QTD_MANUTENTORES e MO_APONTAMENTOS = quantidades. Perguntas sobre horas/esforço/produtividade: modo "agregar" com metrica soma ou media em MO_HORAS. Perguntas sobre um manutentor específico: busca_todas com o nome (minúsculo, sem acento), ex.: [["igor miranda"]].
- Recorrência (mais recorrentes/repetidas/frequentes, top N): modo "agregar", metrica contagem, agrupar_por com a coluna mais adequada (SINTOMA, TIPO DE FALHA, CATEGORIA_NLP ou PLANO DE MANUTENÇÃO; para equipamento/local use a fonte solicitacoes com LOCAL_SS, quando existir), limite = N (padrão 5).
- Pergunta conceitual (sem dados): modo "agregar" com tudo vazio.{regras_fontes}"""

    kwargs = dict(messages=[{"role": "user", "content": prompt}], model=modelo,
                  temperature=0.0, max_tokens=600)
    try:
        resp = client.chat.completions.create(response_format={"type": "json_object"}, **kwargs)
    except Exception:
        try:
            resp = client.chat.completions.create(**kwargs)
        except Exception:
            return {}
    return _extrair_json(resp.choices[0].message.content)


def _aplicar_filtro(d: pd.DataFrame, f: dict) -> pd.DataFrame:
    col, op, val = f.get("coluna"), f.get("op"), f.get("valor")
    if col not in d.columns or val is None:
        return d
    s = d[col]

    if op in ("igual", "diferente", "contem", "em"):
        txt = s.astype(str).map(_norm)
        if op == "igual":
            m = txt == _norm(val)
        elif op == "diferente":
            m = txt != _norm(val)
        elif op == "contem":
            m = txt.str.contains(re.escape(_norm(val)), na=False)
        else:
            vals = val if isinstance(val, list) else [val]
            m = txt.isin([_norm(v) for v in vals])
        return d[m]

    is_data = pd.api.types.is_datetime64_any_dtype(s)
    conv = (lambda x: pd.to_datetime(x, errors="coerce", dayfirst=True)) if is_data else (lambda x: pd.to_numeric(x, errors="coerce"))
    serie = s if is_data else pd.to_numeric(s, errors="coerce")

    if op in ("maior", "menor"):
        ref = conv(val)
        if pd.isna(ref):
            return d
        return d[serie > ref] if op == "maior" else d[serie < ref]
    if op == "entre" and isinstance(val, list) and len(val) == 2:
        a, b = conv(val[0]), conv(val[1])
        if pd.isna(a) or pd.isna(b):
            return d
        return d[(serie >= a) & (serie <= b)]
    return d



def _colunas_exibicao(d: pd.DataFrame) -> list:
    base = [
        "CÓDIGO",
        "UNIDADE",
        "ABERTO EM",
        "EXEC. PREVISTA",
        "FINALIZAÇÃO",
        "STATUS",
        "TIPO DE MANUTENÇÃO",
        "PRIORIDADE",
        "TIPO DE FALHA",
        "PLANO DE MANUTENÇÃO",
        "CATEGORIA_NLP",
        "SINTOMA",
        "CAUSA DO DEFEITO",
        "SOLUÇÃO DO DEFEITO",
        "OBSERVAÇÃO ABERTURA",
        "SOLICITANTE"
    ]

    if "CUSTO_TOT" in d.columns and d["CUSTO_TOT"].sum() > 0:
        base.append("CUSTO_TOT")

    # Exibe os manutentores mesmo quando ainda não existem horas apontadas
    if "MO_MANUTENTORES" in d.columns:
        base.append("MO_MANUTENTORES")

    # Horas continuam condicionadas à existência de apontamentos
    if "MO_HORAS" in d.columns:
        base.append("MO_HORAS")

    for c in ["MAQUINA", "MAQ_CORRETIVAS_HISTORICO", "MAQ_DIAS_DESDE_CORRETIVA",
              "PREV_MANUTENTORES", "PREV_SITUACAO"]:
        if c in d.columns and d[c].notna().any():
            base.append(c)

    return list(dict.fromkeys(c for c in base if c in d.columns))


def _colunas_exibicao_chat(d: pd.DataFrame) -> list:
    """Colunas mostradas à IA do chat: as da tabela do painel + os dados cruzados da solicitação (SS_*)."""
    if "MANUTENTOR" in d.columns and "HORAS" in d.columns:            # fonte: mão de obra
        base = ["CÓDIGO", "UNIDADE", "MANUTENTOR", "INICIO", "TERMINO", "HORAS", "STATUS", "TIPO DE MANUTENÇÃO",
                "CATEGORIA_NLP", "SINTOMA", "SS_LOCAL"]
        return [c for c in dict.fromkeys(base) if c in d.columns]
    if "ID_SS" in d.columns:                                          # fonte: solicitações
        base = ["CODIGO_SS", "DATA_SS", "STATUS_SS", "SOLICITANTE_SS", "LOCAL_SS", "SINTOMA_SS", "PRIORIDADE_SS",
                "OBSERVACAO_SS", "CÓDIGO", "UNIDADE", "STATUS", "FINALIZAÇÃO", "MO_MANUTENTORES"]
        return [c for c in dict.fromkeys(base) if c in d.columns]
    if "MANUTENTOR_PREVISTO" in d.columns:                            # fonte: previstos
        base = ["CÓDIGO", "UNIDADE", "MANUTENTOR_PREVISTO", "APONTOU", "HORAS_DO_PREVISTO", "STATUS",
                "EXEC. PREVISTA", "FINALIZAÇÃO", "PREV_SITUACAO", "MAQUINA"]
        return [c for c in base if c in d.columns]
    if "ID_MAQUINA" in d.columns:                                     # fonte: equipamentos
        base = ["CÓDIGO", "UNIDADE", "NOME_EQUIPAMENTO", "ABERTO EM", "FINALIZAÇÃO", "STATUS",
                "TIPO DE MANUTENÇÃO", "CATEGORIA_NLP", "OBSERVAÇÃO ABERTURA", "MO_MANUTENTORES"]
        return [c for c in base if c in d.columns]
    cols = _colunas_exibicao(d)
    extras = [c for c in COLUNAS_SS_NA_OS if c in d.columns and c != "SS_QTD"]
    # só inclui as SS_* quando há OS originadas de solicitação (evita colunas vazias no prompt)
    if "SS_QTD" in d.columns and (d["SS_QTD"] > 0).any():
        cols += extras
    cols = list(dict.fromkeys(c for c in cols if c in d.columns))
    # nunca devolve lista vazia (evita erro de indexação)
    return cols or [c for c in d.columns if c not in ("TEXTO_COMPLETO",)][:12]



def registros_para_texto(d: pd.DataFrame, limite_txt: int = 400) -> str:
    """Formata cada OS como uma linha 'campo: valor | campo: valor' (datas em dd/mm/aaaa)."""
    linhas = []
    for _, row in d.iterrows():
        partes = []
        for c in d.columns:
            v = row[c]
            if pd.isna(v) or str(v).strip().upper() in ("N/A", "NAN", "NAT", ""):
                continue
            if isinstance(v, pd.Timestamp):
                v = v.strftime("%d/%m/%Y")
            elif isinstance(v, float):
                v = f"{v:.2f}"
            partes.append(f"{c}: {str(v)[:limite_txt]}")
        linhas.append("- " + " | ".join(partes))
    return "\n".join(linhas) if linhas else "(nenhum registro)"

STOPWORDS_PT = set("""
a o as os um uma uns umas de do da dos das no na nos nas em para por com sem sobre entre ate ao aos que qual quais
quanto quantos quantas quando onde como foi foram fez feita feito feitas feitos fazer ser esta estao tem temos tinha
ultima ultimo ultimas ultimos primeira primeiro mais menos maior menor ja ainda todas todos toda todo me mostre
mostra diga fale sobre existe existem houve manutencao manutencoes os.
""".split())
def extrair_termos_fallback(pergunta: str) -> list:
    """Sem IA: pega as palavras relevantes da pergunta (como alguém digitaria na pesquisa textual)."""
    palavras = re.findall(r"[a-zA-ZÀ-ÿ0-9\-]+", _norm(pergunta))
    termos = [p for p in palavras if len(p) > 2 and p not in STOPWORDS_PT]
    return termos[:4]



def perfil_conjunto(d: pd.DataFrame) -> str:
    """Resumo do conjunto de OS encontradas (para a IA analisar padrões, recorrências e custos)."""
    if d.empty:
        return "(nenhuma OS)"
    p = [f"Total de OS encontradas: {len(d)}"]

    if "ABERTO EM" in d.columns and d["ABERTO EM"].notna().any():
        p.append(f"Período das OS: {d['ABERTO EM'].min():%d/%m/%Y} até {d['ABERTO EM'].max():%d/%m/%Y}")

    for rotulo, col in [("Unidades", "UNIDADE"), ("Status", "STATUS"), ("Tipos de manutenção", "TIPO DE MANUTENÇÃO"),
                        ("Prioridades", "PRIORIDADE"), ("Categorias", "CATEGORIA_NLP"),
                        ("Planos", "PLANO DE MANUTENÇÃO"), ("Tipo de falha", "TIPO DE FALHA"),
                        ("Sintomas", "SINTOMA"), ("Causas", "CAUSA DO DEFEITO"), ("Soluções", "SOLUÇÃO DO DEFEITO")]:
        if col in d.columns:
            r = d[col].value_counts().head(8).to_dict()
            if r:
                p.append(f"{rotulo}: {r}")

    if "ANO_MES" in d.columns:
        p.append(f"OS por mês: {d['ANO_MES'].value_counts().sort_index().tail(18).to_dict()}")

    if "OBSERVAÇÃO ABERTURA" in d.columns:
        obs = d["OBSERVAÇÃO ABERTURA"].dropna().astype(str).str.replace(r"\s+", " ", regex=True).str.strip().str.lower().str.slice(0, 90)
        obs = obs[obs != ""]
        if len(obs):
            p.append(f"Relatos mais recorrentes: {obs.value_counts().head(10).to_dict()}")

    if "ATRASADA" in d.columns:
        p.append(f"OS atrasadas: {int(d['ATRASADA'].sum())}")
    if "CUSTO_TOT" in d.columns and d["CUSTO_TOT"].sum() > 0:
        p.append(f"Custo total (materiais + mão de obra externa): {formatar_moeda_br(d['CUSTO_TOT'].sum())}")
    if "TEMPO_DIAS" in d.columns and d["TEMPO_DIAS"].notna().any():
        p.append(f"Tempo médio de atendimento: {d['TEMPO_DIAS'].mean():.1f} dias")
    if "TEMPO_RESOLUCAO_DIAS" in d.columns and d["TEMPO_RESOLUCAO_DIAS"].notna().any():
        p.append(f"Tempo médio de resolução: {d['TEMPO_RESOLUCAO_DIAS'].mean():.1f} dias")
    if "MO_HORAS" in d.columns and d["MO_HORAS"].sum() > 0:
        p.append(f"Horas de mão de obra apontadas: {d['MO_HORAS'].sum():.1f} h em {int((d['MO_APONTAMENTOS'] > 0).sum())} OS")
        mn = d["MO_MANUTENTORES"].dropna().str.split("; ").explode().value_counts().head(8).to_dict()
        if mn:
            p.append(f"Manutentores que mais atuaram (nº de OS): {mn}")
    if "MAQUINA" in d.columns and d["MAQUINA"].notna().any():
        p.append(f"Equipamentos com mais OS: {d['MAQUINA'].dropna().str.split('; ').explode().value_counts().head(8).to_dict()}")
    if "PREV_SITUACAO" in d.columns and d["PREV_SITUACAO"].notna().any():
        p.append(f"Previsto x executado: {d['PREV_SITUACAO'].value_counts().to_dict()}")
    if "SS_QTD" in d.columns and (d["SS_QTD"] > 0).any():
        com = d["SS_QTD"] > 0
        p.append(f"OS originadas de solicitação (SS): {int(com.sum())} de {len(d)}")
        sol = d.loc[com, "SS_SOLICITANTE"].value_counts().head(8).to_dict()
        if sol:
            p.append(f"Solicitantes que mais abriram SS (nº de OS): {sol}")
        if d["SS_DIAS_ATE_FINALIZACAO"].notna().any():
            p.append(f"Tempo médio solicitação→finalização: {d['SS_DIAS_ATE_FINALIZACAO'].mean():.1f} dias")
    return "\n".join(p)


def perfil_fonte(d: pd.DataFrame) -> str:
    """Perfil do conjunto encontrado, conforme a fonte consultada (OS, apontamentos ou solicitações)."""
    if d.empty:
        return "(nenhum registro)"
    if "MANUTENTOR" in d.columns and "HORAS" in d.columns:            # fonte: mão de obra
        p = [f"Apontamentos: {len(d)} em {d['ID'].nunique()} OS distintas; horas totais: {d['HORAS'].sum():.1f} h"]
        top = (d.groupby("MANUTENTOR").agg(horas=("HORAS", "sum"), n_os=("ID", "nunique"))
               .sort_values("horas", ascending=False).head(8))
        p.append("Manutentores (horas / nº de OS): " + "; ".join(f"{k}: {v['horas']:.1f} h / {int(v['n_os'])} OS"
                                                                for k, v in top.iterrows()))
        for rotulo, col in [("unidade", "UNIDADE"), ("categoria", "CATEGORIA_NLP"), ("tipo de manutenção", "TIPO DE MANUTENÇÃO")]:
            if col in d.columns:
                r = d.groupby(col)["HORAS"].sum().sort_values(ascending=False).head(8).round(1)
                if len(r):
                    p.append(f"Horas por {rotulo}: {r.to_dict()}")
        if "ANO_MES" in d.columns:
            p.append(f"Horas por mês do apontamento: {d.groupby('ANO_MES')['HORAS'].sum().round(1).tail(18).to_dict()}")
        return "\n".join(p)
    if "ID_SS" in d.columns:                                          # fonte: solicitações
        vinc = int(d["VINCULADA"].sum()) if "VINCULADA" in d.columns else None
        p = [f"Solicitações: {len(d)}" + (f" (com OS vinculada: {vinc})" if vinc is not None else "")]
        for rotulo, col in [("Solicitantes", "SOLICITANTE_SS"), ("Locais/equipamentos", "LOCAL_SS"),
                            ("Sintomas", "SINTOMA_SS"), ("Status da SS", "STATUS_SS"), ("Unidades", "UNIDADE"),
                            ("Categorias da OS", "CATEGORIA_NLP")]:
            if col in d.columns:
                vc = d[col].dropna().value_counts().head(8)
                if len(vc):
                    p.append(f"{rotulo} (mais frequentes): {vc.to_dict()}")
        if "ANO_MES" in d.columns:
            p.append(f"Solicitações por mês: {d['ANO_MES'].value_counts().sort_index().tail(18).to_dict()}")
        if "SS_DIAS_ATE_FINALIZACAO" in d.columns and d["SS_DIAS_ATE_FINALIZACAO"].notna().any():
            p.append(f"Dias médios da solicitação até a finalização da OS: {d['SS_DIAS_ATE_FINALIZACAO'].mean():.1f}")
        return "\n".join(p)
    if "MANUTENTOR_PREVISTO" in d.columns or "ID_MAQUINA" in d.columns:
        col = "MANUTENTOR_PREVISTO" if "MANUTENTOR_PREVISTO" in d.columns else "NOME_EQUIPAMENTO"
        top = d.groupby(col)["ID"].nunique().sort_values(ascending=False).head(10).to_dict()
        return f"OS distintas: {d['ID'].nunique()}\nOS por {col}: {top}"
    return perfil_conjunto(d)


COLUNAS_DATA_PADRAO = ["FINALIZAÇÃO", "ABERTO EM", "EXEC. PREVISTA"]

def executar_plano(d: pd.DataFrame, plano: dict, fontes=None):
    """Executa o plano com pandas. Retorna (df_filtrado, tabela_resultado, descricao, modo, aviso)."""
    desc, aviso = [], ""
    modo = plano.get("modo") if plano.get("modo") in ("listar", "agregar") else "agregar"
    fonte = plano.get("fonte") if plano.get("fonte") in (fontes or {}) else "os"
    if fonte != "os":
        d = fontes[fonte]
        desc.append(f"fonte: {FONTES_CHAT_ROTULO.get(fonte, fonte)}")

    # ---- 1) Busca de texto: conceitos em E, sinônimos em OU (sem acentos) ----
    grupos = plano.get("busca_todas") or []
    if plano.get("busca_texto"):
        grupos = list(grupos) + [plano["busca_texto"]]
    padroes, rotulos = [], []
    for g in grupos:
        if isinstance(g, str):
            g = [g]
        termos = [_norm(x) for x in g if str(x).strip()]
        if termos:
            padroes.append("|".join(re.escape(t) for t in termos))
            rotulos.append(" / ".join(termos))

    col_txt = "TEXTO_COMPLETO" if "TEXTO_COMPLETO" in d.columns else "TEXTO_BUSCA"
    d0 = d
    for pad, rot in zip(padroes, rotulos):
        antes = len(d)
        d = d[d[col_txt].str.contains(pad, na=False)]
        desc.append(f"contém [{rot}] ({antes} → {len(d)})")

    # Nenhuma OS tem TODOS os conceitos: informa e mostra apenas correspondência parcial (rotulada)
    if padroes and d.empty:
        contagens = {rot: int(d0[col_txt].str.contains(pad, na=False).sum()) for pad, rot in zip(padroes, rotulos)}
        aviso = (f"NENHUMA OS contém TODOS os conceitos pedidos {rotulos}. "
                 f"Quantidade de OS que contém cada conceito isoladamente: {contagens}.")
        score = sum(d0[col_txt].str.contains(pad, na=False).astype(int) for pad in padroes)
        melhor = int(score.max()) if len(score) else 0
        if melhor > 0:
            d = d0[score == melhor]
            aviso += (f" Os registros abaixo são CORRESPONDÊNCIA PARCIAL (contêm {melhor} de {len(padroes)} conceitos) "
                      f"e NÃO atendem a pergunta por completo.")

    # ---- 2) Filtros estruturados (se um filtro zerar o resultado, é ignorado e avisado) ----
    for f in plano.get("filtros", []) or []:
        novo = _aplicar_filtro(d, f)
        if novo.empty and not d.empty:
            aviso += f" O filtro {f.get('coluna')} {f.get('op')} {f.get('valor')} não encontrou nenhuma OS e foi ignorado."
            desc.append(f"{f.get('coluna')} {f.get('op')} {f.get('valor')} (IGNORADO: zerava o resultado)")
            continue
        desc.append(f"{f.get('coluna')} {f.get('op')} {f.get('valor')} ({len(d)} → {len(novo)})")
        d = novo

    d = d.copy()
    try:
        limite = int(plano.get("limite") or (5 if modo == "listar" else 15))
    except Exception:
        limite = 5 if modo == "listar" else 15
    limite = max(1, min(limite, 30))
    ascendente = (plano.get("ordem") == "asc")

    # ---- 3a) Modo LISTAR: registros ordenados por data ----
    if modo == "listar":
        col_ord = plano.get("ordenar_por")
        prefixo = {"mao_de_obra": ["INICIO"], "solicitacoes": ["DATA_SS"]}.get(fonte, [])
        candidatas = ([col_ord] if col_ord in d.columns else []) + [c for c in prefixo if c in d.columns] \
            + [c for c in COLUNAS_DATA_PADRAO if c in d.columns]
        col_ord = next((c for c in candidatas
                        if pd.api.types.is_datetime64_any_dtype(d[c]) and d[c].notna().any()), None)
        if col_ord:
            d = d.sort_values(col_ord, ascending=ascendente, na_position="last")
            desc.append(f"ordenado por {col_ord} ({'crescente' if ascendente else 'decrescente'})")
        tabela = d[_colunas_exibicao_chat(d)].head(max(limite, 8))
        return d, tabela, desc, modo, aviso

    # ---- 3b) Modo AGREGAR ----
    metrica = plano.get("metrica") or "contagem"
    colm = plano.get("coluna_metrica")
    grupos_col = [g for g in (plano.get("agrupar_por") or []) if g in d.columns][:2]

    if metrica == "contagem_os" and "ID" in d.columns:
        if grupos_col:
            res = (d.groupby(grupos_col)["ID"].nunique().reset_index(name="QUANTIDADE_OS")
                   .sort_values("QUANTIDADE_OS", ascending=ascendente))
        else:
            res = pd.DataFrame({"QUANTIDADE_OS": [d["ID"].nunique()]})
    elif metrica != "contagem" and colm in d.columns:
        d[colm] = pd.to_numeric(d[colm], errors="coerce")
        func = {"soma": "sum", "media": "mean", "max": "max", "min": "min"}.get(metrica, "sum")
        if grupos_col:
            res = d.groupby(grupos_col)[colm].agg(func).reset_index().sort_values(colm, ascending=ascendente)
        else:
            res = pd.DataFrame({f"{metrica.upper()}_{colm}": [getattr(d[colm], func)()]})
    else:
        if grupos_col:
            res = d.groupby(grupos_col).size().reset_index(name="QUANTIDADE").sort_values("QUANTIDADE", ascending=ascendente)
        else:
            res = pd.DataFrame({"QUANTIDADE": [len(d)]})

    if grupos_col and grupos_col[0] == "ANO_MES":
        res = res.sort_values(grupos_col[0])
    return d, res.head(limite if grupos_col else 1), desc, modo, aviso

def buscar_linhas_relevantes(d: pd.DataFrame, pergunta: str, k: int = 15) -> pd.DataFrame:
    """TF-IDF: retorna as k OS mais parecidas com a pergunta (usado só no modo agregar)."""
    if d.empty:
        return d
    base = d["TEXTO_COMPLETO"] if "TEXTO_COMPLETO" in d.columns else d.iloc[:, 0].astype(str)
    try:
        vec = TfidfVectorizer(max_features=3000, ngram_range=(1, 2), sublinear_tf=True)
        X = vec.fit_transform(base.astype(str))
        q = vec.transform([_norm(pergunta)])
        scores = (X @ q.T).toarray().ravel()
        idx = [i for i in np.argsort(scores)[::-1][:k] if scores[i] > 0]
        return d.iloc[idx] if idx else d.head(k)
    except Exception:
        return d.head(k)

def responder_pergunta_livre_com_todo_arquivo(pergunta_usuario: str, df: pd.DataFrame,
                                              api_key: str, historico=None, termo_busca=None, df_ap=None, df_ss=None):
    """Pesquisa como a Pesquisa Textual e responde com inteligência.
    Retorna (resposta_texto, tabela_de_OS_encontradas_ou_None, resumo_da_busca)."""
    if not api_key:
        return "⚠️ Chave da Groq não configurada! Insira sua chave na barra lateral.", None, ""
    try:
        client = Groq(api_key=api_key)
    except Exception as e:
        return f"❌ Erro ao inicializar o cliente Groq: {e}", None, ""

    modelo = obter_modelo_chat(client)

    try:
        d = preparar_df_chat(df)
        fontes = montar_fontes_chat(d, df_ap, df_ss)
        esquema = descrever_esquemas(d, fontes)
        stats_globais = montar_estatisticas_globais(d, df_ap, topo=5)

        plano = planejar_consulta(client, modelo, pergunta_usuario, esquema, historico)

        if termo_busca and termo_busca.strip():
            # Termo manual: pesquisa exatamente como na aba Pesquisa Textual
            plano["busca_todas"] = [[termo_busca.strip()]]
            plano.pop("busca_texto", None)
            if plano.get("modo") not in ("listar", "agregar"):
                plano["modo"] = "listar"
        elif (not plano.get("busca_todas") and not plano.get("busca_texto") and not plano.get("filtros")
              and not plano.get("agrupar_por") and (plano.get("metrica") or "contagem") == "contagem"):
            # Plano vazio/falhou: usa as palavras da pergunta como termos de pesquisa
            kws = extrair_termos_fallback(pergunta_usuario)
            if kws:
                plano["busca_todas"] = [[k] for k in kws]
                plano["modo"] = "listar"

        d_filtrado, tabela, desc_filtros, modo, aviso = executar_plano(d, plano, fontes)
        fonte_nome = plano.get("fonte") if plano.get("fonte") in fontes else "os"
    except Exception as e:
        return f"❌ Erro ao processar os dados: {e}", None, ""

    busca_aplicada = any(x.startswith("contém") for x in desc_filtros)
    unid = FONTES_CHAT_ROTULO.get(fonte_nome, "OS")
    filtros_txt = "; ".join(desc_filtros) if desc_filtros else "nenhum"

    # Orçamento (em caracteres) de cada bloco do prompt, por nível. O nível sobe se a Groq recusar por tamanho (413/ITPM).
    ORCAMENTOS = [
        dict(stats=3500, perfil=2500, dados=4500, hist=1200, linhas=10, campo=150, tabela=30),
        dict(stats=1800, perfil=1300, dados=2500, hist=500, linhas=6, campo=100, tabela=15),
        dict(stats=700, perfil=600, dados=1200, hist=0, linhas=3, campo=80, tabela=8),
    ]

    def _cortar(txt: str, limite: int) -> str:
        """Corta o texto em fronteira de linha para caber no orçamento."""
        txt = txt or ""
        if len(txt) <= limite:
            return txt
        corte = txt[:limite]
        if "\n" in corte:
            corte = corte[:corte.rindex("\n")]
        return corte + "\n(… resumo truncado por limite de tamanho)"

    def _montar_prompt(nivel: int) -> str:
        orc = ORCAMENTOS[nivel]
        hist_txt = ""
        if orc["hist"]:
            hist_txt = _cortar("\n".join(f"{m['role']}: {m['content'][:300]}" for m in (historico or [])[-4:]), orc["hist"])
        stats = stats_globais if nivel == 0 else montar_estatisticas_globais(d, df_ap, topo=3 if nivel == 1 else 2)

        bloco_busca = f"""=== BUSCA REALIZADA (mesma lógica da Pesquisa Textual) ===
Critérios: {filtros_txt}
Fonte consultada: {FONTES_CHAT_DESC.get(fonte_nome, 'OS')}
Registros encontrados ({unid}): {len(d_filtrado)}
{('ATENÇÃO: ' + aviso) if aviso else ''}"""

        bloco_perfil = ""
        if busca_aplicada:
            bloco_perfil = f"\n=== PERFIL DOS REGISTROS ENCONTRADOS ===\n{_cortar(perfil_fonte(d_filtrado), orc['perfil'])}\n"

        if modo == "listar":
            reg = registros_para_texto(tabela.head(orc["linhas"]), limite_txt=orc["campo"])
            bloco_dados = f"""=== REGISTROS (ordenados; o PRIMEIRO é o mais recente quando a ordem é decrescente) ===
{_cortar(reg, orc['dados'])}"""
            regras_extra = """- Para "última/mais recente", baseie-se no PRIMEIRO registro: cite código da OS, datas, status, setor/máquina e o que foi feito (observações). Para "primeira", use a ordem crescente.
- Para perguntas analíticas (problemas recorrentes, causas, custos, tendência, recomendações), use o PERFIL DAS OS ENCONTRADAS e os registros, identifique padrões e dê recomendações práticas.
- Mencione brevemente quantas OS foram encontradas no total."""
        else:
            amostra = buscar_linhas_relevantes(d_filtrado, pergunta_usuario, k=min(15, orc["linhas"]))
            amostra_txt = (registros_para_texto(amostra[_colunas_exibicao_chat(amostra)], limite_txt=min(250, orc["campo"]))
                           if len(amostra) else "(nenhuma OS correspondente)")
            tab_txt = tabela.head(orc["tabela"]).to_string(index=False)
            bloco_dados = f"""=== RESULTADO EXATO DA CONSULTA (calculado com pandas; fonte mais confiável para números) ===
{_cortar(tab_txt, orc['dados'] // 2)}

=== OS MAIS RELEVANTES PARA A PERGUNTA ({len(amostra)} de {len(d_filtrado)}) ===
{_cortar(amostra_txt, orc['dados'] // 2)}"""
            regras_extra = """- Use os números do "RESULTADO EXATO" para contagens, somas e médias; não recalcule nem invente valores.
- Depois dos números, acrescente uma breve análise (o que chama atenção, possíveis causas, recomendação) quando fizer sentido."""

        return f"""Você é um analista sênior de gestão de manutenção. Responda SOMENTE com base nos dados abaixo.

=== ESTATÍSTICAS GLOBAIS DA BASE ===
{_cortar(stats, orc['stats'])}

{bloco_busca}
{bloco_perfil}
{bloco_dados}

=== CONVERSA RECENTE ===
{hist_txt or '(início da conversa)'}

REGRAS:
{regras_extra}
- Se houver ATENÇÃO dizendo que nenhuma OS atende todos os critérios, diga isso com clareza no início; só depois, se útil, cite os registros parciais como aproximação, deixando claro que NÃO são exatamente o que foi perguntado.
- Valores monetários em formato brasileiro (R$ 1.234,56).
- Se a informação não estiver nos dados, diga claramente que não foi possível encontrar. Nunca invente.
- Seja objetivo e use tabela Markdown quando houver ranking ou comparação.
- Responda em português.

PERGUNTA: {pergunta_usuario}"""

    evidencia = (d_filtrado[_colunas_exibicao_chat(d_filtrado)].head(500)
                 if (busca_aplicada or modo == "listar") else tabela)
    resumo = f"{filtros_txt} → {len(d_filtrado)} {unid}" if desc_filtros else f"{len(d_filtrado)} {unid}"

    ultimo_erro = None
    for nivel in range(len(ORCAMENTOS)):
        try:
            resp = client.chat.completions.create(
                messages=[{"role": "user", "content": _montar_prompt(nivel)}],
                model=modelo,
                temperature=0.15,
                max_tokens=1000,
            )
            return resp.choices[0].message.content, evidencia, resumo
        except Exception as e:
            ultimo_erro = e
            msg = str(e).lower()
            # 413 / limite de tokens por minuto: tenta de novo com um prompt menor
            if (nivel < len(ORCAMENTOS) - 1
                    and any(k in msg for k in ("413", "request too large", "rate_limit", "tokens per minute", "itpm"))):
                m_esp = re.search(r"try again in (?:(\d+)m)?\s*(\d+(?:\.\d+)?)s", str(e))
                espera = min(25.0, int(m_esp.group(1) or 0) * 60 + float(m_esp.group(2))) if m_esp else 2.0
                time.sleep(espera)
                continue
            break
    return f"❌ Erro ao responder pergunta: {ultimo_erro}", None, resumo


def extrair_dados_tabela_markdown(relatorio_texto: str):
    """Extrai a primeira tabela Markdown do relatório (categoria + frequência) como Series, ou None."""
    try:
        linhas, dentro = [], False
        for l in relatorio_texto.splitlines():
            l = l.strip()
            if l.startswith("|"):
                linhas.append(l)
                dentro = True
            elif dentro:
                break
        if len(linhas) < 3:
            return None

        def celulas(l):
            return [c.strip().strip("*").strip() for c in l.strip("|").split("|")]

        cab = celulas(linhas[0])
        corpo = [celulas(l) for l in linhas[1:] if not re.fullmatch(r"[\s|:\-]+", l)]
        idx_freq = next((i for i, c in enumerate(cab)
                         if any(k in c.lower() for k in ["frequência", "frequencia", "ocorrência", "ocorrencia", "quantidade"])),
                        len(cab) - 1)
        idx_cat = 0 if idx_freq != 0 else 1
        dados = {}
        for r in corpo:
            if len(r) <= max(idx_freq, idx_cat):
                continue
            m = re.search(r"\d+", r[idx_freq])
            if m and r[idx_cat]:
                dados[r[idx_cat]] = dados.get(r[idx_cat], 0) + float(m.group())
        if not dados:
            return None
        return pd.Series(dados, name="Frequência")
    except Exception:
        return None


# ==========================================
# AUXILIARES VISUAIS (tema, KPIs, gráficos)
# ==========================================
PALETA = {
    "azul": "#60A5FA", "azul_claro": "#38BDF8", "verde": "#34D399",
    "laranja": "#FBBF24", "vermelho": "#F87171", "roxo": "#A78BFA",
    "teal": "#2DD4BF", "cinza": "#94A3B8",
}
COR_STATUS = {
    "Concluídas": "#34D399",
    "Programadas": "#60A5FA",
    "Pendentes / Abertas": "#F87171",
    "Canceladas": "#64748B",
}
CFG_PLOT = {"displayModeBar": False, "scrollZoom": False}
def moeda_curta(v):
    v = float(v or 0)
    if abs(v) >= 1e6:
        return f"R$ {v / 1e6:.1f} mi".replace(".", ",")
    if abs(v) >= 1e3:
        return f"R$ {v / 1e3:.1f} mil".replace(".", ",")
    return formatar_moeda_br(v)

def calcular_conformidade(n_conc, n_pend):
    """Conformidade = finalizadas ÷ (finalizadas + pendentes) × 100.
    Programadas e canceladas ficam fora do cálculo."""
    base = n_conc + n_pend
    return n_conc / base * 100 if base else np.nan

def estilizar(fig, altura=340, legenda=True):
    """Tema único para todos os gráficos (escuro, executivo, pt-BR)."""
    fig.update_layout(
        template="plotly_dark", height=altura,
        margin=dict(t=20, b=10, l=10, r=10),
        font=dict(family="Inter, Segoe UI, sans-serif", size=12, color="#CBD5E1"),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        separators=",.", showlegend=legenda,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title_text="",
                    font=dict(color="#CBD5E1")),
        hoverlabel=dict(bgcolor="#16213A", bordercolor="#334155",
                        font=dict(size=12, color="#E2E8F0")),
    )
    fig.update_xaxes(showgrid=False, fixedrange=True, linecolor="#334155",
                     tickfont=dict(color="#94A3B8"), title_font=dict(color="#94A3B8"))
    fig.update_yaxes(gridcolor="#1F2A44", fixedrange=True, zeroline=False,
                     tickfont=dict(color="#94A3B8"), title_font=dict(color="#94A3B8"))
    return fig

def mostrar(fig, key=None, selecionavel=False):
    kw = dict(config=CFG_PLOT, theme=None)
    if key:
        kw["key"] = key
    if selecionavel:
        kw["on_select"] = "rerun"
    try:
        return st.plotly_chart(fig, width="stretch", **kw)
    except TypeError:
        return st.plotly_chart(fig, use_container_width=True, **kw)

def secao(titulo):
    st.markdown(f'<div class="section-title">{titulo}</div>', unsafe_allow_html=True)

def titulo_grafico(titulo, nota=""):
    st.markdown(f'<div class="chart-title">{titulo}</div>', unsafe_allow_html=True)
    if nota:
        st.markdown(f'<div class="chart-note">{nota}</div>', unsafe_allow_html=True)

def _programadas_vencidas(d):
    """OS com status Programada cuja execução prevista é anterior à data atual (a de hoje ainda está no prazo)."""
    hoje = pd.Timestamp.today().normalize()
    return (d["STATUS_GRUPO"] == "Programadas") & (d["EXEC. PREVISTA"] < hoje)


def card_kpi(titulo, valor, cor, sub="", delta=None, inverso=False):
    """delta em %. inverso=True => subir é ruim (ex.: custo, volume de OS)."""
    chip = ""
    if delta is not None and not pd.isna(delta):
        bom = (delta <= 0) if inverso else (delta >= 0)
        seta = "▲" if delta > 0 else ("▼" if delta < 0 else "■")
        cor_d = "#34D399" if bom else "#F87171"
        txt = f"{abs(delta):.1f}".replace(".", ",")
        chip = f'<span class="kpi-delta" style="color:{cor_d};">{seta} {txt}% vs mês ant.</span>'
    return (f'<div class="kpi-card" style="border-left-color:{cor};">'
            f'<div class="kpi-title">{titulo}</div>'
            f'<div class="kpi-value" style="color:{cor};">{valor}</div>'
            f'<div class="kpi-sub">{sub}{chip}</div></div>')

def grade_kpis(cards):
    """Organiza os cards numa grade simétrica (linhas completas, mesma largura/altura)."""
    n = len(cards)
    cols = next((c for c in (7, 6, 5, 4, 3) if n % c == 0), min(n, 5) or 1)
    cols_sm = 2 if n % 2 == 0 else (3 if n % 3 == 0 else 2)
    return (f'<div class="kpi-wrap"><div class="kpi-grid" style="--cols:{cols};--cols-sm:{cols_sm};">'
            + "".join(cards) + '</div></div>')

def _fmt_int(n):
    return f"{int(n):,}".replace(",", ".")

def _fmt_pct(v):
    return "—" if pd.isna(v) else f"{v:.1f}%".replace(".", ",")

def _mostrar_tabela(df_tab, cfg):
    try:
        st.dataframe(df_tab, width="stretch", hide_index=True, column_config=cfg)
    except TypeError:
        st.dataframe(df_tab, use_container_width=True, hide_index=True, column_config=cfg)

def _barras_horizontais(nomes, series, altura, empilhar=False, sufixo=None, meta=None):
    """series = lista de (nome_serie, valores, cor). Retorna a figura já estilizada."""
    fig = go.Figure()
    for nome_s, valores, cor in series:
        kw = {}
        if not empilhar:
            kw = dict(text=[(f"{v:.1f}%".replace(".", ",") if sufixo == "%" else _fmt_int(v)) for v in valores],
                      textposition="outside", cliponaxis=False)
        fig.add_bar(x=valores, y=nomes, name=nome_s, orientation="h", marker_color=cor, **kw)
    if empilhar:
        fig.update_layout(barmode="stack")
    if meta is not None:
        fig.add_vline(x=meta, line_dash="dash", line_color="#F1F5F9", line_width=2)
    estilizar(fig, altura, legenda=empilhar)
    fig.update_yaxes(automargin=True, title_text="")
    fig.update_xaxes(showgrid=True, gridcolor="#1F2A44")
    if sufixo == "%":
        fig.update_xaxes(range=[0, 115], ticksuffix="%")
    return fig

def _lider(serie):
    s = serie.dropna()
    if s.empty:
        return None
    vc = s.value_counts()
    return vc.index[0], int(vc.iloc[0])


TEM_CUSTO = False   # ligado quando o CSV traz colunas de custo (o CSV atual não traz)
TEM_MO = False      # ligado quando a base MaoDeObra.csv foi carregada e ligada às OS
CORES_SEQ = px.colors.qualitative.Set2


def abreviar(txt, n=52):
    txt = re.sub(r"\s+", " ", str(txt)).strip()
    return txt if len(txt) <= n else txt[:n - 1] + "…"


def _fmt_horas(h, casas=0):
    try:
        h = float(h)
    except Exception:
        return "—"
    if pd.isna(h):
        return "—"
    txt = f"{h:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{txt} h"


def _manutentores_de(d):
    """Conjunto de manutentores que atuaram nas OS de `d` (coluna MO_MANUTENTORES = 'A; B; C')."""
    if "MO_MANUTENTORES" not in d.columns:
        return set()
    nomes = set()
    for s in d["MO_MANUTENTORES"].dropna():
        nomes.update(x for x in str(s).split("; ") if x)
    return nomes


def solicitante_efetivo(d):
    """Solicitante de cada OS: coluna da OS; se vazia, cai para o solicitante da SS vinculada."""
    s = d["SOLICITANTE"] if "SOLICITANTE" in d.columns else pd.Series(np.nan, index=d.index)
    if "SS_SOLICITANTE" in d.columns:
        s = s.fillna(d["SS_SOLICITANTE"])
    return s


def opcoes_manutentores(d):
    """Quem apontou horas OU estava previsto (nomes que só diferem em acento aparecem uma vez)."""
    nomes = _manutentores_de(d)
    if "PREV_MANUTENTORES" in d.columns:
        vistos = {_norm(n) for n in nomes}
        for n in sorted(d["PREV_MANUTENTORES"].dropna().str.split("; ").explode().unique()):
            if _norm(n) not in vistos:
                nomes.add(n)
                vistos.add(_norm(n))
    return sorted(nomes)


def opcoes_solicitantes(d):
    return sorted(solicitante_efetivo(d).dropna().astype(str).unique())


def filtrar_manut_solic(d, manutentores=None, solicitantes=None):
    """Filtra as OS por manutentor (basta UM dos selecionados ter apontado OU estar previsto) e/ou solicitante.
    Listas vazias = sem filtro."""
    if manutentores:
        alvo = {_norm(n) for n in manutentores}
        mask = pd.Series(False, index=d.index)
        for col in ("MO_MANUTENTORES", "PREV_MANUTENTORES"):
            if col in d.columns:
                mask |= d[col].fillna("").map(lambda s: bool(alvo & {_norm(x) for x in str(s).split("; ") if x}))
        d = d[mask]
    if solicitantes:
        d = d[solicitante_efetivo(d).isin(set(solicitantes))]
    return d.copy()


def resumo_mo(d):
    """Indicadores de mão de obra de um conjunto de OS (já agregadas por OS)."""
    com = d[d["MO_APONTAMENTOS"] > 0]
    conc = d[d["STATUS_GRUPO"] == "Concluídas"]
    sem = int((conc["MO_APONTAMENTOS"] == 0).sum())
    return {"horas": float(d["MO_HORAS"].sum()), "os_com": len(com),
            "h_os": float(com["MO_HORAS"].mean()) if len(com) else np.nan,
            "manut": len(_manutentores_de(d)), "conc_sem": sem,
            "cobertura": (1 - sem / len(conc)) * 100 if len(conc) else np.nan}


def cards_mao_de_obra(d):
    """4 cards de KPI de mão de obra (dashboard e painel das unidades)."""
    r = resumo_mo(d)
    return [
        card_kpi("Horas de mão de obra", _fmt_horas(r["horas"]), PALETA["teal"],
                 f"em {_fmt_int(r['os_com'])} OS com apontamento"),
        card_kpi("Horas médias por OS", _fmt_horas(r["h_os"], 1), PALETA["azul_claro"], "só OS com apontamento"),
        card_kpi("Manutentores", _fmt_int(r["manut"]), PALETA["roxo"], "atuaram nas OS do período"),
        card_kpi("Cobertura de apontamento", _fmt_pct(r["cobertura"]),
                 PALETA["verde"] if r["conc_sem"] == 0 else PALETA["laranja"],
                 f"{_fmt_int(r['conc_sem'])} concluídas sem mão de obra"),
    ]


def gerar_destaques(d: pd.DataFrame, col_foco=None) -> list:
    """Frases automáticas para leitura rápida da diretoria."""
    itens, total = [], len(d)
    if total and d["CATEGORIA_NLP"].notna().any():
        top = d["CATEGORIA_NLP"].value_counts()
        itens.append(f"🏷️ Categoria líder: <b>{_esc(str(top.index[0]))}</b> ({top.iloc[0] / total * 100:.0f}% das OS)")
    if col_foco and col_foco in d.columns and d[col_foco].notna().any():
        top = d[col_foco].value_counts()
        itens.append(f"🏢 Maior demanda: <b>{_esc(abreviar(top.index[0], 60))}</b> ({top.iloc[0]} OS)")
    if d["MES_REF"].notna().any():
        m = d["MES_REF"].value_counts().idxmax()
        itens.append(f"📅 Mês de pico: <b>{m:%m/%Y}</b>")
    pend = d[d["STATUS_GRUPO"] == "Pendentes / Abertas"]
    n30 = int((pend["IDADE_DIAS"] > 30).sum())
    if n30:
        itens.append(f"⏳ <b>{n30}</b> OS pendentes há mais de 30 dias")
    n_atr = int(d["ATRASADA"].sum())
    if n_atr:
        itens.append(f"🚨 <b>{n_atr}</b> OS pendentes atrasadas (execução prevista vencida)")
    if d["CUSTO_TOT"].sum() > 0:
        c = d.groupby("CATEGORIA_NLP")["CUSTO_TOT"].sum().sort_values(ascending=False)
        itens.append(f"💰 Maior custo: <b>{_esc(str(c.index[0]))}</b> ({moeda_curta(c.iloc[0])})")
    return itens[:6]


def _sel_pareto():
    v = st.session_state.get("select_item_pareto_direto", "")
    st.session_state["item_pareto_ativo"] = None if str(v).startswith("--") else v


def _fechar_pareto():
    st.session_state["item_pareto_ativo"] = None
    st.session_state["select_item_pareto_direto"] = "-- Ou selecione o item aqui --"


def _limpar_pareto_ao_trocar_eixo():
    st.session_state["item_pareto_ativo"] = None
    st.session_state["select_item_pareto_direto"] = "-- Ou selecione o item aqui --"


# ==========================================
# NAVEGAÇÃO ENTRE ABAS
# ==========================================
def desenhar_navegacao():
    if "aba_ativa" not in st.session_state:
        st.session_state.aba_ativa = "dash"
    ativa = st.session_state.aba_ativa

    # (chave, rótulo, limpa pesquisa/relatório ao entrar?)
    itens = [
        ("dash", "📊 Dashboard Geral", True),
        ("unidades", "🏢 Todas as Unidades", True),
       # ("busca", "🔍 Pesquisa & Relatórios", False),
       # ("nlp", "🏷️ Classificação (NLP)", True),
        ("chat", "💬 Chat Inteligente", True),
    ]
    with st.container(key="nav_abas"):
        colunas = st.columns(len(itens))
        for col, (chave, rotulo, limpar) in zip(colunas, itens):
            with col:
                if st.button(rotulo, key=f"nav_{chave}", use_container_width=True,
                             type="primary" if ativa == chave else "secondary"):
                    st.session_state.aba_ativa = chave
                    if limpar:
                        st.session_state.termo_pesquisa = ""
                        if "relatorio_gerado" in st.session_state:
                            del st.session_state.relatorio_gerado
                    st.rerun()


# ==========================================
# PAINEL GERAL DE UNIDADES (CONSULTA GERAL) — unidades vindas da coluna `unidade`
# ==========================================
META_CONFORMIDADE = 85
LIMITE_ATENCAO = 60
CSS_PAINEL = """
<style>
/* Cartão de unidade: altura mínima fixa + rodapé colado embaixo → todos os cards da linha ficam alinhados */
.un-card { background: var(--surface); border: 1px solid var(--border); border-top: 4px solid #60A5FA;
    border-radius: 14px; padding: 14px 16px 12px; margin-bottom: 6px; box-shadow: 0 2px 8px rgba(0,0,0,.35);
    min-height: 23rem; display: flex; flex-direction: column; box-sizing: border-box; }
.un-card:hover { background: var(--surface-2); }
.un-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; min-height: 2.5rem; }
.un-name { font-weight: 700; font-size: .98rem; color: #F1F5F9; line-height: 1.25;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; word-break: break-word; }
.un-badge { font-size: .68rem; font-weight: 700; border: 1px solid; border-radius: 999px;
    padding: 2px 10px; white-space: nowrap; }
.un-conf { font-size: 2rem; font-weight: 800; line-height: 1.1; margin-top: 8px; }
.un-conf small { font-size: .7rem; font-weight: 600; color: var(--muted); letter-spacing: .06em;
    text-transform: uppercase; margin-left: 6px; }
.un-bar { display: flex; height: 8px; border-radius: 999px; overflow: hidden; background: #1F2A44; margin: 8px 0 12px; }
.un-bar span { display: block; height: 100%; }
.un-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
.un-tile { background: rgba(255,255,255,.035); border: 1px solid var(--border); border-radius: 8px; padding: 6px 8px; min-width: 0; }
.un-ml { font-size: .62rem; letter-spacing: .05em; text-transform: uppercase; color: var(--muted); font-weight: 600;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.un-mv { font-size: 1rem; font-weight: 700; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.un-foot { margin-top: auto; padding-top: 8px; border-top: 1px solid var(--border);
    font-size: .76rem; color: var(--muted); line-height: 1.55; }
.un-foot div { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.un-foot b { color: var(--text-2); }
.un-grid + .un-foot { margin-top: 12px; }
.un-empty { margin: 10px 0 0; font-size: .82rem; color: var(--muted); flex: 1; }
/* Card inteiro clicável (o clique é ligado por JS abaixo; sem JS, o botão "Abrir dashboard" continua visível) */
[class*="st-key-cardun_"] { gap: 0 !important; cursor: pointer; margin-bottom: 14px; }
[class*="st-key-cardun_"]:hover .un-card { background: var(--surface-2); border-color: var(--accent);
    box-shadow: 0 8px 20px rgba(0,0,0,.5); }
body.cards-js [class*="st-key-cardun_"] [data-testid="stElementContainer"]:has(button),
body.cards-js [class*="st-key-cardun_"] .element-container:has(button) { display: none !important; }
.un-legenda { display: flex; flex-wrap: wrap; gap: 14px; font-size: .8rem; color: var(--muted); margin: 4px 0 12px; }
.un-legenda i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px; }
/* Cabeçalho de grupo (quando "Agrupar por situação" está ligado) */
.un-grupo { display: flex; align-items: center; gap: 10px; margin: 18px 0 10px; padding-bottom: 6px;
    border-bottom: 1px solid var(--border); font-weight: 700; color: #F1F5F9; font-size: 1rem; }
.un-grupo i { width: 12px; height: 12px; border-radius: 4px; display: inline-block; }
.un-grupo .n { font-size: .75rem; font-weight: 700; color: var(--muted); background: var(--surface-2);
    border: 1px solid var(--border); border-radius: 999px; padding: 1px 10px; }
</style>
"""
def _situacao(total, conf):
    if total == 0 or pd.isna(conf):
        return "Sem OS no período", PALETA["cinza"]
    if conf >= META_CONFORMIDADE:
        return "Dentro da meta", PALETA["verde"]
    if conf >= LIMITE_ATENCAO:
        return "Atenção", PALETA["laranja"]
    return "Crítico", PALETA["vermelho"]



def _metricas_unidade(d):
    hoje = pd.Timestamp.today().normalize()
    total = len(d)
    cont = d["STATUS_GRUPO"].value_counts()
    n_conc = int(cont.get("Concluídas", 0))
    n_prog = int(cont.get("Programadas", 0))
    n_pend = int(cont.get("Pendentes / Abertas", 0))
    n_canc = int(cont.get("Canceladas", 0))

    pend = d[d["STATUS_GRUPO"] == "Pendentes / Abertas"]
    pend30 = int(((hoje - pend["ABERTO EM"]).dt.days > 30).sum()) if not pend.empty else 0

    conf = calcular_conformidade(n_conc, n_pend)
    tempo = d["TEMPO_DIAS"].mean() if total and d["TEMPO_DIAS"].notna().any() else np.nan
    ultima = d["ABERTO EM"].max() if total else pd.NaT
    sit, cor = _situacao(total, conf)
    com_mo = d[d["MO_APONTAMENTOS"] > 0] if "MO_APONTAMENTOS" in d.columns else d.iloc[0:0]
    horas = float(d["MO_HORAS"].sum()) if "MO_HORAS" in d.columns else 0.0
    h_os = float(com_mo["MO_HORAS"].mean()) if len(com_mo) else np.nan
    n_manut = len(_manutentores_de(d))

    return {
        "total": total, "conc": n_conc, "prog": n_prog, "pend": n_pend, "canc": n_canc,
        "pend30": pend30, "conf": conf, "tempo": tempo,
        "atras": int(d["ATRASADA"].sum()),
        "mat": float(d["CUSTO_MAT"].sum()), "moe": float(d["CUSTO_MOE"].sum()),
        "custo": float(d["CUSTO_TOT"].sum()),
        "setor": _lider(d["CATEGORIA_NLP"]), "tipo": _lider(d["TIPO DE MANUTENÇÃO"]),
        "ultima": ultima, "sit": sit, "cor": cor,
        "horas": horas, "h_os": h_os, "manut": n_manut,
    }


def _card_unidade_html(nome, m, erro=""):
    if m["total"] == 0:
        return (f'<div class="un-card" style="border-top-color:{m["cor"]};">'
                f'<div class="un-head"><span class="un-name" title="{_esc(nome)}">{_esc(nome)}</span>'
                f'<span class="un-badge" style="color:{m["cor"]};">{m["sit"]}</span></div>'
                f'<div class="un-empty">Nenhuma OS encontrada para o período/filtros selecionados.</div></div>')

    total = m["total"]
    segmentos = "".join(
        f'<span style="width:{n / total * 100:.2f}%;background:{COR_STATUS[g]};" title="{g}: {n}"></span>'
        for g, n in [("Concluídas", m["conc"]), ("Programadas", m["prog"]),
                     ("Pendentes / Abertas", m["pend"]), ("Canceladas", m["canc"])] if n)

    tempo_txt = f"{m['tempo']:.1f} d".replace(".", ",") if pd.notna(m["tempo"]) else "N/A"
    ultimo = ("Custo total", moeda_curta(m["custo"])) if TEM_CUSTO else ("Atrasadas", _fmt_int(m["atras"]))
    metricas = [
        ("Total OS", _fmt_int(total)), ("Concluídas", _fmt_int(m["conc"])), ("Backlog", _fmt_int(m["pend"])),
        ("Pend. > 30 d", _fmt_int(m["pend30"])), ("Tempo médio", tempo_txt), ultimo,
    ]
    grade = "".join(f'<div class="un-tile"><div class="un-ml">{t}</div><div class="un-mv">{v}</div></div>'
                    for t, v in metricas)

    setor = f'{_esc(str(m["setor"][0]))} ({m["setor"][1]})' if m["setor"] else "—"
    tipo = f'{_esc(str(m["tipo"][0]))} ({m["tipo"][1]})' if m["tipo"] else "—"
    ultima = f"{m['ultima']:%d/%m/%Y}" if pd.notna(m["ultima"]) else "—"
    linhas_foot = [f'<div title="Categoria líder">🏷️ Categoria líder: <b>{setor}</b></div>',
                   f'<div title="Tipo líder">🛠️ Tipo líder: <b>{tipo}</b></div>',
                   f'<div>📅 Última OS aberta: <b>{ultima}</b></div>']
    if TEM_MO:
        linhas_foot.append(f'<div>👷 Mão de obra: <b>{_fmt_horas(m["horas"])}</b> · {m["manut"]} manutentor(es)</div>')

    return (f'<div class="un-card" style="border-top-color:{m["cor"]};">'
            f'<div class="un-head"><span class="un-name" title="{_esc(nome)}">{_esc(nome)}</span>'
            f'<span class="un-badge" style="color:{m["cor"]};">{m["sit"]}</span></div>'
            f'<div class="un-conf" style="color:{m["cor"]};">{_fmt_pct(m["conf"])}<small>conformidade</small></div>'
            f'<div class="un-bar">{segmentos}</div>'
            f'<div class="un-grid">{grade}</div>'
            f'<div class="un-foot">{"".join(linhas_foot)}</div></div>')


def _abrir_unidade(nome):
    """Callback do botão do card: seleciona a unidade na barra lateral e abre o Dashboard Geral."""
    st.session_state["unidade_sel"] = nome
    st.session_state.aba_ativa = "dash"
    st.session_state["_rolar_topo"] = True
    st.session_state.pop("relatorio_gerado", None)
    st.session_state.termo_pesquisa = ""



def renderizar_painel_unidades(base_perm, unidades):
    st.markdown(CSS_PAINEL, unsafe_allow_html=True)

    st.markdown(
        f'<div class="hero"><div><div class="hero-title">Painel Geral das Unidades</div>'
        f'<div class="hero-sub">Consulta geral · indicadores de todas as unidades lado a lado · '
        f'fonte: OrdemServico.csv (coluna <i>unidade</i>) + MaoDeObra.csv (ligada pelo id da OS)</div></div>'
        f'<div class="hero-badge">{len(unidades)} unidades · {_fmt_int(len(base_perm))} OS</div></div>',
        unsafe_allow_html=True)

    # ---------- Controles ----------
    datas = base_perm["ABERTO EM"].dropna()
    c1, c2, c3, c4 = st.columns([2, 1.3, 1.4, 1])
    data_ini = data_fim = None
    with c1:
        if not datas.empty:
            _ano_hoje = pd.Timestamp.today().year
            padrao = (pd.Timestamp(_ano_hoje, 1, 1).date(), pd.Timestamp(_ano_hoje, 12, 31).date())
            periodo = st.date_input("Período (data de abertura da OS)", value=padrao, format="DD/MM/YYYY")
            data_ini, data_fim = periodo if isinstance(periodo, tuple) and len(periodo) == 2 else padrao
        else:
            st.info("A base não possui datas de abertura válidas.")
    with c2:
        filtro_sit = st.selectbox("Situação", ["Todas", "Crítico", "Atenção", "Dentro da meta", "Sem OS no período"])
    with c3:
        ordem = st.selectbox("Ordenar por", ["Nome (A–Z)", "Menor conformidade", "Maior nº de OS",
                                             "Maior backlog", "Maior custo"] + (["Mais horas de mão de obra"] if TEM_MO else []))
    with c4:
        st.markdown("<div style='height:1.9rem'></div>", unsafe_allow_html=True)
        if st.button("🔄 Atualizar dados", use_container_width=True, key="painel_atualizar"):
            carregar_base.clear()
            preparar_base.clear()
            st.rerun()

    # 2ª linha: filtros por manutentor / solicitante + disposição dos cards
    f1, f2, f3, f4 = st.columns([1.7, 1.7, 1.1, 1.1])
    with f1:
        opc_manut = opcoes_manutentores(base_perm)
        sel_manut = st.multiselect("Manutentor", opc_manut, key="painel_f_manut", placeholder="Todos",
                                   disabled=not opc_manut)
    with f2:
        opc_solic = opcoes_solicitantes(base_perm)
        sel_solic = st.multiselect("Solicitante", opc_solic, key="painel_f_solic", placeholder="Todos",
                                   disabled=not opc_solic)
    with f3:
        por_linha = int(st.radio("Cards por linha", [2, 3, 4], index=1, horizontal=True, key="painel_por_linha"))
    with f4:
        st.markdown("<div style='height:1.9rem'></div>", unsafe_allow_html=True)
        agrupar = st.checkbox("Agrupar por situação", value=False, key="painel_agrupar")

    df_p = base_perm
    if data_ini is not None:
        dt = df_p["ABERTO EM"].dt.date
        df_p = df_p[(dt >= data_ini) & (dt <= data_fim)]
    df_p = filtrar_manut_solic(df_p, sel_manut, sel_solic)
    if sel_manut or sel_solic:
        partes = ([f"manutentor: {', '.join(sel_manut)}"] if sel_manut else []) + \
                 ([f"solicitante: {', '.join(sel_solic)}"] if sel_solic else [])
        st.caption("🎯 Filtros ativos → " + " · ".join(partes) + f" · {_fmt_int(len(df_p))} OS")

    # ---------- Métricas por unidade ----------
    registros = []
    for u in unidades:
        d = df_p[df_p["UNIDADE"] == u]
        registros.append({"nome": u, "m": _metricas_unidade(d), "erro": "",
                          "tipos": d["TIPO DE MANUTENÇÃO"].value_counts(),
                          "prio": d["PRIORIDADE"].value_counts()})

    # ---------- Consolidado ----------
    geral = _metricas_unidade(df_p)
    tempo_geral = f"{geral['tempo']:.1f} dias".replace(".", ",") if pd.notna(geral["tempo"]) else "N/A"
    n_crit = sum(1 for r in registros if r["m"]["sit"] == "Crítico")
    n_ativas = sum(1 for r in registros if r["m"]["total"] > 0)
    k = st.columns(6)
    ultimo_card = (card_kpi("Custo total", moeda_curta(geral["custo"]), PALETA["vermelho"],
                            f"Mat. {moeda_curta(geral['mat'])} · MO {moeda_curta(geral['moe'])}")
                   if TEM_CUSTO else
                   card_kpi("Atrasadas", _fmt_int(geral["atras"]), PALETA["vermelho"],
                            "pendentes com execução vencida"))
    cards = [
        card_kpi("Unidades monitoradas", _fmt_int(n_ativas), PALETA["azul"],
                 f"{n_crit} em situação crítica" if n_crit else "nenhuma em situação crítica"),
        card_kpi("Total de OS", _fmt_int(geral["total"]), PALETA["azul_claro"], "todas as unidades"),
        card_kpi("Conformidade geral", _fmt_pct(geral["conf"]), geral["cor"],
                 f"{_fmt_int(geral['conc'])} concl. ÷ ({_fmt_int(geral['conc'])} + {_fmt_int(geral['pend'])} pend.) · meta ≥ {META_CONFORMIDADE}%"),
        card_kpi("Backlog", _fmt_int(geral["pend"]), PALETA["roxo"], f"{_fmt_int(geral['pend30'])} há mais de 30 dias"),
        card_kpi("Tempo médio", tempo_geral, PALETA["teal"], "previsto → finalização"),
        ultimo_card,
    ]
    for col, card in zip(k, cards):
        with col:
            st.markdown(card, unsafe_allow_html=True)

    if TEM_MO:
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        for col, card in zip(st.columns(4), cards_mao_de_obra(df_p)):
            with col:
                st.markdown(card, unsafe_allow_html=True)

    # ---------- Destaques automáticos ----------
    ativas = [r for r in registros if r["m"]["total"] > 0 and pd.notna(r["m"]["conf"])]
    if ativas:
        melhor = max(ativas, key=lambda r: r["m"]["conf"])
        pior = min(ativas, key=lambda r: r["m"]["conf"])
        maior_vol = max(ativas, key=lambda r: r["m"]["total"])
        maior_bl = max(ativas, key=lambda r: r["m"]["pend30"])
        maior_atr = max(ativas, key=lambda r: r["m"]["atras"])
        chips = [
            f"🏆 Melhor conformidade: <b>{_esc(melhor['nome'])}</b> ({_fmt_pct(melhor['m']['conf'])})",
            f"⚠️ Menor conformidade: <b>{_esc(pior['nome'])}</b> ({_fmt_pct(pior['m']['conf'])})",
            f"📦 Maior volume: <b>{_esc(maior_vol['nome'])}</b> ({_fmt_int(maior_vol['m']['total'])} OS)",
        ]
        if maior_bl["m"]["pend30"]:
            chips.append(f"⏳ Mais OS pendentes há +30 dias: <b>{_esc(maior_bl['nome'])}</b> ({_fmt_int(maior_bl['m']['pend30'])})")
        if maior_atr["m"]["atras"]:
            chips.append(f"🚨 Mais OS atrasadas: <b>{_esc(maior_atr['nome'])}</b> ({_fmt_int(maior_atr['m']['atras'])})")
        if TEM_MO:
            maior_h = max(ativas, key=lambda r: r["m"]["horas"])
            if maior_h["m"]["horas"] > 0:
                chips.append(f"👷 Mais horas de mão de obra: <b>{_esc(maior_h['nome'])}</b> ({_fmt_horas(maior_h['m']['horas'])})")
        if TEM_CUSTO:
            maior_custo = max(ativas, key=lambda r: r["m"]["custo"])
            if maior_custo["m"]["custo"] > 0:
                chips.append(f"💰 Maior custo: <b>{_esc(maior_custo['nome'])}</b> ({moeda_curta(maior_custo['m']['custo'])})")
        st.markdown('<div class="insights">' + "".join(f'<span class="chip">{t}</span>' for t in chips) + '</div>',
                    unsafe_allow_html=True)

    # ---------- Filtro de situação e ordenação ----------
    if filtro_sit != "Todas":
        registros = [r for r in registros if r["m"]["sit"] == filtro_sit]

    def chave_ordem(r):
        m = r["m"]
        if ordem == "Menor conformidade":
            tem = bool(m["total"]) and pd.notna(m["conf"])
            return (0 if tem else 1, m["conf"] if tem else 0, r["nome"])
        if ordem == "Maior nº de OS":
            return (0, -m["total"], r["nome"])
        if ordem == "Maior backlog":
            return (0, -m["pend"], r["nome"])
        if ordem == "Maior custo":
            return (0, -(m["custo"] if TEM_CUSTO else m["atras"]), r["nome"])
        if ordem == "Mais horas de mão de obra":
            return (0, -m["horas"], r["nome"])
        return (0, 0, r["nome"])

    registros.sort(key=chave_ordem)

    # ---------- Cartões ----------
    secao("🏢 Unidades")
    legenda = "".join(f'<span><i style="background:{c};"></i>{g}</span>' for g, c in COR_STATUS.items())
    st.markdown(f'<div class="un-legenda">{legenda}<span>· A barra mostra a divisão das OS por status · clique no card para abrir o dashboard da unidade</span></div>',
                unsafe_allow_html=True)

    if not registros:
        st.info("Nenhuma unidade corresponde ao filtro de situação selecionado.")
    def _desenhar_cards(lista, offset):
        for i in range(0, len(lista), por_linha):
            cols = st.columns(por_linha)
            for j, r in enumerate(lista[i:i + por_linha]):
                n = offset + i + j
                with cols[j]:
                    with st.container(key=f"cardun_{n}"):
                        st.markdown(_card_unidade_html(r["nome"], r["m"], r["erro"]), unsafe_allow_html=True)
                        st.button("Abrir dashboard", key=f"abrir_{n}", use_container_width=True,
                                  help=f"Abrir o dashboard de {r['nome']}",
                                  on_click=_abrir_unidade, args=(r["nome"],))

    if agrupar:
        deslocamento = 0
        for sit in ["Crítico", "Atenção", "Dentro da meta", "Sem OS no período"]:
            grupo = [r for r in registros if r["m"]["sit"] == sit]
            if not grupo:
                continue
            st.markdown(f'<div class="un-grupo"><i style="background:{grupo[0]["m"]["cor"]};"></i>{sit}'
                        f'<span class="n">{len(grupo)} unidade(s)</span></div>', unsafe_allow_html=True)
            _desenhar_cards(grupo, deslocamento)
            deslocamento += len(grupo)
    else:
        _desenhar_cards(registros, 0)

    # ---------- Clique em qualquer ponto do card ----------
    # O botão de cada card fica oculto; um clique em qualquer lugar do card aciona esse botão.
    import streamlit.components.v1 as components
    components.html("""
    <script>
    (function () {
      var doc = window.parent.document;
      doc.body.classList.add('cards-js');
      if (doc.__cardClick) doc.removeEventListener('click', doc.__cardClick, true);
      doc.__cardClick = function (e) {
        var t = e.target;
        if (!t || !t.closest) return;
        var box = t.closest('[class*="st-key-cardun_"]');
        if (!box || t.closest('button')) return;
        var b = box.querySelector('button');
        if (b) b.click();
      };
      doc.addEventListener('click', doc.__cardClick, true);
    })();
    </script>
    """, height=0)

    # ---------- Comparativo ----------
    comp = [r for r in registros if r["m"]["total"] > 0]
    if comp:
        secao("📊 Comparativo entre unidades")
        altura = max(340, 30 * len(comp) + 90)

        g1, g2 = st.columns(2)
        with g1:
            titulo_grafico("Conformidade por unidade", f"Linha tracejada = meta de {META_CONFORMIDADE}%")
            ordenado = sorted([r for r in comp if pd.notna(r["m"]["conf"])], key=lambda r: r["m"]["conf"])
            if ordenado:
                fig = _barras_horizontais(
                    [r["nome"] for r in ordenado],
                    [("Conformidade", [r["m"]["conf"] for r in ordenado], [r["m"]["cor"] for r in ordenado])],
                    altura, sufixo="%", meta=META_CONFORMIDADE)
                mostrar(fig, key="painel_conformidade")
            else:
                st.info("Sem OS concluídas/pendentes para calcular a conformidade.")
        with g2:
            titulo_grafico("OS por unidade e status", "Volume total dividido por situação")
            ordenado = sorted(comp, key=lambda r: r["m"]["total"])
            nomes = [r["nome"] for r in ordenado]
            series = [(g, [r["m"][c] for r in ordenado], COR_STATUS[g])
                      for g, c in [("Concluídas", "conc"), ("Programadas", "prog"),
                                   ("Pendentes / Abertas", "pend"), ("Canceladas", "canc")]]
            fig = _barras_horizontais(nomes, series, altura, empilhar=True)
            mostrar(fig, key="painel_status")

        g3, g4 = st.columns(2)
        with g3:
            titulo_grafico("Mix por tipo de manutenção", "Corretivas, checklists, roteiros e melhorias por unidade")
            ordenado = sorted(comp, key=lambda r: r["m"]["total"])
            nomes = [r["nome"] for r in ordenado]
            tipos = sorted({t for r in ordenado for t in r["tipos"].index})
            series = [(t, [int(r["tipos"].get(t, 0)) for r in ordenado], CORES_SEQ[i % len(CORES_SEQ)])
                      for i, t in enumerate(tipos)]
            fig = _barras_horizontais(nomes, series, altura, empilhar=True)
            mostrar(fig, key="painel_tipos")
        with g4:
            titulo_grafico("Backlog antigo", "OS pendentes há mais de 30 dias")
            ordenado = sorted(comp, key=lambda r: r["m"]["pend30"])
            if sum(r["m"]["pend30"] for r in ordenado) > 0:
                fig = _barras_horizontais(
                    [r["nome"] for r in ordenado],
                    [("Pendentes > 30 dias", [r["m"]["pend30"] for r in ordenado], PALETA["vermelho"])],
                    altura)
                mostrar(fig, key="painel_backlog")
            else:
                st.success("Nenhuma OS pendente há mais de 30 dias nas unidades exibidas. 🎉")

        g5, g6 = st.columns(2)
        with g5:
            titulo_grafico("OS atrasadas", "Pendentes com execução prevista vencida")
            ordenado = sorted(comp, key=lambda r: r["m"]["atras"])
            if sum(r["m"]["atras"] for r in ordenado) > 0:
                fig = _barras_horizontais(
                    [r["nome"] for r in ordenado],
                    [("Atrasadas", [r["m"]["atras"] for r in ordenado], PALETA["laranja"])], altura)
                mostrar(fig, key="painel_atrasadas")
            else:
                st.success("Nenhuma OS atrasada nas unidades exibidas. 🎉")
        with g6:
            if TEM_CUSTO:
                titulo_grafico("Custo por unidade", "Materiais + mão de obra externa")
                ordenado = sorted(comp, key=lambda r: r["m"]["custo"])
                fig = _barras_horizontais(
                    [r["nome"] for r in ordenado],
                    [("Materiais", [r["m"]["mat"] for r in ordenado], PALETA["azul"]),
                     ("Mão de obra externa", [r["m"]["moe"] for r in ordenado], PALETA["laranja"])],
                    altura, empilhar=True)
                fig.update_xaxes(tickprefix="R$ ")
                mostrar(fig, key="painel_custo")
            else:
                titulo_grafico("OS por prioridade", "Distribuição das prioridades por unidade")
                ordenado = sorted(comp, key=lambda r: r["m"]["total"])
                cor_p = {"ALTA": PALETA["vermelho"], "MEDIA": PALETA["laranja"], "MÉDIA": PALETA["laranja"],
                         "BAIXA": PALETA["verde"]}
                prios = sorted({p for r in ordenado for p in r["prio"].index})
                series = [(p, [int(r["prio"].get(p, 0)) for r in ordenado], cor_p.get(p, PALETA["cinza"]))
                          for p in prios]
                fig = _barras_horizontais([r["nome"] for r in ordenado], series, altura, empilhar=True)
                mostrar(fig, key="painel_prioridade")

        if TEM_MO and any(r["m"]["horas"] > 0 for r in comp):
            g7, g8 = st.columns(2)
            with g7:
                titulo_grafico("Horas de mão de obra por unidade", "Horas apontadas pelos manutentores nas OS da unidade")
                ordenado = sorted(comp, key=lambda r: r["m"]["horas"])
                fig = _barras_horizontais([r["nome"] for r in ordenado],
                                          [("Horas", [round(r["m"]["horas"]) for r in ordenado], PALETA["teal"])],
                                          altura)
                mostrar(fig, key="painel_horas")
            with g8:
                titulo_grafico("Esforço médio por OS", "Horas médias de mão de obra por OS com apontamento")
                ordenado = sorted([r for r in comp if pd.notna(r["m"]["h_os"])], key=lambda r: r["m"]["h_os"])
                fig = go.Figure(go.Bar(
                    x=[round(r["m"]["h_os"], 1) for r in ordenado], y=[r["nome"] for r in ordenado],
                    orientation="h", marker_color=PALETA["azul_claro"], cliponaxis=False, textposition="outside",
                    text=[f"{r['m']['h_os']:.1f} h".replace(".", ",") for r in ordenado]))
                estilizar(fig, altura, legenda=False)
                fig.update_yaxes(automargin=True, title_text="")
                fig.update_xaxes(showgrid=True, gridcolor="#1F2A44")
                mostrar(fig, key="painel_horas_os")

    # ---------- Tabela detalhada ----------
    secao("📋 Tabela detalhada")
    linhas = []
    for r in registros:
        m = r["m"]
        linha = {
            "Unidade": r["nome"], "Situação": m["sit"], "OS": m["total"], "Concluídas": m["conc"],
            "Programadas": m["prog"], "Pendentes": m["pend"], "Canceladas": m["canc"],
            "Atrasadas": m["atras"], "Pend. > 30 dias": m["pend30"],
            "Conformidade (%)": None if pd.isna(m["conf"]) else round(m["conf"], 1),
            "Tempo médio (dias)": None if pd.isna(m["tempo"]) else round(m["tempo"], 1),
        }
        if TEM_MO:
            linha.update({"Horas de MO": round(m["horas"], 1), "Manutentores": m["manut"],
                          "Horas por OS": None if pd.isna(m["h_os"]) else round(m["h_os"], 1)})
        if TEM_CUSTO:
            linha.update({"Custo materiais": m["mat"], "Custo mão de obra": m["moe"], "Custo total": m["custo"]})
        linha.update({
            "Categoria líder": m["setor"][0] if m["setor"] else None,
            "Tipo líder": m["tipo"][0] if m["tipo"] else None,
            "Última OS": None if pd.isna(m["ultima"]) else m["ultima"].strftime("%d/%m/%Y"),
        })
        linhas.append(linha)
    df_tab = pd.DataFrame(linhas)
    cfg = {"Conformidade (%)": st.column_config.ProgressColumn("Conformidade", min_value=0, max_value=100, format="%.1f%%")}
    if TEM_CUSTO:
        for c in ("Custo materiais", "Custo mão de obra", "Custo total"):
            cfg[c] = st.column_config.NumberColumn(c, format="R$ %.2f")
    _mostrar_tabela(df_tab, cfg)
    st.download_button("⬇️ Baixar tabela (CSV)",
                       df_tab.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                       file_name="painel_unidades.csv", mime="text/csv", key="painel_download")


# ==========================================
# INTERFACE GRÁFICA (BARRA LATERAL)
# ==========================================
st.sidebar.title("⚙️ Configurações")

_c_user, _c_sair = st.sidebar.columns([3, 2], vertical_alignment="center")
_c_user.markdown(f"👤 **{st.session_state.get('usuario_atual', 'Usuário')}**")
if _c_sair.button("🚪 Sair", use_container_width=True, type="secondary"):
    st.session_state.clear()   # chat, relatórios e filtros não podem passar para o próximo login
    st.rerun()

with st.sidebar.expander("🔑 Alterar minha senha"):
    with st.form("form_alterar_senha", clear_on_submit=True):
        senha_atual = st.text_input("Senha atual", type="password")
        senha_nova = st.text_input(f"Nova senha (mín. {MIN_SENHA})", type="password")
        senha_conf = st.text_input("Confirme a nova senha", type="password")
        if st.form_submit_button("Salvar nova senha", use_container_width=True):
            try:
                ok_atual, _ = _conferir_login(st.session_state.get("usuario_atual", ""), senha_atual)
            except Exception as e:
                ok_atual = False
                st.error(f"Não foi possível consultar as senhas salvas: {e}")
            if not ok_atual:
                st.error("Senha atual incorreta.")
            else:
                erro = _definir_nova_senha(st.session_state.get("usuario_atual", ""), senha_nova, senha_conf)
                st.error(erro) if erro else st.success("✅ Senha alterada.")

st.sidebar.markdown("---")

groq_api_key_input = ""
try:
    if hasattr(st, "secrets") and "GROQ_API_KEY" in st.secrets:
        groq_api_key_input = st.secrets["GROQ_API_KEY"]
except Exception:
    pass

if not groq_api_key_input and os.path.exists("groq_api_key.txt"):
    try:
        with open("groq_api_key.txt", "r", encoding="utf-8") as f:
            groq_api_key_input = f.read().strip()
    except Exception:
        pass


def _acesso_bruto(usuario):
    """Lê [PERMISSOES] do secrets: usuario = ["HOTEL", "CEP ZONA NORTE"] ou ["*"] (todas as unidades)."""
    try:
        perm = dict(st.secrets["PERMISSOES"]) if hasattr(st, "secrets") and "PERMISSOES" in st.secrets else {}
    except Exception:
        perm = {}
    acesso = perm.get(usuario)
    if acesso is None:
        return []
    return [acesso] if isinstance(acesso, str) else list(acesso)


def unidades_permitidas_do_usuario(usuario, todas):
    """Usuário sem entrada em [PERMISSOES] não enxerga nenhuma unidade."""
    acesso = _acesso_bruto(usuario)
    if "*" in acesso:
        return list(todas)
    # aceita tanto o nome da unidade quanto um nome antigo de setor (ex.: "TERREO ESCOLA TÉCNICA" libera "ESCOLA TÉCNICA")
    liberadas = {_chave_unidade(a) for a in acesso} | {_chave_unidade(agrupar_unidade(a)) for a in acesso}
    return [u for u in todas if _chave_unidade(u) in liberadas]


def _chave_unidade(nome):
    """Ignora acentos, maiúsculas e espaços repetidos ao comparar nomes de unidade."""
    return " ".join(_norm(nome).split())


def nomes_sem_correspondencia(todas):
    """{usuario: [nomes em [PERMISSOES] que não existem na coluna unidade]}."""
    try:
        usuarios = list(st.secrets["PERMISSOES"])
    except Exception:
        return {}
    existentes = {_chave_unidade(u) for u in todas}
    faltas = {u: [n for n in _acesso_bruto(u) if n != "*" and _chave_unidade(n) not in existentes
                 and _chave_unidade(agrupar_unidade(n)) not in existentes]
              for u in usuarios}
    return {u: n for u, n in faltas.items() if n}


usuario_logado = st.session_state.get("usuario_atual", "")
acesso_total = "*" in _acesso_bruto(usuario_logado)

# ---------- Bases de dados (OrdemServico.csv + MaoDeObra.csv) ----------
# Envio manual de arquivo fica ESCONDIDO. Para reativar (só para quem tem acesso a todas as unidades): True
MOSTRAR_UPLOAD = False
if acesso_total and MOSTRAR_UPLOAD:
    with st.sidebar.expander("🗂️ Enviar bases manualmente"):
        arq_os_up = st.file_uploader("OrdemServico.csv", type=["csv", "xls", "xlsx"], key="up_os")
        arq_mo_up = st.file_uploader("MaoDeObra.csv", type=["csv", "xls", "xlsx"], key="up_mo")
        arq_ss_up = st.file_uploader("SolicitacaoServico.csv", type=["csv", "xls", "xlsx"], key="up_ss")
        arq_prev_up = st.file_uploader("OrdemServicoManutentoresPrevistos.csv", type=["csv", "xls", "xlsx"], key="up_prev")
        arq_maq_up = st.file_uploader("OrdemServicoMaquinaEquipamento.csv", type=["csv", "xls", "xlsx"], key="up_maq")
else:
    arq_os_up = arq_mo_up = arq_ss_up = arq_prev_up = arq_maq_up = None
if st.sidebar.button("🔄 Recarregar dados", use_container_width=True, key="side_recarregar", type="secondary"):
    carregar_base.clear()
    preparar_base.clear()
    st.rerun()


def _secret(nome):
    try:
        if hasattr(st, "secrets") and nome in st.secrets:
            return str(st.secrets[nome]).strip()
    except Exception:
        pass
    return ""


def _carregar(rotulo, arquivo_padrao, upload, url):
    caminho = caminho_local_existente(arquivo_padrao)
    mtime = os.path.getmtime(caminho) if caminho else 0
    return carregar_base(rotulo, url,
                         upload.getvalue() if upload is not None else None,
                         upload.name if upload is not None else "", caminho, mtime, _geracao_sync())


df_bruto, origem_base, erro_base, quando_os = _carregar("OS", ARQUIVO_PADRAO, arq_os_up, _secret("BASE_OS_URL"))
df_bruto_mo, origem_mo, erro_mo, quando_mo = _carregar("MO", ARQUIVO_PADRAO_MO, arq_mo_up, _secret("BASE_MO_URL"))
df_bruto_ss, origem_ss, erro_ss, quando_ss = _carregar("SS", ARQUIVO_PADRAO_SS, arq_ss_up, _secret("BASE_SS_URL"))
df_bruto_prev, _, erro_prev, quando_prev = _carregar("PREV", ARQUIVO_PADRAO_PREV, arq_prev_up, _secret("BASE_PREV_URL"))
df_bruto_maq, _, erro_maq, quando_maq = _carregar("MAQ", ARQUIVO_PADRAO_MAQ, arq_maq_up, _secret("BASE_MAQ_URL"))
for _erro in (erro_prev, erro_maq):
    if _erro:
        st.warning(f"⚠️ {_erro}")
if df_bruto_prev is None and not erro_prev:
    st.warning("⚠️ A base de manutentores previstos (OrdemServicoManutentoresPrevistos.csv) não foi encontrada. "
               "Coloque o arquivo na pasta do app ou configure BASE_PREV_URL em secrets; "
               "sem ela, o filtro por Manutentor considera apenas quem apontou horas.")

if df_bruto is None:
    st.error(f"❌ {erro_base or ('Nenhuma base de OS encontrada. Coloque `' + ARQUIVO_PADRAO + '` na pasta do app, configure `BASE_OS_URL` em secrets (link do OneDrive/SharePoint) ou envie o arquivo pela barra lateral.')}")
    st.stop()
if erro_mo:
    st.warning(f"⚠️ Base de mão de obra indisponível — o painel abre somente com as OS. {erro_mo}")
if erro_ss:
    st.warning(f"⚠️ Base de solicitações indisponível — o painel abre sem os dados cruzados das solicitações. {erro_ss}")

# identifica a versão dos dados (e o dia, pois o atraso depende da data atual)
_versao = (quando_os, quando_mo, quando_ss, quando_prev, quando_maq, pd.Timestamp.today().date())
try:
    base_total, ap_total, ss_total, erro_ss_prep, extras_prep = preparar_base(
        _versao, df_bruto, df_bruto_mo, df_bruto_ss, df_bruto_prev, df_bruto_maq)
except Exception as e:
    if df_bruto_mo is None:
        st.error(f"❌ A base não está no formato esperado: {e}")
        st.stop()
    st.warning(f"⚠️ A base de mão de obra não está no formato esperado ({e}). O painel abre somente com as OS.")
    df_bruto_mo = None
    try:
        base_total, ap_total, ss_total, erro_ss_prep, extras_prep = preparar_base(
            (_versao, "sem_mo"), df_bruto, None, df_bruto_ss, df_bruto_prev, df_bruto_maq)
    except Exception as e2:
        st.error(f"❌ A base não está no formato esperado: {e2}")
        st.stop()

TEM_CUSTO = bool(base_total["CUSTO_TOT"].sum() > 0)
TEM_MO = ap_total is not None and len(ap_total) > 0
TEM_SS = ss_total is not None and len(ss_total) > 0
if erro_ss_prep:
    st.warning(f"⚠️ A base de solicitações não está no formato esperado ({erro_ss_prep}). "
               "O painel abre sem os dados cruzados das solicitações.")

for _erro in extras_prep["erros"]:
    st.warning(f"⚠️ {_erro}")
# ---------- Unidades (coluna `unidade` do CSV) ----------
st.sidebar.markdown("---")
st.sidebar.subheader("📂 Seleção de Unidade")

unidades_base = base_total["UNIDADE"].value_counts().index.tolist()
unidades_ok = unidades_permitidas_do_usuario(usuario_logado, unidades_base)

if not unidades_ok:
    st.error("🔒 Seu usuário não tem nenhuma unidade liberada. Peça ao administrador para configurar o acesso "
             "([PERMISSOES] no secrets, usando os nomes da coluna unidade do CSV).")
    st.stop()

# "VISÃO GERAL" reúne todas as unidades que o usuário pode ver (aparece quando há 2 ou mais)
lista_unidades = ([VISAO_GERAL] if len(unidades_ok) > 1 else []) + unidades_ok

# Garante que uma seleção antiga (de outro login) não fique fora da lista permitida
if st.session_state.get("unidade_sel") not in lista_unidades:
    st.session_state.pop("unidade_sel", None)

unidade_escolhida = st.sidebar.selectbox("Escolha a Unidade", lista_unidades, key="unidade_sel")
base_perm = base_total[base_total["UNIDADE"].isin(unidades_ok)]
# Apontamentos só das unidades liberadas (apontamentos sem OS correspondente nunca entram nos painéis)
ap_perm = ap_total[ap_total["UNIDADE"].isin(unidades_ok)] if TEM_MO else None
# Solicitações só das unidades liberadas (solicitações sem OS correspondente nunca entram nos painéis)
ss_perm = ss_total[ss_total["UNIDADE"].isin(unidades_ok)] if TEM_SS else None

# ==========================================
# CORPO PRINCIPAL DO APLICATIVO
# ==========================================
if 'termo_pesquisa' not in st.session_state:
    st.session_state.termo_pesquisa = ""

if 'mensagens_chat' not in st.session_state:
    st.session_state.mensagens_chat = []

def limpar_pesquisa():
    if "relatorio_gerado" in st.session_state:
        del st.session_state.relatorio_gerado
    if "termo_relatorio" in st.session_state:
        del st.session_state.termo_relatorio


coluna_comentario = "OBSERVAÇÃO ABERTURA"
col_tipo_servico = "TIPO DE MANUTENÇÃO"

# --- Aba "Todas as Unidades": independe da unidade selecionada na barra lateral ---
if st.session_state.get("aba_ativa") == "unidades":
    desenhar_navegacao()
    st.markdown("---")
    renderizar_painel_unidades(base_perm, unidades_ok)
    st.stop()

df = (base_perm if unidade_escolhida == VISAO_GERAL else base_perm[base_perm["UNIDADE"] == unidade_escolhida]).copy()
if st.session_state.get("_unidade_ant") != unidade_escolhida:
    st.session_state["_unidade_ant"] = unidade_escolhida
    st.session_state["_rolar_topo"] = True
    st.session_state["item_pareto_ativo"] = None
    st.session_state["select_item_pareto_direto"] = "-- Ou selecione o item aqui --"
if df.empty:
    st.info("📂 Nenhuma OS encontrada para a unidade selecionada.")
    st.stop()

# ==========================================
# FILTROS DO DASHBOARD
# ==========================================
st.sidebar.markdown("---")
st.sidebar.subheader("🎯 Filtros Dashboard")

df_filtrado_dashboard = df.copy()

OPC_FORA_PRAZO = "Programadas fora do prazo"   # opção calculada pela data atual (não existe na base)
lista_status = ["Todos", OPC_FORA_PRAZO] + sorted(df["STATUS"].dropna().unique())
status_escolhido = st.sidebar.selectbox("Filtrar por Status", lista_status)
if status_escolhido == OPC_FORA_PRAZO:
    df_filtrado_dashboard = df_filtrado_dashboard[_programadas_vencidas(df_filtrado_dashboard)]
elif status_escolhido != "Todos":
    df_filtrado_dashboard = df_filtrado_dashboard[df_filtrado_dashboard["STATUS"] == status_escolhido]

# 🛠️ Tipo de manutenção (valores reais da base: CORRETIVA PROGRAMADA, CORRETIVA EMERGENCIAL, CHECKLIST, ROTEIRO, MELHORIA)
lista_tipos = ["Todos"] + df[col_tipo_servico].value_counts().index.tolist()
tipo_escolhido = st.sidebar.selectbox("Filtrar por Tipo", lista_tipos)
if tipo_escolhido != "Todos":
    df_filtrado_dashboard = df_filtrado_dashboard[df_filtrado_dashboard[col_tipo_servico] == tipo_escolhido]

# Prioridade
ordem_prio = {"ALTA": 0, "MEDIA": 1, "MÉDIA": 1, "BAIXA": 2}
lista_prio = ["Todas"] + sorted(df["PRIORIDADE"].dropna().unique(), key=lambda p: ordem_prio.get(p, 9))
prio_escolhida = st.sidebar.selectbox("Filtrar por Prioridade", lista_prio)
if prio_escolhida != "Todas":
    df_filtrado_dashboard = df_filtrado_dashboard[df_filtrado_dashboard["PRIORIDADE"] == prio_escolhida]

# 👷 Manutentor (a OS entra se qualquer um dos selecionados apontou nela) e 🙋 Solicitante (vazio = todos)
manut_escolhidos, solic_escolhidos = [], []
if TEM_MO:
    _opc_manut = opcoes_manutentores(df)
    if _opc_manut:
        manut_escolhidos = st.sidebar.multiselect("Filtrar por Manutentor", _opc_manut,
                                                  key=f"f_manut_{unidade_escolhida}", placeholder="Todos")
_opc_solic = opcoes_solicitantes(df)
if _opc_solic:
    solic_escolhidos = st.sidebar.multiselect("Filtrar por Solicitante", _opc_solic,
                                              key=f"f_solic_{unidade_escolhida}", placeholder="Todos")
df_filtrado_dashboard = filtrar_manut_solic(df_filtrado_dashboard, manut_escolhidos, solic_escolhidos)

# 📅 Período
st.sidebar.markdown("---")
st.sidebar.markdown("### 📅 Filtrar por Período")

OPCOES_DATA = {"Execução prevista": "EXEC. PREVISTA", "Abertura": "ABERTO EM", "Finalização": "FINALIZAÇÃO"}
base_data = st.sidebar.radio("Período baseado em", list(OPCOES_DATA), key="base_data_periodo",
                             help="Para OS programadas, use 'Execução prevista' (padrão): mostra o que será executado no intervalo.")
coluna_data = OPCOES_DATA[base_data]
datas_ref = df[coluna_data].dropna()

MESES_PT = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
            "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
OPC_TUDO = "Todo o período"

hoje_filtro = pd.Timestamp.today()
anos = sorted({int(a) for a in datas_ref.dt.year} | {hoje_filtro.year}, reverse=True)
usar_calendario = st.sidebar.toggle("Usar calendário (intervalo de datas)", key="usar_calendario")

data_inicio = data_fim = None
if usar_calendario:
    mes_atual = hoje_filtro.to_period("M")
    periodo_selecionado = st.sidebar.date_input(
        "Selecione o intervalo (Início / Fim):",
        value=(mes_atual.start_time.date(), mes_atual.end_time.date()),
        format="DD/MM/YYYY",
        key=f"periodo_{coluna_data}_{unidade_escolhida}",
    )
    if isinstance(periodo_selecionado, tuple) and len(periodo_selecionado) == 2:
        data_inicio, data_fim = periodo_selecionado
    else:
        st.sidebar.info("Selecione também a data final.")
        st.stop()
else:
    col_ano, col_mes = st.sidebar.columns([2, 3])
    ano_sel = col_ano.selectbox("Ano", anos + ["Todos"], index=anos.index(hoje_filtro.year), key="filtro_ano")
    mes_sel = col_mes.selectbox("Mês", range(13), index=0, key="filtro_mes",
                                format_func=lambda m: MESES_PT[m - 1] if m else "Todos",
                                disabled=ano_sel == "Todos")
    if ano_sel != "Todos":
        inicio = pd.Period(year=ano_sel, month=mes_sel or 1, freq="M")
        fim = inicio if mes_sel else pd.Period(year=ano_sel, month=12, freq="M")
        data_inicio, data_fim = inicio.start_time.date(), fim.end_time.date()

if data_inicio is not None:
    incluir_sem_data = st.sidebar.checkbox(f"Incluir OS sem data ({base_data.lower()})", value=False,
                                           key="incluir_os_sem_data")
    datas = df_filtrado_dashboard[coluna_data]
    mask_periodo = (datas.dt.date >= data_inicio) & (datas.dt.date <= data_fim)
    if incluir_sem_data:
        mask_periodo = mask_periodo | datas.isna()
    df_filtrado_dashboard = df_filtrado_dashboard[mask_periodo].copy()
    periodo_filtro_txt = f"{data_inicio:%d/%m/%Y} a {data_fim:%d/%m/%Y}"
else:
    periodo_filtro_txt = OPC_TUDO

# Os gráficos mensais passam a usar a MESMA data do filtro (antes usavam sempre a abertura)
df_filtrado_dashboard = df_filtrado_dashboard.copy()
df_filtrado_dashboard["MES_REF"] = df_filtrado_dashboard[coluna_data].dt.to_period("M").dt.to_timestamp()

# ==========================================
# NAVEGAÇÃO POR BOTÕES (COM LIMPEZA DE ESTADO)
# ==========================================
desenhar_navegacao()
st.markdown("---")


def _nova_geracao_top10():
    st.session_state["_gen_top10"] = st.session_state.get("_gen_top10", 0) + 1


def _sel_pareto_cb():
    _sel_pareto()
    _nova_geracao_top10()


def _fechar_pareto_cb():
    _fechar_pareto()
    _nova_geracao_top10()


def _trocar_eixo_cb():
    _limpar_pareto_ao_trocar_eixo()
    _nova_geracao_top10()


def eixo_mensal(fig):
    """Eixo X com um rótulo por mês existente nos dados (sem meses vizinhos nem rótulos repetidos)."""
    meses_fig = sorted({pd.Timestamp(v) for t in fig.data for v in t.x})
    for t in fig.data:
        t.x = [pd.Timestamp(v).strftime("%m/%Y") for v in t.x]
    fig.update_xaxes(type="category", categoryorder="array",
                     categoryarray=[m.strftime("%m/%Y") for m in meses_fig], title_text="")


def barras_valores(serie, key, cor, fmt_fn, altura=340):
    """Ranking horizontal a partir de uma Series já agregada (índice = rótulo, valor = métrica)."""
    t = serie.dropna().reset_index()
    t.columns = ["Item", "Valor"]
    t["Rotulo"] = t["Item"].map(lambda x: abreviar(x, 40))
    t["Texto"] = t["Valor"].map(fmt_fn)
    fig = px.bar(t, x="Valor", y="Rotulo", orientation="h", text="Texto")
    fig.update_traces(marker_color=cor, textposition="outside", cliponaxis=False)
    estilizar(fig, altura, legenda=False)
    fig.update_yaxes(categoryorder="total ascending", title_text="")
    fig.update_xaxes(visible=False)
    mostrar(fig, key=key)


def barras_top(serie, titulo_key, cor, n=8, altura=320, texto_fn=None):
    """Ranking horizontal simples (top n) de uma coluna categórica."""
    s = serie.dropna().astype(str)
    if s.empty:
        st.info("Sem dados registrados para este indicador no período.")
        return
    t = s.value_counts().head(n).reset_index()
    t.columns = ["Item", "Quantidade"]
    t["Rotulo"] = t["Item"].map(lambda x: abreviar(x, 40))
    fig = px.bar(t, x="Quantidade", y="Rotulo", orientation="h", text="Quantidade")
    fig.update_traces(marker_color=cor, textposition="outside", cliponaxis=False)
    estilizar(fig, altura, legenda=False)
    fig.update_yaxes(categoryorder="total ascending", title_text="")
    fig.update_xaxes(visible=False)
    mostrar(fig, key=titulo_key)


# ==========================================
# CONTEÚDO DE CADA SEÇÃO
# ==========================================
if st.session_state.aba_ativa == "dash":
    if st.session_state.pop("_rolar_topo", False):
        import streamlit.components.v1 as _components
        _components.html(
            f"""<script>/* {time.time()} */
            const _sobe = () => {{
              const d = window.parent.document;
              ['[data-testid="stMain"]','[data-testid="stAppViewContainer"]','section.main','.main']
                .forEach(q => {{ const e = d.querySelector(q); if (e) e.scrollTo({{top: 0, behavior: 'instant'}}); }});
              window.parent.scrollTo(0, 0);
            }};
            _sobe(); setTimeout(_sobe, 150); setTimeout(_sobe, 500); setTimeout(_sobe, 1200);
            </script>""", height=0)

    # ---------- Unidade selecionada em destaque no topo ----------
    st.markdown(
        f'<div style="display:inline-block;margin:0 0 10px;padding:6px 16px;border-radius:999px;'
        f'background:rgba(96,165,250,.16);border:1px solid #60A5FA;color:#F1F5F9;font-weight:700;'
        f'font-size:1.05rem;">🏢 {_esc(unidade_escolhida)}</div>',
        unsafe_allow_html=True)

    # ---------- Botão: OS previstas para hoje (execução prevista = data de hoje) ----------
    _hoje_dia = pd.Timestamp.today().normalize()
    _mask_hoje = df_filtrado_dashboard["EXEC. PREVISTA"].dt.normalize() == _hoje_dia
    _n_hoje = int(_mask_hoje.sum())
    _ativo_hoje = st.session_state.get("so_previstas_hoje", False)

    # ---------- Filtro: programadas fora do prazo ----------
    _mask_venc = _programadas_vencidas(df_filtrado_dashboard)
    _n_venc = int(_mask_venc.sum())
    _ativo_venc = False   # botão desativado: use "Filtrar por Status" na barra lateral

    def _alternar_fora_prazo():
        ligado = not st.session_state.get("so_fora_prazo", False)
        st.session_state["so_fora_prazo"] = ligado
        if ligado:
            st.session_state["so_previstas_hoje"] = False   # os dois filtros juntos não teriam resultado
        st.session_state["visao_detalhe"] = "Programadas fora do prazo" if ligado else "Todas as OS"

    def _alternar_previstas_hoje():
        st.session_state["so_previstas_hoje"] = not st.session_state.get("so_previstas_hoje", False)
        if st.session_state["so_previstas_hoje"]:
            st.session_state["so_fora_prazo"] = False
            st.session_state["visao_detalhe"] = "Todas as OS"   # evita abrir em outra visão (ex.: Atrasadas)

    # Cor indica o estado: verde = filtro ligado · âmbar = há OS para hoje · cinza = nenhuma
    if _ativo_hoje:
        _fundo, _borda, _texto = "#22C55E", "#86EFAC", "#052E16"
        _rotulo = f"✅ Mostrando só hoje: **{_n_hoje}** · limpar ✖"
    else:
        _fundo, _borda, _texto = ("#F59E0B", "#FCD34D", "#1F1300") if _n_hoje else ("#16213A", "#475569", "#CBD5E1")
        _rotulo = f"📅 Previstas para hoje **{_n_hoje}**"
    st.markdown(f"""<style>
    .st-key-btn_previstas_hoje button[data-testid] {{
        background: {_fundo} !important; color: {_texto} !important; border: 2px solid {_borda} !important;
        border-radius: 12px; min-height: 4rem; box-shadow: 0 0 14px {_fundo}66;
    }}
    .st-key-btn_previstas_hoje button:hover {{ filter: brightness(1.12); }}
    .st-key-btn_previstas_hoje button:focus-visible {{ outline: 3px solid #fff; outline-offset: 2px; }}
    .st-key-btn_previstas_hoje button p {{ font-size: 1.1rem !important; font-weight: 700; }}
    .st-key-btn_previstas_hoje button strong {{
        display: inline-block; margin-left: 6px; min-width: 2rem; padding: 0 8px;
        border-radius: 999px; background: #fff; color: #0B1220; font-size: 1.25rem;
    }}
    </style>""", unsafe_allow_html=True)

    # Vermelho cheio = filtro ligado · contorno vermelho = há OS vencidas · cinza = nenhuma
    _fundo_v = "#DC2626" if _ativo_venc else "#16213A"
    _borda_v = "#F87171" if (_ativo_venc or _n_venc) else "#475569"
    st.markdown(f"""<style>
    .st-key-btn_fora_prazo button[data-testid] {{
        background: {_fundo_v} !important; color: #FFFFFF !important; border: 2px solid {_borda_v} !important;
        border-radius: 12px; min-height: 4rem;
    }}
    .st-key-btn_fora_prazo button p {{ font-size: 1.1rem !important; font-weight: 700; }}
    </style>""", unsafe_allow_html=True)

    _b1, _b2 = st.columns([1.3, 3], vertical_alignment="center")
    _b1.button(_rotulo, key="btn_previstas_hoje", on_click=_alternar_previstas_hoje, use_container_width=True,
               help="Mostra só as OS com execução prevista para hoje, respeitando os demais filtros.")
    # _b1.button(f"✅ Só fora do prazo: **{_n_venc}** · limpar ✖" if _ativo_venc
    #            else f"⏰ Programadas fora do prazo **{_n_venc}**",
    #            key="btn_fora_prazo", on_click=_alternar_fora_prazo, use_container_width=True,
    #            help="Mostra só as OS programadas com execução prevista anterior a hoje, respeitando os demais filtros.")
    if _ativo_venc:
        _b2.caption("Filtrando OS programadas fora do prazo.")
        df_filtrado_dashboard = df_filtrado_dashboard[_mask_venc].copy()
    if _ativo_hoje:
        _b2.caption(f"Filtrando OS com execução prevista em {_hoje_dia:%d/%m/%Y}.")
        df_filtrado_dashboard = df_filtrado_dashboard[_mask_hoje].copy()

    d = df_filtrado_dashboard

    # Detalhamento das OS passa a ficar junto do botão de previstas para hoje
    with _b2:
        # ---------- Detalhamento das OS, junto ao botão de previstas para hoje ----------
        # o título muda junto com o filtro, o que faz a tabela abrir ao clicar e fechar ao limpar
        _titulo_tab = f"OS programadas para hoje ({_hoje_dia:%d/%m/%Y})" if _ativo_hoje else "Abrir tabela detalhada"
        if _ativo_venc:
            _titulo_tab = "OS programadas fora do prazo"
        with st.expander(_titulo_tab, expanded=_ativo_hoje or _ativo_venc):
            visoes = ["Todas as OS", "Corretivas (falha/causa/solução)", "Atrasadas", "Programadas fora do prazo",
                      "Pendentes / Abertas", "Canceladas"]
            if TEM_CUSTO:
                visoes.append("Custos (comparativo)")
            if TEM_MO:
                visoes += ["Mão de obra (horas por OS)", "Concluídas sem mão de obra"]
            visao = st.radio("Visão", visoes, horizontal=True, key="visao_detalhe")
            base_det = d
            cols_sel = _colunas_exibicao(d)
            if _ativo_hoje and "EXEC. PREVISTA" not in cols_sel:
                cols_sel = list(cols_sel) + ["EXEC. PREVISTA"]
            if visao.startswith("Corretivas"):
                base_det = d[d[col_tipo_servico].str.contains("CORRETIVA", na=False)]
                cols_sel = ["CÓDIGO", "UNIDADE", "ABERTO EM", "STATUS", "TIPO DE FALHA", "SINTOMA", "CAUSA DO DEFEITO",
                            "SOLUÇÃO DO DEFEITO", coluna_comentario]
            elif visao == "Atrasadas":
                base_det = d[d["ATRASADA"]].sort_values("DIAS_ATRASO", ascending=False)
                cols_sel = ["CÓDIGO", "UNIDADE", "STATUS", "PRIORIDADE", "EXEC. PREVISTA", "DIAS_ATRASO",
                            col_tipo_servico, "PLANO DE MANUTENÇÃO", coluna_comentario]
            elif visao == "Programadas fora do prazo":
                base_det = d[_programadas_vencidas(d)].sort_values("EXEC. PREVISTA").copy()
                base_det["DIAS_ATRASO"] = (pd.Timestamp.today().normalize()
                                           - base_det["EXEC. PREVISTA"].dt.normalize()).dt.days
                cols_sel = ["CÓDIGO", "UNIDADE", "STATUS", "PRIORIDADE", "EXEC. PREVISTA", "DIAS_ATRASO",
                            col_tipo_servico, "PLANO DE MANUTENÇÃO", coluna_comentario]
            elif visao == "Pendentes / Abertas":
                base_det = d[d["STATUS_GRUPO"] == "Pendentes / Abertas"].sort_values("ABERTO EM")
                cols_sel = ["CÓDIGO", "UNIDADE", "STATUS", "PRIORIDADE", "ABERTO EM", "IDADE_DIAS", "EXEC. PREVISTA",
                            col_tipo_servico, coluna_comentario]
            elif visao == "Canceladas":
                base_det = d[d["STATUS_GRUPO"] == "Canceladas"]
                cols_sel = ["CÓDIGO", "UNIDADE", "ABERTO EM", "CANCELADO EM", col_tipo_servico, "SOLICITANTE", coluna_comentario]
            elif visao.startswith("Custos"):
                cols_sel = ["CÓDIGO", "UNIDADE", "ABERTO EM", "STATUS", "CUSTO_MAT", "CUSTO_MOE", "CUSTO_TOT"]
            elif visao.startswith("Mão de obra"):
                base_det = d[d["MO_APONTAMENTOS"] > 0].sort_values("MO_HORAS", ascending=False)
                cols_sel = ["CÓDIGO", "UNIDADE", "ABERTO EM", "FINALIZAÇÃO", "STATUS", col_tipo_servico,
                            "MO_APONTAMENTOS", "MO_QTD_MANUTENTORES", "MO_HORAS", "MO_MANUTENTORES"]
            elif visao.startswith("Concluídas sem"):
                base_det = d[(d["STATUS_GRUPO"] == "Concluídas") & (d["MO_APONTAMENTOS"] == 0)].sort_values(
                    "FINALIZAÇÃO", ascending=False)
                cols_sel = ["CÓDIGO", "UNIDADE", "ABERTO EM", "FINALIZAÇÃO", "STATUS", col_tipo_servico,
                            "PLANO DE MANUTENÇÃO", coluna_comentario]
            cols_sel = [c for c in cols_sel if c in base_det.columns]
            st.caption(f"{len(base_det):,} OS".replace(",", "."))
            exib = base_det[cols_sel].copy()
            if "MO_HORAS" in exib.columns:
                exib["MO_HORAS"] = exib["MO_HORAS"].round(2)
            st.dataframe(exib, use_container_width=True, hide_index=True)
            _dl_xlsx, _dl_csv = st.columns(2)
            _assinatura = (visao, tuple(exib.columns), int(pd.util.hash_pandas_object(exib, index=False).sum()))
            if st.session_state.get("excel_pedido") != _assinatura:
                _dl_xlsx.button("📄 Gerar Excel formatado", key="dash_gerar_xlsx", type="primary",
                                use_container_width=True, on_click=st.session_state.__setitem__,
                                args=("excel_pedido", _assinatura))
            else:
                _dl_xlsx.download_button(
                    "⬇️ Baixar tabela em Excel (formatada)", exportar_excel(exib),
                    file_name="OrdemServico_detalhado.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="dash_download_xlsx", type="primary", use_container_width=True)
            _dl_csv.download_button(
                "⬇️ Baixar CSV (mesmo formato da base)", exportar_formato_csv(base_det),
                file_name="OrdemServico_filtrado.csv", mime="text/csv",
                key="dash_download", use_container_width=True)


    total_os = len(d)

    if total_os == 0:
        st.warning("Nenhuma OS encontrada para os filtros selecionados.")
        st.stop()

    hoje = pd.Timestamp.today().normalize()
    fmt_int = _fmt_int
    ap_d = ap_perm[ap_perm["ID"].isin(d["ID"])] if TEM_MO else None   # apontamentos das OS filtradas
    if TEM_MO and manut_escolhidos:
        ap_d = ap_d[ap_d["MANUTENTOR"].map(_norm).isin({_norm(n) for n in manut_escolhidos})]   # com filtro de manutentor, só os apontamentos dele(s)
    _filtros_ativos = ([f"Previstas para hoje ({_hoje_dia:%d/%m/%Y})"] if _ativo_hoje else []) + \
                      (["Programadas fora do prazo"] if _ativo_venc else []) + \
                      ([f"Manutentor: {', '.join(manut_escolhidos)}"] if manut_escolhidos else []) + \
                      ([f"Solicitante: {', '.join(solic_escolhidos)}"] if solic_escolhidos else [])
    filtros_txt = (" · " + " · ".join(_esc(t) for t in _filtros_ativos)) if _filtros_ativos else ""

    # ---------- Faixa executiva ----------
    st.markdown(
        f'<div class="hero"><div>'
        f'<div class="hero-title">Painel Executivo da Manutenção</div>'
        f'<div class="hero-sub">{_esc(unidade_escolhida)} · {base_data}: {periodo_filtro_txt}{filtros_txt}</div></div>'
        f'<div class="hero-badge">{fmt_int(total_os)} OS no período</div></div>',
        unsafe_allow_html=True)

    # ---------- Indicadores ----------
    cont = d["STATUS_GRUPO"].value_counts()
    n_conc = int(cont.get("Concluídas", 0))
    n_prog = int(cont.get("Programadas", 0))
    n_pend = int(cont.get("Pendentes / Abertas", 0))
    n_canc = int(cont.get("Canceladas", 0))
    pct_conc = n_conc / total_os * 100                    # só informativo (% concluídas do total)
    conf_os = calcular_conformidade(n_conc, n_pend)       # conformidade = finalizadas ÷ (finalizadas + pendentes)
    conf_val = 0.0 if pd.isna(conf_os) else conf_os
    conf_txt = "—" if pd.isna(conf_os) else f"{conf_os:.1f}%".replace(".", ",")

    custo_mat, custo_moe = d["CUSTO_MAT"].sum(), d["CUSTO_MOE"].sum()
    custo_tot = custo_mat + custo_moe

    tempo_medio = d["TEMPO_DIAS"].mean()
    tempo_txt = f"{tempo_medio:.1f} dias".replace(".", ",") if pd.notna(tempo_medio) else "N/A"
    n_atras = int(d["ATRASADA"].sum())

    delta_os = delta_custo = None
    base_m = d.dropna(subset=["MES_REF"])
    s_os = base_m.groupby("MES_REF").size().sort_index()
    if len(s_os) >= 2 and s_os.iloc[-2] > 0:
        delta_os = (s_os.iloc[-1] / s_os.iloc[-2] - 1) * 100
    if TEM_CUSTO:
        s_c = base_m.groupby("MES_REF")["CUSTO_TOT"].sum().sort_index()
        if len(s_c) >= 2 and s_c.iloc[-2] > 0:
            delta_custo = (s_c.iloc[-1] / s_c.iloc[-2] - 1) * 100

    abertas = d["STATUS_GRUPO"].isin(["Pendentes / Abertas", "Programadas"])
    n_alta = int(((d["PRIORIDADE"] == "ALTA") & abertas).sum())
    n_emerg = int(d[col_tipo_servico].str.contains("EMERG", na=False).sum())
    tr = d["TEMPO_RESOLUCAO_DIAS"].mean()
    tr_txt = f"{tr:.1f} dias".replace(".", ",") if pd.notna(tr) else "N/A"

    # Painel único e simétrico: volume/status → prazos/desempenho → mão de obra (→ custo)
    cards = [
        card_kpi("Total de OS", fmt_int(total_os), PALETA["azul"], "no período", delta_os, inverso=True),
        card_kpi("Concluídas", fmt_int(n_conc), PALETA["verde"], f"{pct_conc:.1f}% do total".replace(".", ",")),
        card_kpi("Backlog", fmt_int(n_pend), PALETA["roxo"], f"{fmt_int(n_prog)} programadas"),
        card_kpi("Canceladas", fmt_int(n_canc), PALETA["cinza"], f"{n_canc / total_os * 100:.1f}% do total".replace(".", ",")),
        card_kpi("Atrasadas", fmt_int(n_atras), PALETA["vermelho"], "pendentes com execução vencida"),
        card_kpi("Programadas fora do prazo", fmt_int(int(_programadas_vencidas(d).sum())), PALETA["laranja"],
                 f"execução prevista antes de {hoje:%d/%m/%Y}"),
        card_kpi("Prioridade ALTA em aberto", fmt_int(n_alta), PALETA["laranja"], "pendentes + programadas"),
        card_kpi("Corretivas emergenciais", fmt_int(n_emerg), PALETA["vermelho"],
                 f"{n_emerg / total_os * 100:.1f}% do total".replace(".", ",")),
        card_kpi("Conformidade", conf_txt, PALETA["azul_claro"],
                 f"{fmt_int(n_conc)} concl. ÷ ({fmt_int(n_conc)} + {fmt_int(n_pend)} pend.)"),
        card_kpi("Tempo médio", tempo_txt, PALETA["teal"], "previsto → finalização"),
        card_kpi("Tempo de resolução", tr_txt, PALETA["azul_claro"], "abertura → finalização"),
    ]
    if TEM_MO:
        cards += cards_mao_de_obra(d)          # 4 cards (horas, horas/OS, manutentores, cobertura)
    if TEM_CUSTO:
        cards.append(card_kpi("Custo total", moeda_curta(custo_tot), PALETA["vermelho"],
                              f"Mat. {moeda_curta(custo_mat)} · MO {moeda_curta(custo_moe)}", delta_custo, inverso=True))
    st.markdown(grade_kpis(cards), unsafe_allow_html=True)

    # ---------- Destaques automáticos ----------
    dimensoes = {"Plano de manutenção": "PLANO DE MANUTENÇÃO", "Categoria (NLP)": "CATEGORIA_NLP",
                 "Solicitante": "SOLICITANTE", "Tipo de falha": "TIPO DE FALHA", "Sintoma": "SINTOMA"}
    if unidade_escolhida == VISAO_GERAL:
        dimensoes = {"Unidade": "UNIDADE", **dimensoes}
    dimensoes = {k_: v for k_, v in dimensoes.items() if v in d.columns and d[v].notna().any()}
    col_foco = "UNIDADE" if unidade_escolhida == VISAO_GERAL else "PLANO DE MANUTENÇÃO"

    destaques = gerar_destaques(d, col_foco)
    if destaques:
        st.markdown('<div class="insights">' + "".join(f'<span class="chip">{t}</span>' for t in destaques) + '</div>',
                    unsafe_allow_html=True)

    # =================================================================
    # 1) SITUAÇÃO ATUAL — gauge + rosca de status + rosca por tipo
    # =================================================================
    secao("🎯 Situação atual")
    g1, g2, g3 = st.columns(3)

    with g1:
        titulo_grafico("Conformidade geral", "Meta sugerida: ≥ 85%")
        cor_g = PALETA["verde"] if conf_val >= 85 else (PALETA["laranja"] if conf_val >= 60 else PALETA["vermelho"])
        fig_g = go.Figure(go.Indicator(
            mode="gauge+number", value=conf_val,
            number={"suffix": "%", "valueformat": ".1f", "font": {"size": 38, "color": cor_g}},
            gauge={"axis": {"range": [0, 100], "tickwidth": 1, "tickcolor": "#64748B",
                            "tickfont": {"color": "#94A3B8"}},
                   "bar": {"color": cor_g, "thickness": 0.28},
                   "bgcolor": "#16213A", "borderwidth": 0,
                   "steps": [{"range": [0, 60], "color": "rgba(248,113,113,.22)"},
                             {"range": [60, 85], "color": "rgba(251,191,36,.22)"},
                             {"range": [85, 100], "color": "rgba(52,211,153,.22)"}],
                   "threshold": {"line": {"color": "#F1F5F9", "width": 3}, "thickness": 0.8, "value": 85}}))
        estilizar(fig_g, 280, legenda=False)
        fig_g.update_layout(margin=dict(t=30, b=0, l=20, r=20))
        mostrar(fig_g, key="dash_gauge")

    with g2:
        titulo_grafico("Distribuição por status")
        df_st = d["STATUS_GRUPO"].value_counts().reset_index()
        df_st.columns = ["Status", "Quantidade"]
        fig_st = px.pie(df_st, names="Status", values="Quantidade", hole=0.62,
                        color="Status", color_discrete_map=COR_STATUS)
        fig_st.update_traces(textinfo="percent", textposition="outside", sort=False,
                             marker=dict(line=dict(color="#0B1220", width=2)))
        fig_st.add_annotation(text=f"<b>{fmt_int(total_os)}</b><br>OS", showarrow=False, font=dict(size=20, color="#F1F5F9"))
        estilizar(fig_st, 420)
        fig_st.update_layout(legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center", yanchor="top"))
        mostrar(fig_st, key="dash_status")

    with g3:
        titulo_grafico("Mix por tipo de manutenção")
        df_tp = d[col_tipo_servico].astype(str).str.strip().value_counts().head(6).reset_index()
        df_tp.columns = ["Tipo", "Quantidade"]
        fig_tp = px.pie(df_tp, names="Tipo", values="Quantidade", hole=0.62,
                        color_discrete_sequence=px.colors.qualitative.Set2)
        fig_tp.update_traces(textinfo="percent", textposition="outside",
                             marker=dict(line=dict(color="#0B1220", width=2)))
        fig_tp.add_annotation(text=f"<b>{len(df_tp)}</b><br>tipos", showarrow=False, font=dict(size=18, color="#F1F5F9"))
        estilizar(fig_tp, 420)
        fig_tp.update_layout(legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center", yanchor="top"))
        mostrar(fig_tp, key="dash_tipo")

    # =================================================================
    # 2) EVOLUÇÃO & BACKLOG
    # =================================================================
    secao("📈 Evolução e backlog")
    e1, e2 = st.columns([2, 1])

    with e1:
        titulo_grafico("OS por mês e % de conclusão", "Barras = volume por status · Linha = % concluído no mês")
        if base_m["MES_REF"].notna().any():
            agr = base_m.groupby(["MES_REF", "STATUS_GRUPO"]).size().reset_index(name="Qtd")
            fig_ev = make_subplots(specs=[[{"secondary_y": True}]])
            for g in ["Concluídas", "Programadas", "Pendentes / Abertas", "Canceladas"]:
                sub = agr[agr["STATUS_GRUPO"] == g]
                if not sub.empty:
                    fig_ev.add_bar(x=sub["MES_REF"], y=sub["Qtd"], name=g,
                                   marker_color=COR_STATUS[g], secondary_y=False)
            tot_m = base_m.groupby("MES_REF").size()
            conc_m = (base_m[base_m["STATUS_GRUPO"] == "Concluídas"].groupby("MES_REF").size()
                      .reindex(tot_m.index, fill_value=0))
            pct_m = conc_m / tot_m * 100
            fig_ev.add_scatter(x=pct_m.index, y=pct_m.values, name="% concluído",
                               mode="lines+markers", line=dict(color=PALETA["azul"], width=3),
                               marker=dict(size=7), secondary_y=True)
            estilizar(fig_ev, 360)
            fig_ev.update_layout(barmode="stack")
            eixo_mensal(fig_ev)
            fig_ev.update_yaxes(title_text="OS", secondary_y=False)
            fig_ev.update_yaxes(range=[0, 105], ticksuffix="%", showgrid=False, secondary_y=True)
            mostrar(fig_ev, key="dash_evolucao")
        else:
            st.info("Coluna de data indisponível para a evolução temporal.")

    with e2:
        titulo_grafico("Idade do backlog", "OS pendentes por tempo em aberto")
        pend = d[d["STATUS_GRUPO"] == "Pendentes / Abertas"]
        if not pend.empty and pend["ABERTO EM"].notna().any():
            idade = (hoje - pend["ABERTO EM"]).dt.days.dropna()
            faixas = ["0–7 dias", "8–30 dias", "31–90 dias", "> 90 dias"]
            cats = pd.cut(idade, bins=[-1, 7, 30, 90, 10 ** 6], labels=faixas)
            qtds = [int((cats == f).sum()) for f in faixas]
            fig_ag = go.Figure(go.Bar(x=faixas, y=qtds, text=qtds, textposition="outside",
                                      marker_color=["#34D399", "#FBBF24", "#FB923C", "#F87171"]))
            estilizar(fig_ag, 360, legenda=False)
            fig_ag.update_yaxes(showgrid=False, visible=False)
            fig_ag.update_traces(cliponaxis=False)
            mostrar(fig_ag, key="dash_aging")
        else:
            st.success("Nenhuma OS pendente no período. 🎉")

    titulo_grafico("OS por mês e tipo de manutenção", "Volume mensal dividido por tipo (corretiva, checklist, roteiro, melhoria)")
    if base_m["MES_REF"].notna().any():
        agt = base_m.groupby(["MES_REF", col_tipo_servico]).size().reset_index(name="Qtd")
        fig_mt = px.bar(agt, x="MES_REF", y="Qtd", color=col_tipo_servico,
                        color_discrete_sequence=px.colors.qualitative.Set2)
        estilizar(fig_mt, 320)
        fig_mt.update_layout(barmode="stack")
        eixo_mensal(fig_mt)
        fig_mt.update_yaxes(title_text="OS")
        mostrar(fig_mt, key="dash_mes_tipo")

    # =================================================================
    # 3) ONDE ESTÃO OS PROBLEMAS
    # =================================================================
    secao("🏢 Onde estão os problemas")
    p1, p2 = st.columns(2)
    col_dim = None

    with p1:
        if dimensoes:
            dim_nome = next(iter(dimensoes))   # eixo fixo (sem caixa de seleção)
            col_dim = dimensoes[dim_nome]
            titulo_grafico(f"Top 10 — {dim_nome}", "Clique numa barra para abrir o Diagrama de Pareto")
            df_top = d[col_dim].dropna().astype(str).value_counts().head(10).reset_index()
            df_top.columns = ["Item", "Quantidade"]
            df_top["Rotulo"] = df_top["Item"].map(abreviar)
            mapa_rotulos = dict(zip(df_top["Rotulo"], df_top["Item"]))
            fig_set = px.bar(df_top, x="Quantidade", y="Rotulo", orientation="h",
                             color="Quantidade", color_continuous_scale=[[0, "#1E3A8A"], [1, "#60A5FA"]], text="Quantidade")
            fig_set.update_traces(textposition="outside", cliponaxis=False)
            fig_set.update_coloraxes(showscale=False)
            estilizar(fig_set, 380, legenda=False)
            fig_set.update_yaxes(categoryorder="total ascending", title_text="")
            fig_set.update_xaxes(visible=False)

            evento = mostrar(fig_set, key=f"grafico_top10_{st.session_state.get('_gen_top10', 0)}", selecionavel=True)
            try:
                pts = evento.get("selection", {}).get("points", [])
                if pts:
                    y = pts[0].get("y")
                    st.session_state["item_pareto_ativo"] = mapa_rotulos.get(y, y)
            except Exception:
                pass

            opcoes = ["-- Ou selecione o item aqui --"] + sorted(d[col_dim].dropna().astype(str).unique())
            if st.session_state.get("select_item_pareto_direto") not in opcoes:
                st.session_state["select_item_pareto_direto"] = opcoes[0]
            st.selectbox("📊 Seleção rápida para o Diagrama de Pareto:", options=opcoes,
                         key="select_item_pareto_direto", on_change=_sel_pareto_cb)
        else:
            st.info("Sem dados para montar o ranking.")

    with p2:
        titulo_grafico("Mapa de categorias (NLP)", "Área proporcional ao nº de OS")
        df_cat = d["CATEGORIA_NLP"].value_counts().reset_index()
        df_cat.columns = ["Categoria", "Quantidade"]
        fig_tm = px.treemap(df_cat, path=["Categoria"], values="Quantidade",
                            color="Quantidade", color_continuous_scale=[[0, "#134E4A"], [1, "#2DD4BF"]])
        fig_tm.update_traces(texttemplate="<b>%{label}</b><br>%{value}",
                             textfont=dict(size=13, color="#F8FAFC"),
                             marker=dict(cornerradius=4, line=dict(width=2, color="#0B1220")))
        fig_tm.update_coloraxes(showscale=False)
        estilizar(fig_tm, 380, legenda=False)
        fig_tm.update_layout(margin=dict(t=10, b=10, l=0, r=0))
        mostrar(fig_tm, key="dash_treemap")

    # =================================================================
    # 4) PRIORIDADE E TIPO DE FALHA
    # =================================================================
    secao("⚡ Prioridade e tipo de falha")
    q1, q2 = st.columns(2)
    with q1:
        titulo_grafico("Prioridade × status", "Volume por prioridade, dividido por situação da OS")
        ap = d.groupby(["PRIORIDADE", "STATUS_GRUPO"]).size().reset_index(name="Qtd")
        if not ap.empty:
            fig_pr = px.bar(ap, x="PRIORIDADE", y="Qtd", color="STATUS_GRUPO", color_discrete_map=COR_STATUS,
                            category_orders={"PRIORIDADE": ["ALTA", "MEDIA", "MÉDIA", "BAIXA"]})
            estilizar(fig_pr, 340)
            fig_pr.update_layout(barmode="stack")
            fig_pr.update_xaxes(title_text="")
            fig_pr.update_yaxes(title_text="OS")
            mostrar(fig_pr, key="dash_prioridade")
        else:
            st.info("Sem prioridade registrada.")
    with q2:
        titulo_grafico("Tipo de falha (disciplina)", "Somente OS com tipo de falha informado")
        barras_top(d["TIPO DE FALHA"], "dash_tipo_falha", PALETA["roxo"], n=8, altura=340)

    # =================================================================
    # 5) ANÁLISE DE FALHAS (SINTOMA / CAUSA / SOLUÇÃO)
    # =================================================================
    secao("🔧 Análise de falhas (corretivas)")
    f1, f2, f3 = st.columns(3)
    with f1:
        titulo_grafico("Sintomas")
        barras_top(d["SINTOMA"], "dash_sintoma", PALETA["laranja"])
    with f2:
        titulo_grafico("Causas do defeito")
        barras_top(d["CAUSA DO DEFEITO"], "dash_causa", PALETA["vermelho"])
    with f3:
        titulo_grafico("Soluções aplicadas")
        barras_top(d["SOLUÇÃO DO DEFEITO"], "dash_solucao", PALETA["verde"])

    # =================================================================
    # 6) CUSTOS (só aparece se a base tiver colunas de custo)
    # =================================================================
    if TEM_CUSTO:
        secao("💰 Custos")
        c1, c2 = st.columns([2, 1])
        with c1:
            titulo_grafico("Custo mensal (materiais + mão de obra externa)")
            cm = (d.dropna(subset=["MES_REF"]).groupby("MES_REF")[["CUSTO_MAT", "CUSTO_MOE"]]
                  .sum().reset_index())
            fig_cm = go.Figure()
            fig_cm.add_bar(x=cm["MES_REF"], y=cm["CUSTO_MAT"], name="Materiais", marker_color=PALETA["verde"])
            fig_cm.add_bar(x=cm["MES_REF"], y=cm["CUSTO_MOE"], name="Mão de obra externa", marker_color=PALETA["laranja"])
            estilizar(fig_cm, 340)
            fig_cm.update_layout(barmode="stack")
            eixo_mensal(fig_cm)
            fig_cm.update_yaxes(tickprefix="R$ ", tickformat=",.0f")
            mostrar(fig_cm, key="dash_custo_mensal")
        with c2:
            titulo_grafico("Top 8 categorias por custo")
            cc = (d.groupby("CATEGORIA_NLP")["CUSTO_TOT"].sum()
                  .sort_values(ascending=False).head(8).reset_index())
            cc["Texto"] = cc["CUSTO_TOT"].apply(moeda_curta)
            fig_cc = px.bar(cc, x="CUSTO_TOT", y="CATEGORIA_NLP", orientation="h", text="Texto")
            fig_cc.update_traces(marker_color=PALETA["vermelho"], textposition="outside", cliponaxis=False)
            estilizar(fig_cc, 340, legenda=False)
            fig_cc.update_yaxes(categoryorder="total ascending", title_text="")
            fig_cc.update_xaxes(visible=False)
            mostrar(fig_cc, key="dash_custo_cat")

    # =================================================================
    # 6b) MÃO DE OBRA (2ª base: MaoDeObra.csv, ligada pelo id da OS)
    # =================================================================
    if TEM_MO:
        secao("👷 Mão de obra")
        if manut_escolhidos:
            st.caption("🎯 Filtro de manutentor ativo: os gráficos e tabelas abaixo mostram só os apontamentos de "
                       f"{', '.join(manut_escolhidos)}; os KPIs de horas das OS somam todos os manutentores que atuaram nelas.")
        if ap_d is None or ap_d.empty or ap_d["HORAS"].sum() == 0:
            st.info("Nenhum apontamento de mão de obra para as OS e filtros selecionados.")
        else:
            n_anom = int(ap_d["AP_ANOMALO"].sum())
            if n_anom:
                h_desc = ap_d.loc[ap_d["AP_ANOMALO"], "MINUTOS"].sum() / 60
                st.caption(f"ℹ️ {n_anom} apontamento(s) acima de {LIMITE_MIN_APONTAMENTO // 60} h seguidas "
                           f"(≈ {_fmt_horas(h_desc)}) foram desconsiderados — provavelmente ficaram abertos no sistema.")

            m1, m2 = st.columns([2, 1])
            with m1:
                titulo_grafico("Horas por mês e tipo de manutenção", "Horas apontadas no mês de início do apontamento")
                ap_graf = ap_d.dropna(subset=["MES_REF"])
                if data_inicio is not None:
                    ap_graf = ap_graf[(ap_graf["INICIO"].dt.date >= data_inicio) & (ap_graf["INICIO"].dt.date <= data_fim)]
                hm = (ap_graf.groupby(["MES_REF", "TIPO DE MANUTENÇÃO"])["HORAS"]
                      .sum().reset_index())
                fig_hm2 = px.bar(hm, x="MES_REF", y="HORAS", color="TIPO DE MANUTENÇÃO",
                                 color_discrete_sequence=px.colors.qualitative.Set2)
                estilizar(fig_hm2, 360)
                fig_hm2.update_layout(barmode="stack")
                eixo_mensal(fig_hm2)
                fig_hm2.update_yaxes(title_text="Horas")
                mostrar(fig_hm2, key="dash_mo_mes")
            with m2:
                titulo_grafico("Horas por manutentor", "Top 10 · soma dos apontamentos")
                barras_valores(ap_d.groupby("MANUTENTOR")["HORAS"].sum().sort_values(ascending=False).head(10),
                               "dash_mo_manutentor", PALETA["teal"], _fmt_horas, altura=360)

            m3, m4 = st.columns(2)
            with m3:
                titulo_grafico("Horas por categoria (NLP)", "Onde a equipe gasta mais tempo")
                barras_valores(ap_d.groupby("CATEGORIA_NLP")["HORAS"].sum().sort_values(ascending=False).head(8),
                               "dash_mo_categoria", PALETA["azul_claro"], _fmt_horas)
            with m4:
                if unidade_escolhida == VISAO_GERAL:
                    titulo_grafico("Horas por unidade", "Soma dos apontamentos nas OS de cada unidade")
                    barras_valores(ap_d.groupby("UNIDADE")["HORAS"].sum().sort_values(ascending=False).head(10),
                                   "dash_mo_unidade", PALETA["roxo"], _fmt_horas)
                else:
                    titulo_grafico("Esforço médio por tipo de manutenção", "Horas médias por OS (só OS com apontamento)")
                    d_com = d[d["MO_APONTAMENTOS"] > 0]
                    barras_valores(d_com.groupby("TIPO DE MANUTENÇÃO")["MO_HORAS"].mean().sort_values(ascending=False),
                                   "dash_mo_tipo", PALETA["roxo"], lambda h: _fmt_horas(h, 1))

            with st.expander("👷 Detalhar por manutentor", expanded=False):
                tb = (ap_d.groupby("MANUTENTOR")
                      .agg(Apontamentos=("ID", "size"), OS=("ID", "nunique"), Horas=("HORAS", "sum"),
                           Unidades=("UNIDADE", "nunique"))
                      .sort_values("Horas", ascending=False).reset_index()
                      .rename(columns={"MANUTENTOR": "Manutentor"}))
                tb["Horas por OS"] = (tb["Horas"] / tb["OS"]).round(1)
                tb["Horas"] = tb["Horas"].round(1)
                st.dataframe(tb, use_container_width=True, hide_index=True)
                cols_ap = [c for c in ["ID", "CÓDIGO", "UNIDADE", "TIPO DE MANUTENÇÃO", "CATEGORIA_NLP", "MANUTENTOR",
                                       "INICIO", "TERMINO", "MINUTOS", "HORAS", "AP_ANOMALO"] if c in ap_d.columns]
                st.download_button("⬇️ Baixar apontamentos (CSV)",
                                   ap_d[cols_ap].to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                                   file_name="apontamentos_mao_de_obra.csv", mime="text/csv", key="dash_mo_download")

    # =================================================================
    # 7) PADRÕES E DESEMPENHO
    # =================================================================
    secao("🔬 Padrões e desempenho")
    h1, h2 = st.columns(2)

    with h1:
        titulo_grafico("Mapa de calor: categoria × mês", "Últimos 12 meses · top 8 categorias")
        if d["MES_REF"].notna().any():
            meses = sorted(d["MES_REF"].dropna().unique())[-12:]
            top_cats = d["CATEGORIA_NLP"].value_counts().head(8).index
            sub = d[d["MES_REF"].isin(meses) & d["CATEGORIA_NLP"].isin(top_cats)]
            ct = pd.crosstab(sub["CATEGORIA_NLP"], sub["MES_REF"]).reindex(columns=meses, fill_value=0)
            ct = ct.loc[ct.sum(axis=1).sort_values().index]
            fig_hm = go.Figure(go.Heatmap(
                z=ct.values, x=[pd.Timestamp(m).strftime("%m/%Y") for m in ct.columns], y=list(ct.index),
                colorscale=[[0, "#16213A"], [1, "#3B82F6"]], texttemplate="%{z}",
                textfont=dict(color="#F1F5F9"), xgap=2, ygap=2, showscale=False,
                hovertemplate="%{y}<br>%{x}: %{z} OS<extra></extra>"))
            estilizar(fig_hm, 360, legenda=False)
            fig_hm.update_yaxes(showgrid=False)
            mostrar(fig_hm, key="dash_heatmap")
        else:
            st.info("Dados insuficientes para o mapa de calor.")

    with h2:
        titulo_grafico("Tempo médio de atendimento por categoria", "Em dias (previsto → finalização)")
        if d["TEMPO_DIAS"].notna().any():
            tm = (d.groupby("CATEGORIA_NLP")["TEMPO_DIAS"].mean().dropna()
                  .sort_values(ascending=False).head(8).reset_index())
            tm["Texto"] = tm["TEMPO_DIAS"].apply(lambda x: f"{x:.1f} d".replace(".", ","))
            fig_tm2 = px.bar(tm, x="TEMPO_DIAS", y="CATEGORIA_NLP", orientation="h", text="Texto")
            fig_tm2.update_traces(marker_color=PALETA["teal"], textposition="outside", cliponaxis=False)
            estilizar(fig_tm2, 360, legenda=False)
            fig_tm2.update_yaxes(categoryorder="total ascending", title_text="")
            fig_tm2.update_xaxes(visible=False)
            mostrar(fig_tm2, key="dash_tempo_cat")
        else:
            st.info("Colunas de datas (execução prevista / finalização) indisponíveis.")

    # =================================================================
    # 8) DIAGRAMA DE PARETO (abre ao clicar no ranking)
    # =================================================================
    item_ativo = st.session_state.get("item_pareto_ativo")
    if item_ativo and col_dim:
        secao(f"📊 Diagrama de Pareto de falhas — {abreviar(item_ativo, 80)}")
        pc1, pc2 = st.columns([1, 3])
        with pc1:
            st.button("❌ Fechar Pareto", key="btn_fechar_pareto", on_click=_fechar_pareto_cb)
        with pc2:
            eixos = {"Categoria (NLP)": "CATEGORIA_NLP", "Sintoma": "SINTOMA", "Causa do defeito": "CAUSA DO DEFEITO",
                     "Solução": "SOLUÇÃO DO DEFEITO", "Observação de abertura": coluna_comentario}
            eixo_nome = st.selectbox("Eixo de falhas do Pareto", list(eixos), key="eixo_pareto")
        col_falha = eixos[eixo_nome]

        base_p = d[d[col_dim].astype(str) == str(item_ativo)]
        serie_f = base_p[col_falha].dropna().astype(str).str.replace(r"\s+", " ", regex=True).str.slice(0, 60)
        if not serie_f.empty:
            dp = serie_f.value_counts().head(15).reset_index()
            dp.columns = ["Falha", "Quantidade"]
            dp["Acum"] = dp["Quantidade"].cumsum() / dp["Quantidade"].sum() * 100

            fig_p = make_subplots(specs=[[{"secondary_y": True}]])
            fig_p.add_bar(x=dp["Falha"], y=dp["Quantidade"], name="Ocorrências",
                          marker_color=PALETA["azul"], text=dp["Quantidade"], textposition="outside",
                          secondary_y=False)
            fig_p.add_scatter(x=dp["Falha"], y=dp["Acum"], name="Acumulado %", mode="lines+markers",
                              line=dict(color=PALETA["vermelho"], width=3), secondary_y=True)
            fig_p.add_hline(y=80, line_dash="dash", line_color="#94A3B8",
                            annotation_text="80%", secondary_y=True)
            estilizar(fig_p, 420)
            fig_p.update_xaxes(tickangle=-35)
            fig_p.update_yaxes(title_text="Ocorrências", secondary_y=False)
            fig_p.update_yaxes(range=[0, 105], ticksuffix="%", showgrid=False, secondary_y=True)
            mostrar(fig_p, key="dash_pareto")
        else:
            st.warning(f"Não há dados de '{eixo_nome}' para '{abreviar(item_ativo, 60)}'. Tente outro eixo de falhas.")


elif st.session_state.aba_ativa == "busca":
    st.subheader("🔍 Pesquisa Textual & Geração de Relatórios por IA")

    termo_pesquisa = st.text_input(
        "Digite um termo para pesquisar nas observações, planos, sintomas, causas, soluções, unidades e manutentores "
        "(ex: ar condicionado, vazamento, bomba, piscina):",
        key="termo_pesquisa"
    )

    if termo_pesquisa:
        termo_busca = _norm(termo_pesquisa)

        df_resultado = df[df["TEXTO_COMPLETO"].str.contains(re.escape(termo_busca), na=False)]

        st.markdown(f"**Registros encontrados:** {len(df_resultado):,} de {len(df):,}".replace(",", "."))

        if len(df_resultado) > 0:
            st.markdown("---")
            col_r1, col_r2 = st.columns([2, 1])
            with col_r1:
                st.write(f"Gerar relatório executivo automatizado por Inteligência Artificial para os resultados de **'{termo_pesquisa}'**?")
            with col_r2:
                if st.button("🤖 Gerar Relatório IA", use_container_width=True):
                    with st.spinner("Gerando relatório com IA via Groq..."):
                        relatorio_gerado = gerar_relatorio_ia(termo_pesquisa, df_resultado, groq_api_key_input)
                        st.session_state.relatorio_gerado = relatorio_gerado
                        st.session_state.termo_relatorio = termo_pesquisa

            if "relatorio_gerado" in st.session_state:
                st.markdown("---")
                st.markdown(f"### 📋 Relatório Executivo da IA para: *{st.session_state.get('termo_relatorio', '')}*")
                st.markdown(st.session_state.relatorio_gerado)

                serie_tabela = extrair_dados_tabela_markdown(st.session_state.relatorio_gerado)
                if serie_tabela is not None and not serie_tabela.empty:
                    st.markdown("#### 📊 Gráfico extraído do Relatório")
                    fig_rel = px.bar(x=[abreviar(i, 50) for i in serie_tabela.index], y=serie_tabela.values,
                                     labels={'x': 'Área/Problema', 'y': 'Frequência'})
                    fig_rel.update_traces(marker_color=PALETA["azul_claro"])
                    estilizar(fig_rel, 340, legenda=False)
                    mostrar(fig_rel, key="rel_ia_grafico")

            st.markdown("---")
            st.markdown("#### 📋 Listagem das OS Encontradas")
            cols_exibir = [c for c in ["CÓDIGO", "UNIDADE", "ABERTO EM", "STATUS", "TIPO DE MANUTENÇÃO", "PLANO DE MANUTENÇÃO",
                                       "CATEGORIA_NLP", "MAQUINA", "PREV_MANUTENTORES", "MO_MANUTENTORES",
                                       "PREV_SITUACAO", coluna_comentario] if c in df_resultado.columns]
            st.dataframe(df_resultado[cols_exibir], use_container_width=True, hide_index=True)
            st.download_button("⬇️ Baixar resultado (CSV no mesmo formato da base)",
                               exportar_formato_csv(df_resultado), file_name="OrdemServico_pesquisa.csv",
                               mime="text/csv", key="busca_download")
        else:
            st.warning("Nenhuma Ordem de Serviço encontrada com o termo informado.")

elif st.session_state.aba_ativa == "nlp":
    st.subheader("🔍 Detalhamento por Categoria e Itens relacionados")

    df_n = df_filtrado_dashboard
    categorias_disponiveis = ["-- Selecione uma categoria --", "Todas"] + sorted(df_n["CATEGORIA_NLP"].dropna().unique())

    cat_selecionada = st.selectbox(
        "Selecione uma Categoria para abrir e ver os itens:",
        options=categorias_disponiveis,
        index=0
    )

    if cat_selecionada and cat_selecionada != "-- Selecione uma categoria --":
        if cat_selecionada == "Todas":
            df_cat = df_n.copy()
            st.write(f"Exibindo registros de **Todas** as categorias (filtradas): **{len(df_cat):,}**".replace(",", "."))
        else:
            df_cat = df_n[df_n["CATEGORIA_NLP"] == cat_selecionada]
            st.write(f"Total de registros na categoria **{cat_selecionada}**: **{len(df_cat):,}**".replace(",", "."))

        dims_nlp = {"Plano de manutenção": "PLANO DE MANUTENÇÃO", "Sintoma": "SINTOMA",
                    "Causa do defeito": "CAUSA DO DEFEITO", "Solução": "SOLUÇÃO DO DEFEITO",
                    "Tipo de falha": "TIPO DE FALHA", "Solicitante": "SOLICITANTE", "Tipo de manutenção": col_tipo_servico,
                    "Equipamento": "MAQUINA", "Manutentor previsto": "PREV_MANUTENTORES",
                    "Previsto x executado": "PREV_SITUACAO"}
        if unidade_escolhida == VISAO_GERAL:
            dims_nlp = {"Unidade": "UNIDADE", **dims_nlp}
        dims_nlp = {k_: v for k_, v in dims_nlp.items() if df_cat[v].notna().any()}

        if dims_nlp:
            dim_n_nome = st.selectbox("Detalhar por:", list(dims_nlp), key=f"dim_nlp_{cat_selecionada}")
            col_item = dims_nlp[dim_n_nome]
            st.markdown(f"##### ⚙️ Itens relacionados (Coluna: `{col_item}`)")

            df_ranking = df_cat[col_item].dropna().astype(str).value_counts().reset_index()
            df_ranking.columns = [dim_n_nome, "Quantidade"]

            evento_tabela = st.dataframe(
                df_ranking,
                use_container_width=True,
                hide_index=True,
                selection_mode="single-row",
                on_select="rerun",
                key=f"tabela_ranking_{cat_selecionada}_{col_item}"
            )

            linhas_selecionadas = evento_tabela.get("selection", {}).get("rows", [])

            item_via_tabela = None
            if linhas_selecionadas:
                item_via_tabela = str(df_ranking.iloc[linhas_selecionadas[0]][dim_n_nome])

            st.markdown("---")
            st.markdown("#### 📋 Ordens de Serviço Específicas")

            lista_itens = [f"-- Selecione ({dim_n_nome}) --"] + sorted(df_cat[col_item].dropna().astype(str).unique())

            index_inicial = 0
            if item_via_tabela and item_via_tabela in lista_itens:
                index_inicial = lista_itens.index(item_via_tabela)

            item_selecionado = st.selectbox(
                f"Selecione um item ({dim_n_nome}) para ver as Ordens de Serviço detalhadas:",
                lista_itens,
                index=index_inicial,
                key=f"select_item_{cat_selecionada}_{col_item}"
            )

            item_ativo_nlp = item_via_tabela if item_via_tabela else item_selecionado

            if item_ativo_nlp and not item_ativo_nlp.startswith("-- Selecione"):
                df_os_item = df_cat[df_cat[col_item].astype(str) == item_ativo_nlp]
                st.info(f"Exibindo **{len(df_os_item)}** Ordem(ns) de Serviço para: **{item_ativo_nlp}**")

                # Copia as OS selecionadas para acrescentar o manutentor executor
                df_os_detalhe = df_os_item.copy()
                
                if TEM_MO and "ap_perm" in globals() and not ap_perm.empty:
                    manutentores_por_os = (
                        ap_perm.dropna(subset=["ID"])
                        .groupby("ID")["MANUTENTOR"]
                        .agg(lambda nomes: "; ".join(sorted(set(
                            str(n).strip() for n in nomes.dropna()
                            if str(n).strip() and str(n).strip().upper() != "NÃO INFORMADO"
                        ))) or "Não informado")
                    )
                
                    df_os_detalhe["Manutentor executor"] = (
                        df_os_detalhe["ID"].map(manutentores_por_os).fillna("Não informado")
                    )
                else:
                    df_os_detalhe["Manutentor executor"] = "Não informado"
                
                candidatos_cols = [
                    "CÓDIGO", "UNIDADE", "ABERTO EM", "EXEC. PREVISTA",
                    "FINALIZAÇÃO", "STATUS", "Manutentor executor",
                    col_tipo_servico, "PRIORIDADE", "MAQUINA", "PREV_MANUTENTORES", "PREV_SITUACAO",
                    col_item, coluna_comentario
                ]
                
                cols_mostrar = list(dict.fromkeys(
                    c for c in candidatos_cols if c in df_os_detalhe.columns
                ))
                
                st.dataframe(
                    df_os_detalhe[cols_mostrar],
                    use_container_width=True,
                    hide_index=True
                )
            else:
                st.info("👈 Clique em uma linha na tabela acima ou selecione um item no menu para carregar as Ordens de Serviço específicas.")
        else:
            st.info("Nenhuma informação adicional (plano, sintoma, causa...) registrada para esta categoria.")

elif st.session_state.aba_ativa == "chat":
    st.subheader("💬 Chat Inteligente sobre a Base de Dados")
    st.write("Pergunte em linguagem natural: contagens, rankings, evolução mensal, OS atrasadas, "
             "problemas recorrentes, OS específicas, comparações entre unidades, horas por manutentor, "
             "solicitações por equipamento/solicitante etc. (o chat cruza OS, mão de obra e solicitações).")

    col_c1, col_c2 = st.columns([3, 1])
    with col_c1:
        usar_filtros = st.checkbox("Usar os filtros do dashboard (status, tipo, prioridade, período)", value=False)
    with col_c2:
        if st.button("🧹 Limpar conversa", use_container_width=True):
            st.session_state.mensagens_chat = []
            st.rerun()

    base_chat = df_filtrado_dashboard if usar_filtros else df
    st.caption(f"Base consultada: **{len(base_chat):,}** registros · {unidade_escolhida}".replace(",", "."))

    # ---- Campo de pergunta (sempre visível) ----
    with st.form("form_chat", clear_on_submit=True):
        pergunta = st.text_input(
            "✍️ Digite sua pergunta",
            placeholder="Ex: Quantas OS pendentes temos por unidade?"
        )
        enviado = st.form_submit_button("Enviar pergunta", use_container_width=True, type="primary")

    if enviado and pergunta.strip():
        historico_anterior = list(st.session_state.mensagens_chat)
        st.session_state.mensagens_chat.append({"role": "user", "content": pergunta.strip()})
        with st.spinner("Pesquisando na base e analisando..."):
            resposta, evidencia, resumo_busca = responder_pergunta_livre_com_todo_arquivo(
                pergunta.strip(), base_chat, groq_api_key_input,
                historico=historico_anterior, termo_busca=None,
                df_ap=(ap_perm[ap_perm["ID"].isin(base_chat["ID"])] if TEM_MO else None),
                df_ss=(ss_perm[ss_perm["ID"].isin(base_chat["ID"])] if TEM_SS else None)
            )
        st.session_state.mensagens_chat.append(
            {"role": "assistant", "content": resposta, "evidencia": evidencia, "busca": resumo_busca}
        )

    # ---- Histórico da conversa ----
    st.markdown("---")
   # if not st.session_state.mensagens_chat:
     #   st.info("Faça sua primeira pergunta acima 👆")
    for msg in st.session_state.mensagens_chat:
        with st.chat_message(msg["role"]):
            if msg.get("busca"):
                st.caption(f"🔎 Pesquisa aplicada: {msg['busca']}")
            st.markdown(msg["content"])
            ev = msg.get("evidencia")
            if ev is not None and len(ev) > 0:
                with st.expander(f"📋 Ver as OS usadas nesta resposta ({len(ev)} exibidas)"):
                    st.dataframe(ev, use_container_width=True, hide_index=True)
