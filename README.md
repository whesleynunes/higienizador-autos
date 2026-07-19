# Higienizador de Autos Jurídicos

Limpa o "entulho" de PDFs de autos processuais brasileiros e devolve um texto pronto para leitura, pesquisa e extração de conteúdo, em **TXT** ou **DOCX**.

PDFs baixados do PJe, e-SAJ, e-proc, Projudi, STF/STJ e Tribunais de Contas vêm poluídos por ruído sem valor analítico, que atrapalha a leitura, a busca por palavra e a extração de trechos. Este utilitário remove esse ruído de forma configurável, **sem tocar no conteúdo jurídico**.

Roda **100% offline** (Python + [pypdf](https://pypi.org/project/pypdf/)). Não usa IA, LLM nem qualquer API externa. Nada sai da sua máquina, o que é importante para o sigilo dos documentos e para a LGPD.

## O que ele remove

- Carimbos de "Documento assinado eletronicamente por..."
- Marcadores de folha dos autos ("Fls.: 271")
- URLs de validação/autenticidade (ex.: links do `pjekz`)
- Linhas de "Número do documento/processo" do rodapé automatizado (só quando o valor é o número longo de certificação; um número CNJ formatado escrito no corpo da peça é preservado)
- Hashes de certificação e IDs numéricos longos de validação
- Referências a ICP-Brasil, certificado digital e carimbo do tempo
- Chamadas de "Aponte a câmera para o QR Code..."
- Rodapés de escritório do tipo "1 www.dominio.com.br"
- Rodapés de paginação "Num. 125689553 - Pág. 2" e "Este documento foi gerado pelo usuário..."
- No modo `--agressivo`, também os cabeçalhos institucionais repetidos (PODER JUDICIÁRIO / JUSTIÇA... / TRIBUNAL...)

Além disso, junta palavras quebradas por hífen no fim da linha e normaliza as linhas em branco.

## O que ele preserva: o ID do documento

O **ID do documento** é o identificador citado nas petições futuras ("conforme documento de ID nº ..."). Como ele fica embutido no rodapé, o higienizador o resgata antes de descartar o resto e o mantém no texto como um marcador `[ID ...]`, **uma única vez por documento** (o mesmo ID se repete em cada página). Reconhece os dois formatos do PJe:

- código curto no fim da linha de assinatura: `... assinado eletronicamente por FULANO ... às 07:53:13 - 80243ab` → `[ID 80243ab]`
- linha `Num. 125689553 - Pág. 2` (TJMA/TSE) → `[ID 125689553]` (é o **`Num.`**, não o "Número do documento", que é o número de certificação e continua sendo removido)

Use `--sem-id` para desativar e voltar a remover também o ID.

## O que ele NÃO faz

**Não faz OCR.** Se o PDF for imagem escaneada, o `pypdf` não extrai texto e o programa avisa quantas páginas vieram "vazias". Nesse caso, rode um OCR antes (por exemplo, [`ocrmypdf`](https://github.com/ocrmypdf/OCRmyPDF)) e depois passe o PDF pesquisável pelo higienizador.

## Instalação

Requer Python 3.7+.

```bash
git clone https://github.com/whesleynunes/higienizador-autos.git
cd higienizador-autos
pip install -r requirements.txt
```

Ou instale como comando de linha (`higienizador-autos`):

```bash
pip install .
```

## Uso

```bash
# básico: gera autos_limpo.txt ao lado do PDF
python3 higienizador_autos.py autos.pdf

# nome de saída próprio
python3 higienizador_autos.py autos.pdf --saida limpo.txt

# gera também um .docx
python3 higienizador_autos.py autos.pdf --docx

# só um intervalo de páginas
python3 higienizador_autos.py autos.pdf --paginas 271-349

# limpeza mais forte (tira também cabeçalhos institucionais)
python3 higienizador_autos.py autos.pdf --agressivo

# não preservar o ID do documento (remove o rodapé inteiro, como antes)
python3 higienizador_autos.py autos.pdf --sem-id

# mostra o relatório do que foi removido
python3 higienizador_autos.py autos.pdf --relatorio

# processa todos os PDFs de uma pasta de uma vez
python3 higienizador_autos.py minha_pasta/
```

## Opções

| Opção | Efeito |
|---|---|
| `--saida ARQUIVO` | Define o TXT de saída (padrão: `<pdf>_limpo.txt`). |
| `--docx` | Gera também um `.docx`. |
| `--fonte NOME` | Fonte do `.docx` (padrão: fonte do Word). Ex.: `--fonte "Palatino Linotype"`. |
| `--paginas A-B` | Processa só o intervalo (ex.: `271-349`) ou uma página (`12`). |
| `--agressivo` | Remove também cabeçalhos institucionais repetidos. |
| `--sem-dehifen` | Não junta palavras quebradas por hífen. |
| `--sem-id` | Não preserva o ID do documento (por padrão o ID do rodapé é mantido como `[ID ...]`). |
| `--relatorio` | Mostra a contagem do ruído removido, por categoria. |
| `--versao` | Mostra a versão. |

## Exemplo de relatório

```
OK: processo.pdf -> processo_limpo.txt
    paginas: 393 (processadas 1-393) | caracteres: 648,964 -> 557,875 (-14%) | linhas de ruido removidas: 1368
        folhas.................... 526
        assinatura_eletronica..... 525
        numero_documento.......... 151
        url_validacao............. 101
        qr_code................... 29
        cabecalho_dominio......... 29
```

## Sistemas cobertos

Os padrões de ruído foram desenhados a partir de documentos do **PJe (CNJ)**, **e-SAJ**, **e-proc**, **Projudi**, **STF/STJ** e **Tribunais de Contas**. Como a limpeza é baseada em padrões genéricos de certificação e paginação, funciona bem na maioria dos PDFs processuais brasileiros com texto nativo.

## Limitações e ressalvas

- A limpeza é por padrões (regex). Pode, em casos raros, remover uma linha legítima ou deixar passar algum ruído incomum. Confira o resultado antes de usos críticos.
- Não faz OCR (veja acima).
- O objetivo é produzir um texto de trabalho para leitura e pesquisa, não substituir o documento oficial dos autos.

## Originalidade e créditos

Este é um projeto **original e independente**. Todo o código foi escrito do zero em Python, sem reaproveitamento de código de terceiros: os padrões de limpeza (expressões regulares) foram desenvolvidos a partir da observação direta do ruído em documentos reais do PJe e de outros sistemas, e a arquitetura (utilitário de linha de comando baseado em `pypdf`, com processamento em lote) é própria.

O reconhecimento a seguir é uma cortesia, não uma dependência. A ideia de higienizar PDFs processuais foi **inspirada no propósito** do projeto [Extrator_PDF_Juridico](https://github.com/PedroGiudice/Extrator_PDF_Juridico), de Pedro Giudice, que resolve problema semelhante em uma versão web (JavaScript, no navegador). São implementações distintas, em linguagens e arquiteturas diferentes: nenhum trecho de código foi copiado daquele projeto.

## Contribuindo

Sugestões de novos padrões de ruído (de outros sistemas ou tribunais) são bem-vindas. Abra uma *issue* com um trecho de exemplo (sem dados sigilosos) ou envie um *pull request*.

## Histórico de versões

**v1.1.1**
- Reconhece "Página" por extenso (além de "Pág." e "Pag.") no rodapé `Num. ... - Pág.`, sem confundir com "Pagamento".
- Preserva o ID `Num.` só quando tem 4+ dígitos (evita `[ID ...]` espúrio a partir da paginação).
- Abre PDF cifrado só com senha de dono (leitura livre) e trata PDF protegido/corrompido com mensagem limpa, sem *traceback*.
- A remoção de "Número do documento/processo:" passa a valer só para o número longo de certificação; um número CNJ formatado escrito no corpo da peça é preservado.

**v1.1.0**
- Passa a preservar o **ID do documento** citado nas petições (marcador `[ID ...]`), nos dois formatos do PJe. Nova opção `--sem-id`.

**v1.0.0**
- Versão inicial.

## Licença

[MIT](LICENSE).
