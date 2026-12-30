"""API HTTP local, para integrar com qualquer bot ou programa. Documentação em docs/INTEGRAR.md."""
import hmac, json, logging, os, re, shutil, tempfile, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__
from .revisao import Falha
from .servico import MAX_ARQUIVO, NaoAchei, publico

log = logging.getLogger('librimend')


def cria(cfg, servico):
    if not cfg.api_token: raise SystemExit('Falta LIBRIMEND_API_TOKEN. Gere um com: openssl rand -hex 32')

    class Pedido(BaseHTTPRequestHandler):
        server_version, sys_version, timeout = 'Librimend', '', 60
        def log_message(self, *a): pass

        def _json(self, codigo, d):
            b = json.dumps(d, ensure_ascii=False).encode()
            self.send_response(codigo); self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

        def _tamanho(self, maximo):
            try: n = int(self.headers.get('Content-Length', ''))
            except ValueError: n = -1
            if not 0 <= n <= maximo: self.close_connection = True; raise Falha('envie o Content-Length, dentro do limite de tamanho')
            return n

        def _corpo(self):
            n = self._tamanho(65536)
            try: d = json.loads(self.rfile.read(n) or b'{}')
            except ValueError: raise Falha('o corpo precisa ser JSON') from None
            if not isinstance(d, dict): raise Falha('o corpo precisa ser um objeto JSON')
            return d

        def _trata(self, metodo):
            u = urllib.parse.urlsplit(self.path); q = dict(urllib.parse.parse_qsl(u.query)); p = [x for x in u.path.split('/') if x]
            try:
                if (metodo, p) == ('GET', ['saude']): return self._json(200, {'ok': True, 'versao': __version__})
                if not hmac.compare_digest(self.headers.get('Authorization', '').encode(), b'Bearer ' + cfg.api_token.encode()):
                    self.close_connection = True; return self._json(401, {'erro': 'token ausente ou inválido'})
                r = self._rota(metodo, p, q)
                if r is not None: self._json(*r)
            except NaoAchei as e: self._json(404, {'erro': str(e)})
            except Falha as e: self._json(422, {'erro': str(e)})
            except (BrokenPipeError, ConnectionResetError, TimeoutError): pass
            except Exception:
                log.exception('API'); self.close_connection = True; self._json(500, {'erro': 'erro interno; veja o log'})

        def _rota(self, metodo, p, q):
            if p == ['livros']:
                if metodo == 'GET': return 200, [publico(l) for l in servico.lista(q.get('dono'))]
                if metodo == 'POST':
                    falta = self._tamanho(MAX_ARQUIVO)
                    with tempfile.NamedTemporaryFile(prefix='librimend-') as f:
                        while falta:
                            b = self.rfile.read(min(falta, 1 << 20))
                            if not b: raise Falha('o envio foi interrompido')
                            f.write(b); falta -= len(b)
                        f.flush(); return 202, publico(servico.adiciona(f.name, q.get('nome', ''), q.get('dono', '')))
            elif len(p) == 2 and p[0] == 'livros':
                if metodo == 'GET': return 200, publico(servico.livro(p[1]))
                if metodo == 'DELETE': servico.apaga(p[1]); return 200, {'ok': True}
            elif len(p) == 3 and p[0] == 'livros':
                i, acao = p[1:]
                if (metodo, acao) == ('GET', 'arquivo'): return self._arquivo(i)
                if metodo == 'POST' and acao in ('respostas', 'desfazer', 'revisar', 'kindle'):
                    c = self._corpo()
                    if acao == 'desfazer': return 200, publico(servico.desfaz(i))
                    if acao == 'revisar': return 202, publico(servico.revisa_de_novo(i))
                    if acao == 'kindle': servico.envia_kindle(i, str(c.get('email', ''))); return 200, {'ok': True}
                    if not isinstance(c.get('resposta'), str) or not c['resposta'].strip() or 'pergunta' not in c: raise Falha('informe "pergunta" e "resposta"')
                    return 200, publico(servico.responde(i, c['pergunta'], c['resposta'].strip()))
            self.close_connection = True
            return 404, {'erro': 'rota não encontrada'}

        def _arquivo(self, i):
            nome = re.sub(r'[^\w .-]', '', servico.livro(i)['titulo']).strip() or 'livro'
            with open(servico.arquivo(i), 'rb') as f:
                self.send_response(200); self.send_header('Content-Type', 'application/epub+zip')
                self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + urllib.parse.quote(nome + '.epub'))
                self.send_header('Content-Length', str(os.fstat(f.fileno()).st_size)); self.end_headers(); shutil.copyfileobj(f, self.wfile)

        def do_GET(self): self._trata('GET')
        def do_POST(self): self._trata('POST')
        def do_DELETE(self): self._trata('DELETE')

    return ThreadingHTTPServer((cfg.api_host, cfg.api_porta), Pedido)
