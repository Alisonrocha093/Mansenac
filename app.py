# -*- coding: utf-8 -*-
"""
GESTÃO DE ORDENS DE SERVIÇO - SENAC
Nova arquitetura baseada no app2.py, com banco único OrdemServico em CSV.

Execução:
    pip install -r requirements.txt
    streamlit run app.py

Opcional (IA Groq): configure GROQ_API_KEY em .streamlit/secrets.toml
ou informe a chave na barra lateral.
"""

import io
import os
import re
import unicodedata
from datetime import date

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

try:
    from groq import Groq
except Exception:
    Groq = None


# ---------------------------------------------------------------------
# CONFIGURAÇÃO E IDENTIDADE VISUAL
# ---------------------------------------------------------------------
st.set_page_config(
    page_title="Gestão de Ordens de Serviço | SENAC",
    page_icon="🛠️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
:root {
 --bg:#0B1220; --surface:#111A2E; --surface2:#16213A;
 --border:#243049; --text:#E2E8F0; --muted:#94A3B8; --accent:#60A5FA;
}
.stApp,[data-testid="stAppViewContainer"]{background:var(--bg);color:var(--text)}
[data-testid="stSidebar"]{background:#0E1628;border-right:1px solid var(--border)}
h1,h2,h3,h4{color:#F1F5F9!important}
p,label,[data-testid="stWidgetLabel"]{color:#CBD5E1}
[data-testid="stMetric"]{background:var(--surface);border:1px solid var(--border);
 padding:14px;border-radius:12px}
[data-testid="stMetricValue"]{color:#F1F5F9}
[data-testid="stExpander"]{background:var(--surface);border:1px solid var(--border);border-radius:10px}
[data-testid="stFileUploaderDropzone"]{background:var(--surface);border:1px dashed var(--border)}
.stButton button,.stDownloadButton button{border-radius:9px}
.hero{padding:22px 26px;border-radius:14px;margin-bottom:18px;
 background:linear-gradient(135deg,#0F2A5C,#1D4ED8);border:1px solid #3B82F6}
.hero h2{margin:0;color:white!important}.hero p{margin:5px 0 0;color:#DBEAFE}
.small-muted{color:#94A3B8;font-size:.85rem}
</style>
""", unsafe_allow_html=True)

RAW_PREFIX = "OrdemServico[Column1."
COL = {
    "id": RAW_PREFIX + "idOrdemServico]",
    "codigo": RAW_PREFIX + "codigoOrdemServio]",
    "status": RAW_PREFIX + "status]",
    "tipo_manutencao": RAW_PREFIX + "tipoManutencao]",
    "solicitante": RAW_PREFIX + "solicitante]",
    "abertura": RAW_PREFIX + "dataAbertura]",
    "prevista": RAW_PREFIX + "dataExecucaoPrevista]",
    "unidade": RAW_PREFIX + "unidade]",
    "prioridade": RAW_PREFIX + "prioridade]",
    "tipo_falha": RAW_PREFIX + "tipoFalha]",
    "finalizacao": RAW_PREFIX + "dataFinalizacao]",
    "sintoma": RAW_PREFIX + "sintoma]",
    "causa": RAW_PREFIX + "causaDefeito]",
    "solucao": RAW_PREFIX + "solucaoDefeito]",
    "observacao": RAW_PREFIX + "observacaoAbertura]",
    "plano": RAW_PREFIX + "nomePlanoManutencao]",
    "cancelamento": RAW_PREFIX + "dataCancelamento]",
}

ALIAS = {
    "ID OS": "ID_OS", "CÓDIGO OS": "CODIGO_OS", "STATUS": "STATUS",
    "TIPO DE MANUTENÇÃO": "TIPO_MANUTENCAO", "SOLICITANTE": "SOLICITANTE",
    "DATA DE ABERTURA": "DATA_ABERTURA", "DATA EXECUÇÃO PREVISTA": "DATA_PREVISTA",
    "UNIDADE": "UNIDADE", "PRIORIDADE": "PRIORIDADE", "TIPO DE FALHA": "TIPO_FALHA",
    "DATA DE FINALIZAÇÃO": "DATA_FINALIZACAO", "SINTOMA": "SINTOMA",
    "CAUSA DO DEFEITO": "CAUSA_DEFEITO", "SOLUÇÃO DO DEFEITO": "SOLUCAO_DEFEITO",
    "OBSERVAÇÃO DE ABERTURA": "OBSERVACAO_ABERTURA",
    "PLANO DE MANUTENÇÃO": "PLANO_MANUTENCAO", "DATA DE CANCELAMENTO": "DATA_CANCELAMENTO",
}
DATE_COLS = ["DATA_ABERTURA", "DATA_PREVISTA", "DATA_FINALIZACAO", "DATA_CANCELAMENTO"]
TEXT_COLS = ["STATUS","TIPO_MANUTENCAO","SOLICITANTE","UNIDADE","PRIORIDADE",
             "TIPO_FALHA","SINTOMA","CAUSA_DEFEITO","SOLUCAO_DEFEITO",
             "OBSERVACAO_ABERTURA","PLANO_MANUTENCAO"]


# ---------------------------------------------------------------------
# LEITURA CSV ROBUSTA E MAPEAMENTO DA BASE
# ---------------------------------------------------------------------
def ler_csv(upload):
    """Lê CSV com BOM/acentos e delimitadores comuns; tenta preservar todas as linhas."""
    if hasattr(upload, "getvalue"):
        bruto = upload.getvalue()
    elif hasattr(upload, "read"):
        bruto = upload.read()
    else:
        bruto = upload
    erros = []
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin1"):
        for sep in (",", ";", "\t", "|"):
            try:
                d = pd.read_csv(
                    io.BytesIO(bruto), encoding=enc, sep=sep,
                    engine="python", on_bad_lines="warn",
                    dtype=str, keep_default_na=False,
                )
                if len(d.columns) > 1:
                    return d
            except Exception as exc:
                erros.append(str(exc))
    raise ValueError("Não foi possível interpretar o CSV. " + (erros[-1] if erros else ""))


def normalizar_nome_coluna(nome):
    s = unicodedata.normalize("NFKD", str(nome))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9]+", "", s.upper())


def adaptar_base(bruta):
    """Mantém todas as colunas originais e cria aliases padronizados para análise."""
    d = bruta.copy()
    d.columns = [str(c).strip() for c in d.columns]
    canonical = {
        "id":"ID_OS", "codigo":"CODIGO_OS", "status":"STATUS",
        "tipo_manutencao":"TIPO_MANUTENCAO", "solicitante":"SOLICITANTE",
        "abertura":"DATA_ABERTURA", "prevista":"DATA_PREVISTA",
        "unidade":"UNIDADE", "prioridade":"PRIORIDADE", "tipo_falha":"TIPO_FALHA",
        "finalizacao":"DATA_FINALIZACAO", "sintoma":"SINTOMA",
        "causa":"CAUSA_DEFEITO", "solucao":"SOLUCAO_DEFEITO",
        "observacao":"OBSERVACAO_ABERTURA", "plano":"PLANO_MANUTENCAO",
        "cancelamento":"DATA_CANCELAMENTO",
    }
    reverse = {normalizar_nome_coluna(v): canonical[k] for k, v in COL.items()}
    friendly = {normalizar_nome_coluna(v): v for v in canonical.values()}
    for origem in list(d.columns):
        norm = normalizar_nome_coluna(origem)
        chave = reverse.get(norm) or friendly.get(norm)
        if chave and chave not in d.columns:
            d[chave] = d[origem]

    for c in DATE_COLS:
        if c in d.columns:
            d[c] = pd.to_datetime(d[c].replace("", np.nan), errors="coerce", dayfirst=False)

    for c in TEXT_COLS:
        if c in d.columns:
            d[c] = d[c].replace("", np.nan).astype("string").str.strip()

    if "DATA_ABERTURA" in d.columns:
        d["ANO"] = d["DATA_ABERTURA"].dt.year
        d["MES"] = d["DATA_ABERTURA"].dt.month
        d["ANO_MES"] = d["DATA_ABERTURA"].dt.to_period("M").astype("string")
    if "DATA_ABERTURA" in d.columns and "DATA_FINALIZACAO" in d.columns:
        dur = (d["DATA_FINALIZACAO"] - d["DATA_ABERTURA"]).dt.total_seconds() / 86400
        d["TEMPO_ATENDIMENTO_DIAS"] = dur.where(dur >= 0)
    else:
        d["TEMPO_ATENDIMENTO_DIAS"] = np.nan

    if "STATUS" in d.columns:
        def grupo_status(x):
            t = normalizar_nome_coluna(x)
            if any(k in t for k in ["FINALIZ", "CONCLUID", "FECHAD", "ENCERRAD"]):
                return "Concluídas"
            if "CANCEL" in t:
                return "Canceladas"
            if any(k in t for k in ["PROGRAM", "PLANEJ"]):
                return "Programadas"
            return "Pendentes / Abertas"
        d["STATUS_GRUPO"] = d["STATUS"].map(grupo_status)
    else:
        d["STATUS_GRUPO"] = "Não informado"

    texto_cols = [c for c in ["TIPO_FALHA","SINTOMA","CAUSA_DEFEITO","SOLUCAO_DEFEITO",
                              "OBSERVACAO_ABERTURA","PLANO_MANUTENCAO"] if c in d.columns]
    d["TEXTO_BUSCA"] = d[texto_cols].fillna("").astype(str).agg(" ".join, axis=1).str.lower()
    d["CATEGORIA_NLP"] = classificar_categoria(d)
    return d


def classificar_categoria(d):
    """Classificação por regras sobre os campos descritivos disponíveis."""
    texto = d.get("TEXTO_BUSCA", pd.Series("", index=d.index)).fillna("").str.lower()
    regras = [
        ("Hidráulica / Saneamento", ["agua","vazamento","torneira","tubul","esgoto","bomba d'agua","ralo"]),
        ("Elétrica", ["eletric","lampada","ilumin","tomada","disjuntor","energia","fio","cabo"]),
        ("Climatização / Refrigeração", ["ar condicionado","climat","refrig","compressor","evaporadora"]),
        ("Civil / Edificações", ["parede","piso","telhado","infiltra","porta","janela","alvenaria","forro"]),
        ("Pintura / Acabamento", ["pintura","tinta","gesso","mofo","massa corrida"]),
        ("Mecânica", ["motor","rolamento","correia","engrenagem","mecan"]),
        ("Equipamentos", ["equipamento","impressora","computador","projetor","televisao"]),
        ("Prevenção e Incêndio", ["extintor","hidrante","incendio","sprinkler"]),
        ("Telecomunicações / TI", ["internet","wifi","rede","camera","cftv","telefon"]),
        ("Mobiliário", ["cadeira","mesa","armario","mobiliario","gaveta"]),
        ("Limpeza / Conservação", ["limpeza","higien","dedet","praga","residuo"]),
    ]
    resultado = pd.Series("Outros / Diversos", index=d.index, dtype="object")
    for categoria, termos in regras:
        mask = texto.apply(lambda t: any(x in t for x in termos)) & (resultado == "Outros / Diversos")
        resultado.loc[mask] = categoria
    return resultado


@st.cache_data(show_spinner=False)
def carregar_csv_bytes(conteudo):
    d = ler_csv(io.BytesIO(conteudo))
    return adaptar_base(d)


# ---------------------------------------------------------------------
# UTILITÁRIOS
# ---------------------------------------------------------------------
def moeda(v):
    try:
        return ("R$ {:,.2f}".format(float(v))).replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return "R$ 0,00"


def col_existe(d, c):
    return c in d.columns and d[c].notna().any()


def aplicar_filtros(d, unidades, periodo, status, prioridade, tipo):
    x = d.copy()
    if "UNIDADE" in x.columns and unidades:
        x = x[x["UNIDADE"].astype(str).isin(unidades)]
    if periodo and len(periodo) == 2 and "DATA_ABERTURA" in x.columns:
        ini, fim = pd.Timestamp(periodo[0]), pd.Timestamp(periodo[1]) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
        x = x[x["DATA_ABERTURA"].between(ini, fim) | x["DATA_ABERTURA"].isna()]
    if status != "Todas" and "STATUS_GRUPO" in x.columns:
        x = x[x["STATUS_GRUPO"] == status]
    if prioridade != "Todas" and "PRIORIDADE" in x.columns:
        x = x[x["PRIORIDADE"].astype(str) == prioridade]
    if tipo != "Todos" and "TIPO_MANUTENCAO" in x.columns:
        x = x[x["TIPO_MANUTENCAO"].astype(str) == tipo]
    return x


def tabela_download(d, nome):
    return st.download_button(
        "⬇️ Exportar CSV",
        d.to_csv(index=False, sep=";", decimal=",", encoding="utf-8-sig").encode("utf-8-sig"),
        file_name=nome, mime="text/csv", use_container_width=True,
    )


def chart_layout(fig, height=360):
    fig.update_layout(
        height=height, paper_bgcolor="#111A2E", plot_bgcolor="#111A2E",
        font_color="#E2E8F0", margin=dict(l=20,r=20,t=45,b=35),
        legend=dict(bgcolor="rgba(0,0,0,0)"),
    )
    fig.update_xaxes(gridcolor="#243049")
    fig.update_yaxes(gridcolor="#243049")
    return fig


def contexto_ia(d, max_rows=100):
    """Resumo numérico e amostra de registros para limitar o contexto enviado ao LLM."""
    p = [f"Total de registros filtrados: {len(d)}"]
    for c, rotulo in [
        ("UNIDADE","Unidades"),("STATUS","Status originais"),("STATUS_GRUPO","Grupos de status"),
        ("PRIORIDADE","Prioridades"),("TIPO_MANUTENCAO","Tipos de manutenção"),
        ("TIPO_FALHA","Tipos de falha"),("SINTOMA","Sintomas"),("CAUSA_DEFEITO","Causas"),
        ("SOLUCAO_DEFEITO","Soluções"),("CATEGORIA_NLP","Categorias NLP"),
    ]:
        if c in d.columns:
            p.append(f"{rotulo}: {d[c].value_counts(dropna=False).head(12).to_dict()}")
    if "DATA_ABERTURA" in d.columns and d["DATA_ABERTURA"].notna().any():
        p.append(f"Período: {d['DATA_ABERTURA'].min()} a {d['DATA_ABERTURA'].max()}")
    if "TEMPO_ATENDIMENTO_DIAS" in d.columns:
        p.append(f"Tempo médio abertura-finalização (dias): {d['TEMPO_ATENDIMENTO_DIAS'].mean():.2f}")
    campos = [c for c in ["CODIGO_OS","UNIDADE","STATUS","PRIORIDADE","TIPO_FALHA",
                          "SINTOMA","CAUSA_DEFEITO","SOLUCAO_DEFEITO","OBSERVACAO_ABERTURA"]
              if c in d.columns]
    amostra = d[campos].head(max_rows).fillna("").to_dict(orient="records") if campos else []
    p.append("Amostra de OS (máximo 100): " + str(amostra))
    return "\n".join(p)


def chamar_ia(pergunta, d, api_key, historico=None):
    if not api_key:
        return "Configure a chave da Groq na barra lateral para habilitar a IA."
    if Groq is None:
        return "Biblioteca groq não instalada. Execute: pip install groq"
    try:
        client = Groq(api_key=api_key)
        contexto = contexto_ia(d)
        msgs = [{"role":"system","content":
            "Você é analista sênior de manutenção predial e gestão de ordens de serviço do SENAC. "
            "Responda em português, com rigor analítico. Use somente os dados fornecidos. "
            "Não invente valores. Diferencie fatos, hipóteses e recomendações. "
            "Quando não houver informação suficiente, declare a limitação. "
            "Considere que os dados estão filtrados por unidade e período."}]
        for m in (historico or [])[-6:]:
            msgs.append({"role":m["role"],"content":m["content"][:2500]})
        msgs.append({"role":"user","content":f"BASE ANALÍTICA:\n{contexto}\n\nPERGUNTA:\n{pergunta}"})
        resp = client.chat.completions.create(
            model="llama-3.3-70b-versatile", messages=msgs,
            temperature=0.2, max_tokens=1800,
        )
        return resp.choices[0].message.content
    except Exception as e:
        return f"Falha ao consultar a IA: {e}"


# ---------------------------------------------------------------------
# CARREGAMENTO PRINCIPAL
# ---------------------------------------------------------------------
st.markdown("""
<div class="hero">
 <h2>🛠️ Gestão de Ordens de Serviço — SENAC</h2>
 <p>Base centralizada OrdemServico · Indicadores operacionais · Inteligência analítica</p>
</div>
""", unsafe_allow_html=True)

with st.sidebar:
    st.header("⚙️ Fonte de dados")
    arquivo = st.file_uploader("Importar banco de dados (CSV)", type=["csv"], key="csv_ordem_servico")
    api_key = st.text_input("Chave da API Groq (opcional)", type="password",
                            value=st.secrets.get("GROQ_API_KEY", "") if hasattr(st, "secrets") else "")
    st.caption("O arquivo CSV enviado nesta sessão alimenta todos os módulos do aplicativo.")
    st.divider()
    st.subheader("Sobre a base")
    st.caption("A coluna de unidade é identificada pelo campo `OrdemServico[Column1.unidade]`.")

if arquivo is not None:
    try:
        bruto = ler_csv(arquivo)
        df = adaptar_base(bruto)
        st.session_state["base_os"] = df
        st.session_state["nome_base_os"] = arquivo.name
    except Exception as e:
        st.error(f"Erro ao importar o CSV: {e}")
        st.stop()
elif "base_os" in st.session_state:
    df = st.session_state["base_os"]
else:
    caminho_padrao = os.getenv("ORDEMSERVICO_CSV", "OrdemServico.csv")
    if os.path.exists(caminho_padrao):
        try:
            with open(caminho_padrao, "rb") as f:
                df = adaptar_base(ler_csv(f))
            st.session_state["base_os"] = df
            st.session_state["nome_base_os"] = os.path.basename(caminho_padrao)
        except Exception as e:
            st.error(f"Não foi possível carregar {caminho_padrao}: {e}")
            st.stop()
    else:
        st.info("Envie o arquivo `OrdemServico.csv` pelo menu lateral para iniciar o aplicativo.")
        st.stop()

if "UNIDADE" not in df.columns:
    st.error("A coluna de unidade não foi localizada. Verifique se o CSV contém OrdemServico[Column1.unidade].")
    st.stop()

unidades = sorted(df["UNIDADE"].dropna().astype(str).unique().tolist())
if not unidades:
    st.error("A base não possui unidades preenchidas.")
    st.stop()

with st.sidebar:
    st.header("🔎 Filtros globais")
    modo_unidade = st.radio("Escopo", ["Uma unidade", "Todas as unidades"], index=0)
    if modo_unidade == "Uma unidade":
        unidade_sel = st.selectbox("Unidade SENAC", unidades)
        unidades_ativas = [unidade_sel]
    else:
        unidade_sel = "Todas as unidades"
        unidades_ativas = unidades
    status_opts = ["Todas"] + sorted(df["STATUS_GRUPO"].dropna().unique().tolist())
    status_sel = st.selectbox("Situação", status_opts)
    prioridade_opts = ["Todas"] + sorted(df["PRIORIDADE"].dropna().astype(str).unique().tolist()) if "PRIORIDADE" in df else ["Todas"]
    prioridade_sel = st.selectbox("Prioridade", prioridade_opts)
    tipo_opts = ["Todos"] + sorted(df["TIPO_MANUTENCAO"].dropna().astype(str).unique().tolist()) if "TIPO_MANUTENCAO" in df else ["Todos"]
    tipo_sel = st.selectbox("Tipo de manutenção", tipo_opts)

datas = df["DATA_ABERTURA"].dropna() if "DATA_ABERTURA" in df.columns else pd.Series(dtype="datetime64[ns]")
periodo_padrao = (datas.min().date(), datas.max().date()) if not datas.empty else (date.today(), date.today())
with st.sidebar:
    periodo_sel = st.date_input("Período de abertura", value=periodo_padrao, format="DD/MM/YYYY")

d = aplicar_filtros(df, unidades_ativas, periodo_sel, status_sel, prioridade_sel, tipo_sel)
st.caption(f"Base: **{st.session_state.get('nome_base_os','OrdemServico.csv')}** · "
           f"{len(df):,} registros originais · {len(d):,} registros após filtros".replace(",", "."))

# ---------------------------------------------------------------------
# NAVEGAÇÃO
# ---------------------------------------------------------------------
abas = st.tabs([
    "📊 Dashboard", "🏢 Comparativo de unidades", "🏷️ Categorias e problemas",
    "🔍 Pesquisa e relatórios IA", "💬 Chat inteligente", "📋 Base completa"
])


# ---------------------------------------------------------------------
# 1. DASHBOARD
# ---------------------------------------------------------------------
with abas[0]:
    st.subheader(f"Dashboard — {unidade_sel}")
    total = len(d)
    concl = int((d["STATUS_GRUPO"] == "Concluídas").sum())
    pend = int((d["STATUS_GRUPO"] == "Pendentes / Abertas").sum())
    prog = int((d["STATUS_GRUPO"] == "Programadas").sum())
    canc = int((d["STATUS_GRUPO"] == "Canceladas").sum())
    taxa = (concl / total * 100) if total else 0
    tempo = d["TEMPO_ATENDIMENTO_DIAS"].mean() if "TEMPO_ATENDIMENTO_DIAS" in d else np.nan

    k = st.columns(5)
    k[0].metric("Total de OS", f"{total:,}".replace(",", "."))
    k[1].metric("Concluídas", f"{concl:,}".replace(",", "."))
    k[2].metric("Pendentes / abertas", f"{pend:,}".replace(",", "."))
    k[3].metric("Taxa de conclusão", f"{taxa:.1f}%".replace(".", ","))
    k[4].metric("Tempo médio", "—" if pd.isna(tempo) else f"{tempo:.1f} dias".replace(".", ","))

    c1,c2 = st.columns(2)
    with c1:
        st.markdown("##### Ordens por situação")
        vc = d["STATUS_GRUPO"].value_counts().rename_axis("Situação").reset_index(name="Quantidade")
        if not vc.empty:
            fig = px.pie(vc, names="Situação", values="Quantidade", hole=.48)
            st.plotly_chart(chart_layout(fig,340), use_container_width=True)
    with c2:
        st.markdown("##### Ordens por prioridade")
        if "PRIORIDADE" in d.columns:
            x = d["PRIORIDADE"].fillna("Não informado").value_counts().rename_axis("Prioridade").reset_index(name="Quantidade")
            fig = px.bar(x, x="Prioridade", y="Quantidade", color="Prioridade", text="Quantidade")
            st.plotly_chart(chart_layout(fig,340), use_container_width=True)

    c1,c2 = st.columns(2)
    with c1:
        st.markdown("##### Evolução mensal das OS")
        if "ANO_MES" in d.columns and d["ANO_MES"].notna().any():
            x = d.dropna(subset=["ANO_MES"]).groupby("ANO_MES").size().reset_index(name="OS")
            x["Mês"] = x["ANO_MES"].astype(str)
            fig = px.line(x, x="Mês", y="OS", markers=True)
            st.plotly_chart(chart_layout(fig,350), use_container_width=True)
        else:
            st.info("Não há datas de abertura válidas para a evolução mensal.")
    with c2:
        st.markdown("##### OS por tipo de manutenção")
        if "TIPO_MANUTENCAO" in d.columns:
            x = d["TIPO_MANUTENCAO"].fillna("Não informado").value_counts().head(12).rename_axis("Tipo").reset_index(name="OS")
            fig = px.bar(x, x="OS", y="Tipo", orientation="h", text="OS")
            fig.update_yaxes(categoryorder="total ascending")
            st.plotly_chart(chart_layout(fig,350), use_container_width=True)

    c1,c2 = st.columns(2)
    with c1:
        st.markdown("##### Tipos de falha")
        if "TIPO_FALHA" in d.columns:
            x = d["TIPO_FALHA"].fillna("Não informado").value_counts().head(12).rename_axis("Falha").reset_index(name="OS")
            fig = px.bar(x, x="OS", y="Falha", orientation="h", text="OS")
            fig.update_yaxes(categoryorder="total ascending")
            st.plotly_chart(chart_layout(fig,380), use_container_width=True)
    with c2:
        st.markdown("##### Categorias identificadas por NLP")
        x = d["CATEGORIA_NLP"].value_counts().rename_axis("Categoria").reset_index(name="OS")
        fig = px.treemap(x, path=["Categoria"], values="OS")
        st.plotly_chart(chart_layout(fig,380), use_container_width=True)

    c1,c2 = st.columns(2)
    with c1:
        st.markdown("##### Causas mais registradas")
        if "CAUSA_DEFEITO" in d.columns:
            x = d["CAUSA_DEFEITO"].fillna("Não informado").value_counts().head(10).rename_axis("Causa").reset_index(name="OS")
            fig = px.bar(x, x="OS", y="Causa", orientation="h")
            fig.update_yaxes(categoryorder="total ascending")
            st.plotly_chart(chart_layout(fig,350), use_container_width=True)
    with c2:
        st.markdown("##### Soluções aplicadas")
        if "SOLUCAO_DEFEITO" in d.columns:
            x = d["SOLUCAO_DEFEITO"].fillna("Não informado").value_counts().head(10).rename_axis("Solução").reset_index(name="OS")
            fig = px.bar(x, x="OS", y="Solução", orientation="h")
            fig.update_yaxes(categoryorder="total ascending")
            st.plotly_chart(chart_layout(fig,350), use_container_width=True)

    st.markdown("##### Tempo de atendimento por tipo de falha")
    if d["TEMPO_ATENDIMENTO_DIAS"].notna().any() and "TIPO_FALHA" in d.columns:
        x = d.groupby("TIPO_FALHA")["TEMPO_ATENDIMENTO_DIAS"].mean().dropna().sort_values().reset_index()
        fig = px.bar(x, x="TEMPO_ATENDIMENTO_DIAS", y="TIPO_FALHA", orientation="h",
                     labels={"TEMPO_ATENDIMENTO_DIAS":"Dias médios","TIPO_FALHA":"Tipo de falha"})
        st.plotly_chart(chart_layout(fig,380), use_container_width=True)
    else:
        st.info("Não há dados suficientes de datas para calcular o tempo médio de atendimento.")


# ---------------------------------------------------------------------
# 2. COMPARATIVO DE UNIDADES
# ---------------------------------------------------------------------
with abas[1]:
    st.subheader("Comparativo operacional entre unidades")
    comp = df.copy()
    if periodo_sel and len(periodo_sel) == 2 and "DATA_ABERTURA" in comp:
        ini, fim = pd.Timestamp(periodo_sel[0]), pd.Timestamp(periodo_sel[1]) + pd.Timedelta(days=1)
        comp = comp[comp["DATA_ABERTURA"].between(ini, fim) | comp["DATA_ABERTURA"].isna()]
    linhas = []
    for un, g in comp.groupby("UNIDADE", dropna=False):
        n = len(g)
        nc = int((g["STATUS_GRUPO"] == "Concluídas").sum())
        linhas.append({
            "Unidade": str(un), "Total OS": n, "Concluídas": nc,
            "Pendentes": int((g["STATUS_GRUPO"] == "Pendentes / Abertas").sum()),
            "Programadas": int((g["STATUS_GRUPO"] == "Programadas").sum()),
            "Canceladas": int((g["STATUS_GRUPO"] == "Canceladas").sum()),
            "Conclusão (%)": round(nc/n*100,1) if n else 0,
            "Tempo médio (dias)": round(g["TEMPO_ATENDIMENTO_DIAS"].mean(),1) if g["TEMPO_ATENDIMENTO_DIAS"].notna().any() else np.nan,
            "Prioridade alta": int(g["PRIORIDADE"].astype(str).str.contains("ALTA",case=False,na=False).sum()) if "PRIORIDADE" in g else 0,
        })
    resumo = pd.DataFrame(linhas).sort_values("Total OS", ascending=False)
    st.dataframe(resumo, use_container_width=True, hide_index=True)
    tabela_download(resumo, "comparativo_unidades.csv")
    if not resumo.empty:
        c1,c2 = st.columns(2)
        with c1:
            fig = px.bar(resumo, x="Unidade", y="Total OS", color="Unidade", text="Total OS")
            st.plotly_chart(chart_layout(fig,380), use_container_width=True)
        with c2:
            fig = px.bar(resumo.sort_values("Conclusão (%)"), x="Conclusão (%)", y="Unidade",
                         orientation="h", text="Conclusão (%)")
            st.plotly_chart(chart_layout(fig,380), use_container_width=True)
    st.caption("O comparativo usa a base completa, sem o filtro de uma unidade. O período selecionado é respeitado.")


# ---------------------------------------------------------------------
# 3. NLP E PROBLEMAS
# ---------------------------------------------------------------------
with abas[2]:
    st.subheader("Classificação de problemas e análise de recorrência")
    categorias = ["Todas"] + sorted(d["CATEGORIA_NLP"].dropna().unique().tolist())
    cat = st.selectbox("Categoria", categorias, key="nlp_categoria")
    dc = d if cat == "Todas" else d[d["CATEGORIA_NLP"] == cat]
    st.metric("Ordens na seleção", len(dc))
    c1,c2 = st.columns(2)
    for col, title, container in [
        ("SINTOMA","Sintomas mais frequentes",c1),
        ("CAUSA_DEFEITO","Causas mais frequentes",c2),
    ]:
        with container:
            st.markdown(f"##### {title}")
            if col in dc.columns:
                x = dc[col].fillna("Não informado").value_counts().head(15).rename_axis("Descrição").reset_index(name="OS")
                fig = px.bar(x, x="OS", y="Descrição", orientation="h", text="OS")
                fig.update_yaxes(categoryorder="total ascending")
                st.plotly_chart(chart_layout(fig,400), use_container_width=True)
    st.markdown("##### Ranking de observações de abertura")
    if "OBSERVACAO_ABERTURA" in dc.columns:
        x = dc["OBSERVACAO_ABERTURA"].dropna().astype(str).str.strip()
        x = x[x.ne("")]
        rank = x.value_counts().head(30).rename_axis("Observação").reset_index(name="Ocorrências")
        st.dataframe(rank, use_container_width=True, hide_index=True)
    st.markdown("##### Ordens de serviço da categoria")
    st.dataframe(dc, use_container_width=True, hide_index=True)
    tabela_download(dc, "ordens_categoria.csv")


# ---------------------------------------------------------------------
# 4. PESQUISA E RELATÓRIO IA
# ---------------------------------------------------------------------
with abas[3]:
    st.subheader("Pesquisa textual e relatório executivo com IA")
    termo = st.text_input("Pesquisar em observação, sintoma, causa, solução, falha ou plano de manutenção")
    if termo:
        campos = [c for c in ["TEXTO_BUSCA","CODIGO_OS","UNIDADE","SOLICITANTE"] if c in d.columns]
        mascara = pd.Series(False, index=d.index)
        q = termo.casefold()
        for c in campos:
            mascara |= d[c].fillna("").astype(str).str.casefold().str.contains(re.escape(q), na=False)
        resultado = d[mascara]
    else:
        resultado = d.iloc[0:0]
    st.write(f"**{len(resultado):,} registros encontrados**".replace(",", "."))
    if not resultado.empty:
        st.dataframe(resultado, use_container_width=True, hide_index=True)
        tabela_download(resultado, "resultado_pesquisa_os.csv")
        if st.button("🤖 Gerar relatório executivo com IA", type="primary"):
            with st.spinner("Analisando os registros selecionados..."):
                prompt = (
                    "Elabore um relatório executivo técnico com: síntese dos dados, principais "
                    "problemas, recorrências, distribuição por unidade/status/prioridade, causas e "
                    "soluções observadas, limitações da base e recomendações preventivas. "
                    "Inclua números somente quando constarem do contexto. "
                    f"\nTermo pesquisado: {termo}"
                )
                st.session_state["relatorio_os"] = chamar_ia(prompt, resultado, api_key)
                st.session_state["relatorio_os_termo"] = termo
    if st.session_state.get("relatorio_os"):
        st.markdown("---")
        st.markdown(f"### Relatório: {st.session_state.get('relatorio_os_termo','')}")
        st.markdown(st.session_state["relatorio_os"])


# ---------------------------------------------------------------------
# 5. CHAT INTELIGENTE
# ---------------------------------------------------------------------
with abas[4]:
    st.subheader("Chat inteligente sobre as Ordens de Serviço")
    st.caption("A IA recebe apenas os dados correspondentes aos filtros globais aplicados.")
    if "chat_os" not in st.session_state:
        st.session_state["chat_os"] = []
    c1,c2 = st.columns([4,1])
    with c2:
        if st.button("🧹 Limpar conversa", use_container_width=True):
            st.session_state["chat_os"] = []
            st.rerun()
    with st.form("form_pergunta_os", clear_on_submit=True):
        pergunta = st.text_input("Faça uma pergunta sobre a base",
            placeholder="Ex.: Quais unidades possuem mais OS pendentes?")
        enviar = st.form_submit_button("Enviar", type="primary", use_container_width=True)
    if enviar and pergunta.strip():
        hist = st.session_state["chat_os"]
        with st.spinner("Consultando a base e elaborando a resposta..."):
            resposta = chamar_ia(pergunta.strip(), d, api_key, hist)
        hist.extend([{"role":"user","content":pergunta.strip()},
                     {"role":"assistant","content":resposta}])
        st.session_state["chat_os"] = hist[-12:]
    for msg in st.session_state["chat_os"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])


# ---------------------------------------------------------------------
# 6. BASE COMPLETA
# ---------------------------------------------------------------------
with abas[5]:
    st.subheader("Base de dados — registros completos")
    st.caption("As colunas originais do CSV são preservadas. Os campos auxiliares aparecem ao final.")
    busca = st.text_input("Localizar qualquer conteúdo nos registros", key="busca_base_completa")
    base_view = d
    if busca:
        m = pd.Series(False, index=base_view.index)
        for c in base_view.columns:
            if base_view[c].dtype == "object" or str(base_view[c].dtype).startswith("string"):
                m |= base_view[c].astype(str).str.contains(re.escape(busca), case=False, na=False)
        base_view = base_view[m]
    st.write(f"**{len(base_view):,} registros exibidos**".replace(",", "."))
    st.dataframe(base_view, use_container_width=True, hide_index=True, height=600)
    tabela_download(base_view, "base_ordens_servico_filtrada.csv")
    st.download_button(
        "⬇️ Exportar base original completa",
        df.to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig"),
        file_name="OrdemServico_completa.csv", mime="text/csv", use_container_width=True,
    )

st.markdown("---")
st.caption("Gestão de Ordens de Serviço SENAC · Os indicadores são recalculados a partir do CSV carregado.")
