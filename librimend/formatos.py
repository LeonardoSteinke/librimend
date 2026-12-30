"""Converte outros formatos para EPUB com o ebook-convert do Calibre, se estiver instalado."""
import os, re, shutil, subprocess, tempfile

from .revisao import Falha

# PDF fica de fora: a conversão quebra linhas e embaralha o texto.
OUTROS = ('mobi', 'azw', 'azw3', 'prc', 'fb2', 'docx', 'odt', 'rtf', 'lit', 'pdb')
TEMPO = 600
# Onde começa um capítulo. O padrão do Calibre só conhece títulos em inglês.
CAPITULO = (r"//*[((name()='h1' or name()='h2' or name()='h3') and re:test(., '^\s*(cap[ií]tulo|parte|livro|pr[óo]logo|ep[íi]logo|pref[áa]cio|introdu[çc][ãa]o|"
            r"posf[áa]cio|ap[êe]ndice|\d+|[ivxlc]+)\b', 'i')) or @class='chapter' or "
            r"(name()='p' and re:test(., '^\s*cap[ií]tulo\s+\w+\s*$', 'i'))]")


def extensao(nome): return os.path.splitext(nome)[1].lower().lstrip('.') or 'epub'


def conversor(): return shutil.which('ebook-convert')


def aceitos(): return ('epub', *OUTROS) if conversor() else ('epub',)


def confere(nome):
    """Devolve a extensão, ou explica por que o formato não serve."""
    e = extensao(nome)
    if e in aceitos(): return e
    if e == 'pdf': raise Falha('PDF não serve: a conversão estraga o texto. Procure o livro em EPUB')
    if e in OUTROS: raise Falha(f'para abrir .{e} é preciso instalar o Calibre (veja "Outros formatos" no README)')
    raise Falha(f'não sei abrir .{e[:10]}')


def converte(origem, destino):
    """A extensão de `origem` diz o formato de entrada; `destino` termina em .epub."""
    exe = conversor()
    if not exe: raise Falha('o Calibre não está instalado')
    with tempfile.TemporaryDirectory(prefix='librimend-') as d:
        amb = {k: v for k, v in os.environ.items() if not k.startswith('LIBRIMEND_')}
        amb.update(HOME=d, CALIBRE_CONFIG_DIRECTORY=d + '/config', CALIBRE_TEMP_DIR=d, QT_QPA_PLATFORM='offscreen')
        try:
            r = subprocess.run([exe, os.path.abspath(origem), d + '/livro.epub', '--no-default-epub-cover', '--chapter', CAPITULO],
                               env=amb, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace', timeout=TEMPO)
        except subprocess.TimeoutExpired: raise Falha('a conversão demorou demais') from None
        if re.search(r'\bDRM', r.stdout + r.stderr) and r.returncode: raise Falha('o livro tem DRM')
        if r.returncode or not os.path.exists(d + '/livro.epub'): raise Falha('não consegui converter o arquivo para EPUB; ele pode estar com defeito')
        shutil.copyfile(d + '/livro.epub', destino)
