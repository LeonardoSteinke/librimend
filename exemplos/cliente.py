#!/usr/bin/env python3
"""Cliente do Librimend, sem dependências. Copie para o seu projeto.

Uso direto: LIBRIMEND_API_TOKEN=... python3 exemplos/cliente.py livro.epub revisado.epub
"""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request


class ErroLibrimend(Exception):
    """A mensagem vem pronta para mostrar ao usuário."""


class Librimend:
    def __init__(self, url, token): self.url, self.token = url.rstrip('/'), token

    def _pede(self, metodo, rota, corpo=None):
        rq = urllib.request.Request(self.url + rota, corpo, {'Authorization': 'Bearer ' + self.token}, method=metodo)
        try:
            with urllib.request.urlopen(rq, timeout=120) as r: return r.read()
        except urllib.error.HTTPError as e:
            raise ErroLibrimend(json.loads(e.read())['erro']) from None

    def _json(self, metodo, rota, corpo=None): return json.loads(self._pede(metodo, rota, corpo))
    def _acao(self, i, acao, **c): return self._json('POST', f'/livros/{i}/{acao}', json.dumps(c).encode())

    def envia(self, caminho, dono=''):
        with open(caminho, 'rb') as f: dado = f.read()
        return self._json('POST', '/livros?' + urllib.parse.urlencode({'nome': os.path.basename(caminho), 'dono': dono}), dado)

    def livro(self, i): return self._json('GET', f'/livros/{i}')
    def lista(self, dono=''): return self._json('GET', '/livros' + ('?' + urllib.parse.urlencode({'dono': dono}) if dono else ''))
    def responde(self, i, pergunta, resposta): return self._acao(i, 'respostas', pergunta=pergunta, resposta=resposta)
    def desfaz(self, i): return self._acao(i, 'desfazer')
    def revisa(self, i): return self._acao(i, 'revisar')
    def kindle(self, i, email=''): return self._acao(i, 'kindle', email=email)
    def apaga(self, i): return self._json('DELETE', f'/livros/{i}')

    def baixa(self, i, destino):
        with open(destino, 'wb') as f: f.write(self._pede('GET', f'/livros/{i}/arquivo'))

    def espera(self, i, limite=1800):
        fim = time.time() + limite
        while time.time() < fim:
            l = self.livro(i)
            if l['estado'] not in ('na fila', 'revisando'): return l
            time.sleep(2)
        raise ErroLibrimend('a revisão está demorando mais que o esperado')


if __name__ == '__main__':
    lm = Librimend(os.environ.get('LIBRIMEND_URL', 'http://127.0.0.1:8090'), os.environ['LIBRIMEND_API_TOKEN'])
    l = lm.espera(lm.envia(sys.argv[1])['id'])
    if l['estado'] == 'falhou': sys.exit('Livro não alterado: ' + l['erro'])
    print('\n'.join(['Corrigido:', *l['feito'], 'Avisos:', *l['avisos']]))
    for p in l['perguntas']: lm.responde(l['id'], p['id'], input('\n' + p['texto'] + '\n[s = aplicar, n = deixar, ou o texto certo] ').strip() or 'n')
    lm.baixa(l['id'], sys.argv[2]); print('Salvo em', sys.argv[2])
