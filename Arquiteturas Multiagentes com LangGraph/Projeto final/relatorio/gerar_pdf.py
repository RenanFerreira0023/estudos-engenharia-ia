"""Gera o PDF do relatório a partir do relatorio.md (Chrome sem janela).

  python relatorio/gerar_pdf.py

Os prints entram sozinhos: salve como relatorio/prints/print1.png ... print5.png. Enquanto um print não existir, o
PDF mostra uma caixa cinza com o que falta.
"""
import base64
import re
import subprocess
import sys
from pathlib import Path

import markdown

PASTA = Path(__file__).resolve().parent
NOME = "renan_ferreira_ai-agents_langgraph-multiagent"
NAVEGADORES = [Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
               Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")]

CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: "Segoe UI", Arial, sans-serif; font-size: 10.5pt; line-height: 1.45; color: #1a1a1a; }
h1 { font-size: 20pt; margin: 0 0 4px; } h2 { font-size: 14pt; margin-top: 22px; border-bottom: 1px solid #ccc; }
h3 { font-size: 11.5pt; margin-top: 16px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9pt; page-break-inside: avoid; }
th, td { border: 1px solid #bbb; padding: 4px 6px; vertical-align: top; text-align: left; }
th { background: #f0f0f0; }
code { font-family: Consolas, monospace; font-size: 8.8pt; background: #f4f4f4; padding: 0 2px; }
pre { background: #f6f6f6; border: 1px solid #ddd; padding: 8px; font-size: 8.2pt; white-space: pre-wrap;
      page-break-inside: avoid; }
pre code { background: none; }
blockquote { margin: 8px 0; padding: 6px 10px; background: #f7f7f2; border-left: 3px solid #999; }
hr { border: none; border-top: 1px solid #ddd; margin: 14px 0; }
figure { margin: 10px 0; page-break-inside: avoid; text-align: center; }
figure img { max-width: 100%; max-height: 120mm; border: 1px solid #ccc; }
figcaption { font-size: 8.8pt; color: #555; margin-top: 3px; }
.falta { border: 2px dashed #bbb; color: #888; padding: 18px; text-align: center; font-size: 9pt; }
"""


def trocar_prints(html: str) -> tuple[str, list[str]]:
    faltando = []

    def figura(m):
        n, legenda = m.group(1), m.group(2)
        arquivo = next((p for p in (PASTA / "prints").glob(f"print{n}.*")
                        if p.suffix.lower() in (".png", ".jpg", ".jpeg")), None)
        if not arquivo:
            faltando.append(f"print{n}.png")
            return f'<div class="falta">Print {n} pendente: {legenda}</div>'
        tipo = "jpeg" if arquivo.suffix.lower() in (".jpg", ".jpeg") else "png"
        dados = base64.b64encode(arquivo.read_bytes()).decode()
        return (f'<figure><img src="data:image/{tipo};base64,{dados}">'
                f"<figcaption>Figura {n}: {legenda}</figcaption></figure>")

    return re.sub(r"<p>\[print (\d+): (.+?)\]</p>", figura, html), faltando


def main():
    texto = (PASTA / "relatorio.md").read_text(encoding="utf-8")
    corpo = markdown.markdown(texto, extensions=["tables", "fenced_code", "sane_lists"])
    corpo, faltando = trocar_prints(corpo)
    html = PASTA / f"{NOME}.html"
    html.write_text(f'<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><style>{CSS}</style></head>'
                    f"<body>{corpo}</body></html>", encoding="utf-8")
    navegador = next((n for n in NAVEGADORES if n.exists()), None)
    if not navegador:
        print(f"Sem Chrome/Edge: abra {html.name} no navegador e use Imprimir → Salvar como PDF.")
        return 1
    pdf = PASTA / f"{NOME}.pdf"
    subprocess.run([str(navegador), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html.as_uri()], check=True, capture_output=True, timeout=120)
    if "--manter-html" not in sys.argv:
        html.unlink()
    print(f"PDF: {pdf.name} ({pdf.stat().st_size // 1024} KB)")
    print("Prints pendentes:", ", ".join(faltando) if faltando else "nenhum")
    return 0


if __name__ == "__main__":
    sys.exit(main())
