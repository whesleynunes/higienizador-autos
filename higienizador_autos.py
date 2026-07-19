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

O ID do documento (o identificador citado nas petições, seja o código curto no
fim da linha de assinatura — "... - 80243ab" — seja o "Num. 125689553" do
rodapé do PJe) é preservado e mantido uma única vez por documento, como um
marcador "[ID ...]". Use --sem-id para desativar.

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
    python3 higienizador_autos.py autos.pdf --sem-id     # não preservar o ID do documento
    python3 higienizador_autos.py autos.pdf --relatorio
    python3 higienizador_autos.py uma_pasta/            # processa todos os PDFs da pasta

Licença: MIT. Inspirado no projeto Extrator_PDF_Juridico, de Pedro Giudice.
"""
import argparse
import glob
import os
import re
import sys

__version__ = "1.1.1"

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
    # Número de documento/processo do rodapé automatizado — só quando o valor é
    # um número longo e "cru" (o hash de certificação). Assim uma linha
    # "Número do processo: 0801234-56.2024..." escrita no CORPO da peça, com o
    # número CNJ formatado (traços e pontos), é preservada.
    ("numero_documento",
     re.compile(r"^\s*N[úu]mero do (documento|processo)\s*:\s*\d{12,}\s*$", re.IGNORECASE), True),
    # Rodapé "Num. 125689553 - Pág. 2" (PJe TJMA/TSE): o ID (o número após
    # "Num.") é preservado à parte; a linha em si, com a paginação, é descartada.
    # Aceita "Pág.", "Pag." e "Página" (por extenso), mas não "Pagamento" etc.
    ("num_pagina",
     re.compile(r"^\s*Num\.?\s*\d+\s*-\s*P[áa]g(?:\.|ina)", re.IGNORECASE), True),
    # Rodapé "Este documento foi gerado pelo usuário ... em <data>"
    ("documento_gerado",
     re.compile(r"^\s*Este documento foi gerado pelo usu[áa]rio", re.IGNORECASE), True),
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

# ID do documento no rodapé do PJe, citado nas petições futuras. Vem em dois
# formatos, conforme o tribunal:
#   1) fim da linha de assinatura / código curto: "... às 07:53:13 - 80243ab"
#   2) linha "Num. 125689553 - Pág. 2" (TJMA/TSE) — aqui o ID é o "Num.", NÃO o
#      "Número do documento:" (número de certificação), que segue sendo removido.
# O ID é preservado (só o rodapé ao redor é descartado) e mantido uma única vez
# — o mesmo documento repete o ID em cada página.
_ID_RODAPE = re.compile(r"-\s*([0-9a-f]{6,8})\s*$", re.IGNORECASE)
# Só preserva "Num." com 4+ dígitos (o id de documento do PJe é longo); evita
# transformar uma paginação curta ("Num. 5 - Pág. 1") num ID espúrio.
_ID_NUM = re.compile(r"^\s*Num\.?\s*(\d{4,})", re.IGNORECASE)


def extrai_id(nome_regra, linha):
    """Extrai o ID do documento de uma linha de rodapé, conforme a regra que a
    marcou para descarte. Retorna o ID (str) ou None."""
    if nome_regra in ("assinatura_eletronica", "codigo_curto"):
        m = _ID_RODAPE.search(linha)
    elif nome_regra == "num_pagina":
        m = _ID_NUM.search(linha)
    else:
        return None
    return m.group(1) if m else None


def extrai_por_pagina(pdf_path, intervalo=None):
    """Extrai o texto de cada página com pypdf. Retorna (paginas, total, (ini, fim))."""
    try:
        import pypdf
    except ImportError:
        sys.exit("Falta a biblioteca pypdf. Instale com: pip install pypdf")
    try:
        reader = pypdf.PdfReader(pdf_path)
        if reader.is_encrypted:
            # Muitos PDFs de tribunal são cifrados só com senha de dono
            # (leitura livre); a senha vazia costuma destravar.
            try:
                reader.decrypt("")
            except Exception:
                pass
        n = len(reader.pages)
    except Exception as e:  # PDF corrompido, protegido por senha real, etc.
        sys.exit(f"Não foi possível abrir o PDF ({pdf_path}): {e}")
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


def higieniza(texto, *, agressivo=False, dehifen=True, preservar_id=True):
    """Remove o ruído. Retorna (texto_limpo, contagem_por_categoria, ids_preservados)."""
    regras = [(nome, rx) for (nome, rx, padrao) in _REGRAS if padrao or agressivo]
    contagem = {nome: 0 for nome, _ in regras}
    ids_preservados = []
    vistos = set()
    saida = []
    for linha in texto.splitlines():
        bruta = linha.rstrip()
        descartar = False
        for nome, rx in regras:
            if rx.search(bruta):
                contagem[nome] += 1
                descartar = True
                # Antes de jogar o rodapé fora, resgata o ID do documento
                # (citado nas petições) e o mantém uma única vez.
                if preservar_id:
                    doc_id = extrai_id(nome, bruta)
                    if doc_id and doc_id.lower() not in vistos:
                        vistos.add(doc_id.lower())
                        ids_preservados.append(doc_id)
                        saida.append(f"[ID {doc_id}]")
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
    return txt.strip() + "\n", contagem, ids_preservados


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
    limpo, contagem, ids = higieniza(bruto, agressivo=args.agressivo,
                                     dehifen=args.dehifen, preservar_id=args.preservar_id)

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
        ids_txt = f" | ids preservados: {len(ids)}" if args.preservar_id else ""
        print(f"    paginas: {total} (processadas {ini}-{fim}) | "
              f"caracteres: {len(bruto):,} -> {len(limpo):,} (-{reducao}%) | "
              f"linhas de ruido removidas: {removidas}{ids_txt}")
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
    ap.add_argument("--sem-id", dest="preservar_id", action="store_false",
                    help="não preservar o ID do documento (por padrão o ID do rodapé é mantido como [ID ...])")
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
