import streamlit as st
import pandas as pd
import pdfplumber
import re
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from shapely.geometry import Polygon

# --- KONFIGURACJA STRONY ---
st.set_page_config(page_title="Deweloper AI: Kształty Nieregularne", layout="wide")

# --- FUNKCJE POMOCNICZE ---

def extract_planning_data(text):
    data = {}
    text = text.lower()
    density_match = re.search(r'zabudowy.*?(\d{1,3})%', text)
    if density_match: data['density'] = int(density_match.group(1))
    bio_match = re.search(r'czynne.*?(\d{1,3})%', text)
    if bio_match: data['bio'] = int(bio_match.group(1))
    height_match = re.search(r'wysokość.*?(\d{1,2}[.,]?\d{0,2})\s?m', text)
    if height_match: data['height'] = float(height_match.group(1).replace(',', '.'))
    intensity_match = re.search(r'intensywnoś.*?(\d{1}[.,]\d{1,2})', text)
    if intensity_match: data['intensity'] = float(intensity_match.group(1).replace(',', '.'))
    return data

def read_pdf(file):
    text = ""
    with pdfplumber.open(file) as pdf:
        for page in pdf.pages:
            text += page.extract_text() or ""
    return text

def parse_coordinates(coord_text):
    """Zamienia tekst '0,0; 10,0' na listę punktów [(0,0), (10,0)]"""
    points = []
    try:
        # Dzielimy po średniku lub nowej linii
        raw_points = re.split(r'[;\n]', coord_text)
        for p in raw_points:
            p = p.strip()
            if p:
                x, y = map(float, p.replace(',', '.').split()) # Akceptuje spacje lub przecinki
                points.append((x, y))
    except:
        return []
    return points

def draw_polygon_situation(plot_poly, build_poly):
    """Rysuje dowolny wielokąt"""
    fig, ax = plt.subplots(figsize=(8, 8))
    
    # Pobieramy granice do ustawienia zoomu
    minx, miny, maxx, maxy = plot_poly.bounds
    ax.set_xlim(minx - 5, maxx + 5)
    ax.set_ylim(miny - 5, maxy + 5)
    ax.set_aspect('equal')

    # 1. Działka (Zielony)
    x, y = plot_poly.exterior.xy
    ax.fill(x, y, alpha=0.2, fc='#E8F5E9', ec='#2E7D32', linewidth=3, label='Granica Działki')

    # 2. Obszar Zabudowy (Czerwony)
    if not build_poly.is_empty:
        # Obsługa przypadku, gdy building poly to MultiPolygon (gdy działka jest dziwna)
        if build_poly.geom_type == 'MultiPolygon':
            geoms = build_poly.geoms
        else:
            geoms = [build_poly]
            
        for geom in geoms:
            xb, yb = geom.exterior.xy
            ax.fill(xb, yb, alpha=0.2, fc='#FFEBEE', ec='#C62828', linewidth=2, linestyle='--', hatch='//', label='Obszar Zabudowy')
            
            # Wpisz powierzchnię w środku (opcjonalnie)
            ax.text(geom.centroid.x, geom.centroid.y, f"{geom.area:.0f}m²", 
                    ha='center', color='#C62828', fontsize=8, fontweight='bold')

    ax.set_title("Rzut Sytuacji (Nieregularny)")
    ax.grid(True, linestyle=':', alpha=0.5)
    plt.close(fig)
    return fig

# --- STAN APLIKACJI ---
if 'form_density' not in st.session_state: st.session_state.form_density = 30
if 'form_bio' not in st.session_state: st.session_state.form_bio = 25
if 'form_height' not in st.session_state: st.session_state.form_height = 9.0
if 'form_intensity' not in st.session_state: st.session_state.form_intensity = 1.5
if 'extracted_text' not in st.session_state: st.session_state.extracted_text = ""

# --- SIDEBAR ---
st.sidebar.title("🛠️ Panel Sterowania")

# TRYB DZIAŁANIA
mode = st.sidebar.radio("Kształt działki:", ["Prostokąt (Prosty)", "Nieregularny (Współrzędne)"])

if mode == "Prostokąt (Prosty)":
    plot_area_input = st.sidebar.number_input("Powierzchnia (m²)", 100, 50000, 1000)
    plot_width = st.sidebar.number_input("Szerokość frontu (m)", 10, 500, 25)
    plot_depth = st.sidebar.number_input("Głębokość (m)", 10, 500, 40)
    
    # Tworzymy prostokąt jako Polygon dla spójności obliczeń
    plot_poly = Polygon([(0,0), (plot_width,0), (plot_width, plot_depth), (0, plot_depth)])
    plot_area = plot_area_input # Używamy wpisanej ręcznie dla prostokąta

else:
    st.sidebar.info("Wpisz punkty wierzchołków działki (X Y). Kolejność: zgodnie z ruchem wskazówek zegara.")
    # Domyślny kształt (Trapez)
    default_coords = "0 0\n30 0\n40 25\n10 35"
    coords_input = st.sidebar.text_area("Współrzędne (X Y)", value=default_coords, height=150)
    
    points = parse_coordinates(coords_input)
    if len(points) >= 3:
        plot_poly = Polygon(points)
        plot_area = plot_poly.area
        st.sidebar.metric("Obliczona powierzchnia", f"{plot_area:.0f} m²")
    else:
        st.sidebar.error("Podaj min. 3 punkty!")
        plot_poly = Polygon()
        plot_area = 0

st.sidebar.markdown("---")
st.sidebar.header("Parametry MPZP")
max_density = st.sidebar.slider("Max. zabudowa (%)", 0, 100, key='form_density')
min_bio = st.sidebar.slider("Min. bio. czynna (%)", 0, 100, key='form_bio')
max_height = st.sidebar.number_input("Max. wysokość (m)", 0.0, 100.0, step=0.5, key='form_height')
intensity = st.sidebar.number_input("Wskaźnik intensywności", 0.1, 5.0, step=0.1, key='form_intensity')

# Finanse
st.sidebar.markdown("---")
sell_price_sqm = st.sidebar.number_input("Sprzedaż PUM (zł/m²)", value=11000, step=100)
const_cost_sqm = st.sidebar.number_input("Koszt budowy PUM (zł)", value=6500, step=100)

# --- OBLICZENIA GŁÓWNE ---

if plot_area > 0:
    # 1. Geometria (Setback / Bufor)
    # Dla nieregularnych przyjmujemy bezpieczne 4m z każdej strony
    # (negative buffer w shapely robi "offset" do wewnątrz)
    setback_distance = 4.0 
    geo_poly = plot_poly.buffer(-setback_distance)
    
    if geo_poly.is_empty:
        geo_area = 0
        st.error("Działka jest zbyt wąska, aby zmieścić budynek przy zadanych odległościach (4m)!")
    else:
        geo_area = geo_poly.area

    # 2. MPZP Limits
    mpzp_area = plot_area * (max_density / 100)

    # 3. Realna zabudowa
    real_building_area = min(geo_area, mpzp_area)

    # 4. Kubatura
    floors = int(max_height / 3.3)
    total_gross = real_building_area * floors

    # Intensywność
    limit_msg = "Geometria"
    if total_gross / plot_area > intensity:
        total_gross = plot_area * intensity
        limit_msg = "Intensywność zabudowy"
    elif geo_area > mpzp_area:
         limit_msg = "Procent zabudowy MPZP"

    pum = total_gross * 0.75
    
    # Finanse
    profit = (pum * sell_price_sqm) - (pum * const_cost_sqm) # Uproszczone bez ceny ziemi dla czytelności kodu

    # --- WIDOK ---
    st.title("🏗️ Analiza Działki Nieregularnej")
    
    c1, c2 = st.columns([1, 1.5])
    
    with c1:
        st.metric("PUM", f"{pum:.0f} m²")
        st.metric("Pow. Zabudowy (Parter)", f"{real_building_area:.1f} m²")
        st.info(f"Ograniczenie: {limit_msg}")
        
        # Wykres
        df = pd.DataFrame({'Typ': ['Działka', 'MPZP Limit', 'Geometria', 'Realna'], 'm²': [plot_area, mpzp_area, geo_area, real_building_area]})
        st.bar_chart(df.set_index('Typ'))

    with c2:
        fig = draw_polygon_situation(plot_poly, geo_poly)
        st.pyplot(fig, use_container_width=True)
        st.caption("Czerwony obszar to maksymalny obrys budynku odsunięty o 4m od każdej granicy.")

else:
    st.warning("Zdefiniuj kształt działki w panelu bocznym.")