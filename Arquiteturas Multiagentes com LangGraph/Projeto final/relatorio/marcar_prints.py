"""Desenha retângulos e legendas nos prints do LangSmith (o que o leitor deve olhar).

  python relatorio/marcar_prints.py PASTA_DAS_CAPTURAS

Lê as capturas originais e grava relatorio/prints/printN.png já marcados. As coordenadas são das capturas de 17/12.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SAIDA = Path(__file__).resolve().parent / "prints"
VERMELHO, VERDE, AMARELO = (235, 64, 52), (46, 204, 113), (255, 196, 0)

# arquivo de origem -> (nome de saída, [(caixa x0,y0,x1,y1), cor, legenda, posição da legenda: "acima"|"abaixo"])
MARCAS = {
    "7.png": ("print1.png", [
        ((468, 118, 656, 312), VERMELHO, "v1: notas abaixo de 1", "acima"),
        ((908, 456, 1372, 578), VERDE, "v2: 1,00 em tudo", "acima"),
        ((908, 600, 1372, 650), VERMELHO, "v1: 0,64 · 0,86 · 0,79", "abaixo"),
    ]),
    "8.png": ("print2.png", [
        ((943, 187, 1543, 234), VERMELHO, "resposta certa (1,00), mas 1º passo e trajetória 0,00", "abaixo"),
        ((943, 433, 1543, 528), VERMELHO, "mensagens da Ana e Carla: rota errada", "abaixo"),
    ]),
    "16.png": ("print3.png", [
        ((42, 330, 398, 472), VERMELHO, "supervisor → financeiro (sem fontes)", "abaixo"),
        ((447, 149, 600, 178), VERMELHO, "", "abaixo"),
        ((1066, 149, 1250, 178), VERMELHO, "1º passo e trajetória: 0,00", "abaixo"),
        ((455, 532, 660, 642), VERMELHO, "agentes: financeiro primeiro", "abaixo"),
    ]),
    "23.png": ("print5.png", [
        ((20, 8, 420, 62), AMARELO, "", "abaixo"),
        ((26, 280, 1798, 334), VERDE, "invoke: aprovar, editar ou rejeitar a proposta pausada", "abaixo"),
        ((26, 418, 1798, 472), VERDE, "stream: progresso enquanto o grafo roda", "abaixo"),
    ]),
    "25c.png": ("print6.png", [
        ((372, 80, 1714, 112), VERDE, "colunas: empresa, corpus, mensagem, modelo, versão, vetor e data (sem texto)", "abaixo"),
        ((1381, 118, 1534, 870), AMARELO, "embedding (1536 dim.)", "abaixo"),
        ((588, 882, 668, 906), VERDE, "40 mensagens", "acima"),
    ]),
    "30c.png": ("print7.png", [
        ((77, 160, 587, 670), VERDE, "o grafo da v2, desenhado a partir do código", "abaixo"),
        ((847, 210, 1122, 382), AMARELO, "consenso → supervisor → especialista (Financeiro)", "abaixo"),
        ((882, 733, 1627, 840), VERDE, "resposta com as duas fontes", "acima"),
    ]),
    "31c.png": ("print8.png", [
        ((396, 434, 505, 465), VERMELHO, "parou aqui", "abaixo"),
        ((857, 470, 1638, 810), VERMELHO, "INTERRUPT: proposta das 14h esperando decisão", "acima"),
        ((857, 820, 1638, 935), VERDE, "a pessoa decide: aprovar, editar ou rejeitar", "acima"),
    ]),
    "34c.png": ("print9.png", [
        ((404, 499, 497, 529), VERDE, "gravar só depois do Resume", "abaixo"),
        ((888, 813, 1517, 862), VERDE, "Gravado", "acima"),
    ]),
    "21.png": ("print4.png", [
        ((42, 200, 398, 500), VERDE, "entrada (router) → supervisor → agente_fontes", "abaixo"),
        ((439, 142, 1240, 172), VERDE, "todas as notas 1,00", "abaixo"),
        ((452, 527, 640, 634), VERDE, "agentes: fontes → financeiro", "abaixo"),
    ]),
}


def fonte(tamanho=17):
    for nome in ("arialbd.ttf", "arial.ttf", "segoeuib.ttf"):
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            continue
    return ImageFont.load_default()


def marcar(origem: Path, destino: Path, caixas):
    img = Image.open(origem).convert("RGB")
    d = ImageDraw.Draw(img)
    f = fonte()
    for (x0, y0, x1, y1), cor, legenda, onde in caixas:
        d.rectangle((x0, y0, x1, y1), outline=cor, width=4)
        if not legenda:
            continue
        l, t, r, b = d.textbbox((0, 0), legenda, font=f)
        w, h = r - l + 12, b - t + 10
        y = y1 + 4 if onde == "abaixo" else y0 - h - 4
        y = min(max(y, 0), img.height - h)
        x = min(max(x0, 0), img.width - w)
        d.rectangle((x, y, x + w, y + h), fill=cor)
        d.text((x + 6, y + 4 - t), legenda, font=f, fill=(0, 0, 0) if cor == AMARELO else (255, 255, 255))
    img.save(destino)


def main():
    origem = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    SAIDA.mkdir(exist_ok=True)
    for arquivo, (nome, caixas) in MARCAS.items():
        marcar(origem / arquivo, SAIDA / nome, caixas)
        print("ok", nome)


if __name__ == "__main__":
    main()
