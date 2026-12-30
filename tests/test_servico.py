import http.server, json, os, shutil, tempfile, threading, unittest, urllib.error, urllib.request
from unittest.mock import patch

from librimend import api, bot, ia, kindle
from librimend.config import Config
from librimend.revisao import Falha
from librimend.servico import NaoAchei, Servico
from tests.apoio import dicionario, ia_falsa, livro, textos


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = t.name + '/'
        with patch.dict(os.environ, {'LIBRIMEND_DADOS': self.d + 'dados', 'LIBRIMEND_DICIONARIO': dicionario(self.d), 'LIBRIMEND_API_TOKEN': 'segredo', 'LIBRIMEND_API_PORTA': '0',
                                     'LIBRIMEND_EXPORTAR': 'sim', 'LIBRIMEND_TELEGRAM_TOKEN': '1:x', 'LIBRIMEND_TELEGRAM_IDS': '7, 8'}): self.cfg = Config()
        self.s = Servico(self.cfg, ia_falsa); livro(self.d + 'a.epub')

    def pronto(self, dono='7'):
        i = self.s.adiciona(self.d + 'a.epub', 'a.epub', dono)['id']; self.s.processa(i); return self.s.livro(i)


class Fluxo(Base):
    def test_do_envio_a_exportacao(self):
        l = self.pronto(); i = l['id']; saida = self.d + 'dados/saida/Livro.epub'
        self.assertEqual(l['estado'], 'pronto'); self.assertFalse(os.path.exists(saida))
        por = {q['tipo']: n for n, q in l['perguntas'].items()}
        self.s.responde(i, por['autor'], 'n'); self.s.responde(i, por['troca'], 's')
        self.assertIn('O menino jogava bola numa rua.', textos(self.s.arquivo(i))); self.assertTrue(os.path.exists(saida))
        with self.assertRaises(NaoAchei): self.s.responde(i, por['troca'], 's')
        self.s.desfaz(i); self.assertEqual(textos(self.s.arquivo(i)), textos(self.d + 'a.epub'))

    def test_retoma_o_que_ficou_pela_metade(self):
        i = self.s.adiciona(self.d + 'a.epub')['id']; self.assertEqual(Servico(self.cfg).fila.get_nowait(), i)

    def test_recusa(self):
        with open(self.d + 'x.epub', 'w') as f: f.write('nada')
        with self.assertRaises(Falha): self.s.adiciona(self.d + 'x.epub')
        for i in ('../../etc', 'f' * 12):
            with self.assertRaises(NaoAchei): self.s.livro(i)

    def test_falha_nao_entrega_livro_alterado(self):
        with patch('librimend.revisao.confere', side_effect=Falha('texto mudou')): l = self.pronto()
        self.assertEqual((l['estado'], textos(self.s.arquivo(l['id']))), ('falhou', textos(self.d + 'a.epub')))

    def test_outros_formatos(self):
        with open(self.d + 'a.mobi', 'wb') as f: f.write(b'mobi')
        with patch('librimend.formatos.conversor', return_value=None):
            for n in ('a.mobi', 'a.pdf', 'a.zip'):
                with self.assertRaises(Falha): self.s.adiciona(self.d + 'a.mobi', n)
        with patch('librimend.formatos.conversor', return_value='x'), patch('librimend.formatos.converte', side_effect=lambda o, d: shutil.copyfile(self.d + 'a.epub', d)) as c:
            i = self.s.adiciona(self.d + 'a.mobi', 'a.mobi', '7')['id']
            with self.assertRaises(Falha): self.s.arquivo(i)
            self.s.processa(i); self.s.revisa_de_novo(i); self.s.processa(i); self.assertEqual(c.call_count, 1)
        self.assertEqual(self.s.livro(i)['estado'], 'pronto'); self.s.desfaz(i); self.assertEqual(textos(self.s.arquivo(i)), textos(self.d + 'a.epub'))

    def test_conversao_que_falha(self):
        with open(self.d + 'a.mobi', 'wb') as f: f.write(b'mobi')
        with patch('librimend.formatos.conversor', return_value='/bin/false'):
            i = self.s.adiciona(self.d + 'a.mobi', 'a.mobi', '7')['id']; self.s.processa(i)
        l = self.s.livro(i); self.assertEqual(l['estado'], 'falhou'); self.assertIn('converter', l['erro'])

    def test_kindle(self):
        for e, ok in (('a@kindle.com', 1), ('a.b@free.kindle.com', 1), ('a@gmail.com', 0), ('a@kindle.com\nBcc: b@x.com', 0), ('', 0)): self.assertEqual(kindle.valido(e), bool(ok))


class Api(Base):
    def setUp(self):
        super().setUp(); self.h = api.cria(self.cfg, self.s); threading.Thread(target=self.h.serve_forever, daemon=True).start()
        self.addCleanup(self.h.server_close); self.addCleanup(self.h.shutdown)

    def chama(self, metodo, rota, corpo=None, token='segredo'):
        rq = urllib.request.Request(f'http://127.0.0.1:{self.h.server_port}{rota}', corpo, {'Authorization': 'Bearer ' + token}, method=metodo)
        try:
            with urllib.request.urlopen(rq, timeout=10) as r: b = r.read(); return r.status, json.loads(b) if 'json' in r.headers['Content-Type'] else b
        except urllib.error.HTTPError as e:
            with e: return e.code, json.loads(e.read())

    def test_rotas(self):
        self.assertEqual(self.chama('GET', '/saude', token='')[0], 200); self.assertEqual(self.chama('GET', '/livros', token='errado')[0], 401)
        with open(self.d + 'a.epub', 'rb') as f: c, l = self.chama('POST', '/livros?nome=a.epub&dono=ana', f.read())
        self.assertEqual((c, l['estado']), (202, 'na fila')); self.s.processa(l['id']); r = '/livros/' + l['id']
        l = self.chama('GET', r)[1]; self.assertEqual(l['estado'], 'pronto'); self.assertEqual(len(self.chama('GET', '/livros?dono=outra')[1]), 0)
        for q in l['perguntas']: self.assertEqual(self.chama('POST', r + '/respostas', json.dumps({'pergunta': q['id'], 'resposta': 's'}).encode())[0], 200)
        self.assertEqual(self.chama('GET', r)[1]['autor'], 'Outra Pessoa'); self.assertEqual(self.chama('GET', r + '/arquivo')[1][:2], b'PK')
        self.assertEqual(self.chama('POST', '/livros', b'lixo')[0], 422); self.assertEqual(self.chama('POST', r + '/kindle', b'{}')[0], 422)
        self.assertEqual(self.chama('POST', r + '/desfazer', b'{}')[1]['estado'], 'original'); self.assertEqual(self.chama('DELETE', r)[0], 200); self.assertEqual(self.chama('GET', r)[0], 404)


class Telegram(Base):
    def setUp(self):
        super().setUp(); self.b = bot.Bot(self.cfg, self.s); self.ditos = []
        def chama(metodo, espera=30, **p): self.ditos.append((metodo, p)); return {'message_id': len(self.ditos)}
        self.b.chama = chama

    def msg(self, texto, de=7, **x): self.b.mensagem({'chat': {'id': de, 'type': 'private'}, 'from': {'id': de}, 'text': texto, **x}); return self.ditos[-1][1]['text'] if self.ditos else ''

    def test_so_quem_pode(self):
        self.msg('/start', 99); self.assertEqual(self.ditos, []); self.assertIn('EPUB', self.msg('/start'))

    def test_duvidas(self):
        l = self.pronto(); ps = [p for _, p in self.ditos if '#' + l['id'] in p.get('text', '')]; self.assertEqual(len(ps), 2)
        self.b.botao({'id': '1', 'from': {'id': 8}, 'data': f'desfazer:{l["id"]}', 'message': {'message_id': 1}}); self.assertIn('não encontrado', self.ditos[-1][1]['text'])
        t = next(p['text'] for p in ps if 'Troco' in p['text']); self.msg('pela rua', reply_to_message={'text': t}); self.assertIn('O menino jogava bola pela rua.', textos(self.s.arquivo(l['id'])))
        self.assertIn('Vou enviar', self.msg('/kindle a@kindle.com')); self.assertEqual((self.b._kindle(7), self.b._kindle(8)), ('a@kindle.com', ''))

    def test_token_nao_vaza(self):
        b = bot.Bot(self.cfg, self.s); b.url = 'http://127.0.0.1:9/bot1:SEGREDO'
        with self.assertRaises(RuntimeError) as e: b.chama('getMe')
        self.assertNotIn('SEGREDO', str(e.exception))


class Ia(unittest.TestCase):
    def test_openai_compativel(self):
        visto = {}
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                visto.update(json.loads(self.rfile.read(int(self.headers['Content-Length']))), chave=self.headers['Authorization'], rota=self.path)
                b = json.dumps({'choices': [{'message': {'content': visto['resposta']}}]}).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
        h = http.server.HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=h.serve_forever, daemon=True).start(); self.addCleanup(h.server_close); self.addCleanup(h.shutdown)
        with patch.dict(os.environ, {'LIBRIMEND_IA': 'openai', 'LIBRIMEND_IA_URL': f'http://127.0.0.1:{h.server_port}/v1/', 'LIBRIMEND_IA_CHAVE': 'k', 'LIBRIMEND_IA_MODELO': 'm'}): f = ia.cria(Config())
        e = {'type': 'object', 'required': ['n'], 'properties': {'n': {'type': 'integer'}}}
        visto['resposta'] = '{"n": 3}'; self.assertEqual(f('oi', e), {'n': 3}); self.assertEqual((visto['chave'], visto['rota'], visto['model']), ('Bearer k', '/v1/chat/completions', 'm'))
        visto['resposta'] = '{"n": "3"}'
        with self.assertRaises(ValueError): f('oi', e)


if __name__ == '__main__': unittest.main()
