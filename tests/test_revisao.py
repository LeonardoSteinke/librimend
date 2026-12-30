import collections, tempfile, unittest

from librimend import revisao
from tests.apoio import BASE, CAPS, ia_falsa, livro, textos

PAL = revisao.Palavras(BASE, collections.Counter())


class Trocas(unittest.TestCase):
    def test_aceita(self):
        for de, para in (('joga va', 'jogava'), ('eviu', 'e viu'), ('disse - se', 'disse-se'), ('derrubálo', 'derrubá-lo'), ('sentou -se', 'sentou-se'), ('jo- gava', 'jogava')):
            with self.subTest(de): self.assertTrue(revisao.troca_valida(de, para, PAL))

    def test_recusa(self):
        for de, para in (('va bola', 'a bola'), ('nsou', 'não sou'), ('por perto', 'porperto'), ('amigo - dos-elfos', 'amigo dos-elfos'),
                         ('menino joga', 'meninojoga'), ('verde - escuro', 'verde — escuro'), ('pêlo', 'pê-lo'), ('x', 'x')):
            with self.subTest(de): self.assertFalse(revisao.troca_valida(de, para, PAL))

    def test_so_o_que_nao_tem_duvida(self):
        pal = revisao.Palavras(collections.Counter({w: 9 for w in 'dez som para param num rio virou sentou'.split()}), collections.Counter())
        self.assertEqual(revisao.certos(['Ele virou -se n um rio.', 'O som de z e o para m aspirado.', 'Ela - se sentou - lhe'], pal),
                         {0: [('virou -se', 'virou-se'), ('n um', 'num')], 2: [('sentou - lhe', 'sentou-lhe')]})


class Livro(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = t.name + '/'
        livro(self.d + 'a.epub')

    def revisa(self, ia): return revisao.revisa(self.d + 'a.epub', self.d + 'b.epub', revisao.le_meta(self.d + 'a.epub'), BASE, ia)

    def test_completa(self):
        rel = self.revisa(ia_falsa); T = textos(self.d + 'b.epub')
        for t in ('O menino jogava bola na rua.', '— Vamos — disse ele.', 'Foram à casa & ficaram.'): self.assertIn(t, T)
        self.assertFalse([t for t in T if 'www' in t])
        self.assertEqual(rel['meta'], {'tags': ['Fantasia']})                       # editora, ISBN e categoria inventados não passam
        self.assertEqual({q['tipo'] for q in rel['perguntas']}, {'autor', 'troca'})

    def test_sem_ia(self):
        rel = self.revisa(None); T = textos(self.d + 'b.epub')
        self.assertFalse(rel['ia']); self.assertIn('Foram à casa & ficaram.', T); self.assertIn('O menino joga va bola na rua.', T)

    def test_ia_fora_do_ar(self):
        def cai(p, e): raise RuntimeError('sem cota')
        self.assertFalse(self.revisa(cai)['ia'])

    def test_respostas(self):
        q = {'tipo': 'troca', 'de': 'nsou', 'valor': 'não sou', 'trecho': 'Eu nsou o velho.'}
        for r, esperado in (('s', 'Eu não sou o velho.'), ('nem sou', 'Eu nem sou o velho.')):
            m, falhou = revisao.aplica_respostas(self.d + 'a.epub', self.d + 'c.epub', [(q, r), ({'tipo': 'serie', 'valor': 'X 1'}, 'Contos do Rio, 3')])
            self.assertEqual((m, falhou), ({'serie': 'Contos do Rio', 'numero': 3.0}, [])); self.assertIn(esperado, textos(self.d + 'c.epub'))
        self.assertEqual(revisao.aplica_respostas(self.d + 'a.epub', self.d + 'c.epub', [({**q, 'de': 'sumiu'}, 's')])[1], ['sumiu'])

    def test_texto_perdido_barra_o_livro(self):
        livro(self.d + 'x.epub', [CAPS[0], CAPS[1][:1]])
        with self.assertRaises(revisao.Falha): revisao.confere(self.d + 'a.epub', self.d + 'x.epub', [])

    def test_anuncio_some_e_o_resto_da_pagina_fica(self):
        livro(self.d + 'a.epub', [*CAPS, ['Baixe em www.exemplo.com', 'Compartilhado por exemplo.org']])
        self.revisa(None); T = textos(self.d + 'b.epub'); self.assertIn('Foram à casa & ficaram.', T); self.assertFalse([t for t in T if 'exemplo' in t])

    def test_pagina_de_direitos_fica(self):
        livro(self.d + 'a.epub', [['Copyright © 2020 Ana', 'Disponibilizado por Editora em www.exemplo.com'], *CAPS])
        self.revisa(None); self.assertIn('Copyright © 2020 Ana', textos(self.d + 'b.epub'))

    def test_dados_do_livro(self):
        m = {'titulo': 'A & B', 'autor': 'Ana & Rui', 'serie': 'Rio "1"', 'numero': 2.0, 'tags': ['Conto'], 'isbn': '9788520924112', 'sinopse': 'Era <uma> vez'}
        revisao.grava_meta(self.d + 'a.epub', self.d + 'b.epub', m); revisao.grava_meta(self.d + 'b.epub', self.d + 'c.epub', m)
        n = revisao.le_meta(self.d + 'c.epub')
        self.assertEqual({k: n[k] for k in ('titulo', 'autor', 'serie', 'numero', 'tags', 'sinopse')}, {k: v for k, v in m.items() if k != 'isbn'})
        opf = revisao.R.abrir(self.d + 'c.epub')[1]
        self.assertEqual((opf.count('urn:isbn:'), opf.count('refines'), opf.count('pt-BR')), (1, 0, 1)); self.assertEqual(textos(self.d + 'c.epub'), textos(self.d + 'a.epub'))


if __name__ == '__main__': unittest.main()
