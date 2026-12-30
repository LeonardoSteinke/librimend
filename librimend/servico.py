"""Guarda os livros, revisa em fila e avisa quem estiver ouvindo (bot, webhook)."""
import json, logging, os, queue, re, secrets, shutil, tempfile, threading, time, urllib.request, zipfile

from . import epub as R, formatos, kindle, revisao
from .revisao import Falha

MAX_ARQUIVO, MAX_ABERTO = 100 * 2**20, 1024 * 2**20
log = logging.getLogger('librimend')


class NaoAchei(Exception):
    """Livro ou pergunta que não existe."""


class Servico:
    def __init__(self, cfg, ia=None):
        self.cfg, self.ia, self.ouvintes = cfg, ia, []
        self.raiz, self.entrada, self.saida = (os.path.join(cfg.dados, x) for x in ('livros', 'entrada', 'saida'))
        for d in (self.raiz, self.entrada, self.saida): os.makedirs(d, exist_ok=True)
        self.fila, self.trava = queue.Queue(), threading.RLock()
        for l in self.lista():                      # o que ficou pela metade quando o serviço parou
            if l['estado'] in ('na fila', 'revisando'): self.fila.put(l['id'])

    # ---------- armazenamento ----------
    def _arq(self, i, nome):
        if not re.fullmatch('[0-9a-f]{12}', i): raise NaoAchei('livro não encontrado')
        return os.path.join(self.raiz, i, nome)

    def livro(self, i):
        try:
            with open(self._arq(i, 'livro.json'), encoding='utf-8') as f: return json.load(f)
        except FileNotFoundError: raise NaoAchei('livro não encontrado') from None

    def _grava(self, l):
        p = self._arq(l['id'], 'livro.json')
        with open(p + '.tmp', 'w', encoding='utf-8') as f: json.dump(l, f, ensure_ascii=False, indent=1)
        os.replace(p + '.tmp', p)

    def lista(self, dono=None):
        out = []
        for i in os.listdir(self.raiz):
            try: l = self.livro(i)
            except (NaoAchei, ValueError): continue
            if dono is None or l['dono'] == str(dono): out.append(l)
        return sorted(out, key=lambda l: -l['criado'])

    def arquivo(self, i):
        self.livro(i); p = self._arq(i, 'atual.epub')
        if not os.path.exists(p): p = self._arq(i, 'original.epub')
        if not os.path.exists(p): raise Falha('o livro ainda não foi convertido para EPUB')
        return p

    # ---------- ações ----------
    def adiciona(self, origem, nome='', dono=''):
        """Copia o livro para a biblioteca e o coloca na fila. Devolve o registro do livro."""
        if os.path.getsize(origem) > MAX_ARQUIVO: raise Falha('o arquivo passa de 100 MB')
        ext = formatos.confere(nome)                 # outros formatos são convertidos na fila
        meta = self._abre(origem) if ext == 'epub' else {'titulo': '', 'autor': ''}
        if not dono and len(self.cfg.telegram_ids) == 1: dono = next(iter(self.cfg.telegram_ids))   # pasta e API aparecem no bot de quem é o único dono
        i = secrets.token_hex(6); os.makedirs(self._arq(i, ''))
        shutil.copyfile(origem, self._arq(i, 'original.' + ext))
        l = {'id': i, 'titulo': meta['titulo'] or os.path.splitext(os.path.basename(nome))[0] or 'Sem título', 'autor': meta['autor'], 'dono': str(dono), 'formato': ext,
             'criado': time.time(), 'estado': 'na fila', 'erro': '', 'feito': [], 'avisos': [], 'com_ia': False, 'perguntas': {}}
        self._grava(l); self.fila.put(i)
        return l

    def _abre(self, epub):
        """Recusa EPUB inválido, com DRM ou grande demais. Devolve os dados do livro."""
        try:
            with zipfile.ZipFile(epub) as z:
                if sum(x.file_size for x in z.infolist()) > MAX_ABERTO or len(z.infolist()) > 20000: raise Falha('o arquivo é grande demais depois de aberto')
                if 'META-INF/encryption.xml' in z.namelist() and 'META-INF/rights.xml' in z.namelist(): raise Falha('o livro tem DRM')
            return revisao.le_meta(epub)
        except Falha: raise
        except Exception: raise Falha('o arquivo não é um EPUB válido') from None

    def processa(self, i):
        with self.trava:
            l = self.livro(i); l['estado'] = 'revisando'; self._grava(l)
        self._avisa('revisando', l)
        orig = self._arq(i, 'original.epub'); ini = time.time()
        try:
            if not os.path.exists(orig):
                formatos.converte(self._arq(i, 'original.' + l['formato']), orig + '.tmp'); self._abre(orig + '.tmp'); os.replace(orig + '.tmp', orig)
            with tempfile.TemporaryDirectory(prefix='librimend-') as d:
                meta = revisao.le_meta(orig); meta['titulo'] = meta['titulo'] or l['titulo']
                prontos = [self._arq(x['id'], 'atual.epub') for x in self.lista() if x['id'] != i and x['estado'] == 'pronto']
                rel = revisao.revisa(orig, d + '/r.epub', meta, revisao.vocabulario(prontos, self.cfg.dicionario), self.ia)
                revisao.grava_meta(d + '/r.epub', d + '/f.epub', rel['meta'])
                novo = {**meta, **rel['meta']}
                with self.trava:
                    self._entrega(i, d + '/f.epub')
                    l.update(estado='pronto', erro='', titulo=novo['titulo'], autor=novo['autor'], feito=rel['feito'], avisos=rel['avisos'], com_ia=rel['ia'],
                             dados=sorted(rel['meta']), perguntas={str(n): q for n, q in enumerate(rel['perguntas'])}); self._grava(l)
            log.info('livro %s revisado em %.0f s', i, time.time() - ini)
        except Falha as e: self._falhou(l, str(e))
        except Exception as e:
            log.exception('livro %s', i); self._falhou(l, f'erro inesperado ({type(e).__name__})')
        if l['estado'] == 'pronto': self._exporta(l)
        self._avisa(l['estado'], l)

    def _falhou(self, l, erro):
        with self.trava: l.update(estado='falhou', erro=erro, perguntas={}); self._grava(l)

    def _entrega(self, i, novo):
        p = self._arq(i, 'atual.epub'); shutil.copyfile(novo, p + '.tmp'); os.replace(p + '.tmp', p)

    def responde(self, i, n, resposta):
        """resposta: 's' aplica a sugestão, 'n' deixa como está, outro texto é usado no lugar."""
        with self.trava:
            l = self.livro(i); q = l['perguntas'].get(str(n))
            if l['estado'] != 'pronto' or not q: raise NaoAchei('essa pergunta já foi respondida ou não existe')
            if resposta != 'n':
                with tempfile.TemporaryDirectory(prefix='librimend-') as d:
                    m, falhou = revisao.aplica_respostas(self.arquivo(i), d + '/r.epub', [(q, resposta)])
                    if falhou: raise Falha('não consegui aplicar: ' + '; '.join(falhou))
                    revisao.grava_meta(d + '/r.epub', d + '/f.epub', m); self._entrega(i, d + '/f.epub')
                l['titulo'], l['autor'] = m.get('titulo', l['titulo']), m.get('autor', l['autor'])
            del l['perguntas'][str(n)]; self._grava(l)
        self._exporta(l)
        return l

    def desfaz(self, i):
        with self.trava:
            l = self._parado(i)
            if os.path.exists(self._arq(i, 'atual.epub')): os.unlink(self._arq(i, 'atual.epub'))
            m = revisao.le_meta(self._arq(i, 'original.epub'))
            l.update(estado='original', titulo=m['titulo'] or l['titulo'], autor=m['autor'], perguntas={}, feito=[], avisos=[], erro=''); self._grava(l)
        return l

    def revisa_de_novo(self, i):
        with self.trava: l = self._parado(i); l.update(estado='na fila', perguntas={}); self._grava(l)
        self.fila.put(i)
        return l

    def apaga(self, i):
        with self.trava: self._parado(i); shutil.rmtree(self._arq(i, ''))

    def _parado(self, i):
        l = self.livro(i)
        if l['estado'] in ('na fila', 'revisando'): raise Falha('o livro ainda está sendo revisado')
        return l

    def envia_kindle(self, i, email=''):
        l = self._parado(i)
        with tempfile.TemporaryDirectory(prefix='librimend-') as d:
            with self.trava: c = shutil.copyfile(self.arquivo(i), d + '/l.epub')
            kindle.envia(self.cfg, c, l['titulo'], email or self.cfg.kindle)

    # ---------- avisos ----------
    def _exporta(self, l):
        """Copia para a pasta de saída uma única vez, quando não resta dúvida."""
        if not self.cfg.exportar or l['perguntas'] or l.get('exportado'): return
        nome = re.sub(r'[^\w .-]', '', l['titulo']).strip()[:80] or l['id']
        p = os.path.join(self.saida, f'{nome}.epub'); shutil.copyfile(self.arquivo(l['id']), p + '.tmp'); os.replace(p + '.tmp', p)
        with self.trava: l['exportado'] = True; self._grava(l)

    def _avisa(self, evento, l):
        for f in self.ouvintes:
            try: f(evento, l)
            except Exception as e: log.warning('aviso não entregue (%s)', type(e).__name__)

    def webhook(self, evento, l):
        cab = {'Content-Type': 'application/json'}
        if self.cfg.webhook_token: cab['Authorization'] = 'Bearer ' + self.cfg.webhook_token
        rq = urllib.request.Request(self.cfg.webhook, json.dumps({'evento': evento, 'livro': publico(l)}, ensure_ascii=False).encode(), cab)
        urllib.request.urlopen(rq, timeout=15).close()

    # ---------- laços ----------
    def trabalha(self):
        while True:
            i = self.fila.get()
            try: self.processa(i)
            except NaoAchei: pass                   # apagado enquanto esperava
            except Exception: log.exception('fila')

    def vigia(self):
        """Pasta de entrada: importa quando o arquivo para de crescer."""
        antes = {}
        while True:
            agora = {}
            for n in os.listdir(self.entrada):
                p = os.path.join(self.entrada, n)
                if n.startswith('.') or not n.lower().endswith(tuple('.' + x for x in ('epub', 'pdf', *formatos.OUTROS))) or not os.path.isfile(p): continue
                st = os.stat(p); agora[n] = (st.st_size, st.st_mtime)
                if antes.get(n) != agora[n]: continue
                try: self.adiciona(p, n); os.unlink(p)
                except Falha as e: log.warning('entrada: %s recusado: %s', n, e); os.replace(p, p + '.recusado')
                except OSError as e: log.warning('entrada: %s (%s)', n, type(e).__name__)
            antes = agora
            if self.cfg.guardar_dias: self._limpa()
            time.sleep(10)

    def _limpa(self):
        lim = time.time() - self.cfg.guardar_dias * 86400
        for l in self.lista():
            if l['criado'] < lim and l['estado'] not in ('na fila', 'revisando'): self.apaga(l['id'])


def publico(l):
    """Registro para fora: perguntas já com o texto pronto para mostrar."""
    d = {k: v for k, v in l.items() if k not in ('perguntas', 'exportado')}
    d['perguntas'] = [{'id': n, 'tipo': q['tipo'], 'sugestao': q['valor'] if q['tipo'] != 'site' else '', 'texto': revisao.pergunta(l['titulo'], q)}
                      for n, q in l['perguntas'].items()]
    return d
