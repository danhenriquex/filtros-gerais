import io
import json
from datetime import datetime

import pandas as pd
import requests
import streamlit as st
import urllib3

# Configuração da página
st.set_page_config(
    page_title="ComexStat - Filtros e Valores",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Desabilitar warnings SSL
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# Classe para API de Filtros
class ComexStatFiltersAPI:
    def __init__(self):
        self.base_url = "https://api-comexstat.mdic.gov.br"
        self.headers = {
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
        }

    def listar_filtros_disponiveis(self):
        """
        Retorna a lista de filtros disponíveis
        """
        return [
            "country",
            "economicBlock",
            "section",
            "chapter",
            "ncm",
            "sh6",
            "sh4",
            "state",
            "city",
            "uf",
        ]

    def consultar_valores_filtro(
        self, filter_name, language="pt", endpoint_type="cities"
    ):
        """
        Consulta os valores disponíveis para um filtro específico

        Returns:
            tuple: (dados, erro)
        """
        url = f"{self.base_url}/{endpoint_type}/filters/{filter_name}"

        params = {"language": language}

        try:
            response = requests.get(
                url, headers=self.headers, params=params, timeout=30, verify=False
            )

            if response.status_code == 200:
                # Tentar parse JSON normal primeiro
                try:
                    dados = response.json()

                    # --- NEW: se a API retornar uma lista de strings que são JSON, parsear cada item ---
                    if isinstance(dados, list) and all(
                        isinstance(x, str) for x in dados
                    ):
                        parsed_list = []
                        for item in dados:
                            s = item.strip()
                            try:
                                parsed = json.loads(s)
                                parsed_list.append(parsed)
                            except json.JSONDecodeError:
                                # tenta desempacotar string dupla codificada: e.g. "\"{...}\""
                                try:
                                    unescaped = json.loads(s.strip('"'))
                                    parsed_list.append(unescaped)
                                except Exception:
                                    parsed_list.append(s)
                        return parsed_list, None

                    # Se vier um dict normal ou lista de dicts
                    return dados, None

                except json.JSONDecodeError:
                    # A API está retornando JSONs concatenados sem separador
                    # Formato: {"id":"994","text":"A Designar"}{"id":"013","text":"Afeganistão"}
                    texto = response.text.strip()

                    # Estratégia: usar regex para encontrar todos os objetos JSON
                    import re

                    # Padrão que captura objetos JSON minimamente (não perfeito para casos muito aninhados)
                    padrao = r"\{[^}]+\}"
                    matches = re.findall(padrao, texto)

                    if matches:
                        lista_objetos = []
                        for match in matches:
                            try:
                                obj = json.loads(match)
                                lista_objetos.append(obj)
                            except json.JSONDecodeError:
                                # tentar remover escapes e tentar de novo
                                try:
                                    cleaned = match.encode("utf-8").decode(
                                        "unicode_escape"
                                    )
                                    obj = json.loads(cleaned)
                                    lista_objetos.append(obj)
                                except Exception:
                                    continue

                        if lista_objetos:
                            return lista_objetos, None
                        else:
                            return None, f"Nenhum objeto JSON válido encontrado"
                    else:
                        return (
                            None,
                            f"Formato de resposta não reconhecido: {texto[:200]}",
                        )

            elif response.status_code == 404:
                return (
                    None,
                    f"Filtro '{filter_name}' não encontrado no endpoint '{endpoint_type}'",
                )
            else:
                return None, f"Erro {response.status_code}: {response.text}"

        except Exception as e:
            return None, f"Erro na requisição: {str(e)}"

    def processar_dados_filtro(self, dados):
        """
        Processa os dados retornados e converte para DataFrame.
        Normaliza strings que contenham JSON e retorna um DataFrame com colunas adequadas.
        """
        if dados is None:
            return None

        # Encontrar a lista de itens
        lista_dados = None
        if isinstance(dados, list):
            lista_dados = dados
        elif isinstance(dados, dict):
            if "data" in dados:
                lista_dados = dados["data"]
            elif "list" in dados:
                lista_dados = dados["list"]
            else:
                for key, value in dados.items():
                    if isinstance(value, list):
                        lista_dados = value
                        break
                else:
                    # se for um dict simples (talvez já seja um objeto único)
                    lista_dados = [dados]
        else:
            return None

        if not lista_dados:
            return None

        # --- NORMALIZAR: transformar itens que são strings com JSON em dicts ---
        normalized = []
        import re

        for item in lista_dados:
            # se já for dict -> keep
            if isinstance(item, dict):
                normalized.append(item)
                continue

            # se for lista -> estender
            if isinstance(item, list):
                for sub in item:
                    if isinstance(sub, dict):
                        normalized.append(sub)
                    else:
                        # tentar parsear sub
                        try:
                            parsed = json.loads(sub) if isinstance(sub, str) else sub
                            if isinstance(parsed, dict):
                                normalized.append(parsed)
                            else:
                                normalized.append({"value": parsed})
                        except Exception:
                            normalized.append({"value": str(sub)})
                continue

            # se for string -> tentar parsear
            if isinstance(item, str):
                s = item.strip()

                # 1) tenta json.loads direto
                try:
                    parsed = json.loads(s)
                    if isinstance(parsed, dict):
                        normalized.append(parsed)
                        continue
                    elif isinstance(parsed, list):
                        normalized.extend(parsed)
                        continue
                    else:
                        normalized.append({"value": parsed})
                        continue
                except json.JSONDecodeError:
                    pass

                # 2) talvez seja uma string dupla codificada: e.g. "\"{...}\""
                if s.startswith('"') and s.endswith('"'):
                    try:
                        unescaped = json.loads(s)
                        if isinstance(unescaped, dict):
                            normalized.append(unescaped)
                            continue
                        elif isinstance(unescaped, list):
                            normalized.extend(unescaped)
                            continue
                    except Exception:
                        pass

                # 3) tentar extrair JSON dentro da string com regex
                match = re.search(r"\{.*\}", s)
                if match:
                    try:
                        obj = json.loads(match.group())
                        normalized.append(obj)
                        continue
                    except Exception:
                        # tentar decodificar escapes
                        try:
                            cleaned = (
                                match.group().encode("utf-8").decode("unicode_escape")
                            )
                            obj = json.loads(cleaned)
                            normalized.append(obj)
                            continue
                        except Exception:
                            pass

                # fallback: guardar como valor bruto
                normalized.append({"value": s})
                continue

            # outros tipos -> converter para string
            normalized.append({"value": str(item)})

        if not normalized:
            return None

        # Tentar usar json_normalize para expandir dicionários aninhados em colunas
        try:
            df = pd.json_normalize(normalized)
        except Exception:
            df = pd.DataFrame(normalized)

        # Se ainda houver apenas uma coluna contendo strings JSON, tentar parse por linha
        if (
            df.shape[1] == 1
            and df.iloc[:, 0]
            .apply(lambda x: isinstance(x, str) and x.strip().startswith("{"))
            .any()
        ):
            parsed_rows = []
            for v in df.iloc[:, 0]:
                if isinstance(v, str):
                    try:
                        parsed = json.loads(v)
                        if isinstance(parsed, dict):
                            parsed_rows.append(parsed)
                            continue
                    except Exception:
                        # tentar limpar e reparsear
                        try:
                            parsed2 = json.loads(v.strip('"'))
                            if isinstance(parsed2, dict):
                                parsed_rows.append(parsed2)
                                continue
                        except Exception:
                            pass
                parsed_rows.append({"value": v})
            try:
                df = pd.json_normalize(parsed_rows)
            except Exception:
                df = pd.DataFrame(parsed_rows)

        # Renomear colunas para facilitar uso
        # Formato esperado: {"id":"994","text":"A Designar"}
        if "id" in df.columns and "text" in df.columns:
            df = df.rename(columns={"id": "codigo", "text": "nome"})
        elif "code" in df.columns and "name" in df.columns:
            df = df.rename(columns={"code": "codigo", "name": "nome"})

        # Garantir que código seja string (pode vir com zeros à esquerda)
        if "codigo" in df.columns:
            df["codigo"] = df["codigo"].astype(str)

        return df


# Mapeamento de nomes de filtros em português
FILTROS_NOMES = {
    "country": "🌍 Países",
    "economicBlock": "🏛️ Blocos Econômicos",
    "section": "📚 Seções (SH)",
    "chapter": "📖 Capítulos (SH)",
    "ncm": "🔢 NCM (Nomenclatura Comum do Mercosul)",
    "sh6": "📊 SH6 (Sistema Harmonizado - 6 dígitos)",
    "sh4": "📊 SH4 (Sistema Harmonizado - 4 dígitos)",
    "state": "🗺️ Estados (UF)",
    "city": "🏙️ Cidades/Municípios",
    "uf": "📍 Unidades Federativas",
}

FILTROS_DESCRICAO = {
    "country": "Lista de todos os países disponíveis para consulta",
    "economicBlock": "Blocos econômicos e acordos comerciais (Mercosul, União Europeia, etc.)",
    "section": "Seções do Sistema Harmonizado de classificação de produtos",
    "chapter": "Capítulos do Sistema Harmonizado",
    "ncm": "Códigos NCM completos para produtos específicos",
    "sh6": "Códigos SH com 6 dígitos",
    "sh4": "Códigos SH com 4 dígitos",
    "state": "Estados brasileiros",
    "city": "Municípios brasileiros",
    "uf": "Siglas das Unidades Federativas",
}

# Cache para dados consultados
if "filtros_cache" not in st.session_state:
    st.session_state.filtros_cache = {}

# Interface Principal
st.title("🔍 ComexStat - Explorador de Filtros")
st.markdown(
    "**Consulte e explore todos os valores disponíveis para filtros da API ComexStat**"
)

# Sidebar - Configurações
st.sidebar.header("⚙️ Configurações")

# Tipo de endpoint
endpoint_type = st.sidebar.radio(
    "Endpoint:",
    ["cities", "general"],
    help="Cities: dados por município | General: dados gerais",
)

# Seleção do filtro
api = ComexStatFiltersAPI()
filtros_disponiveis = api.listar_filtros_disponiveis()

filtro_selecionado = st.sidebar.selectbox(
    "Selecione o Filtro:",
    filtros_disponiveis,
    format_func=lambda x: FILTROS_NOMES.get(x, x),
)

# Mostrar descrição do filtro
if filtro_selecionado in FILTROS_DESCRICAO:
    st.sidebar.info(f"ℹ️ {FILTROS_DESCRICAO[filtro_selecionado]}")

# Idioma
language = st.sidebar.selectbox(
    "Idioma:",
    ["pt", "en", "es"],
    format_func=lambda x: {
        "pt": "🇧🇷 Português",
        "en": "🇺🇸 English",
        "es": "🇪🇸 Español",
    }[x],
)

# Botão de consulta
st.sidebar.markdown("---")
consultar = st.sidebar.button(
    "🔎 Consultar Valores", type="primary", use_container_width=True
)

# Limpar cache
if st.sidebar.button("🗑️ Limpar Cache", use_container_width=True):
    st.session_state.filtros_cache = {}
    st.success("✅ Cache limpo com sucesso!")
    st.rerun()

# URL gerada
url_gerada = f"https://api-comexstat.mdic.gov.br/{endpoint_type}/filters/{filtro_selecionado}?language={language}"
st.sidebar.markdown("---")
st.sidebar.markdown("**URL da Requisição:**")
st.sidebar.code(url_gerada, language="text")

# Área principal
st.header(f"{FILTROS_NOMES.get(filtro_selecionado, filtro_selecionado)}")

# Executar consulta
if consultar:
    cache_key = f"{endpoint_type}_{filtro_selecionado}_{language}"

    with st.spinner(
        f"🔄 Consultando valores para '{FILTROS_NOMES.get(filtro_selecionado, filtro_selecionado)}'..."
    ):
        dados, erro = api.consultar_valores_filtro(
            filtro_selecionado, language, endpoint_type
        )

        if erro:
            st.error(f"❌ {erro}")
            st.info("💡 **Dica:** Tente mudar o tipo de endpoint (cities ↔ general)")
        elif dados:
            st.session_state.filtros_cache[cache_key] = dados
            st.success(f"✅ Dados obtidos com sucesso!")
            st.rerun()

# Exibir resultados se houver dados no cache
cache_key = f"{endpoint_type}_{filtro_selecionado}_{language}"
if cache_key in st.session_state.filtros_cache:
    dados = st.session_state.filtros_cache[cache_key]
    df = api.processar_dados_filtro(dados)

    if df is not None and not df.empty:
        # (o restante do seu código de visualização permanece igual)
        # Métricas
        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric("📊 Total de Registros", len(df))

        with col2:
            st.metric("📋 Colunas", len(df.columns))

        with col3:
            if "codigo" in df.columns:
                valores_unicos = df["codigo"].nunique()
                st.metric("🔢 Valores Únicos", valores_unicos)
            elif "id" in df.columns:
                valores_unicos = df["id"].nunique()
                st.metric("🔢 Valores Únicos", valores_unicos)

        # Tabs para diferentes visualizações
        tab1, tab2, tab3, tab4 = st.tabs(
            ["📋 Tabela", "🔍 Busca", "📊 Estatísticas", "💾 Download"]
        )

        with tab1:
            st.subheader("📋 Todos os Valores")

            # Opções de visualização
            col1, col2 = st.columns([3, 1])
            with col1:
                busca_rapida = st.text_input(
                    "🔎 Busca rápida na tabela:", placeholder="Digite para filtrar..."
                )
            with col2:
                items_por_pagina = st.selectbox(
                    "Itens por página:", [10, 25, 50, 100, 500], index=2
                )

            # Filtrar se houver busca
            df_exibir = df.copy()
            if busca_rapida:
                # Buscar em todas as colunas de texto
                mask = (
                    df_exibir.astype(str)
                    .apply(lambda x: x.str.contains(busca_rapida, case=False, na=False))
                    .any(axis=1)
                )
                df_exibir = df_exibir[mask]
                st.info(f"🔍 Encontrados {len(df_exibir)} registros")

            # Paginação
            total_pages = (len(df_exibir) - 1) // items_por_pagina + 1
            if total_pages > 1:
                page = st.number_input(
                    "Página:", min_value=1, max_value=total_pages, value=1
                )
                start_idx = (page - 1) * items_por_pagina
                end_idx = start_idx + items_por_pagina
                df_exibir = df_exibir.iloc[start_idx:end_idx]
                st.caption(f"Mostrando página {page} de {total_pages}")

            st.dataframe(df_exibir, use_container_width=True, height=400)

        with tab2:
            st.subheader("🔍 Busca Avançada")

            # Selecionar coluna para busca
            colunas_disponiveis = df.columns.tolist()
            coluna_busca = st.selectbox("Selecione a coluna:", colunas_disponiveis)

            # Tipo de busca
            tipo_busca = st.radio(
                "Tipo de busca:",
                ["Contém", "Exato", "Começa com", "Termina com"],
                horizontal=True,
            )

            valor_busca = st.text_input("Valor para buscar:")

            if valor_busca:
                df_busca = df.copy()
                coluna_str = df_busca[coluna_busca].astype(str)

                if tipo_busca == "Contém":
                    mask = coluna_str.str.contains(valor_busca, case=False, na=False)
                elif tipo_busca == "Exato":
                    mask = coluna_str.str.lower() == valor_busca.lower()
                elif tipo_busca == "Começa com":
                    mask = coluna_str.str.lower().str.startswith(valor_busca.lower())
                else:  # Termina com
                    mask = coluna_str.str.lower().str.endswith(valor_busca.lower())

                df_resultado = df_busca[mask]

                if len(df_resultado) > 0:
                    st.success(f"✅ Encontrados {len(df_resultado)} registros")
                    st.dataframe(df_resultado, use_container_width=True)
                else:
                    st.warning("⚠️ Nenhum registro encontrado")

        with tab3:
            st.subheader("📊 Estatísticas dos Dados")

            col1, col2 = st.columns(2)

            with col1:
                st.markdown("**📋 Informações Gerais:**")
                st.write(f"- Total de registros: **{len(df)}**")
                st.write(f"- Total de colunas: **{len(df.columns)}**")
                st.write(
                    f"- Colunas: {', '.join(str(col) for col in df.columns.tolist())}"
                )

                # Verificar duplicatas
                if "codigo" in df.columns:
                    duplicatas = df["codigo"].duplicated().sum()
                    if duplicatas > 0:
                        st.warning(f"⚠️ {duplicatas} códigos duplicados encontrados")
                    else:
                        st.success("✅ Nenhum código duplicado")
                elif "id" in df.columns:
                    duplicatas = df["id"].duplicated().sum()
                    if duplicatas > 0:
                        st.warning(f"⚠️ {duplicatas} IDs duplicados encontrados")
                    else:
                        st.success("✅ Nenhum ID duplicado")

            with col2:
                st.markdown("**🔢 Análise por Coluna:**")
                coluna_analise = st.selectbox(
                    "Selecione uma coluna:", df.columns.tolist()
                )

                if coluna_analise:
                    valores_unicos = df[coluna_analise].nunique()
                    valores_nulos = df[coluna_analise].isna().sum()

                    st.write(f"- Valores únicos: **{valores_unicos}**")
                    st.write(f"- Valores nulos: **{valores_nulos}**")
                    st.write(f"- Tipo de dados: **{df[coluna_analise].dtype}**")

                    # Top valores
                    if valores_unicos < len(df):
                        st.markdown(f"**Top 10 valores mais frequentes:**")
                        top_valores = df[coluna_analise].value_counts().head(10)
                        st.dataframe(top_valores, use_container_width=True)

            # Informações sobre a estrutura
            st.markdown("---")
            st.markdown("**🔧 Estrutura dos Dados (JSON):**")
            with st.expander("Ver estrutura completa"):
                st.json(dados)

        with tab4:
            st.subheader("💾 Download dos Dados")

            col1, col2, col3 = st.columns(3)

            with col1:
                # Download CSV
                csv_buffer = io.StringIO()
                df.to_csv(csv_buffer, index=False, encoding="utf-8")
                csv_data = csv_buffer.getvalue().encode("utf-8")
