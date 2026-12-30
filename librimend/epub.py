"""Leitura, correção e padronização de EPUBs. Nunca altera o arquivo de entrada."""
import collections, difflib, html, posixpath, re, zipfile
import urllib.parse
import xml.dom.minidom

BLOCO = re.compile(r'(?s)(<(p|h[1-6]|div|li|blockquote)\b[^>]*>)((?:(?!<(?:p|h[1-6]|div|li|blockquote)\b).)*?)(</\2>)')
VERBO = (r'(?:diss|fal|pergunt|respond|grit|sussurr|murmur|exclam|acrescent|continu|coment|explic|chor|ri[ru]|ri\b|repet|concord|'
         r'gagu|suspir|berr|interromp|admit|adicion|complet|insist|corrig|declar|anunci|pedi|ped[ei]|orden|implor|resmung|'
         r'contou|cham|coment|provoc|brinc|retruc|protest|observ|afirm|solu[cç]|mand|avis|dizer|diz\b|dig[oa]|lembr|confess|quis saber|come[cç])')
NUM = r'(?<=[^\W\d_]{2})([.!?])(?=[A-ZÀ-Ú“][a-zà-ú]+)'


def abrir(caminho):
    z = zipfile.ZipFile(caminho)
    raiz = re.search(r'full-path="([^"]+)"', z.read('META-INF/container.xml').decode()).group(1)
    opf = z.read(raiz).decode('utf-8', 'replace')
    itens = {}
    for tag in re.findall(r'<(?:\w+:)?item\s[^>]*>', opf):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
        itens[a['id']] = (posixpath.normpath(posixpath.join(posixpath.dirname(raiz), urllib.parse.unquote(a['href']))), a.get('properties', ''))
    ordem = [itens[r][0] for r in re.findall(r'<(?:\w+:)?itemref[^>]*idref="([^"]+)"', opf)]
    return z, opf, ordem, itens


def limpo(s):
    s = re.sub(r'<br[^>]*>', ' ', s)
    return re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', '', s))).strip()


def blocos(z, ordem):
    for f in ordem:
        for m in BLOCO.finditer(z.read(f).decode('utf-8', 'replace')):
            t = limpo(m[3])
            if t:
                yield f, m[1], t


def letras(textos):
    return re.sub(r'[\W_]', '', ''.join(textos)).lower()


# ---------- aspas -> travessão ----------
def segmentar(s):
    """[(é_citação, texto)] tolerando aspas viradas, faltando ou aninhadas."""
    pos = [(i, c) for i, c in enumerate(s) if c in '“”"']
    ab, fe = sum(c == '“' for _, c in pos), sum(c == '”' for _, c in pos)
    prof, bom = 0, True
    for _, c in pos:
        prof += 1 if c == '“' else -1
        bom &= c != '"' and prof >= 0
    bom &= prof == 0
    out, u, dentro = [], 0, False
    if not bom and len(pos) % 2 == 0:
        for i, _ in pos:
            out.append((dentro, s[u:i])); u = i + 1; dentro = not dentro
        out.append((False, s[u:]))
    elif bom:
        prof = 0
        for i, c in pos:
            if c == '“':
                if prof == 0:
                    out.append((False, s[u:i])); u = i + 1
                prof += 1
            else:
                prof -= 1
                if prof == 0:
                    out.append((True, s[u:i])); u = i + 1
        out.append((False, s[u:]))
    else:
        for i, c in pos:
            if c == '"':
                c = '”' if dentro else '“'
            if c == '“':
                out.append((dentro, s[u:i])); dentro = True
            elif dentro:
                out.append((True, s[u:i])); dentro = False
            else:                                   # fecha sem ter aberto
                n = s[u:i]
                m = re.search(r'[.!?…] ', n) if out else None
                if out and m:
                    out += [(False, n[:m.end()]), (True, n[m.end():])]
                else:
                    out.append((True, n))
            u = i + 1
        out.append((dentro, s[u:]))
    return [(q, t) for q, t in out if t.strip()]


def travessao(s, aberto=False):
    """Um parágrafo -> lista de parágrafos com travessão."""
    marcas = []
    def guarda(m):
        marcas.append(m[0]); return chr(0xE000 + len(marcas) - 1)
    x = re.sub(r'<[^>]+>', guarda, s)
    puro = lambda t: re.sub('[\ue000-\uf8ff]', '', t).strip()
    seg = []
    for q, t in segmentar(x):                       # marcação solta fica com o trecho vizinho
        if puro(t):
            seg.append((q, (seg.pop()[1] if seg and seg[-1][0] is None else '') + t))
        elif seg:
            seg[-1] = (seg[-1][0], seg[-1][1] + t)
        else:
            seg.append((None, t))
    if not any(q for q, _ in seg):
        return [s]
    itens = []                                      # ['F'ala | 'N'arração, texto]
    for k, (q, t) in enumerate(seg):
        p = puro(t)
        if not q:
            itens.append(['N', t]); continue
        prox = puro(seg[k + 1][1]) if k + 1 < len(seg) and not seg[k + 1][0] else ''
        ant = puro(itens[-1][1]) if itens else ''
        pont = bool(re.search(r'[.,!?…:;—–-][’\')]*$', p)) or bool(re.match(r'[,.—–-]', prox))
        verbo = bool(re.match(r'(?:\S+ ){0,4}?\S*' + VERBO, prox))
        if not itens:
            fala = pont or not prox or verbo
            if p.endswith(',') and not prox and '”' not in x:   # verso entre aspas
                fala = False
        else:
            fala = bool(re.search(r'[.,:!?…;—–]$', ant)) and (pont or not prox or verbo) and bool(re.match(r'[^a-zà-ú]', p) or re.search(r'[,—–]$', ant))
            if not fala and pont and re.match('[A-ZÀ-Ú]', p) and re.search(VERBO + r'\w*$', ant):
                fala = True
            if itens and itens[-1][0] == 'F' and seg[k - 1][0]:
                fala = True
        if fala:
            itens.append(['F', t])
        else:
            t = '“' + t + '”'
            if itens and itens[-1][0] == 'N':
                itens[-1][1] += t
            else:
                itens.append(['N', t])
            if k + 1 < len(seg) and not seg[k + 1][0]:
                seg[k + 1] = (False, seg[k + 1][1])
    fund = []
    for tipo, t in itens:
        if fund and fund[-1][0] == tipo == 'N':
            fund[-1][1] += t
        else:
            fund.append([tipo, t])
    if not any(a == 'F' for a, _ in fund):
        return [s]
    for k, (tipo, t) in enumerate(fund):            # “fala” — narração — “fala”
        if tipo == 'N':
            if k: t = re.sub(r'^\s*[—–-]\s*', '', t)
            if k + 1 < len(fund): t = re.sub(r'\s*[—–-]\s*$', '', t)
            fund[k][1] = t
    if len(fund) > 1 and fund[-1][0] == 'N' and re.fullmatch(r'[\s,.—–-]*', puro(fund[-1][1])):
        fund[-2][1] += re.sub(r'[\s,.—–-]', '', fund.pop()[1])
    if fund[-1][0] == 'F':
        fund[-1][1] = re.sub(r',([\ue000-\uf8ff\s]*)$', r'.\1', fund[-1][1])
    elif len(fund) > 1:
        fund[-1][1] = re.sub(r'\s+[—–-]\s*$', '.', fund[-1][1])
    par, atual = [], ''
    for k, (tipo, t) in enumerate(fund):
        t = t.strip()
        if tipo == 'F':
            prox = fund[k + 1][1].strip() if k + 1 < len(fund) and fund[k + 1][0] == 'N' else ''
            pp = puro(prox)
            t = re.sub(r'\s*[-–]([\ue000-\uf8ff]*)$', r'—\1', t)
            if pp.startswith(','):
                fund[k + 1][1] = prox.replace(',', '', 1).strip()
            elif re.match(r'\.(?!\.)', pp):
                fund[k + 1][1] = prox.replace('.', '', 1).strip()
                t = re.sub(r'(?<![.!?…])([\ue000-\uf8ff]*)$', r'.\1', t, count=1)
            pp = puro(fund[k + 1][1]) if prox else ''
            if pp:
                t = re.sub(r',([\ue000-\uf8ff]*)$', r'\1', t)
                if re.match('[a-zà-ú]', pp):
                    t = re.sub(r'(?<![.\s])\.([\ue000-\uf8ff]*)$', r'\1', t)
            novo = re.match(r'[^a-zà-ú]', puro(t)) is not None
            if not atual:
                atual = '— ' + t
            elif k == 1 and fund[0][0] == 'N':      # narração antes da fala: parágrafo próprio
                atual = re.sub(r',([\ue000-\uf8ff]*)$', r':\1', atual)
                if re.search(VERBO + r'\w*$', puro(atual)):
                    atual += ':'
                if any(c in atual for c in map(chr, range(0xE000, 0xE000 + len(marcas)))) and not equilibrado(atual, marcas):
                    atual += ' — ' + t
                else:
                    par.append(atual); atual = '— ' + t
            elif puro(atual).endswith(',') and not novo:
                atual = re.sub(r',([\ue000-\uf8ff]*)$', r'\1', atual) + ' —, ' + t
            else:
                if puro(atual).endswith(','):
                    atual = re.sub(r',([\ue000-\uf8ff]*)$', r':\1', atual)
                atual += ' — ' + t
        else:
            atual = atual + ' — ' + t if atual else t
    par.append(atual)
    res = []
    for p in par:
        p = re.sub(r'—(\s*—)+', '—', p)
        res.append(re.sub('[\ue000-\uf8ff]', lambda m: marcas[ord(m[0]) - 0xE000], p))
    return res


def equilibrado(t, marcas):
    n = 0
    for c in t:
        if '\ue000' <= c <= '\uf8ff':
            m = marcas[ord(c) - 0xE000]
            n += 0 if m.endswith('/>') else -1 if m.startswith('</') else 1
            if n < 0:
                return False
    return n == 0


def desembrulhar(c):
    """Separa <span ...>texto</span> que envolve o parágrafo inteiro."""
    pre = pos = ''
    while True:
        m = re.match(r'(?s)(\s*<(\w+)\b[^>]*(?<!/)>)(.*)(</\2>\s*)$', c)
        if not m or m[3].count('<' + m[2]) != m[3].count('</' + m[2]) or not re.match(r'(?s)(?:(?!</%s).)*(?:<%s.*)?$' % (m[2], m[2]), m[3]):
            return pre, c, pos
        pre, c, pos = pre + m[1], m[3], m[4] + pos


# ---------- correções ----------
def texto_seguro(s, trocas, enclise=True):
    partes = re.split(r'(<[^>]+>)', s)
    for i in range(0, len(partes), 2):
        t = partes[i]
        for a, b in trocas:
            t = re.sub(r'(?<!\w)' + re.escape(a) + r'(?!\w)', lambda _: b, t)
        t = re.sub(r'(?<=\s)á(?=\s)', 'à', t)
        t = re.sub(r'(?<!\bo )(?<!\bum )(?<!\w)ás(?= \w+s\b)', 'às', t)
        t = re.sub(r'(?<=\s)-(?=,)', '—', t)
        if enclise: t = re.sub(r'\b(?!pêlos?\b)(\w+)([áêíô])(l[oa]s?)\b', r'\1\2-\3', t, flags=re.I)   # derrubálo (mas não 'pêlo')
        if not re.search(r'www|http|\.(?:com|biz|net|org|love)', t, re.I) and not re.search(r'\w\.\w+\.\w', t):
            t = re.sub(NUM, r'\1 ', t)                                    # ele.Você
        t = re.sub(r'(?<!\w)[–-](?=\s)|(?<=\s)–(?=\S)|^–|(?<=\S)–(?!\w)|(?<!\w)–', '—', t)
        t = re.sub(r'(?<=[^\W\d])–(?=[^\W\d])', '-', t)
        partes[i] = t
    return ''.join(partes)


def espacar(c, tudo=False):
    """Espaço em volta do travessão, sem mexer nas etiquetas. tudo=False só trata início de fala e pontuação."""
    vis = []                                        # (posição em c, letra visível)
    i = 0
    while i < len(c):
        if c[i] == '<':
            i = c.index('>', i) + 1; continue
        vis.append((i, c[i])); i += 1
    t = ''.join(x for _, x in vis)
    fala = t.lstrip().startswith('—')
    ed = {}                                         # posição -> texto novo
    for k, (p, x) in enumerate(vis):
        if x != '—' or t[max(0, k - 1):k] == '—': continue
        a, d = t[:k], t[k + 1:]
        if not a.strip():
            if d and not d[0].isspace(): ed[p] = '— '
            continue
        if tudo and not d.strip() and re.search(r'[.!?…,]$', a): ed[p] = ''; continue
        ant = '' if a[-1].isspace() or not (tudo or a[-1] in '.!?…') else ' '
        dep = '' if not d or d[0].isspace() or d[0] in ',.;:!?' and not d.startswith('..') or not tudo and a[-1].isspace() else ' '
        if ant or dep: ed[p] = ant + '—' + dep
        if tudo and fala and re.search(r',\s*$', a) and d[:1].isspace(): ed[vis[len(a.rstrip()) - 1][0]] = ''   # fala,— disse
    for p in sorted(ed, reverse=True): c = c[:p] + ed[p] + c[p + 1:]
    return c


def corrigir(entrada, saida, aspas=False, juntar=False, trocas=(), colados=False, enclise=True):
    z, opf, ordem, _ = abrir(entrada)
    novo, rel = {}, collections.Counter()
    for f in ordem:
        bruto = z.read(f).decode('utf-8')
        if re.search(r'epub:type="toc"', bruto):
            continue
        bruto = re.sub(r'&(?!(?:amp|lt|gt|#38|#60|#62);)#?\w+;', lambda m: html.unescape(m[0]), bruto)   # &aacute; -> á
        bruto = re.sub(r'<(meta|link|br|hr|img)\b([^>]*[^/>])?>', r'<\1\2/>', bruto)   # etiqueta sem fechar: Kindle pode recusar
        ini = re.search(r'<body[^>]*>', bruto).end()
        cab, s = bruto[:ini], bruto[ini:]
        ms = list(BLOCO.finditer(s))
        out, u, ult = [], 0, None                   # ult = índice em out do conteúdo anterior
        for m in ms:
            vao = s[u:m.start()]
            t, c = limpo(m[3]), m[3]
            if m[2] == 'p' and t:
                c = espacar(texto_seguro(c, trocas, enclise), colados)
                a = limpo(out[ult]) if ult is not None else ''
                corte = juntar and re.match('[a-zà-ú]', t) and len(a) > 45 and re.search(r'[\w,”"…)–—-]$|\.\.\.$', a) and 'www' not in t + a and 'http' not in t + a
                falta = aspas and a.count('“') > a.count('”') and t.count('”') > t.count('“')
                if ult is not None and not vao.strip() and tag == m[1] and (corte or falta):
                    sep = '' if re.search(r'\w-$', a) else ' '
                    out[ult] = out[ult].rstrip() + sep + c.lstrip(); rel['parágrafos unidos'] += 1
                    u = m.end(); continue
            out += [vao, m[1], c, m[4]]
            ult, tag, u = (len(out) - 2, m[1], m.end()) if m[2] == 'p' and t else (None, None, m.end())
        out.append(s[u:])
        if aspas:
            for k in range(1, len(out) - 2, 4):
                if out[k].startswith('<p') and re.search('[“”"]', limpo(out[k + 1])):
                    pre, c, pos = desembrulhar(out[k + 1])
                    ps = [pre + x + pos for x in travessao(c)]
                    rel['falas convertidas'] += ps != [out[k + 1]]
                    out[k + 1] = (out[k + 2] + '\n' + out[k]).join(ps)
        novo[f] = cab + ''.join(out)
        xml.dom.minidom.parseString(re.sub(r'&(?!amp;|lt;|gt;|quot;|apos;|#)\w+;', ' ', novo[f]).encode())
    with zipfile.ZipFile(saida, 'w', zipfile.ZIP_DEFLATED) as w:
        for i in sorted(z.infolist(), key=lambda i: i.filename != 'mimetype'):
            d = novo[i.filename].encode() if i.filename in novo else z.read(i)
            w.writestr(i.filename, d, zipfile.ZIP_STORED if i.filename == 'mimetype' else zipfile.ZIP_DEFLATED)
    return rel


# ---------- propaganda e sumário ----------
_ENDERECO = r'(?:https?:|www\.|\w\.(?:com|org|net|info)\b)'
PAG_SITE = re.compile(r'(?:baixe|baixado|download|disponibilizad\w+|compartilhad\w+)\b.{0,120}' + _ENDERECO, re.I)
SITE_EDITORA = re.compile(r'epub|pdf|e-?books?\b|\.(?:com|org|love|net|info)\b', re.I)
BLOCO_SITE = re.compile(r'={8,}$|(?=.{1,200}$)(?:baixe|baixado|conteúdo dispon\w+|disponibilizado|compartilhado)\b.{0,120}' + _ENDERECO, re.I)
PAG_SUMARIO = re.compile(r'(?:Conteúdo|Table of Contents|Sumário|Índice)$', re.I)
DIREITOS = re.compile(r'copyright|©|isbn|todos os direitos|título original', re.I)
FORA = re.compile(r'capa$|copyright|direitos|dedicat|conteúdo|sumário|página de|folha de|ficha|créditos|epígra', re.I)
UNID = 'zero um dois três quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove'.split()
DEZ = {'vinte': 20, 'trinta': 30, 'quarenta': 40, 'cinquenta': 50}


def romano(t):
    if not re.fullmatch(r'(?=.)(?:x[lc]|l?x{0,3})(?:i[xv]|v?i{0,3})', t, re.I): return None
    v = [{'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100}[c] for c in t.lower()]
    return sum(-a if a < b else a for a, b in zip(v, v[1:] + [0]))


def numero(t):
    n = 0
    if romano(t): return romano(t)
    for p in t.lower().replace('catorze', 'quatorze').split(' e '):
        if p.isdigit(): n += int(p)
        elif p in UNID: n += UNID.index(p)
        elif p in DEZ: n += DEZ[p]
        else: return None
    return n


def caixa(t):
    if not t.isupper() or len(t) < 3: return t
    t = re.sub(r'(\w)([\w’]*)', lambda x: x[1] + x[2].lower(), t)
    return re.sub(r'(?<=\s)(De|Da|Do|Das|Dos|E|A|O|Em|No|Na)(?=\s)', lambda x: x[1].lower(), t)


def rotulo(txt, seguintes):
    """Nome padronizado do capítulo: 'Capítulo 3 — Título' ou '3. Título'."""
    t = re.sub(r'^[\s—–-]+|[\s—–-]+$', '', txt)
    m = re.match(r'(?:cap[ií]tulo\s+)?(.+)$', t, re.I)
    corpo, extra = m[1], ''
    a = re.match(r'(\d+|pr[óo]logo|ep[íi]logo)\.?[\s—–-]+(.+)$', corpo, re.I)
    if a: corpo, extra = a[1], a[2]
    n = numero(corpo)
    if n is None and not a:                         # título antes do número: 'Uma festa' / 'Capítulo I'
        k = next((numero(c[1]) for x in seguintes for c in [re.match(r'cap[ií]tulo\s+(\w+)$', x, re.I)] if c), None)
        if k is not None: return f'Capítulo {k} — {caixa(corpo)}'
    seg = [x for x in seguintes if x != txt and numero(re.sub(r'(?i)^cap[ií]tulo\s+|[—–\s]+$|^[—–\s]+', '', x)) is None and x.lower() != corpo.lower()][:1]
    if not extra and seg and len(seg[0]) < 75 and not re.search(r'[.!?…:,”"]$|^[“"—–-]', seg[0]): extra = seg[0]
    if n is not None: base = f'Capítulo {n}'
    else: base = caixa(corpo if a else t)
    extra = caixa(extra)
    if re.match(r'(?:notas|agradec)', base, re.I): extra = ''
    return base[0].upper() + base[1:] + (f' — {extra}' if extra else '')


def padronizar(entrada, saida, paginas_site=(), rotulos=None):
    """paginas_site: arquivos internos a remover; rotulos: {nome gerado: nome corrigido}."""
    z, opf, ordem, itens = abrir(entrada)
    raiz = re.search(r'full-path="([^"]+)"', z.read('META-INF/container.xml').decode()).group(1)
    base = posixpath.dirname(raiz)
    rel_de = lambda f, d: posixpath.relpath(f, d or '.')
    arq = {f: z.read(f).decode('utf-8') for f in ordem}
    rel = collections.Counter(); fora = []; velho = None
    for f in ordem:
        B = [t for _, _, t in blocos(z, [f])]
        if f in paginas_site:
            fora.append(f); rel['páginas de site removidas'] += 1; continue
        if B and len(B) < 90 and PAG_SUMARIO.match(B[0]):
            if velho: fora.append(f)
            velho = velho or f; continue
        if B and all(BLOCO_SITE.match(t) for t in B):      # só anúncio; página com qualquer outro texto fica
            fora.append(f); rel['páginas de site removidas'] += 1; continue
        def tira(m):
            if BLOCO_SITE.match(limpo(m[3])):
                rel['avisos de site removidos'] += 1; return ''
            return m[0]
        arq[f] = BLOCO.sub(tira, arq[f])
        def imagem(m):                              # imagem que não existe no arquivo
            alvo = posixpath.normpath(posixpath.join(posixpath.dirname(f), urllib.parse.unquote(m[1])))
            if alvo in z.namelist() or ':' in m[1]: return m[0]
            rel['imagens inexistentes removidas'] += 1; return ''
        antes = arq[f]; arq[f] = re.sub(r'<img\b[^>]*?src="([^"]*)"[^>]*/>', imagem, arq[f])
        if arq[f] != antes and not limpo(re.search(r'(?s)<body.*', arq[f])[0]) and '<img' not in arq[f] and '<image' not in arq[f]:
            fora.append(f)
    # capítulos a partir do índice existente
    navs = [i[0] for i in itens.values() if 'nav' in i[1].split()]
    ncxs = [i[0] for i in itens.values() if i[0].endswith('.ncx')]
    fonte = (navs + ncxs)[0]; d = z.read(fonte).decode('utf-8')
    if fonte in navs:
        d = re.search(r'(?s)<nav[^>]*toc.*?</nav>', d)[0]
        ent = [(a, limpo(b)) for a, b in re.findall(r'(?s)<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', d)]
    else:
        ent = [(b, limpo(a)) for a, b in re.findall(r'(?s)<navPoint.*?<text>(.*?)</text>.*?<content[^>]*src="([^"]+)"', d)]
    caps, vistos = [], set()
    for href, txt in ent:
        a, _, frag = href.partition('#')
        f = posixpath.normpath(posixpath.join(posixpath.dirname(fonte), urllib.parse.unquote(a)))
        if FORA.match(txt) or f in fora or f == velho or f not in arq: continue
        s = arq[f]
        if frag and re.search(r'id="%s"' % re.escape(frag), s): s = s[re.search(r'<[^<>]*id="%s"' % re.escape(frag), s).start():]
        else: frag = ''
        B = [limpo(m[3]) for m in BLOCO.finditer(s[:20000]) if limpo(m[3])]
        if re.match('agradec', txt, re.I) and not (B and re.match('agradec', B[0], re.I)): continue
        r = rotulo(txt, B[:3])
        r = (rotulos or {}).get(r, r)
        if (f, frag) in vistos: continue
        vistos.add((f, frag)); caps.append((f, frag, r))
    # página de sumário (reaproveita a antiga, se houver)
    pag = velho or posixpath.join(base, 'sumario.xhtml')
    q = lambda d, t, i: '#'.join(x for x in (urllib.parse.quote(rel_de(t, d)), i) if x)
    li = lambda dd: '\n'.join(f'<li style="margin:.6em 0"><a href="{q(dd, f, i)}">{html.escape(r)}</a></li>' for f, i, r in caps)
    cab = '<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="pt-BR" lang="pt-BR"><head><title>Sumário</title></head><body>\n'
    lista = '<h1 style="text-align:center">Sumário</h1>\n<ol style="list-style:none;margin:0;padding:0">\n%s\n</ol>'
    arq[pag] = cab.replace(' xmlns:epub="http://www.idpf.org/2007/ops"', '') + '<div>' + lista % li(posixpath.dirname(pag)) + '</div>\n</body></html>'
    if velho in fora: fora.remove(velho)
    prim = caps[0][0]; ordem2 = [f for f in ordem if f not in fora and f != pag]
    ordem2.insert(ordem2.index(prim), pag)
    ident = {v[0]: k for k, v in itens.items()}
    novos = {}
    if pag not in ident: ident[pag] = 'sumario'; opf = opf.replace('</manifest>', f'<item id="sumario" href="{rel_de(pag, base)}" media-type="application/xhtml+xml"/></manifest>')
    nav = navs[0] if navs else None
    if nav and nav not in ordem and nav != pag:
        novos[nav] = cab + f'<nav epub:type="toc" id="toc">{lista % li(posixpath.dirname(nav))}</nav>\n</body></html>'
    ncx = ncxs[0] if ncxs else posixpath.join(base, 'toc.ncx')
    tit = re.search(r'<dc:title[^>]*>([^<]*)', opf)[1]; uid = re.search(r'<dc:identifier[^>]*>([^<]*)', opf)[1]
    novos[ncx] = ('<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1" xml:lang="pt-BR"><head>'
        f'<meta name="dtb:uid" content="{uid}"/><meta name="dtb:depth" content="1"/></head><docTitle><text>{tit}</text></docTitle><navMap>'
        + ''.join(f'<navPoint id="n{k}" playOrder="{k}"><navLabel><text>{html.escape(r)}</text></navLabel><content src="{q(posixpath.dirname(ncx), f, i)}"/></navPoint>' for k, (f, i, r) in enumerate(caps, 1)) + '</navMap></ncx>')
    if not ncxs:
        opf = opf.replace('</manifest>', f'<item id="ncx" href="{rel_de(ncx, base)}" media-type="application/x-dtbncx+xml"/></manifest>')
        opf = re.sub(r'<spine(?![^>]*toc=)', '<spine toc="ncx"', opf)
    # manifesto, ordem e guia
    for f in fora:
        opf = re.sub(r'<item\s(?=[^>]*\bid="%s")[^>]*/>\s*' % re.escape(ident[f]), '', opf)
    refs = {m[1]: m[0] for m in re.finditer(r'<itemref[^>]*idref="([^"]+)"[^>]*/>', opf)}
    corpo = ''.join('\n    ' + refs.get(ident[f], f'<itemref idref="{ident[f]}"/>') for f in ordem2)
    opf = re.sub(r'(?s)(<spine[^>]*>).*?(</spine>)', lambda m: m[1] + corpo + '\n  ' + m[2], opf)
    capa = re.search(r'<reference(?=[^>]*type="cover")[^>]*/>', opf)
    guia = f'<guide>{capa[0] if capa else ""}<reference type="toc" title="Sumário" href="{rel_de(pag, base)}"/><reference type="text" title="Início" href="{q(base, caps[0][0], caps[0][1])}"/></guide>'
    opf = re.sub(r'(?s)<guide\s*/>|<guide>.*?</guide>', '', opf).replace('</package>', guia + '</package>')
    novos[raiz] = opf
    for f in ordem2:                                # links para páginas removidas
        if f == pag: continue
        def solta(m):
            a = m[2].partition('#')
            alvo = posixpath.normpath(posixpath.join(posixpath.dirname(f), urllib.parse.unquote(a[0]))) if a[0] else f
            if alvo in fora: return m[1].rstrip()
            if alvo == pag: return f'{m[1]}href="{a[0]}"'
            return m[0]
        arq[f] = re.sub(r'(<a\b[^>]*?)href="([^":]*)"', solta, arq[f])
    novos.update({f: arq[f] for f in ordem2})
    with zipfile.ZipFile(saida, 'w') as w:
        w.writestr('mimetype', 'application/epub+zip', zipfile.ZIP_STORED)
        nomes = [i.filename for i in z.infolist() if i.filename != 'mimetype' and i.filename not in fora]
        for n in nomes + [n for n in novos if n not in nomes]:
            dado = novos[n].encode() if n in novos else z.read(n)
            if n in novos: xml.dom.minidom.parseString(re.sub(rb'&(?!amp;|lt;|gt;|quot;|apos;|#)\w+;', b' ', dado))
            w.writestr(n, dado, zipfile.ZIP_DEFLATED)
    rel['itens no sumário'] = len(caps)
    return rel, [r for _, _, r in caps]


# ---------- relatório ----------
def checar(caminho):
    z, opf, ordem, itens = abrir(caminho)
    B = list(blocos(z, ordem)); T = [t for _, _, t in B]
    V = collections.Counter(w.lower() for t in T for w in re.findall('[A-Za-zÀ-ú]+', t))
    nomes = set(z.namelist()); alvos = []
    for f in [i[0] for i in itens.values() if 'nav' in i[1].split() or i[0].endswith('.ncx')]:
        d = z.read(f).decode('utf-8', 'replace')
        if not f.endswith('.ncx'):
            d = re.search(r'(?s)<nav[^>]*toc.*?</nav>', d); d = d[0] if d else ''
        l = re.findall(r'(?:src|href)="([^"#]+\.x?html?)(?:#[^"]*)?"', d)
        r = [x for x in l if posixpath.normpath(posixpath.join(posixpath.dirname(f), urllib.parse.unquote(x))) not in nomes]
        alvos.append(f'{posixpath.basename(f)}: {len(l)} itens, {len(r)} quebrados')
    print(f'\n== {caminho}\n   parágrafos {len(T)} | arquivos {len(ordem)} | índice {alvos or "NENHUM"} | idioma {re.findall(r"<dc:language[^>]*>([^<]+)", opf)}')
    site = sum(bool(PAG_SITE.search(t) or BLOCO_SITE.match(t)) for t in T)
    if site: print(f'   PROPAGANDA DE SITE: {site} trechos; "padronizar" remove')
    ed = [e for e in re.findall(r'<dc:publisher[^>]*>([^<]+)', opf) if SITE_EDITORA.search(e)]
    if ed: print(f'   SITE NO CAMPO DA EDITORA: {ed}')
    colado = [t[:40] for t in T if re.search(r'^—[^\s—]|[.!?…,]—', t)]
    if colado: print(f'   TRAVESSÃO COLADO em {len(colado)} parágrafos; "corrigir" resolve (muitos: --colados):', colado[:3])
    ruins = []
    for f in ordem:
        try:
            xml.dom.minidom.parseString(re.sub(rb'&\w+;', b' ', z.read(f)))
        except Exception:
            ruins.append(f)
    if ruins: print(f'   HTML INVÁLIDO em {len(ruins)} arquivos (o Kindle pode recusar); "corrigir" resolve etiqueta sem fechar')
    print('   falas:', {n: sum(t.startswith(c) for t in T) for n, c in (('—', '—'), ('–', '–'), ('-', '-'), ('“', '“'))})
    ach = collections.defaultdict(list)
    def ad(nome, t, m): ach[nome].append(t[max(0, m.start() - 15):m.end() + 15])
    for t in T:
        for m in re.finditer(r"(?=(?<![\w’'-])([A-Za-zÀ-ú]+) ([a-zà-ú]+)\b(?!['’-]))", t):
            a, d = m[1].lower(), m[2].lower()
            if V[a + d] >= 2 and min(V[a], V[d]) <= 2: ad('palavra partida?', t, m)
        for m in re.finditer(r'\b\w+(?:(?:ndo|ou|eu|iu|am)(?:lhes?|se|me)|[áêíô]l[oa]s?)\b', t):
            if not re.match('pêlos?$', m[0], re.I) and V[m[0].lower()] <= 3: ad('hífen perdido?', t, m)
        for m in re.finditer(NUM, t): ad('frase colada?', t, m)
        for m in re.finditer(r'\bá\b|[\\~|{}\ufffd]|Ã[^\w\s]|(?:^|[.!?—] )E (?:claro|óbvio) que|\bÊ ', t): ad('símbolo/acento?', t, m)
        if t.count('“') != t.count('”'): ach['aspas sem par'].append(t[:45])
    for (_, ta, a), (_, tb, b) in zip(B, B[1:]):
        if ta == tb and len(a) > 45 and re.match('[a-zà-ú]', b) and re.search(r'[\w,”…)–—-]$', a): ach['parágrafo cortado?'].append(a[-22:] + ' ⏎ ' + b[:22])
    for n, l in ach.items(): print(f'   {n} {len(l)}:', ' | '.join(l[::max(1, len(l) // 8)][:8]))


def comparar(a, b):
    A, B = ([t for _, _, t in blocos(*abrir(x)[0:3:2])] for x in (a, b))
    x, y = letras(A), letras(B)
    if x == y:
        print('IDÊNTICO:', len(x), 'letras'); return 0
    pa, pb = (re.findall(r'\w+', ' '.join(t)) for t in (A, B))
    dif = [(' '.join(pa[i:j]), ' '.join(pb[k:l])) for o, i, j, k, l in difflib.SequenceMatcher(None, pa, pb, autojunk=False).get_opcodes() if o != 'equal'] if len(x) < 50000 else []
    c = sum(p != q for p, q in zip(x, y))
    print(f'DIFERENTE: {len(x)} -> {len(y)} letras', f'({c} trocadas no lugar)' if len(x) == len(y) else '', dif[:30]); return 1
