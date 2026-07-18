#!/usr/bin/env python3
"""
Higienizador de Autos Jurídicos
================================

Limpa o "entulho" de PDFs de autos processuais brasileiros e devolve um texto
pronto para leitura, pesquisa e extração de conteúdo (TXT ou DOCX).

PDFs baixados do PJe, e-SAJ, e-proc, Projudi, STF/STJ e Tribunais de Contas vêm
poluídos por ruído sem valor analítico, que atrapalha a leitura e a busca:
carimbos de "Documento assinado eletronicamente por...", "Fls.: N", URLs de
validação, "Número do documento/processo", hashes de certificação, chamadas de
QR Code e rodapés de escritório. Este utilitário remove esse ruído de forma
configurável, sem tocar no conteúdo jurídico.

Roda 100% offline (Python + pypdf). Não usa IA, LLM nem qualquer API externa,
o que preserva o sigilo dos documentos: nada sai da sua máquina.

O que NÃO faz
-------------
Não faz OCR. Se o PDF for imagem escaneada, o pypdf não extrai texto e o
programa avisa quantas páginas vieram "vazias" (use um OCR antes, por exemplo
ocrmypdf, e depois rode o higienizador sobre o PDF pesquisável).

Uso
---
    python3 higienizador_autos.py autos.pdf
    python3 higienizador_autos.py autos.pdf --saida limpo.txt
    python3 higienizador_autos.py autos.pdf --docx
    python3 higienizador_autos.py autos.pdf --paginas 271-349
    python3 higienizador_autos.py autos.pdf --agressivo
    python3 higienizador_autos.py autos.pdf --relatorio
    python3 higienizador_autos.py uma_pasta/            # processa todos os PDFs da pasta

Licença: MIT. Inspirado no projeto Extrator_PDF_Juridico, de Pedro Giudice.
"""
import argparse
import glob
import os
import re
import sys

__version__ = "1.0.0"

# ---------------------------------------------------------------------------
# Regras de ruído. Cada regra é (nome, regex_compilado, aplica_por_padrão).
# Uma LINHA é descartada se casar (search) com qualquer regra ativa.
# ---------------------------------------------------------------------------
_REGRAS = [
    # Assinatura eletrônica / certificação (PJe, e-SAJ, e-proc, Projudi, etc.)
    ("assinatura_eletronica",
     re.compile(r"assinad[oa] eletronicamente por", re.IGNORECASE), True),
    ("assinatura_digital_icp",
     re.compile(r"\b(ICP-?Brasil|certificad[oa] digital|carimbo do tempo)\b", re.IGNORECASE), True),
    # Numeração de folhas dos autos ("Fls.: 271")
    ("folhas",
     re.compile(r"^\s*Fls\.?\s*:?\s*\d+\s*$", re.IGNORECASE), True),
    # Números de processo/documento em rodapé automatizado
    ("numero_documento",
     re.compile(r"^\s*N[úu]mero do (documento|processo)\s*:", re.IGNORECASE), True),
    # URLs de validação / verificação de autenticidade
    ("url_validacao",
     re.compile(r"https?://\S*(validacao|autenticidade|verificar|pjekz|consultadocumento|comprovante)\S*", re.IGNORECASE), True),
    ("url_solta",
     re.compile(r"^\s*https?://\S+\s*$", re.IGNORECASE), True),
    # Chamada de QR Code / redes sociais no cabeçalho
    ("qr_code",
     re.compile(r"Aponte a c[âa]mera para o QR\s*Code", re.IGNORECASE), True),
    # Rodapé/cabeçalho com domínio: "1 www.dominio.com.br" ou "www.dominio.com.br"
    ("cabecalho_dominio",
     re.compile(r"^\s*\d*\s*www\.[\w.-]+\s*$", re.IGNORECASE), True),
    # Hash isolado (hex longo) ou id numérico longo de validação
    ("hash_hex",
     re.compile(r"^\s*[0-9a-f]{16,}\s*$", re.IGNORECASE), True),
    ("id_numerico_longo",
     re.compile(r"^\s*\d{20,}\s*$"), True),
    # Código curto de validação ao fim da linha de assinatura (ex.: "- 67cd47f")
    ("codigo_curto",
     re.compile(r"^\s*-\s*[0-9a-f]{6,8}\s*$", re.IGNORECASE), True),
    # ---- Só no modo --agressivo (cabeçalhos institucionais repetidos) ----
    ("poder_judiciario",
     re.compile(r"^\s*PODER JUDICI[ÁA]RIO\s*$", re.IGNORECASE), False),
    ("justica",
     re.compile(r"^\s*JUSTI[ÇC]A (DO TRABALHO|FEDERAL|ESTADUAL|ELEITORAL)\s*$", re.IGNORECASE), False),
    ("tribunal",
     re.compile(r"^\s*(SUPERIOR )?TRIBUNAL (REGIONAL|DE JUSTI[ÇC]A|DE CONTAS|SUPERIOR|FEDERAL).*$", re.IGNORECASE), False),
]


def extrai_por_pagina(pdf_path, intervalo=None):
    """Extrai o texto de cada página com pypdf. Retorna (paginas, total, (ini, fim))."""
    try:
        import pypdf
    except ImportError:
        sys.exit("Falta a biblioteca pypdf. Instale com: pip install pypdf")
    try:
        reader = pypdf.PdfReader(pdf_path)
    except Exception as e:  # PDF corrompido, protegido, etc.
        sys.exit(f"Não foi possível abrir o PDF ({pdf_path}): {e}")
    n = len(reader.pages)
    ini, fim = 1, n
    if intervalo:
        m = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", intervalo)
        if m:
            ini, fim = int(m.group(1)), int(m.group(2))
        elif intervalo.strip().isdigit():
            ini = fim = int(intervalo.strip())
        else:
            sys.exit(f"Intervalo inválido: {intervalo} (use, por exemplo, 271-349 ou 12)")
    ini, fim = max(1, ini), min(n, fim)
    paginas = []
    for i in range(ini - 1, fim):
        try:
            paginas.append(reader.pages[i].extract_text() or "")
        except Exception:
            paginas.append("")
    return paginas, n, (ini, fim)


def higieniza(texto, *, agressivo=False, dehifen=True):
    """Remove o ruído. Retorna (texto_limpo, contagem_por_categoria)."""
    regras = [(nome, rx) for (nome, rx, padrao) in _REGRAS if padrao or agressivo]
    contagem = {nome: 0 for nome, _ in regras}
    saida = []
    for linha in texto.splitlines():
        bruta = linha.rstrip()
        descartar = False
        for nome, rx in regras:
            if rx.search(bruta):
                contagem[nome] += 1
                descartar = True
                break
        if not descartar:
            saida.append(bruta)

    txt = "\n".join(saida)
    # Junta palavras quebradas por hífen no fim da linha (conservador: minúscula-minúscula)
    if dehifen:
        txt = re.sub(r"([a-zA-Zà-úÀ-Ú])-\n([a-zà-ú])", r"\1\2", txt)
    # Normaliza espaços e colapsa linhas em branco (3+ -> 1 em branco)
    txt = re.sub(r"[ \t]+\n", "\n", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip() + "\n", contagem


def salva_docx(texto, saida_docx, fonte=None):
    try:
        import docx
        from docx.shared import Pt
    except ImportError:
        sys.exit("Para --docx é preciso a biblioteca python-docx: pip install python-docx")
    d = docx.Document()
    for par in texto.split("\n\n"):
        p = d.add_paragraph()
        r = p.add_run(par.strip())
        if fonte:
            r.font.name = fonte
            r.font.size = Pt(12)
    d.save(saida_docx)


def processa_pdf(pdf_path, args):
    paginas, total, (ini, fim) = extrai_por_pagina(pdf_path, args.paginas)
    bruto = "\n".join(paginas)
    vazias = sum(1 for p in paginas if len(p.strip()) < 20)
    limpo, contagem = higieniza(bruto, agressivo=args.agressivo, dehifen=args.dehifen)

    saida = args.saida or (os.path.splitext(pdf_path)[0] + "_limpo.txt")
    with open(saida, "w", encoding="utf-8") as fh:
        fh.write(limpo)
    print(f"OK: {os.path.basename(pdf_path)} -> {saida}")
    if args.docx:
        saida_docx = os.path.splitext(saida)[0] + ".docx"
        salva_docx(limpo, saida_docx, fonte=args.fonte)
        print(f"OK: DOCX -> {saida_docx}")

    if args.relatorio:
        removidas = sum(contagem.values())
        reducao = 100 * (len(bruto) - len(limpo)) // max(1, len(bruto))
        print(f"    paginas: {total} (processadas {ini}-{fim}) | "
              f"caracteres: {len(bruto):,} -> {len(limpo):,} (-{reducao}%) | "
              f"linhas de ruido removidas: {removidas}")
        for nome, q in sorted(contagem.items(), key=lambda kv: -kv[1]):
            if q:
                print(f"        {nome:.<26} {q}")
        if vazias:
            print(f"    ATENCAO: {vazias} pagina(s) quase sem texto (possivel PDF "
                  f"escaneado). Rode um OCR antes de analisar.")


def coleta_pdfs(caminho):
    """Aceita um arquivo PDF ou uma pasta (processa todos os .pdf dela)."""
    if os.path.isdir(caminho):
        pdfs = sorted(glob.glob(os.path.join(caminho, "*.pdf")) +
                      glob.glob(os.path.join(caminho, "*.PDF")))
        if not pdfs:
            sys.exit(f"Nenhum PDF encontrado na pasta: {caminho}")
        return pdfs
    if not os.path.exists(caminho):
        sys.exit(f"Arquivo não encontrado: {caminho}")
    return [caminho]


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="higienizador-autos",
        description="Limpa o ruído de PDFs de autos processuais (offline, sem IA).")
    ap.add_argument("pdf", help="PDF dos autos, ou uma pasta com vários PDFs")
    ap.add_argument("--saida", help="arquivo TXT de saída (padrão: <pdf>_limpo.txt; ignorado ao processar pasta)")
    ap.add_argument("--docx", action="store_true", help="também gera um .docx")
    ap.add_argument("--fonte", help="fonte do .docx (padrão: fonte do Word); ex.: 'Palatino Linotype'")
    ap.add_argument("--paginas", help="intervalo de páginas, ex.: 271-349 ou 12")
    ap.add_argument("--agressivo", action="store_true",
                    help="remove também cabeçalhos institucionais repetidos (PODER JUDICIÁRIO/TRIBUNAL...)")
    ap.add_argument("--sem-dehifen", dest="dehifen", action="store_false",
                    help="não juntar palavras quebradas por hífen no fim da linha")
    ap.add_argument("--relatorio", action="store_true", help="mostra o que foi removido, por categoria")
    ap.add_argument("--versao", action="version", version=f"higienizador-autos {__version__}")
    args = ap.parse_args(argv)

    pdfs = coleta_pdfs(args.pdf)
    if len(pdfs) > 1 and args.saida:
        print("Aviso: --saida é ignorado ao processar uma pasta (cada PDF gera seu _limpo.txt).")
        args.saida = None
    for pdf in pdfs:
        processa_pdf(pdf, args)


if __name__ == "__main__":
    sys.exit(main())
