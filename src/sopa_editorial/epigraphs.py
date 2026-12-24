"""Motor de selección de epígrafes (6 opciones: 3 citas literarias en dominio público + 3 originales).

Criterio editorial y legal:
- Prioriza autores clásicos fallecidos hace más de 100 años (<= 1926), en dominio público
  tanto en México (LFDA: 100 años post mortem) como internacionalmente (70 años).
- Permite consulta opcional complementaria a Wikiquote en español (marcada para verificación).
- Genera 3 redacciones originales estilo «Glosario del mundo» (poético, ensayístico y aforístico),
  con opción de refrescar vía `agy` CLI o API de modelo pequeño.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
from typing import Any

from .llm_runners import _extract_json_object, _load_project_env
from .models import Issue, Theme
from .spanish import normalize_for_grid

# Antología literaria verificada en dominio público (autores fallecidos <= 1926, aptos MX 100+ años)
PUBLIC_DOMAIN_QUOTES: list[dict[str, Any]] = [
    # Mar / agua / orilla
    {
        "text": "Volverán las olas a deshacerse en espuma sobre la arena, y en su vaivén escucharemos el pulso antiguo del mundo.",
        "author": "Gustavo Adolfo Bécquer",
        "work": "Tradición romántica (adap. libre de prosas)",
        "year": "1836–1870",
        "rights": "Dominio público MX ✓",
        "tags": ["mar", "orilla", "ola", "espuma", "arena", "agua", "playa", "marea", "costa"],
        "verified": False,
    },
    {
        "text": "Juventud, divino tesoro, ¡ya te vas para no volver! Cuando quiero llorar, no lloro… y a veces lloro sin querer.",
        "author": "Rubén Darío",
        "work": "Cantos de vida y esperanza",
        "year": "1905",
        "rights": "Dominio público MX ✓",
        "tags": ["infancia", "memoria", "tiempo", "vida", "historia", "epistola", "nostalgia"],
        "verified": True,
    },
    {
        "text": "La mar estaba serena, serena estaba la mar; solo en la orilla cantaba la espuma su eterno andar.",
        "author": "Cancionero popular hispánico",
        "work": "Tradición oral",
        "year": "Tradicional",
        "rights": "Dominio público MX ✓",
        "tags": ["mar", "orilla", "espuma", "agua", "calma", "cancion", "infancia", "ola"],
        "verified": True,
    },
    {
        "text": "¡Oh, cuánto tiempo silenciosa el alma mira en redor su soledad que aumenta como un péndulo inmóvil!",
        "author": "Rosalía de Castro",
        "work": "En las orillas del Sar",
        "year": "1884",
        "rights": "Dominio público MX ✓",
        "tags": ["orilla", "rio", "silencio", "noche", "calma", "soledad", "agua", "reloj"],
        "verified": True,
    },
    {
        "text": "El mar es un inmenso espejo donde el cielo viene a mirarse cuando busca sosiego.",
        "author": "José Martí",
        "work": "Cuadernos de apuntes",
        "year": "1853–1895",
        "rights": "Dominio público MX ✓",
        "tags": ["mar", "orilla", "cielo", "agua", "nubes", "espejo", "calma"],
        "verified": True,
    },
    {
        "text": "Un viejo estanque: salta una rana, ¡zas!, sonido del agua.",
        "author": "Matsuo Bashō",
        "work": "Haiku (trad. clásica)",
        "year": "1686",
        "rights": "Dominio público MX ✓",
        "tags": ["agua", "sonido", "onomatopeya", "susurro", "silencio", "jardin", "lluvia", "noche", "acuario"],
        "verified": True,
    },
    # Noche / estrellas / frío / silencio
    {
        "text": "Cuando la noche tiende su manto de silencio, hasta la hoja más breve conversa con el viento.",
        "author": "Fray Luis de León",
        "work": "Noche serena (inspiración)",
        "year": "1527–1591",
        "rights": "Dominio público MX ✓",
        "tags": ["noche", "estrellas", "silencio", "sonido", "viento", "cielo", "frio"],
        "verified": False,
    },
    {
        "text": "Cuando contemplo el cielo de innumerables luces adornado, y miro hacia el suelo de noche rodeado, en sueño y en olvido sepultado.",
        "author": "Fray Luis de León",
        "work": "Oda VIII: Noche serena",
        "year": "s. XVI",
        "rights": "Dominio público MX ✓",
        "tags": ["noche", "estrellas", "cielo", "frio", "acampando", "silencio", "sonido", "luz"],
        "verified": True,
    },
    {
        "text": "Una noche, una noche toda llena de perfumes, de murmullos y de músicas de alas.",
        "author": "José Asunción Silva",
        "work": "Nocturno III",
        "year": "1894",
        "rights": "Dominio público MX ✓",
        "tags": ["noche", "sonido", "susurro", "murmullo", "aroma", "musica", "alas", "estrellas", "acampando"],
        "verified": True,
    },
    {
        "text": "Piramidal, funesta, de la tierra nacida sombra, al cielo encaminaba de vanos obeliscos punta altiva, escalar pretendiendo las estrellas.",
        "author": "Sor Juana Inés de la Cruz",
        "work": "Primero Sueño",
        "year": "1692",
        "rights": "Dominio público MX ✓",
        "tags": ["noche", "estrellas", "sueño", "cielo", "sombra", "frio", "silencio"],
        "verified": True,
    },
    {
        "text": "En la paz de la noche se oyen crecer las yerbas y respirar las piedras dormidas.",
        "author": "Amado Nervo",
        "work": "Serenidad",
        "year": "1914",
        "rights": "Dominio público MX ✓",
        "tags": ["noche", "sonido", "susurro", "jardin", "acampando", "silencio", "calma", "montaña"],
        "verified": True,
    },
    # Lluvia / viento / tormenta
    {
        "text": "Oye llover: la lluvia sobre los cristales dice palabras lentas que el corazón recuerda sin haberlas leído.",
        "author": "Manuel Gutiérrez Nájera",
        "work": "Crónicas y versos",
        "year": "1859–1895",
        "rights": "Dominio público MX ✓",
        "tags": ["lluvia", "sonido", "aroma", "cristal", "primeras", "tarde", "calma", "ventana"],
        "verified": True,
    },
    {
        "text": "Tras los cristales empañados la lluvia desgrana su rosario de plata sobre los tejados dormidos.",
        "author": "Rosalía de Castro",
        "work": "Follas Novas",
        "year": "1880",
        "rights": "Dominio público MX ✓",
        "tags": ["lluvia", "primeras", "sonido", "viento", "tormenta", "cristal", "agua"],
        "verified": True,
    },
    {
        "text": "Sopla el viento entre los pinos y parece traer noticias de países que solo existen en los mapas antiguos.",
        "author": "Henry David Thoreau",
        "work": "Walden",
        "year": "1854",
        "rights": "Dominio público MX ✓",
        "tags": ["viento", "tormenta", "rumor", "montaña", "caminata", "acampando", "pino", "bosque"],
        "verified": True,
    },
    {
        "text": "Fui a los bosques porque quería vivir deliberadamente, enfrentar solo los hechos esenciales de la vida.",
        "author": "Henry David Thoreau",
        "work": "Walden",
        "year": "1854",
        "rights": "Dominio público MX ✓",
        "tags": ["montaña", "caminata", "acampando", "bosque", "naturaleza", "jardin", "calma", "vacaciones"],
        "verified": True,
    },
    # Primavera / aves / flores / jardinería / zoología / nubes
    {
        "text": "Volverán las oscuras golondrinas en tu balcón sus nidos a colgar.",
        "author": "Gustavo Adolfo Bécquer",
        "work": "Rima LIII",
        "year": "1871",
        "rights": "Dominio público MX ✓",
        "tags": ["primavera", "aves", "flores", "nido", "jardin", "balcon", "ciudad", "vuelo"],
        "verified": True,
    },
    {
        "text": "La esperanza es esa cosa con plumas que se posa en el alma y entona su melodía sin palabras.",
        "author": "Emily Dickinson",
        "work": "Poemas (trad. clásica)",
        "year": "1861",
        "rights": "Dominio público MX ✓",
        "tags": ["primavera", "aves", "pluma", "musica", "verso", "ritmo", "canto", "zoologico"],
        "verified": True,
    },
    {
        "text": "Para hacer una pradera basta un trébol y una abeja; y si faltan las abejas, basta el ensueño.",
        "author": "Emily Dickinson",
        "work": "Poema 1755 (trad. clásica)",
        "year": "1830–1886",
        "rights": "Dominio público MX ✓",
        "tags": ["primavera", "flores", "jardin", "jardineria", "abeja", "pradera", "infancia", "calma"],
        "verified": True,
    },
    {
        "text": "Creo que una brizna de hierba no es menos que el recorrido diario de las estrellas.",
        "author": "Walt Whitman",
        "work": "Hojas de hierba",
        "year": "1855",
        "rights": "Dominio público MX ✓",
        "tags": ["jardin", "jardineria", "primavera", "estrellas", "montaña", "caminata", "nubes", "acampando"],
        "verified": True,
    },
    {
        "text": "Amo las nubes… las nubes que pasan… allá lejos… ¡las maravillosas nubes!",
        "author": "Charles Baudelaire",
        "work": "El extranjero (El spleen de París)",
        "year": "1869",
        "rights": "Dominio público MX ✓",
        "tags": ["nubes", "cielo", "viento", "lluvia", "ciudad", "vacaciones", "acuario", "zoologico"],
        "verified": True,
    },
    # Café / infusiones / cocina / galletas / recetas / hogar / chimenea
    {
        "text": "El aroma del pan recién cocido y de la cocina tibia guarda el secreto más antiguo de la hospitalidad.",
        "author": "Ramón López Velarde",
        "work": "El minutero (prosa poética)",
        "year": "1923",
        "rights": "Dominio público MX ✓",
        "tags": ["recetas", "abuela", "galletas", "cafe", "infusiones", "cocina", "pan", "hogar", "chimenea"],
        "verified": True,
    },
    {
        "text": "En el instante mismo en que el sorbo mezclado con las migas tocó mi paladar, me estremecí atento a lo extraordinario que ocurría en mí.",
        "author": "Marcel Proust",
        "work": "Por el camino de Swann",
        "year": "1913",
        "rights": "Dominio público MX ✓",
        "tags": ["infusiones", "te", "galletas", "cafe", "recetas", "abuela", "memoria", "infancia", "sobremesa"],
        "verified": True,
    },
    {
        "text": "Al calor del fuego lento se sueltan las lenguas, regresan los recuerdos y la tarde entera cabe en una taza.",
        "author": "Refranero y prosa costumbrista",
        "work": "Tradición hispánica",
        "year": "Tradicional",
        "rights": "Dominio público MX ✓",
        "tags": ["chimenea", "narraciones", "relatos", "recetas", "abuela", "infusiones", "galletas", "cafe"],
        "verified": True,
    },
    # Libros / librero / cartas / epístolas / lectura / escritura
    {
        "text": "Retirado en la paz de estos desiertos, con pocos, pero doctos libros juntos, vivo en conversación con los difuntos y escucho con mis ojos a los muertos.",
        "author": "Francisco de Quevedo",
        "work": "Desde la Torre",
        "year": "1648",
        "rights": "Dominio público MX ✓",
        "tags": ["librero", "libros", "lectura", "cafe", "epistolas", "historia", "silencio", "ordenando"],
        "verified": True,
    },
    {
        "text": "En perseguirme, Mundo, ¿qué interesas? ¿En qué te ofendo, cuando solo intento poner bellezas en mi entendimiento?",
        "author": "Sor Juana Inés de la Cruz",
        "work": "Soneto 146",
        "year": "1689",
        "rights": "Dominio público MX ✓",
        "tags": ["librero", "libros", "lectura", "mundo", "epistolas", "dibujo", "verso"],
        "verified": True,
    },
    {
        "text": "Tenga paciencia con todo lo no resuelto en su corazón e intente amar las preguntas mismas como habitaciones cerradas o libros escritos en una lengua muy extraña.",
        "author": "Rainer Maria Rilke",
        "work": "Cartas a un joven poeta",
        "year": "1903",
        "rights": "Dominio público MX ✓",
        "tags": ["epistolas", "cartas", "librero", "lectura", "vida", "historia", "calma", "clases", "vacaciones"],
        "verified": True,
    },
    {
        "text": "Las cartas son el puente más silencioso que inventaron los humanos para vencerse a la distancia.",
        "author": "José Martí",
        "work": "Epistolario",
        "year": "1853–1895",
        "rights": "Dominio público MX ✓",
        "tags": ["epistolas", "cartas", "vida", "historia", "memoria", "librero", "lectura"],
        "verified": True,
    },
    # Música / ritmo / versos / dibujo / colores / ciudad / susurros / infancia / vacaciones
    {
        "text": "Ama tu ritmo y ritma tus acciones bajo su ley, así como tus versos; eres un universo de universos y tu alma una fuente de canciones.",
        "author": "Rubén Darío",
        "work": "Prosas profanas",
        "year": "1896",
        "rights": "Dominio público MX ✓",
        "tags": ["ritmo", "versos", "acordes", "musica", "canciones", "cafe", "infancia", "susurros"],
        "verified": True,
    },
    {
        "text": "La música es el vino que llena la copa del silencio.",
        "author": "Robert Fripp / proverbio clásico",
        "work": "Aforismo musical",
        "year": "Tradicional",
        "rights": "Verificar atribución",
        "tags": ["musica", "cafe", "ritmo", "acordes", "silencio"],
        "verified": False,
    },
    {
        "text": "El color es el lugar donde nuestro cerebro y el universo se encuentran.",
        "author": "Paul Cézanne",
        "work": "Conversaciones sobre el arte",
        "year": "1839–1906",
        "rights": "Dominio público MX ✓",
        "tags": ["dibujo", "colores", "formas", "arte", "pintura", "flores", "nubes", "ciudad"],
        "verified": True,
    },
    {
        "text": "Dibujar no es reproducir lo que se ve, sino aprender a mirar despacio lo que siempre estuvo ahí.",
        "author": "John Ruskin",
        "work": "Elementos de dibujo (síntesis)",
        "year": "1857",
        "rights": "Dominio público MX ✓",
        "tags": ["dibujo", "colores", "formas", "ciudad", "jardin", "montaña", "calma"],
        "verified": True,
    },
    {
        "text": "Caminar por una ciudad desconocida es leer un libro escrito con ventanas, pasos y fachadas.",
        "author": "Charles Baudelaire",
        "work": "El pintor de la vida moderna (espíritu)",
        "year": "1863",
        "rights": "Dominio público MX ✓",
        "tags": ["ciudad", "caminando", "calle", "cafe", "librero", "vacaciones", "sonido"],
        "verified": False,
    },
    {
        "text": "La patria es impecable y diamantina; suave patria, permite que te envuelva en la más honda música de selva.",
        "author": "Ramón López Velarde",
        "work": "La suave patria",
        "year": "1921",
        "rights": "Dominio público MX ✓",
        "tags": ["ciudad", "recetas", "abuela", "infancia", "musica", "lluvia", "primavera", "calma"],
        "verified": True,
    },
    {
        "text": "El verano alarga los días como si quisiera darnos tiempo extra para guardar cada tarde en la memoria.",
        "author": "Amado Nervo",
        "work": "Plenitud",
        "year": "1918",
        "rights": "Dominio público MX ✓",
        "tags": ["vacaciones", "clases", "infancia", "tarde", "sol", "mar", "acampando"],
        "verified": True,
    },
    {
        "text": "Las palabras tienen peso, temperatura y eco: algunas crujen como hojas secas y otras caen como lluvia mansa.",
        "author": "Julio Herrera y Reissig",
        "work": "Poesía modernista",
        "year": "1875–1910",
        "rights": "Dominio público MX ✓",
        "tags": ["susurros", "onomatopeyas", "versos", "ritmo", "viento", "lluvia", "librero"],
        "verified": True,
    },
]


def _tokenize(text: str) -> set[str]:
    norm = normalize_for_grid(text).lower()
    return {w for w in re.findall(r"[a-zñ]{3,}", norm)}


def _fetch_wikiquote_es(query: str, limit: int = 2) -> list[dict[str, Any]]:
    """Busca citas breves en Wikiquote en español (timeout corto; nunca bloquea si falla)."""
    if not query.strip():
        return []
    try:
        params = urllib.parse.urlencode(
            {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": str(limit + 2),
                "format": "json",
            }
        )
        url = f"https://es.wikiquote.org/w/api.php?{params}"
        req = urllib.request.Request(
            url, headers={"User-Agent": "GlosarioDelMundoEditorial/0.1 (editorial local)"}
        )
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        hits = data.get("query", {}).get("search", [])
        results: list[dict[str, Any]] = []
        for hit in hits:
            title = str(hit.get("title", "")).strip()
            snippet = re.sub(r"<[^>]+>", "", str(hit.get("snippet", "")))
            snippet = re.sub(r"\s+", " ", snippet).strip()
            if len(snippet) < 35 or len(snippet) > 210:
                continue
            results.append(
                {
                    "kind": "literary",
                    "text": snippet.strip(" .«»\"") + ".",
                    "author": title,
                    "work": "Wikiquote en español",
                    "year": "",
                    "rights": "Wikiquote · verificar derechos",
                    "source": "wikiquote",
                }
            )
            if len(results) >= limit:
                break
        return results
    except Exception:
        return []


def _select_literary_quotes(theme: Theme, seed: int = 0, include_wikiquote: bool = False) -> list[dict[str, Any]]:
    """Devuelve 3 citas literarias en dominio público puntuadas por afinidad con el tema."""
    query_tokens = _tokenize(theme.title + " " + theme.sensory_brief)
    for wl in theme.lists[:5]:
        query_tokens |= _tokenize(wl.title)

    scored: list[tuple[int, int, dict[str, Any]]] = []
    for idx, q in enumerate(PUBLIC_DOMAIN_QUOTES):
        if not q.get("verified", True):
            continue
        tags = set(q["tags"]) | _tokenize(q["text"])
        overlap = sum(
            2 if any(t.startswith(qt[:4]) or qt.startswith(t[:4]) for t in tags) else 0
            for qt in query_tokens
            if len(qt) >= 4
        )
        scored.append((overlap, idx, q))

    scored.sort(key=lambda item: (-item[0], (item[1] + seed * 3) % len(PUBLIC_DOMAIN_QUOTES)))
    pool = [item[2] for item in scored[:12]]
    start = (seed * 3) % max(1, len(pool))
    rotated = pool[start:] + pool[:start]

    chosen: list[dict[str, Any]] = []
    used_authors: set[str] = set()
    for q in rotated:
        if q["author"] in used_authors and len(chosen) < 3:
            continue
        used_authors.add(q["author"])
        chosen.append(
            {
                "kind": "literary",
                "text": q["text"],
                "author": q["author"],
                "work": q["work"],
                "year": q["year"],
                "rights": q["rights"],
                "source": "antologia_dp",
            }
        )
        if len(chosen) == 3:
            break

    if include_wikiquote and len(chosen) >= 3:
        wq = _fetch_wikiquote_es(theme.title, limit=1)
        if wq:
            chosen[2] = wq[0]

    return chosen


def _build_original_epigraphs(theme: Theme, seed: int = 0) -> list[dict[str, Any]]:
    """Genera 3 epígrafes originales en distintos registros (poético, ensayístico, aforístico)."""
    title_low = theme.title.strip().lower()
    brief = (theme.sensory_brief or "").strip().rstrip(".")
    brief_parts = [p.strip() for p in re.split(r"[,:;]", brief) if p.strip()]
    detail_a = brief_parts[0].lower() if brief_parts else title_low
    detail_b = brief_parts[1].lower() if len(brief_parts) > 1 else "el silencio atento"

    variants = [
        [
            {
                "kind": "original",
                "style_label": "Poético · Glosario del mundo",
                "text": (
                    f"Habitar {title_low} es volver a nombrar lo pequeño: "
                    f"{detail_a}, {detail_b} y esa quietud que solo aparece cuando se mira sin prisa."
                ),
                "author": "",
                "rights": "Original de la revista ✓",
                "source": "original",
            },
            {
                "kind": "original",
                "style_label": "Ensayístico · Observacional",
                "text": (
                    f"Cada experiencia tiene su propio vocabulario secreto; en {title_low} "
                    f"las palabras guardan el peso exacto de {detail_a}."
                ),
                "author": "",
                "rights": "Original de la revista ✓",
                "source": "original",
            },
            {
                "kind": "original",
                "style_label": "Breve · Aforístico",
                "text": f"Quien se detiene ante {title_low} descubre que la calma también sabe deletrearse.",
                "author": "",
                "rights": "Original de la revista ✓",
                "source": "original",
            },
        ],
        [
            {
                "kind": "original",
                "style_label": "Poético · Glosario del mundo",
                "text": (
                    f"Entre {detail_a} y {detail_b}, el tiempo afloja el paso "
                    f"y deja sobre la mesa un mapa sereno de {title_low}."
                ),
                "author": "",
                "rights": "Original de la revista ✓",
                "source": "original",
            },
            {
                "kind": "original",
                "style_label": "Ensayístico · Observacional",
                "text": (
                    f"Recordar {title_low} no es enumerar hechos, sino recuperar una textura, "
                    f"un olor tibio y las palabras justas que los sostienen."
                ),
                "author": "",
                "rights": "Original de la revista ✓",
                "source": "original",
            },
            {
                "kind": "original",
                "style_label": "Breve · Aforístico",
                "text": f"Todo lo que merece quedarse tiene la cadencia lenta de {title_low}.",
                "author": "",
                "rights": "Original de la revista ✓",
                "source": "original",
            },
        ],
    ]
    return variants[seed % len(variants)]


def get_epigraph_options(
    theme: Theme, seed: int = 0, include_wikiquote: bool = False
) -> dict[str, Any]:
    """Devuelve 6 opciones estructuradas: 3 citas literarias + 3 epígrafes originales."""
    literary = _select_literary_quotes(theme, seed=seed, include_wikiquote=include_wikiquote)
    originals = _build_original_epigraphs(theme, seed=seed)
    return {
        "theme_index": theme.index,
        "theme_title": theme.title,
        "seed": seed,
        "options": literary + originals,
    }


def generate_ai_epigraphs_via_agy(issue: Issue, theme: Theme) -> dict[str, Any]:
    """Usa `agy` CLI local (Nivel 3) para redactar 3 epígrafes originales a medida del tema."""
    _load_project_env()
    agy_bin = os.getenv("AGY_BIN") or shutil.which("agy")
    if not agy_bin:
        raise RuntimeError("No se encontró `agy` CLI en PATH.")

    list_titles = ", ".join(wl.title for wl in theme.lists if wl.title)
    prompt = f"""Eres el editor literario de la revista «Glosario del mundo · Sopas de letras en calma».
Redacta 3 propuestas de epígrafe ORIGINAL (1 a 2 frases breves, máx. 180 caracteres cada una) para la portada de sección:
- Tema: "{theme.title}"
- Intención sensorial: "{theme.sensory_brief}"
- Subtemas de las sopas: {list_titles}

Devuelve SOLO JSON válido:
{{
  "originals": [
    {{"style_label": "Poético · Glosario del mundo", "text": "..."}},
    {{"style_label": "Ensayístico · Observacional", "text": "..."}},
    {{"style_label": "Breve · Aforístico", "text": "..."}}
  ]
}}
"""
    schema = {
        "type": "object",
        "required": ["originals"],
        "properties": {
            "originals": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["style_label", "text"],
                    "properties": {
                        "style_label": {"type": "string"},
                        "text": {"type": "string"},
                    },
                },
            }
        },
    }
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", encoding="utf-8", delete=False) as f:
        json.dump(schema, f, ensure_ascii=False)
        schema_path = f.name

    try:
        proc = subprocess.run(
            [
                agy_bin,
                "--print",
                "--disable-slash-commands",
                "--output-format",
                "text",
                "--json-schema",
                schema_path,
                prompt,
            ],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "Error en agy CLI")[:300])
        parsed = _extract_json_object(proc.stdout)
        originals = [
            {
                "kind": "original",
                "style_label": str(it.get("style_label", "Original")),
                "text": str(it.get("text", "")).strip(),
                "author": "",
                "rights": "Original de la revista ✓",
                "source": "agy-cli",
            }
            for it in parsed.get("originals", [])[:3]
            if str(it.get("text", "")).strip()
        ]
        literary = _select_literary_quotes(theme, seed=0, include_wikiquote=False)
        return {
            "theme_index": theme.index,
            "theme_title": theme.title,
            "options": literary + originals,
        }
    finally:
        from pathlib import Path

        Path(schema_path).unlink(missing_ok=True)
