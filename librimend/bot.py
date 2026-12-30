"""Bot do Telegram próprio do Librimend. Opcional: só liga se houver token."""
import json, logging, os, secrets, tempfile, time, urllib.error, urllib.request

from . import formatos, kindle, revisao
from .revisao import Falha
from .servico import NaoAchei

LIMITE = 20 * 2**20                                 # o Telegram não deixa bots baixarem mais que isso
AJUDA = ('📚 Mande um livro em {formatos} (até 20 MB) e eu devolvo revisado.\n\n'
         '/livros mostra os seus livros\n'
         '/kindle voce@kindle.com define para onde enviar\n'
         '/ajuda mostra esta mensagem')
KINDLE = ('Para enviar ao Kindle:\n1. Descubra o e-mail do aparelho em amazon.com.br → Conteúdo e dispositivos → Dispositivos.\n'
          '2. Em Preferências → Documentos pessoais, autorize o remetente: {de}\n3. Mande aqui: /kindle voce@kindle.com')
log = logging.getLogger('librimend')


class Bot:
    def __init__(self, cfg, servico):
        self.cfg, self.s = cfg, servico
        self.url = 'https://api.telegram.org/bot' + cfg.telegram_token
        self.usuarios = os.path.join(cfg.dados, 'usuarios.json')
        servico.ouvintes.append(self.evento)

    # ---------- Telegram ----------
    def chama(self, metodo, espera=30, **p):
        rq = urllib.request.Request(f'{self.url}/{metodo}', json.dumps(p).encode(), {'Content-Type': 'application/json'})
        return self._abre(rq, espera)

    def _abre(self, rq, espera):
        try:                                        # sem repassar o erro original: a URL tem o token
            with urllib.request.urlopen(rq, timeout=espera) as r: return json.load(r)['result']
        except urllib.error.HTTPError as e: raise RuntimeError(f'Telegram respondeu {e.code}') from None
        except (OSError, ValueError) as e: raise RuntimeError(f'Telegram fora de alcance ({type(e).__name__})') from None

    def diz(self, chat, texto, *linhas):
        """linhas: cada uma é uma lista de (rótulo, dado) que vira uma fileira de botões."""
        p = {'chat_id': chat, 'text': texto[:4000]}
        if linhas: p['reply_markup'] = {'inline_keyboard': [[{'text': a, 'callback_data': b} for a, b in l] for l in linhas]}
        return self.chama('sendMessage', **p)['message_id']

    def manda_arquivo(self, chat, caminho, nome):
        b = secrets.token_hex(16); nome = nome.replace('"', '')
        with open(caminho, 'rb') as f: dado = f.read()
        corpo = (f'--{b}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{chat}\r\n--{b}\r\nContent-Disposition: form-data; name="document"; '
                 f'filename="{nome}.epub"\r\nContent-Type: application/epub+zip\r\n\r\n').encode() + dado + f'\r\n--{b}--\r\n'.encode()
        self._abre(urllib.request.Request(self.url + '/sendDocument', corpo, {'Content-Type': f'multipart/form-data; boundary={b}'}), 180)

    # ---------- dados de cada pessoa ----------
    def _le(self):
        try:
            with open(self.usuarios) as f: return json.load(f)
        except FileNotFoundError: return {}

    def _kindle(self, chat, email=None):
        d = self._le()
        if email:
            d[str(chat)] = email
            with open(self.usuarios + '.tmp', 'w') as f: json.dump(d, f)
            os.replace(self.usuarios + '.tmp', self.usuarios)
        return d.get(str(chat)) or self.cfg.kindle

    def _meu(self, chat, i):
        l = self.s.livro(i)
        if l['dono'] != str(chat): raise NaoAchei('livro não encontrado')
        return l

    # ---------- avisos da revisão ----------
    def evento(self, evento, l):
        if not l['dono'].isdigit() or int(l['dono']) not in self.cfg.telegram_ids: return
        chat, i = int(l['dono']), l['id']
        if evento == 'revisando': return self.diz(chat, f'🔎 {l["titulo"]}: revisando. Aviso quando terminar.')
        if evento == 'falhou': return self.diz(chat, f'📖 {l["titulo"]}\n⚠️ Não alterei o livro: {l["erro"]}.', [('📥 Baixar original', f'baixar:{i}'), ('🔁 Tentar de novo', f'revisar:{i}')])
        self.diz(chat, revisao.mensagem(l['titulo'], {'feito': l['feito'], 'avisos': l['avisos'], 'meta': dict.fromkeys(l.get('dados', [])), 'perguntas': l['perguntas']}), *self.botoes(i))
        for n, q in l['perguntas'].items():
            self.diz(chat, revisao.pergunta(l['titulo'], q) + f'\n\n#{i}-{n}', [('✅ Aplicar', f'sim:{i}:{n}'), ('✖️ Deixar como está', f'nao:{i}:{n}')])

    def botoes(self, i):
        return [[('📤 Enviar ao Kindle', f'kindle:{i}'), ('📥 Baixar', f'baixar:{i}')], [('↩️ Desfazer', f'desfazer:{i}'), ('🔁 Revisar de novo', f'revisar:{i}')]]

    # ---------- mensagens ----------
    def mensagem(self, m):
        chat, texto = m['chat']['id'], (m.get('text') or '').strip()
        if m['chat']['type'] != 'private': return
        if not self.cfg.telegram_ids: return self.diz(chat, f'Este bot ainda não tem dono. Coloque o seu ID em LIBRIMEND_TELEGRAM_IDS e reinicie: {m["from"]["id"]}')
        if m['from']['id'] not in self.cfg.telegram_ids: return
        try:
            if m.get('document'): return self.recebe(chat, m['document'])
            comando, _, resto = texto.partition(' '); comando = comando.partition('@')[0]
            if comando in ('/start', '/ajuda', '/help'): return self.diz(chat, AJUDA.format(formatos='EPUB, MOBI, AZW3 e outros formatos' if formatos.conversor() else 'EPUB'))
            if comando == '/livros':
                ls = self.s.lista(chat)[:15]
                return self.diz(chat, 'Seus livros:' if ls else 'Você ainda não mandou nenhum livro.', *[[(f'{l["titulo"][:45]} · {l["estado"]}', f'ver:{l["id"]}')] for l in ls])
            if comando == '/kindle':
                e = resto.strip()
                if not kindle.valido(e): return self.diz(chat, KINDLE.format(de=self.cfg.smtp_usuario or '(configure LIBRIMEND_SMTP_USUARIO)'))
                self._kindle(chat, e); return self.diz(chat, f'✅ Vou enviar para {e}.')
            alvo = (m.get('reply_to_message') or {}).get('text', '').rpartition('#')[2].split('-')
            if len(alvo) == 2 and texto and not texto.startswith('/'):
                self._meu(chat, alvo[0]); l = self.s.responde(alvo[0], alvo[1], texto); return self.diz(chat, self.faltam(l))
            self.diz(chat, AJUDA.format(formatos='EPUB, MOBI, AZW3 e outros formatos' if formatos.conversor() else 'EPUB'))
        except (Falha, NaoAchei) as e: self.diz(chat, f'⚠️ {str(e)[:1].upper()}{str(e)[1:]}.')

    def faltam(self, l):
        n = len(l['perguntas'])
        return f'✅ Anotado. Falta{"m" if n > 1 else ""} {n} resposta{"s" if n > 1 else ""}.' if n else '✅ Anotado. Tudo respondido.'

    def recebe(self, chat, doc):
        nome = os.path.basename(doc.get('file_name') or 'livro.epub')
        formatos.confere(nome)
        if doc.get('file_size', 0) > LIMITE: raise Falha('o Telegram só me deixa baixar até 20 MB; coloque o arquivo na pasta de entrada')
        f = self.chama('getFile', file_id=doc['file_id'])
        with tempfile.NamedTemporaryFile(prefix='librimend-') as t:
            try:
                with urllib.request.urlopen(self.url.replace('/bot', '/file/bot', 1) + '/' + f['file_path'], timeout=120) as r: t.write(r.read(LIMITE + 1))
            except OSError: raise Falha('não consegui baixar o arquivo do Telegram; mande de novo') from None
            t.flush(); self.s.adiciona(t.name, nome, chat)

    def botao(self, c):
        chat = c['from']['id']
        try: self.chama('answerCallbackQuery', callback_query_id=c['id'])
        except RuntimeError: pass
        if chat not in self.cfg.telegram_ids: return
        acao, _, resto = c.get('data', '').partition(':'); i, _, n = resto.partition(':')
        try:
            l = self._meu(chat, i)
            if acao in ('sim', 'nao'):
                l = self.s.responde(i, n, 's' if acao == 'sim' else 'n')
                self.chama('editMessageReplyMarkup', chat_id=chat, message_id=c['message']['message_id']); self.diz(chat, self.faltam(l))
            elif acao == 'ver': self.diz(chat, f'📖 {l["titulo"]}\n{l["autor"]}\nEstado: {l["estado"]}' + (f'\nDúvidas em aberto: {len(l["perguntas"])}' if l['perguntas'] else ''), *self.botoes(i))
            elif acao == 'baixar': self.manda_arquivo(chat, self.s.arquivo(i), l['titulo'][:80])
            elif acao == 'desfazer': self.s.desfaz(i); self.diz(chat, f'↩️ {l["titulo"]}: voltei ao original.', *self.botoes(i))
            elif acao == 'revisar': self.s.revisa_de_novo(i)
            elif acao == 'kindle':
                e = self._kindle(chat)
                if not e: return self.diz(chat, KINDLE.format(de=self.cfg.smtp_usuario or '(configure LIBRIMEND_SMTP_USUARIO)'))
                self.s.envia_kindle(i, e); self.diz(chat, f'📤 {l["titulo"]}: enviado para {e}.')
        except (Falha, NaoAchei) as e: self.diz(chat, f'⚠️ {str(e)[:1].upper()}{str(e)[1:]}.')

    def roda(self):
        pos = 0
        while True:
            try:
                for u in self.chama('getUpdates', espera=70, offset=pos, timeout=50, allowed_updates=['message', 'callback_query']):
                    pos = u['update_id'] + 1
                    try:
                        if 'message' in u: self.mensagem(u['message'])
                        elif 'callback_query' in u: self.botao(u['callback_query'])
                    except RuntimeError as e: log.warning('%s', e)
                    except Exception: log.exception('bot')
            except RuntimeError as e: log.warning('%s; tento de novo', e); time.sleep(10)
