# Revista de Sopa de Letras — Estudio Editorial A5 (Preprensa CMYK)

Herramienta local para gestionar el catálogo de números de la revista, curar glosarios sensoriales en 3 niveles, dar visto bueno a las 80 listas y exportar paquetes listos para **Affinity Publisher** e imprenta en formato **A5 (148 × 210 mm)**.

## Especificaciones editoriales y de preprensa

- **Formato:** A5 (`148 × 210 mm`), diseño minimalista y funcional inspirado en **elementary OS**.
- **Preprensa integrada:**
  - **Rebase (bleed):** configurable de **3 a 5 mm** hacia afuera (`/BleedBox` y `/TrimBox` reales) y **5 mm** de margen interno de seguridad, con **guías de corte**.
  - **Color:** **DeviceCMYK puro** (sin RGB; texto en negro puro `C0 M0 Y0 K100`) en todos los activos de `pdf-cmyk/` y en el PDF maestro.
  - **Resolución de imágenes:** 300 DPI (mínimo 250 DPI), auditable con `uv run sopa check-image`.
  - **Sobreimpresión (Overprint):** desactivada en vectores, fondos y blancos; controlada explícitamente en texto 100% K.
  - **Sin perfiles ICC:** ningún PDF incrusta perfiles ICC.
- **Estructura por número:** 8 temas × 10 sopas de letras = **80 sopas** (`15 × 15`, 15 palabras colocadas de 20 curadas, sin tildes en rejilla y conservando la `Ñ`).

## Inicio rápido

```bash
cd /home/oscar-isaac/.gemini/antigravity/scratch/revista-sopa-de-letras
cp .env.example .env   # Configura API Nivel 2 y variables de Cloudflare Access/Tunnel
uv run sopa serve      # Abre en http://127.0.0.1:8123
./scripts/start-tunnel.sh  # Publica en https://glosario-mundo.nativodigital-oi.com
```

## Acceso colaborativo y seguridad (Cloudflare Zero Trust + Invitaciones)

- **Borde (Cloudflare Zero Trust Access):** `https://glosario-mundo.nativodigital-oi.com` exige autenticación por **PIN de un solo uso al correo electrónico** únicamente para correos incluidos en la política reutilizable **«Glosario del mundo - Invitados»**.
- **Aplicación (RBAC e invitaciones):** verifica criptográficamente el encabezado JWT `Cf-Access-Jwt-Assertion` contra `nativodigital.cloudflareaccess.com/cdn-cgi/access/certs` y administra roles (`admin`, `editor`, `revisor`) e invitaciones privadas desde el panel **Equipo y acceso**.

## Arquitectura en 3 niveles

| Nivel | Motor | Comandos / Uso |
|---|---|---|
| **Nivel 1 — Código** | Python determinístico (`solver`, `validator`, `pdf_renderer`, `exporter`, `prepress`) | `uv run sopa validate <id>`, `uv run sopa generate <id>`, `uv run sopa check-pdf`, `uv run sopa check-image` |
| **Nivel 2 — Modelo pequeño** | API (Gemini u OpenAI-compatible en `.env`) | `uv run sopa clean-api <id>` o botón **Limpiar vía API (Nivel 2)** en la web |
| **Nivel 3 — Modelo grande** | `agy` CLI local en este equipo (`--print --json-schema`) | `uv run sopa curate-agy <id> --theme 1` o botón **Curar con agy CLI** en la web |
