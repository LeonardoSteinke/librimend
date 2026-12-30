"""Livro inventado para os testes."""
import collections, os, zipfile

from librimend import epub as R

BASE = collections.Counter({w: 9 for w in ('jogava bola joga menino não sou via viu carro parado disse perto detê sentou longe amigo dos elfos '
                                           'verde escuro lado chuva noite rua casa velho homem gostaria por naquela derrubar').split()})
CAPS = [['Capítulo 1', 'O menino joga va <i>bola</i> na rua.', '- Vamos - disse ele.', 'Eu nsou o velho.'],
        ['Capítulo 2', 'Foram á casa &amp; ficaram.', 'Baixe em www.exemplo.com gratis']]


def livro(caminho, caps=CAPS, extra=''):
    with zipfile.ZipFile(caminho, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml', '<container><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
        n = range(len(caps))
        z.writestr('c.opf', '<package xmlns:dc="x"><metadata><dc:title id="t">Livro</dc:title><meta refines="#t" property="title-type">main</meta><dc:creator>Ana</dc:creator>'
                   '<dc:identifier>1</dc:identifier>' + extra + '</metadata><manifest>'
                   + ''.join(f'<item id="p{k}" href="p{k}.xhtml" media-type="application/xhtml+xml"/>' for k in n)
                   + '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/></manifest><spine toc="ncx">'
                   + ''.join(f'<itemref idref="p{k}"/>' for k in n) + '</spine></package>')
        z.writestr('toc.ncx', '<ncx><navMap>' + ''.join(f'<navPoint><navLabel><text>{c[0]}</text></navLabel><content src="p{k}.xhtml"/></navPoint>' for k, c in enumerate(caps)) + '</navMap></ncx>')
        for k, c in enumerate(caps):
            z.writestr(f'p{k}.xhtml', '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>x</title></head><body>' + '\n'.join(f'<p>{t}</p>' for t in c) + '</body></html>')


def textos(p): return [t for _, _, t in R.blocos(*R.abrir(p)[0:3:2])]


def ia_falsa(p, e):
    if 'correcoes' in e['properties']:
        r = []
        for l in p.split('DADOS\n')[1].splitlines():
            k, _, t = l.partition('. ')
            r += [{'id': int(k), 'de': a, 'para': b} for a, b in (('joga va', 'jogava'), ('na rua', 'numa rua')) if a in t]
        return {'correcoes': r}
    return dict(aspas_sao_falas=False, paginas_de_site=[], coletanea=False, titulo='Livro', autor='Outra Pessoa', serie='', numero=0,
                editora='Editora Falsa', isbn='9788520924112', categorias=['Fantasia', 'Inventada'], sinopse='')


def dicionario(pasta):
    p = os.path.join(pasta, 'dic.txt')
    with open(p, 'w', encoding='utf-8') as f: f.write('\n'.join(BASE))
    return p
