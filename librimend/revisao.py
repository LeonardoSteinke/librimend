"""Revisão de um livro: a IA sugere, este módulo confere.

A IA nunca grava nada: devolve decisões em JSON, e cada uma só vale se passar nas regras daqui.
Unir ou separar palavras, por exemplo, não pode mudar nenhuma letra. Se a conferência final
falhar, a função levanta Falha e nenhum arquivo revisado é entregue.
"""
import collections, concurrent.futures, html, json, logging, os, posixpath, re, shutil
import subprocess, tempfile, urllib.parse, xml.dom.minidom, zipfile

from . import epub as R

LOTE, MAX_CASOS, PARALELO = 60, 900, 2
MAX_PERGUNTAS = 10
DICIONARIOS = ('/usr/share/dict/brazilian', '/usr/share/dict/portuguese')
CATEGORIAS = ('Aventura', 'Biografia', 'Clássico', 'Conto', 'Fantasia', 'Ficção científica', 'História', 'Infantojuvenil',
              'Jovem adulto', 'Mistério', 'Não ficção', 'Poesia', 'Policial', 'Romance', 'Suspense', 'Terror')
log = logging.getLogger('librimend')

W = re.compile(r'[A-Za-zÀ-ÿ]+')
ENCL = r'(?:se|lhes?|me|nos|te|l[oa]s?|n[oa]s?)'
CURTAS = set('a e o é à ó ah oh eu tu me te se de da do as os ao em um no na lo la às só si ou má vi ir ia lá cá já aí '
             'há sr pé fé nó pó né ei ai vá li dá dê vê lê oi ré rã pá dó'.split())


class Falha(Exception):
    """Conferência que não passou: o livro não é alterado."""


def obj(**p):
    return {'type': 'object', 'additionalProperties': False, 'required': list(p), 'properties': p}


STR, INT, BOOL = {'type': 'string'}, {'type': 'integer'}, {'type': 'boolean'}
LISTA = lambda x: {'type': 'array', 'items': x}


# ---------- livro ----------
def normaliza(entrada, saida):
    """Entidades como letras e etiquetas fechadas, para o texto poder ser editado por posição."""
    z, _, ordem, _ = R.abrir(entrada)
    novo = {}
    for f in ordem:
        s = z.read(f).decode('utf-8')
        s = re.sub(r'&(?!(?:amp|lt|gt|#38|#60|#62);)#?\w+;', lambda m: html.unescape(m[0]), s)
        novo[f] = re.sub(r'<(meta|link|br|hr|img)\b([^>]*[^/>])?>', r'<\1\2/>', s)
    grava(z, novo, saida)


def grava(z, novo, saida):
    with zipfile.ZipFile(saida, 'w') as w:
        w.writestr('mimetype', 'application/epub+zip', zipfile.ZIP_STORED)
        for i in z.infolist():
            if i.filename != 'mimetype':
                w.writestr(i.filename, novo[i.filename].encode() if i.filename in novo else z.read(i), zipfile.ZIP_DEFLATED)


def _dc(opf, tag):
    return [html.unescape(re.sub('<[^>]+>', '', x)).strip() for x in re.findall(rf'(?s)<dc:{tag}\b[^>]*>(.*?)</dc:{tag}>', opf)]


def le_meta(caminho):
    opf = R.abrir(caminho)[1]; um = lambda t: (_dc(opf, t) or [''])[0]
    m = {k: ''.join(re.findall(rf'<meta(?=[^>]*name="calibre:{n}")[^>]*content="([^"]*)"', opf)[:1]) for k, n in (('serie', 'series'), ('numero', 'series_index'))}
    try: numero = float(m['numero'] or 1)
    except ValueError: numero = 1
    return {'titulo': um('title'), 'autor': ' & '.join(_dc(opf, 'creator')), 'serie': html.unescape(m['serie']), 'numero': numero,
            'editora': um('publisher'), 'sinopse': um('description'), 'tags': _dc(opf, 'subject')}


def grava_meta(entrada, saida, meta):
    """Escreve no EPUB só os campos presentes em meta."""
    z, opf, _, _ = R.abrir(entrada)
    raiz = re.search(r'full-path="([^"]+)"', z.read('META-INF/container.xml').decode())[1]
    e = lambda v: html.escape(str(v), quote=True)
    def poe(opf, tag, valores):
        pad = rf'(?s)<dc:{tag}\b[^>]*?(?:/>|>.*?</dc:{tag}>)\s*'
        for i in re.findall(r'\bid="([^"]+)"', ''.join(m[0] for m in re.finditer(pad, opf))):   # detalhes presos ao campo antigo
            opf = re.sub(rf'(?s)<meta(?=[^>]*refines="#{re.escape(i)}")[^>]*?(?:/>|>.*?</meta>)\s*', '', opf)
        opf = re.sub(pad, '', opf)
        return insere(opf, ''.join(f'<dc:{tag}>{e(v)}</dc:{tag}>' for v in valores if v))
    def insere(opf, x): return re.sub(r'</(\w+:)?metadata>', lambda m: x + m[0], opf, count=1)
    for campo, tag in (('titulo', 'title'), ('editora', 'publisher'), ('sinopse', 'description')):
        if campo in meta: opf = poe(opf, tag, [meta[campo]])
    if 'autor' in meta: opf = poe(opf, 'creator', meta['autor'].split(' & '))
    if 'tags' in meta: opf = poe(opf, 'subject', meta['tags'])
    if 'serie' in meta:
        opf = re.sub(r'<meta(?=[^>]*name="calibre:series(?:_index)?")[^>]*/>\s*', '', opf)
        if meta['serie']: opf = insere(opf, f'<meta name="calibre:series" content="{e(meta["serie"])}"/><meta name="calibre:series_index" content="{meta.get("numero") or 1:g}"/>')
    if 'isbn' in meta: opf = insere(re.sub(r'<dc:identifier>urn:isbn:[^<]*</dc:identifier>', '', opf), f'<dc:identifier>urn:isbn:{e(meta["isbn"])}</dc:identifier>')
    if not _dc(opf, 'language'): opf = poe(opf, 'language', ['pt-BR'])
    xml.dom.minidom.parseString(opf.encode())
    grava(z, {raiz: opf}, saida)


def vocabulario(livros=(), dicionario=None):
    """Palavras conhecidas: um dicionário do sistema mais os livros já revisados."""
    v = collections.Counter()
    for d in [dicionario] if dicionario else DICIONARIOS:
        if os.path.exists(d):
            with open(d, encoding='utf-8', errors='replace') as f:
                v.update({p.strip().lower(): 3 for p in f if p.strip()})
            break
    for p in livros:
        try:
            for _, _, t in R.blocos(*R.abrir(p)[0:3:2]): v.update(w.lower() for w in W.findall(t))
        except Exception as e:
            log.warning('vocabulário: um livro foi ignorado (%s)', type(e).__name__)
    return v


class Palavras:
    def __init__(self, base, proprio): self.b, self.p = base, proprio
    def vale(self, w):                              # palavra que existe sozinha
        w = w.lower()
        return w in CURTAS if len(w) <= 2 else self.b[w] >= 3 or self.p[w] >= 6
    def existe(self, w):
        w = w.lower()
        return w in CURTAS if len(w) <= 2 else self.b[w] >= 1 or self.p[w] >= 2


def certos(textos, pal):
    """Erros sem ambiguidade, que não precisam da IA: 'virou -se' e letra solta como em 'n um'."""
    out = {}
    for n, t in enumerate(textos):
        l = [(m[0], m[1] + '-' + m[2]) for m in re.finditer(r'\b(\w{2,}) -(' + ENCL + r')\b(?!-)', t)]
        l += [(m[0], m[1] + '-' + m[2]) for m in re.finditer(r'\b(\w{2,}) - (lhes?)\b(?!-)', t)]
        ws = list(W.finditer(t)); usado = -1
        for a, b in zip(ws, ws[1:]):
            if t[a.end():b.start()] != ' ' or b[0][0].isupper() or a.start() <= usado: continue
            if t[max(0, a.start() - 1):a.start()] in ("'", '’', '-') or t[b.end():b.end() + 1] in ("'", '’', '-', '.'): continue
            so = lambda x: re.fullmatch('[bcdfghjklmnpqrstvwxz]', x[0])
            if (so(a) or so(b) and not pal.vale(a[0])) and pal.vale(a[0] + b[0]):   # "o som de z" não vira "dez"
                l.append((a[0] + ' ' + b[0], a[0] + b[0])); usado = b.start()
        if l: out[n] = l
    return out


def suspeitos(textos, pal):
    """[(parágrafo, início, fim)] dos trechos que podem ter erro de digitalização."""
    out = []
    for n, t in enumerate(textos):
        ws = list(W.finditer(t)); marc = []
        for a, b in zip(ws, ws[1:]):
            vao = t[a.end():b.start()]
            if vao == ' ' and b[0][0].islower() and not (pal.vale(a[0]) and pal.vale(b[0])) and pal.existe(a[0] + b[0]):
                marc.append((a.start(), b.end()))
            elif vao in ('- ', ' -', ' - ', '– ', ' – ') and b[0][0].islower() and (
                    vao != ' - ' or re.fullmatch(ENCL, b[0]) or not t.startswith(('-', '—', '–'))):
                marc.append((a.start(), b.end()))
        for m in ws:
            w = m[0].lower()
            if t[m.start() - 1:m.start()] in ('-', '’', "'") or t[m.end():m.end() + 1] in ('-', '’', "'"): continue
            if len(w) < 4 or pal.b[w] or pal.p[w] > 2: continue
            if re.search(r'[áêíô]l[oa]s?$', w) or re.search(r'(?:ndo|ou|eu|iu|am)' + ENCL + '$', w) or (
                    m[0].islower() and any(pal.vale(w[:k]) and pal.vale(w[k:]) for k in range(1, len(w)))):
                marc.append((m.start(), m.end()))
        for a, b in marc:
            if out and out[-1][0] == n and a <= out[-1][2] + 40: out[-1] = (n, out[-1][1], max(b, out[-1][2]))
            else: out.append((n, a, b))
    return out


def troca_valida(de, para, pal):
    """Só muda espaço ou hífen, sem alterar letra, e o resultado precisa ser melhor que o original."""
    if de == para or not de.strip() or re.sub(r'[\s–-]', '', de) != re.sub(r'[\s–-]', '', para): return False
    if para.count('-') < de.count('-') and len(para.split()) >= len(re.sub(r'\s-\s', ' ', de).split()): return False   # hífen não vira espaço
    if re.search(r'(?<!\w)-|-(?!\w)', para): return False
    if '–' in para or '  ' in para or re.search(r'\s-|-\s', para): return False
    a, b = W.findall(de), W.findall(para)
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]: i += 1
    j = 0
    while j < min(len(a), len(b)) - i and a[-1 - j] == b[-1 - j]: j += 1
    va, vb = a[i:len(a) - j], b[i:len(b) - j]       # palavras que de fato mudaram
    if not va and not vb:                           # "disse - se" -> "disse-se": mesmas palavras, outro separador
        return bool(re.search(r'\s[-–]|[-–]\s', de)) or bool(re.search(r'\w-' + ENCL + r'\b', para))
    if not all(pal.existe(w) for w in vb if not re.fullmatch(r'\w+[áêíô]', w)): return False
    for w in re.findall(r'(\w+[áêíô])-l[oa]s?\b', para):           # derrubá-lo pede o verbo derrubar; pê-lo não tem verbo
        if w + '-l' not in de and not re.search(re.escape(w) + r'\s*-\s*l', de) and not pal.existe(w[:-1] + 'aeio'['áêíô'.index(w[-1])] + 'r'): return False
    return not all(pal.vale(w) for w in va)


def aplica_trocas(caminho, saida, trocas, unir):
    """trocas: {parágrafo: [(de, para)]}; unir: parágrafos que continuam o anterior."""
    z, _, ordem, _ = R.abrir(caminho)
    n, novo, feitas, perdidas = -1, {}, 0, 0
    for f in ordem:
        s = z.read(f).decode('utf-8'); out, u, ant = [], 0, None
        for m in R.BLOCO.finditer(s):
            vazio = not R.limpo(m[3])
            c = m[3]
            if not vazio:
                n += 1
                for de, para in trocas.get(n, ()):
                    partes = re.split(r'(<[^>]+>)', c)
                    pad = re.compile(r'(?<!\w)' + r'\s+'.join(re.escape(html.escape(x, quote=False)) for x in de.split()) + r'(?!\w)')
                    ks = [k for k in range(0, len(partes), 2) if pad.search(partes[k])]
                    if ks:
                        partes[ks[0]] = pad.sub(lambda _: html.escape(para, quote=False), partes[ks[0]], count=1); feitas += 1
                    else: perdidas += 1
                    c = ''.join(partes)
            if not vazio and n in unir and ant is not None and not s[u:m.start()].strip():
                a = R.limpo(out[ant]); sep = '' if re.search(r'\w-$', a) else ' '
                out[ant] = out[ant].rstrip() + sep + c.lstrip(); u = m.end(); continue
            out += [s[u:m.start()], m[1], c, m[4]]
            ant, u = (len(out) - 2 if not vazio and m[2] == 'p' else None), m.end()
        novo[f] = ''.join(out) + s[u:]
    grava(z, novo, saida)
    return feitas, perdidas


# ---------- decisões ----------
def janela(t, a, b):
    """Trecho em volta da falha, sem cortar palavra na borda."""
    i = t.rfind(' ', 0, max(0, a - 45)) + 1; f = t.find(' ', b + 45)
    return t[i:f if f > 0 else len(t)]


def decide_palavras(textos, pal, ia):
    casos = suspeitos(textos, pal)
    cortes = [n for n in range(1, len(textos)) if len(textos[n - 1]) > 45 and re.match('[a-zà-ú]', textos[n])
              and re.search(r'[\w,–—-]$', textos[n - 1])]
    r = {'casos': len(casos), 'trocas': {}, 'unir': set(), 'recusadas': [], 'sem_resposta': 0,
         'cortes': len(cortes), 'excesso': max(0, len(casos) - MAX_CASOS)}
    if not ia: return r
    casos = casos[:MAX_CASOS]
    esq = obj(correcoes=LISTA(obj(id=INT, de=STR, para=STR)))
    def lote(ini):
        trechos = {k: janela(textos[n], a, b) for k, (n, a, b) in enumerate(casos[ini:ini + LOTE], ini)}
        p = ('Cada linha é um trecho com uma possível falha. Corrija SOMENTE palavra partida por espaço ou hífen de quebra '
             'de linha ("joga va" → "jogava"), palavras coladas ("eviu" → "e viu") e hífen perdido de pronome '
             '("derrubálo" → "derrubá-lo", "disse - me" → "disse-me") ou de palavra composta. Nenhuma letra pode mudar: só espaço e hífen. '
             'Não mude pontuação, estilo, gramática, ortografia antiga (pêlo, estrêla), nomes próprios nem línguas inventadas. '
             'Muitos trechos estão corretos: esses não aparecem na resposta. "de" copia as palavras inteiras do trecho, '
             'exatamente, incluindo TODOS os pedaços da palavra. Se um hífen entre espaços separa orações, não mexa.\nDADOS\n')
        return trechos, ia(p + '\n'.join(f'{k}. {t}' for k, t in trechos.items()), esq)['correcoes']
    with concurrent.futures.ThreadPoolExecutor(PARALELO) as ex:
        fut = [ex.submit(lote, i) for i in range(0, len(casos), LOTE)]
        for x in fut:
            try: trechos, cs = x.result()
            except Exception as e:
                log.warning('a IA falhou em um lote: %s', str(e)[-200:]); r['sem_resposta'] += 1; continue
            for c in cs:
                t = trechos.get(c['id'])
                if t is None: continue
                if c['de'] in t and troca_valida(c['de'], c['para'], pal):
                    r['trocas'].setdefault(casos[c['id']][0], []).append((c['de'], c['para']))
                elif c['de'] != c['para'] and c['de'] in t and re.sub('á|—', lambda m: {'á': 'à', '—': '-'}[m[0]], c['de']) != re.sub('á|—', lambda m: {'á': 'à', '—': '-'}[m[0]], c['para']):
                    r['recusadas'].append((c['de'], c['para'], t))
        if fut and r['sem_resposta'] == len(fut): raise RuntimeError('a IA não respondeu')
    if cortes:
        p = ('Cada linha mostra o fim de um parágrafo ⏎ e o começo do seguinte. Diga em quais a frase foi cortada ao meio pela '
             'digitalização e deve voltar a ser um parágrafo só. Verso, poema, lista, carta e legenda ficam separados. Na dúvida, não una.\nDADOS\n')
        for i in range(0, min(len(cortes), 300), 100):
            ids = ia(p + '\n'.join(f'{n}. {textos[n-1][-90:]} ⏎ {textos[n][:90]}' for n in cortes[i:i + 100]), obj(unir=LISTA(INT)))['unir']
            r['unir'] |= set(ids) & set(cortes[i:i + 100])
    return r


def decide_estrutura(caminho, meta, ia, series=(), tags=CATEGORIAS):
    """Falas, propaganda, nomes de capítulo e dados do livro."""
    z, opf, ordem, _ = R.abrir(caminho)
    pag = {f: [t for _, _, t in R.blocos(z, [f])] for f in ordem}
    T = [t for f in ordem for t in pag[f]]
    asp = [t for t in T if re.match(r'[“"]', t)]
    curtas = {f: b for f, b in pag.items() if b and len(b) < 25 and sum(map(len, b)) < 2500}
    cand = [f for f, b in curtas.items() if any(re.search(r'www|https?:|\.(?:com|org|net|love|info)\b|equipe|grupo|tradu[zç]\S* (?:por|de) fãs|telegram|facebook', t, re.I) for t in b)]
    r = {'aspas': False, 'site': [], 'meta': {}, 'coletanea': False, 'perguntas': [], 'n_aspas': len(asp)}
    if not ia: return r
    frente = '\n'.join(T[:60])[:5000]
    p = ('Analise o livro e responda.\n'
         'aspas_sao_falas: os parágrafos de AMOSTRA que começam com aspas são, na maioria, falas de personagens? (falso se forem citações, cartas ou pensamentos, ou se não houver amostra)\n'
         'paginas_de_site: números das PÁGINAS que são só propaganda ou aviso do site/grupo que distribuiu o arquivo. Folha de rosto, créditos, copyright, ficha, dedicatória, tradutor e página do autor NÃO são.\n'
         'coletanea: o arquivo reúne vários livros que foram publicados em volumes separados?\n'
         'titulo, autor: limpos, sem nome de site, formato "Nome Sobrenome". serie e numero: só se tiver certeza; use o nome de SERIES_EXISTENTES quando for a mesma. '
         'editora e isbn: copie do texto do livro ou deixe vazio. categorias: escolha só entre CATEGORIAS. '
         'sinopse: 2 ou 3 frases em português, sem revelar o final, só se você conhece o livro com certeza; senão vazio. Campo desconhecido fica vazio e numero 0.\nDADOS\n'
         + f'METADADOS ATUAIS: {json.dumps(meta, ensure_ascii=False)}\nSERIES_EXISTENTES: {list(series)}\nCATEGORIAS: {list(tags)}\n'
         + 'INICIO DO LIVRO:\n' + frente + '\nAMOSTRA:\n' + '\n'.join(t[:160] for t in asp[::max(1, len(asp) // 30)][:30])
         + '\nPAGINAS:\n' + '\n'.join(f'[{k}] ' + ' / '.join(pag[f])[:900] for k, f in enumerate(cand)))
    d = ia(p, obj(aspas_sao_falas=BOOL, paginas_de_site=LISTA(INT), coletanea=BOOL, titulo=STR, autor=STR, serie=STR,
                     numero={'type': 'number'}, editora=STR, isbn=STR, categorias=LISTA(STR), sinopse=STR))
    r['aspas'] = d['aspas_sao_falas'] and len(asp) >= 10; r['coletanea'] = d['coletanea']
    for k in d['paginas_de_site']:
        if 0 <= k < len(cand):
            t = ' '.join(pag[cand[k]])
            if R.DIREITOS.search(t): r['perguntas'].append({'tipo': 'site', 'valor': cand[k], 'trecho': t[:350]})
            else: r['site'].append(cand[k])
    r['meta'] = valida_meta(d, meta, ' '.join(T[:200] + T[-60:]), series, tags, r['perguntas'])
    return r


def chave(s): return re.sub(r'\W', '', s).lower()


def valida_meta(d, meta, texto, series, tags, perguntas):
    """Aceita só o que o próprio livro, o arquivo ou a biblioteca confirmam."""
    m, fonte = {}, chave(texto + meta['titulo'] + meta['autor'] + (meta['serie'] or ''))
    conf = lambda s: bool(s.strip()) and all(chave(w) in fonte for w in re.findall(r'\w{3,}', s))
    for campo in ('titulo', 'autor'):
        v = d[campo].strip()
        if v and v != meta[campo]:
            if conf(v): m[campo] = v
            else: perguntas.append({'tipo': campo, 'valor': v, 'atual': meta[campo]})
    s = d['serie'].strip()
    if s and d['numero'] > 0 and (s != meta['serie'] or d['numero'] != meta['numero']):
        if s in series or conf(s): m['serie'], m['numero'] = s, d['numero']
        else: perguntas.append({'tipo': 'serie', 'valor': f'{s} {d["numero"]:g}', 'atual': meta['serie']})
    e = d['editora'].strip()
    if e and chave(e) in chave(texto) and not R.SITE_EDITORA.search(e): m['editora'] = e
    elif R.SITE_EDITORA.search(meta['editora'] or ''): m['editora'] = ''
    i = re.sub(r'\D', '', d['isbn'])
    if len(i) == 13 and i in re.sub(r'\D', '', texto) and sum(int(x) * (1, 3)[k % 2] for k, x in enumerate(i)) % 10 == 0: m['isbn'] = i
    t = [x for x in d['categorias'] if x in tags][:3]
    if t: m['tags'] = t
    if d['sinopse'].strip() and (len(meta['sinopse'] or '') < 40 or R.SITE_EDITORA.search(meta['sinopse'])): m['sinopse'] = d['sinopse'].strip()[:900]
    return {k: v for k, v in m.items() if v != meta.get(k)}


# ---------- conferências ----------
def indice(caminho):
    z, _, _, itens = R.abrir(caminho)
    alvos = [i[0] for i in itens.values() if 'nav' in i[1].split()] + [i[0] for i in itens.values() if i[0].endswith('.ncx')]
    if not alvos: return 0, 0
    s = z.read(alvos[0]).decode('utf-8', 'replace')
    if alvos[0].endswith('.ncx'):
        prof = n = mx = 0
        for x in re.findall(r'<(/?)navPoint\b', s):
            prof += -1 if x else 1; n += not x; mx = max(mx, prof)
        return n, mx
    m = re.search(r'(?s)<nav[^>]*toc.*?</nav>', s); s = m[0] if m else ''
    prof = mx = 0
    for x in re.findall(r'<(/?)ol\b', s):
        prof += -1 if x else 1; mx = max(mx, prof)
    return s.count('<li'), mx


def confere(antes, depois, site):
    """Nenhuma letra pode sumir fora das páginas removidas de propósito."""
    za, _, oa, _ = R.abrir(antes); zd, _, od, itens = R.abrir(depois)
    norm = lambda ts: R.letras(ts).replace('à', 'á')
    def pagina(z, f): return [t for _, _, t in R.blocos(z, [f])]
    sumario = lambda b: bool(b) and len(b) < 400 and bool(R.PAG_SUMARIO.match(b[0]))
    A = []
    for f in oa:
        b = pagina(za, f)
        if sumario(b) or f in site: continue
        A += [t for t in b if not R.BLOCO_SITE.match(t)]
    D = [t for f in od for b in [pagina(zd, f)] if not sumario(b) for t in b if not R.BLOCO_SITE.match(t)]
    x, y = norm(A), norm(D)
    if x != y:
        k = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
        raise Falha(f'o texto mudou além do permitido ({len(x)} → {len(y)} letras, perto de "{x[max(0, k - 20):k + 20]}")')
    nomes = set(zd.namelist()); ids = {}
    for f in od:
        s = zd.read(f)
        try: xml.dom.minidom.parseString(re.sub(rb'&(?!amp;|lt;|gt;|quot;|apos;|#)\w+;', b' ', s))
        except Exception: raise Falha(f'página inválida: {f}')
        ids[f] = set(re.findall(r'\bid="([^"]+)"', s.decode('utf-8')))
    for f in od + [i[0] for i in itens.values() if i[0].endswith('.ncx') or 'nav' in i[1].split()]:
        for h in re.findall(r'(?:href|src)="([^":]+)"', zd.read(f).decode('utf-8', 'replace')):
            a, _, frag = h.partition('#')
            alvo = posixpath.normpath(posixpath.join(posixpath.dirname(f), urllib.parse.unquote(a))) if a else f
            if alvo not in nomes and alvo in za.namelist(): raise Falha(f'link quebrado para {alvo}')
            if f.endswith('.ncx') and (alvo not in nomes or frag and frag not in ids.get(alvo, ())): raise Falha('índice aponta para lugar inexistente')


def avisos(caminho, caps):
    """Problemas que pedem leitura."""
    z, _, ordem, _ = R.abrir(caminho); out = []
    pags = {f: {t for _, _, t in R.blocos(z, [f]) if len(t) > 60} for f in ordem}
    gr = [(f, p) for f, p in pags.items() if len(p) >= 8]
    for i, (_, p) in enumerate(gr):
        for _, q in gr[i + 1:]:
            if len(p & q) > .5 * min(len(p), len(q)): out.append('há capítulo repetido: um trecho grande aparece duas vezes')
    ns = [int(m[1]) for c in caps for m in [re.match(r'Capítulo (\d+)', c)] if m]
    if ns and ns == sorted(set(ns)):
        falta = sorted(set(range(ns[0], ns[-1] + 1)) - set(ns))
        if falta: out.append('faltam capítulos no índice: ' + ', '.join(map(str, falta[:10])))
    T = [t for _, _, t in R.blocos(z, ordem)]
    sp = sum(t.count('“') != t.count('”') for t in T)
    if sp > 5: out.append(f'{sp} parágrafos com aspas sem par')
    if len(T) < 200 or max(map(len, T)) > 15000: out.append('parágrafos fora do normal; pode ter vindo de PDF')
    return list(dict.fromkeys(out))


# ---------- revisão ----------
def revisa(entrada, saida, meta, base, ia=None, series=(), tags=CATEGORIAS):
    """Gera a versão revisada e devolve o relatório. Levanta Falha se algo não conferir."""
    rel = {'feito': [], 'avisos': [], 'meta': {}, 'ia': bool(ia)}
    with tempfile.TemporaryDirectory(prefix='livros-') as d:
        n0, n1, n2 = d + '/0.epub', d + '/1.epub', d + '/2.epub'
        try: normaliza(entrada, n0)
        except Exception as e: raise Falha(f'não consegui abrir o arquivo ({type(e).__name__})')
        textos = [t for _, _, t in R.blocos(*R.abrir(n0)[0:3:2])]
        if not textos: raise Falha('o texto não está dividido em parágrafos ou é só imagem; precisa ser reconstruído')
        pal = Palavras(base, collections.Counter(w.lower() for t in textos for w in W.findall(t)))
        fac, _ = aplica_trocas(n0, d + '/c.epub', certos(textos, pal), set())
        textos = [t for _, _, t in R.blocos(*R.abrir(d + '/c.epub')[0:3:2])]
        try: est, dec = decide_estrutura(n0, meta, ia, series, tags), decide_palavras(textos, pal, ia)
        except (RuntimeError, subprocess.TimeoutExpired, OSError, ValueError, KeyError) as e:
            log.warning('IA indisponível: %s', str(e)[-300:]); rel['ia'] = False
            est, dec = decide_estrutura(n0, meta, None), decide_palavras(textos, pal, None)
        rel['meta'] = est['meta']; rel['decisoes'] = dec
        feitas, perdidas = aplica_trocas(d + '/c.epub', n1, dec['trocas'], dec['unir']); feitas += fac
        if rel['ia'] and sum(map(len, dec['trocas'].values())) >= 5:      # livro com muita falha: segunda passada no que sobrou
            try:
                d2 = decide_palavras([t for _, _, t in R.blocos(*R.abrir(n1)[0:3:2])], pal, ia)
                f2, _ = aplica_trocas(n1, d + '/n1b.epub', d2['trocas'], set()); os.replace(d + '/n1b.epub', n1); feitas += f2
                vistas = {(a, b) for a, b, _ in dec['recusadas']}
                dec['recusadas'] += [x for x in d2['recusadas'] if x[:2] not in vistas]
                rel['segunda'] = [x for l in d2['trocas'].values() for x in l]
            except (RuntimeError, subprocess.TimeoutExpired, OSError, ValueError, KeyError) as e: log.warning('segunda passada: %s', str(e)[-200:])
        if feitas: rel['feito'].append(f'{feitas} palavras partidas ou coladas corrigidas')
        if dec['unir']: rel['feito'].append(f'{len(dec["unir"])} parágrafos cortados unidos')
        cola = sum(bool(re.search(r'^—[^\s—]|[.!?…,]—|\w— ', t)) for t in textos)
        c = R.corrigir(n1, n2, aspas=est['aspas'], colados=cola > 3, enclise=False)
        if c['falas convertidas']: rel['feito'].append(f'{c["falas convertidas"]} falas de aspas para travessão')
        ac = sum(len(re.findall(r'(?<=\s)á(?=\s)', t)) for t in textos)
        if ac: rel['feito'].append(f'{ac} acentos "á" corrigidos para "à"')
        itens, prof = indice(n2); caps = []
        if itens and prof <= 1:
            try:
                p, caps = R.padronizar(n2, saida, paginas_site=est['site'])
            except Exception as e:
                raise Falha(f'não consegui refazer o sumário ({type(e).__name__})')
            if itens > 5 and len(caps) < itens / 2: raise Falha(f'o sumário perderia capítulos ({itens} → {len(caps)})')
            rel['feito'].append(f'sumário refeito ({len(caps)} itens)')
            k = p['páginas de site removidas'] + p['avisos de site removidos']
            if k: rel['feito'].append(f'{k} páginas ou avisos de site removidos')
            site = est['site']
        else:
            shutil.copy(n2, saida); site = []
            rel['avisos'].append('o índice tem níveis e foi mantido' if itens else 'o livro não tem índice de capítulos')
            if est['site']: rel['avisos'].append(f'{len(est["site"])} páginas de site não removidas')
        confere(n0, saida, site)
    if est['coletanea']: rel['avisos'].append('parece reunir vários livros; posso precisar dividir')
    if not rel['ia']: rel['avisos'].append(f'sem IA: só a parte mecânica foi feita ({dec["casos"]} trechos suspeitos sem revisão)')
    else:
        if perdidas: rel['avisos'].append(f'{perdidas} correções não couberam no texto (há itálico ou negrito no meio)')
        if dec['sem_resposta']: rel['avisos'].append(f'{dec["sem_resposta"]} partes sem resposta da IA')
        if dec['excesso']: rel['avisos'].append(f'{dec["excesso"]} trechos suspeitos além do limite')
    rel['avisos'] += avisos(saida, caps)
    q = est['perguntas'] + [{'tipo': 'troca', 'de': a, 'valor': re.sub(r'(^|\s)-(?=\s)', r'\1—', b), 'trecho': t} for a, b, t in dec['recusadas']]
    rel['perguntas'] = q[:MAX_PERGUNTAS]
    if len(q) > MAX_PERGUNTAS: rel['avisos'].append(f'mais {len(q) - MAX_PERGUNTAS} dúvidas pequenas ficaram de fora')
    return rel


def mensagem(tit, rel):
    nomes = {'titulo': 'título', 'autor': 'autor', 'serie': 'série', 'editora': 'editora', 'isbn': 'ISBN', 'tags': 'categorias', 'sinopse': 'sinopse (escrita pela IA)'}
    l = [f'📖 {tit}: revisado', '', 'Corrigido:'] + ['✅ ' + x for x in rel['feito']]
    if rel['meta']: l.append('✅ dados atualizados: ' + ', '.join(nomes[k] for k in rel['meta'] if k in nomes))
    l += ['', 'Conferido:', '✅ nenhum texto perdido', '✅ páginas e links válidos']
    if rel['avisos']: l += ['', 'Pendências:'] + ['⚠️ ' + x for x in rel['avisos']]
    n = len(rel['perguntas'])
    if n: l += ['', f'❓ Tenho {n} dúvida{"s" if n > 1 else ""}, logo abaixo.']
    return '\n'.join(l)


def pergunta(tit, q):
    v = q['valor']
    if q['tipo'] == 'troca': t = f'No trecho:\n“…{q["trecho"].strip()}…”\n\nTroco “{q["de"]}” por “{v}”?'
    elif q['tipo'] == 'site': t = f'Esta página mistura aviso de site com outra coisa:\n“{q["trecho"]}…”\n\nRemovo a página inteira?'
    else: t = f'{ {"titulo": "Título", "autor": "Autor", "serie": "Série e número"}[q["tipo"]]} sugerido: {v}\nAtual: {q["atual"] or "vazio"}\n\nAplico?'
    if q['tipo'] != 'site': t += '\nPara outra resposta, responda com o texto certo.'
    return f'❓ {tit}\n{t}'


def acha_paragrafo(textos, q):
    """Parágrafo do trecho, mesmo que espaços e travessões tenham mudado."""
    n = lambda s: R.letras([s]).replace('à', 'á')
    pad = re.compile(r'(?<!\w)' + re.escape(q['de']) + r'(?!\w)')
    a = [k for k, t in enumerate(textos) if n(q['trecho']) in n(t) and len(pad.findall(t)) == 1]
    return a[0] if len(a) == 1 else None


def aplica_respostas(entrada, saida, itens):
    """itens: [(pergunta, resposta)]. Devolve (dados novos, o que não deu para aplicar)."""
    m, falhou, tro, sites = {}, [], {}, []
    textos = [t for _, _, t in R.blocos(*R.abrir(entrada)[0:3:2])]
    for q, r in itens:
        v = q['valor'] if r == 's' else r.strip()
        if q['tipo'] == 'troca':
            k = acha_paragrafo(textos, q)
            if k is None or not v or len(v) > 200: falhou.append(q['de'])
            else: tro.setdefault(k, []).append((q['de'], v))
        elif q['tipo'] == 'site': sites.append(q['valor'])
        elif q['tipo'] == 'serie':
            x = re.match(r'(.+?)[\s,nº#-]*\s(\d+(?:\.\d+)?)$', v)
            if x: m['serie'], m['numero'] = x[1].strip(' ,-'), float(x[2])
            else: falhou.append(f'série “{v}” (escreva o nome e o número, como: Minha Série 3)')
        elif v: m[q['tipo']] = v
    with tempfile.TemporaryDirectory(prefix='livros-') as d:
        x = d + '/x.epub'
        _, perd = aplica_trocas(entrada, x, tro, set())
        novos = [t for _, _, t in R.blocos(*R.abrir(x)[0:3:2])]
        if len(novos) != len(textos) or any(a != b and k not in tro for k, (a, b) in enumerate(zip(textos, novos))): raise Falha('a troca mexeria em outro trecho')
        if perd: falhou.append(f'{perd} troca(s) com itálico ou negrito no meio')
        if sites: R.padronizar(x, saida, paginas_site=sites)
        else: shutil.copy(x, saida)
        confere(x, saida, sites)
    return m, falhou
