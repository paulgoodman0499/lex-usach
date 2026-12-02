#!/usr/bin/env python3
"""
Indexador del repositorio LEX de Contraloría Universitaria USACH.

Fuente oficial: https://documentos.contraloria.usach.cl/publics/normativa_interna.php
(buscador público de normativa interna mantenido por el Departamento de Control de Legalidad).

Modos:
  indice   Recorre el buscador LEX y registra cada ficha (tipo, número, fecha, resumen,
           enlace a la ficha y al PDF). Es el modo principal.
  barrido  Prueba números de resolución de un año en el servidor de PDF
           (files/lex/R<aa><número>.pdf) para detectar documentos publicados que no
           aparecen en el índice. Solo registra existencia y enlace; opcionalmente lee
           el encabezado del PDF.

Salida: datos/lex.csv (base acumulada) y salida/LEX_USACH.xlsx (para descargar).

Buenas prácticas incorporadas: pausa entre consultas, identificación del agente,
reanudación incremental (no vuelve a consultar fichas ya registradas) y solo metadatos.
"""
import argparse
import csv
import datetime as dt
import html
import io
import os
import re
import sys
import time

import requests

BASE = "https://documentos.contraloria.usach.cl/publics/normativa_interna.php"
FILES = "https://documentos.contraloria.usach.cl/files/lex/"
UA = "LEX-USACH-indexador/1.0 (Departamento de Promocion del Cumplimiento USACH)"
CSV_PATH = os.path.join("datos", "lex.csv")
XLSX_PATH = os.path.join("salida", "LEX_USACH.xlsx")
CAMPOS = ["clave", "tipo", "numero", "fecha", "anio", "resumen", "enlace_pdf",
          "enlace_ficha", "origen", "estado_pdf", "registrado"]
TIPOS = {"RESOLUCION": "RES", "DECRETO": "DEC", "CIRCULAR": "CIR", "LEY": "LEY",
         "DECRETO CON FUERZA DE LEY": "DFL"}

S = requests.Session()
S.headers["User-Agent"] = UA


def get(url, pausa):
    for intento in range(3):
        try:
            r = S.get(url, timeout=40)
            time.sleep(pausa)
            return r
        except requests.RequestException:
            time.sleep(5 * (intento + 1))
    return None


def limpiar(t):
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t).strip()


def cargar():
    if not os.path.exists(CSV_PATH):
        return {}
    with open(CSV_PATH, encoding="utf-8") as f:
        return {r["clave"]: r for r in csv.DictReader(f)}


def guardar(base):
    os.makedirs("datos", exist_ok=True)
    filas = sorted(base.values(), key=lambda r: (r["fecha"], r["tipo"], int(r["numero"] or 0)),
                   reverse=True)
    with open(CSV_PATH, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        w.writerows(filas)


FILA = re.compile(
    r'href="(normativa_interna\.php\?opc=detalle[^"]+)">\s*(.*?)\s*</a>.*?'
    r"Resumen</div>\s*<div class='table_cell_full'>(.*?)</div>", re.S)
DOC = re.compile(r"^(.*?)\s+NRO:\s*(\d+)\s+DEL\s+(\d{4}-\d{2}-\d{2})", re.S)


def normalizar_pdf(pdf):
    """Corrige enlaces anómalos de la ficha: URL externa incrustada o aviso de copia en Archivo Central."""
    if "Solicitar copia" in pdf:
        return "", "Sin PDF: solicitar copia a Archivo Central"
    if "/lex/http" in pdf:
        return pdf.split("/lex/", 1)[1], "Enlazado en ficha (sitio externo)"
    return pdf, ""


def modo_indice(base, args):
    nuevos = 0
    pagina = 1
    params = f"tipo={args.tipo}&ano={args.anio or ''}&capitulo=&materia=&num=&cc=&palabra="
    while True:
        r = get(f"{BASE}?{params}&page={pagina}", args.pausa)
        if r is None or r.status_code != 200:
            print(f"Página {pagina}: sin respuesta; se detiene.", file=sys.stderr)
            break
        filas = FILA.findall(r.text)
        if not filas:
            break
        for href, doc, resumen in filas:
            m = DOC.match(limpiar(doc))
            if not m:
                continue
            tipo_txt, num, fecha = m.groups()
            tipo = TIPOS.get(tipo_txt.strip().upper(), tipo_txt.strip()[:3].upper())
            clave = f"{tipo}-{num}-{fecha[:4]}"
            ficha = BASE.rsplit("/", 1)[0] + "/" + html.unescape(href)
            prev = base.get(clave)
            if prev and prev["origen"] == "indice" and (
                    args.sin_detalle or prev["enlace_pdf"] or prev["estado_pdf"].startswith("Sin PDF")):
                continue
            pdf, nota = "", ""
            if not args.sin_detalle:
                d = get(ficha, args.pausa)
                if d is not None:
                    enl = re.findall(r'href="\.\./files/([^"]+\.pdf)"', d.text, re.I)
                    pdf = FILES.rsplit("lex/", 1)[0] + enl[0] if enl else ""
                    pdf, nota = normalizar_pdf(pdf)
            base[clave] = {
                "clave": clave, "tipo": tipo, "numero": num, "fecha": fecha,
                "anio": fecha[:4], "resumen": limpiar(resumen), "enlace_pdf": pdf,
                "enlace_ficha": ficha, "origen": "indice",
                "estado_pdf": ("Pendiente (ficha no revisada)" if args.sin_detalle
                               else nota or ("Enlazado en ficha" if pdf else "Sin PDF en ficha")),
                "registrado": dt.date.today().isoformat()}
            nuevos += 1
        print(f"Página {pagina}: {len(filas)} fichas (nuevas acumuladas: {nuevos})")
        if args.max_paginas and pagina >= args.max_paginas:
            break
        pagina += 1
        if nuevos and pagina % 5 == 0:
            guardar(base)
    return nuevos


def encabezado_pdf(contenido):
    """Lee la primera página: título en mayúsculas y timbre 'SANTIAGO, dd/mm/aaaa - N'."""
    try:
        from pypdf import PdfReader
        texto = PdfReader(io.BytesIO(contenido)).pages[0].extract_text() or ""
    except Exception:
        return "", ""
    fecha = ""
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})\s*-\s*\d+", texto)
    if m:
        fecha = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    lineas = [l.strip() for l in texto.splitlines() if l.strip()]
    titulo = []
    for l in lineas:
        if l.upper().startswith("SANTIAGO") or l.upper().startswith("VISTOS"):
            break
        if l.isupper() and not re.match(r"^(REP[ÚU]BLICA|UNIVERSIDAD|RECTOR|VICERRECTOR|DIRECCI|SECRETAR|CONTRALOR|EXENTO)", l):
            titulo.append(l)
    return " ".join(titulo)[:400], fecha


def modo_barrido(base, args):
    aa = str(args.anio)[-2:]
    nuevos = 0
    for n in range(args.desde, args.hasta + 1):
        clave = f"RES-{n}-{args.anio}"
        if clave in base:
            continue
        url = f"{FILES}R{aa}{n}.pdf"
        r = get(url, args.pausa)
        if r is None or r.status_code != 200 or b"%PDF" not in r.content[:1024]:
            continue
        titulo, fecha = encabezado_pdf(r.content) if args.leer_pdf else ("", "")
        base[clave] = {
            "clave": clave, "tipo": "RES", "numero": str(n), "fecha": fecha,
            "anio": str(args.anio), "resumen": titulo or "(no indexada; leer PDF)",
            "enlace_pdf": url, "enlace_ficha": "", "origen": "barrido",
            "estado_pdf": "Publicado, no indexado en LEX" if titulo or not args.leer_pdf
            else "Publicado; texto no legible (posible escaneo)",
            "registrado": dt.date.today().isoformat()}
        nuevos += 1
        print(f"R{aa}{n}: encontrada")
        if nuevos % 25 == 0:
            guardar(base)
    return nuevos


def exportar_excel(base, anio=None, ruta=XLSX_PATH):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    os.makedirs("salida", exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "LEX"
    cab = ["Tipo", "Número", "Fecha", "Año", "Resumen / materia", "PDF", "Ficha LEX",
           "Origen", "Estado del PDF", "Registrado el"]
    ws.append(cab)
    filas = sorted((r for r in base.values() if not anio or r["anio"] == str(anio)),
                   key=lambda r: (r["fecha"] or r["anio"], int(r["numero"] or 0)), reverse=True)
    for r in filas:
        fecha = None
        if r["fecha"]:
            try:
                fecha = dt.date.fromisoformat(r["fecha"])
            except ValueError:
                fecha = None
        ws.append([r["tipo"], int(r["numero"]) if r["numero"].isdigit() else r["numero"],
                   fecha, int(r["anio"]) if r["anio"].isdigit() else r["anio"], r["resumen"],
                   "Abrir PDF" if r["enlace_pdf"] else "", "Ver ficha" if r["enlace_ficha"] else "",
                   "Índice LEX" if r["origen"] == "indice" else "Barrido de números",
                   r["estado_pdf"], r["registrado"]])
        fila = ws.max_row
        if r["enlace_pdf"]:
            ws.cell(fila, 6).hyperlink = r["enlace_pdf"]
            ws.cell(fila, 6).font = Font(color="0563C1", underline="single")
        if r["enlace_ficha"]:
            ws.cell(fila, 7).hyperlink = r["enlace_ficha"]
            ws.cell(fila, 7).font = Font(color="0563C1", underline="single")
        ws.cell(fila, 3).number_format = "dd-mm-yyyy"
        ws.cell(fila, 5).alignment = Alignment(wrap_text=True, vertical="top")
    for c in range(1, len(cab) + 1):
        h = ws.cell(1, c)
        h.font = Font(bold=True, color="FFFFFF")
        h.fill = PatternFill("solid", fgColor="00517A")
        h.alignment = Alignment(vertical="center", wrap_text=True)
    anchos = [8, 10, 12, 7, 90, 11, 11, 18, 30, 13]
    for i, a in enumerate(anchos, 1):
        ws.column_dimensions[get_column_letter(i)].width = a
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    info = wb.create_sheet("Acerca de")
    for linea in [
        ["Índice del repositorio LEX de Contraloría Universitaria USACH"],
        ["Fuente oficial", BASE],
        ["Generado el", dt.datetime.now().strftime("%d-%m-%Y %H:%M")],
        ["Registros", len(filas)],
        ["Año filtrado", str(anio) if anio else "Todos"],
        ["Origen «Índice LEX»", "Ficha publicada en el buscador oficial."],
        ["Origen «Barrido de números»", "PDF publicado en el servidor que no figura en el buscador; verificar vigencia."],
        ["Alcance", "Solo metadatos (tipo, número, fecha, resumen, enlaces). No se copia el contenido de los documentos."],
    ]:
        info.append(linea)
    info.column_dimensions["A"].width = 30
    info.column_dimensions["B"].width = 100
    wb.save(ruta)
    print(f"Excel: {ruta} ({len(filas)} registros)")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--modo", choices=["indice", "barrido", "excel"], default="indice")
    p.add_argument("--tipo", default="", help="Filtro de tipo en modo índice: RES, DEC, CIR, LEY, DFL (vacío = todos)")
    p.add_argument("--anio", type=int, help="Año (filtro en modo índice; obligatorio en barrido)")
    p.add_argument("--desde", type=int, default=1)
    p.add_argument("--hasta", type=int, default=10000)
    p.add_argument("--pausa", type=float, default=1.0, help="Segundos entre consultas (por defecto 1)")
    p.add_argument("--max-paginas", type=int, default=0)
    p.add_argument("--sin-detalle", action="store_true", help="No abrir cada ficha (más rápido, sin enlace al PDF)")
    p.add_argument("--leer-pdf", action="store_true", help="En barrido, leer título y fecha del PDF")
    a = p.parse_args()
    base = cargar()
    if a.modo == "indice":
        print(f"Nuevas fichas: {modo_indice(base, a)}")
    elif a.modo == "barrido":
        if not a.anio:
            p.error("--anio es obligatorio en modo barrido")
        print(f"PDF no indexados encontrados: {modo_barrido(base, a)}")
    guardar(base)
    exportar_excel(base)
    if a.anio:
        exportar_excel(base, a.anio, os.path.join("salida", f"LEX_USACH_{a.anio}.xlsx"))


if __name__ == "__main__":
    main()
